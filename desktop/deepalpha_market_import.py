"""Read-only Gamma link import, never quotes, news, or orders."""
from collections import deque
from datetime import datetime, timezone
from hashlib import sha256
import asyncio
import json
import os
import re
from time import monotonic
import unicodedata

from aiohttp import ClientError, ClientSession, ClientTimeout, DummyCookieJar
from desktop.deepalpha_indexed_links import canonical_polymarket_link

PATH = "/web-api/v1/deepalpha/import-market"
GAMMA = "https://gamma-api.polymarket.com"
MAX_BODY = 768 * 1024
MAX_MARKETS = 192
MAX_ACTIVE = 80
CHOICE_RULE_LIMIT = 6000
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
ID = re.compile(r"[1-9][0-9]{0,18}")


class ImportUnavailable(ValueError):
    pass


def clean(value, lower, upper, *, lines=False):
    if not isinstance(value, str) or len(value) > upper * 2 or any(
        unicodedata.category(c) in {"Cc", "Cf"} and not (lines and c in "\n\r\t")
        for c in value
    ):
        return None
    text = " ".join(value.split())
    return text if lower <= len(text) <= upper else None


def identifier(value):
    if type(value) is int:
        value = str(value)
    return value if isinstance(value, str) and ID.fullmatch(value) else None


def cutoff(value, now):
    if not isinstance(value, str) or not re.fullmatch(
        r"20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})", value
    ):
        return None
    try:
        end = datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None
    minute = end.replace(second=0, microsecond=0)
    return minute.strftime("%Y-%m-%dT%H:%MZ") if minute > now else None


def labels(raw):
    if isinstance(raw, str) and len(raw) <= 2400:
        try:
            raw = json.loads(raw)
        except ValueError:
            return None
    if not isinstance(raw, list) or not 2 <= len(raw) <= 12:
        return None
    return distinct_labels(raw)


def distinct_labels(raw):
    names = [clean(label, 1, 80) for label in raw]
    if not all(names):
        return None
    keys = {unicodedata.normalize("NFKC", label).casefold() for label in names}
    return names if len(keys) == len(names) else None


def good_state(record):
    return (record.get("active") is True and record.get("closed") is False
            and record.get("archived") in (None, False)
            and record.get("umaResolutionStatus") in (None, "", "initialized"))


def source_records(link, payload):
    if not isinstance(payload, dict):
        raise ImportUnavailable
    event = link["event_slug"]
    if event:
        if payload.get("slug") != event or not good_state(payload):
            raise ImportUnavailable
        rows = payload.get("markets")
        if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_MARKETS:
            raise ImportUnavailable
    else:
        rows = [payload]
    found = {}
    ids = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ImportUnavailable
        slug, ident = row.get("slug"), identifier(row.get("id"))
        if (not isinstance(slug, str) or len(slug) > 200 or not SLUG.fullmatch(slug)
                or slug in found or not ident or ident in ids):
            raise ImportUnavailable
        found[slug] = row
        ids.add(ident)
    if link["market_slug"]:
        row = found.get(link["market_slug"])
        if not row:
            raise ImportUnavailable
        return [row]
    return rows


def clarification_map(rows, payload):
    if not isinstance(payload, list) or len(payload) >= 100:
        raise ImportUnavailable
    mapped = {identifier(row["id"]): [] for row in rows}
    seen = set()
    for row in payload:
        if not isinstance(row, dict):
            raise ImportUnavailable
        market, ident = identifier(row.get("marketId")), identifier(row.get("id"))
        text = clean(row.get("content"), 1, CHOICE_RULE_LIMIT, lines=True)
        if market not in mapped or not ident or ident in seen or not text or row.get("state") != "success":
            raise ImportUnavailable
        seen.add(ident)
        mapped[market].append(text)
    return mapped


def resolution_rules(row, clarifications, limit):
    base = clean(row.get("description"), 25, limit, lines=True)
    if not base:
        return None
    notes = clarifications[identifier(row["id"])]
    joined = "\n\n".join([base, *dict.fromkeys(n for n in notes if n not in base)])
    return joined if len(joined) <= limit else None


def candidate(link, row, clarifications, now):
    question = clean(row.get("question"), 12, 280)
    choices = labels(row.get("outcomes"))
    if not question or not choices or not good_state(row):
        return None
    binary = {n.casefold() for n in choices} == {"yes", "no"}
    if not binary and any(unicodedata.normalize("NFKC", n).casefold() in {"yes", "no", "да", "нет"} for n in choices):
        return None
    rules = resolution_rules(row, clarifications, 1600 if binary else CHOICE_RULE_LIMIT)
    if not rules:
        return None
    stem = f'/event/{link["event_slug"]}/' if link["event_slug"] else "/market/"
    return {"url": "https://polymarket.com" + stem + row["slug"], "question": question,
            "rules": rules, "deadline": cutoff(row.get("endDate"), now),
            "choices": None if binary else choices}


