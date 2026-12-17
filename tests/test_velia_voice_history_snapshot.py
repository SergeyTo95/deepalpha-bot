"""Production Flash packs prompt and structured history from one safe snapshot."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from services import velia_attachment_chat_runtime_patch as attachments
from services import velia_quantum_service as quantum


@pytest.fixture
def history_fixture(monkeypatch):
    monkeypatch.setenv("VELIA_FILE_ANALYST_ENABLED", "true")
    monkeypatch.setattr(attachments, "attachment_context_sql", lambda: "'' AS attachment_context")
    for module in (attachments, quantum):
        monkeypatch.setattr(module.storage, "open_message", lambda value, owner: value)
        monkeypatch.setattr(module.storage, "open_attachment_context", lambda value, owner: value)

    now = datetime(2026, 12, 17, tzinfo=timezone.utc)
    rows = [
        dict(role="user", content="Продолжи, пожалуйста", request_id="now", attachment_context="", created_at=now),
        dict(role="assistant", content="Ответ по проекту", request_id="previous", attachment_context="", created_at=now-timedelta(seconds=1)),
        dict(role="user", content="Вот отчёт", request_id="previous",
             attachment_context="Содержание приложенного отчёта", created_at=now-timedelta(seconds=2)),
    ]
    queries = []
    def connection():
        class Cursor:
            def execute(self, sql, args):
                assert args[:2] == ("thread", 7)
                queries.append((sql, args))
                self.data = rows[:args[-1]]
            def fetchall(self): return self.data
            def close(self): pass
        return SimpleNamespace(cursor=Cursor(), close=lambda: None)

    chat = SimpleNamespace(
        get_connection=connection,
        _dict_cursor=lambda conn: conn.cursor,
        _env_int=lambda _key, default, *_args: default,
        _row_value=lambda row, name, _position, default=None: row.get(name, default),
        _velia_attachment_chat_patch_installed=True,
    )
    monkeypatch.setattr(attachments, "get_connection", connection)
    # As with production, the real renderer is wrapped with extra context.
    chat._build_prompt = lambda owner, conversation: (attachments._build_prompt_with_attachments(chat, owner, conversation)
        + "\nMemory: prefer concise answers\nProject: launch")
    return chat, rows, queries


@pytest.mark.parametrize("files,cap", [(True, 24000), (False, 24000), (True, 60)])
def test_identical_model_input_with_one_read(history_fixture, monkeypatch, files, cap):
    chat, _rows, queries = history_fixture
    monkeypatch.setenv("VELIA_FILE_ANALYST_ENABLED", str(files).lower())
    chat._env_int = lambda key, default, *_: cap if key.endswith("_CHARS") else default
    baseline = chat._build_prompt(7, "thread")
    expected = quantum.conversation_messages(chat, 7, "thread", prompt=baseline, request_id="now")
    assert len(queries) == 2
    queries.clear()
    prompt, snapshot = attachments._voice_flash_prompt(chat, 7, "thread", "now")
    assert snapshot
    actual = quantum.conversation_messages(chat, 7, "thread", prompt=prompt, request_id="now", history_rows=snapshot)
    assert prompt == baseline
    assert actual == expected
    assert actual[-1] == {"role": "user", "content": "Продолжи, пожалуйста"}
    assert "Memory:" in actual[0]["content"] and "Project:" in actual[0]["content"]
    if files and cap == 24000:
        assert "Содержание приложенного отчёта" in actual[1]["content"]
    assert len(queries) == 1
    assert "m.request_id, m.created_at" in queries[0][0]
    assert queries[0][1][-1] == 25
    assert attachments._voice_history_capture.get() is None


@pytest.mark.parametrize("ambiguous", ["timestamp_tie", "tie_at_limit", "wrong_turn", "missing_time", "empty"])
def test_ambiguous_snapshot_falls_back(history_fixture, ambiguous):
    chat, rows, queries = history_fixture
    chat._env_int = lambda key, default, *_: 2 if key.endswith("_MESSAGES") else default
    if ambiguous == "timestamp_tie":
        rows[1]["created_at"] = rows[0]["created_at"]
    elif ambiguous == "tie_at_limit":
        rows[2]["created_at"] = rows[1]["created_at"]
    elif ambiguous == "wrong_turn":
        rows[0]["request_id"] = "unrelated"
    elif ambiguous == "missing_time":
        rows[0]["created_at"] = None
    else:
        rows.clear()
    prompt, snapshot = attachments._voice_flash_prompt(chat, 7, "thread", "now")
    assert snapshot is None
    if ambiguous in {"wrong_turn", "empty"}:
        with pytest.raises(quantum.QuantumError):
            quantum.conversation_messages(chat, 7, "thread", prompt=prompt, request_id="now")
    else:
        quantum.conversation_messages(chat, 7, "thread", prompt=prompt, request_id="now")
    assert len(queries) == 2
    assert queries[0][1][-1] == 3 and queries[1][1][-1] == 2


def test_no_cross_request_capture_on_error(history_fixture, monkeypatch):
    chat, _rows, queries = history_fixture
    ordinary = chat._build_prompt
    def fail(owner, thread):
        ordinary(owner, thread)
        raise RuntimeError("prompt failed")
    chat._build_prompt = fail
    with pytest.raises(RuntimeError):
        attachments._voice_flash_prompt(chat, 7, "thread", "now")
    assert attachments._voice_history_capture.get() is None
    ordinary(7, "thread")
    assert "m.request_id, m.created_at" not in queries[-1][0]
    assert queries[-1][1][-1] == 24
