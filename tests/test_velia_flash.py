import json
import os
import uuid
from types import SimpleNamespace

import pytest
import requests

from services import velia_flash_service as flash
from services import velia_flash_context_engine as context_engine
from services import velia_chat_service as chat
from services import velia_attachment_chat_runtime_patch as attachment
from services import velia_chat_streaming_runtime_patch as streaming
from services import velia_plugin_router
from services import velia_plugin_service
from services.velia_mobile_streaming_service import _stream_send_kwargs
from velia_request_understanding import REQUEST_UNDERSTANDING, clarification_content, restoration_content, interpreted_content


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setenv("VELIA_FLASH_ENABLED", "true")
    monkeypatch.setenv("VELIA_FLASH_API_KEY", "unit-test-credential")
    monkeypatch.setenv("VELIA_FLASH_BASE_URL", "http://bonsai.railway.internal:8080")
    monkeypatch.setenv("VELIA_CHAT_ENABLED", "true")
    monkeypatch.delenv("VELIA_CHAT_BETA_USER_IDS", raising=False)


def test_default_unavailable_and_invalid_mode_never_calls_paid(monkeypatch):
    monkeypatch.delenv("VELIA_FLASH_ENABLED", raising=False)
    def paid(*args, **kwargs):
        pytest.fail("paid provider reached from Flash")
    for mode in ["flash", "invalid", None, True]:
        assert not flash.dispatch_send(paid, 1, "c", "hello", chat_mode=mode)["ok"]


@pytest.mark.parametrize("url", ["http://public.example", "https://u:p@public.example",
                                "https://public.example/path", "https://public.example?key=x"])
def test_endpoint_rejects_unsafe_or_ambiguous_configuration(enabled, monkeypatch, url):
    monkeypatch.setenv("VELIA_FLASH_BASE_URL", url)
    assert not flash.available()


def test_pro_preserves_legacy_sender():
    calls = []
    result = flash.dispatch_send(lambda *a, **k: calls.append((a, k)) or {"ok": True},
                                 7, "conv", "hello", idempotency_key="request-123")
    assert result["ok"]
    assert calls == [((7, "conv", "hello"), {"idempotency_key": "request-123"})]


class Response:
    status_code = 200
    def __init__(self, payload):
        self.payload = payload
        self.content = json.dumps(payload).encode()
    def json(self):
        return self.payload
    def close(self):
        pass


class Session:
    def __init__(self, failure=None):
        self.headers = {}
        self.calls = []
        self.failure = failure
        self.trust_env = True
    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if url.endswith("/apply-template"):
            return Response({"prompt": "rendered chat"})
        if url.endswith("/tokenize"):
            return Response({"tokens": [1, 2, 3]})
        if self.failure:
            raise self.failure
        return Response({"choices": [{"message": {"content": "391"}, "finish_reason": "stop"}],
                         "usage": {"prompt_tokens": 30, "completion_tokens": 3}})
    def close(self):
        pass


def test_flash_profile_survives_voice_history_and_does_not_leak(enabled, monkeypatch):
    from services import velia_user_profile_service as profiles
    monkeypatch.setenv("VELIA_VOICE_FAST_PATH_ENABLED", "true")
    monkeypatch.setattr(profiles, "get_user_profile_context", lambda uid, **kwargs: f"USER_PROFILE_JSON=profile-{uid}")
    session = Session()
    monkeypatch.setattr(flash.requests, "Session", lambda: session)
    with flash._request_context(7, True):
        assert flash.generate([{"role": "user", "content": "Спасибо"}])["ok"]
        payload = next(kwargs["json"] for url, kwargs in session.calls if url.endswith("/v1/chat/completions"))
        assert "profile-7" in payload["messages"][0]["content"]
        assert "profile-7" not in payload["messages"][1]["content"]
        with pytest.raises(RuntimeError), flash._request_context(8, False):
            assert flash._VOICE_CONTEXT.user_context.endswith("profile-8")
            raise RuntimeError("test")
        assert flash._VOICE_CONTEXT.user_context.endswith("profile-7")
    assert not hasattr(flash._VOICE_CONTEXT, "user_context")
    assert not hasattr(flash._VOICE_CONTEXT, "enabled")


def test_flash_profile_failure_preserves_verified_identity(monkeypatch):
    from services import velia_user_profile_service as profiles
    monkeypatch.setenv("ADMIN_ID", "7")
    def unavailable(uid, **kwargs):
        raise RuntimeError("private profile text must not be logged")
    monkeypatch.setattr(profiles, "get_user_profile_context", unavailable)
    with flash._request_context(7, True):
        assert '"project_owner":true' in flash._VOICE_CONTEXT.user_context


