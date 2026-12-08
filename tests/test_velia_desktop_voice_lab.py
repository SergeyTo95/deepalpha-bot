import os
import asyncio
import unittest
from unittest.mock import patch
from desktop.voice_lab_routes import allowed, profile, payload, endpoint

class VoiceLabTest(unittest.TestCase):
    def test_access(self):
        with patch.dict(os.environ, {"VELIA_VOICE_LAB_TESTER_IDS": "100001,123,invalid"}, clear=True):
            self.assertTrue(allowed(100001))
            self.assertTrue(allowed(123))
            self.assertFalse(allowed(456))
            self.assertFalse(allowed(None))

    def test_profile_and_payload(self):
        p = profile({"name":"Velia","description":"Warm (natural) voice","text":"Привет","seed":42})
        q = payload(p)
        self.assertEqual(q["model"], "voxcpm2")
        self.assertEqual(q["seed"], 42)
        self.assertEqual(q["input"], "(Warm  natural  voice)Привет")
        self.assertEqual(q["inference_timesteps"], 10)

    def test_invalid_profile(self):
        for value in (True, -1, 3.5, 2147483648):
            with self.assertRaises(ValueError):
                profile({"name":"Velia","description":"Warm","text":"Hi","seed":value})

    def test_engine_configuration(self):
        with patch.dict(os.environ, {"VELIA_VOICE_LAB_TTS_URL":"http://voice.railway.internal:8080"}, clear=True):
            self.assertEqual(endpoint(), "http://voice.railway.internal:8080/v1/audio/speech")
        with patch.dict(os.environ, {"VELIA_VOICE_LAB_TTS_URL":"file:///tmp/voice"}, clear=True):
            self.assertEqual(endpoint(), "")


from types import SimpleNamespace
from aiohttp import web
from aiohttp.test_utils import AioHTTPTestCase
from desktop.voice_lab_routes import setup_voice_lab_routes, wait_for_engine

class VoiceLabRouteTest(AioHTTPTestCase):
    async def get_application(self):
        async def session_for(request):
            user_id = request.headers.get("X-Unit-Test-User")
            return SimpleNamespace(user_id=int(user_id)) if user_id else None
        app = web.Application()
        setup_voice_lab_routes(app, session_for=session_for,
                               same_origin=lambda request: request.headers.get("X-Unit-Test-Origin") == "1")
        return app

    async def test_default_denied(self):
        with patch.dict(os.environ, {}, clear=True):
            r = await self.client.request("GET", "/web-api/v1/voice-lab/status", headers={"X-Unit-Test-User":"100001"})
            self.assertEqual(r.status,404)

    async def test_access_and_no_engine(self):
        with patch.dict(os.environ, {"VELIA_VOICE_LAB_TESTER_IDS":"100001"}, clear=True):
            for headers in ({}, {"X-Unit-Test-User":"200002"}):
                r = await self.client.request("GET", "/voice-lab", headers=headers)
                self.assertEqual(r.status,404)
            headers={"X-Unit-Test-User":"100001"}
            r=await self.client.request("GET","/web-api/v1/voice-lab/status",headers=headers)
            self.assertEqual(r.status,200)
            self.assertFalse((await r.json())["engine_configured"])
            r=await self.client.request("POST","/web-api/v1/voice-lab/preview",json={},headers=headers)
            self.assertEqual(r.status,403)
            headers["X-Unit-Test-Origin"]="1"
            r=await self.client.request("POST","/web-api/v1/voice-lab/preview",json={"name":"A","description":"Warm","text":"Hi"},headers=headers)
            self.assertEqual(r.status,503)
            self.assertEqual((await r.json())["error"],"engine_not_configured")

if __name__ == "__main__":
    unittest.main()


