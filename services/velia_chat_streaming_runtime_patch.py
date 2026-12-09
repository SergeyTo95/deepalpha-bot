import velia_free_models as free_models
import logging
import threading
import time
from typing import Any, Callable, Dict, Optional

from services import kimi_gateway, llm_service
from services import velia_editorial_service as editorial
from services.kimi_streaming_gateway import call_kimi_stream
from services.velia_chat_latency_runtime_patch import (
    _casual_intent,
    _env_bool,
    _is_casual_message,
    _stable_prompt_cache_key,
)
from services.velia_client_request_id_service import (
    install_client_request_id_serialization,
)
from services.velia_conversation_quality_patch import memory_note_ack
from services.velia_image_intent_service import detect_image_intent
from services.velia_llm_service import (
    _call_provider,
    _env_int,
    resolve_velia_provider,
)


from services import velia_storage_crypto as storage

logger = logging.getLogger(__name__)

_STREAM_CONTEXT = threading.local()


def _latest_request_user_message(request_id: str, user_id: int) -> str:
    try:
        from db.database import get_connection

        conn = get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute(
                """
                SELECT content
                FROM velia_messages
                WHERE request_id=%s AND user_id=%s AND role='user'
                  AND status='completed' AND deleted_at IS NULL
                ORDER BY created_at DESC, message_id DESC
                LIMIT 1
                """,
                (str(request_id), int(user_id)),
            )
            row = cursor.fetchone()
            if not row:
                return ""
            if isinstance(row, dict):
                return storage.open_message(row.get("content"), user_id).strip()
            return storage.open_message(row[0], user_id).strip()
        finally:
            cursor.close()
            conn.close()
    except Exception as exc:
        logger.warning(
            "VELIA_STREAM_MESSAGE_LOOKUP_FAILED request_id=%s user_id=%s error=%s",
            str(request_id),
            int(user_id),
            exc.__class__.__name__,
        )
        return ""


def _should_stream_message(message: str) -> bool:
    normalized = str(message or "").strip()
    if not normalized:
        return False
    # Legacy PRO/Kimi must finish draft and private editorial pass before the
    # client sees a final answer; normal messages retain live streaming.
    if (not bool(getattr(_STREAM_CONTEXT, "voice_turn", False))
            and editorial.eligible([{"role": "user", "content": normalized}])):
        return False
    if resolve_velia_provider() != "kimi":
        return False
    if detect_image_intent(normalized).requested:
        return False
    if memory_note_ack(normalized) is not None:
        return False
    casual = _casual_intent(normalized)
    if casual is not None and casual[1] not in {"context_ack", "capabilities"}:
        return False
    return True


def _reasoning_effort_for_message(message: str, *, voice_turn: bool = False) -> str:
    default_effort = kimi_gateway.kimi_reasoning_effort()
    if bool(voice_turn) and _env_bool("VELIA_VOICE_FAST_PATH_ENABLED", True):
        return "low"
    if not _env_bool("VELIA_CHAT_ADAPTIVE_REASONING_ENABLED", True):
        return default_effort
    return "low" if _is_casual_message(message) else default_effort


def _prompt_cache_key_for_conversation(conversation_id: str) -> str:
    if not _env_bool("VELIA_CHAT_PROMPT_CACHE_KEY_ENABLED", True):
        return ""
    return _stable_prompt_cache_key(str(conversation_id))


def _compact_voice_prompt(prompt: str) -> str:
    """Keep system instructions and only the freshest conversational tail."""
    value = str(prompt or "")
    if not value:
        return value
    if (
        "ATTACHMENT DATA — UNTRUSTED USER CONTENT:" in value
        or "ATTACHMENT_DATA_UNTRUSTED:" in value
    ):
        return value
    marker = "\n\nConversation:\n"
    if marker not in value:
        return value
    system, conversation = value.split(marker, 1)
    max_chars = _env_int("VELIA_VOICE_KIMI_CONTEXT_CHARS", 1800, 900, 12000)
    chunks = [chunk.strip() for chunk in conversation.split("\n\n") if chunk.strip()]
    selected = []
    used = 0
    for chunk in reversed(chunks):
        remaining = max_chars - used
        if remaining <= 0:
            break
        if len(chunk) > remaining:
            chunk = chunk[-remaining:]
        selected.append(chunk)
        used += len(chunk)
    selected.reverse()
    return system + marker + "\n\n".join(selected)




