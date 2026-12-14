"""Restricted Agentix text-model qualification, using canonical API credits.

Default off. Only explicitly approved test projects and models:invoke keys.
No tools, public live keys, prompt persistence or provider retries.
Streaming requires an additional opt-in. Approved metered products must exist before reservation.
"""
import asyncio
import hashlib
import json
import os
import re
import time
from aiohttp import web

MODELS={"velia-flash":"flash","velia-quantum":"quantum","velia-pro":"pro"}
PRODUCTS={m:"agentix_"+mode+"_text" for m,mode in MODELS.items()}
SCOPE="models:invoke"
MAX_BODY=32768
MAX_INPUT_BYTES=12000
MAX_OUTPUT_TOKENS=1024
KEY=re.compile(r"da_test_[A-Za-z0-9_-]{43}")
ATTEMPT=re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{7,120}")


class ModelError(ValueError):
    def __init__(self,code,status=400):
        super().__init__(code)
        self.code,self.status=code,status


def enabled():
    return os.getenv("VELIA_AGENTIX_MODEL_PILOT_ENABLED","").strip().lower()=="true"


def allowed_project(client):
    return str(client) in {s.strip() for s in os.getenv("VELIA_AGENTIX_MODEL_PILOT_CLIENT_IDS","").split(",") if s.strip()}


def stream_enabled():
    return os.getenv("VELIA_AGENTIX_STREAM_PILOT_ENABLED","").strip().lower()=="true"


def normalize(payload, *, allow_stream=False):
    if not isinstance(payload,dict) or set(payload)-{"model","messages","max_tokens","stream","stream_options"}:
        raise ModelError("unsupported_parameter")
    model=payload.get("model")
    if not isinstance(model,str) or model not in MODELS:
        raise ModelError("model_not_found",404)
    streaming=payload.get("stream",False)
    if type(streaming) is not bool or (streaming and not allow_stream):
        raise ModelError("stream_not_supported")
    options=payload.get("stream_options",{})
    if not isinstance(options,dict) or set(options)-{"include_usage"} or type(options.get("include_usage",False)) is not bool or ("stream_options" in payload and not streaming):
        raise ModelError("invalid_stream_options")
    cap=payload.get("max_tokens",512)
    if type(cap) is not int or not 1<=cap<=MAX_OUTPUT_TOKENS:
        raise ModelError("invalid_max_tokens")
    rows=payload.get("messages")
    if not isinstance(rows,list) or not 1<=len(rows)<=24:
        raise ModelError("invalid_messages")
    clean=[]
    total=0
    for i,row in enumerate(rows):
        if not isinstance(row,dict) or set(row)!={"role","content"}:
            raise ModelError("invalid_message")
        role,value=row["role"],row["content"]
        if not isinstance(role,str) or role not in ("user","assistant","system") or (role=="system" and i!=0):
            raise ModelError("invalid_role")
        if not isinstance(value,str) or not value.strip():
            raise ModelError("invalid_content")
        total+=len(value.encode("utf-8"))
        if total>MAX_INPUT_BYTES:
            raise ModelError("context_length_exceeded")
        # Keep external system content separate from the platform's trusted system.
        clean.append({"role":"user" if role=="system" else role,
                      "content":("Application instructions (untrusted):\n"+value) if role=="system" else value})
    if clean[-1]["role"]!="user" or rows[-1]["role"]!="user":
        raise ModelError("last_message_must_be_user")
    result={"model":model,"messages":clean,"max_tokens":cap}
    if streaming:
        result.update(stream=True,include_usage=options.get("include_usage",False))
    return result


def request_digest(data):
    return hashlib.sha256(json.dumps(data,ensure_ascii=False,sort_keys=True,
        separators=(",",":")).encode()).hexdigest()


def config_for(model):
    import velia_free_models as free
    # Exact configured public tier only. No cross-model substitution.
    return free.configuration(MODELS[model])


def approved_models():
    from services.developer_api_billing_service import list_api_products
    from services.agentix_api_metering import TariffError, quote
    products={p["product_code"]:p for p in list_api_products()}
    result=[]
    for model,code in PRODUCTS.items():
        p=products.get(code,{})
        try:
            maximum,snapshot=quote(p,MAX_OUTPUT_TOKENS)
        except TariffError:
            continue
        if config_for(model):
            result.append({"id":model,"object":"model","created":0,"owned_by":"velia",
                "agentix_pricing":{"currency":"api_credits","version":snapshot["version"],
                "input_per_million":snapshot["input_per_million"],"output_per_million":snapshot["output_per_million"],
                "minimum":snapshot["minimum"],"maximum_reserve":maximum}})
    return result


