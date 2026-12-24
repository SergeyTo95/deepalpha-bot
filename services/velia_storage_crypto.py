"""Application-side authenticated storage encryption; no database key storage.

Read old plaintext without migration. Encrypted records never degrade to plaintext
on a missing/wrong key. Domain-separated HKDF keys and owner-bound AES-GCM AAD.
The storage root is provided by deployment secrets, never by a client.
"""
import base64
import logging
import json
import os
import re
from functools import lru_cache

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

LOG = logging.getLogger(__name__)
TEXT_PREFIX = "vps1:"
MESSAGE_PREFIX = "vpsm1:"
BYTES_PREFIX = b"VPSB1\x00"
_CONTEXT_TOKEN = re.compile(r"(?m)^vps1:[A-Za-z0-9_-]+={0,2}$")
_PURPOSES = {"attachment_text", "attachment_bytes", "connector_vault", "chat_message", "conversation_title", "profile_name", "profile_about", "memory_user", "memory_assistant", "background_payload", "background_result", "share_snapshot", "share_title", "media_image", "chat_family_team"}


class StorageCryptoError(RuntimeError):
    def __init__(self, code="privacy_storage_unavailable"):
        self.code = code
        self.status = 503
        super().__init__(code)


def enabled():
    return os.getenv("VELIA_STORAGE_ENCRYPTION_ENABLED", "").lower().strip() in {"1", "true", "yes", "on"}


def _root(name):
    raw = os.getenv(name, "").strip()
    # Never silently use the JWT/OAuth/provider secrets as a key. Production
    # provisions an explicit reference to its existing master encryption root.
    if len(raw.encode("utf-8")) < 32 or len(raw) > 4096 or len(set(raw)) < 12 or raw.startswith("$"):
        raise StorageCryptoError("privacy_storage_key_invalid")
    return raw.encode("utf-8")


def _roots():
    current = _root("VELIA_STORAGE_ROOT_KEY")
    previous = os.getenv("VELIA_STORAGE_PREVIOUS_ROOT_KEY", "").strip()
    return [current, _root("VELIA_STORAGE_PREVIOUS_ROOT_KEY")] if previous else [current]


@lru_cache(maxsize=8)
def _derived(root, purpose):
    if purpose not in _PURPOSES:
        raise StorageCryptoError()
    return HKDF(algorithm=hashes.SHA256(), length=32,
                salt=b"Velyon Core storage v1",
                info=("velia/storage/v1/" + purpose).encode()).derive(root)


def connector_key():
    # Separate from the keys used for file content, even with the same root.
    return base64.urlsafe_b64encode(_derived(_roots()[0], "connector_vault"))


def connector_previous_key():
    roots = _roots()
    return base64.urlsafe_b64encode(_derived(roots[1], "connector_vault")) if len(roots) == 2 else None


def _aad(user_id, purpose):
    owner = int(user_id)
    if owner <= 0 or purpose not in _PURPOSES:
        raise StorageCryptoError()
    return f"velia/storage/v1/{purpose}/{owner}".encode("ascii")


def _seal(value, user_id, purpose):
    nonce = os.urandom(12)
    cipher = AESGCM(_derived(_roots()[0], purpose))
    return nonce + cipher.encrypt(nonce, value, _aad(user_id, purpose))


def _open(value, user_id, purpose):
    if len(value) < 28:
        raise StorageCryptoError("privacy_storage_ciphertext_invalid")
    for root in _roots():
        try:
            return AESGCM(_derived(root, purpose)).decrypt(
                value[:12], value[12:], _aad(user_id, purpose))
        except InvalidTag:
            continue
    raise StorageCryptoError("privacy_storage_ciphertext_invalid")


def seal_text(value, user_id, *, purpose="attachment_text"):
    value = str(value or "")
    if not enabled() or not value:
        return value
    return TEXT_PREFIX + base64.urlsafe_b64encode(_seal(value.encode("utf-8"), user_id, purpose)).decode("ascii")


def open_text(value, user_id, *, purpose="attachment_text"):
    value = str(value or "")
    if not value.startswith(TEXT_PREFIX):
        return value
    try:
        raw = base64.b64decode(value[len(TEXT_PREFIX):], altchars=b"-_", validate=True)
        return _open(raw, user_id, purpose).decode("utf-8")
    except (ValueError, UnicodeError) as exc:
        raise StorageCryptoError("privacy_storage_ciphertext_invalid") from None


def seal_json(value, user_id, *, purpose):
    return seal_text(json.dumps(value, ensure_ascii=False), user_id, purpose=purpose)


def open_json(value, user_id, *, purpose):
    try:
        decoded = json.loads(open_text(value, user_id, purpose=purpose))
    except (TypeError, ValueError):
        raise StorageCryptoError("privacy_storage_json_invalid") from None
    if not isinstance(decoded, dict):
        raise StorageCryptoError("privacy_storage_json_invalid")
    return decoded


def message_writes_enabled():
    return enabled() and os.getenv("VELIA_CHAT_STORAGE_ENCRYPTION_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"}


def seal_message(value, user_id):
    value = str(value or "")
    if not message_writes_enabled() or not value:
        return value
    return MESSAGE_PREFIX + base64.urlsafe_b64encode(
        _seal(value.encode("utf-8"), user_id, "chat_message")).decode("ascii")


