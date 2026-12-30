import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import pytest

from desktop.media_pilot import (
    CASES, LIMIT, PATH, PilotError, PilotStore, actual_cost, image_data, safe_video_url,
    setup_media_pilot, DeepInfraPilot,
)
from desktop.mission_store import MissionStore

PNG = b"\x89PNG\r\n\x1a\n"+"fixture".encode()

def db(tmp_path):
    return MissionStore(sqlite_path=tmp_path/"pilot.sqlite",session_key="test-only")

def test_fixed_case_budget_and_durable_reservation(tmp_path):
    assert len(CASES)==12
    assert sum(c[4] for c in CASES.values())==930_000 < LIMIT
    store=PilotStore(db(tmp_path));store.initialize()
    store.reserve(1,"pimage-product")
    with pytest.raises(PilotError,match="pilot_busy"):
        store.reserve(1,"ming-product")
    store.finish(1,"pimage-product","failed",None,100,"provider_failed")
    # Even failed requests remain reserved and cannot be repeated on reload/redeploy.
    second=PilotStore(db(tmp_path));second.initialize()
    with pytest.raises(PilotError,match="case_already_used"):
        second.reserve(1,"pimage-product")
    assert second.state(1)["reserved"]==30_000
    assert second.state(2)["jobs"]==[]
    assert second.state(1)["jobs"][0]["state"]=="failed"
    second.reserve(1,"ming-product")
    second.finish(1,"ming-product","ready",31_000,100)
    assert second.state(1)["budget_closed"]
    with pytest.raises(PilotError, match="budget_closed"):
        second.reserve(1,"fastwan-nature")

def test_atomic_duplicate(tmp_path):
    store=PilotStore(db(tmp_path));store.initialize()
    def reserve(_):
        try:
            store.reserve(1,"pvideo-nature")
            return True
        except PilotError:
            return False
    with ThreadPoolExecutor(max_workers=8) as executor:
        assert sum(executor.map(reserve,range(8)))==1
    assert store.state(1)["reserved"]==200_000

def test_reject_invalid_media_and_ssrf():
    assert image_data(base64.b64encode(PNG).decode())==(PNG,"image/png")
    assert image_data("data:image/png;base64,"+base64.b64encode(PNG).decode())==(PNG,"image/png")
    for value in ("data:text/html;base64,PGh0bWw+", "not-base64", base64.b64encode(b"<script>").decode()):
        with pytest.raises(PilotError):
            image_data(value)
    assert safe_video_url("/model/inference/test.mp4")=="https://api.deepinfra.com/model/inference/test.mp4"
    assert safe_video_url("https://api.pruna.ai/v1/predictions/delivery/a/output.mp4?sig=test")
    for url in ["http://api.pruna.ai/v1/predictions/delivery/a/output.mp4","https://api.pruna.ai.evil.example/v1/predictions/delivery/a/output.mp4","https://api.pruna.ai@evil.example/v1/predictions/delivery/a/output.mp4","https://api.deepinfra.com/model/inference/../admin.mp4","https://127.0.0.1/file.mp4","//api.deepinfra.com/model/inference/x.mp4","https://api.deepinfra.com/model/inference/%2e%2e/admin.mp4"]:
        with pytest.raises(PilotError):
            safe_video_url(url)
    assert actual_cost({"inference_status":{"cost":0.0225}})==22500
    assert actual_cost({"inference_status":{"cost":"NaN"}}) is None
    assert actual_cost({}) is None

