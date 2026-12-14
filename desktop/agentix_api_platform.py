"""Dedicated Agentix credential gateway; never relay arbitrary paths or secrets."""
import asyncio
import json
import os
import re
from aiohttp import web
from velia_desktop_routes import AuthenticationUnavailable

KEY=re.compile(r"da_test_[A-Za-z0-9_-]{43}")
ACTIONS={"overview":"GET","project":"POST","key":"POST","rotate":"POST","revoke":"POST"}
READ_ENDPOINTS={"account","usage","capabilities"}


def clean_key(value, reveal=False):
    if not isinstance(value,dict):
        raise ValueError("invalid_key")
    out={k:value[k] for k in ("id","client_id","name","environment","key_prefix","scopes","status") if k in value}
    if reveal:
        raw=value.get("raw_key")
        if out.get("environment")!="test" or not isinstance(raw,str) or not KEY.fullmatch(raw):
            raise ValueError("invalid_key")
        out["raw_key"]=raw
    return out


def clean_project(value):
    out={k:value[k] for k in ("id","name","status","daily_request_limit","monthly_request_limit",
        "rate_limit_per_minute","credit_balance","usage_today","usage_month") if k in value}
    out["keys"]=[clean_key(k) for k in value.get("keys",[])]
    return out


def clean_result(action,value):
    if value.get("ok") is not True:
        return {"ok":False,"error":"agentix_api_unavailable" if action=="overview" else "operation_rejected"}
    if action=="overview":
        return {"ok":True,"projects":[clean_project(p) for p in value.get("projects",[])],
                "scopes":["account:read","usage:read"],"models_enabled":False,"live_keys_enabled":False}
    if action=="project":
        return {"ok":True,"project":clean_project(value["project"])}
    if action in ("key","rotate"):
        return {"ok":True,"key":clean_key(value["key"],True)}
    return {"ok":True,"revoked":value.get("revoked") is True}