def open_message(value, user_id):
    value = str(value or "")
    if not value.startswith(MESSAGE_PREFIX):
        return value
    try:
        raw = base64.b64decode(value[len(MESSAGE_PREFIX):], altchars=b"-_", validate=True)
        return _open(raw, user_id, "chat_message").decode("utf-8")
    except (ValueError, UnicodeError):
        raise StorageCryptoError("privacy_message_ciphertext_invalid") from None


def open_attachment_context(value, user_id):
    # SQL's legacy aggregate has a standalone line for each extracted text.
    # Decrypt only the original envelope lines, not the decoded content.
    return _CONTEXT_TOKEN.sub(lambda match: open_text(match[0], user_id), str(value or ""))


def seal_bytes(value, user_id):
    value = bytes(value or b"")
    if not enabled() or not value:
        return value
    return BYTES_PREFIX + _seal(value, user_id, "attachment_bytes")


def open_bytes(value, user_id):
    value = bytes(value or b"")
    if not value.startswith(BYTES_PREFIX):
        return value
    return _open(value[len(BYTES_PREFIX):], user_id, "attachment_bytes")


def seal_media(value, user_id, attachment_id):
    if not enabled():
        raise StorageCryptoError("privacy_storage_not_enabled")
    identity = str(attachment_id).encode("ascii")
    return b"VPMG1\x00" + _seal(identity + b"\x00" + bytes(value), user_id, "media_image")


def open_media(value, user_id, attachment_id):
    raw = bytes(value)
    if not raw.startswith(b"VPMG1\x00"):
        raise StorageCryptoError("privacy_storage_ciphertext_invalid")
    decoded = _open(raw[6:], user_id, "media_image")
    identity = str(attachment_id).encode("ascii") + b"\x00"
    if not decoded.startswith(identity):
        raise StorageCryptoError("privacy_storage_ciphertext_invalid")
    return decoded[len(identity):]


def verify_configuration():
    if not enabled():
        return
    probe = seal_text("VELIA synthetic storage probe", 1)
    if open_text(probe, 1) != "VELIA synthetic storage probe":
        raise StorageCryptoError()
    try:
        open_text(probe, 2)
    except StorageCryptoError:
        pass
    else:
        raise StorageCryptoError()
    if os.getenv("VELIA_CONNECTOR_DERIVED_VAULT_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"}:
        from services import velia_agent_connector_crypto_service as vault
        try:
            if not vault.configured() or vault.decrypt_secret(vault.encrypt_secret("VELIA synthetic vault probe")) != "VELIA synthetic vault probe":
                raise StorageCryptoError("privacy_vault_unavailable")
        except vault.ConnectorCryptoError:
            raise StorageCryptoError("privacy_vault_unavailable") from None
    LOG.info("VELYON_STORAGE_CRYPTO_READY algorithm=AES-256-GCM owner_binding=true")


def verify_chat_configuration():
    if not message_writes_enabled():
        return
    from pathlib import Path
    from services import velia_storage_audit as audit
    if audit.unreviewed(Path(__file__).resolve().parents[1]):
        raise StorageCryptoError("privacy_chat_sql_review_required")
    original = "VELIA synthetic chat encryption probe"
    encrypted = seal_message(original, 1)
    if not encrypted.startswith(MESSAGE_PREFIX) or encrypted == original or open_message(encrypted, 1) != original:
        raise StorageCryptoError("privacy_chat_probe_failed")
    try:
        open_message(encrypted, 2)
    except StorageCryptoError:
        pass
    else:
        raise StorageCryptoError("privacy_chat_owner_binding_failed")
    print("VELYON_CHAT_STORAGE_CRYPTO_READY algorithm=AES-256-GCM owner_binding=true", flush=True)


def main():
    try:
        verify_configuration()
        verify_chat_configuration()
        if os.getenv("VELIA_SHARED_VISION_ENABLED", "").strip().lower() in {"1","true","yes","on"}:
            import io
            from PIL import Image, ImageDraw
            from services import velia_shared_vision
            synthetic=Image.new("RGB",(256,256),"white")
            ImageDraw.Draw(synthetic).rectangle((48,48,208,208),fill="red")
            output=io.BytesIO()
            synthetic.save(output,format="PNG")
            try:
                result=velia_shared_vision.describe(output.getvalue(),"image/png")
                if not result or "red" not in result.lower():
                    raise ValueError("probe_semantics")
            except Exception:
                raise StorageCryptoError("privacy_local_vision_probe_failed") from None
            print("VELYON_SHARED_VISION_PROBE_READY local_cpu=true",flush=True)
            if os.getenv("VELIA_VISION_BENCHMARK","").strip().lower() in {"1","true","yes","on"}:
                velia_shared_vision._stop_worker()
                velia_shared_vision.benchmark()
        if os.getenv("VELIA_R2_GALLERY_ENABLED", "").strip().lower() in {"1","true","yes","on"}:
            from services import velia_media_gallery
            try:
                velia_media_gallery.verify_r2()
            except Exception as exc:
                print("VELYON_R2_CHECK_FAILED error_type=" + type(exc).__name__, flush=True)
                raise StorageCryptoError("privacy_r2_probe_failed") from None
        if os.getenv("VELIA_STORAGE_MIGRATION_MODE", "").strip().lower() in {"inspect", "apply"}:
            from services import velia_storage_migration
            velia_storage_migration.release_report()
    except StorageCryptoError as exc:
        print("VELYON_STORAGE_CRYPTO_FAILED reason=" + exc.code, flush=True)
        return 1
    if enabled():
        print("VELYON_STORAGE_CRYPTO_READY algorithm=AES-256-GCM owner_binding=true", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
