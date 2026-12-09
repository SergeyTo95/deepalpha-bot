"""Operator-run, bounded legacy attachment migration. Default is read-only.

Never print plaintext, ciphertext, credentials or database exception details.
Run only after the encrypted-reader build is live and a recoverable backup
has been verified. One invocation encrypts at most the requested batch.
"""
import argparse
import os
import time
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


def migrate_text_records(scope, *, apply=False, limit=25):
    """Fixed schema allowlist. Never interpolate an operator-supplied SQL identifier."""
    from db.database import get_connection
    configurations = {
        "messages": ("velia_messages", "message_id", (("content", "chat_message"),)),
        "profiles": ("velia_user_profiles", "user_id", (("preferred_name", "profile_name"), ("about_me", "profile_about"))),
        "memory": ("velia_memory_shadow_outbox", "event_id", (("user_content", "memory_user"), ("assistant_content", "memory_assistant"))),
        "jobs": ("velia_background_chat", "id", (("payload", "background_payload"), ("result", "background_result"))),
    }
    table, identity, fields = configurations[scope]
    message_scope = scope == "messages"
    prefix = storage.MESSAGE_PREFIX if message_scope else storage.TEXT_PREFIX
    if apply:
        if not storage.enabled() or (message_scope and not storage.message_writes_enabled()):
            raise storage.StorageCryptoError("privacy_storage_not_enabled")
        storage.verify_configuration()
    condition = " OR ".join(f"({field} <> '' AND left({field}, %s) <> %s)" for field, _ in fields)
    params = tuple(part for _ in fields for part in (len(prefix), prefix))
    limit = min(100, max(1, int(limit)))
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("SET LOCAL lock_timeout = '2s'")
        cur.execute("SET LOCAL statement_timeout = '30s'")
        if not apply:
            cur.execute(f"SELECT count(*) FROM {table} WHERE ({condition})", params)
            count = int(cur.fetchone()[0])
            conn.rollback()
            return {"legacy_rows": count, "updated": 0}
        columns = ", ".join(field for field, _ in fields)
        cur.execute(f"SELECT {identity}, user_id, {columns} FROM {table} WHERE ({condition}) "
                    f"ORDER BY {identity} LIMIT %s FOR UPDATE SKIP LOCKED", (*params, limit))
        rows = cur.fetchall()
        for record_id, owner, *values in rows:
            encrypted = []
            for value, (_, purpose) in zip(values, fields):
                value = str(value or "")
                if message_scope:
                    plain = storage.open_message(value, owner)
                    result = value if value.startswith(prefix) else storage.seal_message(plain, owner)
                    verified = storage.open_message(result, owner)
                else:
                    plain = storage.open_text(value, owner, purpose=purpose)
                    result = value if value.startswith(prefix) else storage.seal_text(plain, owner, purpose=purpose)
                    verified = storage.open_text(result, owner, purpose=purpose)
                if verified != plain:
                    raise storage.StorageCryptoError("privacy_storage_verify_failed")
                encrypted.append(result)
            assignments = ", ".join(f"{field}=%s" for field, _ in fields)
            cur.execute(f"UPDATE {table} SET {assignments} WHERE {identity}=%s AND user_id=%s",
                        (*encrypted, record_id, owner))
            if cur.rowcount != 1:
                raise storage.StorageCryptoError("privacy_storage_migration_conflict")
        conn.commit()
        return {"updated": len(rows)}
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def migrate_shares(*, apply=False, limit=25):
    import json
    from db.database import get_connection
    if apply:
        if not storage.enabled():
            raise storage.StorageCryptoError("privacy_storage_not_enabled")
        storage.verify_configuration()
    predicate = "(NOT (snapshot_json ? 'encrypted_snapshot') OR (title <> '' AND left(title, 5) <> %s))"
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("SET LOCAL lock_timeout = '2s'")
        cur.execute("SET LOCAL statement_timeout = '30s'")
        if not apply:
            cur.execute("SELECT count(*) FROM velia_conversation_shares WHERE " + predicate, (storage.TEXT_PREFIX,))
            count = int(cur.fetchone()[0])
            conn.rollback()
            return {"legacy_rows": count, "updated": 0}
        cur.execute("SELECT share_id, user_id, title, snapshot_json FROM velia_conversation_shares WHERE " +
                    predicate + " ORDER BY share_id LIMIT %s FOR UPDATE SKIP LOCKED",
                    (storage.TEXT_PREFIX, min(100, max(1, int(limit)))))
        rows = cur.fetchall()
        for share_id, owner, title, snapshot in rows:
            if isinstance(snapshot, str):
                snapshot = json.loads(snapshot)
            if not isinstance(snapshot, dict):
                raise storage.StorageCryptoError("privacy_share_invalid")
            if "encrypted_snapshot" in snapshot:
                plain = storage.open_json(snapshot["encrypted_snapshot"], owner, purpose="share_snapshot")
                encrypted = snapshot
            else:
                plain = snapshot
                encrypted = {"encrypted_snapshot": storage.seal_json(plain, owner, purpose="share_snapshot")}
            original_title = storage.open_text(title, owner, purpose="share_title")
            new_title = title if str(title).startswith(storage.TEXT_PREFIX) else storage.seal_text(original_title, owner, purpose="share_title")
            if storage.open_json(encrypted["encrypted_snapshot"], owner, purpose="share_snapshot") != plain or storage.open_text(new_title, owner, purpose="share_title") != original_title:
                raise storage.StorageCryptoError("privacy_storage_verify_failed")
            cur.execute("UPDATE velia_conversation_shares SET title=%s, snapshot_json=%s::jsonb WHERE share_id=%s AND user_id=%s",
                        (new_title, json.dumps(encrypted, ensure_ascii=False), share_id, owner))
            if cur.rowcount != 1:
                raise storage.StorageCryptoError("privacy_storage_migration_conflict")
        conn.commit()
        return {"updated": len(rows)}
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def release_maintenance(*, apply=False, max_seconds=45, batches_per_scope=5):
    """Bounded release maintenance. Count-only by default; no new workers.
    Caller must separately establish backup/recovery readiness before apply.
    """
    from db.database import get_connection
    started = time.monotonic()
    tables = {"messages": "velia_messages", "profiles": "velia_user_profiles",
              "memory": "velia_memory_shadow_outbox", "attachments": "velia_attachments",
              "jobs": "velia_background_chat", "shares": "velia_conversation_shares"}
    if apply and not storage.message_writes_enabled():
        raise storage.StorageCryptoError("privacy_storage_not_enabled")
    result = {}
    for scope, table in tables.items():
        if time.monotonic() - started >= max_seconds:
            break
        conn = get_connection()
        cur = conn.cursor()
        try:
            cur.execute("SELECT to_regclass(%s)", (table,))
            exists = bool(cur.fetchone()[0])
        finally:
            cur.close()
            conn.close()
        if not exists:
            result[scope] = {"present": False}
            continue
        action = migrate if scope == "attachments" else migrate_shares if scope == "shares" else lambda **kw: migrate_text_records(scope, **kw)
        updated = 0
        if apply:
            for _ in range(min(5, max(1, int(batches_per_scope)))):
                if time.monotonic() - started >= max_seconds:
                    break
                count = action(apply=True, limit=50)["updated"]
                updated += count
                if count < 50:
                    break
        stats = action(apply=False)
        remaining = stats.get("legacy_rows", stats.get("legacy_ready_rows", 0))
        result[scope] = {"present": True, "updated": updated, "remaining": remaining}
    return result


