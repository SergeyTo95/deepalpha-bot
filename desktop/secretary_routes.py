"""Adaptive secretary projects and reviewed workflows using existing connections."""
import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import re
from urllib.parse import quote as quote_url
from uuid import UUID, uuid4, uuid5
from zoneinfo import ZoneInfo

from aiohttp import web

from desktop.figma_connector import FigmaError
from desktop.mission_schema import MissionError, require, text
from desktop.secretary_store import SecretaryStore, update_reply_event
from desktop.secretary_mail import email_addresses

LOG = logging.getLogger(__name__)
SECTORS = {"general", "studio", "shop", "consultant", "services"}
SOURCES = {"gmail", "calendar", "sheets", "shopify", "github", "railway", "drive"}
KEY = re.compile(r"[A-Za-z0-9_-]{1,180}\Z")
EMAIL = re.compile(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,63}\Z", re.I)


def uuid_key(value):
    require(isinstance(value, str) and len(value) == 36 and str(UUID(value)) == value, "secretary_invalid")
    return value


def safe_text(value, limit, *, optional=False):
    if optional and value == "":
        return ""
    require(text(value, limit), "secretary_invalid")
    return value.strip()


def zone(value):
    try:
        require(isinstance(value, str) and 0 < len(value) <= 100, "secretary_invalid")
        return ZoneInfo(value)
    except KeyError:
        raise MissionError("secretary_invalid") from None


def date_time(value):
    if value in ("", None):
        return None
    require(isinstance(value, str) and len(value) <= 40, "secretary_invalid")
    stamp = datetime.fromisoformat(value)
    require(stamp.utcoffset() is not None and 2020 <= stamp.year <= 2100, "secretary_invalid")
    return stamp.astimezone(timezone.utc)


def profile(data, current):
    require(set(data) == {"sector", "routines", "rules", "sources", "revision"}, "secretary_invalid")
    require(type(data["revision"]) is int and data["revision"] == current["revision"], "mission_revision_conflict", 409)
    require(data["sector"] in SECTORS and isinstance(data["sources"], list) and len(data["sources"]) <= len(SOURCES)
            and all(source in SOURCES for source in data["sources"]), "secretary_invalid")
    return {"sector": data["sector"], "routines": safe_text(data["routines"], 750, optional=True),
            "rules": safe_text(data["rules"], 1500, optional=True), "sources": sorted(set(data["sources"])),
            "revision": current["revision"] + 1}


def project(doc, project_id, *, create=False):
    projects = doc["projects"]
    if project_id not in projects:
        empty = {"profile": {"sector": "general", "routines": "", "rules": "", "sources": [], "revision": 0}, "items": {}}
        if not create:
            return empty
        require(len(projects) < 50, "secretary_full", 413)
        projects[project_id] = empty
    return projects[project_id]


def public_item(item):
    return {key: value for key, value in item.items() if key not in {"next_check", "mailbox", "baseline", "baseline_at", "retry", "writing_at", "check_lease", "pulse_event"}}


def public_project(value):
    return {"profile": value["profile"], "items": [public_item(item) for item in sorted(
        value["items"].values(), key=lambda row: row["created_at"], reverse=True)]}


async def connected(bridge, owner, name, arguments):
    require(bridge is not None, "secretary_connection_required", 409)
    if hasattr(bridge, "restore"):
        await bridge.restore(owner)
    connection = bridge.status(owner).get("connection_id")
    require(connection, "secretary_connection_required", 409)
    run_id = uuid4().hex
    result = await bridge.call(owner, {"connection_id": connection, "request_id": run_id, "run_id": run_id,
                                      "operation_id": "secretary:" + run_id, "name": name, "arguments": arguments})
    require(result.get("isError") is False and isinstance(result.get("text"), str), "secretary_source_unverified", 502)
    raw = result["text"].lstrip()
    # MCP may include the same structured result again as a text content item.
    return json.JSONDecoder().raw_decode(raw)[0]


