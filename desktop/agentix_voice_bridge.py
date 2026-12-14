"""Private Agentix voice execution, using the existing voice engines only."""
import asyncio
import base64
import hmac
import json
import os
from aiohttp import ClientSession,ClientTimeout,web
from services.agentix_voice_contract import VoiceError,normalize,decode,validate_result,MAX_BODY,MAX_INPUT,MAX_OUTPUT


def bridge_authorized(header,env=None):
    env=os.environ if env is None else env
    secret=env.get("VELIA_AGENTIX_VOICE_BRIDGE_TOKEN","")
    return (env.get("VELIA_AGENTIX_VOICE_PILOT_ENABLED","").strip().lower()=="true"
            and len(secret)>=32 and secret.isascii() and isinstance(header,str)
            and hmac.compare_digest(header.encode("utf-8"),("Bearer "+secret).encode("ascii")))


async def execute(kind,data):
    if kind=="transcribe":
        from desktop.voice_transcription import enabled,transcribe,TranscriptionLimited,WEB_VOICE_PROMPTS
        if not enabled():
            raise VoiceError("asr_unavailable",503)
        try:
            text=await transcribe(decode(data["audio_base64"],MAX_INPUT),"audio/wav",data["language"],
                prompt=WEB_VOICE_PROMPTS.get(data["language"],""),timeout=20)
        except TranscriptionLimited:
            raise VoiceError("asr_rate_limit",429) from None
        return {"text":text}
    from desktop import voice_lab_routes as lab
    url=lab.endpoint()
    token=os.getenv("VELIA_LOCAL_V15_INTERNAL_TOKEN","")
    if not lab.velvet_only() or not url or not token:
        raise VoiceError("velvet_unavailable",503)
    reference=await asyncio.to_thread(lab.published_velvet)
    if not reference:
        raise VoiceError("velvet_unavailable",503)
    # Published approved brand reference only; no fallback or caller voice sample.
    lab.validate_reference(reference)
    profile={"text":data["input"],"seed":42,"quality":True}
    if data["language"]:
        profile["language_hint"]=data["language"]
    headers={"Authorization":"Bearer "+token}
    async with ClientSession(timeout=ClientTimeout(total=85,connect=5),trust_env=False) as session:
        capabilities={}
        ready=await asyncio.wait_for(lab.wait_for_engine(session,url,headers,capabilities=capabilities),timeout=15)
        if not ready or not capabilities.get("local_v15_ready"):
            raise VoiceError("velvet_unavailable",503)
        async with session.post(url,json=lab.payload(profile,reference,capabilities=capabilities),
                headers=headers,allow_redirects=False,timeout=ClientTimeout(total=65,connect=5)) as response:
            if response.status!=200:
                raise VoiceError("velvet_busy" if response.status==429 else "velvet_failed",
                    429 if response.status==429 else 502)
            raw=bytearray()
            async for part in response.content.iter_chunked(65536):
                raw.extend(part)
                if len(raw)>MAX_OUTPUT:
                    raise VoiceError("voice_response_too_large",502)
    return {"voice":"velia-velvet","format":"wav","audio_base64":base64.b64encode(raw).decode("ascii")}


def setup_agentix_voice_bridge(app):
    active=set()
    def reply(value,status=200):
        return web.json_response(value,status=status,headers={"Cache-Control":"no-store"})
    def done(task):
        active.discard(task)
        if not task.cancelled():
            task.exception()
    async def handle(request):
        if not bridge_authorized(request.headers.get("Authorization","")):
            return reply({"error":"voice_bridge_unavailable"},403)
        if request.query or request.content_type!="application/json":
            return reply({"error":"invalid_request"},400)
        if active:
            return reply({"error":"voice_busy"},429)
        kind=request.match_info["kind"]
        ticket=object()
        active.add(ticket)
        try:
            async def read():
                buf=bytearray()
                async for part in request.content.iter_chunked(65536):
                    buf.extend(part)
                    if len(buf)>MAX_BODY:
                        raise VoiceError("request_too_large",413)
                return json.loads(buf)
            body=await asyncio.wait_for(read(),timeout=15)
            data,_=await asyncio.to_thread(normalize,kind,body)
            async def perform():
                result=await execute(kind,data)
                clean,_=await asyncio.to_thread(validate_result,kind,result)
                return clean
            task=asyncio.create_task(perform())
            active.add(task)
            task.add_done_callback(done)
            return reply(await asyncio.shield(task))
        except VoiceError as exc:
            return reply({"error":exc.code},exc.status)
        except (ValueError,TypeError,UnicodeError):
            return reply({"error":"invalid_request"},400)
        except Exception:
            return reply({"error":"voice_execution_failed"},503)
        finally:
            active.discard(ticket)
    app.router.add_post("/internal/agentix/voice/{kind:transcribe|speech}",handle)