def release_report():
    mode = os.getenv("VELIA_STORAGE_MIGRATION_MODE", "").strip().lower()
    if mode not in {"inspect", "apply"}:
        return
    if mode == "apply" and os.getenv("VELIA_STORAGE_MIGRATION_BACKUP_VERIFIED", "").strip().lower() != "true":
        raise storage.StorageCryptoError("privacy_migration_backup_not_verified")
    try:
        report = release_maintenance(apply=(mode == "apply"))
    except Exception:
        raise storage.StorageCryptoError("privacy_storage_migration_failed") from None
    import json
    print("VELYON_STORAGE_MIGRATION_REPORT " + json.dumps(report, sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--scope", choices=["attachments", "messages", "profiles", "memory", "jobs", "shares"], default="attachments")
    parser.add_argument("--limit", type=int, default=25)
    args = parser.parse_args()
    try:
        result = (migrate(apply=args.apply, limit=args.limit) if args.scope == "attachments"
                  else migrate_shares(apply=args.apply, limit=args.limit) if args.scope == "shares"
                  else migrate_text_records(args.scope, apply=args.apply, limit=args.limit))
    except Exception:
        print("VELYON_STORAGE_MIGRATION_FAILED", flush=True)
        return 1
    print("VELYON_STORAGE_MIGRATION " + " ".join(f"{key}={value}" for key, value in result.items()), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
