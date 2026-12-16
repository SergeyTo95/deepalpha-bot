"""Read an owned project's existing workspace. No notification flush or writes."""
from contextlib import closing
import json
import re

from desktop.mission_schema import require

MISSION_OPEN = ("awaiting_approval", "waiting_input", "uncertain", "interrupted", "failed",
                "running", "planning", "queued", "paused", "pausing", "draft")
TASK_OPEN = ("open", "needs_check")
ID = re.compile(r"^[a-f0-9-]{36}$")


def short(value, limit):
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def stamp(value):
    return int(value) if type(value) in (int, float) and 0 < value < 4102444800 else None


def report(project_id, passport, missions, secretary, decisions, now):
    open_work, finished = [], []
    for m in missions:
        key = m.get("id")
        if (m.get("project") or {}).get("id") != project_id or not isinstance(key, str) or not ID.fullmatch(key):
            continue
        status = m.get("status")
        entry = {"kind": "mission", "id": key, "title": short(m.get("title"), 140),
                 "due_at": stamp(m.get("due_at")), "at": stamp(m.get("updated_at")), "status": status}
        if not entry["title"]:
            continue
        if status == "completed":
            finished.append(entry)
        elif status in MISSION_OPEN:
            if status in ("running", "planning", "pausing") and (stamp(m.get("lease_until")) or 0) < now:
                entry["status"] = "needs_refresh"
            open_work.append(entry)
    for task in secretary:
        key = task.get("id")
        if task.get("kind") not in ("task", "commitment") or not isinstance(key, str) or not ID.fullmatch(key):
            continue
        status = task.get("status")
        entry = {"kind": "task", "id": key, "title": short(task.get("title"), 140), "due_at": stamp(task.get("due_at")),
                 "at": stamp(task.get("completed_at") or task.get("created_at")), "status": status,
                 "owner": short(task.get("owner"), 90), "next": short(task.get("next_action"), 180)}
        if not entry["title"]:
            continue
        if status == "done":
            finished.append(entry)
        elif status in TASK_OPEN:
            open_work.append(entry)
    attention = {"awaiting_approval", "waiting_input", "uncertain", "failed", "needs_refresh", "interrupted", "needs_check"}
    open_work.sort(key=lambda v: (v["status"] not in attention, v["due_at"] or 4102444800, -(v["at"] or 0)))
    finished.sort(key=lambda v: v["at"] or 0, reverse=True)
    return {"project":{"id":project_id,"title":short(passport.get("title"), 140),
            "goal":short(passport.get("goal"), 260)},
            "decisions":short(decisions, 300), "open":open_work[:6], "done":finished[:3],
            "open_count":len(open_work), "done_count":len(finished), "as_of":int(now)}


def snapshot(store, user, project_id, passport, include_secretary=True):
    """Two bounded SELECTs; no transaction(), lease recovery or delivery hook."""
    owner = store.owner(user)
    with closing(store.connect()) as conn, closing(conn.cursor()) as cur:
        store.execute(cur, "SELECT encrypted FROM velia_mission_workspace WHERE owner_hash=?", (owner,))
        row = cur.fetchone()
        workspace = json.loads(store.cipher.decrypt(row[0].encode())) if row else {"owner":owner}
        require(workspace.get("owner") == owner, "mission_storage_unavailable", 503)
        pocket={}
        if include_secretary:
            store.execute(cur, "SELECT encrypted FROM velia_secretary_workspace WHERE owner_hash=?", (owner,))
            row = cur.fetchone()
            if row:
                saved=json.loads(store.cipher.decrypt(row[0].encode()))
                require(store.owner(saved["user"]) == owner, "mission_storage_unavailable", 503)
                pocket=saved.get("projects",{}).get(project_id,{})
    decisions=workspace.get("project_briefs",{}).get(project_id,{}).get("decisions")
    value=report(project_id, passport, workspace.get("missions",[]), pocket.get("items",{}).values(),
                 decisions, store.clock())
    value["includes_project_tasks"]=include_secretary
    return value