def test_real_template_budget_and_free_result(enabled, monkeypatch):
    session = Session()
    monkeypatch.setattr(flash.requests, "Session", lambda: session)
    result = flash.generate([{"role": "user", "content": "17*23"}])
    assert result["text"] == "391"
    assert result["estimated_cost_usd"] == 0
    assert result["provider"] == "bonsai" and not result["fallback_used"]
    assert session.trust_env is False
    assert all(not kwargs["allow_redirects"] for _, kwargs in session.calls)
    assert session.calls[-1][1]["json"]["chat_template_kwargs"] == {"enable_thinking": False}
    assert session.calls[-1][1]["json"]["thinking_budget_tokens"] == 0
    assert session.calls[-1][1]["json"]["reasoning_format"] == "deepseek"
    assert session.calls[-1][1]["json"]["max_tokens"] == 768


def test_native_flash_uses_shared_understanding_without_editing_user_text(enabled, monkeypatch):
    session = Session()
    monkeypatch.setattr(flash.requests, "Session", lambda: session)
    question = "Испраь app.py, не меняй порт 8080 и строку «0,5 TON»."
    assert flash.generate([{"role": "user", "content": question}])["ok"]
    sent = session.calls[-1][1]["json"]["messages"]
    assert REQUEST_UNDERSTANDING in sent[0]["content"]
    assert sent[1:] == [{"role": "user", "content": question}]


def test_native_resolved_spelling_generates_instead_of_returning_a_prepared_question(enabled, monkeypatch):
    session = Session()
    monkeypatch.setattr(flash.requests, "Session", lambda: session)
    question = "Объясни revnue и оставь 0.5 TON"
    start = question.index("revnue")
    content = restoration_content(question, [start, start + len("revnue")], "revenue")
    result = flash.generate([{"role": "user", "content": content}])
    assert result["ok"] and not result.get("prepared_clarification")
    assert session.calls[-1][0].endswith("/v1/chat/completions")
    assert session.calls[-1][1]["json"]["messages"][-1]["content"] == question.replace("revnue", "revenue")
    assert content.startswith(question)


@pytest.mark.parametrize("with_attachments", [False, True])
def test_pro_prompt_renders_repairs_without_rewriting_storage(monkeypatch, with_attachments):
    question = "Объясни revnue и оставь 0.5 TON"
    start = question.index("revnue")
    raw = restoration_content(question, [start, start + len("revnue")], "revenue")
    rows = [{"role": "user", "content": raw, "attachment_context": "attachment literal revnue"}]
    cursor = SimpleNamespace(execute=lambda *a, **k: None, fetchall=lambda: rows, close=lambda: None)
    conn = SimpleNamespace(cursor=lambda *a, **k: cursor, close=lambda: None)
    monkeypatch.setattr(chat, "get_connection", lambda: conn)
    monkeypatch.setattr(attachment, "get_connection", lambda: conn)
    prompt = (attachment._build_prompt_with_attachments(chat, 7, "c") if with_attachments
        else chat._build_prompt(7, "c"))
    assert question.replace("revnue", "revenue") in prompt
    assert REQUEST_UNDERSTANDING in prompt
    assert raw not in prompt and rows[0]["content"] == raw
    if with_attachments:
        assert "attachment literal revnue" in prompt


def test_browser_provided_native_sources_do_not_trigger_another_search(enabled, monkeypatch):
    monkeypatch.setattr(flash, "web_search_available", lambda: True)
    def unexpected_search(*args, **kwargs):
        pytest.fail("Browser-provided sources triggered another interpretation/search")
    monkeypatch.setattr(velia_plugin_router, "resolve_live_plugin_context", unexpected_search)
    content = "Вопрос" + flash._LIVE_WEB_CONTEXT_MARKER + "Серверные источники"
    messages = [{"role": "user", "content": content}]
    assert flash._with_live_context(messages, 7) == messages


@pytest.mark.parametrize("candidate", ["", "гистамин, апноэ"])
def test_native_flash_persists_the_same_complete_question_without_another_model_call(enabled, monkeypatch, candidate):
    def unexpected_session():
        pytest.fail("Clarification unexpectedly reached a provider")
    monkeypatch.setattr(flash.requests, "Session", unexpected_session)
    question = "У меня гестамин эпное и астма"
    fragment = "гестамин эпное"
    start = question.index(fragment)
    deltas = []
    result = flash.generate([{"role": "user", "content": clarification_content(question, [start, start+len(fragment)], candidate)}],
        request_id="clarification-123", on_delta=deltas.append)
    assert result["ok"] and result["prepared_clarification"]
    expected = ("Правильно ли я поняла: «гестамин» — это «гистамин», а «эпное» — «апноэ»?" if candidate
        else "Уточните, пожалуйста, что вы имеете в виду под «гестамин эпное»?")
    assert result["text"] == "".join(deltas) == expected
    assert result["usage"]["total_tokens"] == 0 and not result["fallback_used"]


