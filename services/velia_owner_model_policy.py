"""Small durable owner policy for Flash. Cannot override deployment/QA gates."""
import logging
import threading
import time
from db.database import get_connection
from services.velia_admin_security_service import ensure_velia_admin_tables, insert_admin_audit, is_admin_user

ROUTES = {"qwen", "luna"}
LOG = logging.getLogger(__name__)
_lock = threading.Lock()
_cache = (0.0, None)


def read_policy():
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = '1500ms'")
            cur.execute("SELECT to_regclass('public.velia_owner_model_policy')")
            if not cur.fetchone()[0]:
                return {route: True for route in ROUTES}
            cur.execute("SELECT route, enabled FROM velia_owner_model_policy")
            values = {route: True for route in ROUTES}
            for route, enabled in cur.fetchall():
                if route in ROUTES:
                    values[route] = enabled is True
            return values
    finally:
        conn.close()


def policy_allows(route):
    global _cache
    if route not in ROUTES:
        return False
    with _lock:
        now = time.monotonic()
        expiry, values = _cache
        if expiry <= now:
            try:
                values = read_policy()
            except Exception:
                LOG.warning("VELIA_OWNER_MODEL_POLICY storage unavailable; cloud disabled")
                values = {}
            _cache = (time.monotonic() + 5, values)
        return values.get(route, False)


def update_policy(owner, route, enabled, *, request_id):
    global _cache
    if not is_admin_user(owner) or route not in ROUTES or type(enabled) is not bool:
        raise ValueError("Invalid owner model change")
    ensure_velia_admin_tables()
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = '3000ms'")
            cur.execute("SELECT pg_advisory_xact_lock(1450731596)")
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_owner_model_policy(
              route TEXT PRIMARY KEY CHECK(route IN ('qwen','luna')),
              enabled BOOLEAN NOT NULL, updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
            cur.execute("SELECT enabled FROM velia_owner_model_policy WHERE route=%s FOR UPDATE", (route,))
            row = cur.fetchone()
            before = row[0] if row else True
            if before != enabled:
                cur.execute("""INSERT INTO velia_owner_model_policy(route,enabled)
                  VALUES (%s,%s) ON CONFLICT(route) DO UPDATE
                  SET enabled=EXCLUDED.enabled,updated_at=NOW()""", (route, enabled))
                insert_admin_audit(cur, admin_user_id=owner, action="owner.model_route",
                    target_type="flash", target_id=route, request_id=request_id,
                    before={"enabled":before}, after={"enabled":enabled}, source="owner_console")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    with _lock:
        _cache = (0.0, None)