def test_owner_and_csrf_fixed_parameters(tmp_path):
    async def run():
        calls=[]
        async def owner(request):
            return SimpleNamespace(user_id=1,owner_console=True) if request.headers.get("Owner")=="yes" else None
        class Provider:
            async def generate(self, case_id):
                calls.append(case_id)
                return PNG,"image/png",8_000
        app=web.Application()
        setup_media_pilot(app,db=db(tmp_path),owner_session=owner,
            same_origin=lambda r:r.headers.get("X-Velia-Request")=="1",provider=Provider())
        async with TestClient(TestServer(app)) as client:
            for path in ("/media-lab",PATH):
                assert (await client.get(path)).status==404
            assert (await client.post(PATH,json={"case_id":"pimage-product"})).status==404
            headers={"Owner":"yes","X-Velia-Request":"1"}
            assert (await client.get("/media-lab",headers=headers)).status==200
            assert (await client.get(PATH,headers=headers)).status==200
            assert (await client.post(PATH,headers={"Owner":"yes"},json={"case_id":"pimage-product"})).status==403
            assert (await client.post(PATH,headers=headers,json={"case_id":"pimage-product","prompt":"custom"})).status==400
            assert not calls
            response=await client.post(PATH,headers=headers,json={"case_id":"pimage-product"})
            assert response.status==200 and await response.read()==PNG
            assert (await client.post(PATH,headers=headers,json={"case_id":"pimage-product"})).status==409
            result=await (await client.get(PATH,headers=headers)).json()
            assert result["jobs"][0]["actual"]==8000 and result["reserved"]==30000
            assert calls==["pimage-product"]
    asyncio.run(run())

def test_fixed_provider_payloads_and_credentials():
    class Response:
        status=200;content_length=None
        def __init__(self,body):
            self.body=body;self.content=self
        async def __aenter__(self):return self
        async def __aexit__(self,*_):pass
        async def iter_chunked(self,_):yield self.body
    class Client:
        def __init__(self):self.calls=[]
        def post(self,url,**kwargs):
            import json
            self.calls.append(("POST",url,kwargs))
            if "images/generations" in url:
                return Response(json.dumps({"data":[{"b64_json":base64.b64encode(PNG).decode()}]}).encode())
            if "Ming-Image" in url:
                return Response(json.dumps({"images":["data:image/png;base64,"+base64.b64encode(PNG).decode()],"inference_status":{"cost":0.01}}).encode())
            return Response(json.dumps({"video_url":"https://api.pruna.ai/v1/predictions/delivery/test/output.mp4","inference_status":{"cost":0.10}}).encode())
        def get(self,url,**kwargs):
            self.calls.append(("GET",url,kwargs))
            return Response(b"\x00\x00\x00\x18ftypisom"+b"fixture")
    async def run():
        client=Client();provider=DeepInfraPilot(client,"fixture-secret")
        assert (await provider.generate("pimage-product"))[1]=="image/png"
        assert (await provider.generate("ming-product"))[2]==10000
        assert (await provider.generate("pvideo-nature"))[1]=="video/mp4"
        assert client.calls[0][2]["json"]["n"]==1
        assert client.calls[1][2]["json"]["resolution"]=="1K"
        assert client.calls[2][2]["json"]["duration"]==5
        assert client.calls[2][2]["json"]["save_audio"] is False
        assert client.calls[3][2]["headers"]=={}
        assert all(x[2]["allow_redirects"] is False for x in client.calls)
    asyncio.run(run())

def test_studio_custom_request_and_music_bounds_preserve_pilot(tmp_path):
    from desktop.media_pilot import studio_spec
    from uuid import uuid4
    store=PilotStore(db(tmp_path));store.initialize()
    store.reserve(1,"pimage-product")
    store.finish(1,"pimage-product","ready",8000,1)
    photo={"request_id":str(uuid4()),"model":"pimage","prompt":"A sunny garden"}
    spec=studio_spec(photo)
    assert spec["prompt"]=="A sunny garden" and spec["reserve"]==30000
    store.reserve_studio(1,spec)
    store.finish(1,spec["id"],"ready",8000,1)
    assert store.state(1)["reserved"]==60000
    with pytest.raises(PilotError,match="case_already_used"):
        store.reserve_studio(1,spec)
    music={"request_id":str(uuid4()),"model":"music","genre":"jazz","mood":"calm","theme":"nature","duration":30,"instrumental":True}
    track=studio_spec(music)
    assert track["reserve"]==60000 and track["estimate"]==30000
    assert "original" in track["prompt"] and "soft jazz" in track["prompt"]
    for bad in [{**music,"duration":500},{**music,"duration":True},{**music,"prompt":"cover a song"},
                {**music,"genre":"arbitrary song or artist"},{**music,"genre":[]},{**photo,"model":"invalid"},
                {**photo,"prompt":"x"},{**photo,"request_id":"abc"},{**photo,"duration":300}]:
        with pytest.raises(PilotError):
            studio_spec(bad)
    assert "Silent video" in studio_spec({**photo,"model":"pvideo"})["prompt"]