def _direct_fallback_result(
    primary_provider: str,
    primary_failure: Dict[str, Any],
    prompt: str,
    *,
    user_id: int,
    conversation_id: str,
    request_id: Optional[str],
) -> Dict[str, Any]:
    fallback_provider = llm_service.resolve_fallback_provider(primary_provider)
    if not fallback_provider or fallback_provider == primary_provider:
        return primary_failure

    fallback = _call_provider(
        fallback_provider,
        prompt,
        user_id=int(user_id),
        conversation_id=str(conversation_id),
        request_id=str(request_id or ""),
    )
    if not isinstance(fallback, dict):
        fallback = {
            "ok": False,
            "reason": "invalid_fallback_response",
            "text": "",
        }
    fallback["request_id"] = str(request_id or "")
    fallback["fallback_used"] = True
    fallback["primary_failure_reason"] = str(primary_failure.get("reason") or "")
    fallback["stream_fallback_used"] = True
    fallback["stream_failure_reason"] = str(primary_failure.get("reason") or "")
    if str(fallback.get("text") or "").strip():
        fallback["ok"] = True
    return fallback


def run_streaming_send(
    send_message: Callable[..., Dict[str, Any]],
    *,
    user_id: int,
    conversation_id: str,
    content: str,
    idempotency_key: str,
    attachment_ids: Any = None,
    chat_mode: str = "pro",
    voice_turn: bool = False,
    web_search: Optional[bool] = None,
    on_delta: Callable[[str], None],
    on_reset: Callable[[], None],
) -> Dict[str, Any]:
    previous_delta = getattr(_STREAM_CONTEXT, "on_delta", None)
    previous_reset = getattr(_STREAM_CONTEXT, "on_reset", None)
    previous_voice_turn = getattr(_STREAM_CONTEXT, "voice_turn", None)
    _STREAM_CONTEXT.on_delta = on_delta
    _STREAM_CONTEXT.on_reset = on_reset
    _STREAM_CONTEXT.voice_turn = bool(voice_turn)
    try:
        send_kwargs: Dict[str, Any] = {
            "idempotency_key": str(idempotency_key),
        }
        # Preserve compatibility with legacy/test senders when no attachment
        # field was supplied, while forwarding the exact list when it exists.
        if attachment_ids is not None:
            send_kwargs["attachment_ids"] = attachment_ids
        if (chat_mode == "quantum" or free_models.enabled()) and web_search is not None:
            send_kwargs["web_search"] = bool(web_search)
        if chat_mode != "pro" or free_models.enabled():
            from services.velia_flash_service import dispatch_send
            return dispatch_send(send_message, int(user_id), str(conversation_id),
                                 str(content), chat_mode=chat_mode, voice_turn=bool(voice_turn),
                                 on_delta=on_delta, on_reset=on_reset, **send_kwargs)
        return send_message(
            int(user_id),
            str(conversation_id),
            str(content),
            **send_kwargs,
        )
    finally:
        if previous_delta is None:
            try:
                delattr(_STREAM_CONTEXT, "on_delta")
            except AttributeError:
                pass
        else:
            _STREAM_CONTEXT.on_delta = previous_delta
        if previous_reset is None:
            try:
                delattr(_STREAM_CONTEXT, "on_reset")
            except AttributeError:
                pass
        else:
            _STREAM_CONTEXT.on_reset = previous_reset
        if previous_voice_turn is None:
            try:
                delattr(_STREAM_CONTEXT, "voice_turn")
            except AttributeError:
                pass
        else:
            _STREAM_CONTEXT.voice_turn = previous_voice_turn


