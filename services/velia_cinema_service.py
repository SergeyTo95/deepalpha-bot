"""Owner-scoped, revisioned Cinema projects. No automatic generation or billing."""
import json
import os
import uuid

from db.database import get_connection
from services.velia_cinema_plan import (
    CinemaError, MAX_SCRIPT, identifier, normalize_penshot,
    render_key, shot_spec, stages, text,
)


def enabled():
    return os.getenv("VELIA_CINEMA_ENABLED", "").strip().lower() in ("1", "true", "yes", "on")


def authorized(user_id):
    # Owner-only canary; never silently grant ordinary users experimental access.
    return enabled() and str(user_id) == os.getenv("ADMIN_ID", "").strip()


def _schema(cur):
    cur.execute("""
        CREATE TABLE IF NOT EXISTS velia_cinema_projects (
          project_id TEXT PRIMARY KEY,
          user_id BIGINT NOT NULL,
          title TEXT NOT NULL,
          script TEXT NOT NULL,
          revision INTEGER NOT NULL DEFAULT 1,
          plan_json TEXT NOT NULL DEFAULT '{}',
          renders_json TEXT NOT NULL DEFAULT '{}',
          updated_at TIMESTAMP NOT NULL DEFAULT NOW()
        )
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS velia_cinema_owner_idx ON velia_cinema_projects (user_id, updated_at DESC)")


def _row(row):
    if row is None:
        raise CinemaError("cinema_project_not_found", 404)
    def val(key, index):
        return row[key] if isinstance(row, dict) else row[index]
    plan = json.loads(val("plan_json", 4))
    renders = json.loads(val("renders_json", 5))
    script = val("script", 2)
    return {"id": val("project_id", 0), "title": val("title", 1), "script": script,
            "revision": int(val("revision", 3)), "plan": plan, "renders": renders,
            "stages": stages(script, plan, renders)}


_COLUMNS = "project_id,title,script,revision,plan_json,renders_json"


def _select(cur, user_id, project_id, lock=False):
    cur.execute("SELECT " + _COLUMNS + " FROM velia_cinema_projects WHERE project_id=%s AND user_id=%s" +
                (" FOR UPDATE" if lock else ""), (identifier(project_id), int(user_id)))
    return _row(cur.fetchone())


def _operation(fn):
    conn = get_connection()
    cur = conn.cursor()
    try:
        _schema(cur)
        result = fn(cur)
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def list_projects(user_id):
    def run(cur):
        cur.execute("SELECT " + _COLUMNS + " FROM velia_cinema_projects WHERE user_id=%s ORDER BY updated_at DESC LIMIT 25", (int(user_id),))
        return [{"id": p["id"], "title": p["title"], "revision": p["revision"], "stages": p["stages"]}
                for p in map(_row, cur.fetchall())]
    return _operation(run)


def create_project(user_id, payload):
    title = text(payload.get("title", ""), 160, True)
    script = text(payload.get("script", ""), MAX_SCRIPT, True)
    project_id = str(uuid.uuid4())
    def run(cur):
        cur.execute("INSERT INTO velia_cinema_projects(project_id,user_id,title,script) VALUES(%s,%s,%s,%s)",
                    (project_id, int(user_id), title, script))
        return _select(cur, user_id, project_id)
    return _operation(run)


def get_project(user_id, project_id):
    return _operation(lambda cur: _select(cur, user_id, project_id))


def _check_revision(project, revision):
    if type(revision) is not int or project["revision"] != revision:
        raise CinemaError("cinema_revision_conflict", 409)


def replace_script(user_id, project_id, payload):
    script = text(payload.get("script", ""), MAX_SCRIPT, True)
    def run(cur):
        project = _select(cur, user_id, project_id, True)
        _check_revision(project, payload.get("revision"))
        cur.execute("""UPDATE velia_cinema_projects
            SET script=%s, revision=revision+1, plan_json='{}', renders_json='{}', updated_at=NOW()
            WHERE project_id=%s AND user_id=%s""", (script, project_id, int(user_id)))
        return _select(cur, user_id, project_id)
    return _operation(run)


def import_plan(user_id, project_id, payload):
    plan = normalize_penshot(payload.get("result"))
    def run(cur):
        project = _select(cur, user_id, project_id, True)
        _check_revision(project, payload.get("revision"))
        cur.execute("""UPDATE velia_cinema_projects
            SET plan_json=%s, revision=revision+1, renders_json='{}', updated_at=NOW()
            WHERE project_id=%s AND user_id=%s""", (json.dumps(plan, ensure_ascii=False), project_id, int(user_id)))
        return _select(cur, user_id, project_id)
    return _operation(run)


def _write_renders(cur, project, user_id):
    cur.execute("""UPDATE velia_cinema_projects SET renders_json=%s, updated_at=NOW()
                   WHERE project_id=%s AND user_id=%s AND revision=%s""",
                (json.dumps(project["renders"], ensure_ascii=False), project["id"], int(user_id), project["revision"]))


def prepare_render(user_id, project_id, shot_id, payload):
    """Record exact user-approved request before handing off to existing Studio.
    Repeat uses the same idempotency key; a changed request requires new revision.
    """
    from services.velia_studio_service import get_session, studio_enabled
    from services.velia_studio_video_worker_service import self_hosted_media_active
    if not self_hosted_media_active():
        raise CinemaError("cinema_self_hosted_worker_required", 503)
    if not studio_enabled():
        raise CinemaError("studio_disabled", 503)
    session_id = identifier(payload.get("session_id"))
    session = get_session(int(user_id), session_id)
    if not session or session.get("mode") != "video":
        raise CinemaError("cinema_video_session_required", 404)
    ref = payload.get("reference_asset_id")
    if ref is not None:
        identifier(ref)
        from services.velia_studio_service import _load_refs, _reference_ids
        _load_refs(int(user_id), session_id, _reference_ids([ref]))
    def run(cur):
        project = _select(cur, user_id, project_id, True)
        _check_revision(project, payload.get("revision"))
        from services.velia_cinema_cast import bound_reference
        canonical = bound_reference(project["plan"], identifier(shot_id), session_id)
        shot = next(s for s in project["plan"]["shots"] if s["id"] == shot_id)
        binding = project["plan"].get("casting", {}).get(shot.get("first_frame_asset_id"), {})
        frame = project["plan"].get("scene_frames", {}).get(shot_id, {})
        if frame.get("status") == "running":
            raise CinemaError("cinema_scene_frame_pending",409)
        if frame.get("status") == "ready" and frame.get("session_id") != session_id:
            raise CinemaError("cinema_cast_session_conflict",409)
        if binding.get("status") == "ready" and not canonical:
            raise CinemaError("cinema_cast_session_conflict", 409)
        if canonical and ref and canonical != ref:
            raise CinemaError("cinema_cast_reference_conflict", 409)
        resolved = canonical or ref
        if resolved:
            from services.velia_studio_service import _load_refs
            _load_refs(int(user_id), session_id, [resolved])
        spec = shot_spec(project["plan"], identifier(shot_id), resolved)
        key = render_key(project_id, project["revision"], shot_id, session_id, resolved)
        old = project["renders"].get(shot_id)
        if old and old["request_id"] != key:
            raise CinemaError("cinema_render_request_conflict", 409)
        if not old:
            project["renders"][shot_id] = {"request_id": key, "session_id": session_id,
                                            "status": "requested"}
            _write_renders(cur, project, user_id)
        return project["revision"], key, spec
    return _operation(run)


def record_generation(user_id, project_id, revision, shot_id, key, generation):
    def run(cur):
        project = _select(cur, user_id, project_id, True)
        if project["revision"] != revision:
            return False  # keep old media in ordinary Studio, not the new film
        render = project["renders"].get(shot_id)
        if not render or render["request_id"] != key:
            return False
        if generation:
            render["generation_id"] = generation.get("id")
            render["status"] = generation.get("status", "requested")
        _write_renders(cur, project, user_id)
        return True
    return _operation(run)


def render_shot(user_id, project_id, shot_id, payload):
    from services.velia_studio_video_worker_service import self_hosted_media_active
    revision, key, spec = prepare_render(user_id, project_id, shot_id, payload)
    if not self_hosted_media_active():
        raise CinemaError("cinema_self_hosted_worker_required", 503)
    # Serialize the submit path across service processes without a paid-provider fallback.
    # Existing Studio unique request IDs and ownership checks still apply.
    from services.velia_studio_recovery_service import generation_for_client_request
    from services.velia_studio_video_worker_service import generate_self_hosted_studio_video_turn
    lock_conn = get_connection()
    lock_cur = lock_conn.cursor()
    locked = False
    try:
        lock_cur.execute("SELECT pg_try_advisory_lock(hashtext(%s)) AS acquired", (key,))
        row = lock_cur.fetchone()
        locked = bool(row["acquired"] if isinstance(row, dict) else row[0])
        if not locked:
            raise CinemaError("cinema_render_busy", 409)
        existing = generation_for_client_request(int(user_id), payload["session_id"], key)
        if existing:
            result = {"generation": existing, "duplicate": True}
        else:
            _check_revision(get_project(user_id, project_id), revision)
            result = generate_self_hosted_studio_video_turn(
                user_id=int(user_id), session_id=payload["session_id"], client_request_id=key,
                prompt=spec["prompt"], reference_ids=spec["reference_asset_ids"], duration_seconds=5)
    finally:
        try:
            if locked:
                lock_conn.rollback()
                lock_cur.execute("SELECT pg_advisory_unlock(hashtext(%s))", (key,))
                lock_conn.commit()
        finally:
            lock_cur.close()
            lock_conn.close()
    attached = record_generation(user_id, project_id, revision, shot_id, key, result.get("generation"))
    return {"generation": result.get("generation"), "duplicate": bool(result.get("duplicate")), "attached": attached}


def refresh_project(user_id, project_id):
    """Recover status after restart through existing user-scoped generation lookup."""
    from services.velia_studio_recovery_service import generation_for_client_request
    project = get_project(user_id, project_id)
    for shot_id, render in project["renders"].items():
        if render["status"] in ("completed", "error"):
            continue
        generation = generation_for_client_request(int(user_id), render["session_id"], render["request_id"])
        if generation:
            record_generation(user_id, project_id, project["revision"], shot_id, render["request_id"], generation)
    return get_project(user_id, project_id)
