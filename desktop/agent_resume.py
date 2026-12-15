"""Single explicitly saved, encrypted Velia Agent card per account."""
import asyncio
from contextlib import closing
import json
from threading import Lock
import time

from aiohttp import web

FIELDS = {"goal": 480, "found": 720, "next": 480, "excluded": 480}


def normalize_card(value):
    if not isinstance(value, dict) or set(value) != set(FIELDS):
        raise ValueError("invalid_resume_card")
    clean = {}
    for key, limit in FIELDS.items():
        text = value[key]
        if not isinstance(text, str) or len(text) > limit or "\0" in text:
            raise ValueError("invalid_resume_card")
        text.encode("utf-8")  # reject lone surrogates
        clean[key] = text.strip()
    if not clean["goal"]:
        raise ValueError("invalid_resume_card")
    return clean


class AgentResumeStore:
    def __init__(self, workspace, clock=time.time):
        self.workspace = workspace
        self.clock = clock
        self._ready = False
        self._lock = Lock()

    def _init(self):
        if self._ready:
            return
        with self._lock:
            if self._ready:
                return
            with closing(self.workspace.connect()) as conn, closing(conn.cursor()) as cur:
                cur.execute("CREATE TABLE IF NOT EXISTS velia_agent_resume (owner_hash TEXT PRIMARY KEY, encrypted TEXT NOT NULL)")
                conn.commit()
            self._ready = True

    def access(self, user_id, action, card=None):
        if action not in {"read", "save", "clear"}:
            raise ValueError("invalid_resume_action")
        self._init()
        owner = self.workspace.owner(user_id)
        sql = self.workspace.execute
        cipher = self.workspace.cipher
        with closing(self.workspace.connect()) as conn, closing(conn.cursor()) as cur:
            if action == "save":
                result = {**normalize_card(card), "saved_at": int(self.clock())}
                envelope = {"kind": "agent_resume_v1", "owner": owner, "card": result}
                sealed = cipher.encrypt(json.dumps(envelope, ensure_ascii=False).encode("utf-8")).decode()
                sql(cur, "INSERT INTO velia_agent_resume (owner_hash, encrypted) VALUES (?, ?) "
                    "ON CONFLICT(owner_hash) DO UPDATE SET encrypted=excluded.encrypted", (owner, sealed))
                conn.commit()
                return result
            if action == "clear":
                sql(cur, "DELETE FROM velia_agent_resume WHERE owner_hash=?", (owner,))
                conn.commit()
                return None
            sql(cur, "SELECT encrypted FROM velia_agent_resume WHERE owner_hash=?", (owner,))
            row = cur.fetchone()
            if row is None:
                return None
            value = json.loads(cipher.decrypt(row[0].encode()))
            if value.get("owner") != owner or value.get("kind") != "agent_resume_v1":
                raise ValueError("invalid_resume_record")
            return value["card"]


def setup_agent_resume(app, *, store, session_for, same_origin, account_for, json_response, auth_unavailable):
    def answer(error, status):
        return json_response({"ok": False, "error": error}, status)

    async def route(request):
        if not same_origin(request):
            return answer("invalid_origin", 403)
        try:
            session = await session_for(request)
        except auth_unavailable:
            return answer("authentication_unavailable", 503)
        if not session:
            return answer("unauthorized", 401)
        try:
            data = await request.clone(client_max_size=16384).json()
            if not isinstance(data, dict) or data.get("action") not in ("read", "save", "clear"):
                raise ValueError
            action = data["action"]
            if set(data) != ({"action", "account", "card"} if action == "save" else {"action", "account"}):
                raise ValueError
            if data["account"] != account_for(session):
                return answer("account_changed", 409)
            card = normalize_card(data["card"]) if action == "save" else None
        except (TypeError, ValueError, web.HTTPRequestEntityTooLarge):
            return answer("invalid_resume_card", 400)
        if store is None:
            return answer("resume_storage_unavailable", 503)
        try:
            result = await asyncio.to_thread(store.access, session.user_id, action, card)
        except Exception:  # Keep private card content out of application logs.
            return answer("resume_storage_unavailable", 503)
        response = json_response({"ok": True, "card": result})
        response.headers["Cache-Control"] = "no-store"
        return response

    app.router.add_post("/web-api/v1/voice/agent/resume", route)
