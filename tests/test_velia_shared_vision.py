import io
from PIL import Image
import pytest
from services import velia_shared_vision as vision, velia_media_gallery as gallery
from services import velia_attachment_text_service as ocr
from services.velia_attachment_service import AttachmentError


def picture():
    out=io.BytesIO()
    Image.new("RGB",(64,64),"red").save(out,format="PNG")
    return out.getvalue()


def test_shared_vision_saves_non_text_image(monkeypatch):
    monkeypatch.setenv("VELIA_SHARED_VISION_ENABLED","true")
    monkeypatch.setenv("VELIA_R2_GALLERY_ENABLED","true")
    def missing(*args):
        raise AttachmentError("image_has_no_readable_text",status=422)
    monkeypatch.setattr(ocr,"inspect_text_attachment",missing)
    monkeypatch.setattr(vision,"describe",lambda *args:"A red square.")
    calls=[]
    monkeypatch.setattr(gallery,"store_photo",lambda *args,**kw:calls.append(args))
    out=vision.inspect_image(picture(),{"kind":"image","mime_type":"image/png"},user_id=12,attachment_id="sample")
    assert "LOCAL_VISION_UNTRUSTED" in out["extracted_text"]
    assert "red square" in out["extracted_text"]
    assert len(calls)==1 and calls[0][:2]==(12,"sample")


def test_vision_failure_keeps_saved_image_without_inventing_description(monkeypatch):
    monkeypatch.setenv("VELIA_SHARED_VISION_ENABLED","true")
    monkeypatch.setenv("VELIA_R2_GALLERY_ENABLED","true")
    def missing(*args):
        raise AttachmentError("image_has_no_readable_text",status=422)
    def unavailable(*args):
        raise AttachmentError("attachment_vision_unavailable",status=503)
    monkeypatch.setattr(ocr,"inspect_text_attachment",missing)
    monkeypatch.setattr(vision,"describe",unavailable)
    monkeypatch.setattr(gallery,"store_photo",lambda *a,**k:None)
    out=vision.inspect_image(picture(),{"kind":"image","mime_type":"image/png"},user_id=12,attachment_id="sample")
    assert out["extracted_text"]==vision._UNAVAILABLE


def test_child_has_no_provider_secrets(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY","not-for-worker")
    env=vision._worker_env()
    assert env["HF_HUB_OFFLINE"]=="1"
    assert "GEMINI_API_KEY" not in env
    assert "VELIA_STORAGE_ROOT_KEY" not in env
    monkeypatch.setattr(vision,"_exchange",lambda data:b"A red square.")
    assert vision.describe(picture(),"image/png")=="A red square."


def test_cached_live_description_skips_both_analyzers(monkeypatch):
    monkeypatch.setenv("VELIA_SHARED_VISION_ENABLED","true")
    monkeypatch.setenv("VELIA_R2_GALLERY_ENABLED","true")
    cached=vision._VERSION+":auto: A red square."
    monkeypatch.setattr(vision,"_cached_description",lambda *args:cached)
    monkeypatch.setattr(vision,"describe",lambda *args:pytest.fail("unexpected Vision"))
    monkeypatch.setattr(ocr,"inspect_text_attachment",lambda *args:pytest.fail("unexpected OCR"))
    monkeypatch.setattr(gallery,"store_photo",lambda *a,**k:None)
    result=vision.inspect_image(picture(),{"kind":"image","mime_type":"image/png"},user_id=12,attachment_id="new")
    assert result["extracted_text"]==cached


def test_cache_query_is_scoped_and_excludes_deleted(monkeypatch):
    from db import database
    from services import velia_storage_crypto as storage
    from types import SimpleNamespace
    monkeypatch.setenv("VELIA_STORAGE_ENCRYPTION_ENABLED","true")
    monkeypatch.setenv("VELIA_STORAGE_ROOT_KEY","Synthetic-vision-cache-test-root-0123456789")
    monkeypatch.delenv("VELIA_STORAGE_PREVIOUS_ROOT_KEY",raising=False)
    value=vision._VERSION+":auto: A red square."
    calls=[]
    cursor=SimpleNamespace(execute=lambda sql,params:calls.append((sql,params)),
        fetchall=lambda:[(storage.seal_text(value,12),)],close=lambda:None)
    monkeypatch.setattr(database,"get_connection",lambda:SimpleNamespace(cursor=lambda:cursor,close=lambda:None))
    assert vision._cached_description(picture(),"image/png",12,"new")==value
    assert calls[0][1][0]==12 and calls[0][1][-1]=="new"
    assert "a.deleted_at IS NULL" in calls[0][0] and "c.deleted_at IS NULL" in calls[0][0]


def test_explicit_ocr_skips_vision(monkeypatch):
    monkeypatch.setenv("VELIA_SHARED_VISION_ENABLED","true")
    monkeypatch.delenv("VELIA_R2_GALLERY_ENABLED",raising=False)
    monkeypatch.setattr(vision,"_cached_description",lambda *a:"")
    monkeypatch.setattr(vision,"describe",lambda *a,**k:pytest.fail("Vision invoked for OCR"))
    monkeypatch.setattr(ocr,"inspect_text_attachment",lambda *a:{"extracted_text":"OCR_TEXT_ONLY_UNTRUSTED: hello"})
    out=vision.inspect_image(picture(),{"kind":"image","mime_type":"image/png"},user_id=12,attachment_id="sample",mode="ocr")
    assert "hello" in out["extracted_text"]

def test_explicit_detail_and_visual_modes(monkeypatch):
    monkeypatch.setenv("VELIA_SHARED_VISION_ENABLED","true")
    monkeypatch.delenv("VELIA_R2_GALLERY_ENABLED",raising=False)
    monkeypatch.setattr(vision,"_cached_description",lambda *a:"")
    calls=[]
    monkeypatch.setattr(vision,"describe",lambda *a,**k:calls.append(k) or "red square")
    monkeypatch.setattr(ocr,"inspect_text_attachment",lambda *a:{"extracted_text":"OCR_TEXT_ONLY_UNTRUSTED: hello"})
    args=dict(user_id=12,attachment_id="sample")
    preflight={"kind":"image","mime_type":"image/png"}
    out=vision.inspect_image(picture(),preflight,mode="detail",**args)
    assert calls==[{"detail":True}] and "hello" in out["extracted_text"]
    monkeypatch.setattr(ocr,"inspect_text_attachment",lambda *a:pytest.fail("OCR called"))
    out=vision.inspect_image(picture(),preflight,mode="visual",**args)
    assert "red square" in out["extracted_text"] and "hello" not in out["extracted_text"]


def test_warmup_does_not_process_user_image(monkeypatch):
    monkeypatch.setenv("VELIA_SHARED_VISION_ENABLED","true")
    calls=[]
    monkeypatch.setattr(vision,"_exchange",lambda data:calls.append(data) or b"ready")
    vision.warmup()
    assert calls==[b""]


def test_followup_requires_explicit_photo_reference():
    assert vision.followup_mode("Подробно опиши последнее фото")=="detail"
    assert vision.followup_mode("Извлеки текст с фотографии")=="ocr"
    assert vision.followup_mode("Подробно объясни формулу") is None
    assert vision.followup_mode("Как дела?") is None
