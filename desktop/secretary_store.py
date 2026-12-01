"""Owner-scoped secretary profiles, reviewed entries and reply check leases."""
from contextlib import closing
from copy import deepcopy
import json
import time
from uuid import uuid4

from desktop.mission_schema import require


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