def test_music_provider_original_only_and_bounded_mp3():
    import json
    from uuid import uuid4
    from desktop.media_pilot import studio_spec,audio_data
    raw=b"ID3"+b"fixture-only-not-a-real-song"
    class Response:
        status=200;content_length=None
        def __init__(self,body):self.body=body;self.content=self
        async def __aenter__(self):return self
        async def __aexit__(self,*_):pass
        async def iter_chunked(self,_):yield self.body
    class Client:
        def post(self,url,**kw):
            assert url.endswith("/ACE-Step/acestep-v15-xl-sft")
            p=kw["json"]
            assert p["duration"]==30 and p["instrumental"] is True and p["lyrics"]==""
            assert "original" in p["prompt"] and p["response_format"]=="mp3"
            assert "input_audio" not in p and kw["allow_redirects"] is False
            return Response(json.dumps({"audio":"data:audio/mpeg;base64,"+base64.b64encode(raw).decode(),
                "output_format":"mp3","duration_seconds":30,"inference_status":{"cost":0.03}}).encode())
    async def run():
        spec=studio_spec({"request_id":str(uuid4()),"model":"music","genre":"jazz","mood":"calm","theme":"nature","duration":30,"instrumental":True})
        assert await DeepInfraPilot(Client(),"fake-secret").generate_studio(spec)==(raw,"audio/mpeg",30000)
    asyncio.run(run())
    for x in ("https://evil.example/test.mp3","data:text/html;base64,PGh0bWw+",None):
        with pytest.raises(PilotError):
            audio_data(x)

def test_studio_owner_request_and_type_contract(tmp_path):
    from uuid import uuid4
    async def run():
        calls=[]
        async def owner(request):
            return SimpleNamespace(user_id=1,owner_console=True) if request.headers.get("Owner")=="yes" else None
        class Provider:
            async def generate_studio(self,spec):
                calls.append(spec)
                return PNG,"image/png",8_000
        app=web.Application()
        setup_media_pilot(app,db=db(tmp_path),owner_session=owner,same_origin=lambda r:r.headers.get("X-Velia-Request")=="1",provider=Provider())
        async with TestClient(TestServer(app)) as client:
            headers={"Owner":"yes","X-Velia-Request":"1"}
            payload={"request_id":str(uuid4()),"model":"ming","prompt":"A sunny garden"}
            assert (await client.get("/media-lab")).status==404
            page=await (await client.get("/media-lab",headers=headers)).text()
            assert 'role="tablist"' in page and 'Картинки' in page and 'Музыка' in page and 'Запустить 1 тест' not in page
            assert (await client.post(PATH,json=payload)).status==404
            assert (await client.post(PATH,json=payload,headers={"Owner":"yes"})).status==403
            response=await client.post(PATH,json=payload,headers=headers)
            assert response.status==200 and await response.read()==PNG
            assert (await client.post(PATH,json=payload,headers=headers)).status==409
            assert len(calls)==1 and calls[0]["model"]=="inclusionAI/Ming-Image-0.2-Design"
            data=await (await client.get(PATH,headers=headers)).json()
            assert len(data["models"])==5 and data["reserved"]==30000
            assert "A sunny garden" not in str(data)
    asyncio.run(run())

def source_fixture():
    from io import BytesIO
    from PIL import Image, PngImagePlugin
    out=BytesIO()
    meta=PngImagePlugin.PngInfo();meta.add_text("metadata","private metadata")
    Image.new("RGB",(48,32),(120,80,40)).save(out,format="PNG",pnginfo=meta)
    return "data:image/png;base64,"+base64.b64encode(out.getvalue()).decode()

