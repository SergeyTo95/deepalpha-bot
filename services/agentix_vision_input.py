"""Strict, ephemeral image upload and local CPU-only analysis for Agentix."""
import base64
import binascii
import hashlib
import io
import re
import warnings
from PIL import Image

MAX_BYTES=3*1024*1024
MAX_PIXELS=8_000_000
MAX_SIDE=4096
MAX_BODY=4*1024*1024+4096
MIME_FORMAT={"image/jpeg":"JPEG","image/png":"PNG","image/webp":"WEBP"}
MODES={"visual","detail","ocr"}
DATA=re.compile(r"data:(image/(?:jpeg|png|webp));base64,([A-Za-z0-9+/]+={0,2})")


class VisionError(ValueError):
    def __init__(self,code,status=400):
        super().__init__(code)
        self.code,self.status=code,status


def normalize(payload):
    if not isinstance(payload,dict) or set(payload)-{"image","mode"}:
        raise VisionError("unsupported_parameter")
    mode=payload.get("mode","visual")
    if not isinstance(mode,str) or mode not in MODES:
        raise VisionError("invalid_mode")
    value=payload.get("image")
    if not isinstance(value,str) or len(value)>MAX_BODY:
        raise VisionError("invalid_image",413 if isinstance(value,str) else 400)
    match=DATA.fullmatch(value)
    if not match:
        raise VisionError("inline_image_required")
    mime,encoded=match.groups()
    if len(encoded)>4*((MAX_BYTES+2)//3):
        raise VisionError("image_too_large",413)
    try:
        raw=base64.b64decode(encoded,validate=True)
    except (ValueError,binascii.Error):
        raise VisionError("invalid_image") from None
    if not raw or len(raw)>MAX_BYTES:
        raise VisionError("image_too_large",413)
    return {"mode":mode,"mime":mime,"raw":raw,"digest":hashlib.sha256(raw).hexdigest()}


def verify(data):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error",Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data["raw"])) as image:
                if image.format!=MIME_FORMAT[data["mime"]]:
                    raise VisionError("image_type_mismatch",415)
                w,h=image.size
                if not 0<w<=MAX_SIDE or not 0<h<=MAX_SIDE or w*h>MAX_PIXELS:
                    raise VisionError("image_dimensions_rejected",413)
                if getattr(image,"n_frames",1)!=1:
                    raise VisionError("animated_image_unsupported",415)
                image.verify()
            # Also decode the pixel stream to reject truncated or invalid data.
            with Image.open(io.BytesIO(data["raw"])) as image:
                image.load()
        return w,h
    except VisionError:
        raise
    except (Image.DecompressionBombError,Image.DecompressionBombWarning):
        raise VisionError("image_dimensions_rejected",413) from None
    except (OSError,ValueError,SyntaxError):
        raise VisionError("invalid_image",415) from None


def analyze(data):
    """No gallery, cloud provider, persistent attachment or remote image URL."""
    from services import velia_shared_vision as vision
    from services.velia_attachment_text_service import ocr_image
    from services.velia_attachment_service import AttachmentError
    mode=data["mode"]
    try:
        if mode=="ocr":
            text=ocr_image(data["raw"])
            if not isinstance(text,str) or not text.strip():
                raise VisionError("image_has_no_readable_text",422)
            return {"kind":"ocr","text":text[:20000],"visual_analysis":False}
        if not vision.enabled():
            raise VisionError("vision_unavailable",503)
        text=vision.describe(data["raw"],data["mime"],detail=mode=="detail")
        if not isinstance(text,str) or not text.strip():
            raise VisionError("vision_unavailable",503)
        return {"kind":"visual","description":text[:4000],"visual_analysis":True}
    except AttachmentError as exc:
        status=exc.status if exc.status in (415,422,429,503,504) else 503
        raise VisionError("image_analysis_failed",status) from None
