"""Server-only metadata transport to the production VELIA credit authority."""
import asyncio
import json
import logging
import os
import re
import uuid
from aiohttp import ClientSession, ClientTimeout, DummyCookieJar
LOG=logging.getLogger(__name__)
ORIGIN="https://deepalpha-bot-production.up.railway.app"
ROUTES={"flash_deepinfra","flash_luna"}
ERRORS={"daily_budget_exhausted","insufficient_credits","credit_meter_unavailable","plan_upgrade_required","operation_conflict"}
class MeterError(RuntimeError):
    def __init__(self,code,status=503):
        self.code=code;self.status=status;super().__init__(code)

def enabled():
    return os.getenv("VELIA_AGENT_CREDIT_ENABLED","").lower() in {"1","true","yes","on"}

class Admission:
    PATH="/internal/velia-credit/agent/"
    def __init__(self,owner,source):
        if type(owner) is not int or not 0<owner<2**63 or source not in {"gateway","browser"}:
            raise MeterError("credit_meter_unavailable")
        self.owner=owner;self.source=source;self.ref=str(uuid.uuid4())
        self.seq=0;self.pending=False;self.started=False;self.exempt=False;self.finished=False
    async def call(self,operation,data):
        key=os.getenv("VELIA_METER_SERVICE_KEY","")
        if not re.fullmatch(r"[A-Za-z0-9_-]{40,128}",key):
            raise MeterError("credit_meter_unavailable")
        data={"owner":self.owner,"ref":self.ref,**data}
        try:
            async with ClientSession(timeout=ClientTimeout(total=8,connect=3),cookie_jar=DummyCookieJar(),trust_env=False) as client:
                async with client.post(ORIGIN+self.PATH+operation,json=data,headers={
                    "Authorization":"Bearer "+key,"X-Velia-Meter-Source":self.source},allow_redirects=False) as response:
                    raw=await response.content.read(4097)
                    if len(raw)>4096:raise ValueError()
                    result=json.loads(raw)
                    if response.status==200 and result.get("ok") is True:return result
                    code=result.get("error")
                    raise MeterError(code if code in ERRORS else "credit_meter_unavailable",response.status if response.status in {402,403,409,503} else 503)
        except MeterError:raise
        except (Exception,asyncio.CancelledError) as exc:
            if isinstance(exc,asyncio.CancelledError):raise
            raise MeterError("credit_meter_unavailable") from None
    async def reserve(self,route,body):
        if self.exempt:return
        if self.finished or self.pending or route not in ROUTES:
            raise MeterError("credit_meter_unpriced_provider")
        inp=len(json.dumps({"messages":body.get("messages",[]),"tools":body.get("tools",[])},ensure_ascii=False,separators=(",",":")).encode())
        cap=body.get("max_completion_tokens",body.get("max_tokens"))
        self.seq+=1
        result=await self.call("reserve",{"route":route,"input_bytes":inp,"output_cap":cap,"sequence":self.seq})
        if result.get("exempt") is True:
            self.exempt=True;return
        if result.get("reserved") is not True:raise MeterError("credit_meter_unavailable")
        self.started=self.pending=True
    async def observe(self,usage):
        if self.exempt or not self.pending:return
        inp=usage.get("prompt_tokens") if isinstance(usage,dict) else None
        out=usage.get("completion_tokens") if isinstance(usage,dict) else None
        safe={"input":inp,"output":out} if type(inp) is int and inp>0 and type(out) is int and out>=0 else None
        await self.call("observe",{"usage":safe,"sequence":self.seq})
        self.pending=False
    async def finish(self,success):
        if not self.started or self.exempt or self.finished:return
        self.finished=True
        # Retry only the idempotent final ledger transition, never a model call.
        for _ in range(2):
            try:
                await self.call("finish",{"success":success is True});return
            except MeterError: pass
        LOG.warning("VELIA_AGENT_METER_SETTLEMENT_UNAVAILABLE")


class ByokAdmission(Admission):
    """One gateway-authenticated flat service admission; no provider data."""
    PATH="/internal/velia-credit/byok/"

    def __init__(self,owner):
        super().__init__(owner,"gateway")

    async def reserve(self):
        if self.started or self.finished or self.exempt:
            raise MeterError("operation_conflict",409)
        result=await self.call("reserve",{})
        if result.get("preview") is True or result.get("exempt") is True:
            self.exempt=True
            return
        if result.get("reserved") is not True:
            raise MeterError("credit_meter_unavailable")
        self.started=True

    async def finish(self,success):
        if not self.started or self.finished:return
        self.finished=True
        for _ in range(2):
            try:
                result=await self.call("finish",{"success":success is True})
                if result.get("state") in ({"settled","unpriced"} if success else {"released","settled","unpriced"}):
                    return
            except MeterError:pass
        LOG.warning("VELIA_BYOK_METER_SETTLEMENT_UNAVAILABLE")
        if success:
            # No [DONE] completion unless the idempotent ledger transition is
            # confirmed. Never retry the user's external model request.
            raise MeterError("credit_meter_unavailable")