def test_image_to_video_validates_and_strips_metadata():
    from io import BytesIO
    from uuid import uuid4
    from PIL import Image
    from desktop.media_pilot import studio_spec
    payload={"request_id":str(uuid4()),"model":"pvideo","prompt":"Clouds move gently","source_image":source_fixture()}
    spec=studio_spec(payload)
    assert spec["estimate"]==100000 and spec["reserve"]==200000
    raw,mime=image_data(spec["source_image"])
    assert mime=="image/png" and b"private metadata" not in raw
    with Image.open(BytesIO(raw)) as im:
        assert im.size==(48,32) and im.getpixel((1,1))==(120,80,40)
    for bad in ({**payload,"model":"fastwan"},{**payload,"model":"ming"},
                {**payload,"source_image":"https://example.com/image.png"},
                {**payload,"source_image":"data:image/png;base64,"+base64.b64encode(PNG).decode()},
                {**payload,"source_image":source_fixture().replace("image/png","image/jpeg")},
                {**payload,"source_image":None},{**payload,"source_image":"data:image/svg+xml;base64,PHN2Zz4="},
                {**payload,"source_image":"data:image/png;base64,"+"A"*6_000_000}):
        with pytest.raises(PilotError):
            studio_spec(bad)

def test_image_to_video_real_route_validates_before_reserving(tmp_path):
    from uuid import uuid4
    async def run():
        calls=[]
        async def owner(request):
            return SimpleNamespace(user_id=1,owner_console=True) if request.headers.get("Owner")=="yes" else None
        class Provider:
            async def generate_studio(self,spec):
                calls.append(spec)
                return b"\x00\x00\x00\x18ftypisomfixture","video/mp4",100000
        app=web.Application(client_max_size=16384)
        setup_media_pilot(app,db=db(tmp_path),owner_session=owner,same_origin=lambda r:r.headers.get("X-Velia-Request")=="1",provider=Provider())
        from io import BytesIO
        import random
        from PIL import Image
        out=BytesIO()
        Image.frombytes("RGB",(256,256),random.Random(42).randbytes(256*256*3)).save(out,format="PNG")
        data={"request_id":str(uuid4()),"model":"pvideo","prompt":"Smooth motion","source_image":"data:image/png;base64,"+base64.b64encode(out.getvalue()).decode()}
        headers={"Owner":"yes","X-Velia-Request":"1"}
        async with TestClient(TestServer(app)) as client:
            assert (await client.post(PATH,json=data)).status==404
            assert (await client.post(PATH,json=data,headers={"Owner":"yes"})).status==403
            assert (await client.post(PATH,json={**data,"source_image":"https://example.com/foo.png"},headers=headers)).status==400
            state=await (await client.get(PATH,headers=headers)).json()
            assert state["reserved"]==0 and not calls
            response=await client.post(PATH,json=data,headers=headers)
            assert response.status==200 and response.content_type=="video/mp4"
            assert (await client.post(PATH,json=data,headers=headers)).status==409
            state=await (await client.get(PATH,headers=headers)).json()
            assert state["reserved"]==200000 and len(calls)==1
            assert "source_image" not in str(state)
    asyncio.run(run())

def test_pvideo_image_conditioned_provider_payload():
    import json
    from uuid import uuid4
    from desktop.media_pilot import studio_spec
    class Response:
        status=200;content_length=None
        def __init__(self,body):
            self.body=body;self.content=self
        async def __aenter__(self):return self
        async def __aexit__(self,*_):pass
        async def iter_chunked(self,_):yield self.body
    class Client:
        def post(self,url,**kw):
            assert url.endswith("/PrunaAI/p-video")
            p=kw["json"]
            assert p["image"].startswith("data:image/png;base64,")
            assert p["duration"]==5 and p["resolution"]=="720p" and p["save_audio"] is False
            assert "audio" not in p and "aspect_ratio" not in p
            assert kw["allow_redirects"] is False
            return Response(json.dumps({"video_url":"https://api.pruna.ai/v1/predictions/delivery/test/output.mp4","inference_status":{"cost":0.10}}).encode())
        def get(self,url,**kw):
            assert kw["headers"]=={} and kw["allow_redirects"] is False
            return Response(b"\x00\x00\x00\x18ftypisomfixture")
    async def run():
        spec=studio_spec({"request_id":str(uuid4()),"model":"pvideo","prompt":"Animate clouds","source_image":source_fixture()})
        assert (await DeepInfraPilot(Client(),"fake-secret").generate_studio(spec))[1:]==("video/mp4",100000)
    asyncio.run(run())

