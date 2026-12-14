"""Default-off, paid local vision pilot. Canonical API key/credit registry."""
import asyncio
import json
import os
import time
import shutil
from pathlib import Path
from aiohttp import web
from services.agentix_vision_input import VisionError, normalize, verify, analyze, MAX_BODY
from services.agentix_model_api import KEY, ATTEMPT

PRODUCTS={"visual":"agentix_vision_visual","detail":"agentix_vision_detail","ocr":"agentix_vision_ocr"}
LOCK="velia:agentix:vision-pilot"


def enabled():
    return os.getenv("VELIA_AGENTIX_VISION_PILOT_ENABLED","").strip().lower()=="true"


def authorize(raw):
    from services.developer_api_service import authenticate_api_key
    auth=authenticate_api_key(raw)
    if not auth or auth.get("environment")!="test":
        raise VisionError("invalid_api_key",401)
    allowed={v.strip() for v in os.getenv("VELIA_AGENTIX_VISION_PILOT_CLIENT_IDS","").split(",") if v.strip()}
    if "vision:analyze" not in set(auth.get("scopes") or ()) or str(auth["client_id"]) not in allowed:
        raise VisionError("pilot_access_required",403)
    return auth


def available(mode):
    if mode=="ocr":
        return bool(shutil.which("tesseract"))
    from services import velia_shared_vision as vision
    return vision.enabled() and Path(vision._PYTHON).is_file() and Path(vision._MODEL).is_dir()


def run(raw,attempt,data):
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
    charged=0
    status=503
    try:
        cur.execute("SELECT pg_try_advisory_lock(hashtextextended(%s,0))",(LOCK,))
        locked=bool(cur.fetchone()[0])
        if not locked:
            raise VisionError("vision_busy",429)
        auth=authorize(raw)
        if not enforce_api_limits(auth).get("ok"):
            raise VisionError("rate_limit_exceeded",429)
        if not available(data["mode"]):
            raise VisionError("vision_unavailable",503)
        cur.execute("SELECT COUNT(*) FROM api_jobs WHERE job_type='agentix_vision' AND created_at>=CURRENT_DATE")
        if cur.fetchone()[0]>=30:
            raise VisionError("pilot_daily_limit",429)
        cur.execute("SELECT COUNT(*) FROM api_jobs WHERE job_type='agentix_vision' AND client_id=%s AND created_at>=CURRENT_DATE",(auth["client_id"],))
        if cur.fetchone()[0]>=5:
            raise VisionError("pilot_client_daily_limit",429)
        conn.commit()
        width,height=verify(data)
        try:
            reserved=create_billed_api_job(client_id=int(auth["client_id"]),key_id=int(auth["key_id"]),
                job_type="agentix_vision",product_code=PRODUCTS[data["mode"]],
                idempotency_key="agentix-vision:"+attempt,require_positive_price=True,
                request_payload={"digest":data["digest"],"mime":data["mime"],"mode":data["mode"],
                    "width":width,"height":height})
        except ApiBillingError as exc:
            raise VisionError("insufficient_api_credits" if exc.code=="insufficient_api_credits" else "vision_product_unavailable",
                402 if exc.code=="insufficient_api_credits" else 409) from None
        if reserved.get("idempotent"):
            raise VisionError("request_already_submitted",409)
        job_id=reserved["job"]["job_id"]
        try:
            result=analyze(data)
        except Exception as exc:
            complete_api_job_failure(job_id,"vision_analysis_failed",reserved_only=True)
            if isinstance(exc,VisionError):
                raise
            raise VisionError("vision_analysis_failed",502) from None
        settled=complete_api_job_success(job_id,{"mode":data["mode"],"width":width,"height":height,
            "kind":result["kind"]})
        charged=int(settled["job"]["units_charged"])
        status=200
        return {"id":job_id,"object":"vision.analysis","mode":data["mode"],"width":width,"height":height,
            "result":result,"credits_charged":charged,"warning":"Machine analysis may be inaccurate."}
    except VisionError as exc:
        status=exc.status
        raise
    finally:
        if locked:
            try:
                record_api_usage(auth,job_id or "agentix-vision-attempt","/v1/vision/analyze","POST",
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


def setup_agentix_vision_api(app):
    active=set()
    def response(value,status=200):
        return web.json_response(value,status=status,headers={"Cache-Control":"no-store"})
    def error(code,status):
        return response({"error":{"message":code,"type":"agentix_api_error","code":code}},status)
    def done(task):
        active.discard(task)
        if not task.cancelled():
            task.exception()
    async def handle(request):
        if not enabled():
            return error("vision_api_disabled",503)
        bearer=request.headers.get("Authorization","")
        if not bearer.startswith("Bearer ") or not KEY.fullmatch(bearer[7:]):
            return error("invalid_api_key",401)
        if request.query:
            return error("invalid_request",400)
        attempt=request.headers.get("Idempotency-Key","")
        if not ATTEMPT.fullmatch(attempt):
            return error("idempotency_key_required",400)
        if request.content_type!="application/json":
            return error("json_required",415)
        if active:
            return error("vision_busy",429)
        # Admit at most one body reader/worker per process, including slow uploads.
        ticket=object()
        active.add(ticket)
        try:
            await asyncio.to_thread(authorize,bearer[7:])
            async def read():
                buf=bytearray()
                async for chunk in request.content.iter_chunked(65536):
                    buf.extend(chunk)
                    if len(buf)>MAX_BODY:
                        raise VisionError("request_too_large",413)
                return normalize(json.loads(buf))
            data=await asyncio.wait_for(read(),timeout=15)
            task=asyncio.create_task(asyncio.to_thread(run,bearer[7:],attempt,data))
            active.add(task)
            task.add_done_callback(done)
            return response(await asyncio.shield(task))
        except VisionError as exc:
            return error(exc.code,exc.status)
        except asyncio.TimeoutError:
            return error("upload_timeout",408)
        except (ValueError,TypeError,UnicodeError):
            return error("invalid_request",400)
        except Exception:
            return error("vision_api_unavailable",503)
        finally:
            active.discard(ticket)
    app.router.add_post("/v1/vision/analyze",handle)
