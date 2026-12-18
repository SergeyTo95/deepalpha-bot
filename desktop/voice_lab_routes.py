"""Private experimental voice design; does not change the live chat TTS."""
import asyncio
import json
import math
import logging
import os
import time
import uuid
import wave
import struct
import io
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import ClientSession, ClientTimeout, ClientConnectionError, web
import base64
import hashlib
from functools import lru_cache
from cryptography.fernet import Fernet
from desktop.guest_store import GuestStore
from velia_desktop_routes import AuthenticationUnavailable, flash_endpoint, flash_enabled

def get_connection():
    return GuestStore(os.environ["VELIA_WEB_GUEST_DATABASE_URL"]).connect()

def cipher():
    key = os.environ["VELIA_WEB_SESSION_KEY"].encode()
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"velia-voice-lab-v1:" + key).digest()))

MAX_WAV = 4 * 1024 * 1024

def allowed(user_id):
    ids = {v.strip() for v in os.getenv("VELIA_VOICE_LAB_TESTER_IDS", "").split(",") if v.strip().isdigit()}
    return str(user_id).isdigit() and int(user_id) > 0 and str(user_id) in ids

def velvet_only():
    return os.getenv("VELIA_VELVET_ONLY","").lower() in {"1","true"}


def live_allowed(user):
    return allowed(user) or (velvet_only() and type(user) is int and user > 0)


@lru_cache(maxsize=1)
def published_velvet():
    # Pin the approved owner's saved custom WAV once. Never select a random
    # tester, fall back to the bundled voice, or expose the WAV to clients.
    ids={v.strip() for v in os.getenv("VELIA_VOICE_LAB_TESTER_IDS","").split(",") if v.strip().isdigit() and int(v)>0}
    owner=os.getenv("VELIA_VELVET_REFERENCE_OWNER","").strip()
    if not owner and len(ids)==1:owner=next(iter(ids))
    if owner not in ids:return None
    connection=get_connection()
    cursor=connection.cursor()
    try:
        cursor.execute("CREATE TABLE IF NOT EXISTS velia_published_voice (name TEXT PRIMARY KEY, record TEXT NOT NULL)")
        cursor.execute("SELECT record FROM velia_published_voice WHERE name=%s",("VELIA VELVET",))
        row=cursor.fetchone()
        if row is None:
            cursor.execute("CREATE TABLE IF NOT EXISTS velia_voice_lab_signature (owner BIGINT PRIMARY KEY, record TEXT NOT NULL)")
            cursor.execute("SELECT record FROM velia_voice_lab_signature WHERE owner=%s",(int(owner),))
            source=cursor.fetchone()
            if not source:return None
            raw=cipher().decrypt(source[0].encode("ascii"))
            validate_reference(raw)
            if hashlib.sha256(raw).hexdigest()==SIGNATURE_SHA256:return None
            cursor.execute("INSERT INTO velia_published_voice(name,record) VALUES(%s,%s) ON CONFLICT(name) DO NOTHING",("VELIA VELVET",source[0]))
            cursor.execute("SELECT record FROM velia_published_voice WHERE name=%s",("VELIA VELVET",))
            row=cursor.fetchone()
        raw=cipher().decrypt(row[0].encode("ascii"))
        validate_reference(raw)
        if hashlib.sha256(raw).hexdigest()==SIGNATURE_SHA256:return None
        connection.commit()
        return raw
    except Exception:
        connection.rollback()
        logging.getLogger(__name__).warning("VELIA_PUBLISHED_VOICE_UNAVAILABLE")
        return None
    finally:
        cursor.close()
        connection.close()


def live_reference(user):
    if not velvet_only():return reference_database(user)
    raw=published_velvet()
    if raw is None:published_velvet.cache_clear()
    return raw


def profile(data):
    if not isinstance(data, dict):
        raise ValueError("invalid_profile")
    result = {}
    for key, limit in (("name", 80), ("description", 600), ("text", 400)):
        value = data.get(key)
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
            raise ValueError("invalid_" + key)
        result[key] = value.strip()
    for key, default, low, high, kind in (
        ("seed", 42, 0, 2147483647, int), ("cfg_value", 2.0, 0.5, 4.0, float),
        ("inference_timesteps", 10, 4, 20, int), ("temperature", 1.0, 0.1, 1.5, float)):
        value = data.get(key, default)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high or (kind is int and not isinstance(value, int)):
            raise ValueError("invalid_" + key)
        result[key] = kind(value)
    if "controls" in data:
        result["controls"]=validated_controls(data["controls"])
    return result

CONTROL_LIMITS={"identity.gender":(-2,2),"identity.age":(-2,2),"pitch.pitch":(-2,2),"pitch.pitch_range":(-2,2),"texture.soft":(0,4)}
def validated_controls(value):
    if not isinstance(value,dict) or len(value)>len(CONTROL_LIMITS):raise ValueError("invalid_controls")
    for key,v in value.items():
        if key not in CONTROL_LIMITS or type(v) not in (int,float) or not math.isfinite(v) or not CONTROL_LIMITS[key][0]<=v<=CONTROL_LIMITS[key][1]:raise ValueError("invalid_controls")
    return value

LOCAL_V15_LANGUAGES=set("en_us en_gb fr_fr de es it pt_br ja cmn ko ar bn bg cs da nl fi ka el gu he hi hu id kn ms ml mr no or pl pa ro ru sk sv tl ta te th tr uk ur vi".split())

