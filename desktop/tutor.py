"""Authenticated course state and evidence-based learning progression."""
import asyncio
from contextlib import closing
import hashlib
import json
import logging
import re
import time
from uuid import UUID

from aiohttp import web

from desktop.mission_schema import MissionError, require
from velia_desktop_routes import AuthenticationUnavailable

DAY = 86400
REVIEW_DAYS = (1, 3, 7, 14, 30)
COURSE_ID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
LANGUAGE = r"[a-z]{2}(?:-[A-Z]{2})?"
DEFAULTS = {"format": "solve", "language": "", "exercise_language": "", "source_language": ""}
SOURCE_LIMIT = 44000
LOG = logging.getLogger(__name__)


def uuid(value):
    require(isinstance(value, str) and re.fullmatch(COURSE_ID, value) and str(UUID(value)) == value, "tutor_invalid")
    return value


def clean(value, limit, *, optional=False):
    require(isinstance(value, str) and len(value) <= limit and "\0" not in value, "tutor_invalid")
    require(optional or value.strip(), "tutor_invalid")
    return value.strip()


def records(value, low, high):
    require(isinstance(value, list) and low <= len(value) <= high and all(isinstance(row, dict) for row in value), "tutor_invalid")
    return value


def language(value):
    require(isinstance(value, str) and (not value or re.fullmatch(LANGUAGE, value)), "tutor_invalid")
    return value


def material(value):
    require(isinstance(value, dict) and value.get("kind") in {"pdf", "text"}, "tutor_invalid")
    kind = value["kind"]
    sections = []
    for row in records(value.get("sections"), 1, 16 if kind == "pdf" else 1):
        page = row.get("page")
        require(type(page) is int and (1 <= page <= 9999 if kind == "pdf" else page == 0), "tutor_invalid")
        require(not sections or sections[-1]["page"] < page, "tutor_invalid")
        sections.append({"page": page, "text": clean(row.get("text"), SOURCE_LIMIT)})
    require(sum(len(row["text"]) for row in sections) <= SOURCE_LIMIT, "tutor_limit", 413)
    return {"name": clean(value.get("name"), 160), "kind": kind, "sections": sections}


def references(course, data):
    source = course.get("source")
    if not source:
        return []
    pages = {row["page"]: row["text"] for row in source["sections"]}
    result = []
    refs = data.get("references")
    require(isinstance(refs, list) and 1 <= len(refs) <= 3, "tutor_source_unverified")
    for row in records(refs, 1, 3):
        page = row.get("page")
        quote = clean(row.get("quote"), 240)
        require(type(page) is int and len(quote) >= 8 and quote in pages.get(page, ""), "tutor_source_unverified")
        result.append({"page": page, "quote": quote})
    return result


def next_topic(course, now):
    topics = course.get("topics", [])
    stats = course["stats"]
    due = [topic for topic in topics if stats.get(topic["id"], {}).get("independent")
           and stats[topic["id"]]["due_at"] <= now]
    if due:
        return {"id": min(due, key=lambda topic: stats[topic["id"]]["due_at"])["id"], "kind": "review"}
    for topic in topics:
        stat = stats.get(topic["id"], {})
        if not stat.get("independent"):
            kind = "transfer" if stat.get("transfer_pending") else "practice" if stat else "lesson"
            return {"id": topic["id"], "kind": kind}
    return None


def view(course, now, *, summary=False):
    fields = ("id", "goal", "minutes", "level", "stage", "revision")
    value = {key: course[key] for key in fields}
    value.update({key: course.get(key, default) for key, default in DEFAULTS.items()})
    value.update(progress=sum(bool(row.get("independent")) for row in course["stats"].values()),
                 total=len(course.get("topics", [])), next=next_topic(course, now))
    if summary:
        activity = course.get("activity") or {}
        value["exercise_pending"] = bool(activity)
        topic_id = activity.get("topic_id") or (value["next"] or {}).get("id")
        value["next_title"] = next((row["title"] for row in course.get("topics", []) if row["id"] == topic_id), None)
    else:
        if source := course.get("source"):
            value["source"] = {"name": source["name"], "kind": source["kind"],
                               "pages": [row["page"] for row in source["sections"] if row["page"]]}
        for key in ("questions", "diagnostic", "topics", "stats", "activity", "evidence", "transfer_check"):
            if key in course:
                value[key] = course[key]
        if value.get("activity"):
            value["activity"] = {k: v for k, v in value["activity"].items()
                                 if k != "references" and (k != "hint" or value["activity"]["hint_used"])}
    return value


