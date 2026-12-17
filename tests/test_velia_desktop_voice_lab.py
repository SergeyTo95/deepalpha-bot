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
        q = payload(p,b"reference")
        self.assertEqual(q["model"], "zonos3")
        self.assertEqual(q["seed"], 42)
        self.assertEqual(q["input"], "Привет")
        self.assertNotIn("inference_timesteps",q)

    def test_invalid_profile(self):
        for value in (True, -1, 3.5, 2147483648):
            with self.assertRaises(ValueError):
                profile({"name":"Velia","description":"Warm","text":"Hi","seed":value})

    def test_engine_configuration(self):
        with patch.dict(os.environ, {"VELIA_LOCAL_V15_INTERNAL_TOKEN":"test-token","VELIA_LOCAL_V15_TTS_URL":"http://voice.railway.internal:8080"}, clear=True):
            self.assertEqual(endpoint(), "http://voice.railway.internal:8080/v1/audio/speech")
        with patch.dict(os.environ, {"VELIA_LOCAL_V15_INTERNAL_TOKEN":"test-token","VELIA_LOCAL_V15_TTS_URL":"file:///tmp/voice"}, clear=True):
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
        self.ready_clock = 0.
        setup_voice_lab_routes(app, session_for=session_for,
                               same_origin=lambda request: request.headers.get("X-Unit-Test-Origin") == "1",
                               readiness_clock=lambda: self.ready_clock)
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
            self.assertEqual((await r.json())["error"],"local_v15_unavailable")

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
            return web.json_response({"ok":True,"engine":"zonos3-mini","language_tags":True,"voice_design_ready":True})
        async def speech(request):
            started.set()
            await release.wait()
            return web.Response(body=data,content_type="audio/wav")
        app=web.Application()
        app.router.add_get("/health",health)
        app.router.add_post("/v1/audio/speech",speech)
        async with TestServer(app) as worker:
            with patch.dict(os.environ,{"VELIA_VOICE_LAB_TESTER_IDS":"100001,200002","VELIA_LOCAL_V15_INTERNAL_TOKEN":"test-token","VELIA_LOCAL_V15_TTS_URL":str(worker.make_url("/")).rstrip("/")},clear=True):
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
            return web.json_response({"ok":True,"engine":"zonos3-mini","language_tags":True,"voice_design_ready":True})
        app=web.Application()
        app.router.add_get("/health",health)
        async with TestServer(app) as worker:
            with patch.dict(os.environ,{"VELIA_VOICE_LAB_TESTER_IDS":"100001","VELIA_LOCAL_V15_INTERNAL_TOKEN":"test-token","VELIA_LOCAL_V15_TTS_URL":str(worker.make_url("/")).rstrip("/")},clear=True):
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
            return web.json_response({"ok":True,"engine":"zonos3-mini","language_tags":True,"voice_design_ready":True})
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
            with patch.dict(os.environ,{"VELIA_VOICE_LAB_TESTER_IDS":"100001,200002","VELIA_LOCAL_V15_INTERNAL_TOKEN":"test-token","VELIA_LOCAL_V15_TTS_URL":str(worker.make_url("/")).rstrip("/")},clear=True),patch("desktop.voice_lab_routes.reference_database",return_value=b"reference"):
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
            return web.json_response({"ok":True,"engine":"zonos3-mini","language_tags":True,"voice_design_ready":True})
        async def speech(request):
            calls.append(await request.json())
            return web.Response(body=audio.getvalue(),content_type="audio/wav")
        worker_app=web.Application()
        worker_app.router.add_get("/health",health)
        worker_app.router.add_post("/v1/audio/speech",speech)
        references={100001:b"one",200002:b"one"}
        async with TestServer(worker_app) as worker:
            with patch.dict(os.environ,{"VELIA_VOICE_LAB_TESTER_IDS":"100001,200002","VELIA_LOCAL_V15_INTERNAL_TOKEN":"test-token","VELIA_LOCAL_V15_TTS_URL":str(worker.make_url("/")).rstrip("/")},clear=True),patch("desktop.voice_lab_routes.reference_database",side_effect=lambda user:references[user]):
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