@pytest.mark.parametrize("fragment,candidate", [("флумпенсор", ""), ("гестамин эпное", "гистамин, апноэ")])
def test_native_pro_stream_persists_the_same_question_without_a_paid_call(monkeypatch, fragment, candidate):
    question = "Что означает " + fragment + "?"
    start = question.index(fragment)
    encoded = clarification_content(question, [start, start + len(fragment)], candidate)
    def unexpected_provider(*args, **kwargs):
        pytest.fail("Prepared clarification reached a paid provider")
    module = SimpleNamespace(generate_velia_chat_result=unexpected_provider)
    monkeypatch.setattr(streaming, "install_client_request_id_serialization", lambda module: None)
    monkeypatch.setattr(streaming, "_latest_request_user_message", lambda *args: encoded)
    monkeypatch.setattr(streaming, "resolve_velia_provider", lambda: "kimi")
    deltas = []
    monkeypatch.setattr(streaming._STREAM_CONTEXT, "on_delta", deltas.append, raising=False)
    streaming.install(module)
    result = module.generate_velia_chat_result("unused prompt", user_id=7, conversation_id="c", request_id="r")
    expected = ("Правильно ли я поняла: «гестамин» — это «гистамин», а «эпное» — «апноэ»?" if candidate
        else "Уточните, пожалуйста, что вы имеете в виду под «флумпенсор»?")
    assert result["text"] == "".join(deltas) == expected
    assert result["prepared_clarification"] and result["usage"]["total_tokens"] == 0


def test_native_pro_prompt_retains_user_correction_and_literal_constraints(monkeypatch):
    question = "Нет, Ubuntu. Испраь app.py, но не меняй порт 8080 и «0,5 TON»."
    class Cursor:
        def execute(self, *args):
            pass
        def fetchall(self):
            return [{"role": "user", "content": question},
                {"role": "assistant", "content": "Ты используешь Windows."}]
        def close(self):
            pass
    class Connection:
        def cursor(self, **kwargs):
            return Cursor()
        def close(self):
            pass
    monkeypatch.setattr(chat, "get_connection", Connection)
    prompt = chat._build_prompt(7, "test-conversation")
    assert REQUEST_UNDERSTANDING in prompt
    assert "ASSISTANT: Ты используешь Windows." in prompt
    assert prompt.endswith("USER: " + question)


class StreamResponse(Response):
    def iter_lines(self, chunk_size=512, decode_unicode=False):
        events = [
            'data: {"choices":[{"delta":{"content":"Hel"},"finish_reason":null}]}',
            'data: {"choices":[{"delta":{"content":"lo"},"finish_reason":"stop"}],"usage":{"prompt_tokens":3,"completion_tokens":2,"total_tokens":5}}',
            "data: [DONE]",
        ]
        return iter(events)


class StreamSession(Session):
    def post(self, url, **kwargs):
        if not url.endswith("/v1/chat/completions"):
            return super().post(url, **kwargs)
        self.calls.append((url, kwargs))
        assert kwargs["stream"] is True
        return StreamResponse({})


def test_flash_stream_forwards_incremental_deltas(enabled, monkeypatch):
    session = StreamSession()
    monkeypatch.setattr(flash.requests, "Session", lambda: session)
    deltas = []
    result = flash.generate(
        [{"role": "user", "content": "Say hello"}],
        on_delta=deltas.append,
    )
    assert result["ok"]
    assert result["text"] == "Hello"
    assert deltas == ["Hel", "lo"]
    assert result["usage"]["total_tokens"] == 5
    assert session.calls[-1][1]["json"]["thinking_budget_tokens"] == 0
    assert session.calls[-1][1]["json"]["stream_options"]["include_usage"] is True


