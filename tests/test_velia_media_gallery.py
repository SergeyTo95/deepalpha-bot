import io
import pytest
from PIL import Image
from services import velia_media_gallery as gallery, velia_storage_crypto as crypto

@pytest.fixture
def ready(monkeypatch):
    monkeypatch.setenv("VELIA_STORAGE_ENCRYPTION_ENABLED","true")
    monkeypatch.setenv("VELIA_STORAGE_ROOT_KEY","Synthetic-gallery-only-root-123456789012345")
    monkeypatch.delenv("VELIA_STORAGE_PREVIOUS_ROOT_KEY",raising=False)
    return crypto

def test_image_resize_and_metadata_removed():
    original=Image.new("RGB",(2300,1100),"white")
    original.getexif()[271]="Synthetic Camera"
    raw=io.BytesIO()
    original.save(raw,format="JPEG",exif=original.getexif())
    optimized,w,h=gallery.optimize_image(raw.getvalue(),"image/jpeg")
    assert w==1920 and h<1100
    with Image.open(io.BytesIO(optimized)) as image:
        assert image.format=="WEBP" and not image.getexif()

def test_png_preserves_dimensions_and_alpha():
    raw=io.BytesIO()
    Image.new("RGBA",(2050,30),(12,23,34,123)).save(raw,format="PNG")
    data,w,h=gallery.optimize_image(raw.getvalue(),"image/png")
    assert (w,h)==(2050,30)
    with Image.open(io.BytesIO(data)) as image:
        assert image.getpixel((0,0))==(12,23,34,123)

def test_media_owner_attachment_and_tamper_binding(ready):
    data=b"synthetic photo"
    secret=ready.seal_media(data,23,"photo-a")
    assert data not in secret
    assert ready.open_media(secret,23,"photo-a")==data
    for uid,aid in [(24,"photo-a"),(23,"photo-b")]:
        with pytest.raises(ready.StorageCryptoError):
            ready.open_media(secret,uid,aid)
    with pytest.raises(ready.StorageCryptoError):
        ready.open_media(secret[:-1]+bytes([secret[-1]^1]),23,"photo-a")

def test_disabled_never_connects(monkeypatch):
    monkeypatch.delenv("VELIA_R2_GALLERY_ENABLED",raising=False)
    monkeypatch.setattr(gallery,"_r2",lambda:pytest.fail("unexpected request"))
    assert gallery.store_photo(23,"photo",b"test","image/png") is None

def test_config_rejects_invalid_account_and_missing_keys(ready,monkeypatch):
    monkeypatch.setenv("VELIA_R2_ACCOUNT_ID","https://untrusted.invalid")
    monkeypatch.delenv("VELIA_R2_ACCESS_KEY_ID",raising=False)
    with pytest.raises(gallery.AttachmentError):
        gallery.config()

def test_gallery_delete_rejects_invalid_ids(monkeypatch):
    monkeypatch.setattr(gallery,"ensure_schema",lambda:None)
    monkeypatch.setattr(gallery,"get_connection",lambda:pytest.fail("unexpected DB"))
    with pytest.raises(gallery.AttachmentError):
        gallery.delete_photos(23,["not-id"])


def test_quota_uses_server_entitlement(monkeypatch):
    from services import velia_mobile_commercial_service as commercial
    monkeypatch.setattr(commercial,"commercial_state_for_user",lambda uid:{"ok":True,"account":{"plan_code":"pro"}})
    assert gallery._quota(23)==2_000_000_000


def test_r2_probe_synthetic_roundtrip_and_deletion(ready,monkeypatch,capsys):
    from botocore.exceptions import ClientError
    class FakeR2:
        def __init__(self): self.objects={}
        def put_object(self,**kwargs):
            assert kwargs["Key"].startswith("probes/")
            assert b"synthetic media connectivity probe" not in kwargs["Body"]
            self.objects[kwargs["Key"]]=kwargs["Body"]
        def get_object(self,**kwargs):
            return {"Body":io.BytesIO(self.objects[kwargs["Key"]])}
        def delete_object(self,**kwargs):
            self.objects.pop(kwargs["Key"],None)
        def head_object(self,**kwargs):
            if kwargs["Key"] not in self.objects:
                raise ClientError({"Error":{"Code":"404"}},"HeadObject")
            return {}
    fake=FakeR2()
    monkeypatch.setenv("VELIA_R2_GALLERY_ENABLED","true")
    monkeypatch.setattr(gallery,"_r2",lambda:(fake,"synthetic"))
    gallery.verify_r2()
    assert fake.objects=={}
    assert "VELYON_R2_READY" in capsys.readouterr().out