def setup_agentix_api_platform(app, *, session_for, same_origin, upstream, json_response, upstream_stream=None):
    def respond(value,status=200):
        response=json_response(value,status)
        response.headers["Cache-Control"]="no-store"
        response.headers["Referrer-Policy"]="no-referrer"
        return response

    async def portal(request):
        if os.getenv("VELIA_AGENTIX_API_PLATFORM_ENABLED","").strip().lower()!="true":
            return respond({"ok":False,"error":"agentix_api_disabled"},503)
        action=request.match_info["action"]
        if ACTIONS.get(action)!=request.method or request.query:
            return respond({"ok":False,"error":"invalid_request"},400)
        if request.method=="POST" and not same_origin(request):
            return respond({"ok":False,"error":"invalid_origin"},403)
        try:
            session=await session_for(request)
            if not session:
                return respond({"ok":False,"error":"unauthorized"},401)
            data=None
            if request.method=="POST":
                if request.content_type!="application/json":
                    return respond({"ok":False,"error":"json_required"},415)
                raw=bytearray()
                async for chunk in request.content.iter_chunked(1024):
                    raw.extend(chunk)
                    if len(raw)>4096:
                        return respond({"ok":False,"error":"request_too_large"},413)
                data=json.loads(raw)
                required={"project":{"name"},"key":{"project_id","name"},"rotate":{"key_id"},"revoke":{"key_id"}}[action]
                if not isinstance(data,dict) or set(data)!=required:
                    return respond({"ok":False,"error":"invalid_request"},400)
            status,result=await upstream(request.method,"/mobile-api/v1/agentix/api-platform/"+action,token=session.access,data=data)
            return respond(clean_result(action,result),status)
        except AuthenticationUnavailable:
            return respond({"ok":False,"error":"agentix_api_unavailable"},503)
        except (ValueError,TypeError,KeyError):
            return respond({"ok":False,"error":"invalid_request"},400)

    async def public_read(request):
        if os.getenv("VELIA_AGENTIX_API_PLATFORM_ENABLED","").strip().lower()!="true":
            return respond({"ok":False,"error":"agentix_api_disabled"},503)
        endpoint=request.match_info["endpoint"]
        if endpoint not in READ_ENDPOINTS or request.query:
            return respond({"ok":False,"error":"invalid_request"},400)
        auth=request.headers.get("Authorization","")
        if not auth.startswith("Bearer ") or not KEY.fullmatch(auth[7:]):
            return respond({"ok":False,"error":"invalid_test_key"},401)
        try:
            status,value=await upstream("GET","/api/v1/"+endpoint,token=auth[7:])
            # Existing authority owns authentication, limits and accounting.
            from desktop.feature_routes import safe_result
            return respond(safe_result(value),status)
        except AuthenticationUnavailable:
            return respond({"ok":False,"error":"agentix_api_unavailable"},503)

    async def model_api(request):
        def fail(code,status):
            return respond({"error":{"message":code,"type":"agentix_api_error","code":code}},status)
        if os.getenv("VELIA_AGENTIX_MODEL_PILOT_ENABLED","").strip().lower()!="true":
            return fail("model_api_disabled",503)
        token=request.headers.get("Authorization","")
        if not token.startswith("Bearer ") or not KEY.fullmatch(token[7:]):
            return fail("invalid_api_key",401)
        if request.query:
            return fail("invalid_request",400)
        try:
            data=None
            options={}
            if request.method=="POST":
                attempt=request.headers.get("Idempotency-Key","")
                if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{7,120}",attempt):
                    return fail("idempotency_key_required",400)
                if request.content_type!="application/json":
                    return fail("json_required",415)
                raw=bytearray()
                async for chunk in request.content.iter_chunked(4096):
                    raw.extend(chunk)
                    if len(raw)>32768:
                        return fail("request_too_large",413)
                data=json.loads(raw)
                if not isinstance(data,dict):
                    return fail("invalid_request",400)
                options["idempotency_key"]=attempt
            if request.method=="POST" and data.get("stream") is True:
                if os.getenv("VELIA_AGENTIX_STREAM_PILOT_ENABLED","").strip().lower()!="true" or upstream_stream is None:
                    return fail("stream_not_supported",400)
                from contextlib import aclosing
                response=None
                try:
                    async with aclosing(upstream_stream("/v1/chat/completions",token=token[7:],
                            data=data,agentix_attempt=options["idempotency_key"])) as source:
                        status,value=await anext(source)
                        if status!=200:
                            return respond(value,status)
                        response=web.StreamResponse(headers={"Content-Type":"text/event-stream; charset=utf-8",
                            "Cache-Control":"no-store, no-transform","X-Accel-Buffering":"no"})
                        await response.prepare(request)
                        async for piece in source:
                            await asyncio.wait_for(response.write(piece),timeout=10)
                        await response.write_eof()
                        return response
                except (ConnectionError,asyncio.CancelledError):
                    raise
                except Exception:
                    if response is None:
                        return fail("model_api_unavailable",503)
                    # Never append a fabricated [DONE] after a broken stream.
                    response.force_close()
                    if request.transport is not None:
                        request.transport.close()
                    return response
            status,result=await upstream(request.method,request.path,token=token[7:],data=data,**options)
            return respond(result,status)
        except AuthenticationUnavailable:
            return fail("model_api_unavailable",503)
        except (ValueError,TypeError,KeyError):
            return fail("invalid_request",400)

    vision_active=set()
    async def vision_api(request):
        def fail(code,status):
            return respond({"error":{"message":code,"type":"agentix_api_error","code":code}},status)
        if os.getenv("VELIA_AGENTIX_VISION_PILOT_ENABLED","").strip().lower()!="true":
            return fail("vision_api_disabled",503)
        token=request.headers.get("Authorization","")
        if not token.startswith("Bearer ") or not KEY.fullmatch(token[7:]):
            return fail("invalid_api_key",401)
        attempt=request.headers.get("Idempotency-Key","")
        if request.query or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{7,120}",attempt):
            return fail("invalid_request",400)
        if request.content_type!="application/json":
            return fail("json_required",415)
        if vision_active:
            return fail("vision_busy",429)
        ticket=object()
        vision_active.add(ticket)
        try:
            async def read():
                buf=bytearray()
                async for piece in request.content.iter_chunked(65536):
                    buf.extend(piece)
                    if len(buf)>4*1024*1024+4096:
                        raise web.HTTPRequestEntityTooLarge(max_size=4*1024*1024+4096,actual_size=len(buf))
                return json.loads(buf)
            data=await asyncio.wait_for(read(),timeout=15)
            if not isinstance(data,dict) or set(data)-{"image","mode"} or not isinstance(data.get("image"),str):
                return fail("invalid_request",400)
            if not data["image"].startswith(("data:image/jpeg;base64,","data:image/png;base64,","data:image/webp;base64,")):
                return fail("inline_image_required",400)
            status,value=await upstream("POST","/v1/vision/analyze",token=token[7:],data=data,idempotency_key=attempt)
            return respond(value,status)
        except web.HTTPRequestEntityTooLarge:
            return fail("request_too_large",413)
        except asyncio.TimeoutError:
            return fail("upload_timeout",408)
        except AuthenticationUnavailable:
            return fail("vision_api_unavailable",503)
        except (ValueError,TypeError,UnicodeError):
            return fail("invalid_request",400)
        finally:
            vision_active.discard(ticket)

    voice_active=set()
    async def voice_api(request):
        from services.agentix_voice_contract import MAX_BODY
        def fail(code,status):
            return respond({"error":{"message":code,"type":"agentix_api_error","code":code}},status)
        if os.getenv("VELIA_AGENTIX_VOICE_PILOT_ENABLED","").strip().lower()!="true":
            return fail("voice_api_disabled",503)
        token=request.headers.get("Authorization","")
        if not token.startswith("Bearer ") or not KEY.fullmatch(token[7:]):
            return fail("invalid_api_key",401)
        attempt=request.headers.get("Idempotency-Key","")
        if request.query or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{7,120}",attempt):
            return fail("invalid_request",400)
        if request.content_type!="application/json":
            return fail("json_required",415)
        if voice_active:
            return fail("voice_busy",429)
        ticket=object()
        voice_active.add(ticket)
        try:
            async def read():
                buf=bytearray()
                async for piece in request.content.iter_chunked(65536):
                    buf.extend(piece)
                    if len(buf)>MAX_BODY:
                        raise web.HTTPRequestEntityTooLarge(max_size=MAX_BODY,actual_size=len(buf))
                return json.loads(buf)
            data=await asyncio.wait_for(read(),timeout=15)
            if not isinstance(data,dict):
                return fail("invalid_request",400)
            kind=request.match_info["kind"]
            status,value=await upstream("POST","/v1/voice/"+kind,token=token[7:],data=data,idempotency_key=attempt)
            return respond(value,status)
        except web.HTTPRequestEntityTooLarge:
            return fail("request_too_large",413)
        except asyncio.TimeoutError:
            return fail("upload_timeout",408)
        except AuthenticationUnavailable:
            return fail("voice_api_unavailable",503)
        except (ValueError,TypeError,UnicodeError):
            return fail("invalid_request",400)
        finally:
            voice_active.discard(ticket)

    app.router.add_post("/v1/voice/{kind:transcribe|speech}",voice_api)
    search_active=set()
    async def search_api(request):
        from services.agentix_search_contract import MAX_BODY,normalize,SearchError
        def fail(code,status):
            return respond({"error":{"message":code,"type":"agentix_api_error","code":code}},status)
        if os.getenv("VELIA_AGENTIX_SEARCH_PILOT_ENABLED","").strip().lower()!="true":
            return fail("search_api_disabled",503)
        token=request.headers.get("Authorization","")
        if not token.startswith("Bearer ") or not KEY.fullmatch(token[7:]):
            return fail("invalid_api_key",401)
        attempt=request.headers.get("Idempotency-Key","")
        if request.query or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{7,120}",attempt):
            return fail("invalid_request",400)
        if request.content_type!="application/json":
            return fail("json_required",415)
        if search_active:
            return fail("search_busy",429)
        ticket=object()
        search_active.add(ticket)
        try:
            async def read():
                buf=bytearray()
                async for piece in request.content.iter_chunked(1024):
                    buf.extend(piece)
                    if len(buf)>MAX_BODY:
                        raise SearchError("request_too_large",413)
                return normalize(json.loads(buf))
            data=await asyncio.wait_for(read(),timeout=10)
            status,value=await upstream("POST","/v1/search",token=token[7:],data=data,idempotency_key=attempt)
            return respond(value,status)
        except SearchError as exc:
            return fail(exc.code,exc.status)
        except asyncio.TimeoutError:
            return fail("upload_timeout",408)
        except AuthenticationUnavailable:
            return fail("search_api_unavailable",503)
        except (ValueError,TypeError,UnicodeError):
            return fail("invalid_request",400)
        finally:
            search_active.discard(ticket)

    app.router.add_post("/v1/search",search_api)
    app.router.add_post("/v1/vision/analyze",vision_api)
    app.router.add_get("/v1/models",model_api,allow_head=False)
    app.router.add_post("/v1/chat/completions",model_api)
    app.router.add_route("*","/web-api/v1/agentix/api-platform/{action:overview|project|key|rotate|revoke}",portal)
    app.router.add_get("/api/v1/{endpoint:account|usage|capabilities}",public_read,allow_head=False)