def exclusive_group(link, data, rows, clarifications, now):
    if (link["kind"] != "event" or not 2 <= len(rows) <= 12 or data.get("negRisk") is not True
            or data.get("negRiskAugmented") is not False
            or data.get("moduleType") == "directional"
            or data.get("negRiskMarketID") in (None, "")):
        return None
    group = data["negRiskMarketID"]
    if not isinstance(group, str) or not re.fullmatch(r"0x[0-9a-fA-F]{64}", group):
        return None
    for row in rows:
        pair = labels(row.get("outcomes"))
        if (not good_state(row) or row.get("negRisk") is not True
                or row.get("negRiskMarketID") != group or row.get("manualActivation") is True or not pair
                or {n.casefold() for n in pair} != {"yes", "no"}):
            return None
    names = distinct_labels([row.get("groupItemTitle") for row in rows])
    if (not names or any(unicodedata.normalize("NFKC", name).casefold() in {"yes","no","да","нет"} for name in names)
            or any(re.fullmatch(r"(?:placeholder|tbd)(?:\s+\d+)?", name, re.I) for name in names)):
        return None
    question = clean(data.get("title"), 12, 280)
    dates = {cutoff(row.get("endDate"), now) for row in rows}
    if not question or len(dates) != 1 or None in dates:
        return None
    rules = [resolution_rules(row, clarifications, CHOICE_RULE_LIMIT) for row in rows]
    if not all(rules):
        return None
    shared = clean(data.get("description"), 25, CHOICE_RULE_LIMIT, lines=True)
    by_rule = {}
    for name, rule in zip(names, rules):
        by_rule.setdefault(rule, []).append(name)
    chunks = [", ".join(group_names) + "\n" + rule for rule,group_names in by_rule.items()]
    combined = "\n\n".join(([shared] if shared and shared not in by_rule else []) + chunks)
    if len(combined) > CHOICE_RULE_LIMIT:
        return None
    return {"url": link["url"], "question": question, "rules": combined,
            "deadline": dates.pop(), "choices": names}


async def gamma_json(session, path, *, params=None):
    async with session.get(GAMMA + path, params=params, allow_redirects=False) as resp:
        if (resp.status != 200 or resp.content_type != "application/json"
                or (resp.content_length is not None and resp.content_length > MAX_BODY)):
            raise ImportUnavailable
        body = bytearray()
        async for chunk in resp.content.iter_chunked(16384):
            if len(body) + len(chunk) > MAX_BODY:
                raise ImportUnavailable
            body.extend(chunk)
        return json.loads(body)


async def import_market(link):
    async with ClientSession(timeout=ClientTimeout(total=4, connect=2), trust_env=False,
                             cookie_jar=DummyCookieJar(), headers={"Accept": "application/json"}) as session:
        if link["event_slug"]:
            path = "/events/slug/" + link["event_slug"]
        else:
            path = "/markets/slug/" + link["market_slug"]
        payload = await gamma_json(session, path)
        rows = source_records(link, payload)
        live = [row for row in rows if good_state(row)]
        if not 1 <= len(live) <= MAX_ACTIVE:
            raise ImportUnavailable
        params = [("market_id", row["id"]) for row in live] + [("limit", "100")]
        notes = clarification_map(live, await gamma_json(session, "/market-clarifications", params=params))
    now = datetime.now(timezone.utc)
    group = exclusive_group(link, payload, rows, notes, now)
    if group:
        return [group], False
    markets = [item for row in live if (item := candidate(link, row, notes, now))]
    if not markets:
        raise ImportUnavailable
    # For mixed events do not auto-select just because other contracts are unsupported or closed.
    return markets, len(rows) > 1


def setup_market_import(app, *, session_for, same_origin, json_response, origin,
                        importer=import_market, enabled=None):
    setting = os.environ.get("VELIA_POLYMARKET_LINK_IMPORT", "").strip()
    pilot = enabled is None and setting == "pilot"
    tester_ids = {ident for value in os.environ.get("VELIA_POLYMARKET_LINK_IMPORT_TESTER_IDS", "").split(",")
                  if (ident := identifier(value.strip()))}
    pilot_accounts = {v for item in os.environ.get("VELIA_POLYMARKET_LINK_IMPORT_TESTER_ACCOUNTS", "").split(",")
                      if re.fullmatch(r"[a-f0-9]{24}", v := item.strip().lower())}
    enabled = (setting == "1" or pilot) if enabled is None else enabled
    recent, calls, active = {}, deque(), set()

    async def handle(request):
        def error(code, status):
            return json_response({"ok": False, "error": code}, status)
        if not same_origin(request):
            return error("invalid_origin", 403)
        try:
            session = await session_for(request)
        except Exception:
            return error("authentication_unavailable", 503)
        if not session:
            return error("unauthorized", 401)
        owner = sha256((origin+":"+str(session.user_id)).encode()).hexdigest()[:24]
        if not enabled or (pilot and identifier(session.user_id) not in tester_ids and owner not in pilot_accounts):
            return error("market_import_disabled", 503)
        try:
            body = bytearray()
            async for chunk in request.content.iter_chunked(1024):
                if len(body) + len(chunk) > 2048:
                    return error("request_too_large", 413)
                body.extend(chunk)
            data = json.loads(body)
            if not isinstance(data, dict) or set(data) != {"url", "account"}:
                raise ValueError
            link = canonical_polymarket_link(data["url"])
            if not link:
                raise ValueError
        except (ValueError, TypeError):
            return error("market_import_invalid", 422)
        if data["account"] != owner:
            return error("account_changed", 409)
        tick = monotonic()
        for user,last in list(recent.items()):
            if tick - last >= 5:
                del recent[user]
        while calls and tick - calls[0] >= 60:
            calls.popleft()
        if owner in active or owner in recent or len(active) >= 3 or len(calls) >= 18:
            return error("market_import_busy", 429)
        active.add(owner)
        recent[owner] = tick
        calls.append(tick)
        try:
            markets, selection_required = await asyncio.wait_for(importer(link), 8)
            return json_response({"ok": True, "markets": markets, "selection_required": selection_required}, 200)
        except (ClientError, TimeoutError, ValueError, RecursionError):
            return error("market_import_unavailable", 503)
        finally:
            active.discard(owner)

    app.router.add_post(PATH, handle)