def test_scene_sound_is_opt_in_pvideo_only():
    from uuid import uuid4
    from desktop.media_pilot import studio_spec
    p={"request_id":str(uuid4()),"model":"pvideo","prompt":"A waterfall cascades beside the glass bridge"}
    silent=studio_spec(p)
    loud=studio_spec({**p,"scene_audio":True,"source_image":source_fixture()})
    assert silent["scene_audio"] is False and "Silent video" in silent["prompt"]
    assert loud["scene_audio"] is True and "non-musical" in loud["prompt"] and "No music" in loud["prompt"]
    assert loud["reserve"]==silent["reserve"]==200000
    assert loud["source_image"].startswith("data:image/png;base64,")
    for bad in ({**p,"scene_audio":"true"},{**p,"scene_audio":1},{**p,"scene_audio":None},
                {**p,"model":"fastwan","scene_audio":True},{**p,"model":"ming","scene_audio":True}):
        with pytest.raises(PilotError):
            studio_spec(bad)

def test_scene_sound_provider_payload():
    import json
    from uuid import uuid4
    from desktop.media_pilot import studio_spec
    class Response:
        status=200;content_length=None
        def __init__(self,body):self.body=body;self.content=self
        async def __aenter__(self):return self
        async def __aexit__(self,*_):pass
        async def iter_chunked(self,_):yield self.body
    class Client:
        def post(self,url,**kw):
            assert url.endswith("/PrunaAI/p-video")
            p=kw["json"]
            assert p["save_audio"] is True and p["duration"]==5 and p["resolution"]=="720p"
            assert "audio" not in p and "No music" in p["prompt"]
            assert "image" in p
            return Response(json.dumps({"video_url":"https://api.pruna.ai/v1/predictions/delivery/test/output.mp4","inference_status":{"cost":0.10}}).encode())
        def get(self,url,**kw):
            return Response(b"\x00\x00\x00\x18ftypisomfixture")
    async def run():
        spec=studio_spec({"request_id":str(uuid4()),"model":"pvideo","prompt":"Clouds and waterfall","scene_audio":True,"source_image":source_fixture()})
        assert (await DeepInfraPilot(Client(),"test-key").generate_studio(spec))[1:]==("video/mp4",100000)
    asyncio.run(run())


@pytest.mark.parametrize("duration,resolution,fps,estimate", [
    (5,"720p",24,100000),(5,"720p",48,100000),
    (10,"720p",24,200000),(10,"720p",48,200000),
    (5,"1080p",24,200000),(5,"1080p",48,200000),
    (10,"1080p",24,400000),(10,"1080p",48,400000),
])
def test_pvideo_options_match_public_quote(duration,resolution,fps,estimate):
    from uuid import uuid4
    from desktop.media_pilot import studio_spec, VIDEO_OPTIONS
    spec=studio_spec({"request_id":str(uuid4()),"model":"pvideo","prompt":"Gentle waves",
        "duration":duration,"resolution":resolution,"fps":fps})
    assert (spec["duration"],spec["resolution"],spec["fps"],spec["estimate"],spec["reserve"]) == (
        duration,resolution,fps,estimate,estimate*2)
    assert {"model":"pvideo","duration":duration,"resolution":resolution,"fps":fps,
            "estimate":estimate,"reserve":estimate*2} in VIDEO_OPTIONS


