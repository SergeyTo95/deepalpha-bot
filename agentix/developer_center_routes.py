"""Explicit, authenticated Developer Center routes; no administrative routes."""
import asyncio
from aiohttp import web
from agentix.economy_draft import EconomyError


def setup_developer_center_routes(app, *, center, require_auth, api_available):
    slots=asyncio.Semaphore(4)
    def response(data,status=200):
        return web.json_response(data,status=status,headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})

    async def handle(request):
        if not api_available() or not center.enabled:
            return response({"ok":False,"error":"developer_center_disabled"},503)
        auth=require_auth(request)
        if not auth:
            return response({"ok":False,"error":"unauthorized"},401)
        try:
            account=int(auth["user_id"])
            action=request.match_info["action"]
            if request.method=="GET" and action in ("dashboard","earnings","payout-history"):
                callback={"dashboard":center.dashboard,"earnings":center.earnings,"payout-history":center.payout_history}[action]
                args=(account,)
            elif request.method=="POST" and action in ("price","rating","payout-request","payout-cancel"):
                body=await request.clone(client_max_size=4096).json()
                fields={"price":("agent_id","price","revision"),"rating":("run_id","stars"),
                        "payout-request":("attempt","credits","recipient"),"payout-cancel":("request_id",)}[action]
                if not isinstance(body,dict) or set(body)!=set(fields):
                    return response({"ok":False,"error":"invalid_request"},400)
                callback={"price":center.propose_price,"rating":center.rate,
                    "payout-request":center.request_payout_review,"payout-cancel":center.cancel_request}[action]
                args=(account,*(body[key] for key in fields))
            else:
                return response({"ok":False,"error":"not_found"},404)
            async with slots:
                result=await asyncio.to_thread(callback,*args)
            return response({"ok":True,"result":result})
        except web.HTTPRequestEntityTooLarge:
            return response({"ok":False,"error":"request_too_large"},413)
        except EconomyError:
            return response({"ok":False,"error":"center_operation_rejected"},409)
        except (ValueError,TypeError,KeyError):
            return response({"ok":False,"error":"invalid_request"},400)
        except Exception:
            return response({"ok":False,"error":"center_unavailable"},503)

    app.router.add_route("*","/mobile-api/v1/agentix/developer/{action:dashboard|earnings|price|rating|payout-history|payout-request|payout-cancel}",handle)
