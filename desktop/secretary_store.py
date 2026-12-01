"""Owner-scoped secretary profiles, reviewed entries and reply check leases."""
from contextlib import closing
from copy import deepcopy
import json
import time
from uuid import UUID, uuid4, uuid5

from desktop.mission_schema import require


REPLY_NOTICE_TITLES = {
    "draft": "Черновик напоминания готов",
    "needs_check": "Требуется проверить подключение Gmail",
    "replied": "Получен ответ на письмо",
}


def reply_notice(item, project_id):
    status = item["status"]
    if item["kind"] != "reply" or status not in REPLY_NOTICE_TITLES:
        return None
    if not (item.get("pulse_enabled") or item.get("pulse_id")):
        return None
    event = item.get("pulse_event") or {}
    at = event.get("at") or item.get("checked_at") or item.get("due_at") or item["created_at"]
    return {
        "id": str(uuid5(UUID(item["id"]), "reply:" + status + ":" + str(event.get("revision", 0)))),
        "item_id": item["id"], "kind": "secretary", "secretary_status": status,
        "status": "read" if status == "replied" or event.get("read") or item.get("draft_state") == "saved" else "unread",
        "title": REPLY_NOTICE_TITLES[status], "at": at, "delivery": "off",
        "resource": {"kind": "secretary", "id": project_id + ":" + item["id"]},
    }


def update_reply_event(current, previous, at):
    if current["kind"] == "reply" and current["status"] != previous:
        current["pulse_event"] = {"at": int(at), "revision": current["revision"]}


class SecretaryStore:
    def __init__(self, workspace, *, clock=time.time):
        self.workspace = workspace
        self.clock = clock

    def initialize(self):
        with closing(self.workspace.connect()) as conn, closing(conn.cursor()) as cur:
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_secretary_workspace (
                owner_hash TEXT PRIMARY KEY, encrypted TEXT NOT NULL, next_check BIGINT NOT NULL
            )""")
            cur.execute("CREATE INDEX IF NOT EXISTS velia_secretary_checks ON velia_secretary_workspace(next_check)")
            conn.commit()

    def change(self, user, update):
        owner = self.workspace.owner(user)
        return self._transaction(owner, update, user=str(user))

    def _transaction(self, owner, update, *, user=None, due=None):
        db = self.workspace
        with closing(db.connect()) as conn, closing(conn.cursor()) as cur:
            if db.sqlite_path is not None:
                cur.execute("BEGIN IMMEDIATE")
            lock = " FOR UPDATE" if db.sqlite_path is None else ""
            db.execute(cur, "SELECT encrypted, next_check FROM velia_secretary_workspace WHERE owner_hash=?" + lock, (owner,))
            row = cur.fetchone()
            if row is None:
                if user is None:
                    return None
                doc = {"user": user, "projects": {}}
                initial = db.cipher.encrypt(json.dumps(doc).encode()).decode()
                db.execute(cur, "INSERT INTO velia_secretary_workspace(owner_hash,encrypted,next_check) VALUES (?,?,0) ON CONFLICT(owner_hash) DO NOTHING", (owner, initial))
                db.execute(cur, "SELECT encrypted, next_check FROM velia_secretary_workspace WHERE owner_hash=?" + lock, (owner,))
                row = cur.fetchone()
            if due is not None and not 0 < row[1] <= due:
                return None
            doc = json.loads(db.cipher.decrypt(row[0].encode()))
            require(db.owner(doc["user"]) == owner, "secretary_unavailable", 503)
            previous = json.dumps(doc, ensure_ascii=False)
            result = update(doc)
            encoded = json.dumps(doc, ensure_ascii=False)
            require(len(encoded.encode()) <= 1024 * 1024, "secretary_full", 413)
            if encoded != previous:
                next_check = min((item["next_check"] for project in doc["projects"].values()
                                  for item in project["items"].values() if item.get("next_check")), default=0)
                db.execute(cur, "UPDATE velia_secretary_workspace SET encrypted=?, next_check=? WHERE owner_hash=?",
                           (db.cipher.encrypt(encoded.encode()).decode(), next_check, owner))
            conn.commit()
            return deepcopy(result)

    def pulse_snapshot(self, user):
        db = self.workspace
        owner = db.owner(user)
        with closing(db.connect()) as conn, closing(conn.cursor()) as cur:
            db.execute(cur, "SELECT encrypted FROM velia_secretary_workspace WHERE owner_hash=?", (owner,))
            row = cur.fetchone()
        if row is None:
            return {"attention": [], "notifications": [], "legacy": {}}
        doc = json.loads(db.cipher.decrypt(row[0].encode()))
        require(db.owner(doc["user"]) == owner, "secretary_unavailable", 503)
        items, notices, legacy = [], [], {}
        for project_id, project in doc["projects"].items():
            for item in project["items"].values():
                kind, status = item["kind"], item["status"]
                notice = reply_notice(item, project_id)
                if notice:
                    notices.append(notice)
                ref = {"kind": "secretary", "id": project_id + ":" + item["id"]}
                if kind == "reply" and item.get("pulse_id"):
                    legacy[item["pulse_id"]] = ref
                if status == "open" and item.get("due_at") or kind == "reply" and (
                    status == "needs_check" or status == "draft" and item.get("draft_state") != "saved"
                ):
                    if notice:
                        notice_id = notice["id"]
                    else:
                        notice_id = None
                    items.append({
                        "id": item["id"], "kind": kind, "status": status, "title": item["title"],
                        "due_at": item.get("due_at"), "resource": ref, "pulse_id": item.get("pulse_id"),
                        "notice_id": notice_id, "project_id": project_id, "project_title": project.get("title"),
                        "draft_state": item.get("draft_state"),
                    })
        notices.sort(key=lambda notice: notice["at"], reverse=True)
        return {"attention": items, "notifications": notices[:100], "legacy": legacy}

    def read_pulse_notice(self, user, id):
        # The transactional lookup also protects an updated event from a stale click.
        def mark(doc):
            for project_id, project in doc["projects"].items():
                for item in project["items"].values():
                    notice = reply_notice(item, project_id)
                    if notice and notice["id"] == id:
                        item.setdefault("pulse_event", {})["read"] = True
                        return True
            return False

        return self._transaction(self.workspace.owner(user), mark)

    def next_due(self):
        with closing(self.workspace.connect()) as conn, closing(conn.cursor()) as cur:
            cur.execute("SELECT MIN(next_check) FROM velia_secretary_workspace WHERE next_check > 0")
            return cur.fetchone()[0]

    def claim(self):
        now = int(self.clock())
        with closing(self.workspace.connect()) as conn, closing(conn.cursor()) as cur:
            self.workspace.execute(cur, """SELECT owner_hash FROM velia_secretary_workspace
                WHERE next_check > 0 AND next_check <= ? ORDER BY next_check LIMIT 8""", (now,))
            owners = [row[0] for row in cur.fetchall()]

        def claim_item(doc):
            for project_id, project in doc["projects"].items():
                for key, item in project["items"].items():
                    if 0 < item.get("next_check", 0) <= now:
                        item["next_check"] = now + 180
                        item["check_lease"] = uuid4().hex
                        return doc["user"], project_id, key, item
            return None

        return [lease for owner in owners if (lease := self._transaction(owner, claim_item, due=now)) is not None]