def test_video_options_fail_closed():
    from uuid import uuid4
    from desktop.media_pilot import studio_spec
    p={"request_id":str(uuid4()),"model":"pvideo","prompt":"Gentle waves"}
    for extra in ({"duration":20},{"duration":5.0},{"duration":True},{"resolution":[]},
                  {"resolution":"4k"},{"fps":"48"},{"fps":60},{"estimate":1},
                  {"model":"fastwan","duration":10},{"model":"fastwan","resolution":"1080p"},
                  {"model":"fastwan","fps":48},{"model":"ming","duration":5}):
        with pytest.raises(PilotError):
            studio_spec({**p,**extra})
    assert studio_spec({**p,"model":"fastwan","duration":5,"resolution":"720p","fps":24})["estimate"]==22500


def test_extended_video_provider_and_budget(tmp_path):
    import json
    from uuid import uuid4
    from desktop.media_pilot import studio_spec
    class Response:
        status=200;content_length=None
        def __init__(self,body):self.body=body;self.content=self
        async def __aenter__(self):return self
        async def __aexit__(self,*_):pass
        async def iter_chunked(self,_):yield self.body
    class Client:
        def post(self,url,**kw):
            p=kw["json"]
            assert url.endswith("/PrunaAI/p-video")
            assert (p["duration"],p["resolution"],p["fps"],p["save_audio"])==(10,"1080p",48,True)
            assert "image" in p and "aspect_ratio" not in p and "No music" in p["prompt"]
            return Response(json.dumps({"video_url":"/model/inference/fixture.mp4","inference_status":{"cost":0.40}}).encode())
        def get(self,url,**kw):
            return Response(b"\x00\x00\x00\x18ftypisomfixture")
    async def run():
        request={"request_id":str(uuid4()),"model":"pvideo","prompt":"Animate waves",
                 "source_image":source_fixture(),"scene_audio":True,"duration":10,"resolution":"1080p","fps":48}
        spec=studio_spec(request)
        store=PilotStore(db(tmp_path));store.initialize()
        store.reserve_studio(1,spec)
        raw,mime,cost=await DeepInfraPilot(Client(),"fake-secret").generate_studio(spec)
        assert mime=="video/mp4" and cost==400000
        store.finish(1,spec["id"],"ready",cost,1)
        assert store.state(1)["reserved"]==800000
        other=studio_spec({**request,"request_id":str(uuid4())})
        store.reserve_studio(1,other)
        store.finish(1,other["id"],"failed",None,1)
        for _ in range(4):
            extra=studio_spec({**request,"request_id":str(uuid4())})
            store.reserve_studio(1,extra)
            store.finish(1,extra["id"],"failed",None,1)
        with pytest.raises(PilotError,match="budget_closed"):
            store.reserve_studio(1,studio_spec({**request,"request_id":str(uuid4())}))
        assert store.state(1)["reserved"]==4800000
    asyncio.run(run())


def test_lifetime_budget_increase_preserves_old_reservations(tmp_path, monkeypatch):
    import desktop.media_pilot as pilot
    assert pilot.LIMIT == 5_000_000
    original = pilot.LIMIT
    monkeypatch.setattr(pilot, "LIMIT", 2_000_000)
    store = PilotStore(db(tmp_path)); store.initialize()
    store.reserve_studio(1, {"id": "old-reservation", "reserve": 1_600_000})
    store.finish(1, "old-reservation", "failed", None, 100)
    with pytest.raises(PilotError, match="budget_closed"):
        store.reserve_studio(1, {"id": "new-full-hd", "reserve": 800_000})
    monkeypatch.setattr(pilot, "LIMIT", original)
    store = PilotStore(db(tmp_path)); store.initialize()
    assert store.state(1)["limit"] == 5_000_000
    assert store.state(1)["reserved"] == 1_600_000
    store.reserve_studio(1, {"id": "new-full-hd", "reserve": 800_000})
    store.finish(1, "new-full-hd", "ready", 400_000, 100)
    assert store.state(1)["reserved"] == 2_400_000
    store.reserve_studio(1, {"id": "remaining", "reserve": 2_600_000})
    store.finish(1, "remaining", "failed", None, 100)
    with pytest.raises(PilotError, match="budget_closed"):
        store.reserve_studio(1, {"id": "over-limit", "reserve": 1})
    assert store.state(1)["reserved"] == 5_000_000