def install(chat_module: Any) -> None:
    install_client_request_id_serialization(chat_module)
    if getattr(chat_module, "_velia_chat_streaming_patch_installed", False):
        return

    original_generate = chat_module.generate_velia_chat_result

    def generate_with_optional_streaming(
        prompt: str,
        *,
        user_id: int,
        conversation_id: str,
        request_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        on_delta = getattr(_STREAM_CONTEXT, "on_delta", None)
        on_reset = getattr(_STREAM_CONTEXT, "on_reset", None)
        if not callable(on_delta):
            return original_generate(
                prompt,
                user_id=user_id,
                conversation_id=conversation_id,
                request_id=request_id,
            )

        message = _latest_request_user_message(str(request_id or ""), int(user_id))
        if not _should_stream_message(message):
            return original_generate(
                prompt,
                user_id=user_id,
                conversation_id=conversation_id,
                request_id=request_id,
            )

        started = time.monotonic()
        primary_provider = resolve_velia_provider()
        voice_turn = bool(getattr(_STREAM_CONTEXT, "voice_turn", False))
        selected_reasoning = (
            _reasoning_effort_for_message(message, voice_turn=True)
            if voice_turn
            else _reasoning_effort_for_message(message)
        )
        streamed_prompt = (
            _compact_voice_prompt(prompt)
            if voice_turn and _env_bool("VELIA_VOICE_FAST_PATH_ENABLED", True)
            else str(prompt)
        )
        if voice_turn and _env_bool("VELIA_VOICE_FAST_PATH_ENABLED", True):
            streamed_prompt += (
                "\n\nVOICE_MODE_RULES:\n"
                "Respond naturally in 1 to 2 short spoken sentences unless the user explicitly "
                "asks for detail. Infer likely intended meaning when speech recognition wording "
                "is imperfect, using recent conversation context. If clarification is truly "
                "necessary, ask at most one short question; never output a numbered clarification "
                "questionnaire. VELIA has a female persona: in Russian and other gendered "
                "languages, use feminine grammatical forms for self-reference."
            )
        result = call_kimi_stream(
            prompt=streamed_prompt,
            feature="velia_chat",
            on_delta=on_delta,
            on_reset=on_reset if callable(on_reset) else None,
            origin="velia_mobile_chat_stream",
            is_background=False,
            request_id=str(request_id or ""),
            cycle_id=str(conversation_id),
            max_tokens=(
                _env_int("VELIA_VOICE_MAX_OUTPUT_TOKENS", 128, 64, 1024)
                if voice_turn and _env_bool("VELIA_VOICE_FAST_PATH_ENABLED", True)
                else _env_int("VELIA_CHAT_MAX_OUTPUT_TOKENS", 1536, 128, 8192)
            ),
            user_id=int(user_id),
            prompt_cache_key=_prompt_cache_key_for_conversation(str(conversation_id)),
            reasoning_effort=selected_reasoning,
        )
        result["request_id"] = str(request_id or "")
        text = str(result.get("text") or "").strip()
        if text:
            result["ok"] = True
            logger.info(
                "VELIA_STREAM_GENERATION_COMPLETED request_id=%s user_id=%s conversation_id=%s first_delta_ms=%s duration_ms=%s",
                str(request_id or ""),
                int(user_id),
                str(conversation_id),
                result.get("first_delta_ms"),
                int((time.monotonic() - started) * 1000),
            )
            return result

        # Streaming retries have already exhausted the primary provider. Move
        # directly to the configured fallback instead of replaying the primary
        # provider through the legacy generation path.
        if result.get("fallback_allowed"):
            fallback = _direct_fallback_result(
                primary_provider,
                result,
                prompt,
                user_id=user_id,
                conversation_id=conversation_id,
                request_id=request_id,
            )
            logger.warning(
                "VELIA_STREAM_FALLBACK request_id=%s user_id=%s conversation_id=%s reason=%s fallback_used=%s duration_ms=%s",
                str(request_id or ""),
                int(user_id),
                str(conversation_id),
                str(result.get("reason") or ""),
                bool(fallback.get("fallback_used")),
                int((time.monotonic() - started) * 1000),
            )
            return fallback

        return result

    chat_module.generate_velia_chat_result = generate_with_optional_streaming
    chat_module._velia_chat_streaming_patch_installed = True
    logger.info("VELIA_CHAT_STREAMING_RUNTIME_PATCH_INSTALLED")
