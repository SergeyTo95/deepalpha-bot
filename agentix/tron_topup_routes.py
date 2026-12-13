"""Opt-in account-authority HTTP routes. Never registered on import.

Caller must supply existing authenticated require_auth and API availability,
and enforce per-account/IP rate limits before registering in production.
No client-supplied balance, amount, deposit address or receipt is accepted.
"""
import asyncio
import base64
import io
from dataclasses import asdict

from aiohttp import web
from agentix.economy_draft import EconomyError
from agentix.tron_topup import TopupError


def setup_tron_topup_routes(app, *, require_auth, api_available, service):
    slots = asyncio.Semaphore(4)

    def response(data, status=200):
        return web.json_response(data, status=status, headers={
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    def public_invoice(invoice):
        data = asdict(invoice)
        data.pop("account_id")
        data["amount_sun"]=str(data["amount_sun"])
        data.update(network="TRON", asset="USDT", decimals=6)
        return data

    def qr_data(address):
        # Local image generation; never transmit invoice addresses to a QR service.
        try:
            import qrcode
        except ImportError:
            return None
        image=qrcode.make(address)
        out=io.BytesIO()
        image.save(out,format="PNG")
        return "data:image/png;base64,"+base64.b64encode(out.getvalue()).decode("ascii")

    async def handle(request):
        if not api_available() or not service.enabled:
            return response({"ok":False,"error":"tron_topup_disabled"},503)
        auth = require_auth(request)
        if not auth:
            return response({"ok":False,"error":"unauthorized"},401)
        action = request.match_info["action"]
        try:
            account = int(auth["user_id"])
            if request.method == "GET" and action == "catalog":
                return response({"ok":True,"network":"TRON","asset":"USDT","decimals":6,
                                 "packs":[{"id":key,**asdict(pack),"amount_sun":str(pack.amount_sun)} for key,pack in service.packs.items()]})
            if request.method == "GET" and action == "history":
                async with slots:
                    result = await asyncio.to_thread(service.history,account)
                return response({"ok":True,"items":[{**item,"amount_sun":str(item["amount_sun"])} for item in result]})
            if request.method == "POST" and action in ("checkout","status","confirm","discover"):
                data = await request.clone(client_max_size=4096).json()
                keys = {"checkout":{"attempt","pack_id"}, "status":{"invoice_id"},
                        "confirm":{"invoice_id","txid"},"discover":{"invoice_id"}}[action]
                if not isinstance(data,dict) or set(data)!=keys or not all(isinstance(v,str) and 0<len(v)<=128 for v in data.values()):
                    return response({"ok":False,"error":"invalid_request"},400)
                async with slots:
                    if action == "checkout":
                        invoice = await asyncio.to_thread(service.create,account,data["attempt"],data["pack_id"])
                        result = {"invoice":public_invoice(invoice),"qr":qr_data(invoice.recipient)}
                    elif action == "status":
                        result = await asyncio.to_thread(service.status,account,data["invoice_id"])
                        result["qr"] = qr_data(result["invoice"].recipient)
                        result["invoice"] = public_invoice(result["invoice"])
                    elif action == "discover":
                        result = await asyncio.to_thread(service.discover,account,data["invoice_id"])
                    else:
                        result = await asyncio.to_thread(service.confirm,account,data["invoice_id"],data["txid"])
                return response({"ok":True,**result})
            return response({"ok":False,"error":"not_found"},404)
        except web.HTTPRequestEntityTooLarge:
            return response({"ok":False,"error":"request_too_large"},413)
        except TopupError as exc:
            code=str(exc)
            status = 404 if code in ("invoice_not_found","user_not_found") else 503 if code in ("rpc_unavailable","address_pool_unavailable","tron_topup_disabled") else 409 if code in ("invoice_already_paid","payment_event_already_used","attempt_conflict","payment_requires_review") else 429 if code in ("active_invoice_limit","daily_invoice_limit") else 400
            return response({"ok":False,"error":code},status)
        except EconomyError:
            return response({"ok":False,"error":"payment_not_verified"},400)
        except (ValueError,TypeError):
            return response({"ok":False,"error":"invalid_request"},400)
        except Exception:
            return response({"ok":False,"error":"tron_topup_temporarily_unavailable"},503)

    app.router.add_route("*","/mobile-api/v1/economy/tron/{action:catalog|checkout|status|confirm|discover|history}",handle)