class Utf8StreamResponse(Response):
    # Mirrors a provider that sends UTF-8 SSE without declaring charset.
    # requests would otherwise be free to treat text/* as ISO-8859-1.
    encoding = "ISO-8859-1"

    def iter_lines(self, chunk_size=512, decode_unicode=False):
        events = [
            "data: " + json.dumps(
                {"choices": [{"delta": {"content": "Привет! "}, "finish_reason": None}]},
                ensure_ascii=False,
            ),
            "data: " + json.dumps(
                {
                    "choices": [{"delta": {"content": "Чем могу помочь?"}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 3, "completion_tokens": 5, "total_tokens": 8},
                },
                ensure_ascii=False,
            ),
            "data: [DONE]",
        ]
        assert decode_unicode is False
        return iter(event.encode("utf-8") for event in events)


class Utf8StreamSession(StreamSession):
    def post(self, url, **kwargs):
        if not url.endswith("/v1/chat/completions"):
            return super().post(url, **kwargs)
        self.calls.append((url, kwargs))
        assert kwargs["stream"] is True
        return Utf8StreamResponse({})


def test_flash_stream_decodes_utf8_cyrillic_from_raw_sse_bytes(enabled, monkeypatch):
    session = Utf8StreamSession()
    monkeypatch.setattr(flash.requests, "Session", lambda: session)
    deltas = []
    result = flash.generate(
        [{"role": "user", "content": "привет"}],
        on_delta=deltas.append,
    )
    assert result["ok"]
    assert result["text"] == "Привет! Чем могу помочь?"
    assert deltas == ["Привет! ", "Чем могу помочь?"]
    assert result["usage"]["total_tokens"] == 8


def test_flash_stream_recovers_once_with_reset_on_same_provider(enabled, monkeypatch):
    calls = []
    responses = [
        flash.error("flash_provider_error", "recover-1"),
        {
            "ok": True,
            "text": "Привет! Чем могу помочь?",
            "provider": "bonsai",
            "model": "velia-flash",
            "request_id": "recover-1",
            "usage": {"total_tokens": 8},
            "estimated_cost_usd": 0.0,
            "fallback_used": False,
            "finish_reason": "stop",
        },
    ]

    def generate_once(messages, *, request_id="", on_delta=None):
        calls.append({"request_id": request_id, "streaming": callable(on_delta)})
        return responses[len(calls) - 1]

    monkeypatch.setattr(flash, "_generate_once", generate_once)
    deltas = []
    resets = []
    result = flash.generate(
        [{"role": "user", "content": "привет"}],
        request_id="recover-1",
        on_delta=deltas.append,
        on_reset=lambda: resets.append(True),
    )

    assert result["ok"]
    assert result["provider"] == "bonsai"
    assert result["estimated_cost_usd"] == 0.0
    assert not result["fallback_used"]
    assert result["stream_recovered"] is True
    assert result["stream_failure_reason"] == "flash_provider_error"
    assert resets == [True]
    assert deltas == ["Привет! Чем могу помочь?"]
    assert calls == [
        {"request_id": "recover-1", "streaming": True},
        {"request_id": "recover-1", "streaming": False},
    ]


@pytest.mark.parametrize("events", [
    ['data: {"choices":[{"delta":{"content":"Incomplete"},"finish_reason":null}]}'],
    ['data: {"choices":[{"delta":{"content":"Incomplete"},"finish_reason":null}]}',
     'data: [DONE]'],
    ['data: {"error":{"message":"inference failed"}}'],
])
def test_flash_stream_does_not_accept_truncated_or_failed_response(enabled, monkeypatch, events):
    monkeypatch.setattr(StreamResponse, "iter_lines", lambda *a, **k: iter(events))
    monkeypatch.setattr(flash.requests, "Session", StreamSession)
    assert not flash.generate([{"role": "user", "content": "hi"}], on_delta=lambda _: None)["ok"]


def test_flash_stream_blocks_reasoning_tag_split_across_chunks(enabled, monkeypatch):
    events = ['data: ' + json.dumps({"choices": [{"delta": {"content": piece}}]})
              for piece in ["<th", "ink>", "private reasoning"]]
    monkeypatch.setattr(StreamResponse, "iter_lines", lambda *a, **k: iter(events))
    monkeypatch.setattr(flash.requests, "Session", StreamSession)
    deltas = []
    result = flash.generate([{"role": "user", "content": "hi"}], on_delta=deltas.append)
    assert not result["ok"]
    assert not deltas


def test_provider_failure_does_not_retry_or_fallback(enabled, monkeypatch):
    session = Session(requests.Timeout())
    monkeypatch.setattr(flash.requests, "Session", lambda: session)
    result = flash.generate([{"role": "user", "content": "hi"}])
    assert result["reason"] == "flash_timeout"
    assert len(session.calls) == 3
    assert not result["fallback_used"]


@pytest.mark.parametrize("token_count", [769, 5000])
def test_context_overflow_never_generates(enabled, monkeypatch, token_count):
    session = Session()
    original = session.post
    def post(url, **kwargs):
        if url.endswith("/tokenize"):
            return Response({"tokens": list(range(token_count))})
        return original(url, **kwargs)
    monkeypatch.setattr(session, "post", post)
    monkeypatch.setattr(flash.requests, "Session", lambda: session)
    result = flash.generate([{"role": "user", "content": "very large input"}])
    assert result["reason"] == "flash_context_too_long"
    assert not any(url.endswith("completions") for url, _ in session.calls)


def test_live_web_context_is_shrunk_to_fit_real_token_budget(enabled, monkeypatch):
    class BudgetAwareSession(Session):
        def post(self, url, **kwargs):
            self.calls.append((url, kwargs))
            if url.endswith("/apply-template"):
                rendered = kwargs["json"]["messages"][-1]["content"]
                return Response({"prompt": rendered})
            if url.endswith("/tokenize"):
                rendered = kwargs["json"]["content"]
                return Response({"tokens": list(range(150 + len(rendered) // 2))})
            return Response({
                "choices": [{"message": {"content": "Свежая новость"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 500, "completion_tokens": 5},
            })

    session = BudgetAwareSession()
    monkeypatch.setattr(flash.requests, "Session", lambda: session)
    original = (
        "найди новости Анталии на сегодня"
        + flash._LIVE_WEB_CONTEXT_MARKER
        + "SOURCE 1\n"
        + ("x" * 1800)
    )

    result = flash.generate([{"role": "user", "content": original}])

    assert result["ok"], result
    completion = next(
        kwargs["json"] for url, kwargs in session.calls
        if url.endswith("/v1/chat/completions")
    )
    final_user = completion["messages"][-1]["content"]
    assert final_user.startswith("найди новости Анталии на сегодня" + flash._LIVE_WEB_CONTEXT_MARKER)
    assert len(final_user) < len(original)
    assert "Live web context shortened to fit Flash" in final_user


def test_stream_keeps_flash_selection_before_provider_chain(monkeypatch):
    calls = []
    monkeypatch.setattr(flash, "dispatch_send", lambda *a, **k: calls.append(k) or {"ok": True})
    kwargs = _stream_send_kwargs({"chat_mode": "flash"}, user_id=1, conversation_id="c",
                                content="hi", idempotency_key="request-123")
    assert streaming.run_streaming_send(lambda: pytest.fail("paid sender"),
        **kwargs, on_delta=lambda _: None, on_reset=lambda: None)["ok"]
    assert calls[0]["chat_mode"] == "flash"
    assert callable(calls[0]["on_reset"])


@pytest.fixture
def postgres_chat(monkeypatch):
    dsn = os.getenv("VELIA_FLASH_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Dedicated PostgreSQL required; exercised in Flash CI")
    import psycopg2
    schema = "flash_test_" + uuid.uuid4().hex
    admin = psycopg2.connect(dsn)
    admin.autocommit = True
    with admin.cursor() as cursor:
        cursor.execute('CREATE SCHEMA "' + schema + '"')
    def connect():
        return psycopg2.connect(dsn, options="-c search_path=" + schema)
    monkeypatch.setattr(chat, "get_connection", connect)
    monkeypatch.setattr(attachment, "get_connection", connect)
    chat.ensure_velia_chat_tables()
    proxy = SimpleNamespace(**vars(chat))
    proxy._velia_attachment_chat_patch_installed = False
    attachment.install(proxy)
    monkeypatch.setattr(chat, "_attachment_persistence_send", proxy._attachment_persistence_send,
                        raising=False)
    try:
        yield proxy, connect
    finally:
        with admin.cursor() as cursor:
            cursor.execute('DROP SCHEMA "' + schema + '" CASCADE')
        admin.close()


def test_postgres_flash_owner_quota_idempotency_and_zero_paid_path(enabled, monkeypatch, postgres_chat):
    proxy, connect = postgres_chat
    monkeypatch.setenv("VELIA_FLASH_USER_DAILY_LIMIT", "1")
    def paid(*args, **kwargs):
        pytest.fail("paid route reached")
    proxy._budget_error = paid
    proxy._build_prompt = paid
    proxy.generate_velia_chat_result = paid
    calls = []
    def generate(messages, **kwargs):
        calls.append(messages)
        return {"ok": True, "text": "Flash answer", "provider": "bonsai", "model": "velia-flash",
                "estimated_cost_usd": 0.0, "usage": {}, "request_id": kwargs["request_id"]}
    monkeypatch.setattr(flash, "generate", generate)
    conversation = chat.create_conversation(77)
    cid = conversation["id"]
    first = flash.dispatch_send(paid, 77, cid, "Write a Python function", chat_mode="flash",
                                idempotency_key="flash-turn-1")
    assert first["ok"], first
    assert first["assistant_message"]["chat_mode"] == "flash"
    again = flash.dispatch_send(paid, 77, cid, "Write a Python function", chat_mode="flash",
                                idempotency_key="flash-turn-1")
    assert again["ok"] and again["duplicate"] and len(calls) == 1
    assert chat._daily_usage_snapshot(77)["user_messages"] == 0
    limited = flash.dispatch_send(paid, 77, cid, "second", chat_mode="flash",
                                  idempotency_key="flash-turn-2")
    assert limited["error"] == "flash_daily_user_limit_exceeded"
    denied = flash.dispatch_send(paid, 78, cid, "other owner", chat_mode="flash",
                                 idempotency_key="flash-turn-3")
    assert denied["error"] == "conversation_not_found"
    with connect() as conn, conn.cursor() as cursor:
        cross_mode = chat._existing_request_result(cursor, user_id=77, conversation_id=cid,
                                                   idempotency_key="flash-turn-1")
        assert cross_mode["error"] == "idempotency_mode_mismatch"
        cursor.execute("SELECT estimated_cost_usd FROM velia_messages WHERE role='assistant'")
        assert float(cursor.fetchone()[0]) == 0.0


def test_flash_capabilities_enable_web_and_attachments_only_when_configured(enabled, monkeypatch):
    monkeypatch.setenv("VELIA_FLASH_WEB_SEARCH_ENABLED", "true")
    monkeypatch.setenv("WEB_SEARCH_PROVIDER", "serper")
    monkeypatch.setenv("WEB_SEARCH_API_KEY", "search-key")
    monkeypatch.setenv("VELIA_FLASH_ATTACHMENTS_ENABLED", "true")
    monkeypatch.setenv("VELIA_FILE_ANALYST_ENABLED", "true")

    capability = flash.public_capability()

    assert capability["chat_flash"] is True
    assert capability["chat_flash_web_search"] is True
    assert capability["chat_flash_attachments"] is True


def test_flash_live_context_is_bounded_and_attached_only_to_latest_user(enabled, monkeypatch):
    monkeypatch.setenv("VELIA_FLASH_WEB_SEARCH_ENABLED", "true")
    monkeypatch.setenv("WEB_SEARCH_PROVIDER", "serper")
    monkeypatch.setenv("WEB_SEARCH_API_KEY", "search-key")
    monkeypatch.setenv("VELIA_FLASH_WEB_CONTEXT_CHARS", "500")
    monkeypatch.setattr(
        velia_plugin_router,
        "resolve_live_plugin_context",
        lambda user_id, message: {
            "ok": True,
            "used": ["web_search"],
            "context": "[1] Result\nFresh fact\nhttps://example.test/result",
            "sources": [{"title": "Result", "url": "https://example.test/result"}],
            "errors": [],
        },
    )
    monkeypatch.setattr(
        velia_plugin_service,
        "plugin_context_for_prompt",
        lambda result: "SOURCE " + ("x" * 900),
    )

    original = [
        {"role": "user", "content": "older"},
        {"role": "assistant", "content": "reply"},
        {"role": "user", "content": "найди свежие данные"},
    ]
    packed = flash._with_live_context(original, 7)

    assert packed[0]["content"] == "older"
    assert packed[1]["content"] == "reply"
    assert packed[2]["content"].startswith("найди свежие данные\n\nLIVE_WEB_CONTEXT_UNTRUSTED:")
    assert len(packed[2]["content"].split("LIVE_WEB_CONTEXT_UNTRUSTED:\n", 1)[1]) == 500
    assert original[2]["content"] == "найди свежие данные"


def test_flash_build_prompt_includes_attachment_description_without_raw_bytes(enabled, monkeypatch):
    monkeypatch.setenv("VELIA_FLASH_ATTACHMENTS_ENABLED", "true")
    monkeypatch.setenv("VELIA_FILE_ANALYST_ENABLED", "true")
    monkeypatch.setenv("VELIA_FLASH_WEB_SEARCH_ENABLED", "false")

    class Cursor:
        def __init__(self):
            self.query = ""
        def execute(self, query, params):
            self.query = query
        def fetchall(self):
            return [{
                "role": "user",
                "content": "Что на фото?",
                "attachment_context": '[BEGIN_ATTACHMENT name="screen.png" mime="image/png"]\n'
                                      "На изображении окно приложения с ошибкой 404.\n"
                                      "[END_ATTACHMENT]",
            }]
        def close(self):
            pass

    cursor = Cursor()
    class Connection:
        def close(self):
            pass

    fake_chat = SimpleNamespace(
        get_connection=lambda: Connection(),
        _dict_cursor=lambda conn: cursor,
        _row_value=lambda row, key, index, default=None: row.get(key, default),
    )

    messages = flash.build_prompt(fake_chat, 7, "conversation-1")

    assert len(messages) == 1
    assert "ATTACHMENT_DATA_UNTRUSTED" in messages[0]["content"]
    assert "ошибкой 404" in messages[0]["content"]
    assert "velia_message_attachments" in cursor.query


def test_voice_fast_path_is_short_and_feminine(enabled, monkeypatch):
    session = Session()
    monkeypatch.setattr(flash.requests, "Session", lambda: session)
    monkeypatch.setenv("VELIA_VOICE_FAST_PATH_ENABLED", "true")
    flash._VOICE_CONTEXT.enabled = True
    try:
        result = flash.generate([{"role": "user", "content": "Как дела?"}])
    finally:
        try:
            delattr(flash._VOICE_CONTEXT, "enabled")
        except AttributeError:
            pass

    assert result["ok"] is True
    completion = next(
        kwargs["json"] for url, kwargs in session.calls
        if url.endswith("/v1/chat/completions")
    )
    system = completion["messages"][0]["content"]
    assert completion["max_tokens"] == 128
    assert "female AI assistant" in system
    assert "'поняла'" in system
    assert "1 to 2 short spoken sentences" in system
    assert "Never use a numbered clarification questionnaire" in system


def test_context_engine_preserves_latest_user_and_compacts_old_turns():
    important = (
        "Старая задача по backend.\n"
        + ("обычный лог " * 80)
        + "\nВажно: не меняй порт 8080 и URL https://example.test/api/v1.\n"
        + ("хвост " * 80)
    )
    latest = "Теперь проверь только последний шаг и ничего не меняй."
    messages = [
        {"role": "user", "content": important},
        {"role": "assistant", "content": "Подробный ответ " + ("данные " * 120)},
        {"role": "user", "content": "Промежуточный вопрос"},
        {"role": "assistant", "content": "Промежуточный ответ"},
        {"role": "user", "content": latest},
    ]

    compacted, stats = context_engine.compact_history(
        messages,
        preserve_recent=2,
        old_message_chars=240,
        old_total_chars=720,
    )

    assert len(compacted) == len(messages)
    assert compacted[-1]["content"] == latest
    assert stats["output_chars"] < stats["input_chars"]
    assert stats["compacted_messages"] >= 2
    assert "8080" in compacted[0]["content"]
    assert "https://example.test/api/v1" in compacted[0]["content"]


def test_context_engine_reduces_old_attachment_payload_without_touching_recent():
    marker = "\n\nATTACHMENT_DATA_UNTRUSTED:\n"
    old = "Что на файле?" + marker + ("row=42 repeated payload\n" * 120)
    recent = "Используй именно число 42 из предыдущего файла."
    messages = [
        {"role": "user", "content": old},
        {"role": "assistant", "content": "В файле было число 42."},
        {"role": "user", "content": recent},
    ]

    compacted, stats = context_engine.compact_history(
        messages,
        preserve_recent=1,
        old_message_chars=220,
        old_total_chars=440,
    )

    assert marker in compacted[0]["content"]
    assert len(compacted[0]["content"]) < len(old)
    assert compacted[-1]["content"] == recent
    assert stats["output_chars"] < stats["input_chars"]


def test_native_flash_context_engine_keeps_more_turns_but_sends_less_text(enabled, monkeypatch):
    session = Session()
    monkeypatch.setattr(flash.requests, "Session", lambda: session)
    messages = []
    for index in range(5):
        messages.append({
            "role": "user",
            "content": f"старый вопрос {index}: " + ("данные " * 120),
        })
        messages.append({
            "role": "assistant",
            "content": f"старый ответ {index}: " + ("подробности " * 120),
        })
    latest = "Финальный вопрос должен остаться без изменений."
    messages.append({"role": "user", "content": latest})

    result = flash.generate(messages)
    assert result["ok"]

    payload = session.calls[-1][1]["json"]
    sent_history = payload["messages"][1:]
    assert len(sent_history) == len(messages)
    assert sent_history[-1]["content"] == latest
    assert any(
        "VELIA context compacted" in item["content"]
        for item in sent_history[:-6]
    )
    assert sum(len(item["content"]) for item in sent_history) < sum(
        len(item["content"]) for item in messages
    )

def test_qwen_voice_only_with_free_attestation(enabled, monkeypatch):
    monkeypatch.setenv("VELIA_FLASH_QWEN_VOICE_ENABLED","true")
    monkeypatch.setenv("GROQ_API_KEY","test-groq-key")
    monkeypatch.setattr(flash._VOICE_CONTEXT,"enabled",True,raising=False)
    monkeypatch.delenv("VELIA_VOICE_GROQ_FREE_ACCOUNT",raising=False)
    assert flash.qwen_voice_key()==""
    monkeypatch.setenv("VELIA_VOICE_GROQ_FREE_ACCOUNT","true")
    assert flash.qwen_voice_key()=="test-groq-key"
    session=Session()
    monkeypatch.setattr(flash.requests,"Session",lambda:session)
    result=flash.generate([{"role":"user","content":"Привет"}])
    assert result["ok"] and result["provider"]=="groq_qwen"
    assert len(session.calls)==1
    url, kwargs=session.calls[0]
    assert url=="https://api.groq.com/openai/v1/chat/completions"
    assert kwargs["json"]["model"]=="qwen/qwen3.8-27b"
    assert kwargs["json"]["reasoning_effort"]=="none"
    assert "chat_template_kwargs" not in kwargs["json"]
    monkeypatch.setattr(flash._VOICE_CONTEXT,"enabled",False)
    assert flash.qwen_voice_key()==""

def test_qwen_voice_failure_falls_back_before_output(enabled,monkeypatch):
    monkeypatch.setattr(flash,"qwen_voice_key",lambda:"test-groq-key")
    calls=[]
    def once(messages,**kwargs):
        calls.append(kwargs)
        return {"ok": not bool(kwargs.get("qwen_key"))}
    monkeypatch.setattr(flash,"_generate_once",once)
    assert flash.generate([{"role":"user","content":"Hello"}])["ok"]
    assert len(calls)==2 and calls[0]["qwen_key"]=="test-groq-key" and not calls[1].get("qwen_key")

def test_qwen_partial_stream_never_restarts_voice(monkeypatch):
    monkeypatch.setattr(flash,"qwen_voice_key",lambda:"test-groq-key")
    calls=[]
    def once(messages,**kwargs):
        calls.append(kwargs)
        kwargs["on_delta"]("Hello")
        return {"ok":False,"error":"flash_timeout"}
    monkeypatch.setattr(flash,"_generate_once",once)
    emitted=[]
    assert not flash.generate([],on_delta=emitted.append)["ok"]
    assert len(calls)==1 and emitted==["Hello"]


def test_postgres_tier_daily_allowance_and_downgrade(enabled, monkeypatch, postgres_chat):
    from services import velia_flash_tiers as tiers
    proxy, connect = postgres_chat
    monkeypatch.setenv("VELIA_FLASH_TIER_ROUTING_ENABLED", "1")
    monkeypatch.setenv("VELIA_FLASH_TIER_PUBLIC_ENABLED", "1")
    plans = {77: "free"}
    monkeypatch.setattr(tiers, "plan_for_user", lambda user: plans[int(user)])
    calls = []
    def cloud(plan, messages, **kwargs):
        calls.append(plan)
        return {"ok": True, "text": "Flash answer", "provider": "bonsai",
                "model": "velia-flash:" + ("qwen" if plan == "free" else "luna"),
                "estimated_cost_usd": 0.0001, "usage": {}}
    monkeypatch.setattr(tiers, "complete", cloud)
    monkeypatch.setattr(flash, "clarification_reply", lambda _: None)
    def paid(*args, **kwargs):
        pytest.fail("PRO sender reached")
    proxy._budget_error = paid
    proxy._build_prompt = paid
    proxy.generate_velia_chat_result = paid
    cid = chat.create_conversation(77)["id"]
    def send(number):
        return flash.dispatch_send(paid,77,cid,"Hello",chat_mode="flash",
                ordinary_text=True,idempotency_key=f"tier-daily-{number:03}")
    for number in range(30):
        assert send(number)["ok"]
    assert send(29)["duplicate"]
    assert send(30)["error"] == "flash_daily_user_limit_exceeded"
    assert calls == ["free"] * 30
    plans[77] = "plus"
    assert send(31)["ok"]
    assert calls[-1] == "plus"
    plans[77] = "free"
    assert send(32)["error"] == "flash_daily_user_limit_exceeded"
    with connect() as conn, conn.cursor() as cursor:
        cursor.execute("SELECT provider, model, COUNT(*) FROM velia_messages WHERE role='assistant' GROUP BY provider, model")
        assert set(cursor.fetchall()) == {("bonsai","velia-flash:qwen",30),("bonsai","velia-flash:luna",1)}
