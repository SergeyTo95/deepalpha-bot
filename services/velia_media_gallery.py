"""Private, encrypted R2 photo storage. Existing backend only; disabled by default."""
import io
import os
import re
import uuid
import logging
import threading
from functools import lru_cache
from PIL import Image, ImageOps
from db.database import get_connection
from services import velia_storage_crypto as crypto
from services.velia_attachment_service import AttachmentError, _verify_image

LOG = logging.getLogger(__name__)
_SCHEMA_READY = False
_SCHEMA_LOCK = threading.Lock()
_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_OBJECT_BYTES = 50 * 1024 * 1024
QUOTAS = {"free": 50_000_000, "plus": 500_000_000, "pro": 2_000_000_000, "max": 10_000_000_000}


def enabled():
    return os.getenv("VELIA_R2_GALLERY_ENABLED", "").strip().lower() in {"true", "1", "yes", "on"}


def config():
    account = os.getenv("VELIA_R2_ACCOUNT_ID", "").strip()
    bucket = os.getenv("VELIA_R2_BUCKET", "velyon-media").strip()
    access = os.getenv("VELIA_R2_ACCESS_KEY_ID", "").strip()
    secret = os.getenv("VELIA_R2_SECRET_ACCESS_KEY", "").strip()
    if not re.fullmatch(r"[0-9a-f]{32}", account) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket) or not access or not secret or not crypto.enabled():
        raise AttachmentError("gallery_storage_unavailable", status=503)
    return account, bucket, access, secret


@lru_cache(maxsize=1)
def _client(account, access, secret):
    import boto3
    from botocore.config import Config
    return boto3.client("s3", endpoint_url=f"https://{account}.r2.cloudflarestorage.com",
        region_name="auto", aws_access_key_id=access, aws_secret_access_key=secret,
        config=Config(signature_version="s3v4", connect_timeout=4, read_timeout=20,
            retries={"total_max_attempts": 2, "mode": "standard"}, max_pool_connections=8,
            request_checksum_calculation="when_required", response_checksum_validation="when_required"))


def _r2():
    account, bucket, access, secret = config()
    return _client(account, access, secret), bucket


