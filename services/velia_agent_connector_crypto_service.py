from __future__ import annotations

import os

from services import velia_storage_crypto as storage

from cryptography.fernet import Fernet, InvalidToken, MultiFernet


class ConnectorCryptoError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = str(code)
        self.status = 503 if code == "velia_connector_encryption_not_configured" else 400


def _fernet() -> MultiFernet:
    raw = str(os.getenv("VELIA_CONNECTOR_FERNET_KEY") or "").strip()
    if not raw:
        raise ConnectorCryptoError("velia_connector_encryption_not_configured")
    try:
        previous = [key.strip() for key in os.getenv("VELIA_CONNECTOR_FERNET_PREVIOUS_KEYS", "").split(",") if key.strip()]
        if len(previous) > 4:
            raise ValueError("too_many_previous_keys")
        return MultiFernet([Fernet(key.encode("ascii")) for key in [raw, *previous]])
    except (ValueError, UnicodeEncodeError) as exc:
        raise ConnectorCryptoError("velia_connector_encryption_key_invalid") from exc


def _derived_enabled():
    return os.getenv("VELIA_CONNECTOR_DERIVED_VAULT_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"}


def _derived_fernet():
    try:
        keys = [Fernet(storage.connector_key())]
        previous = storage.connector_previous_key()
        if previous:
            keys.append(Fernet(previous))
        return MultiFernet(keys)
    except storage.StorageCryptoError:
        raise ConnectorCryptoError("velia_connector_encryption_not_configured") from None


def configured() -> bool:
    try:
        if os.getenv("VELIA_CONNECTOR_FERNET_KEY", "").strip() or not _derived_enabled():
            _fernet()
        else:
            _derived_fernet()
        return True
    except ConnectorCryptoError:
        return False


def encrypt_secret(value: str) -> str:
    secret = str(value or "")
    if not secret:
        raise ConnectorCryptoError("velia_connector_secret_empty")
    if _derived_enabled() and not os.getenv("VELIA_CONNECTOR_FERNET_KEY", "").strip():
        return "vpsv1:" + _derived_fernet().encrypt(secret.encode("utf-8")).decode("ascii")
    return _fernet().encrypt(secret.encode("utf-8")).decode("ascii")


def decrypt_secret(value: str) -> str:
    ciphertext = str(value or "").strip()
    if not ciphertext:
        raise ConnectorCryptoError("velia_connector_secret_missing")
    try:
        if ciphertext.startswith("vpsv1:"):
            return _derived_fernet().decrypt(ciphertext[6:].encode("ascii")).decode("utf-8")
        return _fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeDecodeError, UnicodeEncodeError) as exc:
        raise ConnectorCryptoError("velia_connector_secret_invalid") from exc
