"""Default-off ASR/Velvet pilot. All billing stays in the account authority."""
import asyncio
import json
import os
import time
from aiohttp import web
from services.agentix_voice_contract import VoiceError,normalize,validate_result,MAX_BODY,MAX_RESPONSE
from services.agentix_model_api import KEY,ATTEMPT

PRODUCTS={"transcribe":"agentix_voice_asr","speech":"agentix_voice_velvet"}
LOCK="velia:agentix:voice-pilot"
# Fixed trusted deployed gateway, never a caller-supplied destination.
BRIDGE="https://velyoncore.ai/internal/agentix/voice/"


def enabled():
    return os.getenv("VELIA_AGENTIX_VOICE_PILOT_ENABLED","").strip().lower()=="true"


def authorize(raw):
    from services.developer_api_service import authenticate_api_key
    auth=authenticate_api_key(raw)
    if not auth or auth.get("environment")!="test":
        raise VoiceError("invalid_api_key",401)
    allowed={v.strip() for v in os.getenv("VELIA_AGENTIX_VOICE_PILOT_CLIENT_IDS","").split(",") if v.strip()}
    if "voice:invoke" not in set(auth.get("scopes") or ()) or str(auth["client_id"]) not in allowed:
        raise VoiceError("pilot_access_required",403)
    return auth


def execute(kind,data):
    import requests
    secret=os.getenv("VELIA_AGENTIX_VOICE_BRIDGE_TOKEN","")
    if kind not in PRODUCTS or len(secret)<32 or not secret.isascii():
        raise VoiceError("voice_bridge_unavailable",503)
    start=time.monotonic()
    with requests.Session() as client:
        client.trust_env=False
        with client.post(BRIDGE+kind,json=data,headers={"Authorization":"Bearer "+secret},
                allow_redirects=False,stream=True,timeout=(5,110)) as response:
            if response.status_code!=200:
                raise VoiceError("voice_execution_failed",429 if response.status_code==429 else 502)
            body=bytearray()
            for part in response.iter_content(chunk_size=65536):
                body.extend(part)
                if len(body)>MAX_RESPONSE or time.monotonic()-start>120:
                    raise VoiceError("voice_response_limit",502)
    return validate_result(kind,json.loads(body))


def run(raw,attempt,kind,data,metadata):
    from db.database import get_connection
    from services.developer_api_service import enforce_api_limits,record_api_usage
    from services.developer_api_billing_service import (ApiBillingError,create_billed_api_job,
        complete_api_job_success,complete_api_job_failure)
    started=time.monotonic()
    auth=authorize(raw)
    conn=get_connection()
    cur=conn.cursor()
    locked=False
    job_id=None
    status=503
    charged=0
    try:
        cur.execute("SELECT pg_try_advisory_lock(hashtextextended(%s,0))",(LOCK,))
        locked=bool(cur.fetchone()[0])
        if not locked:
            raise VoiceError("voice_busy",429)
        auth=authorize(raw)
        if not enforce_api_limits(auth).get("ok"):
            raise VoiceError("rate_limit_exceeded",429)
        secret=os.getenv("VELIA_AGENTIX_VOICE_BRIDGE_TOKEN","")
        if len(secret)<32 or not secret.isascii():
            raise VoiceError("voice_bridge_unavailable",503)
        cur.execute("SELECT COUNT(*) FROM api_jobs WHERE job_type='agentix_voice' AND created_at>=CURRENT_DATE")
        if cur.fetchone()[0]>=30:
            raise VoiceError("pilot_daily_limit",429)
        cur.execute("SELECT COUNT(*) FROM api_jobs WHERE job_type='agentix_voice' AND client_id=%s AND created_at>=CURRENT_DATE",(auth["client_id"],))
        if cur.fetchone()[0]>=5:
            raise VoiceError("pilot_client_daily_limit",429)
        conn.commit()
        try:
            reserved=create_billed_api_job(client_id=int(auth["client_id"]),key_id=int(auth["key_id"]),
                job_type="agentix_voice",product_code=PRODUCTS[kind],idempotency_key="agentix-voice:"+attempt,
                request_payload={"kind":kind,**metadata},require_positive_price=True)
        except ApiBillingError as exc:
            raise VoiceError("insufficient_api_credits" if exc.code=="insufficient_api_credits" else "voice_product_unavailable",
                402 if exc.code=="insufficient_api_credits" else 409) from None
        if reserved.get("idempotent"):
            raise VoiceError("request_already_submitted",409)
        job_id=reserved["job"]["job_id"]
        try:
            result,usage=execute(kind,data)
        except Exception as exc:
            complete_api_job_failure(job_id,"voice_execution_failed",reserved_only=True)
            if isinstance(exc,VoiceError):
                raise
            raise VoiceError("voice_execution_failed",502) from None
        settled=complete_api_job_success(job_id,{"kind":kind,**usage})
        charged=int(settled["job"]["units_charged"])
        status=200
        return {"id":job_id,"object":"voice."+kind,**result,"credits_charged":charged}
    except VoiceError as exc:
        status=exc.status
        raise
    finally:
        if locked:
            try:
                record_api_usage(auth,job_id or "agentix-voice-attempt","/v1/voice/"+kind,"POST",
                    status,units=charged,latency_ms=int((time.monotonic()-started)*1000))
            except Exception:
                pass
        try:
            conn.rollback()
            if locked:
                cur.execute("SELECT pg_advisory_unlock(hashtextextended(%s,0))",(LOCK,))
                conn.commit()
        finally:
            cur.close()
            conn.close()


def setup_agentix_voice_api(app):
    active=set()
    def reply(value,status=200):
        return web.json_response(value,status=status,headers={"Cache-Control":"no-store"})
    def error(code,status):
        return reply({"error":{"message":code,"type":"agentix_api_error","code":code}},status)
    def done(task):
        active.discard(task)
        if not task.cancelled():
            task.exception()
    async def handle(request):
        if not enabled():
            return error("voice_api_disabled",503)
        bearer=request.headers.get("Authorization","")
        if not bearer.startswith("Bearer ") or not KEY.fullmatch(bearer[7:]):
            return error("invalid_api_key",401)
        attempt=request.headers.get("Idempotency-Key","")
        if request.query or not ATTEMPT.fullmatch(attempt):
            return error("invalid_request",400)
        if request.content_type!="application/json":
            return error("json_required",415)
        if active:
            return error("voice_busy",429)
        ticket=object()
        active.add(ticket)
        try:
            await asyncio.to_thread(authorize,bearer[7:])
            async def read():
                buf=bytearray()
                async for part in request.content.iter_chunked(65536):
                    buf.extend(part)
                    if len(buf)>MAX_BODY:
                        raise VoiceError("request_too_large",413)
                return json.loads(buf)
            body=await asyncio.wait_for(read(),timeout=15)
            kind=request.match_info["kind"]
            data,metadata=await asyncio.to_thread(normalize,kind,body)
            task=asyncio.create_task(asyncio.to_thread(run,bearer[7:],attempt,kind,data,metadata))
            active.add(task)
            task.add_done_callback(done)
            return reply(await asyncio.shield(task))
        except VoiceError as exc:
            return error(exc.code,exc.status)
        except asyncio.TimeoutError:
            return error("upload_timeout",408)
        except (ValueError,TypeError,UnicodeError):
            return error("invalid_request",400)
        except Exception:
            return error("voice_api_unavailable",503)
        finally:
            active.discard(ticket)
    app.router.add_post("/v1/voice/{kind:transcribe|speech}",handle)