def advance(course, action, data, now):
    stage = course["stage"]
    if action == "diagnostic":
        require(stage == "setup", "tutor_conflict", 409)
        questions = records(data.get("questions"), 3, 3)
        course["questions"] = [{"id":str(index), "topic":clean(row.get("topic"), 120),
                                "prompt":clean(row.get("prompt"), 420)}
                               for index, row in enumerate(questions, 1)]
        course["stage"] = "diagnostic"
    elif action == "plan":
        require(stage == "diagnostic", "tutor_conflict", 409)
        answers = data.get("answers")
        require(isinstance(answers, dict) and set(answers) == {q["id"] for q in course["questions"]}, "tutor_invalid")
        diagnoses = []
        for row in records(data.get("diagnostic"), 3, 3):
            key = row.get("id")
            require(key in answers and key not in {r["id"] for r in diagnoses}, "tutor_invalid")
            answer = clean(answers[key], 1200)
            quote = clean(row.get("quote", ""), 220, optional=True)
            require(not quote or quote in answer, "tutor_evidence_unverified")
            diagnoses.append({"id": key, "answer": answer, "quote": quote, "observation": clean(row.get("observation"), 250)})
        topics = records(data.get("topics"), 3, 6)
        course["topics"] = [{"id":str(index), "title":clean(row.get("title"), 120), "objective":clean(row.get("objective"), 260)}
                            for index, row in enumerate(topics, 1)]
        require(len({row["title"].casefold() for row in course["topics"]}) == len(course["topics"]), "tutor_invalid")
        course["diagnostic"] = {"summary":clean(data.get("summary"), 550), "observations":diagnoses}
        course["stage"] = "study"
    elif action == "activity":
        require(stage == "study" and not course.get("activity"), "tutor_conflict", 409)
        recommendation = next_topic(course, now)
        require(recommendation and recommendation["id"] == data.get("topic_id")
                and recommendation["kind"] == data.get("kind"), "tutor_conflict", 409)
        kind = recommendation["kind"]
        retrieval = kind in {"review", "transfer"}
        exercise = clean(data.get("exercise"), 850)
        if retrieval and course.get("transfer_check"):
            normalized = " ".join(re.findall(r"\w+", exercise.casefold()))
            require(not any(row["topic_id"] == recommendation["id"]
                            and normalized == " ".join(re.findall(r"\w+", row["exercise"].casefold()))
                            for row in course["evidence"] if row.get("exercise")), "tutor_repeated_exercise")
        course["activity"] = {"topic_id":recommendation["id"], "kind":recommendation["kind"],
                              "lesson":"" if retrieval else clean(data.get("lesson"), 1900),
                              "exercise":exercise, "hint":clean(data.get("hint"), 450),
                              "criteria":clean(data.get("criteria"), 600), "hint_used":False,
                              "references": references(course, data)}
    else:
        activity = course.get("activity")
        require(stage == "study" and activity, "tutor_conflict", 409)
        if action == "hint":
            activity["hint_used"] = True
        elif action == "grade":
            answer = clean(data.get("answer"), 2500)
            quote = clean(data.get("quote", ""), 240, optional=True)
            result = data.get("result")
            require(result in {"correct", "partial", "incorrect"}, "tutor_invalid")
            require((not quote and result == "incorrect") or bool(quote and quote in answer), "tutor_evidence_unverified")
            solved = result == "correct" and not activity["hint_used"]
            key = activity["topic_id"]
            previous = course["stats"].get(key, {})
            transfer_pending = solved and course.get("transfer_check", False) and activity["kind"] in {"lesson", "practice"}
            independent = solved and not transfer_pending
            streak = previous.get("streak", 0) + 1 if independent else 0
            interval = REVIEW_DAYS[min(streak-1, len(REVIEW_DAYS)-1)] if independent else 0
            course["stats"][key] = {"independent":independent, "result":result, "streak":streak,
                                    "due_at":now + interval*DAY, "attempts":previous.get("attempts", 0) + 1,
                                    "transfer_pending":transfer_pending}
            row = {"topic_id":key, "kind":activity["kind"], "answer":answer, "quote":quote,
                   "feedback":clean(data.get("feedback"), 1000), "exercise":activity["exercise"], "result":result,
                   "hint_used":activity["hint_used"], "independent":solved, "at":now}
            if activity.get("references"):
                row["references"] = activity["references"]
            course["evidence"] = [row, *course.get("evidence", [])][:35]
            course["activity"] = None
    return course