class ZonosVoiceStudioTest(VoiceLabRouteTest):
    async def test_legacy_endpoints_are_not_used(self):
        h={"X-Unit-Test-User":"100001","X-Unit-Test-Origin":"1"}
        with patch.dict(os.environ,{"VELIA_VOICE_LAB_TESTER_IDS":"100001","VELIA_VOICE_LAB_TTS_URL":"http://moss.invalid:8080","VELIA_VOICE_DESIGN_TTS_URL":"http://design.invalid:8080"},clear=True):
            self.assertEqual(endpoint(),"")
            r=await self.client.post("/web-api/v1/voice-lab/preview",json={"name":"A","description":"Warm","text":"Hi"},headers=h)
            self.assertEqual(r.status,503)
            self.assertEqual((await r.json())["error"],"local_v15_unavailable")

    async def test_one_endpoint(self):
        with patch.dict(os.environ,{"VELIA_LOCAL_V15_TTS_URL":"http://zonos.internal:8080"},clear=True):
            for kwargs in ({},{"design":True},{"local_v15":True}):
                self.assertEqual(endpoint(**kwargs),"http://zonos.internal:8080/v1/audio/speech")

    async def test_candidate_owner_scope_and_restore(self):
        h={"X-Unit-Test-User":"100001","X-Unit-Test-Origin":"1"}
        with patch.dict(os.environ,{"VELIA_VOICE_LAB_TESTER_IDS":"100001","VELIA_LOCAL_V15_TTS_URL":"http://zonos.invalid:8080","VELIA_LOCAL_V15_INTERNAL_TOKEN":"test-token"},clear=True):
            r=await self.client.post("/web-api/v1/voice-lab/preview",json={"name":"A","description":"Warm","text":"Hi","candidate_id":"a"*32},headers=h)
            self.assertEqual(r.status,404)
            self.assertEqual((await r.json())["error"],"candidate_not_found")
            with patch("desktop.voice_lab_routes.bundled_signature",return_value=None):
                r=await self.client.post("/web-api/v1/voice-lab/restore-original",json={},headers=h)
                self.assertEqual(r.status,404)

class ZonosPayloadTest(unittest.TestCase):
    def test_controls_and_language(self):
        p=profile({"name":"Velia","description":"A gentle feminine voice","text":"Hello, I am Velia.","seed":42,"controls":{"texture.soft":1.0}})
        p.update(language="en_us",quality=True)
        q=payload(p,b"reference")
        self.assertEqual(q["model"],"zonos3")
        self.assertEqual(q["input"],p["text"])
        self.assertEqual(q["language"],"en_us")
        self.assertEqual(q["controls"],{"texture.soft":1.0})
        self.assertTrue(q["quality"])
        self.assertNotIn("nano_quality",q)

    def test_invalid_controls(self):
        for c in ({"identity.gender":3},{"texture.soft":-1},{"unknown":1}):
            with self.assertRaises(ValueError):
                profile({"name":"A","description":"Warm","text":"Hi","controls":c})


class PublishedVelvetTest(VoiceLabRouteTest):
    async def test_public_live_access_does_not_open_studio(self):
        from desktop.voice_lab_routes import live_allowed, live_reference
        with patch.dict(os.environ,{"VELIA_VELVET_ONLY":"true","VELIA_VOICE_LAB_TESTER_IDS":"100001"},clear=True):
            self.assertTrue(live_allowed(200002))
            self.assertFalse(live_allowed(0))
            headers={"X-Unit-Test-User":"200002","X-Unit-Test-Origin":"1"}
            for path in ("/voice-lab","/web-api/v1/voice-lab/signature","/web-api/v1/voice-lab/signature-audio","/web-api/v1/voice-lab/profiles"):
                r=await self.client.get(path,headers=headers)
                self.assertEqual(r.status,404)
            r=await self.client.post("/web-api/v1/voice-lab/preview",json={"name":"A","description":"Warm","text":"Hi"},headers=headers)
            self.assertEqual(r.status,404)
            r=await self.client.post("/web-api/v1/voice-lab/preview",json={"name":"A","description":"Warm","text":"Hi","use_signature":True,"live_voice":True},headers=headers)
            self.assertEqual(r.status,503)
            with patch("desktop.voice_lab_routes.published_velvet",return_value=b"approved-reference"):
                self.assertEqual(live_reference(200002),b"approved-reference")

