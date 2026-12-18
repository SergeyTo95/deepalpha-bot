"""Company TRON checkout, unavailable until a company-only meter is explicitly wired."""
import asyncio
from collections import OrderedDict
import os
import time
from urllib.parse import urlsplit

from aiohttp import ClientError, ClientSession, ClientTimeout, web
from desktop.company_credits import CompanyCredits, CompanyCreditsError
from desktop.company_tron import CompanyTron, Pack, TRON_USDT, TX_HASH, company_receiver
from desktop.company_tron_receipt import parse_solidity_receipt
from desktop.company_tron_protocol import PATH, MAX_RECEIPT, enabled, secret, read_json

ORIGIN_ENV="VELIA_COMPANY_TRON_WORKER_ORIGIN"
# Explicit snapshot of approved existing consumable catalog; non-credit products never exposed.
# This literal must be checked against the API authority's personal checkout catalog in CI.
PACKS=(
    Pack("credits_100",1740000,100), Pack("credits_250",3490000,250),
    Pack("credits_800",9090000,800), Pack("credits_2000",19590000,2000),
    Pack("credits_5000",41990000,5000), Pack("credits_10000",76990000,10000),
)


def worker_origin():
    raw=os.getenv(ORIGIN_ENV,"").strip()
    try:
        url=urlsplit(raw)
        host=url.hostname
        if (url.scheme not in ("http","https") or not host or url.username is not None or url.password is not None
                or url.path not in ("","/") or url.fragment or url.query
                or not host.endswith(".railway.internal")
                or url.port is not None and not 1<=url.port<=65535):
            return None
        return raw.rstrip("/")
    except ValueError:
        return None


async def verify_remote(is_status,receiver,txid=None):
    origin, token=worker_origin(),secret()
    if not origin or not token:
        raise ValueError("company_tron_unavailable")
    async with ClientSession(timeout=ClientTimeout(total=12,connect=3),trust_env=False) as session:
        async with session.request("GET" if is_status else "POST",origin+PATH+("/status" if is_status else "/receipt"),
            headers={"Authorization":"Bearer "+token},json=None if is_status else {"receiver":receiver,"txid":txid},
            allow_redirects=False) as response:
            if response.status!=200:
                raise ValueError("company_tron_worker_unavailable")
            payload=await read_json(response.content,MAX_RECEIPT)
    if not isinstance(payload,dict):
        raise ValueError("company_tron_worker_unavailable")
    if is_status:
        return payload.get("ready") is True and payload.get("receiver")==receiver
    if payload.get("ok") is not True or "receipt" not in payload:
        raise ValueError("company_tron_worker_unavailable")
    return payload["receipt"]


