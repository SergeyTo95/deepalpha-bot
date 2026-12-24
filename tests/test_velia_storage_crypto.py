import base64
import pytest
from services import velia_storage_crypto as storage


@pytest.fixture
def crypto(monkeypatch):
    monkeypatch.setenv("VELIA_STORAGE_ENCRYPTION_ENABLED", "true")
    monkeypatch.setenv("VELIA_STORAGE_ROOT_KEY", "Synthetic-root-key-only-for-tests-0123456789")
    monkeypatch.delenv("VELIA_STORAGE_PREVIOUS_ROOT_KEY", raising=False)
    return storage


def test_text_encrypted_and_owner_and_purpose_bound(crypto):
    text = "Приватный документ. Synthetic test."
    first = crypto.seal_text(text, 100)
    second = crypto.seal_text(text, 100)
    assert first != second and first.startswith(crypto.TEXT_PREFIX)
    assert text not in first
    assert crypto.open_text(first, 100) == text
    for owner, purpose in [(101, "attachment_text"), (100, "chat_message")]:
        with pytest.raises(crypto.StorageCryptoError):
            crypto.open_text(first, owner, purpose=purpose)
    raw = bytearray(base64.urlsafe_b64decode(first[len(crypto.TEXT_PREFIX):]))
    raw[-1] ^= 1
    corrupted = crypto.TEXT_PREFIX + base64.urlsafe_b64encode(raw).decode()
    with pytest.raises(crypto.StorageCryptoError):
        crypto.open_text(corrupted, 100)


def test_bytes_and_old_plaintext_and_context(crypto, monkeypatch):
    original = b"synthetic file data"
    encrypted = crypto.seal_bytes(original, 100)
    assert encrypted.startswith(crypto.BYTES_PREFIX)
    assert crypto.open_bytes(encrypted, 100) == original
    assert crypto.open_bytes(original, 100) == original
    assert crypto.open_text("legacy text", 100) == "legacy text"
    token = crypto.seal_text("one\nline", 100)
    context = "[BEGIN_ATTACHMENT]\n" + token + "\n[END_ATTACHMENT]"
    assert crypto.open_attachment_context(context, 100) == "[BEGIN_ATTACHMENT]\none\nline\n[END_ATTACHMENT]"
    monkeypatch.setenv("VELIA_STORAGE_ENCRYPTION_ENABLED", "false")
    assert crypto.open_text(token, 100) == "one\nline"
    assert crypto.seal_text("legacy", 100) == "legacy"
    assert crypto.open_bytes(encrypted, 100) == original


def test_missing_key_fails_closed_and_rotation(crypto, monkeypatch):
    old = crypto.seal_text("private", 100)
    monkeypatch.setenv("VELIA_STORAGE_ROOT_KEY", "Another-synthetic-root-key-9876543210123456789")
    with pytest.raises(crypto.StorageCryptoError):
        crypto.open_text(old, 100)
    monkeypatch.setenv("VELIA_STORAGE_PREVIOUS_ROOT_KEY", "Synthetic-root-key-only-for-tests-0123456789")
    assert crypto.open_text(old, 100) == "private"
    assert crypto.connector_key() != crypto.connector_previous_key()
    crypto.verify_configuration()
    monkeypatch.delenv("VELIA_STORAGE_ROOT_KEY")
    with pytest.raises(crypto.StorageCryptoError):
        crypto.seal_text("private", 100)


def test_derived_connector_uses_separate_key_and_version(crypto, monkeypatch):
    from services import velia_agent_connector_crypto_service as vault
    monkeypatch.delenv("VELIA_CONNECTOR_FERNET_KEY", raising=False)
    monkeypatch.delenv("VELIA_CONNECTOR_FERNET_PREVIOUS_KEYS", raising=False)
    monkeypatch.setenv("VELIA_CONNECTOR_DERIVED_VAULT_ENABLED", "true")
    ciphertext = vault.encrypt_secret("synthetic oauth credential")
    assert ciphertext.startswith("vpsv1:")
    assert "synthetic oauth credential" not in ciphertext
    assert vault.decrypt_secret(ciphertext) == "synthetic oauth credential"
    from cryptography.fernet import Fernet
    legacy_key = Fernet.generate_key()
    legacy = Fernet(legacy_key).encrypt(b"existing credential").decode()
    with pytest.raises(vault.ConnectorCryptoError):
        vault.decrypt_secret(legacy)
    monkeypatch.setenv("VELIA_CONNECTOR_FERNET_KEY", legacy_key.decode())
    assert vault.decrypt_secret(legacy) == "existing credential"
    assert vault.decrypt_secret(ciphertext) == "synthetic oauth credential"



