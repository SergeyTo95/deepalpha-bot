"""Operator-run, bounded legacy attachment migration. Default is read-only.

Never print plaintext, ciphertext, credentials or database exception details.
Run only after the encrypted-reader build is live and a recoverable backup
has been verified. One invocation encrypts at most the requested batch.
"""
import argparse
from services import velia_storage_crypto as storage


def migrate(*, apply=False, limit=25):
    from db.database import get_connection
    limit = min(100, max(1, int(limit)))
    if apply:
        if not storage.enabled():
            raise storage.StorageCryptoError("privacy_storage_not_enabled")
        storage.verify_configuration()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SET LOCAL lock_timeout = '2s'")
        cursor.execute("SET LOCAL statement_timeout = '30s'")
        predicate = """deleted_at IS NULL AND extraction_status='ready'
            AND ((extracted_text <> '' AND left(extracted_text, 5) <> %s)
            OR (octet_length(content_bytes)>0 AND substring(content_bytes FROM 1 FOR 6) <> %s))"""
        params = (storage.TEXT_PREFIX, storage.BYTES_PREFIX)
        if not apply:
            cursor.execute("SELECT count(*) FROM velia_attachments WHERE " + predicate, params)
            remaining = int(cursor.fetchone()[0])
            conn.rollback()
            return {"legacy_ready_rows": remaining, "updated": 0}
        cursor.execute("""SELECT attachment_id, user_id, extracted_text, content_bytes
            FROM velia_attachments WHERE """ + predicate +
            " ORDER BY attachment_id LIMIT %s FOR UPDATE SKIP LOCKED", (*params, limit))
        rows = cursor.fetchall()
        for attachment_id, user_id, text, binary in rows:
            raw = bytes(binary or b"")
            text = str(text or "")
            new_text = text if text.startswith(storage.TEXT_PREFIX) else storage.seal_text(text, user_id)
            new_raw = raw if raw.startswith(storage.BYTES_PREFIX) else storage.seal_bytes(raw, user_id)
            if storage.open_text(new_text, user_id) != storage.open_text(text, user_id):
                raise storage.StorageCryptoError("privacy_storage_verify_failed")
            if storage.open_bytes(new_raw, user_id) != storage.open_bytes(raw, user_id):
                raise storage.StorageCryptoError("privacy_storage_verify_failed")
            cursor.execute("""UPDATE velia_attachments
                SET extracted_text=%s, content_bytes=%s
                WHERE attachment_id=%s AND user_id=%s AND deleted_at IS NULL""",
                (new_text, new_raw, str(attachment_id), int(user_id)))
            if cursor.rowcount != 1:
                raise storage.StorageCryptoError("privacy_storage_migration_conflict")
        conn.commit()
        return {"updated": len(rows)}
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--limit", type=int, default=25)
    args = parser.parse_args()
    try:
        result = migrate(apply=args.apply, limit=args.limit)
    except Exception:
        print("VELYON_STORAGE_MIGRATION_FAILED", flush=True)
        return 1
    print("VELYON_STORAGE_MIGRATION " + " ".join(f"{key}={value}" for key, value in result.items()), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