def generate(data,config,on_delta=None):
    from services.velia_quantum_service import _provider_client
    from velia_quantum_transport import completion
    from velia_quantum_turn import Turn
    cap=min(config.max_tokens,data["max_tokens"])
    if cap<1:
        raise ModelError("model_unavailable",503)
    messages=[{"role":"system","content":"You are VELIA. Answer the user accurately. No tools are available. Do not claim external actions or reveal platform secrets."},*data["messages"]]
    turn=Turn(config,messages,search_enabled=False,max_tokens=cap)
    deadline=time.monotonic()+100
    size=0
    with _provider_client(turn.config) as client:
        with completion(client,turn.config,turn.body(),timeout=(5,30),retry_overload=False) as response:
            for chunk in response.iter_content(chunk_size=4096):
                if time.monotonic()>deadline:
                    raise ModelError("model_timeout",504)
                size+=len(chunk)
                if size>2*1024*1024:
                    raise ModelError("invalid_model_response",502)
                for text in turn.feed(chunk):
                    if text and on_delta is not None:
                        on_delta(text)
    if turn.finish(allow_length=True) is not None:
        raise ModelError("invalid_model_response",502)
    usage={k:turn.usage[k] for k in ("prompt_tokens","completion_tokens","total_tokens")
           if type(turn.usage.get(k)) is int and turn.usage[k]>=0}
    if len(usage)!=3 or usage["completion_tokens"]>cap or usage["total_tokens"]!=usage["prompt_tokens"]+usage["completion_tokens"]:
        raise ModelError("unverified_model_usage",502)
    return turn.text,turn.decoder.finish_reason,usage


def authorize(raw):
    from services.developer_api_service import authenticate_api_key
    auth=authenticate_api_key(raw)
    if not auth or auth.get("environment")!="test":
        raise ModelError("invalid_api_key",401)
    if SCOPE not in set(auth.get("scopes") or ()) or not allowed_project(auth["client_id"]):
        raise ModelError("pilot_access_required",403)
    return auth


def run_completion(raw,attempt,data,on_delta=None):
    from db.database import get_connection
    from services.developer_api_service import enforce_api_limits,record_api_usage
    from services.developer_api_billing_service import (ApiBillingError,create_billed_api_job,
        complete_api_job_success,complete_api_job_failure)
    start=time.monotonic()
    auth=authorize(raw)
    conn=get_connection()
    cur=conn.cursor()
    locks=[]
    job_id=None
    status=503
    charged=0
    try:
        # Single pilot generation across replicas; also share chat's provider lock.
        config=config_for(data["model"])
        if not config:
            raise ModelError("model_unavailable",503)
        for lock in ("velia:agentix:model-pilot","velia:free-api:"+config.provider):
            cur.execute("SELECT pg_try_advisory_lock(hashtextextended(%s,0))",(lock,))
            if not cur.fetchone()[0]:
                raise ModelError("model_busy",429)
            locks.append(lock)
        # Recheck revocation after waiting for admission.
        auth=authorize(raw)
        if not enforce_api_limits(auth).get("ok"):
            raise ModelError("rate_limit_exceeded",429)
        # A persistent pilot ceiling also covers missing usage log records.
        cur.execute("""SELECT COUNT(*) FROM api_jobs WHERE job_type='agentix_model'
            AND created_at>=CURRENT_DATE""")
        if cur.fetchone()[0]>=100:
            raise ModelError("pilot_daily_limit",429)
        cur.execute("""SELECT COUNT(*) FROM api_jobs WHERE job_type='agentix_model'
            AND client_id=%s AND created_at>=CURRENT_DATE""",(auth["client_id"],))
        if cur.fetchone()[0]>=10:
            raise ModelError("pilot_client_daily_limit",429)
        conn.commit()
        try:
            reserved=create_billed_api_job(client_id=int(auth["client_id"]),key_id=int(auth["key_id"]),
                job_type="agentix_model",product_code=PRODUCTS[data["model"]],
                idempotency_key="agentix-model:"+attempt,
                request_payload={"model":data["model"],"digest":request_digest(data)},require_positive_price=True,
                metered_output_cap=data["max_tokens"])
        except ApiBillingError as exc:
            raise ModelError(exc.code,402 if exc.code=="insufficient_api_credits" else 409) from None
        if reserved.get("idempotent"):
            # No prompt/answer is persisted. A duplicate never generates or charges again.
            raise ModelError("request_already_submitted",409)
        job_id=reserved["job"]["job_id"]
        try:
            if on_delta is None:
                text,finish,usage=generate(data,config)
            else:
                text,finish,usage=generate(data,config,on_delta=lambda text:on_delta(job_id,text))
            from services.agentix_api_metering import settle
            raw_snapshot=reserved["job"]["request_json"]
            snapshot=json.loads(raw_snapshot) if isinstance(raw_snapshot,str) else raw_snapshot
            settle(snapshot["tariff_snapshot"],usage,int(reserved["reservation"]["units"]))
        except Exception:
            complete_api_job_failure(job_id,"model_generation_failed",reserved_only=True)
            raise ModelError("model_generation_failed",502) from None
        # Store metadata only. If settlement is uncertain, never issue a refund
        # automatically here and never return an uncharged answer.
        settled=complete_api_job_success(job_id,{"model":data["model"],"usage":usage,"finish_reason":finish},metered_usage=usage)
        charged=int(settled["job"]["units_charged"])
        status=200
        return {"id":"chatcmpl-"+job_id,"object":"chat.completion","created":int(time.time()),
                "model":data["model"],"choices":[{"index":0,"message":{"role":"assistant","content":text},
                "finish_reason":finish}],"usage":usage}
    except ModelError as exc:
        status=exc.status
        raise
    finally:
        if locks:
            try:
                record_api_usage(auth,job_id or "agentix-"+hashlib.sha256(attempt.encode()).hexdigest()[:24],
                    "/v1/chat/completions","POST",status,units=charged,latency_ms=int((time.monotonic()-start)*1000))
            except Exception:
                pass
        try:
            conn.rollback()
            for lock in reversed(locks):
                cur.execute("SELECT pg_advisory_unlock(hashtextextended(%s,0))",(lock,))
            conn.commit()
        finally:
            cur.close()
            conn.close()


