"""Authenticated nutrition entry point; existing conversation API handles chat."""
import asyncio
from aiohttp import web
from services import velia_chat_service as chat, velia_nutrition_service as nutrition

def setup_routes(app,authenticate,available):
    def error(code,status):return web.json_response({"ok":False,"error":code},status=status)
    def owner(request):
        auth=authenticate(request)
        return int(auth["user_id"]) if auth else None
    async def status(request):
        uid=owner(request)
        if uid is None:return error("unauthorized",401)
        return web.json_response({"ok":True,"available":bool(available() and nutrition.enabled())})
    async def create(request):
        uid=owner(request)
        if uid is None:return error("unauthorized",401)
        if not available() or not nutrition.enabled() or not chat.is_velia_chat_enabled_for_user(uid):return error("nutrition_unavailable",503)
        result=await asyncio.to_thread(chat.create_conversation,uid,"Нутрициологический центр",nutrition_center=True)
        return web.json_response({"ok":True,"conversation":result},status=201)
    async def listing(request):
        uid=owner(request)
        if uid is None:return error("unauthorized",401)
        if not available() or not nutrition.enabled():return error("nutrition_unavailable",503)
        results=await asyncio.to_thread(chat.list_conversations,uid,limit=100,nutrition_only=True)
        return web.json_response({"ok":True,"conversations":results})
    async def diary(request):
        uid=owner(request)
        if uid is None:return error("unauthorized",401)
        if not available() or not nutrition.enabled():return error("nutrition_unavailable",503)
        if request.method=="DELETE":
            try:data=await request.json()
            except Exception:return error("invalid_request",400)
            if data!={"confirm":"DELETE_NUTRITION_DIARY"}:return error("invalid_request",400)
            count=await asyncio.to_thread(nutrition.erase_diary,uid)
            return web.json_response({"ok":True,"deleted":count})
        data=await asyncio.to_thread(nutrition.diary,uid,7)
        return web.json_response({"ok":True,**data})
    app.router.add_get("/mobile-api/v1/nutrition/status",status)
    app.router.add_get("/mobile-api/v1/nutrition/conversations",listing)
    app.router.add_post("/mobile-api/v1/nutrition/conversations",create)
    app.router.add_get("/mobile-api/v1/nutrition/diary",diary)
    app.router.add_delete("/mobile-api/v1/nutrition/diary",diary)