def test_upload_completion_persists_ciphertext_and_context_reads_plaintext(crypto, monkeypatch):
    from services import velia_attachment_upload_service as upload
    from services import velia_attachment_context_service as context

    class Cursor:
        def execute(self, query, params=None):
            self.query, self.params = query, params
        def fetchone(self):
            return ("attachment-1", "conversation-1", "synthetic.txt", "text/plain",
                    "document", 12, "digest", None, None, "ready", None)
        def fetchall(self):
            return [("message-1", "Summarize", "synthetic.txt", "text/plain",
                    self.encrypted, 0, None)]
        def close(self):
            pass

    class Connection:
        def __init__(self, cursor):
            self.current = cursor
        def cursor(self):
            return self.current
        def commit(self):
            pass
        def rollback(self):
            pass
        def close(self):
            pass

    cursor = Cursor()
    monkeypatch.setattr(upload, "get_connection", lambda: Connection(cursor))
    monkeypatch.setattr(upload.attachment_service, "_serialize_attachment", lambda row: {"ok": True})
    upload._complete_attachment(attachment_id="attachment-1", user_id=100,
        inspected={"mime_type": "text/plain", "kind": "document", "extracted_text": "private attachment example"})
    assert "private attachment example" not in cursor.params
    cursor.encrypted = cursor.params[4]
    assert crypto.open_text(cursor.encrypted, 100) == "private attachment example"
    monkeypatch.setattr(context, "get_connection", lambda: Connection(cursor))
    result = context.attachment_prompt_context(100, "conversation-1")
    assert "private attachment example" in result and crypto.TEXT_PREFIX not in result



def test_profile_fields_encrypt_on_write_and_read(crypto, monkeypatch):
    from services import velia_user_profile_service as profile
    class Cursor:
        def execute(self, query, params=None):
            self.params = params
        def fetchone(self):
            owner, name, about = self.params
            return (owner, name, about, None, None)
        def close(self):
            pass
    class Connection:
        def cursor(self, *args, **kwargs):
            return cursor
        def commit(self):
            pass
        def rollback(self):
            pass
        def close(self):
            pass
    cursor = Cursor()
    monkeypatch.setattr(profile, "get_user_profile", lambda user_id: {"preferred_name": "", "about_me": ""})
    monkeypatch.setattr(profile, "get_connection", lambda: Connection())
    result = profile.update_user_profile(100, preferred_name="Synthetic Name", about_me="Synthetic private profile")
    assert result["preferred_name"] == "Synthetic Name"
    assert result["about_me"] == "Synthetic private profile"
    assert cursor.params[1].startswith(crypto.TEXT_PREFIX) and cursor.params[2].startswith(crypto.TEXT_PREFIX)
    assert "Synthetic Name" not in cursor.params
    with pytest.raises(crypto.StorageCryptoError):
        profile._serialize_profile((100, cursor.params[1], cursor.params[2], None, None), 101)


