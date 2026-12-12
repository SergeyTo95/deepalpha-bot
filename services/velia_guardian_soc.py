"""Metadata-only security triage. No chat, request bodies, external API or LLM.
Reports are process-local and observational; existing security policy is unchanged.
"""
import logging
import os
import threading
import time

logger = logging.getLogger(__name__)
_EVENTS = frozenset({"probe_blocked", "auth_rate_limited", "refresh_replay",
                     "device_mismatch", "session_revoked", "agent_access_warning",
                     "tool_policy_denied", "secret_scan_alert"})
_THRESHOLDS = {"probe_blocked": 10, "auth_rate_limited": 5, "refresh_replay": 1,
               "device_mismatch": 3, "session_revoked": 10, "agent_access_warning": 1,
               "tool_policy_denied": 3, "secret_scan_alert": 1}
_ACTIONS = {"probe_blocked": "review_edge_waf", "auth_rate_limited": "review_auth_limits",
            "refresh_replay": "review_session_revocation", "device_mismatch": "review_device_sessions",
            "session_revoked": "review_session_activity", "agent_access_warning": "review_agent_grants",
            "tool_policy_denied": "review_tool_grants", "secret_scan_alert": "review_and_rotate_credentials"}
_LOCK = threading.Lock()
_WINDOW = 60
_bucket = None
_counts = {}
_alerted = set()


def enabled():
    return os.getenv("VELIA_GUARDIAN_SOC_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}


def observe(event, *, timestamp=None):
    """Accept only trusted internal fixed event codes. Alert once per kind/window."""
    if not enabled() or not isinstance(event, str) or event not in _EVENTS:
        return None
    now = time.monotonic() if timestamp is None else float(timestamp)
    bucket = int(now // _WINDOW)
    global _bucket
    with _LOCK:
        if _bucket != bucket:
            _counts.clear()
            _alerted.clear()
            _bucket = bucket
        count = min(_counts.get(event, 0) + 1, 1000000)
        _counts[event] = count
        if count < _THRESHOLDS[event] or event in _alerted:
            return None
        _alerted.add(event)
    result = {"event": event, "count": count, "window_seconds": _WINDOW,
              "severity": "high" if event in {"refresh_replay", "secret_scan_alert"} else "warning",
              "recommendation": _ACTIONS[event]}
    logger.warning("VELIA_GUARDIAN_SOC event=%s count=%d window_seconds=%d severity=%s recommendation=%s",
                   result["event"], count, _WINDOW, result["severity"], result["recommendation"])
    return result


def observe_safely(event):
    try:
        return observe(event)
    except Exception:
        # Observability must not interrupt security enforcement or login.
        return None
