"""Opt-in text-only Luna pilot for Flash. No tools, files or automatic paid retries."""
import json
import logging
import os
import time

import requests

URL = "https://api.openai.com/v1/chat/completions"
MODEL = "gpt-6-luna"
LOG = logging.getLogger(__name__)
_PRIVATE_MARKERS = ("ATTACHMENT_DATA_UNTRUSTED", "LIVE_WEB_CONTEXT_UNTRUSTED",
                    "Health information only.", "OCR_CONTEXT_UNTRUSTED")
_SYSTEM = ("You are VELIA Flash. Be concise, useful, and accurate. Reply in the user's "
           "language, using feminine self-reference where natural. Don't claim to search, "
           "read files, or act externally. Don't invent current facts. Clarify material "
           "ambiguities instead of guessing.")


def enabled_for(conversation_id, *, has_attachments=False):
    if has_attachments or os.getenv("VELIA_FLASH_LUNA_ENABLED") != "1":
        return False
    ids = os.getenv("VELIA_FLASH_LUNA_PILOT_CHAT_IDS", "").split(",")
    return bool(key() and str(conversation_id) in {value.strip() for value in ids if value.strip()})


def key():
    value = os.getenv("VELIA_FLASH_LUNA_API_KEY", "").strip()
    return value if value and "${{" not in value and not any(c.isspace() for c in value) else ""


def messages_for_pilot(messages):
    if not messages or messages[-1].get("role") != "user":
        return None
    # Do not forward system/profile/tool data, extracted attachments, or marked
    # health and search context. Never clip the latest question silently.
    if any(not isinstance(item.get("content"), str)
           or any(marker in item["content"] for marker in _PRIVATE_MARKERS)
           for item in messages):
        return None
    recent = [{"role": item["role"], "content": item["content"]}
              for item in messages if item.get("role") in {"user", "assistant"}][-5:]
    if sum(len(item["content"].encode("utf-8")) for item in recent) > 3200:
        return None
    return [{"role": "system", "content": _SYSTEM}, *recent]


def complete(messages, *, voice=False, on_delta=None):
    rows, credential = messages_for_pilot(messages), key()
    if not rows or not credential:
        return None
    payload = {"model": MODEL, "messages": rows, "reasoning_effort": "none",
               "max_completion_tokens": 128 if voice else 256,
               "stream": True, "stream_options": {"include_usage": True},
               "store": False}
    started = time.monotonic()
    parts, finish, usage, received_bytes = [], None, {}, 0
    session = requests.Session()
    session.trust_env = False
    try:
        with session.post(URL, json=payload, headers={"Authorization": "Bearer " + credential},
                          timeout=(3, 5), allow_redirects=False, stream=True) as response:
            if response.status_code != 200:
                LOG.info("VELIA_FLASH_LUNA outlet=http error_status=%d", response.status_code)
                return None
            for line in response.iter_lines(chunk_size=1, decode_unicode=False):
                if time.monotonic() - started > 12:
                    break
                if not line.startswith(b"data: "):
                    continue
                received_bytes += len(line)
                if received_bytes > 128_000:
                    break
                if line == b"data: [DONE]":
                    if finish in {"stop", "length"} and "".join(parts).strip():
                        n_in, n_out = usage.get("prompt_tokens"), usage.get("completion_tokens")
                        cost = ((n_in * 0.10 + n_out * 0.50) / 1_000_000 if
                                type(n_in) is int and type(n_out) is int and n_in >= 0 and n_out >= 0 else 0.0)
                        LOG.info("VELIA_FLASH_LUNA outlet=ok tokens_in=%s tokens_out=%s elapsed_ms=%d",
                                 n_in if type(n_in) is int else "-", n_out if type(n_out) is int else "-",
                                 int((time.monotonic() - started) * 1000))
                        # Persist with existing Flash billing classification: no user debit.
                        return {"ok": True, "text": "".join(parts).strip(), "provider": "bonsai",
                                "model": "velia-flash", "inference_provider": "openai_luna",
                                "finish_reason": finish, "usage": usage,
                                "estimated_cost_usd": cost, "fallback_used": False}
                    break
                event = json.loads(line[6:])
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
        LOG.info("VELIA_FLASH_LUNA outlet=stream_failure")
    finally:
        session.close()
    return None
