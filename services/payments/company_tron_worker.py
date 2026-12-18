"""Private, disabled-by-default Company TRON receipt verifier on the existing worker."""
import asyncio
import hmac
from urllib.parse import urlsplit

from aiohttp import ClientError, ClientSession, ClientTimeout, web
from desktop.company_tron import TRON_USDT, TX_HASH, company_receiver
from desktop.company_tron_receipt import parse_solidity_receipt
from services.payments.config import network_config, worker_enabled

from desktop.company_tron_protocol import PATH, MAX_RECEIPT, enabled, secret, read_json

OFFICIAL_RPC_HOSTS=frozenset({"api.trongrid.io"})


def official_rpc(url):
    try:
        parsed=urlsplit(url)
        return (parsed.scheme=="https" and parsed.hostname in OFFICIAL_RPC_HOSTS
                and parsed.port in (None,443) and parsed.username is None and parsed.password is None
                and parsed.path in ("","/") and not parsed.query and not parsed.fragment)
    except (TypeError,ValueError):
        return False


def receipt_context():
    config=network_config("tron")
    address=company_receiver(config.deposit_address)
    if (not enabled() or not worker_enabled() or not secret() or not address
            or config.asset_identifier!=TRON_USDT or config.canonical_asset_identifier!=TRON_USDT
            or not official_rpc(config.rpc_url)):
        return None
    return config,address


async def official_receipt(config,txid,receiver):
    if not official_rpc(config.rpc_url):
        raise ValueError("receipt_provider_unavailable")
    endpoint=config.rpc_url.rstrip("/")+"/walletsolidity/gettransactioninfobyid"
    headers={"Accept":"application/json"}
    if config.api_key:
        headers["TRON-PRO-API-KEY"]=config.api_key
    async with ClientSession(timeout=ClientTimeout(total=8,connect=3),trust_env=False) as session:
        async with session.post(endpoint,json={"value":txid},headers=headers,allow_redirects=False) as response:
            if response.status!=200:
                raise ValueError("receipt_provider_unavailable")
            payload=await read_json(response.content,MAX_RECEIPT)
    if payload=={}:
        return None
    # Ensure real shape, canonical token, explicit successful execution and true log index.
    events=parse_solidity_receipt(payload,expected_txid=txid,receiver=receiver)
    if not events:
        return None
    # Include only data the gateway needs for its independent verification; preserve log positions.
    return {"id":payload["id"],"receipt":{"result":"SUCCESS"},"blockNumber":payload["blockNumber"],
        "blockTimeStamp":payload["blockTimeStamp"],"result":payload.get("result"),
        "log":[{k:entry[k] for k in ("address","topics","data") if k in entry} for entry in payload["log"]]}


def setup_company_tron_worker(app, *, context=receipt_context, fetch_receipt=official_receipt):
    active=asyncio.Lock()
    def reply(data,status=200):
        return web.json_response(data,status=status,headers={"Cache-Control":"no-store"})
    def authorized(request):
        token=secret()
        if not token:
            return False
        return hmac.compare_digest(request.headers.get("Authorization","").encode(),("Bearer "+token).encode())
    async def status(request):
        ctx=context() if authorized(request) and not request.query else None
        return reply({"ready":True,"receiver":ctx[1]}) if ctx else reply({"ready":False},404)
    async def receipt(request):
        ctx=context() if authorized(request) and not request.query else None
        if not ctx:
            return reply({"ok":False},404)
        if request.content_type!="application/json" or active.locked():
            return reply({"ok":False},429 if active.locked() else 400)
        async with active:
            try:
                body=await asyncio.wait_for(read_json(request.content,250),timeout=2)
                if (not isinstance(body,dict) or set(body)!={"txid","receiver"} or body["receiver"]!=ctx[1]
                        or not isinstance(body["txid"],str) or not TX_HASH.fullmatch(body["txid"])):
                    return reply({"ok":False},400)
                found=await fetch_receipt(ctx[0],body["txid"],ctx[1])
                return reply({"ok":True,"receipt":found})
            except (OSError,ClientError,ValueError,TypeError,asyncio.TimeoutError):
                return reply({"ok":False,"error":"receipt_unavailable"},503)
    app.router.add_get(PATH+"/status",status)
    app.router.add_post(PATH+"/receipt",receipt)