def test_external_memory_default_denies_network_and_preserves_queue(crypto, monkeypatch):
    from services import velia_memory_shadow_service as memory
    from services import velia_agent_memory_recall_service as recall
    monkeypatch.setenv("VELIA_PRIVACY_SHIELD_ENABLED", "true")
    monkeypatch.setenv("VELIA_MEMORY_SHADOW_ENABLED", "true")
    monkeypatch.setenv("VELIA_MEMORY_SHADOW_ALLOW_ALL", "true")
    monkeypatch.setenv("VELIA_AGENT_MEMORY_RECALL_ENABLED", "true")
    monkeypatch.delenv("VELIA_EXTERNAL_MEMORY_APPROVED", raising=False)
    def forbidden(*args, **kwargs):
        pytest.fail("unexpected network or database access")
    monkeypatch.setattr(memory.requests, "post", forbidden)
    monkeypatch.setattr(memory, "get_connection", forbidden)
    assert not memory.shadow_capture_enabled_for_user(100)
    assert memory.claim_next_shadow_event("test") is None
    assert not recall.recall_enabled()
    with pytest.raises(ValueError, match="privacy_external_memory_blocked"):
        memory.send_shadow_event({})
    with pytest.raises(recall.AgentMemoryRecallError, match="privacy_external_memory_blocked"):
        recall.search_agent_memory(user_id=100, memory_agent_id="test", query="test")
    event = {"user_id": 100, "conversation_id": "test", "user_content": crypto.seal_text("private question", 100, purpose="memory_user"),
        "assistant_content": crypto.seal_text("private answer", 100, purpose="memory_assistant")}
    payload = memory.build_shadow_payload(event)
    assert payload["messages"][0]["content"] == "private question"
    assert payload["messages"][1]["content"] == "private answer"
    monkeypatch.setenv("VELIA_EXTERNAL_MEMORY_APPROVED", "true")
    assert memory.shadow_capture_enabled_for_user(100)
    assert recall.recall_enabled()



def test_chat_message_storage_separate_rollout_gate(crypto, monkeypatch):
    monkeypatch.delenv("VELIA_CHAT_STORAGE_ENCRYPTION_ENABLED", raising=False)
    assert crypto.seal_message("private text", 100) == "private text"
    monkeypatch.setenv("VELIA_CHAT_STORAGE_ENCRYPTION_ENABLED", "true")
    ciphertext = crypto.seal_message("private text", 100)
    assert ciphertext.startswith(crypto.MESSAGE_PREFIX)
    assert ciphertext != crypto.seal_message("private text", 100)
    assert crypto.open_message(ciphertext, 100) == "private text"
    assert crypto.open_message("legacy plaintext", 100) == "legacy plaintext"
    with pytest.raises(crypto.StorageCryptoError):
        crypto.open_message(ciphertext, 101)
    with pytest.raises(crypto.StorageCryptoError):
        crypto.open_message(ciphertext[:-3] + "AAA", 100)
    monkeypatch.setenv("VELIA_CHAT_STORAGE_ENCRYPTION_ENABLED", "false")
    assert crypto.open_message(ciphertext, 100) == "private text"


def test_serialization_decrypts_chat_without_exposing_ciphertext(crypto, monkeypatch):
    from services import velia_chat_service as chat
    monkeypatch.setenv("VELIA_CHAT_STORAGE_ENCRYPTION_ENABLED", "true")
    encoded = crypto.seal_message("private message", 100)
    row = {"message_id": "test", "conversation_id": "test", "user_id": 100,
           "role": "assistant", "content": encoded, "status": "completed"}
    result = chat._serialize_message(row)
    assert result["content"] == "private message"
    assert encoded not in str(result)
    assert row["content"] == encoded



def test_message_migration_denies_write_before_gate(crypto, monkeypatch):
    from services import velia_storage_migration as migration
    monkeypatch.delenv("VELIA_CHAT_STORAGE_ENCRYPTION_ENABLED", raising=False)
    with pytest.raises(crypto.StorageCryptoError):
        migration.migrate_text_records("messages", apply=True)



def test_sql_inventory_reports_unreviewed_module(tmp_path):
    from services import velia_storage_audit as audit
    source = tmp_path / "unknown_reader.py"
    source.write_text('query = "SELECT content FROM velia_messages"', encoding="utf-8")
    assert audit.inventory(tmp_path) == [("unknown_reader.py", 1)]
    assert "unknown_reader.py" not in audit.REVIEWED



def test_chat_release_gate_fails_on_unknown_reader(crypto, monkeypatch, capsys):
    from services import velia_storage_audit as audit
    monkeypatch.setenv("VELIA_CHAT_STORAGE_ENCRYPTION_ENABLED", "true")
    monkeypatch.setattr(audit, "unreviewed", lambda root: ["unknown.py"])
    with pytest.raises(crypto.StorageCryptoError, match="privacy_chat_sql_review_required"):
        crypto.verify_chat_configuration()
    monkeypatch.setattr(audit, "unreviewed", lambda root: [])
    crypto.verify_chat_configuration()
    assert "VELYON_CHAT_STORAGE_CRYPTO_READY" in capsys.readouterr().out



