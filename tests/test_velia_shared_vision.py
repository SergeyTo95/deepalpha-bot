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
    def run(args,**kw):
        assert kw["env"]["HF_HUB_OFFLINE"]=="1"
        assert "GEMINI_API_KEY" not in kw["env"]
        assert "VELIA_STORAGE_ROOT_KEY" not in kw["env"]
        assert kw["timeout"]==55
        return type("Result",(),{"stdout":b"A red square."})()
    monkeypatch.setattr(vision.subprocess,"run",run)
    assert vision.describe(picture(),"image/png")=="A red square."