def endpoint(*, design=False, local_v15=False):
    # All signature and studio modes use one native ZONOS3 service.
    raw = os.getenv("VELIA_LOCAL_V15_TTS_URL", "").strip()
    url = urlsplit(raw)
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or url.query or url.fragment:
        return ""
    return raw.rstrip("/") + "/v1/audio/speech"

def payload(p, reference=None, *, capabilities=None):
    if reference is None:raise ValueError("reference_required")
    result={"model":"zonos3","input":p["text"],"seed":p["seed"],"response_format":"wav"}
    if p.get("language"):result["language"]=p["language"]
    if p.get("language_hint"):result["language_hint"]=p["language_hint"]
    if p.get("controls"):result["controls"]=p["controls"]
    if p.get("quality") is True:result["quality"]=True
    if (capabilities or {}).get("bundled_reference_sha256")==SIGNATURE_SHA256 and hashlib.sha256(reference).hexdigest()==SIGNATURE_SHA256:
        result["reference_sha256"]=SIGNATURE_SHA256
    else:
        result["reference_audio"]=base64.b64encode(reference).decode("ascii")
    return result

async def wait_for_pcm(job, offset, minimum, *, timeout=None):
    """Wait for enough bytes or the terminal state without periodic polling."""
    changed = job["pcm_changed"]
    async with asyncio.timeout(timeout):
        while job["state"] == "running" and len(job["pcm"])-offset < minimum:
            # Producer and consumers share the event loop. There is no await
            # between checking the current buffer and clearing the prior signal.
            changed.clear()
            await changed.wait()


async def wait_for_engine(session, url, headers, *, wait=asyncio.sleep, clock=time.monotonic, capabilities=None):
    # Safe, read-only readiness requests wake sleeping private workers.
    # Never retry a synthesis that might already be running.
    health = url.rsplit("/v1/audio/speech", 1)[0] + "/health"
    deadline = clock() + 120
    for attempt in range(60):
        remaining = deadline - clock()
        if remaining <= 0:
            break
        try:
            async with session.get(health, headers=headers, allow_redirects=False,
                                   timeout=ClientTimeout(total=min(5, remaining))) as response:
                if response.status == 200:
                    if capabilities is not None:
                        capabilities.clear()
                        try:
                            raw=await response.content.read(4097)
                            if len(raw)<=4096:
                                info=json.loads(raw)
                                if isinstance(info,dict):
                                    if info.get("bundled_reference_sha256")==SIGNATURE_SHA256:
                                        capabilities["bundled_reference_sha256"]=SIGNATURE_SHA256
                                    if info.get("engine")=="zonos3-mini" and info.get("language_tags") is True:
                                        capabilities["local_v15_ready"]=True
                                        capabilities["voice_design_ready"]=info.get("voice_design_ready") is True
                                        capabilities["reference_prepare"]=info.get("reference_prepare") is True
                        except (ValueError,TypeError,ClientConnectionError,asyncio.TimeoutError):
                            pass
                    return True
        except (ClientConnectionError, asyncio.TimeoutError):
            pass
        remaining = deadline - clock()
        if remaining <= 0:
            break
        await wait(min(2, remaining))
    return False

def validate_reference(data):
    if not data or len(data) > MAX_WAV:
        raise ValueError("invalid_reference")
    try:
        with wave.open(io.BytesIO(data), "rb") as wav:
            rate, frames = wav.getframerate(), wav.getnframes()
            if (wav.getnchannels() not in (1, 2) or wav.getsampwidth() != 2
                    or not 8000 <= rate <= 48000 or not 1 <= frames/rate <= 20
                    or len(wav.readframes(frames)) != frames*wav.getnchannels()*2):
                raise ValueError("invalid_reference")
            return round(frames/rate, 3)
    except (wave.Error, EOFError, ZeroDivisionError) as exc:
        raise ValueError("invalid_reference") from exc

SIGNATURE_SHA256 = "b6133f3616fcc685892f96101880302dc07e23d0e5464cf5aa83a2f0c7d6cf5b"

def bundled_signature():
    # Only the explicitly approved synthetic brand reference, not user uploads.
    path = Path(__file__).resolve().parent / "voice_lab_assets" / "velia-preview.wav"
    if not path.is_file() or path.stat().st_size > MAX_WAV:
        return None
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SIGNATURE_SHA256:
        logging.getLogger(__name__).warning("VOICE_LAB_BUNDLED_SIGNATURE_HASH_MISMATCH")
        return None
    validate_reference(raw)
    return raw

def reference_database(user, data=None):
    # Private account uploads override the approved bundled brand reference.
    connection = get_connection()
    cursor = connection.cursor()
    try:
        cursor.execute("CREATE TABLE IF NOT EXISTS velia_voice_lab_signature (owner BIGINT PRIMARY KEY, record TEXT NOT NULL)")
        if data is not None:
            validate_reference(data)
            cursor.execute("INSERT INTO velia_voice_lab_signature(owner,record) VALUES(%s,%s) ON CONFLICT(owner) DO UPDATE SET record=EXCLUDED.record",
                           (user,cipher().encrypt(data).decode("ascii")))
            result = data
        else:
            cursor.execute("SELECT record FROM velia_voice_lab_signature WHERE owner=%s",(user,))
            row = cursor.fetchone()
            result = cipher().decrypt(row[0].encode("ascii")) if row else bundled_signature()
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()