def check_reply(messages, baseline, counterparty):
    for message in messages:
        labels = message.get("labels", [])
        if (message["at"] > baseline and not {"SENT", "DRAFT", "SPAM", "TRASH"}.intersection(labels)
                and counterparty in email_addresses(message.get("from", ""))
                and message.get("auto_submitted", "").lower() in {"", "no"}):
            return message
    return None


def available_slots(busy, start, end, minutes):
    duration = timedelta(minutes=minutes)
    blocks = sorted((date_time(row["start"]), date_time(row["end"])) for row in busy)
    slots = []
    cursor = start
    for first, last in blocks + [(end, end)]:
        # Work in UTC so bookings that cross clock changes retain their true duration.
        while cursor + duration <= min(first, end) and len(slots) < 6:
            slots.append({"start": cursor.isoformat(), "end": (cursor + duration).isoformat()})
            cursor += duration
        cursor = max(cursor, last)
    return slots


class Secretary:
    def __init__(self, store, google, connections, upstream, origin):
        self.store = store
        self.google = google
        self.connections = connections
        self.upstream = upstream
        self.origin = origin
        self.wakeup = asyncio.Event()

    async def gmail(self, owner, name, arguments):
        # Trusted server-only adapter. Scheduled reads need no live web session.
        require(self.google is not None, "secretary_connection_required", 409)
        await self.google.restore(owner)
        require(self.google.status(owner).get("connected"), "secretary_connection_required", 409)
        return await self.google.secretary_read(owner, name, arguments)

    async def evidence(self, session, value, data):
        source = data.get("source")
        require(isinstance(source, str) and source in value["profile"]["sources"], "secretary_source_disabled", 409)
        owner = str(session.user_id), session.id
        if source == "gmail":
            email = safe_text(data.get("email"), 254).casefold()
            require(EMAIL.fullmatch(email) and "{" not in email and "}" not in email, "secretary_invalid")
            sent = data.get("sent")
            require(type(sent) is bool, "secretary_invalid")
            message_id = data.get("message_id")
            if not message_id:
                query = ("in:sent to:" if sent else "in:inbox from:") + email
                return await self.gmail(owner, "find", {"query": query, "email": email, "sent": sent})
            require(isinstance(message_id, str) and KEY.fullmatch(message_id), "secretary_invalid")
            return await self.gmail(owner, "message", {"id": message_id, "email": email, "sent": sent})
        if source in {"calendar", "sheets", "drive", "shopify"}:
            if source == "calendar":
                start, end = date_time(data.get("start")), date_time(data.get("end"))
                require(start and end and timedelta(0) < end-start <= timedelta(days=31), "secretary_invalid")
                args = {"time_min": start.isoformat(), "time_max": end.isoformat()}
                minutes = data.get("minutes")
                if minutes is not None:
                    require(type(minutes) is int and 15 <= minutes <= 180, "secretary_invalid")
                    result = await connected(self.google, owner, "calendar_freebusy", args)
                    require(not result.get("truncated"), "secretary_source_unverified", 502)
                    result = {"slots": available_slots(result["busy"], start, end, minutes), "minutes": minutes}
                else:
                    result = await connected(self.google, owner, "calendar_events_list", {**args, "max_results": 20})
                url = "https://calendar.google.com/"
            elif source == "sheets":
                identifier = safe_text(data.get("file_id"), 180)
                require(KEY.fullmatch(identifier), "secretary_invalid")
                target = safe_text(data.get("range"), 160)
                # Bound the requested range, including named or quoted sheets.
                match = re.fullmatch(r"(?:[^!]{1,100}!)?([A-Z]{1,2})([1-9][0-9]{0,4}):([A-Z]{1,2})([1-9][0-9]{0,4})", target)
                require(match and 0 <= int(match[4])-int(match[2]) < 40, "secretary_invalid")
                def column(letters):
                    return sum((ord(letter)-64)*26**index for index, letter in enumerate(reversed(letters)))
                require(0 <= column(match[3])-column(match[1]) < 16, "secretary_invalid")
                result = await connected(self.google, owner, "sheets_read", {"spreadsheet_id": identifier, "range": target})
                url = "https://docs.google.com/spreadsheets/d/" + identifier + "/edit"
            elif source == "drive":
                identifier = safe_text(data.get("file_id"), 180)
                require(KEY.fullmatch(identifier), "secretary_invalid")
                result = await connected(self.google, owner, "drive_read", {"file_id": identifier})
                url = "https://drive.google.com/open?id=" + identifier
            else:
                kind = data.get("kind")
                require(kind in {"orders", "products"}, "secretary_invalid")
                result = await connected(self.connections.get("shopify"), owner, "shopify_" + kind, {})
                result = {"scope": "До 30 записей Shopify", kind: [{key: item[key] for key in ("id", "title", "totalInventory", "status", "name", "createdAt",
                           "displayFinancialStatus", "displayFulfillmentStatus") if key in item} for item in result.get(kind, {}).get("nodes", [])]}
                url = "https://admin.shopify.com/"
        elif source == "github":
            status, projects = await self.upstream("GET", "/mobile-api/v1/developer/projects", token=session.access)
            require(status == 200 and projects.get("ok") is True, "secretary_source_unverified", 502)
            if data.get("list") is True:
                return {"repositories": [{"id": p["id"], "title": p["repository_full_name"]} for p in projects.get("projects", [])]}
            identifier = uuid_key(data.get("file_id"))
            repository = next((p["repository_full_name"] for p in projects.get("projects", [])
                               if identifier in {p.get("id"), p.get("project_id")}), None)
            require(isinstance(repository, str) and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository), "secretary_source_unverified", 404)
            status, value = await self.upstream("GET", "/mobile-api/v1/developer/autopilot/missions", token=session.access)
            require(status == 200 and value.get("ok") is True, "secretary_source_unverified", 502)
            missions = [row for row in value.get("missions", []) if row.get("project_id") == identifier][:4]
            result = {"repository": repository, "scope": "Запуски Велии для выбранного репозитория", "runs": []}
            for mission in missions:
                mission_id = uuid_key(mission.get("mission_id") or mission.get("id"))
                status, jobs = await self.upstream("GET", "/mobile-api/v1/developer/autopilot/missions/" + mission_id + "/runs",
                                                   token=session.access)
                require(status == 200 and jobs.get("ok") is True, "secretary_source_unverified", 502)
                result["runs"].extend({key: row[key] for key in ("run_id", "status", "started_at", "finished_at", "pull_request_url") if key in row}
                                      for row in jobs.get("runs", [])[:5])
            url = "https://github.com/" + repository + "/actions"
        else:
            bridge = self.connections.get("railway")
            require(bridge is not None and bridge.status(owner).get("connected"), "secretary_connection_required", 409)
            catalog = {tool["name"]: tool for tool in bridge.catalog(owner)}
            tool = catalog.get("list-deployments")
            require(tool, "secretary_source_unverified", 502)
            properties = tool.get("inputSchema", {}).get("properties", {})
            fields = {"projectId": "project", "environmentId": "environment", "serviceId": "service"}
            require("projectId" in properties and set(tool.get("inputSchema", {}).get("required", [])) <= set(fields),
                    "secretary_source_unverified", 502)
            args = {key: uuid_key(data[fields[key]]) for key in fields if key in properties and data.get(fields[key])}
            require("projectId" in args and set(tool.get("inputSchema", {}).get("required", [])) <= set(args), "secretary_invalid")
            if "limit" in properties:
                args["limit"] = 5
            result = await connected(bridge, owner, "list-deployments", args)
            require(isinstance(result, (dict, list)), "secretary_source_unverified", 502)
            entries = result.get("deployments", result.get("nodes")) if isinstance(result, dict) else result
            require(isinstance(entries, list), "secretary_source_unverified", 502)
            result = {"deployments": [
                {**{key: entry[key] for key in ("id", "status", "createdAt", "updatedAt", "environmentId", "serviceId") if key in entry},
                 **{key: meta[key] for key in ("branch", "commitHash") if key in meta}}
                for entry in entries[:5] if isinstance(entry, dict)
                for meta in [entry["meta"] if isinstance(entry.get("meta"), dict) else {}]
            ]}
            url = "https://railway.com/project/" + args["projectId"]
        raw = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, indent=2)
        return {"text": raw[:9500], "truncated": len(raw)>9500, "url": url, "checked_at": int(self.store.clock())}

    async def verify_watch(self, session, value, data):
        require("gmail" in value["profile"]["sources"], "secretary_source_disabled", 409)
        email = safe_text(data.get("email"), 254).casefold()
        message_id = data.get("message_id")
        require(EMAIL.fullmatch(email) and isinstance(message_id, str) and KEY.fullmatch(message_id), "secretary_invalid")
        result = await self.gmail((str(session.user_id), session.id), "anchor", {"id": message_id, "email": email, "sent": True})
        require(message_id == result.get("id") and result.get("thread_id"), "secretary_source_unverified", 502)
        return result

    async def reply(self, user, project_id, key, item):
        owner = (user, "secretary-background")
        try:
            messages = await asyncio.wait_for(self.gmail(owner, "thread", {"id": item["thread_id"], "mailbox": item["mailbox"], "baseline": item["baseline"]}), 35)
            found = check_reply(messages, item["baseline_at"], item["recipient"])
            now = int(self.store.clock())
            if found:
                outcome = {"status": "replied", "next_check": 0, "checked_at": now, "reply_at": found["at"],
                           "reply_message_id": found["id"]}
            elif now >= item["due_at"]:
                body = "Здравствуйте! Возвращаюсь к письму «" + item["subject"] + "». Подскажите, пожалуйста, есть ли уже информация по этому вопросу?"
                outcome = {"status": "draft", "next_check": 0, "checked_at": now,
                           "draft": body}
            else:
                outcome = {"next_check": min(now + 900, item["due_at"]), "checked_at": now, "retry": 0}
        except (FigmaError, MissionError, TimeoutError, ValueError, TypeError, KeyError):
            now = int(self.store.clock())
            retry = item.get("retry", 0) + 1
            outcome = {"status": "needs_check" if retry >= 3 else "open", "retry": retry,
                       "next_check": 0 if retry >= 3 else now + 300}
        finally:
            if self.google:
                self.google.disconnect(owner)

        def save(doc):
            current = project(doc, project_id)["items"].get(key)
            if current and current["status"] == "open" and current.get("check_lease") == item["check_lease"]:
                if outcome.get("status", "open") != "open":
                    current["revision"] += 1
                current.update(outcome, check_lease=None)
                update_reply_event(current, "open", now)

        await asyncio.to_thread(self.store.change, user, save)

    async def worker(self):
        while True:
            self.wakeup.clear()
            try:
                due = await asyncio.to_thread(self.store.next_due)
                delay = None
                if due is not None:
                    delay = due - self.store.clock()
                    if delay <= 0:
                        claims = await asyncio.to_thread(self.store.claim)
                        if claims:
                            await asyncio.gather(*(self.reply(*claim) for claim in claims))
                            continue
                    # Railway can suspend the gateway after five minutes without
                    # egress. Avoid idle DB traffic unless there is a pending watch.
                    delay = min(240, max(1, delay))
            except asyncio.CancelledError:
                raise
            except Exception:
                LOG.error("VELIA_SECRETARY_WORKER_FAILED")
                delay = 30
            try:
                await asyncio.wait_for(self.wakeup.wait(), timeout=delay)
            except TimeoutError:
                continue