def test_release_migration_requires_explicit_backup_verification(crypto, monkeypatch):
    from services import velia_storage_migration as migration
    monkeypatch.setenv("VELIA_STORAGE_MIGRATION_MODE", "apply")
    monkeypatch.delenv("VELIA_STORAGE_MIGRATION_BACKUP_VERIFIED", raising=False)
    with pytest.raises(crypto.StorageCryptoError, match="privacy_migration_backup_not_verified"):
        migration.release_report()


def test_release_migration_inspect_never_applies(crypto, monkeypatch, capsys):
    from services import velia_storage_migration as migration
    monkeypatch.setenv("VELIA_STORAGE_MIGRATION_MODE", "inspect")
    def maintenance(*, apply):
        assert not apply
        return {"messages": {"updated": 0, "remaining": 5}}
    monkeypatch.setattr(migration, "release_maintenance", maintenance)
    migration.release_report()
    assert '"remaining": 5' in capsys.readouterr().out



def test_background_job_payload_and_result_encrypted(crypto, tmp_path):
    import sqlite3
    from velia_background_jobs import JobStore
    database = tmp_path / "synthetic-jobs.sqlite"
    connect = lambda: sqlite3.connect(database)
    jobs = JobStore(connect, sqlite=True)
    jobs.initialize()
    job = jobs.create(100, "synthetic-chat", "pro", "synthetic-request", {"content": "private question"})
    with connect() as conn:
        raw = conn.execute("SELECT payload FROM velia_background_chat").fetchone()[0]
        assert raw.startswith(crypto.TEXT_PREFIX)
        assert "private question" not in raw
    assert jobs.get(100, job["id"])["payload"]["content"] == "private question"
    running = jobs.claim()
    assert jobs.checkpoint(running, {"notes": [{"text": "private note"}]})
    assert jobs.finish(running, "private result")
    with connect() as conn:
        payload, result = conn.execute("SELECT payload, result FROM velia_background_chat").fetchone()
        assert payload.startswith(crypto.TEXT_PREFIX) and result.startswith(crypto.TEXT_PREFIX)
        assert "private note" not in payload and "private result" not in result
    assert jobs.get(100, job["id"])["result"] == "private result"


def test_share_json_ciphertext_requires_owner_and_purpose(crypto):
    snapshot = {"title": "private title", "messages": [{"role": "user", "content": "private message"}]}
    token = crypto.seal_json(snapshot, 100, purpose="share_snapshot")
    assert token.startswith(crypto.TEXT_PREFIX)
    assert "private message" not in token
    assert crypto.open_json(token, 100, purpose="share_snapshot") == snapshot
    with pytest.raises(crypto.StorageCryptoError):
        crypto.open_json(token, 101, purpose="share_snapshot")
    with pytest.raises(crypto.StorageCryptoError):
        crypto.open_json(token, 100, purpose="background_payload")


def test_actual_owner_aggregate_review_is_pinned_and_chat_gate_remains_enabled(crypto, monkeypatch, tmp_path):
    from pathlib import Path
    from services import velia_storage_audit as audit
    root = Path(audit.__file__).resolve().parents[1]
    assert audit.unreviewed(root) == []
    monkeypatch.setenv("VELIA_CHAT_STORAGE_ENCRYPTION_ENABLED", "true")
    crypto.verify_chat_configuration()
    for rel in audit.REVIEWED_OWNER_AGGREGATES:
        src = root / rel
        dest = tmp_path / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(src.read_bytes())
    assert audit.unreviewed(tmp_path) == []
    changed = tmp_path / "services/velia_owner_console.py"
    changed.write_bytes(changed.read_bytes() + b'\nunsafe = "SELECT content FROM velia_messages"\n')
    assert audit.unreviewed(tmp_path) == ["services/velia_owner_console.py"]
    changed = tmp_path / "services/velia_owner_diagnostics.py"
    changed.write_bytes(changed.read_bytes() + b'\nunsafe = "SELECT content FROM velia_messages"\n')
    assert audit.unreviewed(tmp_path) == ["services/velia_owner_console.py", "services/velia_owner_diagnostics.py"]
