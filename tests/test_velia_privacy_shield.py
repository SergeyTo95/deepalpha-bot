"""Synthetic-only tests, no live provider calls."""
import json
import pytest
from services import velia_privacy_shield as shield


@pytest.fixture(autouse=True)
def enabled(monkeypatch):
    monkeypatch.setenv("VELIA_PRIVACY_SHIELD_ENABLED", "true")


def test_secrets_and_identity_separation(caplog):
    scope = shield.PrivacyScope()
    original = ("ФИО: Иван Тестов\nemail: synthetic@example.com\nтелефон: +12025550123\n"
        "API_KEY=sk-synthetic1234567890\npassword: synthetic pass phrase\n"
        "4111 1111 1111 1111\nBearer abcdef0123456789")
    clean = scope.text(original)
    for private in ("Иван Тестов", "synthetic@example.com", "+12025550123",
            "sk-synthetic1234567890", "synthetic pass phrase", "4111 1111 1111 1111", "abcdef0123456789"):
        assert private not in clean
    restored = scope.restore(clean)
    assert "Иван Тестов" in restored and "synthetic@example.com" in restored
    assert "synthetic pass phrase" not in restored and "sk-synthetic1234567890" not in restored
    assert "4111 1111 1111 1111" not in restored
    assert "synthetic pass phrase" not in json.dumps(scope.reverse)
    assert "synthetic@example.com" not in caplog.text


def test_scope_isolation_and_stream_boundaries():
    seen, wire, emitted = [], [], []
    @shield.protected_generation()
    def run(*, on_delta):
        clean = shield.protect_openai({"messages": [{"role": "user", "content": "test@example.com password=secret-example"}]})
        text = clean["messages"][0]["content"]
        wire.append(text)
        marker = shield._MARKER.search(text)[0]
        seen.append(marker)
        for char in "Email: " + marker:
            on_delta(char)
        return {"ok": True, "text": "Email: " + marker}
    assert run(on_delta=emitted.append)["text"] == "Email: test@example.com"
    assert "".join(emitted) == "Email: test@example.com"
    assert "test@example.com" not in wire[0] and "secret-example" not in wire[0]
    run(on_delta=lambda _: None)
    assert seen[0] != seen[1]
    assert shield._SCOPE.get() is None


def test_copy_and_binary_deny():
    original = {"model": "example", "messages": [{"role": "user", "content": "mail me at test@example.com"}]}
    assert shield.protect_openai(original)["messages"] != original["messages"]
    assert original["messages"][0]["content"] == "mail me at test@example.com"
    with pytest.raises(shield.PrivacyBlocked):
        shield.protect_openai({"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]}]})
    with pytest.raises(shield.PrivacyBlocked):
        shield.protect_gemini({"contents": [{"parts": [{"inline_data": {"data": "AAAA"}}]}]})
    assert shield.protect_search("Python documentation") == "Python documentation"
    with pytest.raises(shield.PrivacyBlocked):
        shield.protect_search("lookup synthetic@example.com")
    with pytest.raises(shield.PrivacyBlocked):
        shield.protect_search("token?key=abcdef0123456789")


def test_https_and_vault_rotation(monkeypatch):
    from cryptography.fernet import Fernet
    from services import velia_agent_connector_crypto_service as vault
    shield.require_https_endpoint("https://taynik.store/v1")
    for endpoint in ("http://taynik.store/v1", "https://user:password@taynik.store", "https://taynik.store?key=x"):
        with pytest.raises(shield.PrivacyBlocked):
            shield.require_https_endpoint(endpoint)
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    monkeypatch.setenv("VELIA_CONNECTOR_FERNET_KEY", old)
    monkeypatch.delenv("VELIA_CONNECTOR_FERNET_PREVIOUS_KEYS", raising=False)
    ciphertext = vault.encrypt_secret("synthetic-secret")
    monkeypatch.setenv("VELIA_CONNECTOR_FERNET_KEY", new)
    monkeypatch.setenv("VELIA_CONNECTOR_FERNET_PREVIOUS_KEYS", old)
    assert vault.decrypt_secret(ciphertext) == "synthetic-secret"
    assert Fernet(new.encode()).decrypt(vault.encrypt_secret("new-value").encode()) == b"new-value"


def test_disabled_leaves_payload_unchanged(monkeypatch):
    monkeypatch.setenv("VELIA_PRIVACY_SHIELD_ENABLED", "false")
    payload = {"messages": [{"role": "user", "content": "email@example.com"}]}
    assert shield.protect_openai(payload) is payload



def test_server_secret_never_enters_identity_map(monkeypatch):
    monkeypatch.setenv("KIMI_API_KEY", "synthetic_unlabelled_value_123")
    shield._configured_secrets.cache_clear()
    try:
        scope = shield.PrivacyScope()
        clean = scope.text("ФИО: synthetic_unlabelled_value_123")
        assert "synthetic_unlabelled_value_123" not in clean
        assert "synthetic_unlabelled_value_123" not in scope.restore(clean)
        assert not scope.reverse
    finally:
        shield._configured_secrets.cache_clear()


def test_selected_transport_redacts_before_network(monkeypatch):
    from velia_quantum_provider import QuantumConfig, ZAI_URL, ZAI_FREE_MODEL
    from velia_quantum_transport import completion
    from contextlib import contextmanager
    calls = []

    class Response:
        status_code = 200
        headers = {"Content-Type": "text/event-stream"}

    class Client:
        @contextmanager
        def post(self, url, **kwargs):
            calls.append((url, kwargs))
            yield Response()

    config = QuantumConfig("zai", ZAI_URL, ZAI_FREE_MODEL, "synthetic-provider-key")
    body = {"model": config.model, "messages": [
        {"role": "user", "content": "mail: synthetic@example.com\npassword: secret phrase"}]}
    with completion(Client(), config, body, timeout=(3, 5)):
        pass
    assert len(calls) == 1
    payload = json.dumps(calls[0][1]["json"])
    assert "synthetic@example.com" not in payload
    assert "secret phrase" not in payload
    assert calls[0][1]["headers"]["Authorization"] == "Bearer synthetic-provider-key"
    assert "synthetic@example.com" in body["messages"][0]["content"]