def setup_company_tron_checkout(app, *, store, session_for, same_origin,
                                meter_ready=lambda:False, remote=verify_remote):
    state={"lane":None}
    recent=OrderedDict()
    readiness={"until":0.0,"ready":False}
    ready_lock=asyncio.Lock()
    def reply(data,status=200):
        return web.json_response(data,status=status,headers={"Cache-Control":"no-store"})

    async def startup(_app):
        # No tables are created or advertised from this branch without an enabled,
        # reviewed company-only usage meter.
        if store and enabled() and meter_ready() and worker_origin() and secret():
            personal=os.getenv("VELIA_PAYMENT_TRON_DEPOSIT_ADDRESS","").strip()
            receiver=company_receiver(personal)
            if receiver:
                lane=CompanyTron(CompanyCredits(store),receiver=receiver,personal_address=personal,packs=PACKS)
                try:
                    await asyncio.to_thread(lane.initialize)
                    state["lane"]=lane
                except Exception:
                    pass
        yield
    app.cleanup_ctx.append(startup)

    async def ready(lane, *, force=False):
        async with ready_lock:
            if force or time.monotonic()>=readiness["until"]:
                try:
                    is_ready=await remote(True,lane.receiver)
                except (OSError,ClientError,ValueError,TypeError,asyncio.TimeoutError):
                    is_ready=False
                readiness.update(ready=is_ready,until=time.monotonic()+(30 if is_ready else 10))
            return readiness["ready"]

    def cooldown(key,t):
        now=time.monotonic()
        if recent.get(key,0)>now:
            return False
        recent[key]=now+t
        recent.move_to_end(key)
        while len(recent)>500:
            recent.popitem(last=False)
        return True

    async def route(request):
        if request.query:
            return reply({"ok":False,"error":"invalid_company_payment_request"},400)
        if request.method!="GET" and not same_origin(request):
            return reply({"ok":False,"error":"invalid_origin"},403)
        session=await session_for(request)
        if not session:
            return reply({"ok":False,"error":"unauthorized"},401)
        lane=state["lane"]
        if not lane or not enabled() or not meter_ready():
            return (reply({"ok":True,"available":False}) if request.method=="GET"
                else reply({"ok":False,"error":"company_tron_unavailable"},503))
        cid,action=request.match_info["cid"],request.match_info.route.name
        account=store.account(session.user_id)
        actor=store.identity(account)
        try:
            def member():
                with store.transaction() as cur:
                    doc=store.read(cur,cid,actor=actor)
                    role=(doc["members"].get(actor) or {}).get("role")
                    if role not in {"owner","manager","member","viewer"}:
                        raise CompanyCreditsError("company_not_found")
                    return role
            role=await asyncio.to_thread(member)
            if request.method=="GET":
                is_ready=await ready(lane)
                can_top_up=role in {"owner","manager"}
                invoices=await asyncio.to_thread(lane.recent_invoices,account,cid) if can_top_up and is_ready else []
                return reply({"ok":True,"available":bool(is_ready),"balance":await asyncio.to_thread(lane.credits.balance,account,cid),
                    "recent_invoices":invoices,
                    "can_top_up":can_top_up,"packs":[
                        {"code":p.code,"credits":p.credits,"base_atomic":p.base_atomic} for p in PACKS] if is_ready else []})
            if role not in {"owner","manager"}:
                return reply({"ok":False,"error":"company_invoice_access_denied"},403)
            if request.content_type!="application/json":
                raise ValueError("invalid_company_payment_request")
            data=await asyncio.wait_for(read_json(request.content,1024),timeout=3)
            if not isinstance(data,dict) or data.get("account")!=account:
                return reply({"ok":False,"error":"company_account_changed"},403)
            if not cooldown((actor,action),3):
                return reply({"ok":False,"error":"company_tron_retry_later"},429)
            if action=="company.tron.invoice":
                if set(data)!={"account","pack","request_key"}:
                    raise ValueError("invalid_company_payment_request")
                if not await ready(lane):
                    return reply({"ok":False,"error":"company_tron_unavailable"},503)
                invoice=await asyncio.to_thread(lane.create_invoice,account,cid,pack_code=data["pack"],request_key=data["request_key"])
                return reply({"ok":True,"invoice":invoice})
            if (set(data)!={"account","invoice","txid"} or not isinstance(data["txid"],str)
                    or not TX_HASH.fullmatch(data["txid"])):
                raise ValueError("invalid_company_payment_request")
            invoice=await asyncio.to_thread(lane.read_invoice,account,cid,data["invoice"])
            if invoice["status"]=="fulfilled":
                return reply({"ok":True,"status":"fulfilled","balance":await asyncio.to_thread(lane.credits.balance,account,cid)})
            # Do not reject solely on gateway clock expiry: the transfer can have
            # reached the chain earlier. Solidity block time decides eligibility.
            raw=await remote(False,lane.receiver,data["txid"])
            if raw is None:
                return reply({"ok":True,"status":"not_confirmed"})
            events=parse_solidity_receipt(raw,expected_txid=data["txid"],receiver=lane.receiver)
            matches=[e for e in events if e.amount_atomic==invoice["amount_atomic"]]
            if len(matches)!=1:
                return reply({"ok":True,"status":"manual_review" if matches else "no_matching_transfer"})
            outcome=await asyncio.to_thread(lane.settle_observed,matches[0],
                watcher_receiver=lane.receiver,watcher_contract=TRON_USDT,expected_cid=cid,expected_invoice=invoice["id"],
                confirming_account=account)
            if outcome["matched"]:
                return reply({"ok":True,"status":"fulfilled","balance":await asyncio.to_thread(lane.credits.balance,account,cid)})
            return reply({"ok":True,"status":"manual_review"})
        except CompanyCreditsError as exc:
            code=str(exc)
            if code in {"company_not_found","unknown_company_invoice"}:
                status=404
            elif code=="company_invoice_access_denied":
                status=403
            else:
                status=409
            return reply({"ok":False,"error":code},status)
        except (OSError,ClientError,asyncio.TimeoutError):
            return reply({"ok":False,"error":"company_tron_unavailable"},503)
        except (ValueError,TypeError) as exc:
            status=503 if str(exc).startswith(("company_tron_worker_","company_tron_unavailable")) else 400
            return reply({"ok":False,"error":"company_tron_unavailable" if status==503 else "invalid_company_payment_request"},status)
        except Exception as exc:
            if getattr(exc,"code",None)=="company_not_found" or getattr(exc,"status",None)==404:
                return reply({"ok":False,"error":"company_not_found"},404)
            return reply({"ok":False,"error":"company_tron_unavailable"},503)

    base="/web-api/v1/company/companies/{cid:[a-f0-9]{32}}/credits"
    app.router.add_get(base,route,name="company.tron.status")
    app.router.add_post(base+"/invoice",route,name="company.tron.invoice")
    app.router.add_post(base+"/verify",route,name="company.tron.verify")
