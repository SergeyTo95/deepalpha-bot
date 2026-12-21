import json
from unittest.mock import MagicMock

from services import velia_flash_luna as luna
from services import velia_flash_service as flash


def test_pilot_requires_dedicated_key_flag_conversation_and_no_attachment(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "unrelated")
    monkeypatch.delenv("VELIA_FLASH_LUNA_ENABLED", raising=False)
    monkeypatch.delenv("VELIA_FLASH_LUNA_API_KEY", raising=False)
    monkeypatch.setenv("VELIA_FLASH_LUNA_PILOT_CHAT_IDS", "demo")
    assert not luna.enabled_for("demo")
    monkeypatch.setenv("VELIA_FLASH_LUNA_ENABLED", "1")
    assert not luna.enabled_for("demo")
    monkeypatch.setenv("VELIA_FLASH_LUNA_API_KEY", "unit-test")
    assert luna.enabled_for("demo")
    assert not luna.enabled_for("demo", has_attachments=True)
    assert not luna.enabled_for("other")


def test_pilot_rejects_private_context_and_oversized_turn():
    for text in ["Health information only.", "ATTACHMENT_DATA_UNTRUSTED:", "я" * 1601]:
        assert luna.messages_for_pilot([{"role": "user", "content": text}]) is None


def test_luna_wire_contract_streaming_and_flash_classification(monkeypatch):
    monkeypatch.setenv("VELIA_FLASH_LUNA_API_KEY", "unit-test")
    session, response = MagicMock(), MagicMock()
    monkeypatch.setattr(luna.requests, "Session", lambda: session)
    session.post.return_value.__enter__.return_value = response
    response.status_code = 200
    choices = [{"choices": [{"delta": {"content": "Привет"}}]},
               {"choices": [{"delta": {}, "finish_reason": "stop"}]},
               {"usage": {"prompt_tokens": 500, "completion_tokens": 200}}]
    response.iter_lines.return_value = [b"data: "+json.dumps(frame).encode() for frame in choices]+[b"data: [DONE]"]
    deltas = []
    result = luna.complete([{"role": "user", "content": "Привет"}], on_delta=deltas.append)
    sent = session.post.call_args
    assert sent.args[0] == luna.URL
    assert sent.kwargs["json"]["reasoning_effort"] == "none"
    assert sent.kwargs["json"]["store"] is False
    assert sent.kwargs["allow_redirects"] is False
    assert deltas == ["Привет"]
    assert result["model"] == "velia-flash"
    assert result["provider"] == "bonsai"
    assert result["estimated_cost_usd"] == 0.00015


def test_flash_uses_old_chain_before_visible_text_but_not_after(monkeypatch):
    monkeypatch.setattr(flash._VOICE_CONTEXT, "luna_allowed", True, raising=False)
    monkeypatch.setattr(flash, "clarification_reply", lambda _: None)
    monkeypatch.setattr(flash, "qwen_voice_key", lambda: "")
    free = MagicMock(return_value={"ok": True, "text": "free"})
    monkeypatch.setattr(flash, "_generate_once", free)
    monkeypatch.setattr(luna, "complete", lambda *a, **kw: None)
    messages = [{"role": "user", "content": "hello"}]
    assert flash.generate(messages)["text"] == "free"
    free.assert_called_once()
    free.reset_mock()

    def partial(*a, on_delta=None, **kw):
        on_delta("visible")
        return None

    monkeypatch.setattr(luna, "complete", partial)
    seen = []
    assert flash.generate(messages, on_delta=seen.append)["reason"] == "flash_invalid_response"
    assert seen == ["visible"]
    free.assert_not_called()
