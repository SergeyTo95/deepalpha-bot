import sqlite3

from desktop.mission_store import MissionStore
from desktop.project_overview import snapshot
from desktop.secretary_store import SecretaryStore


P = "12345678-1111-1111-1111-000000000001"
Q = "12345678-1111-1111-1111-000000000002"
NOW = 1797500000


def make_id(n):
    return f"11111111-1111-1111-1111-{n:012d}"


def test_overview_only_owned_project_and_no_workspace_writes(tmp_path):
    file = str(tmp_path / "mission.db")
    db = MissionStore(sqlite_path=file, session_key="test", clock=lambda: NOW)
    db.initialize()
    secretary = SecretaryStore(db)
    secretary.initialize()

    def seed(doc):
        doc["project_briefs"] = {P: {"decisions": "Обновить проект"}}
        doc["missions"] = [
            {"id": make_id(1), "project": {"id": P}, "status": "running", "lease_until": NOW - 1,
             "title": "Поручение", "updated_at": NOW - 50, "steps": [], "context": "hidden-context", "revision": 1},
            {"id": make_id(2), "project": {"id": P}, "status": "queued", "lease_until": NOW + 30,
             "title": "Запланировано", "steps": [], "revision": 1},
            {"id": make_id(3), "project": {"id": Q}, "status": "completed", "title": "hidden-project", "revision": 1},
        ]

    db.transaction("alice", seed)
    secretary.change("alice", lambda doc: doc["projects"].update({
        P: {"items": {
            make_id(4): {"id": make_id(4), "kind": "task", "title": "Готово", "status": "done",
                         "created_at": NOW - 600, "completed_at": NOW - 2, "mailbox": "hidden-mailbox"},
            make_id(5): {"id": make_id(5), "kind": "reply_watch", "title": "hidden-monitor", "status": "open"},
            make_id(6): {"id": make_id(6), "kind": "task", "title": "Ответить", "owner": "Катя",
                         "next_action": "Сверить сроки", "status": "open", "due_at": NOW + 600},
        }}
    }))
    with sqlite3.connect(file) as conn:
        tables = ["velia_mission_workspace", "velia_secretary_workspace"]
        before = [conn.execute(f"SELECT * FROM {table}").fetchall() for table in tables]
        value = snapshot(db, "alice", P, {"title": "Карточка", "goal": "Доработать"})
        assert value["decisions"] == "Обновить проект"
        assert [entry["status"] for entry in value["open"]] == ["needs_refresh", "open", "queued"]
        assert value["open"][1]["next"] == "Сверить сроки"
        assert value["done"][0]["at"] == NOW - 2
        assert "hidden-" not in str(value)
        other = snapshot(db, "bob", P, {"title": "Тест"})
        assert other["open"] == other["done"] == []
        assert not snapshot(db, "alice", P, {}, False)["includes_project_tasks"]
        after = [conn.execute(f"SELECT * FROM {table}").fetchall() for table in tables]
        assert after == before
