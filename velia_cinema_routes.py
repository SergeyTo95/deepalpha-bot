"""Authenticated owner-only Cinema canary. Uses existing Studio quotas and auth."""
import asyncio
import json

from aiohttp import web

from services import velia_cinema_service as cinema
from services.velia_cinema_plan import CinemaError
from services.velia_studio_service import StudioError

MAX_BODY = 1_100_000


async def _body(request):
    data = bytearray()
    async for chunk in request.content.iter_chunked(65536):
        data.extend(chunk)
        if len(data) > MAX_BODY:
            raise CinemaError("cinema_payload_too_large", 413)
    try:
        value = json.loads(data)
    except (ValueError, UnicodeError):
        raise CinemaError("cinema_invalid_json")
    if not isinstance(value, dict):
        raise CinemaError("cinema_invalid_json")
    return value


def setup_cinema_routes(app, require_auth, json_response):
    async def dispatch(request):
        auth = require_auth(request)
        if not auth:
            return json_response({"ok": False, "error": "unauthorized"}, status=401)
        user_id = int(auth["user_id"])
        if not cinema.authorized(user_id):
            return json_response({"ok": False, "error": "cinema_unavailable"}, status=404)
        action = request.match_info.route.name
        project_id = request.match_info.get("project_id")
        try:
            if action == "cinema_list":
                return json_response({"ok": True, "projects": await asyncio.to_thread(cinema.list_projects, user_id)})
            if action == "cinema_cast_preview":
                from services.velia_cinema_cast import asset_preview
                asset = await asyncio.to_thread(asset_preview,user_id,project_id,request.match_info["asset_id"])
                return json_response({"ok": True, "asset": asset})
            if action == "cinema_get":
                result = await asyncio.to_thread(cinema.refresh_project, user_id, project_id)
            else:
                data = await _body(request)
                if action == "cinema_create":
                    result = await asyncio.to_thread(cinema.create_project, user_id, data)
                elif action == "cinema_script":
                    result = await asyncio.to_thread(cinema.replace_script, user_id, project_id, data)
                elif action == "cinema_import":
                    result = await asyncio.to_thread(cinema.import_plan, user_id, project_id, data)
                elif action == "cinema_direct":
                    from services.velia_cinema_director import direct_project
                    result = await asyncio.to_thread(direct_project, user_id, project_id, data)
                elif action in {"cinema_cast_asset", "cinema_cast_voice", "cinema_dialogue"}:
                    from services import velia_cinema_cast as cast
                    if action == "cinema_cast_asset":
                        result = await asyncio.to_thread(cast.generate_asset,user_id,project_id,request.match_info["asset_id"],data)
                    elif action == "cinema_cast_voice":
                        result = await asyncio.to_thread(cast.cast_voice,user_id,project_id,request.match_info["asset_id"],data)
                    else:
                        result = await asyncio.to_thread(cast.save_dialogue,user_id,project_id,request.match_info["shot_id"],data)
                elif action == "cinema_scene_frame":
                    from services.velia_cinema_scene import generate_scene_frame
                    result = await asyncio.to_thread(generate_scene_frame,user_id,project_id,request.match_info["shot_id"],data)
                elif action == "cinema_export":
                    from services.velia_cinema_export import export_project
                    content = await asyncio.to_thread(export_project, user_id, project_id, data)
                    return web.Response(body=content, content_type="video/mp4", headers={
                        "Content-Disposition": 'attachment; filename="VELIA-film.mp4"',
                        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
                elif action == "cinema_render":
                    result = await asyncio.to_thread(cinema.render_shot, user_id, project_id, request.match_info["shot_id"], data)
                    return json_response({"ok": True, **result})
                else:
                    raise CinemaError("cinema_unknown_action", 404)
            return json_response({"ok": True, "project": result}, status=201 if action == "cinema_create" else 200)
        except (CinemaError, StudioError) as exc:
            return json_response({"ok": False, "error": exc.code}, status=exc.status)

    base = "/mobile-api/v1/studio/cinema/projects"
    app.router.add_get(base, dispatch, name="cinema_list")
    app.router.add_post(base, dispatch, name="cinema_create")
    app.router.add_get(base + "/{project_id}", dispatch, name="cinema_get")
    app.router.add_put(base + "/{project_id}/script", dispatch, name="cinema_script")
    app.router.add_post(base + "/{project_id}/penshot", dispatch, name="cinema_import")
    app.router.add_post(base + "/{project_id}/direct", dispatch, name="cinema_direct")
    app.router.add_post(base + "/{project_id}/export", dispatch, name="cinema_export")
    app.router.add_post(base + "/{project_id}/shots/{shot_id}/frame/generate", dispatch, name="cinema_scene_frame")
    app.router.add_post(base + "/{project_id}/assets/{asset_id}/generate", dispatch, name="cinema_cast_asset")
    app.router.add_get(base + "/{project_id}/assets/{asset_id}/preview", dispatch, name="cinema_cast_preview")
    app.router.add_put(base + "/{project_id}/assets/{asset_id}/voice", dispatch, name="cinema_cast_voice")
    app.router.add_post(base + "/{project_id}/shots/{shot_id}/dialogue", dispatch, name="cinema_dialogue")
    app.router.add_post(base + "/{project_id}/shots/{shot_id}/render", dispatch, name="cinema_render")
