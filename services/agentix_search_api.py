"""Default-off Agentix search, with canonical API credit reservations."""
import asyncio
import hashlib
import json
import os
import time
from aiohttp import web
from services.agentix_search_contract import SearchError,normalize,validate_result,MAX_BODY,MAX_RESPONSE
from services.agentix_model_api import KEY,ATTEMPT

LOCK="velia:agentix:search-pilot"
BRIDGE="https://velyoncore.ai/internal/agentix/search"
PRODUCT="agentix_search_web"


def enabled():
    return os.getenv("VELIA_AGENTIX_SEARCH_PILOT_ENABLED","").strip().lower()=="true"


def authorize(raw):
    from services.developer_api_service import authenticate_api_key
    auth=authenticate_api_key(raw)
    if not auth or auth.get("environment")!="test":
        raise SearchError("invalid_api_key",401)
    allowed={v.strip() for v in os.getenv("VELIA_AGENTIX_SEARCH_PILOT_CLIENT_IDS","").split(",") if v.strip()}
    if "search:query" not in set(auth.get("scopes") or ()) or str(auth["client_id"]) not in allowed:
        raise SearchError("pilot_access_required",403)
    return auth


def bridge_secret():
    value=os.getenv("VELIA_AGENTIX_SEARCH_BRIDGE_TOKEN","")
    if len(value)<32 or not value.isascii():
        raise SearchError("search_bridge_unavailable",503)
    return value


def execute(data,secret):
    import requests
    with requests.Session() as client:
        client.trust_env=False
        with client.post(BRIDGE,json=data,headers={"Authorization":"Bearer "+secret},
                allow_redirects=False,stream=True,timeout=(5,25)) as response:
            if response.status_code!=200:
                raise SearchError("search_execution_failed",429 if response.status_code==429 else 502)
            body=bytearray()
            started=time.monotonic()
            for part in response.iter_content(chunk_size=4096):
                body.extend(part)
                if len(body)>MAX_RESPONSE or time.monotonic()-started>10:
                    raise SearchError("search_response_limit",502)
    return validate_result(json.loads(body),data["limit"])


def run(raw,attempt,data):
    from db.database import get_connection
    from services import velia_privacy_shield as privacy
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
            raise SearchError("search_busy",429)
        auth=authorize(raw)
        if not enforce_api_limits(auth).get("ok"):
            raise SearchError("rate_limit_exceeded",429)
        secret=bridge_secret()
        try:
            query=privacy.protect_search(data["query"])
        except privacy.PrivacyBlocked:
            raise SearchError("privacy_search_blocked",400) from None
        data={**data,"query":query}
        cur.execute("SELECT COUNT(*) FROM api_jobs WHERE job_type='agentix_search' AND created_at>=CURRENT_DATE")
        if cur.fetchone()[0]>=100:
            raise SearchError("pilot_daily_limit",429)
        cur.execute("SELECT COUNT(*) FROM api_jobs WHERE job_type='agentix_search' AND client_id=%s AND created_at>=CURRENT_DATE",(auth["client_id"],))
        if cur.fetchone()[0]>=10:
            raise SearchError("pilot_client_daily_limit",429)
        conn.commit()
        # HMAC avoids storing the raw query or a readily dictionary-searchable hash.
        import hmac
        digest=hmac.new(secret.encode("ascii"),query.encode("utf-8"),hashlib.sha256).hexdigest()
        try:
            reserved=create_billed_api_job(client_id=int(auth["client_id"]),key_id=int(auth["key_id"]),
                job_type="agentix_search",product_code=PRODUCT,idempotency_key="agentix-search:"+attempt,
                request_payload={"query_digest":digest,"limit":data["limit"]},require_positive_price=True)
        except ApiBillingError as exc:
            raise SearchError("insufficient_api_credits" if exc.code=="insufficient_api_credits" else "search_product_unavailable",
                402 if exc.code=="insufficient_api_credits" else 409) from None
        if reserved.get("idempotent"):
            raise SearchError("request_already_submitted",409)
        job_id=reserved["job"]["job_id"]
        try:
            result=execute(data,secret)
        except Exception as exc:
            complete_api_job_failure(job_id,"search_execution_failed",reserved_only=True)
            if isinstance(exc,SearchError):
                raise
            raise SearchError("search_execution_failed",502) from None
        settled=complete_api_job_success(job_id,{"result_count":len(result["results"]),
            "retrieved_at":result["retrieved_at"]})
        charged=int(settled["job"]["units_charged"])
        status=200
        return {"id":job_id,"object":"search.results",**result,"credits_charged":charged}
    except SearchError as exc:
        status=exc.status
        raise
    finally:
        if locked:
            try:
                record_api_usage(auth,job_id or "agentix-search-attempt","/v1/search","POST",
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


def setup_agentix_search_api(app):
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
            return error("search_api_disabled",503)
        bearer=request.headers.get("Authorization","")
        if not bearer.startswith("Bearer ") or not KEY.fullmatch(bearer[7:]):
            return error("invalid_api_key",401)
        attempt=request.headers.get("Idempotency-Key","")
        if request.query or not ATTEMPT.fullmatch(attempt):
            return error("invalid_request",400)
        if request.content_type!="application/json":
            return error("json_required",415)
        if active:
            return error("search_busy",429)
        ticket=object()
        active.add(ticket)
        try:
            await asyncio.to_thread(authorize,bearer[7:])
            async def read():
                buf=bytearray()
                async for part in request.content.iter_chunked(1024):
                    buf.extend(part)
                    if len(buf)>MAX_BODY:
                        raise SearchError("request_too_large",413)
                return normalize(json.loads(buf))
            data=await asyncio.wait_for(read(),timeout=10)
            task=asyncio.create_task(asyncio.to_thread(run,bearer[7:],attempt,data))
            active.add(task)
            task.add_done_callback(done)
            return reply(await asyncio.shield(task))
        except SearchError as exc:
            return error(exc.code,exc.status)
        except asyncio.TimeoutError:
            return error("upload_timeout",408)
        except (ValueError,TypeError,UnicodeError):
            return error("invalid_request",400)
        except Exception:
            return error("search_api_unavailable",503)
        finally:
            active.discard(ticket)
    app.router.add_post("/v1/search",handle)
