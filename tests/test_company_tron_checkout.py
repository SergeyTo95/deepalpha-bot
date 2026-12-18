import asyncio
from types import SimpleNamespace
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import pytest

from desktop import company_tron_checkout as checkout
from desktop.company_tron import RECEIVER_ENV, TRON_USDT
from desktop.company_tron_receipt import _evm_address, TRANSFER_TOPIC
from services.payments.company_tron_worker import setup_company_tron_worker, official_rpc
from test_velia_company_credits import A,B,StubCompany
from test_velia_company_tron import CORP,PERSONAL
from services.velia_usdt_checkout_service import USDT_PRODUCTS

ROOT="/web-api/v1/company/companies/"
HEAD={"Origin":"https://velia.example","X-Session":"owner"}
BRIDGE={"Authorization":"Bearer "+"x"*48}

def test_packages_match_existing_consumable_catalog_only():
    assert {p.code:(p.base_atomic,p.credits) for p in checkout.PACKS}=={
        code:(p.usdt_base_atomic,p.credits) for code,p in USDT_PRODUCTS.items() if p.kind=="credits"}

def test_fixture_company_checkout_and_worker_scopes(monkeypatch):
    import sqlite3
    class Store(StubCompany):
        def __init__(self):
            super().__init__()
            old=self.conn
            self.conn=sqlite3.connect(":memory:",check_same_thread=False)
            old.backup(self.conn)
            self.conn.execute("PRAGMA foreign_keys=ON")
            old.close()
            self.t=1_800_000_000
        def account(self,uid):return uid
        def clock(self):return self.t
    for k,v in {RECEIVER_ENV:CORP,"VELIA_PAYMENT_TRON_DEPOSIT_ADDRESS":PERSONAL,
                "VELIA_COMPANY_TRON_ENABLED":"true","VELIA_COMPANY_TRON_BRIDGE_TOKEN":"x"*48,
                "VELIA_COMPANY_TRON_WORKER_ORIGIN":"http://worker.railway.internal:3000"}.items():
        monkeypatch.setenv(k,v)
    async def run():
        store=Store()
        async def get_session(r):
            who=r.headers.get("X-Session")
            return SimpleNamespace(user_id=who) if who else None
        valid=lambda r:r.headers.get("Origin")==HEAD["Origin"]
        old=web.Application()
        checkout.setup_company_tron_checkout(old,store=store,session_for=get_session,same_origin=valid)
        async with TestClient(TestServer(old)) as disabled:
            rv=await disabled.get(ROOT+A+"/credits",headers=HEAD)
            assert await rv.json()=={"ok":True,"available":False}
            assert (await disabled.post(ROOT+A+"/credits/invoice",headers=HEAD,json={})).status==503
        captured={}
        async def raw_receipt(config, txid, receiver):
            assert txid=="1"*64 and receiver==CORP
            return captured["receipt"]
        worker=web.Application()
        setup_company_tron_worker(worker,context=lambda:("fixture",CORP),fetch_receipt=raw_receipt)
        async with TestClient(TestServer(worker)) as service:
            assert (await service.get("/internal/company-tron/status")).status==404
            assert (await service.post("/internal/company-tron/receipt",headers=BRIDGE,json={"txid":"1"*64,"receiver":PERSONAL})).status==400
            async def remote(status,receiver,txid=None):
                if status:
                    r=await service.get("/internal/company-tron/status",headers=BRIDGE)
                    out=await r.json()
                    return out["ready"] and out["receiver"]==receiver
                r=await service.post("/internal/company-tron/receipt",headers=BRIDGE,json={"txid":txid,"receiver":receiver})
                out=await r.json()
                return out["receipt"]
            app=web.Application()
            checkout.setup_company_tron_checkout(app,store=store,session_for=get_session,same_origin=valid,meter_ready=lambda:True,remote=remote)
            async with TestClient(TestServer(app)) as client:
                # Company B is not accessible to the owner of A.
                assert (await client.get(ROOT+B+"/credits",headers=HEAD)).status==404
                st=await (await client.get(ROOT+A+"/credits",headers=HEAD)).json()
                assert st["available"] and st["balance"]==0 and len(st["packs"])==6
                data={"account":"owner","pack":"credits_100","request_key":"request-fixture-123"}
                assert (await client.post(ROOT+A+"/credits/invoice",headers={**HEAD,"Origin":"https://wrong.example"},json=data)).status==403
                invoice_resp=await client.post(ROOT+A+"/credits/invoice",headers=HEAD,json=data)
                assert invoice_resp.status==200
                invoice=(await invoice_resp.json())["invoice"]
                assert invoice["receiver"]==CORP and invoice["credits"]==100
                reload=await (await client.get(ROOT+A+"/credits",headers=HEAD)).json()
                assert reload["recent_invoices"]==[invoice]
                transfer={"address":_evm_address(TRON_USDT),"topics":[TRANSFER_TOPIC,
                    "0"*24+_evm_address(PERSONAL),"0"*24+_evm_address(CORP)],
                    "data":f"{invoice['amount_atomic']:064x}"}
                captured["receipt"]={"id":"1"*64,"receipt":{"result":"SUCCESS"},"blockNumber":111,
                    "blockTimeStamp":1_800_000_001_500,"log":[transfer]}
                store.t+=2
                post=await client.post(ROOT+A+"/credits/verify",headers=HEAD,json={
                    "account":"owner","invoice":invoice["id"],"txid":"1"*64})
                assert await post.json()=={"ok":True,"status":"fulfilled","balance":100}
                assert (await (await client.get(ROOT+B+"/credits",headers={**HEAD,"X-Session":"other"})).json())["balance"]==0
    asyncio.run(run())

def test_rpc_host_does_not_accept_alternates_query_auth_ports_or_testnet():
    assert official_rpc("https://api.trongrid.io")
    for url in ("http://api.trongrid.io","https://api.trongrid.io.evil.test",
                "https://api.trongrid.io:234","https://api.trongrid.io?x=1",
                "https://api.trongrid.io/path","https://u@api.trongrid.io",
                "https://api.shasta.trongrid.io"):
        assert not official_rpc(url)