class VoiceWarmReuseTest(VoiceLabRouteTest):
    async def test_live_pcm_warm_and_cold_use_same_voice_and_bytes_and_no_post_retry(self):
        import struct
        from aiohttp.test_utils import TestServer

        headers={"X-Unit-Test-User":"100001","X-Unit-Test-Origin":"1"}
        path="/web-api/v1/voice-lab/"
        pcm=b"\x03\x00"*16000
        wav=struct.pack("<4sI4s4sIHHIIHH4sI",b"RIFF",36+len(pcm),b"WAVE",b"fmt ",
                        16,1,1,48000,96000,2,16,b"data",len(pcm))+pcm
        checks, requests = [], []
        fail=False
        async def health(request):
            checks.append(request.headers.get("Authorization"))
            return web.json_response({"engine":"zonos3-mini","language_tags":True})
        async def stream(request):
            requests.append(await request.json())
            return web.Response(status=503) if fail else web.Response(body=wav,content_type="audio/wav")
        worker=web.Application()
        worker.router.add_get("/health",health)
        worker.router.add_post("/v1/audio/speech/stream",stream)
        async with TestServer(worker) as server:
            settings={"VELIA_VOICE_LAB_TESTER_IDS":"100001,200002","VELIA_LOCAL_V15_INTERNAL_TOKEN":"unit",
                      "VELIA_LOCAL_V15_TTS_URL":str(server.make_url("/")).rstrip("/")}
            with patch.dict(os.environ,settings,clear=True),patch("desktop.voice_lab_routes.live_reference",return_value=b"test-reference"):
                async def say(seed,owner="100001"):
                    request_headers={**headers,"X-Unit-Test-User":owner}
                    resp=await self.client.post(path+"preview",headers=request_headers,json={"name":"Velia",
                         "description":"Fixture","text":"Привет.","seed":seed,"quality":True,
                         "language":"auto","language_hint":"ru","live_voice":True,"use_signature":True,"stream_pcm":True})
                    self.assertEqual(resp.status,202)
                    ident=(await resp.json())["id"]
                    resp=await self.client.get(path+"job?id="+ident+"&wait=1",headers=request_headers)
                    return ident,(await resp.json())["state"]
                with self.assertLogs("desktop.voice_lab_routes",level="INFO") as logs:
                    resp=await self.client.post(path+"warm",headers=headers,json={})
                    self.assertEqual(resp.status,202)
                    for _ in range(50):
                        if any("VOICE_LAB_WARM_READY=True" in line for line in logs.output):break
                        await asyncio.sleep(.01)
                    self.assertEqual(checks,["Bearer unit"])
                    ready,state=await say(42)
                    self.assertEqual(state,"done")
                    self.assertEqual(len(checks),1)
                    resp=await self.client.get(path+"pcm?id="+ready,headers=headers)
                    self.assertEqual(await resp.read(),pcm)
                    self.assertEqual(resp.headers["X-PCM-Final"],"1")
                    # A second authorized account bypasses the per-owner audio
                    # cache while sending the identical synthesis payload.
                    self.ready_clock=16.
                    expired,state=await say(42,"200002")
                    self.assertEqual(state,"done")
                    self.assertEqual(len(checks),2)
                    self.assertEqual(requests[0],requests[1])
                    resp=await self.client.get(path+"pcm?id="+expired,headers={**headers,"X-Unit-Test-User":"200002"})
                    self.assertEqual(await resp.read(),pcm)
                    fail=True
                    _,state=await say(44)
                    self.assertEqual(state,"error")
                    self.assertEqual(len(checks),2)
                    self.assertEqual(len(requests),3)
                    fail=False
                    _,state=await say(45)
                    self.assertEqual(state,"done")
                    self.assertEqual(len(checks),3)
                    self.assertEqual(len(requests),4)
                    self.assertEqual(sum("VOICE_SIGNATURE_DELIVERY transport=http" in line for line in logs.output),2)
                    self.assertTrue(any("readiness=warm" in line for line in logs.output))
                    self.assertTrue(any("readiness=probe" in line for line in logs.output))

    async def test_readiness_is_scoped_to_worker_and_auth_not_copied_by_reference(self):
        from desktop.voice_lab_routes import VoiceEngineReadiness
        calls=[]
        async def probe(session,url,headers,*,capabilities):
            calls.append((url,headers.get("Authorization")))
            if headers.get("Authorization")=="bad":
                return False
            capabilities["local_v15_ready"]=True
            return True
        ready=VoiceEngineReadiness(probe=probe)
        _,data,_=await ready.check(None,"a",{"Authorization":"ok"},remember=True)
        data.clear()
        self.assertEqual(await ready.check(None,"a",{"Authorization":"ok"},reuse=True),
                         (True,{"local_v15_ready":True},"warm"))
        self.assertEqual((await ready.check(None,"a",{"Authorization":"bad"},reuse=True))[0],False)
        self.assertEqual((await ready.check(None,"b",{"Authorization":"ok"},reuse=True))[2],"probe")
        self.assertEqual(calls,[("a","ok"),("a","bad"),("b","ok")])