class EngineWakeTest(unittest.IsolatedAsyncioTestCase):
    async def test_wake_before_synthesis(self):
        from aiohttp import ClientSession
        from aiohttp.test_utils import TestServer
        calls = []
        async def health(request):
            calls.append(request.path)
            return web.Response(status=200 if len(calls) == 3 else 503)
        async def no_wait(delay):
            pass
        app = web.Application()
        app.router.add_get("/health", health)
        async with TestServer(app) as server, ClientSession() as session:
            self.assertTrue(await wait_for_engine(session, str(server.make_url("/v1/audio/speech")), {}, wait=no_wait))
        self.assertEqual(calls, ["/health"] * 3)


class VoiceLabAsyncJobTest(VoiceLabRouteTest):
    async def test_async_preview_and_owner_scope(self):
        import io, wave
        from aiohttp.test_utils import TestServer
        audio = io.BytesIO()
        with wave.open(audio,"wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
            w.writeframes(b"\\x00\\x00"*160)
        data = audio.getvalue()
        started = asyncio.Event()
        release = asyncio.Event()
        async def health(request):
            return web.Response(status=200)
        async def speech(request):
            started.set()
            await release.wait()
            return web.Response(body=data,content_type="audio/wav")
        app=web.Application()
        app.router.add_get("/health",health)
        app.router.add_post("/v1/audio/speech",speech)
        async with TestServer(app) as worker:
            with patch.dict(os.environ,{"VELIA_VOICE_LAB_TESTER_IDS":"100001,200002","VELIA_VOICE_DESIGN_TTS_URL":str(worker.make_url("/")).rstrip("/")},clear=True):
                h={"X-Unit-Test-User":"100001","X-Unit-Test-Origin":"1"}
                body={"name":"A","description":"Warm","text":"Hi"}
                resp=await self.client.post("/web-api/v1/voice-lab/preview",json=body,headers=h)
                self.assertEqual(resp.status,202)
                ident=(await resp.json())["id"]
                await asyncio.wait_for(started.wait(),2)
                duplicate=await self.client.post("/web-api/v1/voice-lab/preview",json=body,headers=h)
                self.assertEqual((await duplicate.json())["id"],ident)
                different=await self.client.post("/web-api/v1/voice-lab/preview",json={**body,"text":"Different phrase"},headers=h)
                self.assertEqual(different.status,429)
                other=await self.client.get("/web-api/v1/voice-lab/job?id="+ident,headers={"X-Unit-Test-User":"200002"})
                self.assertEqual(other.status,404)
                release.set()
                for _ in range(50):
                    status=await self.client.get("/web-api/v1/voice-lab/job?id="+ident,headers=h)
                    if (await status.json())["state"]=="done": break
                    await asyncio.sleep(.02)
                result=await self.client.get("/web-api/v1/voice-lab/audio?id="+ident,headers=h)
                self.assertEqual(result.status,200)
                self.assertEqual(await result.read(),data)


class EngineSlowWakeTest(unittest.IsolatedAsyncioTestCase):
    async def test_waits_beyond_old_ten_attempt_limit(self):
        from aiohttp import ClientSession
        from aiohttp.test_utils import TestServer
        calls = []
        now = [0.0]
        async def health(request):
            calls.append(request.path)
            return web.Response(status=200 if len(calls) == 20 else 503)
        async def wait(delay):
            now[0] += delay
        app = web.Application()
        app.router.add_get("/health", health)
        async with TestServer(app) as server, ClientSession() as session:
            self.assertTrue(await wait_for_engine(session, str(server.make_url("/v1/audio/speech")), {}, wait=wait, clock=lambda:now[0]))
        self.assertEqual(len(calls),20)


class VoiceSignatureTest(unittest.TestCase):
    def test_reference_validation_and_clone_payload(self):
        import io, wave, base64
        from desktop.voice_lab_routes import validate_reference
        out=io.BytesIO()
        with wave.open(out,"wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
            w.writeframes(bytes(32000))
        sample=out.getvalue()
        self.assertEqual(validate_reference(sample),1)
        with self.assertRaises(ValueError):
            validate_reference(b"not a wav")
        p=profile({"name":"A","description":"Warm","text":"Ве́лия"})
        q=payload(p,sample)
        self.assertEqual(q["input"],"Ве́лия")
        self.assertEqual(base64.b64decode(q["reference_audio"]),sample)

class VoiceSignatureRouteTest(VoiceLabRouteTest):
    async def test_signature_upload_owner_scope(self):
        import io,wave
        buf=io.BytesIO()
        with wave.open(buf,"wb") as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(bytes(32000))
        sample=buf.getvalue()
        records={}
        def store(user,data=None):
            if data is not None: records[user]=data
            return records.get(user)
        with patch.dict(os.environ,{"VELIA_VOICE_LAB_TESTER_IDS":"100001,200002"},clear=True),patch("desktop.voice_lab_routes.reference_database",side_effect=store):
            h={"X-Unit-Test-User":"100001","X-Unit-Test-Origin":"1"}
            r=await self.client.post("/web-api/v1/voice-lab/signature",data=sample,headers=h)
            self.assertEqual(r.status,200)
            r=await self.client.get("/web-api/v1/voice-lab/signature-audio",headers=h)
            self.assertEqual(await r.read(),sample)
            r=await self.client.get("/web-api/v1/voice-lab/signature-audio",headers={"X-Unit-Test-User":"200002"})
            self.assertEqual(r.status,404)


class BundledSignatureTest(unittest.TestCase):
    def test_bundled_reference_rejects_unapproved_bytes(self):
        from desktop.voice_lab_routes import bundled_signature
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            base=Path(tmp)
            (base/"voice_lab_assets").mkdir()
            (base/"voice_lab_assets"/"velia-preview.wav").write_bytes(b"not approved")
            with patch("desktop.voice_lab_routes.__file__",str(base/"voice_lab_routes.py")):
                self.assertIsNone(bundled_signature())


class VoiceWarmRouteTest(VoiceLabRouteTest):
    async def test_warm_is_owner_only_and_does_not_synthesize(self):
        from aiohttp.test_utils import TestServer
        hit=asyncio.Event()
        async def health(request):
            hit.set()
            return web.Response(status=200)
        app=web.Application()
        app.router.add_get("/health",health)
        async with TestServer(app) as worker:
            with patch.dict(os.environ,{"VELIA_VOICE_LAB_TESTER_IDS":"100001","VELIA_VOICE_LAB_TTS_URL":str(worker.make_url("/")).rstrip("/")},clear=True):
                path="/web-api/v1/voice-lab/warm"
                h={"X-Unit-Test-User":"100001","X-Unit-Test-Origin":"1"}
                other=await self.client.post(path,json={},headers={"X-Unit-Test-User":"200002","X-Unit-Test-Origin":"1"})
                self.assertEqual(other.status,404)
                response=await self.client.post(path,json={},headers=h)
                self.assertEqual(response.status,202)
                await asyncio.wait_for(hit.wait(),2)


class VoicePCMStreamTest(VoiceLabRouteTest):
    async def test_pcm_delivered_before_worker_finishes_and_owner_scoped(self):
        import struct
        from aiohttp.test_utils import TestServer
        release=asyncio.Event()
        first=b"\x00\x00"*12000
        second=b"\x01\x00"*12000
        header=struct.pack("<4sI4s4sIHHIIHH4sI",b"RIFF",0x7fffffff,b"WAVE",b"fmt ",16,1,1,48000,96000,2,16,b"data",0x7fffffff)
        async def health(request):
            return web.Response(status=200)
        async def stream(request):
            self.assertTrue((await request.json()).get("reference_audio"))
            res=web.StreamResponse(headers={"Content-Type":"audio/wav"})
            await res.prepare(request)
            await res.write(header+first)
            await release.wait()
            await res.write(second)
            return res
        app=web.Application()
        app.router.add_get("/health",health)
        app.router.add_post("/v1/audio/speech/stream",stream)
        async with TestServer(app) as worker:
            with patch.dict(os.environ,{"VELIA_VOICE_LAB_TESTER_IDS":"100001,200002","VELIA_VOICE_LAB_TTS_URL":str(worker.make_url("/")).rstrip("/")},clear=True),patch("desktop.voice_lab_routes.reference_database",return_value=b"reference"):
                h={"X-Unit-Test-User":"100001","X-Unit-Test-Origin":"1"}
                resp=await self.client.post("/web-api/v1/voice-lab/preview",json={"name":"A","description":"Warm","text":"Hi","use_signature":True,"stream_pcm":True},headers=h)
                self.assertEqual(resp.status,202)
                job=await resp.json()
                self.assertTrue(job["stream_pcm"])
                url="/web-api/v1/voice-lab/pcm?id="+job["id"]
                try:
                    other=await self.client.get(url,headers={"X-Unit-Test-User":"200002"})
                    self.assertEqual(other.status,404)
                    one=await self.client.get(url+"&offset=0",headers=h)
                    self.assertEqual(await one.read(),first)
                    self.assertEqual(one.headers["X-PCM-Final"],"0")
                    self.assertFalse(release.is_set())
                    self.assertEqual(one.headers["X-PCM-Next"],str(len(first)))
                finally:
                    release.set()
                remaining=bytearray()
                offset=len(first)
                for _ in range(10):
                    two=await self.client.get(url+"&offset="+str(offset),headers=h)
                    self.assertEqual(two.status,200)
                    part=await two.read();remaining.extend(part);offset+=len(part)
                    if two.headers["X-PCM-Final"]=="1":break
                self.assertEqual(bytes(remaining),second)
                self.assertEqual(two.headers["X-PCM-Final"],"1")


class VoiceLiveCacheTest(VoiceLabRouteTest):
    async def test_exact_cache_scoped_to_owner_and_reference(self):
        import io,wave
        from aiohttp.test_utils import TestServer
        audio=io.BytesIO()
        with wave.open(audio,"wb") as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(bytes(32000))
        calls=[]
        async def health(request):
            return web.Response(status=200)
        async def speech(request):
            calls.append(await request.json())
            return web.Response(body=audio.getvalue(),content_type="audio/wav")
        worker_app=web.Application()
        worker_app.router.add_get("/health",health)
        worker_app.router.add_post("/v1/audio/speech",speech)
        references={100001:b"one",200002:b"one"}
        async with TestServer(worker_app) as worker:
            with patch.dict(os.environ,{"VELIA_VOICE_LAB_TESTER_IDS":"100001,200002","VELIA_VOICE_LAB_TTS_URL":str(worker.make_url("/")).rstrip("/")},clear=True),patch("desktop.voice_lab_routes.reference_database",side_effect=lambda user:references[user]):
                body={"name":"A","description":"Warm","text":"Hi","use_signature":True,"live_voice":True}
                async def send(owner):
                    h={"X-Unit-Test-User":str(owner),"X-Unit-Test-Origin":"1"}
                    response=await self.client.post("/web-api/v1/voice-lab/preview",json=body,headers=h)
                    self.assertEqual(response.status,202)
                    job=await response.json()
                    state=await self.client.get("/web-api/v1/voice-lab/job?id="+job["id"]+"&wait=1",headers=h)
                    self.assertEqual((await state.json())["state"],"done")
                    return job["id"]
                first=await send(100001)
                self.assertEqual(await send(100001),first)
                self.assertEqual(len(calls),1)
                self.assertNotEqual(await send(200002),first)
                references[100001]=b"two"
                self.assertNotEqual(await send(100001),first)
                self.assertEqual(len(calls),3)

class SignatureReferenceNegotiationTest(unittest.TestCase):
    def test_only_verified_bundled_reference_uses_hash(self):
        from desktop.voice_lab_routes import bundled_signature,SIGNATURE_SHA256
        reference=bundled_signature()
        if reference is None:self.skipTest("bundled reference not available")
        value=profile({"name":"A","description":"Warm","text":"Hello"})
        caps={"bundled_reference_sha256":SIGNATURE_SHA256}
        self.assertIn("reference_audio",payload(value,reference))
        short=payload(value,reference,capabilities=caps)
        self.assertEqual(short["reference_sha256"],SIGNATURE_SHA256)
        self.assertNotIn("reference_audio",short)
        self.assertIn("reference_audio",payload(value,b"custom",capabilities=caps))
        self.assertIn("reference_audio",payload(value,reference,capabilities={"bundled_reference_sha256":"old"}))

class DualVoiceStudioTest(VoiceLabRouteTest):
    async def test_design_does_not_use_moss_when_unconfigured(self):
        h={"X-Unit-Test-User":"100001","X-Unit-Test-Origin":"1"}
        with patch.dict(os.environ,{"VELIA_VOICE_LAB_TESTER_IDS":"100001","VELIA_VOICE_LAB_TTS_URL":"http://moss.invalid:8080"},clear=True):
            r=await self.client.post("/web-api/v1/voice-lab/preview",json={"name":"A","description":"Warm","text":"Hi"},headers=h)
            self.assertEqual(r.status,503)
            self.assertEqual((await r.json())["error"],"design_not_configured")

    async def test_separate_endpoints(self):
        with patch.dict(os.environ,{"VELIA_VOICE_LAB_TTS_URL":"http://moss.invalid:8080","VELIA_VOICE_DESIGN_TTS_URL":"http://design.invalid:8080"},clear=True):
            self.assertEqual(endpoint(), "http://moss.invalid:8080/v1/audio/speech")
            self.assertEqual(endpoint(design=True), "http://design.invalid:8080/v1/audio/speech")

    async def test_candidate_owner_scope_and_restore(self):
        h={"X-Unit-Test-User":"100001","X-Unit-Test-Origin":"1"}
        with patch.dict(os.environ,{"VELIA_VOICE_LAB_TESTER_IDS":"100001","VELIA_VOICE_LAB_TTS_URL":"http://moss.invalid:8080"},clear=True):
            r=await self.client.post("/web-api/v1/voice-lab/preview",json={"name":"A","description":"Warm","text":"Hi","candidate_id":"a"*32},headers=h)
            self.assertEqual(r.status,404)
            self.assertEqual((await r.json())["error"],"candidate_not_found")
            with patch("desktop.voice_lab_routes.bundled_signature",return_value=None):
                r=await self.client.post("/web-api/v1/voice-lab/restore-original",json={},headers=h)
                self.assertEqual(r.status,404)

class ChatterboxPreviewTest(VoiceLabRouteTest):
    async def test_preview_isolation(self):
        h={"X-Unit-Test-User":"100001","X-Unit-Test-Origin":"1"}
        base={"name":"A","description":"Warm","text":"Привет","use_signature":True,"preview_engine":"chatterbox","language_id":"ru"}
        with patch.dict(os.environ,{"VELIA_VOICE_LAB_TESTER_IDS":"100001","VELIA_VOICE_LAB_TTS_URL":"http://moss.invalid:8080"},clear=True):
            r=await self.client.post("/web-api/v1/voice-lab/preview",json=base,headers=h)
            self.assertEqual(r.status,503)
            self.assertEqual((await r.json())["error"],"chatterbox_not_configured")
            for extra in ({"live_voice":True},{"stream_pcm":True},{"use_signature":False},{"language_id":"invalid"}):
                r=await self.client.post("/web-api/v1/voice-lab/preview",json={**base,**extra},headers=h)
                self.assertEqual(r.status,400)

    async def test_reference_and_language_sent_to_chatterbox_only(self):
        import io,wave,base64
        from aiohttp.test_utils import TestServer
        out=io.BytesIO()
        with wave.open(out,"wb") as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(bytes(32000))
        ref=out.getvalue()
        received=[]
        async def health(request):
            return web.json_response({"ok":True})
        async def speech(request):
            received.append(await request.json())
            return web.Response(body=ref,content_type="audio/wav")
        app=web.Application()
        app.router.add_get("/health",health)
        app.router.add_post("/v1/audio/speech",speech)
        async with TestServer(app) as worker:
            env={"VELIA_VOICE_LAB_TESTER_IDS":"100001","VELIA_VOICE_LAB_TTS_URL":"http://moss.invalid:8080","VELIA_CHATTERBOX_TTS_URL":str(worker.make_url("/")).rstrip("/")}
            with patch.dict(os.environ,env,clear=True),patch("desktop.voice_lab_routes.reference_database",return_value=ref):
                h={"X-Unit-Test-User":"100001","X-Unit-Test-Origin":"1"}
                body={"name":"A","description":"Warm","text":"Merhaba","use_signature":True,"preview_engine":"chatterbox","language_id":"tr"}
                r=await self.client.post("/web-api/v1/voice-lab/preview",json=body,headers=h)
                self.assertEqual(r.status,202)
                ident=(await r.json())["id"]
                r=await self.client.get("/web-api/v1/voice-lab/job?wait=1&id="+ident,headers=h)
                result=await r.json()
                self.assertEqual(result["state"],"done")
                self.assertEqual(result["kind"],"chatterbox")
                self.assertEqual(received,[{"input":"Merhaba","seed":42,"language_id":"tr","reference_audio":base64.b64encode(ref).decode("ascii")}])

class Q4WarmQueueTest(VoiceLabRouteTest):
    async def test_preview_accepted_during_warmup(self):
        import io,wave
        from aiohttp.test_utils import TestServer
        out=io.BytesIO()
        with wave.open(out,"wb") as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(bytes(32000))
        ref=out.getvalue()
        entered=asyncio.Event()
        release=asyncio.Event()
        calls=[]
        async def health(request):return web.json_response({"ok":True})
        async def warm(request):
            entered.set()
            await release.wait()
            return web.json_response({"state":"ready"})
        async def speech(request):
            calls.append(await request.json())
            return web.Response(body=ref,content_type="audio/wav")
        app=web.Application()
        app.router.add_get("/health",health)
        app.router.add_post("/warm-q4",warm)
        app.router.add_post("/v1/audio/speech",speech)
        async with TestServer(app) as worker:
            env={"VELIA_VOICE_LAB_TESTER_IDS":"100001","VELIA_CHATTERBOX_TTS_URL":str(worker.make_url("/")).rstrip("/")}
            with patch.dict(os.environ,env,clear=True),patch("desktop.voice_lab_routes.reference_database",return_value=ref):
                h={"X-Unit-Test-User":"100001","X-Unit-Test-Origin":"1"}
                try:
                    r=await self.client.post("/web-api/v1/voice-lab/warm-q4",json={},headers=h)
                    self.assertEqual(r.status,202)
                    await asyncio.wait_for(entered.wait(),2)
                    body={"name":"A","description":"Warm","text":"Привет","use_signature":True,"preview_engine":"chatterbox","chatterbox_backend":"q4","language_id":"ru"}
                    r=await self.client.post("/web-api/v1/voice-lab/preview",json=body,headers=h)
                    self.assertEqual(r.status,202)
                    ident=(await r.json())["id"]
                    r=await self.client.get("/web-api/v1/voice-lab/job?id="+ident,headers=h)
                    self.assertEqual((await r.json())["phase"],"warming")
                    self.assertEqual(calls,[])
                    release.set()
                    r=await self.client.get("/web-api/v1/voice-lab/job?wait=1&id="+ident,headers=h)
                    self.assertEqual((await r.json())["state"],"done")
                    self.assertEqual(len(calls),1)
                finally:
                    release.set()