def database(user, method, data=None, ident=None):
    connection = get_connection()
    cursor = connection.cursor()
    try:
        cursor.execute("SELECT pg_advisory_xact_lock(913174210)")
        cursor.execute("CREATE TABLE IF NOT EXISTS velia_voice_lab_profiles (owner BIGINT NOT NULL, id TEXT NOT NULL, record TEXT NOT NULL, PRIMARY KEY(owner,id))")
        if method == "GET":
            cursor.execute("SELECT id,record FROM velia_voice_lab_profiles WHERE owner=%s ORDER BY id", (user,))
            result = [{"id": row[0], **json.loads(cipher().decrypt(row[1].encode()))} for row in cursor.fetchall()]
        elif method == "POST":
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", (user,))
            cursor.execute("SELECT count(*) FROM velia_voice_lab_profiles WHERE owner=%s", (user,))
            if cursor.fetchone()[0] >= 30:
                raise ValueError("profile_limit")
            ident = uuid.uuid4().hex
            cursor.execute("INSERT INTO velia_voice_lab_profiles(owner,id,record) VALUES(%s,%s,%s)", (user, ident, cipher().encrypt(json.dumps(data, ensure_ascii=False).encode()).decode()))
            result = {"id": ident, **data}
        else:
            cursor.execute("DELETE FROM velia_voice_lab_profiles WHERE owner=%s AND id=%s", (user, ident))
            result = {"deleted": bool(cursor.rowcount)}
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()

# A successful private-engine health probe is reusable for a short period.
# It contains capabilities only, never audio, prompt, or account information.
class VoiceEngineReadiness:
    def __init__(self, *, ttl=15, clock=time.monotonic, probe=wait_for_engine):
        self.ttl, self.clock, self.probe = ttl, clock, probe
        self.entry = None

    def invalidate(self, url, headers):
        if self.entry is not None and self.entry[0] == (url, headers.get("Authorization")):
            self.entry = None

    async def check(self, session, url, headers, *, reuse=False, remember=False):
        key = (url, headers.get("Authorization"))
        entry = self.entry
        start = self.clock()
        if reuse and entry is not None and entry[0] == key and 0 <= start-entry[1] < self.ttl:
            return True, entry[2].copy(), "warm"
        capabilities = {}
        ready = await self.probe(session, url, headers, capabilities=capabilities)
        if remember or reuse:
            if ready and capabilities.get("local_v15_ready"):
                self.entry = (key, self.clock(), capabilities.copy())
            else:
                self.invalidate(url, headers)
        return ready, capabilities, "probe"


