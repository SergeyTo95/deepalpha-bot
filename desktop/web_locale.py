"""Browser UI preference. This is independent of reply language and payments."""
import asyncio
from contextlib import closing
import json
import logging
import re

LANGUAGES = frozenset("ar de en es fr hi id it ja ko nl pl pt ru tr uk vi zh".split())
ALIASES = {"in": "id", "iw": "he"}
DEFAULT = "en"
COOKIE = "velia_site_language"

def normalize_locale(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,4}", value):
        return None
    root = value.lower().split("-")[0]
    root = ALIASES.get(root, root)
    return root if root in LANGUAGES else None

def request_locale(request):
    explicit = normalize_locale(request.cookies.get(COOKIE))
    if explicit:
        return explicit
    candidates = []
    for part in request.headers.get("Accept-Language", "")[:1024].split(",")[:20]:
        tag, sep, weight = part.strip().partition(";")
        lang = normalize_locale(tag.strip())
        if not lang:
            continue
        match = re.fullmatch(r"\s*q\s*=\s*(0(?:\.\d{0,3})?|1(?:\.0{0,3})?)\s*", weight, re.I) if sep else None
        score = float(match[1]) if match else 0.0 if sep else 1.0
        if score > 0:
            candidates.append((score, lang))
    return max(candidates, key=lambda item:item[0])[1] if candidates else DEFAULT

class WebLocaleStore:
    def __init__(self, db):
        self.db = db

    def _key(self, user):
        return "web-locale-v1:" + str(user)

    def read_or_seed(self, user, default):
        key = self._key(user)
        db = self.db
        owner = db.owner(key)
        with closing(db.connect()) as conn, closing(conn.cursor()) as cursor:
            db.execute(cursor, "SELECT encrypted FROM velia_mission_workspace WHERE owner_hash=?", (owner,))
            row = cursor.fetchone()
        if row is not None:
            data = json.loads(db.cipher.decrypt(row[0].encode()))
            value = normalize_locale(data.get("site_locale"))
            if value:
                return value
        return db.transaction(key, lambda doc: doc.setdefault("site_locale", default))

    def save(self, user, value):
        def change(doc):
            doc["site_locale"] = value
            return value
        return self.db.transaction(self._key(user), change)

async def profile_locale(store, request, user):
    default = request_locale(request)
    if store is None:
        return default
    try:
        return await asyncio.to_thread(store.read_or_seed, user, default)
    except Exception:
        logging.getLogger(__name__).warning("VELIA_WEB_LOCALE_READ_UNAVAILABLE")
        return default

def setup_web_locale(app, *, store, session_for, same_origin, account_for, json_response):
    async def set_locale(request):
        if not same_origin(request):
            return json_response({"error":"invalid_origin"}, 403)
        session = await session_for(request)
        if not session:
            return json_response({"error":"unauthorized"}, 401)
        try:
            data = await request.json()
        except (ValueError, UnicodeDecodeError):
            return json_response({"error":"invalid_locale"}, 400)
        value = data.get("site_locale") if isinstance(data, dict) else None
        if not isinstance(data, dict) or set(data) != {"site_locale", "account"} or value != normalize_locale(value) or not value:
            return json_response({"error":"invalid_locale"}, 400)
        if data["account"] != account_for(session):
            return json_response({"error":"account_changed"}, 409)
        if not store:
            return json_response({"error":"locale_unavailable"}, 503)
        try:
            saved = await asyncio.to_thread(store.save, session.user_id, value)
        except Exception:
            return json_response({"error":"locale_unavailable"}, 503)
        return json_response({"ok":True,"site_locale":saved})
    app.router.add_post("/web-api/v1/profile/site-locale", set_locale)
