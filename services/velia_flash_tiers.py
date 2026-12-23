"""Signed-in ordinary text Flash: subscription routing, no automatic paid retry."""
import json
import logging
import os
import re
import threading
import time
import requests
from services.velia_owner_model_policy import policy_allows

LOG = logging.getLogger(__name__)
PAID = frozenset({"plus", "pro", "max"})
CLOUD_MODELS = ("velia-flash:qwen", "velia-flash:luna")
PRIVATE_MARKERS = (
    "ATTACHMENT_DATA_UNTRUSTED", "ATTACHMENT DATA — UNTRUSTED",
    "LIVE_WEB_CONTEXT_UNTRUSTED", "OCR_CONTEXT_UNTRUSTED", "Health information only.",
    "VELIA / AGENTIX BUSINESS BUILDER", "[BEGIN_ATTACHMENT",
)
SYSTEM = (
    "You are VELIA Flash, a helpful female AI assistant. Answer in the user's language, "
    "use feminine self-reference where appropriate, be accurate, concise and useful. "
    "Ask a focused question if ambiguity materially changes the answer. "
    "Do not invent current facts or claim access to tools, files or external actions."
)
SLOTS = threading.BoundedSemaphore(6)


def enabled():
    return os.getenv("VELIA_FLASH_TIER_ROUTING_ENABLED", "").strip() == "1"


def enabled_for(conversation_id):
    if not enabled():
        return False
    if os.getenv("VELIA_FLASH_TIER_PUBLIC_ENABLED", "").strip() == "1":
        return True
    ids = {value.strip() for value in os.getenv("VELIA_FLASH_TIER_QA_CHAT_IDS", "").split(",") if value.strip()}
    return str(conversation_id) in ids


def plan_for_user(user_id):
    """Use the same server-side commercial and Creem sources as economy/me."""
    from services.velia_mobile_commercial_service import commercial_state_for_user
    from services.velia_creem_billing import BillingStore, RANK
    from datetime import datetime, timezone
    try:
        mobile = commercial_state_for_user(int(user_id))
        if not mobile.get("ok"):
            return None
        creem = BillingStore().state(int(user_id))
        plans = [mobile["account"], creem]
        active = []
        for account in plans:
            plan = account.get("plan_code")
            if plan not in PAID:
                continue
            expiry = account.get("subscription_until")
            if not isinstance(expiry, datetime):
                expiry = datetime.fromisoformat(str(expiry).replace("Z", "+00:00"))
            if expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=timezone.utc)
            if expiry > datetime.now(timezone.utc):
                active.append(plan)
        return max(active, key=lambda p: RANK[p]) if active else "free"
    except Exception:
        LOG.warning("VELIA_FLASH_TIER entitlement_unavailable")
        return None


def credential(name):
    value = os.getenv(name, "").strip()
    return value if value and "${{" not in value and not any(c.isspace() for c in value) else ""


def configuration(plan):
    if plan in PAID:
        key = credential("VELIA_FLASH_LUNA_API_KEY")
        return ("luna", "https://api.openai.com/v1/chat/completions", "gpt-6-luna", key, .10, .50) if key else None
    if plan != "free":
        return None
    key = credential("VELIA_FLASH_QWEN_API_KEY")
    host = os.getenv("VELIA_FLASH_QWEN_WORKSPACE_HOST", "").strip().lower()
    scope = os.getenv("VELIA_FLASH_QWEN_SCOPE", "").strip().lower()
    # No client-controlled endpoint, no implicit region or price assumptions.
    if not key or not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,80}\.eu-central-1\.maas\.aliyuncs\.com", host):
        return None
    if scope not in {"global", "eu"}:
        return None
    rates = (.029, .287) if scope == "global" else (.10, .40)
    return ("qwen", "https://" + host + "/compatible-mode/v1/chat/completions",
            "qwen3.5-flash", key, *rates)


def prompt(messages):
    if not messages or messages[-1].get("role") != "user":
        return None
    if any(not isinstance(m.get("content"), str) or any(marker in m["content"] for marker in PRIVATE_MARKERS)
           for m in messages):
        return None
    return [{"role": "system", "content": SYSTEM}, *[
        {"role": m["role"], "content": m["content"]}
        for m in messages if m.get("role") in {"user", "assistant"}]]


def complete(plan, messages, *, output_limit, on_delta=None):
    cfg, rows = configuration(plan), prompt(messages)
    if not cfg or not rows or not policy_allows(cfg[0]) or not SLOTS.acquire(blocking=False):
        return None
    route, url, model, key, in_rate, out_rate = cfg
    payload = {"model": model, "messages": rows, "stream": True,
               "stream_options": {"include_usage": True}}
    if route == "luna":
        payload.update(reasoning_effort="none", max_completion_tokens=output_limit, store=False)
    else:
        payload.update(enable_thinking=False, max_tokens=output_limit)
    session = requests.Session()
    session.trust_env = False
    started = time.monotonic()
    parts, finish, usage, size = [], None, {}, 0
    try:
        with session.post(url, json=payload, headers={"Authorization": "Bearer " + key},
                          timeout=(4, 15), allow_redirects=False, stream=True) as response:
            if response.status_code != 200:
                LOG.info("VELIA_FLASH_TIER route=%s status=%s", route, response.status_code)
                return None
            for line in response.iter_lines(chunk_size=1, decode_unicode=False):
                if time.monotonic() - started > 60:
                    break
                if not line.startswith(b"data:"):
                    continue
                size += len(line)
                if size > 2_000_000:
                    break
                data = line[5:].strip()
                if data == b"[DONE]":
                    if finish not in {"stop", "length"} or not "".join(parts).strip():
                        break
                    n_in, n_out = usage.get("prompt_tokens"), usage.get("completion_tokens")
                    cost = ((n_in * in_rate + n_out * out_rate) / 1_000_000
                            if n_in is not None and n_out is not None else None)
                    LOG.info("VELIA_FLASH_TIER route=%s outcome=complete in=%s out=%s cost=%s elapsed_ms=%d",
                             route, n_in, n_out, cost, int((time.monotonic()-started)*1000))
                    return {"ok": True, "text": "".join(parts).strip(), "provider": "bonsai",
                            "model": "velia-flash:" + route, "usage": usage, "finish_reason": finish,
                            "estimated_cost_usd": cost, "fallback_used": False}
                event = json.loads(data)
                if event.get("error"):
                    break
                if isinstance(event.get("usage"), dict):
                    usage = {k: event["usage"][k] for k in ("prompt_tokens", "completion_tokens", "total_tokens")
                             if type(event["usage"].get(k)) is int and event["usage"][k] >= 0}
                for choice in event.get("choices") or ():
                    piece = (choice.get("delta") or {}).get("content")
                    if isinstance(piece, str) and (parts or piece.strip()):
                        parts.append(piece)
                        if on_delta is not None:
                            on_delta(piece)
                    if choice.get("finish_reason"):
                        finish = choice["finish_reason"]
    except (requests.RequestException, ValueError, TypeError, AttributeError):
        LOG.info("VELIA_FLASH_TIER route=%s outcome=stream_failure", route)
    finally:
        session.close()
        SLOTS.release()
    return None
