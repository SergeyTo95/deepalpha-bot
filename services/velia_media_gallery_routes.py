"""Owner-authenticated gallery API, no public R2 URLs or credentials."""
import asyncio
import logging
from contextlib import suppress
from aiohttp import web
from services import velia_media_gallery as gallery
from services.velia_attachment_service import AttachmentError

LOG = logging.getLogger(__name__)


def setup_gallery_routes(app):
    from velia_mobile_attachment_routes import _require_mobile_auth, _json_response, _attachment_api_unavailable_error
    def owner(request):
        if _attachment_api_unavailable_error():
            raise AttachmentError("gallery_unavailable",status=503)
        auth=_require_mobile_auth(request)
        if not auth:
            raise AttachmentError("unauthorized",status=401)
        if not gallery.enabled():
            raise AttachmentError("gallery_unavailable",status=503)
        return int(auth["user_id"])

    def failure(exc):
        if isinstance(exc,AttachmentError):
            return _json_response({"ok":False,"error":exc.code},status=exc.status)
        LOG.warning("VELYON_GALLERY_REQUEST_FAILED")
        return _json_response({"ok":False,"error":"gallery_storage_unavailable"},status=503)

    async def listing(request):
        try:
            uid=owner(request)
            limit=int(request.query.get("limit","40"))
            before=request.query.get("before")
            result=await asyncio.to_thread(gallery.list_photos,uid,limit=limit,before=before)
            return _json_response({"ok":True,**result})
        except Exception as exc:
            return failure(exc)

    async def content(request):
        try:
            uid=owner(request)
            photo=await asyncio.to_thread(gallery.read_photo,uid,request.match_info["attachment_id"])
            if not photo:
                return _json_response({"ok":False,"error":"attachment_not_found"},status=404)
            data,mime=photo
            return web.Response(body=data,content_type=mime,headers={
                "Cache-Control":"private, no-store","Pragma":"no-cache",
                "X-Content-Type-Options":"nosniff","Cross-Origin-Resource-Policy":"same-origin",
                "Content-Disposition":"inline"})
        except Exception as exc:
            return failure(exc)

    async def remove(request):
        try:
            uid=owner(request)
            if request.content_length is not None and request.content_length>16384:
                raise AttachmentError("gallery_invalid_selection",status=413)
            raw=bytearray()
            async for chunk in request.content.iter_chunked(4096):
                raw.extend(chunk)
                if len(raw)>16384:
                    raise AttachmentError("gallery_invalid_selection",status=413)
            import json
            try:
                payload=json.loads(raw)
            except (ValueError,UnicodeError):
                raise AttachmentError("gallery_invalid_selection") from None
            if not isinstance(payload,dict):
                raise AttachmentError("gallery_invalid_selection")
            all_photos=payload.get("all") is True
            if all_photos and (payload.get("confirm")!="DELETE_ALL_PHOTOS" or payload.get("ids")):
                raise AttachmentError("gallery_confirmation_required")
            deleted=await asyncio.to_thread(gallery.delete_photos,uid,payload.get("ids"),all_photos=all_photos)
            # Logical removal is immediate. The durable queue retries physical removal.
            try:
                if deleted:
                    await asyncio.to_thread(gallery.cleanup, min(5,deleted))
            except Exception:
                LOG.warning("VELYON_GALLERY_CLEANUP_DEFERRED")
            return _json_response({"ok":True,"removed":deleted,"purge":"scheduled"})
        except Exception as exc:
            return failure(exc)

    async def cleanup_loop(application):
        if not gallery.enabled():
            yield
            return
        async def worker():
            while True:
                try:
                    await asyncio.to_thread(gallery.cleanup,50)
                except Exception:
                    LOG.warning("VELYON_GALLERY_CLEANUP_DEFERRED")
                await asyncio.sleep(300)
        task=asyncio.create_task(worker())
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
    app.cleanup_ctx.append(cleanup_loop)
    app.router.add_get("/mobile-api/v1/gallery",listing)
    app.router.add_get("/mobile-api/v1/gallery/{attachment_id}/content",content)
    app.router.add_post("/mobile-api/v1/gallery/delete",remove)
