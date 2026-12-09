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