def setup_voice_lab_routes(app, *, session_for, same_origin, origin=None,
                           readiness_clock=time.monotonic):
    generation = asyncio.Semaphore(1)
    storage = asyncio.Semaphore(4)
    last = {}
    warm_task = None
    last_warm = -1000.0
    flash_warm_task = None
    last_flash_warm = -1000.0
    live_requests = {}
    jobs = {}
    tasks = set()
    engine_client = None
    readiness = VoiceEngineReadiness(clock=readiness_clock)

    def engine_session():
        nonlocal engine_client
        if engine_client is None or engine_client.closed:
            engine_client=ClientSession(timeout=ClientTimeout(total=240),trust_env=False)
        return engine_client

    def prune_jobs():
        now = time.monotonic()
        for ident, job in list(jobs.items()):
            if job['state'] != 'running' and now-job['finished'] > 900:
                jobs.pop(ident, None)
        while len(jobs) >= 8:
            finished = next((k for k,v in jobs.items() if v['state'] != 'running'), None)
            if finished is None:
                break
            jobs.pop(finished, None)

    async def cleanup(_app):
        for task in list(tasks):
            task.cancel()
        await asyncio.gather(*list(tasks), return_exceptions=True)
        if engine_client is not None:
            await engine_client.close()

    app.on_cleanup.append(cleanup)

    def reply(value, status=200):
        return web.json_response(value, status=status, headers={"Cache-Control":"no-store"})

    async def warm_engine(url,user):
        token = os.getenv("VELIA_LOCAL_V15_INTERNAL_TOKEN","")
        headers = {"Authorization":"Bearer "+token} if token else {}
        try:
            session=engine_session()
            ready,capabilities,_=await readiness.check(session,url,headers,remember=True)
            if ready and capabilities.get("reference_prepare"):
                reference=await asyncio.to_thread(live_reference,user)
                if reference is not None:
                    fields=payload({"text":"warm","seed":42},reference,capabilities=capabilities)
                    fields={k:v for k,v in fields.items() if k in {"reference_audio","reference_sha256"}}
                    async with session.post(url.rsplit("/speech",1)[0]+"/prepare",json=fields,headers=headers,allow_redirects=False,timeout=ClientTimeout(total=12)) as response:
                        ready=response.status==200
                        if response.status>=500:readiness.invalidate(url,headers)
            logging.getLogger(__name__).info("VOICE_LAB_WARM_READY=%s", ready)
            return ready
        except (ClientConnectionError, asyncio.TimeoutError):
            readiness.invalidate(url,headers)
            return False

    async def warm_flash_engine(url):
        # Only the already configured private Flash endpoint; no prompt or model tokens.
        key=os.getenv("VELIA_DESKTOP_FLASH_API_KEY","").strip()
        headers={"Authorization":"Bearer "+key} if key else {}
        started=time.monotonic()
        try:
            async with ClientSession(timeout=ClientTimeout(total=5),trust_env=False) as session:
                for _ in range(12):
                    try:
                        async with session.get(url+"/health",headers=headers,allow_redirects=False) as response:
                            if response.status==200:
                                logging.getLogger(__name__).info("VOICE_FLASH_WARM_READY_MS=%d",round((time.monotonic()-started)*1000))
                                return
                            if response.status in (401,403,404):
                                break
                    except (ClientConnectionError,asyncio.TimeoutError):
                        pass
                    await asyncio.sleep(2)
        except (ClientConnectionError,asyncio.TimeoutError):
            pass
        logging.getLogger(__name__).info("VOICE_FLASH_WARM_UNAVAILABLE")

    async def engine_capabilities(session,url,headers,job):
        start=time.monotonic()
        live=bool(job and job.get("live"))
        ready,capabilities,source=await readiness.check(session,url,headers,reuse=live)
        if live:
            job["ready_ms"]=round((time.monotonic()-start)*1000)
            job["ready_source"]=source
            logging.getLogger(__name__).info("VOICE_SIGNATURE_READINESS source=%s check_ms=%d ready=%s",source,job["ready_ms"],ready and bool(capabilities.get("local_v15_ready")))
        return ready,capabilities

    def record_first_delivery(job, transport):
        if not job.get("live") or job.get("first_delivery_logged") or "first_pcm_at" not in job:
            return
        job["first_delivery_logged"]=True
        logging.getLogger(__name__).info(
            "VOICE_SIGNATURE_DELIVERY transport=%s readiness=%s check_ms=%d upstream_first_pcm_ms=%d gateway_delivery_ms=%d",
            transport,job["ready_source"],job["ready_ms"],job["upstream_first_pcm_ms"],
            round((time.monotonic()-job["first_pcm_at"])*1000))

    async def synthesize(p, url, reference=None, *, job=None):
        start = time.monotonic()
        token = os.getenv("VELIA_LOCAL_V15_INTERNAL_TOKEN","")
        headers = {"Authorization":"Bearer "+token} if token else {}
        session=engine_session()
        ready,capabilities=await engine_capabilities(session,url,headers,job)
        if not ready:
            logging.getLogger(__name__).warning("VOICE_LAB_ENGINE_NOT_READY")
            return reply({"ok":False,"error":"engine_not_ready"},503)
        if not capabilities.get("local_v15_ready"):
            return reply({"ok":False,"error":"local_v15_unavailable"},503)
        if p.get("voice_design") and not capabilities.get("voice_design_ready"):
            logging.getLogger(__name__).warning("VOICE_DESIGN_ENGINE_VERSION_NOT_READY")
            return reply({"ok":False,"error":"voice_design_deploying"},503)
        timeout=ClientTimeout(total=600) if p.get("voice_design") or p.get("local_v15") else ClientTimeout(total=240)
        async with session.post(url,json=payload(p,reference,capabilities=capabilities),headers=headers,allow_redirects=False,timeout=timeout) as response:
            if response.status != 200:
                readiness.invalidate(url,headers)
                if p.get("local_v15"):
                    return reply({"ok":False,"error":"generation_busy" if response.status==429 else "local_v15_generation_failed"},502)
                if p.get("nano_quality") is not None:
                    return reply({"ok":False,"error":"generation_busy" if response.status==429 else "nano_quality_failed"},502)
                if p.get("voice_design"):
                    logging.getLogger(__name__).warning("VOICE_DESIGN_UPSTREAM_STATUS=%d",response.status)
                    if response.status==429:return reply({"ok":False,"error":"generation_busy"},429)
                return reply({"ok":False,"error":"design_generation_failed" if p.get("voice_design") else "engine_error"},502)
            chunks = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                chunks.extend(chunk)
                if len(chunks)>MAX_WAV:
                    return reply({"ok":False,"error":"audio_too_large"},502)
        with wave.open(io.BytesIO(chunks),"rb") as wav:
            duration = wav.getnframes()/wav.getframerate()
        if duration <= 0:
            raise ValueError("invalid_audio")
        return web.Response(body=bytes(chunks),content_type="audio/wav",headers={
            "Cache-Control":"no-store","X-Generation-Ms":str(round((time.monotonic()-start)*1000)),
            "X-Audio-Seconds":str(round(duration,3))})

    async def synthesize_pcm(job, p, url, reference):
        start = time.monotonic()
        token = os.getenv("VELIA_LOCAL_V15_INTERNAL_TOKEN","")
        headers = {"Authorization":"Bearer "+token} if token else {}
        session=engine_session()
        ready,capabilities=await engine_capabilities(session,url,headers,job)
        if not ready or not capabilities.get("local_v15_ready"):
            raise RuntimeError("engine_not_ready")
        upstream_started=time.monotonic()
        async with session.post(url+"/stream",json=payload(p,reference,capabilities=capabilities),headers=headers,allow_redirects=False) as response:
            if response.status in (404,405):
                # Only a missing endpoint can retry as WAV; no duplicate
                # synthesis after a partial stream or another upstream error.
                readiness.invalidate(url,headers)
                fallback=await synthesize(p,url,reference,job=job)
                if fallback.status!=200:
                    raise RuntimeError("engine_error")
                with wave.open(io.BytesIO(fallback.body),"rb") as wav:
                    if (wav.getnchannels(),wav.getsampwidth(),wav.getframerate())!=(1,2,48000):
                        raise RuntimeError("invalid_engine_audio")
                    job["pcm"].extend(wav.readframes(wav.getnframes()))
                if not job["pcm"] or len(job["pcm"])>MAX_WAV-44:
                    raise RuntimeError("invalid_engine_audio")
                job["headers"]={k:fallback.headers[k] for k in ("X-Generation-Ms","X-Audio-Seconds")}
                job["state"]="done"
                return
            if response.status != 200:
                raise RuntimeError("engine_error")
            header = await response.content.readexactly(44)
            riff, _, kind, fmt, size, encoding, channels, rate, byte_rate, align, bits, data, _ = struct.unpack("<4sI4s4sIHHIIHH4sI",header)
            if (riff,kind,fmt,size,encoding,channels,rate,byte_rate,align,bits,data) != (b"RIFF",b"WAVE",b"fmt ",16,1,1,48000,96000,2,16,b"data"):
                raise RuntimeError("invalid_engine_audio")
            async for chunk in response.content.iter_chunked(32768):
                if len(job["pcm"])+len(chunk)>MAX_WAV-44:
                    raise RuntimeError("audio_too_large")
                if chunk and not job["pcm"]:
                    job["first_pcm_at"]=time.monotonic()
                    job["upstream_first_pcm_ms"]=round((job["first_pcm_at"]-upstream_started)*1000)
                    logging.getLogger(__name__).info("VOICE_SIGNATURE_FIRST_PCM_MS=%d",round((job["first_pcm_at"]-start)*1000))
                job["pcm"].extend(chunk)
                if chunk:
                    job["pcm_changed"].set()
        if not job["pcm"] or len(job["pcm"])%2:
            raise RuntimeError("invalid_engine_audio")
        job["headers"]={"X-Generation-Ms":str(round((time.monotonic()-start)*1000)),
                        "X-Audio-Seconds":str(round(len(job["pcm"])/96000,3))}
        logging.getLogger(__name__).info("VOICE_SIGNATURE_STREAM_DONE_MS=%s",job["headers"]["X-Generation-Ms"])
        job["state"]="done"

    async def complete_job(job, p, url, reference=None):
        try:
            if job.get("stream"):
                await synthesize_pcm(job,p,url,reference)
                return
            response = await synthesize(p, url, reference, job=job)
            if response.status == 200 and response.content_type == "audio/wav":
                logging.getLogger(__name__).info("VOICE_SIGNATURE_BUFFERED_MS=%s audio_seconds=%s",response.headers["X-Generation-Ms"],response.headers["X-Audio-Seconds"])
                job.update(state="done", audio=response.body, headers={
                    k: response.headers[k] for k in ("X-Generation-Ms", "X-Audio-Seconds")
                })
            else:
                job.update(state="error", error=json.loads(response.body).get("error", "engine_error"))
        except asyncio.CancelledError:
            job.update(state="error",error="cancelled")
            raise
        except RuntimeError as exc:
            code=str(exc)
            job.update(state="error",error=code if code in {"engine_not_ready","engine_error","invalid_engine_audio","audio_too_large"} else "voice_lab_unavailable")
        except asyncio.TimeoutError:
            job.update(state="error", error="engine_timeout")
        except ClientConnectionError:
            job.update(state="error", error="engine_connection_failed")
        except (wave.Error, EOFError):
            job.update(state="error", error="invalid_engine_audio")
        except Exception as exc:
            logging.getLogger(__name__).warning("VOICE_LAB_JOB_FAILURE type=%s", type(exc).__name__)
            job.update(state="error", error="voice_lab_unavailable")
        finally:
            if job.get("stream"):
                job["pcm_changed"].set()
            if job["state"]=="error" and job.get("error") not in {"cancelled","generation_busy"}:
                token=os.getenv("VELIA_LOCAL_V15_INTERNAL_TOKEN","")
                readiness.invalidate(url,{"Authorization":"Bearer "+token} if token else {})
            job["finished"] = time.monotonic()

    async def auth(request):
        session = await session_for(request)
        return int(session.user_id) if session else 0

    async def page(request):
        try:
            user = await auth(request)
        except AuthenticationUnavailable:
            raise web.HTTPServiceUnavailable()
        if not allowed(user):
            raise web.HTTPNotFound()
        path = Path(__file__).resolve().parent / "voice_lab_assets" / "voice_lab.html"
        return web.FileResponse(path, headers={"Cache-Control":"no-store", "Content-Security-Policy":"default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; media-src blob:; base-uri 'none'; frame-ancestors 'none'"})

    async def script(request):
        try:
            user = await auth(request)
        except AuthenticationUnavailable:
            raise web.HTTPServiceUnavailable()
        if not allowed(user):
            raise web.HTTPNotFound()
        return web.FileResponse(Path(__file__).resolve().parent / "voice_lab_assets" / "voice_lab.js", headers={"Cache-Control":"no-store"})

    async def api(request):
        nonlocal warm_task, last_warm, flash_warm_task, last_flash_warm
        try:
            user = await auth(request)
        except AuthenticationUnavailable:
            return reply({"ok":False,"error":"authentication_unavailable"},503)
        action = request.match_info["action"]
        tester=allowed(user)
        live_api=action in {"warm","warm-flash","preview","job","audio","pcm","cancel-stream"}
        if not tester and not (live_api and live_allowed(user)):
            return reply({"ok":False,"error":"not_available"}, 404)
        if request.method != "GET" and not same_origin(request):
            return reply({"ok":False,"error":"origin_not_allowed"},403)
        action = request.match_info["action"]
        try:
            if action == "warm-flash" and request.method == "POST":
                url=flash_endpoint()
                if not url or not flash_enabled():
                    return reply({"ok":True,"state":"not_configured"})
                now=time.monotonic()
                if (flash_warm_task is None or flash_warm_task.done()) and now-last_flash_warm>=30:
                    last_flash_warm=now
                    flash_warm_task=asyncio.create_task(warm_flash_engine(url))
                    tasks.add(flash_warm_task)
                    flash_warm_task.add_done_callback(tasks.discard)
                return reply({"ok":True,"state":"warming"},202)
            if action == "warm" and request.method == "POST":
                url = endpoint()
                if not url:
                    return reply({"ok":False,"error":"engine_not_configured"},503)
                # Wake only on explicit voice-mode entry, no idle heartbeat.
                now = time.monotonic()
                if any(job["state"] == "running" for job in jobs.values()):
                    return reply({"ok":True,"state":"busy"},202)
                if (warm_task is None or warm_task.done()) and now-last_warm >= 30:
                    last_warm = now
                    warm_task = asyncio.create_task(warm_engine(url,user))
                    tasks.add(warm_task)
                    warm_task.add_done_callback(tasks.discard)
                return reply({"ok":True,"state":"warming"},202)
            if action == "status" and request.method == "GET":
                return reply({"ok":True,"engine":"zonos3-mini","engine_configured":bool(endpoint() and os.getenv("VELIA_LOCAL_V15_INTERNAL_TOKEN")),"design_configured":bool(endpoint() and os.getenv("VELIA_LOCAL_V15_INTERNAL_TOKEN")),"local_v15_configured":bool(endpoint(local_v15=True) and os.getenv("VELIA_LOCAL_V15_INTERNAL_TOKEN")),"original_available":bundled_signature() is not None,"storage_configured":bool(os.getenv("VELIA_WEB_GUEST_DATABASE_URL") and os.getenv("VELIA_WEB_SESSION_KEY"))})
            if action == "signature" and request.method in ("GET","POST"):
                if storage.locked():
                    return reply({"ok":False,"error":"busy"},429)
                async with storage:
                    if request.method == "POST":
                        if request.content_length is None or not 0 < request.content_length <= MAX_WAV:
                            return reply({"ok":False,"error":"invalid_reference"},413)
                        raw = await request.content.readexactly(request.content_length)
                        duration = validate_reference(raw)
                        await asyncio.to_thread(reference_database,user,raw)
                        return reply({"ok":True,"saved":True,"duration":duration})
                    ref = await asyncio.to_thread(reference_database,user)
                    if ref is None:
                        return reply({"ok":True,"saved":False})
                    return reply({"ok":True,"saved":True,"duration":validate_reference(ref),"source":"original" if hashlib.sha256(ref).hexdigest()==SIGNATURE_SHA256 else "custom"})
            if action == "restore-original" and request.method == "POST":
                if storage.locked():
                    return reply({"ok":False,"error":"busy"},429)
                ref=bundled_signature()
                if ref is None:
                    return reply({"ok":False,"error":"reference_missing"},404)
                async with storage:
                    await asyncio.to_thread(reference_database,user,ref)
                return reply({"ok":True,"saved":True,"duration":validate_reference(ref)})
            if action == "signature-audio" and request.method == "GET":
                if storage.locked():
                    return reply({"ok":False,"error":"busy"},429)
                async with storage:
                    ref = await asyncio.to_thread(reference_database,user)
                if ref is None:
                    return reply({"ok":False,"error":"reference_missing"},404)
                return web.Response(body=ref,content_type="audio/wav",headers={"Cache-Control":"no-store"})
            if action == "cancel-stream" and request.method == "POST":
                job = jobs.get(request.query.get("id",""))
                if not job or job["owner"] != user or not job.get("stream") or (not tester and not job.get("live")):
                    return reply({"ok":False,"error":"job_not_found"},404)
                if job["state"] == "running":
                    job["task"].cancel()
                    job.update(state="error",error="cancelled",finished=time.monotonic())
                return reply({"ok":True})
            if action in ("job","audio","pcm") and request.method == "GET":
                ident = request.query.get("id","")
                job = jobs.get(ident)
                if not job or job["owner"] != user or (not tester and not job.get("live")) or (job["state"] != "running" and time.monotonic()-job["finished"] > 900):
                    return reply({"ok":False,"error":"job_not_found"},404)
                if action == "pcm":
                    if not job.get("stream"):
                        return reply({"ok":False,"error":"not_streaming"},409)
                    if job["state"] == "error":
                        return reply({"ok":False,"error":job["error"]},502)
                    raw_offset=request.query.get("offset","0")
                    if not raw_offset.isdigit() or len(raw_offset)>8:
                        raise ValueError("invalid_offset")
                    offset=int(raw_offset)
                    available=len(job["pcm"])//2*2
                    if offset%2 or offset>available:
                        raise ValueError("invalid_offset")
                    try:
                        await wait_for_pcm(job, offset, 24000, timeout=1)
                    except TimeoutError:
                        pass
                    if job["state"]=="error":
                        return reply({"ok":False,"error":job["error"]},502)
                    end=min(len(job["pcm"])//2*2,offset+96000)
                    final=job["state"]=="done" and end==len(job["pcm"])
                    if end>offset:record_first_delivery(job,"http")
                    return web.Response(body=bytes(job["pcm"][offset:end]),content_type="application/octet-stream",
                        headers={"Cache-Control":"no-store","X-PCM-Next":str(end),"X-PCM-Final":"1" if final else "0","X-PCM-Sample-Rate":"48000"})
                if action == "job":
                    # Optional bounded long poll avoids a fixed two-second delay
                    # between the worker finishing and the browser finding out.
                    if request.query.get("wait")=="1" and job["state"]=="running":
                        await asyncio.wait({job["task"]},timeout=8)
                    return reply({"ok":True,"state":job["state"],"kind":job.get("kind","moss"),"nano_mode":job.get("nano_mode","fast"),**({"error":job["error"]} if job["state"]=="error" else {})})
                if job["state"] != "done":
                    return reply({"ok":False,"error":"audio_not_ready"},409)
                if job.get("stream"):
                    out=io.BytesIO()
                    with wave.open(out,"wb") as wav:
                        wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(48000)
                        wav.writeframes(job["pcm"])
                    audio=out.getvalue()
                else:
                    audio=job["audio"]
                return web.Response(body=audio,content_type="audio/wav",headers={"Cache-Control":"no-store",**job["headers"]})
            if action == "profiles" and request.method == "GET":
                if storage.locked():
                    return reply({"ok":False,"error":"busy"},429)
                async with storage:
                    return reply({"ok":True,"profiles":await asyncio.to_thread(database,user,"GET")})
            if request.method != "POST" or action not in ("profiles","delete","preview"):
                return reply({"ok":False,"error":"not_found"},404)
            raw = await request.content.readexactly(request.content_length) if request.content_length is not None and 0 < request.content_length <= 8192 else None
            if raw is None:
                return reply({"ok":False,"error":"invalid_length"},413)
            data = json.loads(raw)
            if not tester and (action!="preview" or not isinstance(data,dict) or data.get("live_voice") is not True or data.get("use_signature") is not True):
                return reply({"ok":False,"error":"not_available"},404)
            if action == "delete":
                ident = data.get("id","") if isinstance(data,dict) else ""
                if not isinstance(ident,str) or len(ident)!=32 or any(c not in "0123456789abcdef" for c in ident):
                    raise ValueError("invalid_id")
                if storage.locked():
                    return reply({"ok":False,"error":"busy"},429)
                async with storage:
                    return reply({"ok":True,**await asyncio.to_thread(database,user,"DELETE",None,ident)})
            p = profile(data)
            if action == "profiles":
                if storage.locked():
                    return reply({"ok":False,"error":"busy"},429)
                async with storage:
                    return reply({"ok":True,"profile":await asyncio.to_thread(database,user,"POST",p)})
            candidate_id = data.get("candidate_id")
            if candidate_id is not None and (not isinstance(candidate_id,str) or len(candidate_id)!=32 or data.get("use_signature") is True or data.get("live_voice") is True):
                raise ValueError("invalid_candidate")
            design = data.get("use_signature") is not True and candidate_id is None
            if design and (data.get("live_voice") is True or data.get("stream_pcm") is True):
                raise ValueError("invalid_design_mode")
            lang=data.get("language","auto")
            if not isinstance(lang,str) or (lang!="auto" and lang not in LOCAL_V15_LANGUAGES):
                raise ValueError("invalid_language")
            p["language"]=lang
            hint=data.get("language_hint")
            if isinstance(hint,str) and hint in LOCAL_V15_LANGUAGES:p["language_hint"]=hint
            quality=data.get("quality") is True or data.get("live_voice") is True
            p["quality"]=quality
            p["voice_design"]=design
            p["local_v15"]=True
            # Live playback must preserve the saved reference, not apply designer sliders.
            if data.get("live_voice") is True:p.pop("controls",None)
            kind = "design" if design else "local_v15"
            url = endpoint()
            if not url or not os.getenv("VELIA_LOCAL_V15_INTERNAL_TOKEN"):
                return reply({"ok":False,"error":"local_v15_unavailable"},503)
            streaming = data.get("stream_pcm") is True and data.get("use_signature") is True
            live = data.get("live_voice") is True and data.get("use_signature") is True
            if live:
                context_state=data.get("context_state")
                if not isinstance(context_state,str) or context_state not in {"running","suspended","interrupted","closed","unavailable"}:
                    context_state="unknown"
                logging.getLogger(__name__).info("VOICE_SIGNATURE_MODE pcm=%s context=%s worklet=%s",streaming,context_state,data.get("worklet_ready") is True)
            if generation.locked():
                return reply({"ok":False,"error":"generation_busy"},429)
            async with generation:
                prune_jobs()
                reference = bundled_signature() if design else None
                if data.get("use_signature") is True:
                    reference = await asyncio.to_thread(live_reference if live else reference_database,user)
                    if reference is None:
                        return reply({"ok":False,"error":"reference_missing"},400)
                elif candidate_id is not None:
                    candidate=jobs.get(candidate_id)
                    if not candidate or candidate["owner"]!=user or candidate.get("kind")!="design" or candidate["state"]!="done" or time.monotonic()-candidate["finished"]>900:
                        return reply({"ok":False,"error":"candidate_not_found"},404)
                    reference=candidate["audio"]
                    validate_reference(reference)
                if reference is None:return reply({"ok":False,"error":"reference_missing"},400)
                reference_hash=hashlib.sha256(reference).hexdigest()
                # Diagnostic only: no voice bytes, digest, prompt or account identifier in logs.
                logging.getLogger(__name__).warning("VELIA_ZONOS_REFERENCE source=%s mode=%s quality=%s stream=%s", "original" if reference_hash==SIGNATURE_SHA256 else "custom", "live" if live else "studio", quality, streaming)
                fingerprint=hashlib.sha256(json.dumps([p,reference_hash,streaming,url],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
                # Exact, account-scoped cache only. Never reuse another user's
                # audio or old audio after the selected reference has changed.
                for ident, job in jobs.items():
                    if job["owner"]==user and job.get("fingerprint")==fingerprint:
                        if job["state"]=="running" or (live and job["state"]=="done"):
                            if job["state"]=="done":
                                logging.getLogger(__name__).info("VOICE_SIGNATURE_AUDIO_CACHE_HIT")
                            return reply({"ok":True,"id":ident,"state":job["state"],"stream_pcm":bool(job.get("stream"))},202)
                if any(job["state"]=="running" for job in jobs.values()):
                    return reply({"ok":False,"error":"generation_busy"},429)
                now=time.monotonic()
                if live:
                    for owner in list(live_requests):
                        live_requests[owner]=[ts for ts in live_requests[owner] if now-ts<60]
                        if not live_requests[owner]:
                            live_requests.pop(owner,None)
                    history=live_requests.setdefault(user,[])
                    if len(history)>=12:
                        return reply({"ok":False,"error":"generation_busy"},429)
                    history.append(now)
                elif now-last.get((user,kind),-1000)<(0 if streaming else 10):
                    return reply({"ok":False,"error":"generation_busy"},429)
                last[(user,kind)] = now
                ident = uuid.uuid4().hex
                # One running job globally; keep at most 8 completed WAVs in memory.
                job = {"owner": user, "created": time.monotonic(), "state": "running", "fingerprint": fingerprint,"stream":streaming,"live":live,"kind":kind,"nano_mode":"quality" if quality is not None else "fast"}
                if streaming:
                    job["pcm"]=bytearray()
                    job["pcm_changed"]=asyncio.Event()
                jobs[ident] = job
                task = asyncio.create_task(complete_job(job, p, url, reference))
                job["task"]=task
                tasks.add(task)
                task.add_done_callback(tasks.discard)
                return reply({"ok":True,"id":ident,"state":"running","stream_pcm":streaming},202)
        except (ValueError,TypeError,KeyError,asyncio.IncompleteReadError):
            return reply({"ok":False,"error":"invalid_request"},400)
        except (wave.Error, EOFError):
            return reply({"ok":False,"error":"invalid_engine_audio"},502)
        except asyncio.TimeoutError:
            logging.getLogger(__name__).warning("VOICE_LAB_ENGINE_TIMEOUT action=%s", action)
            return reply({"ok":False,"error":"engine_timeout"},504)
        except ClientConnectionError:
            logging.getLogger(__name__).warning("VOICE_LAB_ENGINE_CONNECTION action=%s", action)
            return reply({"ok":False,"error":"engine_connection_failed"},503)
        except Exception as exc:
            logging.getLogger(__name__).warning("VOICE_LAB_FAILURE action=%s type=%s", action, type(exc).__name__)
            return reply({"ok":False,"error":"voice_lab_unavailable"},503)

    sockets={}
    async def pcm_channel(request):
        if (not origin or request.headers.get("Origin")!=origin
                or request.headers.get("Sec-Fetch-Site","same-origin")!="same-origin"
                or "velia-signature-v1" not in request.headers.get("Sec-WebSocket-Protocol","").split(", ")):
            return reply({"ok":False,"error":"origin_not_allowed"},403)
        try:
            user=await auth(request)
        except AuthenticationUnavailable:
            return reply({"ok":False,"error":"authentication_unavailable"},503)
        if not live_allowed(user):return reply({"ok":False,"error":"not_available"},404)
        if sockets.get(user,0)>=2 or sum(sockets.values())>=8:
            return reply({"ok":False,"error":"busy"},429)
        sockets[user]=sockets.get(user,0)+1
        ws=web.WebSocketResponse(protocols=("velia-signature-v1",),heartbeat=15,max_msg_size=2048)
        try:
            await ws.prepare(request)
            async with asyncio.timeout(600):
                async for message in ws:
                    if message.type.name!="TEXT":break
                    try:
                        data=message.json()
                        if not isinstance(data,dict) or set(data)!={"id","offset"}:raise ValueError()
                        ident=data["id"];offset=data["offset"]
                        if not isinstance(ident,str) or len(ident)!=32 or type(offset)!=int or offset<0 or offset%2:raise ValueError()
                        if await auth(request)!=user or not live_allowed(user):break
                        job=jobs.get(ident)
                        if not job or job["owner"]!=user or not job.get("stream") or (not allowed(user) and not job.get("live")) or offset>len(job["pcm"]):raise ValueError()
                        await ws.send_json({"type":"start","id":ident})
                        async with asyncio.timeout(240):
                            while not ws.closed:
                                if job["state"]=="error":raise ValueError()
                                end=min(len(job["pcm"])//2*2,offset+96000)
                                if end>offset:
                                    await ws.send_bytes(bytes(job["pcm"][offset:end]))
                                    record_first_delivery(job,"ws")
                                    offset=end
                                if job["state"]=="done" and offset==len(job["pcm"]):
                                    await ws.send_json({"type":"end","id":ident,"offset":offset});break
                                try:
                                    await wait_for_pcm(job, offset, 2, timeout=1)
                                except TimeoutError:
                                    # Re-check socket teardown even if upstream is stalled.
                                    pass
                    except (ValueError,TypeError,KeyError,TimeoutError):
                        await ws.send_json({"type":"error"})
        except (TimeoutError,ConnectionResetError,OSError,AuthenticationUnavailable):
            pass
        finally:
            sockets[user]-=1
            if not sockets[user]:sockets.pop(user,None)
            await ws.close()
        return ws

    app.router.add_get("/web-api/v1/voice-lab/pcm-channel",pcm_channel)
    app.router.add_get("/voice-lab",page)
    app.router.add_get("/voice-lab/script.js",script)
    app.router.add_get("/web-api/v1/voice-lab/{action}",api)
    app.router.add_post("/web-api/v1/voice-lab/{action}",api)