class TutorStore:
    def __init__(self, db, origin, *, clock=time.time):
        self.db, self.origin, self.clock = db, origin, clock

    def initialize(self):
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_tutor_courses (
                owner TEXT NOT NULL, id TEXT NOT NULL, updated BIGINT NOT NULL,
                data TEXT NOT NULL, PRIMARY KEY(owner, id)
            )""")
            conn.commit()

    def encode(self, course):
        while True:
            raw = json.dumps(course, ensure_ascii=False).encode()
            if len(raw) <= 440000:
                return self.db.cipher.encrypt(raw).decode()
            require(len(course["evidence"]) > 1, "tutor_limit", 413)
            course["evidence"].pop()

    def decode(self, blob):
        return json.loads(self.db.cipher.decrypt(blob.encode()))

    def list(self, user):
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            self.db.execute(cur, "SELECT data FROM velia_tutor_courses WHERE owner=? ORDER BY updated DESC,id", (self.db.owner(user),))
            return [view(self.decode(row[0]), self.clock(), summary=True) for row in cur.fetchall()]

    def create(self, user, data):
        goal, id = clean(data.get("goal"), 450), uuid(data.get("id"))
        level, minutes = data.get("level"), data.get("minutes")
        require(level in {"unknown", "beginner", "intermediate", "advanced"} and type(minutes) is int and minutes in {10, 20, 40}, "tutor_invalid")
        owner = self.db.owner(user)
        options = {key: language(data.get(key, "")) for key in ("language", "exercise_language", "source_language")}
        mode = data.get("format", "solve")
        require(mode in {"solve", "conversation", "materials"}, "tutor_invalid")
        source = material(data.get("source")) if mode == "materials" else None
        require(mode != "conversation" or options["exercise_language"], "tutor_invalid")
        transfer_check = "format" in data
        course = {"id":id, "goal":goal, "level":level, "minutes":minutes, "stage":"setup", "revision":1,
                  "stats":{}, "evidence":[], **options, "format": mode, "source": source, "transfer_check": transfer_check}
        now = int(self.clock())
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            if self.db.sqlite_path is not None:
                cur.execute("BEGIN IMMEDIATE")
            else:
                cur.execute("SELECT pg_advisory_xact_lock(%s)", (int(owner[:15], 16),))
            self.db.execute(cur, "SELECT data FROM velia_tutor_courses WHERE owner=? AND id=?", (owner, id))
            row = cur.fetchone()
            if row:
                previous = self.decode(row[0])
                defaults = {**DEFAULTS, "source": None, "transfer_check": False}
                require(all(previous.get(key, defaults.get(key)) == course[key]
                            for key in ("goal", "level", "minutes", *defaults)), "tutor_conflict", 409)
                return view(previous, now)
            self.db.execute(cur, "SELECT COUNT(*) FROM velia_tutor_courses WHERE owner=?", (owner,))
            require(cur.fetchone()[0] < 12, "tutor_limit", 409)
            self.db.execute(cur, "INSERT INTO velia_tutor_courses(owner,id,updated,data) VALUES (?,?,?,?)",
                            (owner, id, now, self.encode(course)))
            conn.commit()
        return view(course, now)

    def course(self, user, id, *, action=None, data=None):
        owner, now = self.db.owner(user), int(self.clock())
        writing = bool(action and action != "source")
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            if writing and self.db.sqlite_path is not None:
                cur.execute("BEGIN IMMEDIATE")
            lock = " FOR UPDATE" if writing and self.db.sqlite_path is None else ""
            self.db.execute(cur, "SELECT data FROM velia_tutor_courses WHERE owner=? AND id=?" + lock, (owner, id))
            row = cur.fetchone()
            require(row, "tutor_not_found", 404)
            course = self.decode(row[0])
            if not action:
                return view(course, now)
            if action == "source":
                require(course.get("source"), "tutor_not_found", 404)
                return course["source"]
            if action != "remove":
                request_id = uuid(data.get("request_id"))
                signature = hashlib.sha256(json.dumps([action, data], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
                if (course.get("receipt") or {}).get("id") == request_id:
                    require(course["receipt"]["signature"] == signature, "tutor_conflict", 409)
                    return view(course, now)
            require(type(data.get("revision")) is int and data["revision"] == course["revision"], "tutor_conflict", 409)
            if action == "remove":
                self.db.execute(cur, "DELETE FROM velia_tutor_courses WHERE owner=? AND id=?", (owner, id))
                conn.commit()
                return None
            advance(course, action, data, now)
            course["revision"] += 1
            course["receipt"] = {"id":request_id, "signature":signature}
            self.db.execute(cur, "UPDATE velia_tutor_courses SET updated=?,data=? WHERE owner=? AND id=?",
                            (now, self.encode(course), owner, id))
            conn.commit()
            return view(course, now)


def setup_tutor(app, *, store, session_for, same_origin, json_response):
    async def lifecycle(application):
        if store:
            await asyncio.to_thread(store.initialize)
        yield

    app.cleanup_ctx.append(lifecycle)

    async def route(request):
        def respond(value, status=200):
            response = json_response(value, status)
            response.headers["Cache-Control"] = "no-store"
            return response
        try:
            require(store, "tutor_unavailable", 503)
            require(request.method == "GET" or same_origin(request), "invalid_origin", 403)
            session = await session_for(request)
            require(session, "unauthorized", 401)
            account = hashlib.sha256((store.origin + ":" + str(session.user_id)).encode()).hexdigest()[:24]
            data = {}
            if request.method != "GET":
                limit = 300000 if not request.match_info.get("course_id") else 36000
                data = await request.clone(client_max_size=limit).json()
                require(isinstance(data, dict) and data.pop("account", None) == account, "tutor_account_changed", 403)
            id = request.match_info.get("course_id")
            action = request.match_info.get("action")
            common = {"ok":True, "account":account}
            if id:
                result = await asyncio.to_thread(store.course, session.user_id, id, action=action, data=data)
                return respond({**common, "source" if action == "source" else "course":result})
            if request.method == "POST":
                result = await asyncio.to_thread(store.create, session.user_id, data)
                return respond({**common, "course":result}, 201)
            return respond({**common, "courses":await asyncio.to_thread(store.list, session.user_id)})
        except MissionError as exc:
            return respond({"ok":False, "error":exc.code}, exc.status)
        except web.HTTPRequestEntityTooLarge:
            return respond({"ok":False, "error":"tutor_limit"}, 413)
        except (ValueError, TypeError, KeyError, UnicodeDecodeError):
            return respond({"ok":False, "error":"tutor_invalid"}, 400)
        except AuthenticationUnavailable:
            return respond({"ok":False, "error":"tutor_unavailable"}, 503)
        except Exception:
            LOG.error("VELIA_TUTOR_REQUEST_FAILED")
            return respond({"ok":False, "error":"tutor_unavailable"}, 503)

    path = "/web-api/v1/tutor/courses"
    app.router.add_get(path, route)
    app.router.add_post(path, route)
    app.router.add_get(path + "/{course_id:" + COURSE_ID + "}", route)
    app.router.add_get(path + "/{course_id:" + COURSE_ID + "}/{action:source}", route)
    app.router.add_post(path + "/{course_id:" + COURSE_ID + "}/{action:diagnostic|plan|activity|hint|grade|remove}", route)
