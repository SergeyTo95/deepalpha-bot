"""Private search execution via the existing WebSearch instance."""
import asyncio
import hmac
import json
import os
from aiohttp import web
from services.agentix_search_contract import SearchError,normalize,validate_result,MAX_BODY


def authorized(header,env=None):
    env=os.environ if env is None else env
    secret=env.get("VELIA_AGENTIX_SEARCH_BRIDGE_TOKEN","")
    return (env.get("VELIA_AGENTIX_SEARCH_PILOT_ENABLED","").strip().lower()=="true"
        and len(secret)>=32 and secret.isascii() and isinstance(header,str)
        and hmac.compare_digest(header.encode("utf-8"),("Bearer "+secret).encode("ascii")))


def setup_agentix_search_bridge(app,*,web_search):
    active=set()
    def reply(value,status=200):
        return web.json_response(value,status=status,headers={"Cache-Control":"no-store"})
    def done(task):
        active.discard(task)
        if not task.cancelled():
            task.exception()
    async def handle(request):
        if not authorized(request.headers.get("Authorization","")):
            return reply({"error":"search_bridge_unavailable"},403)
        if web_search is None or not web_search.available:
            return reply({"error":"search_unavailable"},503)
        if request.query or request.content_type!="application/json":
            return reply({"error":"invalid_request"},400)
        if active:
            return reply({"error":"search_busy"},429)
        ticket=object()
        active.add(ticket)
        try:
            async def read():
                buf=bytearray()
                async for part in request.content.iter_chunked(1024):
                    buf.extend(part)
                    if len(buf)>MAX_BODY:
                        raise SearchError("request_too_large",413)
                return normalize(json.loads(buf))
            data=await asyncio.wait_for(read(),timeout=10)
            async def perform():
                # Exactly one existing provider call; no chat, crawl, cache or tools.
                result=await web_search.search(data["query"],scope="general")
                return validate_result(result,data["limit"])
            task=asyncio.create_task(perform())
            active.add(task)
            task.add_done_callback(done)
            return reply(await asyncio.shield(task))
        except SearchError as exc:
            return reply({"error":exc.code},exc.status)
        except (ValueError,TypeError,UnicodeError):
            return reply({"error":"invalid_request"},400)
        except Exception:
            return reply({"error":"search_execution_failed"},503)
        finally:
            active.discard(ticket)
    app.router.add_post("/internal/agentix/search",handle)