def ensure_schema():
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return
    with _SCHEMA_LOCK:
        if _SCHEMA_READY:
            return
        conn = get_connection()
        cur = conn.cursor()
        try:
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_media_gallery (
                attachment_id TEXT PRIMARY KEY, user_id BIGINT NOT NULL,
                object_key TEXT NOT NULL UNIQUE, stored_bytes BIGINT NOT NULL,
                mime_type TEXT NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL,
                state TEXT NOT NULL CHECK (state IN ('uploading','ready','delete_pending')),
                created_at TIMESTAMP NOT NULL DEFAULT NOW(), updated_at TIMESTAMP NOT NULL DEFAULT NOW()
            )""")
            cur.execute("ALTER TABLE velia_media_gallery ADD COLUMN IF NOT EXISTS draft_until TIMESTAMP NULL")
            cur.execute("CREATE INDEX IF NOT EXISTS velia_gallery_owner_idx ON velia_media_gallery(user_id, created_at DESC, attachment_id)")
            cur.execute("CREATE INDEX IF NOT EXISTS velia_gallery_cleanup_idx ON velia_media_gallery(state, updated_at)")
            conn.commit()
            _SCHEMA_READY = True
        finally:
            cur.close()
            conn.close()


def optimize_image(raw, mime, *, preserve=False):
    _verify_image(raw, mime)
    try:
        with Image.open(io.BytesIO(raw)) as source:
            image = ImageOps.exif_transpose(source)
            # Never resize screenshots/PNG or an explicitly preserved source.
            # Re-encode to strip EXIF/GPS and other embedded metadata.
            alpha = "A" in image.getbands() or "transparency" in image.info
            image = image.convert("RGBA" if alpha else "RGB")
            image.info.clear()
            lossless = preserve or mime == "image/png" or alpha
            if not lossless:
                image.thumbnail((1920, 1920), Image.Resampling.LANCZOS)
            output = io.BytesIO()
            image.save(output, format="WEBP", lossless=lossless, quality=85, method=3)
            result = output.getvalue()
            if not result or len(result) > MAX_OBJECT_BYTES:
                raise AttachmentError("gallery_image_too_large", status=413)
            return result, image.width, image.height
    except AttachmentError:
        raise
    except (OSError, ValueError, Image.DecompressionBombError):
        raise AttachmentError("invalid_image", status=415) from None


def _quota(user_id):
    from services.velia_mobile_commercial_service import commercial_state_for_user
    state = commercial_state_for_user(int(user_id))
    # Actual current entitlement is resolved server side; no client-supplied plan.
    return QUOTAS.get(str((state.get("account") or {}).get("plan_code", "free")).lower(), QUOTAS["free"])


def store_photo(user_id, attachment_id, raw, mime, *, preserve=False,draft=False):
    if not enabled() or mime not in _IMAGE_TYPES:
        return
    ensure_schema()
    client, bucket = _r2()
    data, width, height = optimize_image(raw, mime, preserve=preserve)
    # Use a separate cryptographic purpose. Bind object content to this attachment.
    encrypted = crypto.seal_media(data, user_id, attachment_id)
    key = "photos/" + uuid.uuid4().hex
    quota = _quota(user_id)
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (f"velia:gallery:{int(user_id)}",))
        cur.execute("SELECT 1 FROM velia_attachments WHERE attachment_id=%s AND user_id=%s AND deleted_at IS NULL AND extraction_status='failed' FOR UPDATE", (attachment_id, int(user_id)))
        if not cur.fetchone():
            raise AttachmentError("attachment_reservation_lost", status=409)
        cur.execute("SELECT state FROM velia_media_gallery WHERE attachment_id=%s AND user_id=%s", (attachment_id, int(user_id)))
        if cur.fetchone():
            raise AttachmentError("gallery_upload_pending", status=409)
        cur.execute("SELECT COALESCE(SUM(stored_bytes),0) FROM velia_media_gallery WHERE user_id=%s", (int(user_id),))
        if int(cur.fetchone()[0]) + len(encrypted) > quota:
            raise AttachmentError("gallery_quota_exceeded", status=413)
        cur.execute("""INSERT INTO velia_media_gallery(attachment_id,user_id,object_key,stored_bytes,mime_type,width,height,state,draft_until)
            VALUES (%s,%s,%s,%s,'image/webp',%s,%s,'uploading',CASE WHEN %s THEN NOW()+INTERVAL '24 hours' ELSE NULL END)""",
            (attachment_id, int(user_id), key, len(encrypted), width, height,bool(draft)))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()
    try:
        client.put_object(Bucket=bucket, Key=key, Body=encrypted, ContentType="application/octet-stream",
                          CacheControl="private, no-store")
        conn = get_connection()
        cur = conn.cursor()
        try:
            cur.execute("UPDATE velia_media_gallery SET state='ready',updated_at=NOW() WHERE attachment_id=%s AND user_id=%s AND object_key=%s AND state='uploading'",
                        (attachment_id,int(user_id),key))
            if cur.rowcount != 1:
                raise AttachmentError("gallery_upload_pending", status=409)
            conn.commit()
        finally:
            cur.close()
            conn.close()
    except Exception:
        # Keep durable metadata for cleanup of ambiguous PUT results.
        LOG.warning("VELYON_GALLERY_UPLOAD_FAILED")
        raise AttachmentError("gallery_storage_unavailable", status=503) from None


def list_photos(user_id, *, limit=40, before=None):
    ensure_schema()
    limit = max(1, min(100, int(limit)))
    quota = _quota(user_id)
    conn = get_connection()
    cur = conn.cursor()
    try:
        params = [int(user_id)]
        where = ""
        if before:
            where = " AND (g.created_at,g.attachment_id) < (SELECT created_at,attachment_id FROM velia_media_gallery WHERE attachment_id=%s AND user_id=%s)"
            params.extend([str(before), int(user_id)])
        cur.execute("""SELECT g.attachment_id,g.stored_bytes,g.mime_type,g.width,g.height,g.created_at,a.conversation_id
            FROM velia_media_gallery g JOIN velia_attachments a ON a.attachment_id=g.attachment_id AND a.user_id=g.user_id
            WHERE g.user_id=%s AND g.state='ready' AND a.deleted_at IS NULL AND a.extraction_status='ready'""" +
            where + " ORDER BY g.created_at DESC,g.attachment_id DESC LIMIT %s", (*params,limit+1))
        rows = cur.fetchall()
        cur.execute("SELECT COALESCE(SUM(stored_bytes),0) FROM velia_media_gallery WHERE user_id=%s", (int(user_id),))
        used = int(cur.fetchone()[0])
        photos = [{"id":str(r[0]),"size_bytes":int(r[1]),"mime_type":r[2],"width":int(r[3]),"height":int(r[4]),
            "created_at":str(r[5]),"conversation_id":str(r[6])} for r in rows[:limit]]
        return {"photos":photos,"next_cursor":photos[-1]["id"] if len(rows)>limit else None,
                "used_bytes":used,"quota_bytes":quota}
    finally:
        cur.close()
        conn.close()


def read_photo(user_id, attachment_id):
    ensure_schema()
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("""SELECT g.object_key,g.stored_bytes,g.mime_type FROM velia_media_gallery g
            JOIN velia_attachments a ON a.attachment_id=g.attachment_id AND a.user_id=g.user_id
            WHERE g.attachment_id=%s AND g.user_id=%s AND g.state='ready'
            AND a.deleted_at IS NULL AND a.extraction_status='ready'""", (str(attachment_id),int(user_id)))
        row = cur.fetchone()
    finally:
        cur.close()
        conn.close()
    if not row:
        return None
    key,size,mime = row
    if not 0 < int(size) <= MAX_OBJECT_BYTES+256:
        raise AttachmentError("gallery_storage_unavailable", status=503)
    try:
        client,bucket = _r2()
        response = client.get_object(Bucket=bucket,Key=key)
        body = response["Body"]
        try:
            data = body.read(int(size)+1)
        finally:
            body.close()
        if len(data) != int(size):
            raise ValueError("size")
        plain = crypto.open_media(data,user_id,attachment_id)
        conn = get_connection()
        cur = conn.cursor()
        try:
            cur.execute("""SELECT 1 FROM velia_media_gallery g JOIN velia_attachments a
                ON a.attachment_id=g.attachment_id AND a.user_id=g.user_id
                WHERE g.attachment_id=%s AND g.user_id=%s AND g.object_key=%s AND g.state='ready'
                  AND a.deleted_at IS NULL AND a.extraction_status='ready'""",(str(attachment_id),int(user_id),key))
            if not cur.fetchone():
                return None
        finally:
            cur.close()
            conn.close()
        return plain,mime
    except Exception:
        raise AttachmentError("gallery_storage_unavailable", status=503) from None


def delete_photos(user_id, ids=None, *, all_photos=False):
    """Remove photo access and OCR/link records atomically; remote deletion is durable."""
    ensure_schema()
    if not all_photos:
        if not isinstance(ids,list) or not 1<=len(ids)<=100:
            raise AttachmentError("gallery_invalid_selection")
        try:
            ids = list({str(uuid.UUID(str(x))) for x in ids})
        except (TypeError, ValueError, AttributeError):
            raise AttachmentError("gallery_invalid_selection") from None
    conn=get_connection()
    cur=conn.cursor()
    try:
        clause="" if all_photos else " AND g.attachment_id=ANY(%s)"
        params=(int(user_id),) if all_photos else (int(user_id),ids)
        cur.execute("""SELECT g.attachment_id FROM velia_media_gallery g
            JOIN velia_attachments a ON a.attachment_id=g.attachment_id AND a.user_id=g.user_id
            WHERE g.user_id=%s AND g.state='ready' AND a.deleted_at IS NULL
              AND a.extraction_status='ready'""" + clause + " FOR UPDATE OF a,g",params)
        selected=[r[0] for r in cur.fetchall()]
        if selected:
            cur.execute("DELETE FROM velia_message_attachments WHERE attachment_id=ANY(%s)",(selected,))
            cur.execute("""UPDATE velia_attachments SET content_bytes=%s, extracted_text='',sha256='',
                original_name='deleted attachment',width=NULL,height=NULL,deleted_at=NOW()
                WHERE user_id=%s AND attachment_id=ANY(%s)""",(b"",int(user_id),selected))
            cur.execute("""UPDATE velia_media_gallery SET state='delete_pending',updated_at=NOW()
                WHERE user_id=%s AND attachment_id=ANY(%s)""",(int(user_id),selected))
        conn.commit()
        return len(selected)
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def cleanup(limit=50):
    """Retry remote erasure from gallery/chat deletion and stale failed uploads."""
    if not enabled():
        return 0
    ensure_schema()
    client,bucket=_r2()
    conn=get_connection()
    cur=conn.cursor()
    try:
        # Expire only explicitly tagged abandoned drafts, never linked photos.
        cur.execute("""SELECT a.attachment_id,a.user_id FROM velia_attachments a
            JOIN velia_media_gallery g ON g.attachment_id=a.attachment_id AND g.user_id=a.user_id
            WHERE g.draft_until < NOW() AND a.deleted_at IS NULL AND a.extraction_status='ready'
            AND NOT EXISTS (SELECT 1 FROM velia_message_attachments ma WHERE ma.attachment_id=a.attachment_id)
            LIMIT %s FOR UPDATE OF a SKIP LOCKED""",(max(1,min(100,int(limit))),))
        for aid,uid in cur.fetchall():
            cur.execute("""UPDATE velia_attachments SET content_bytes=%s,extracted_text='',sha256='',
                original_name='deleted attachment',width=NULL,height=NULL,deleted_at=NOW()
                WHERE attachment_id=%s AND user_id=%s AND deleted_at IS NULL
                AND NOT EXISTS (SELECT 1 FROM velia_message_attachments WHERE attachment_id=%s)""",(b"",aid,uid,aid))
        # An upload cannot be reaped during its normal request window. Keep
        # metadata if the remote delete fails; do not silently forget objects.
        cur.execute("""SELECT g.attachment_id,g.object_key FROM velia_media_gallery g
            LEFT JOIN velia_attachments a ON a.attachment_id=g.attachment_id AND a.user_id=g.user_id
            WHERE g.state='delete_pending' OR
            (g.updated_at < NOW()-INTERVAL '1 hour' AND
                (a.attachment_id IS NULL OR a.deleted_at IS NOT NULL OR a.extraction_status<>'ready'))
            OR (g.state='ready' AND a.deleted_at IS NOT NULL)
            ORDER BY g.updated_at LIMIT %s FOR UPDATE OF g SKIP LOCKED""",(max(1,min(100,int(limit))),))
        rows=cur.fetchall()
        for aid,key in rows:
            try:
                client.delete_object(Bucket=bucket,Key=key)
            except Exception:
                LOG.warning("VELYON_GALLERY_DELETE_RETRY")
                continue
            cur.execute("DELETE FROM velia_media_gallery WHERE attachment_id=%s AND object_key=%s",(aid,key))
        conn.commit()
        return len(rows)
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def verify_r2():
    """Only a random synthetic encrypted object, never user photos or credentials."""
    if not enabled():
        return
    client,bucket=_r2()
    aid=str(uuid.uuid4())
    key="probes/"+aid
    plain=b"VELIA synthetic media connectivity probe"
    encrypted=crypto.seal_media(plain,1,aid)
    try:
        client.put_object(Bucket=bucket,Key=key,Body=encrypted,ContentType="application/octet-stream")
        response=client.get_object(Bucket=bucket,Key=key)
        body=response["Body"]
        try:
            actual=body.read(len(encrypted)+1)
        finally:
            body.close()
        if actual != encrypted or crypto.open_media(actual,1,aid)!=plain:
            raise ValueError("probe_integrity")
    finally:
        client.delete_object(Bucket=bucket,Key=key)
    from botocore.exceptions import ClientError
    try:
        client.head_object(Bucket=bucket,Key=key)
    except ClientError as exc:
        if str(exc.response.get("Error",{}).get("Code","")) not in {"404","NoSuchKey","NotFound"}:
            raise
    else:
        raise ValueError("probe_delete_failed")
    print("VELYON_R2_READY encrypted_put_get_delete=true",flush=True)