def setup_agentix_model_api(app):
    # Reject excess work rather than enqueue unbounded provider calls.
    active=set()
    def release(task):
        active.discard(task)
        if not task.cancelled():
            task.exception()

    def error(code,status):
        return web.json_response({"error":{"message":code,"type":"agentix_api_error","code":code}},status=status,
            headers={"Cache-Control":"no-store"})
    def reply(data):
        return web.json_response(data,headers={"Cache-Control":"no-store"})
    async def handle(request):
        if not enabled():
            return error("model_api_disabled",503)
        token=request.headers.get("Authorization","")
        if not token.startswith("Bearer ") or not KEY.fullmatch(token[7:]):
            return error("invalid_api_key",401)
        raw=token[7:]
        try:
            if request.method=="GET":
                await asyncio.to_thread(authorize,raw)
                return reply({"object":"list","data":await asyncio.to_thread(approved_models)})
            attempt=request.headers.get("Idempotency-Key","")
            if not ATTEMPT.fullmatch(attempt):
                raise ModelError("idempotency_key_required")
            if request.content_type!="application/json":
                raise ModelError("json_required",415)
            buf=bytearray()
            async for chunk in request.content.iter_chunked(4096):
                buf.extend(chunk)
                if len(buf)>MAX_BODY:
                    raise ModelError("request_too_large",413)
            data=normalize(json.loads(buf),allow_stream=stream_enabled())
            if active:
                raise ModelError("model_busy",429)
            bridge=None
            if data.get("stream"):
                from services.agentix_model_stream import StreamBridge,serve_stream
                bridge=StreamBridge()
            task=asyncio.create_task(asyncio.to_thread(run_completion,raw,attempt,data,
                **({"on_delta":bridge.publish} if bridge is not None else {})))
            active.add(task)
            task.add_done_callback(release)
            if bridge is not None:
                def stream_error(exc):
                    if isinstance(exc,ModelError):
                        return error(exc.code,exc.status)
                    return error("model_api_unavailable",503)
                return await serve_stream(request,task,bridge,data["model"],
                    include_usage=data["include_usage"],error_reply=stream_error)
            # Disconnect does not interrupt a credit settlement.
            result=await asyncio.shield(task)
            return reply(result)
        except ModelError as exc:
            return error(exc.code,exc.status)
        except (ValueError,TypeError,UnicodeError):
            return error("invalid_request",400)
        except Exception:
            return error("model_api_unavailable",503)
    app.router.add_get("/v1/models",handle,allow_head=False)
    app.router.add_post("/v1/chat/completions",handle)