def setup_secretary_routes(app, *, workspace, google, connections, upstream, origin, session_key, body_key,
                           require_project, json_response):
    service = Secretary(SecretaryStore(workspace), google, connections, upstream, origin) if workspace else None
    prefix = "/web-api/v1/missions/secretary/{project_id}"

    async def lifecycle(application):
        if not service:
            yield
            return
        await asyncio.to_thread(service.store.initialize)
        task = asyncio.create_task(service.worker())
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    app.cleanup_ctx.append(lifecycle)

    async def handler(request):
        require(service is not None, "secretary_unavailable", 503)
        try:
            return await execute(request)
        except FigmaError as exc:
            code = "secretary_connection_required" if exc.status == 409 and exc.code != "figma_busy" else "secretary_source_unverified"
            raise MissionError(code, exc.status) from None

    async def execute(request):
        session = request[session_key]
        user, project_id = session.user_id, request.match_info["project_id"]
        passport = await require_project(request, project_id)
        action = request.match_info.get("action", "")
        db = service.store
        data = request[body_key] if request.method != "GET" else {}

        def mutate(edit, *, create=False):
            def change(doc):
                value = project(doc, project_id, create=create)
                if create:
                    value["title"] = passport["title"]
                return edit(value)
            return asyncio.to_thread(db.change, user, change)

        if request.method == "GET":
            def read_current(value):
                for item in value["items"].values():
                    if item.get("draft_state") == "writing" and item.get("writing_at", 0) < db.clock()-150:
                        item["draft_state"] = "uncertain"
                        item["revision"] += 1
                return public_project(value)
            value = await mutate(read_current)
            return json_response({"ok": True, **value, "title": passport["title"]})
        if request.method == "PATCH":
            def save_profile(value):
                value["profile"] = profile(data, value["profile"])
                if "gmail" not in value["profile"]["sources"]:
                    for item in value["items"].values():
                        if item["kind"] == "reply" and item["status"] == "open":
                            item.update(status="needs_check", next_check=0, check_lease=None, revision=item["revision"] + 1)
                            update_reply_event(item, "open", db.clock())
                return public_project(value)
            updated = await mutate(save_profile, create=True)
            service.wakeup.set()
            return json_response({"ok": True, **updated})
        if action == "read":
            value = await mutate(public_project)
            result = await service.evidence(session, value, data)
            if isinstance(result, dict) and isinstance(result.get("text"), str) and isinstance(result.get("url"), str):
                excerpt = result["text"][:9500].encode()[:25500].decode(errors="ignore")
                result["truncated"] = bool(result.get("truncated") or excerpt != result["text"])
                result["text"] = excerpt
                proof = {"user": str(user), "project": project_id, "source": data["source"], "text": excerpt,
                         "url": result["url"], "checked_at": result["checked_at"]}
                result.pop("mailbox", None)
                result["proof"] = workspace.cipher.encrypt(json.dumps(proof, ensure_ascii=False).encode()).decode()
            return json_response({"ok": True, "result": result})
        if action == "add":
            kind = data.get("kind")
            require(kind in {"task", "commitment", "reply"}, "secretary_invalid")
            key = uuid_key(data.get("id"))
            existing = await mutate(lambda value: value["items"].get(key))
            if existing:
                return json_response({"ok": True, "item": public_item(existing)})
            item = {"id": key, "kind": kind, "status": "open", "revision": 1, "created_at": int(db.clock()),
                    "receipt": {"kind": "reviewed", "at": int(db.clock())}}
            if kind == "reply":
                require(type(data.get("pulse_enabled", False)) is bool, "secretary_invalid")
                item["pulse_enabled"] = data.get("pulse_enabled", False)
                due = date_time(data.get("due_at"))
                require(due and db.clock()+60 < due.timestamp() <= db.clock()+90*86400, "secretary_invalid")
                source = await service.verify_watch(session, await mutate(public_project), data)
                item.update(title=safe_text(source["subject"] or "Письмо без темы", 300),
                            subject=source["subject"][:300], recipient=data["email"].strip().casefold(), thread_id=source["thread_id"],
                            due_at=int(due.timestamp()), next_check=int(db.clock()), mailbox=source["mailbox"], baseline=source["id"], baseline_at=source["at"],
                            receipt={"kind": "gmail", "at": source["checked_at"], "url": source["url"]})
            else:
                due = date_time(data.get("due_at"))
                item.update(title=safe_text(data.get("title"), 300), owner=safe_text(data.get("owner", ""), 120, optional=True),
                            next_action=safe_text(data.get("next_action", ""), 600, optional=True),
                            due_at=int(due.timestamp()) if due else None)
                quote = safe_text(data.get("quote", ""), 450, optional=True)
                token = data.get("proof")
                if token:
                    from cryptography.fernet import InvalidToken
                    require(isinstance(token, str) and len(token) <= 48000 and quote, "secretary_invalid")
                    try:
                        evidence = json.loads(workspace.cipher.decrypt(token.encode(), ttl=3600))
                    except InvalidToken:
                        raise MissionError("secretary_proof_expired", 409) from None
                    require((evidence.get("user"), evidence.get("project")) == (str(user), project_id)
                            and quote in evidence["text"], "secretary_source_unverified", 409)
                    item["receipt"] = {"kind": evidence["source"], "at": evidence["checked_at"], "url": evidence["url"],
                                       "quote": quote}
                elif quote:
                    require(isinstance(data.get("source_text"), str) and len(data["source_text"]) <= 9500
                            and quote in data["source_text"], "secretary_source_unverified", 409)
                    item["receipt"]["quote"] = quote
                item["receipt"]["reviewed_at"] = int(db.clock())

            def add(value):
                entries = value["items"]
                if key in entries:
                    return entries[key]
                require(len(entries) < 150, "secretary_full", 413)
                if kind == "reply":
                    require("gmail" in value["profile"]["sources"], "secretary_source_disabled", 409)
                    require(sum(i["kind"] == "reply" and i["status"] == "open" for i in entries.values()) < 12, "secretary_full", 413)
                    require(not any(i.get("thread_id") == item["thread_id"] and i["status"] == "open" for i in entries.values()),
                            "secretary_already_watching", 409)
                entries[key] = item
                return item

            saved = await mutate(add, create=True)
            if kind == "reply":
                service.wakeup.set()
            return json_response({"ok": True, "item": public_item(saved)}, 201)

        key = uuid_key(request.match_info["item_id"])

        def get(value):
            item = value["items"].get(key)
            require(item is not None, "secretary_not_found", 404)
            return item

        def update(value):
            item = get(value)
            require(type(data.get("revision")) is int and data["revision"] == item["revision"], "mission_revision_conflict", 409)
            if action == "done":
                require(item.get("draft_state") != "writing", "mission_revision_conflict", 409)
                item.update(status="done", next_check=0, check_lease=None, completed_at=int(db.clock()))
            elif action == "retry":
                require(item["kind"] == "reply" and item["status"] == "needs_check", "secretary_invalid")
                require("gmail" in value["profile"]["sources"], "secretary_source_disabled", 409)
                item.update(status="open", retry=0, check_lease=None, next_check=int(db.clock()))
            else:
                require(action == "gmail-draft" and item["status"] == "draft" and not item.get("draft_state")
                        and item["kind"] == "reply", "secretary_invalid")
                require("gmail" in value["profile"]["sources"], "secretary_source_disabled", 409)
                item.update(draft=safe_text(data.get("draft"), 4000), draft_state="writing", writing_at=int(db.clock()))
            item["revision"] += 1
            return item

        if action == "delete":
            def delete(value):
                item = get(value)
                require(type(data.get("revision")) is int and data["revision"] == item["revision"]
                        and item.get("draft_state") != "writing", "mission_revision_conflict", 409)
                del value["items"][key]
            await mutate(delete)
            service.wakeup.set()
            return json_response({"ok": True})

        if action == "remind":
            item = await mutate(get)
            if item["kind"] == "reply":
                def enable(value):
                    current = get(value)
                    require(current["status"] in {"open", "needs_check", "draft"}, "secretary_invalid")
                    current["pulse_enabled"] = True
                    return current
                return json_response({"ok": True, "item": public_item(await mutate(enable))})
            tz = zone(data.get("time_zone"))
            require(item.get("due_at") and item["status"] in {"open", "needs_check", "draft"}, "secretary_invalid")
            due = datetime.fromtimestamp(item["due_at"], tz)
            require(due.timestamp() > db.clock()+45, "secretary_invalid")
            reminder = str(uuid5(UUID(key), "secretary-due"))
            title = "Секретарь · срок поручения"
            payload = {"id": reminder, "account": hashlib.sha256((origin + ":" + str(user)).encode()).hexdigest()[:24], "title": title, "timezone": tz.key,
                       "schedule": {"kind": "once", "date": due.date().isoformat(), "time": due.strftime("%H:%M"), "second": due.second},
                       "resource": {"kind": "chat", "id": "secretary:" + project_id + ":" + key},
                       "followup_minutes": 0, "respect_quiet": True}
            status, value = await upstream("POST", "/mobile-api/v1/pulse", token=session.access, data=payload)
            require(status in {200, 201} and value.get("ok") is True
                    and value.get("item", {}).get("item_id") == reminder, "secretary_pulse_unverified", 502)
            def save(value):
                current = get(value)
                current["pulse_id"] = reminder
                return current
            return json_response({"ok": True, "item": public_item(await mutate(save))})

        item = await mutate(update)
        if action in {"done", "retry"}:
            service.wakeup.set()
        if action == "gmail-draft":
            owner = (str(user), session.id)
            arguments = {"to": item["recipient"],
                         "body": item["draft"], "thread_id": item["thread_id"], "mailbox": item["mailbox"], "baseline": item["baseline"]}
            draft_id = None
            try:
                # A reply may have appeared while the preview was being reviewed.
                messages = await service.gmail(owner, "thread", {"id": item["thread_id"], "mailbox": item["mailbox"], "baseline": item["baseline"]})
                found = check_reply(messages, item["baseline_at"], item["recipient"])
            except (FigmaError, MissionError, ValueError, KeyError, TypeError):
                found = None
                checked = False
            else:
                checked = True
                if not found:
                    try:
                        draft_id = await asyncio.wait_for(google.secretary_draft(owner, arguments), 65)
                    except (FigmaError, MissionError, TimeoutError, ValueError, KeyError, TypeError):
                        pass

            def receipt(value):
                current = get(value)
                if found:
                    current.update(status="replied", reply_message_id=found["id"], reply_at=found["at"],
                                   checked_at=int(db.clock()), draft_state=None)
                elif not checked:
                    current.update(status="needs_check", draft_state=None)
                elif isinstance(draft_id, str) and KEY.fullmatch(draft_id):
                    current.update(draft_state="saved", draft_id=draft_id, draft_url="https://mail.google.com/mail/u/?authuser="
                                   + quote_url(item["mailbox"], safe="") + "#drafts",
                                   draft_checked_at=int(db.clock()))
                else:
                    current["draft_state"] = "uncertain"
                current["revision"] += 1
                update_reply_event(current, "draft", db.clock())
                return current

            item = await mutate(receipt)
        return json_response({"ok": True, "item": public_item(item)})

    app.router.add_get(prefix, handler)
    app.router.add_patch(prefix, handler)
    app.router.add_post(prefix + "/{action:read|add}", handler)
    app.router.add_post(prefix + "/{item_id}/{action:done|retry|remind|gmail-draft|delete}", handler)

    return service.store if service else None
