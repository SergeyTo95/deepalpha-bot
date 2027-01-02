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

def mask_fixture(size=(256,256), mask=False, fill=None):
    from PIL import Image
    from io import BytesIO
    im=Image.new("RGB",size,fill or ("black" if mask else (10,90,130)))
    if mask and fill is None:
        im.paste("white",(0,0,size[0]//2,size[1]))
    out=BytesIO(); im.save(out,format="PNG")
    return "data:image/png;base64,"+base64.b64encode(out.getvalue()).decode()


def test_image_mask_owner_route_exact_pixels_and_native_payload(tmp_path):
    import json
    from uuid import uuid4
    from PIL import Image
    from io import BytesIO
    from desktop.media_pilot import studio_spec
    class Response:
        status=200; content_length=None
        content=None
        def __init__(self,payload): self.payload=payload; self.content=self
        async def __aenter__(self): return self
        async def __aexit__(self,*_): pass
        async def iter_chunked(self,_): yield self.payload
    class Client:
        def __init__(self): self.calls=[]
        def post(self,url,**kw):
            self.calls.append((url,kw))
            result=mask_fixture((256,256),fill=(255,0,0))
            return Response(json.dumps({"images":[result],"nsfw_content_detected":[False],"seed":1,"inference_status":{"cost":0.008}}).encode())
    async def run():
        async def owner(r):
            return SimpleNamespace(user_id=1,owner_console=True) if r.headers.get("Owner")=="yes" else None
        fake=Client()
        app=web.Application()
        setup_media_pilot(app,db=db(tmp_path),owner_session=owner,same_origin=lambda r:True,provider=DeepInfraPilot(fake,"test-only"))
        async with TestClient(TestServer(app)) as client:
            headers={"Owner":"yes"}
            data={"request_id":str(uuid4()),"model":"pimage-mask","prompt":"Change left side to red", "source_image":mask_fixture(),"mask_image":mask_fixture(mask=True)}
            assert (await client.post(PATH,json=data)).status==404
            meta=await (await client.get(PATH,headers=headers)).json()
            assert meta["image_mask_option"]=={"estimate":8000,"reserve":30000,"max_pixels":1200000}
            response=await client.post(PATH,headers=headers,json=data)
            assert response.status==200 and response.content_type=="image/png"
            with Image.open(BytesIO(await response.read())) as im:
                assert im.size==(256,256)
                assert im.getpixel((1,1))==(255,0,0,255)
                assert im.getpixel((200,1))==(10,90,130,255)
            url,call=fake.calls[0]
            assert url=="https://api.deepinfra.com/v1/inference/PrunaAI/p-image-2"
            payload=call["json"]
            assert payload["mode"]=="quality" and payload["precision"]=="high" and payload["output_format"]=="png"
            assert len(payload["images"])==1 and payload["images"][0].startswith("data:image/png;base64,")
            assert payload["mask_image"].startswith("data:image/png;base64,") and payload["enable_safety_filter"] and payload["enable_copyright_filter"]
            assert "megapixels" not in payload and "width" not in payload and call["allow_redirects"] is False
            status=await (await client.get(PATH,headers=headers)).json()
            assert status["reserved"]==30000 and status["jobs"][0]["actual"]==8000
            assert (await client.post(PATH,headers=headers,json=data)).status==409
            assert len(fake.calls)==1
            for bad in [{"source_image":"https://example.com/image.png"},{"mask_image":mask_fixture(fill="black")},{"mask_image":mask_fixture((257,256),mask=True)},{"mask_image":mask_fixture(fill="grey")},{"mask_image":mask_fixture(fill="white")},{"source_image":mask_fixture((1200,1100))}]:
                with pytest.raises(PilotError,match="invalid_image_edit"):
                    studio_spec({**data,**bad})
    asyncio.run(run())


def test_masked_result_dimension_mismatch_and_malformed_fail_closed():
    from desktop.media_pilot import studio_spec,compose_masked_image,image_data
    from uuid import uuid4
    spec=studio_spec({"request_id":str(uuid4()),"model":"pimage-mask","prompt":"Change hue", "source_image":mask_fixture(),"mask_image":mask_fixture(mask=True)})
    for malformed in (b"not an image", image_data(mask_fixture((257,256)))[0]):
        with pytest.raises(PilotError,match="invalid_image_edit_result"):
            compose_masked_image(malformed,spec)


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
    for bad in [{**music,"duration":500},{**music,"duration":90},{**music,"duration":300.0},{**music,"duration":True},{**music,"prompt":"cover a song"},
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


def test_large_reference_is_bounded_without_changing_video_settings():
    from io import BytesIO
    from random import Random
    from uuid import uuid4
    from PIL import Image, PngImagePlugin
    from desktop.media_pilot import studio_spec, MAX_PROVIDER_SOURCE
    # Realistic worst-case entropy: a PNG that passes upload validation but is heavy.
    im=Image.frombytes("RGB",(1024,1024),Random(12).randbytes(1024*1024*3))
    meta=PngImagePlugin.PngInfo();meta.add_text("private","do-not-send")
    out=BytesIO();im.save(out,format="PNG",pnginfo=meta)
    assert MAX_PROVIDER_SOURCE < out.tell() < 4*1024*1024
    source="data:image/png;base64,"+base64.b64encode(out.getvalue()).decode()
    spec=studio_spec({"request_id":str(uuid4()),"model":"pvideo","prompt":"Move slowly",
        "source_image":source,"duration":10,"resolution":"1080p","fps":48,"scene_audio":True})
    content,mime=image_data(spec["source_image"])
    assert mime=="image/jpeg" and len(content)<=MAX_PROVIDER_SOURCE
    with Image.open(BytesIO(content)) as prepared:
        assert prepared.size==(1024,1024) and prepared.mode=="RGB"
        assert "private" not in prepared.info and "exif" not in prepared.info
    assert (spec["duration"],spec["resolution"],spec["fps"],spec["scene_audio"],spec["estimate"],spec["reserve"])==(10,"1080p",48,True,400000,800000)


@pytest.mark.parametrize("body,reason",[
    (b'{"error":"Input image too large"}',"image_size"),
    (b'{"detail":[{"loc":["body","image"],"msg":"Width must be even","input":"secret-pixel-data"}]}',"image_dimensions"),
    (b'{"error":{"message":"Cannot decode image"}}',"image_format"),
    (b'{"error":"Failed to fetch image URL"}',"image_url"),
    (b'{"detail":[{"loc":["body","fps"],"msg":"unsupported selection"}]}',"video_settings"),
    (b'{"error":"Content policy violation"}',"blocked"),
    (b'{"error":"Unknown provider condition"}',None),
    (b'{"input":"image too large","error":"Unknown"}',None),
])
def test_safe_provider_error_categories(body,reason):
    from desktop.media_pilot import provider_error_reason
    assert provider_error_reason(body)==reason


def test_provider_400_diagnosis_visible_and_no_retry(tmp_path,caplog):
    import json
    from uuid import uuid4
    secret="PRIVATE-PROMPT-OR-BASE64"
    class Response:
        status=400;content_length=None
        def __init__(self,body): self.body=body;self.content=self
        async def __aenter__(self): return self
        async def __aexit__(self,*_): pass
        async def iter_chunked(self,_): yield self.body
    class Client:
        def __init__(self):self.calls=0
        def post(self,url,**kw):
            self.calls+=1
            return Response(json.dumps({"detail":[{"loc":["body","image"],"msg":"image too large","input":secret}]}).encode())
    async def run():
        async def owner(request):
            return SimpleNamespace(user_id=1,owner_console=True) if request.headers.get("Owner")=="yes" else None
        fake=Client()
        app=web.Application()
        setup_media_pilot(app,db=db(tmp_path),owner_session=owner,same_origin=lambda r:True,provider=DeepInfraPilot(fake,"TEST-SECRET-KEY"))
        async with TestClient(TestServer(app)) as client:
            headers={"Owner":"yes"}
            payload={"request_id":str(uuid4()),"model":"pvideo","prompt":secret,
                     "source_image":source_fixture(),"duration":10,"resolution":"1080p","fps":48}
            r=await client.post(PATH,headers=headers,json=payload)
            assert r.status==502 and await r.json()=={"error":"provider_http_400_image_size"}
            status=await (await client.get(PATH,headers=headers)).json()
            assert status["reserved"]==800000 and status["jobs"][0]["actual"] is None
            assert status["jobs"][0]["error"]=="provider_http_400_image_size"
            assert (await client.post(PATH,headers=headers,json=payload)).status==409
            assert fake.calls==1
            assert secret not in str(status)
    asyncio.run(run())
    assert "VELIA_MEDIA_PILOT_PROVIDER_ERROR" in caplog.text
    assert "category=image_size" in caplog.text
    assert secret not in caplog.text and "TEST-SECRET-KEY" not in caplog.text


def test_provider_error_body_is_bounded_and_download_stage_separate(caplog):
    from desktop.media_pilot import provider_failure, MAX_PROVIDER_ERROR
    class Response:
        status=400;content_length=None
        def __init__(self):self.content=self;self.chunks=0
        async def iter_chunked(self,_):
            for _ in range(100):
                self.chunks+=1
                yield b"x"*4096
    async def run():
        r=Response()
        e=await provider_failure(r,{"key":"pvideo"},"generation")
        assert e.code=="provider_http_400"
        assert r.chunks==MAX_PROVIDER_ERROR//4096+1
        r=Response()
        e=await provider_failure(r,{"key":"pvideo"},"download")
        assert e.code=="provider_download_http_400" and r.chunks==0
    asyncio.run(run())


def test_owner_studio_unlimited_preserves_history_and_access(tmp_path):
    from uuid import uuid4

    async def run():
        database = db(tmp_path)
        old = PilotStore(database)
        old.initialize()
        old.reserve_studio(1, {"id": "earlier", "reserve": LIMIT})
        old.finish(1, "earlier", "failed", None, 10, "provider_http_400")
        calls = []

        async def owner(request):
            if request.headers.get("Owner") == "yes":
                return SimpleNamespace(user_id=1, owner_console=True)
            return SimpleNamespace(user_id=2, owner_console=False)

        class Provider:
            async def generate_studio(self, spec):
                calls.append(spec["id"])
                return b"fixture", "video/mp4", 400_000

        app = web.Application()
        setup_media_pilot(app, db=database, owner_session=owner,
                          same_origin=lambda r: r.headers.get("X-Velia-Request") == "1",
                          provider=Provider())
        async with TestClient(TestServer(app)) as client:
            headers = {"Owner": "yes", "X-Velia-Request": "1"}
            payload = {"request_id": str(uuid4()), "model": "pvideo",
                       "prompt": "Animate the scene", "duration": 10,
                       "resolution": "1080p", "fps": 24}
            before = await (await client.get(PATH, headers=headers)).json()
            assert before["limit"] is None and not before["budget_closed"]
            assert before["reserved"] == LIMIT and before["jobs"][0]["id"] == "earlier"
            assert (await client.get(PATH)).status == 404
            assert (await client.post(PATH, json=payload)).status == 404
            assert (await client.post(PATH, headers={"Owner": "yes"}, json=payload)).status == 403
            assert not calls
            assert (await client.post(PATH, headers=headers, json=payload)).status == 200
            assert (await client.post(PATH, headers=headers, json=payload)).status == 409
            after = await (await client.get(PATH, headers=headers)).json()
            assert after["limit"] is None and after["reserved"] == LIMIT + 800_000
            assert next(job for job in after["jobs"] if job["id"] == calls[0])["actual"] == 400_000
            assert len(calls) == 1
            # Unexpected provider price still trips the independent safety stop.
            unlimited = PilotStore(database, unlimited=True)
            unlimited.reserve_studio(1, {"id": "price-anomaly", "reserve": 100_000})
            unlimited.finish(1, "price-anomaly", "failed", 100_001, 10, "provider_price_exceeded")
            after = await (await client.get(PATH, headers=headers)).json()
            assert after["limit"] is None and after["budget_closed"]
            payload["request_id"] = str(uuid4())
            assert (await client.post(PATH, headers=headers, json=payload)).status == 429
            assert len(calls) == 1
    asyncio.run(run())


def test_prompt_helper_idea_and_settings():
    from uuid import uuid4
    from desktop.media_pilot import prompt_spec,prompt_answer
    request={"request_id":str(uuid4()),"model":"pvideo","idea":"Енот сварщик, робот VELIA ROBOTICS, реалистично",
             "settings":{"duration":10,"resolution":"1080p","fps":24,"source":True,"scene_audio":True}}
    spec=prompt_spec(request)
    assert spec["id"].startswith("prompt-") and spec["reserve"]==2000
    assert "unseen first frame" in spec["messages"][0]["content"]
    assert "VELIA ROBOTICS" in spec["messages"][1]["content"]
    assert "image" not in request["settings"]
    assert prompt_answer("pvideo","A raccoon naturally welding a robot.")=={"prompt":"A raccoon naturally welding a robot."}
    for bad in ({**request,"idea":"my key sk-abcdefghijklmnopqrstuvwxyz012345"}, {**request,"model":"fastwan"},
                {**request,"settings":{**request["settings"],"duration":20}},
                {**request,"settings":{**request["settings"],"source_image":"abc"}}, {**request,"idea":"a"*1801}):
        with pytest.raises(PilotError):
            prompt_spec(bad)
    music={**request,"model":"music","settings":{"duration":30,"instrumental":True}}
    assert "ORIGINAL composition" in prompt_spec(music)["messages"][0]["content"]
    assert prompt_answer("music",'{"genre":"jazz","mood":"calm","theme":"nature"}')["genre"]=="jazz"
    for out in ('{"genre":"unknown","mood":"calm","theme":"nature"}','{"genre":"jazz","mood":"calm","theme":"nature","lyrics":"x"}'):
        with pytest.raises(PilotError):
            prompt_answer("music",out)
    with pytest.raises(PilotError):
        prompt_answer("pvideo","x"*801)


def test_prompt_helper_owner_request_only(tmp_path):
    from uuid import uuid4
    from desktop.media_pilot import PROMPT_PATH
    async def run():
        calls=[]
        async def owner(request):
            return SimpleNamespace(user_id=1,owner_console=True) if request.headers.get("Owner")=="yes" else None
        class Provider:
            async def improve_prompt(self,spec):
                calls.append(spec)
                return {"prompt":"A natural raccoon in a robotics workshop.","actual_cost":100,"estimated_cost":None},100
            async def generate_studio(self,spec):
                raise AssertionError("Prompt help must not generate media.")
        app=web.Application()
        setup_media_pilot(app,db=db(tmp_path),owner_session=owner,same_origin=lambda r:r.headers.get("X-Velia-Request")=="1",provider=Provider())
        async with TestClient(TestServer(app)) as client:
            h={"Owner":"yes","X-Velia-Request":"1"}
            request={"request_id":str(uuid4()),"model":"ming","idea":"Енот, завод роботов", "settings":{}}
            assert (await client.post(PROMPT_PATH,json=request)).status==404
            assert (await client.post(PROMPT_PATH,headers={"Owner":"yes"},json=request)).status==403
            assert not calls
            state=await (await client.get(PATH,headers=h)).json()
            assert state["prompt_available"] is True
            response=await client.post(PROMPT_PATH,headers=h,json=request)
            assert response.status==200 and "raccoon" in (await response.json())["prompt"]
            assert (await client.post(PROMPT_PATH,headers=h,json=request)).status==409
            state=await (await client.get(PATH,headers=h)).json()
            assert len(calls)==1 and state["jobs"][0]["actual"]==100 and state["reserved"]==2000
    asyncio.run(run())


def test_prompt_helper_uses_one_normal_flash_text_request(monkeypatch):
    import json
    from uuid import uuid4
    from desktop.media_pilot import prompt_spec
    for k,v in {"VELIA_FREE_API_TIERS_ENABLED":"1","VELIA_FLASH_TIER_ROUTING_ENABLED":"1",
                "VELIA_FLASH_TEXT_PROVIDER":"deepinfra","VELIA_FLASH_DEEPINFRA_API_KEY":"fake-prompt-api-key"}.items():
        monkeypatch.setenv(k,v)
    calls=[]
    class Response:
        status=200;content_length=None
        def __init__(self):self.content=self
        async def __aenter__(self):return self
        async def __aexit__(self,*_):pass
        async def iter_chunked(self,_):
            yield json.dumps({"choices":[{"finish_reason":"stop","message":{"content":"A lifelike raccoon beside a robot."}}],
                              "usage":{"prompt_tokens":200,"completion_tokens":20}}).encode()
    class Client:
        def post(self,url,**kw):
            calls.append(url)
            assert url=="https://api.deepinfra.com/v1/openai/chat/completions"
            assert kw["allow_redirects"] is False
            body=kw["json"]
            assert body["model"]=="deepseek-ai/DeepSeek-V4.1-Flash-1214"
            assert body["reasoning_effort"]=="none" and body["max_tokens"]==600 and body["stream"] is False
            assert "tools" not in body
            return Response()
    async def run():
        spec=prompt_spec({"request_id":str(uuid4()),"model":"ming","idea":"Raccoon robot factory","settings":{}})
        result,cost=await DeepInfraPilot(Client(),"unused").improve_prompt(spec)
        assert result["prompt"]=="A lifelike raccoon beside a robot." and cost is None
        assert result["estimated_cost"]==26 and result["actual_cost"] is None
        assert len(calls)==1
    asyncio.run(run())


def test_music_prompt_original_descriptors_only():
    from uuid import uuid4
    from desktop.media_pilot import studio_spec
    request={"request_id":str(uuid4()),"model":"music","genre":"electronic","mood":"dreamy",
             "theme":"night","duration":60,"instrumental":False}
    idea="Dark atmospheric electronic rock, seductive nocturnal mood, deep pulsing synth bass, crisp electronic drums, shimmering textures and expressive male vocals. Gradually building into an emotionally powerful chorus. Themes of attraction, vulnerability and desire. Modern cinematic production."
    spec=studio_spec({**request,"description":idea})
    assert spec["estimate"]==60000 and spec["reserve"]==120000
    assert all(t in spec["prompt"] for t in ("electronic rock","dark nocturnal","sensual intimate","deep rounded bass","layered synthesizers","crisp electronic percussion","expressive male vocal","expansive original chorus","cinematic production","newly composed melodies"))
    assert idea not in spec["prompt"]
    rus=studio_spec({**request,"description":"Мрачный электронный рок, синтезаторы, пульсирующий бас, мужской вокал, нарастающая динамика, мощный припев"})
    assert "electronic rock" in rus["prompt"] and "expressive male vocal" in rus["prompt"]
    instrumental=studio_spec({**request,"instrumental":True,"description":idea})
    assert "male vocal" not in instrumental["prompt"] and "Instrumental only" in instrumental["prompt"]
    for invalid in ("copy the same melody, synth bass", "Скопируй припев, бас", "x"*1801, "unknown", None):
        with pytest.raises(PilotError):
            studio_spec({**request,"description":invalid})
    assert "madeup_title_and_artist" not in studio_spec({**request,"description":"Dark bass madeup_title_and_artist"})["prompt"]
    assert studio_spec(request)["estimate"]==spec["estimate"]


def test_music_vocal_language_and_western_production():
    import json
    from uuid import uuid4
    from desktop.media_pilot import studio_spec
    raw=b"ID3"+b"fixture-only-not-a-real-song"
    request={"request_id":str(uuid4()),"model":"music","genre":"electronic","mood":"dreamy",
             "theme":"night","duration":60,"instrumental":False,"description":"Dark electronic rock, bass, expressive male vocals",
             "language":"en","arrangement":"western"}
    spec=studio_spec(request)
    assert spec["language_code"]=="en" and spec["guidance_scale"]==10
    assert "only in English" in spec["prompt"] and "Contemporary Western" in spec["prompt"]
    assert spec["estimate"]==60000 and spec["reserve"]==120000
    other=studio_spec({**request,"language":"ru","arrangement":"auto"})
    assert other["language_code"]=="ru" and other["guidance_scale"]==7 and "only in Russian" in other["prompt"]
    for patch in ({"language":"nonexistent"},{"language":[]},{"arrangement":"arbitrary"},{"arrangement":None}):
        with pytest.raises(PilotError):
            studio_spec({**request,**patch})
    class Response:
        status=200;content_length=None
        def __init__(self,body):self.body=body;self.content=self
        async def __aenter__(self):return self
        async def __aexit__(self,*_):pass
        async def iter_chunked(self,_):yield self.body
    calls=[]
    class Client:
        def post(self,url,**kw):
            assert url.endswith("/ACE-Step/acestep-v15-xl-sft")
            calls.append(kw["json"])
            assert kw["allow_redirects"] is False
            return Response(json.dumps({"audio":"data:audio/mpeg;base64,"+base64.b64encode(raw).decode(),
                "output_format":"mp3","duration_seconds":60,"inference_status":{"cost":0.06}}).encode())
    async def run():
        p=DeepInfraPilot(Client(),"fixture-key")
        assert await p.generate_studio(spec)==(raw,"audio/mpeg",60000)
        assert calls[0]["language_code"]=="en" and calls[0]["guidance_scale"]==10
        assert calls[0]["lyrics"]=="" and calls[0]["instrumental"] is False and calls[0]["think"] is True
        assert "input_audio" not in calls[0] and "negative_prompt" not in calls[0]
        await p.generate_studio(studio_spec({**request,"instrumental":True}))
        assert "language_code" not in calls[1] and calls[1]["instrumental"] is True
    asyncio.run(run())

@pytest.mark.parametrize("seconds", [30,60,120,180,240,300])
def test_music_duration_cost_and_prompt_helper(seconds):
    from uuid import uuid4
    from desktop.media_pilot import studio_spec, prompt_spec, MUSIC_OPTIONS
    req={"request_id":str(uuid4()),"model":"music","genre":"rock","mood":"dramatic",
         "theme":"night","duration":seconds,"instrumental":False,"language":"en","arrangement":"western"}
    spec=studio_spec(req)
    expected={"duration":seconds,"estimate":seconds*1000,"reserve":seconds*2000}
    assert expected in MUSIC_OPTIONS
    assert {k:spec[k] for k in expected}==expected
    assert spec["language_code"]=="en" and spec["guidance_scale"]==10
    assert prompt_spec({"request_id":str(uuid4()),"model":"music","idea":"Electronic rock",
        "settings":{"duration":seconds,"instrumental":False}})["model"]=="music"

def test_extended_music_provider_and_owner_route(tmp_path):
    import json
    from uuid import uuid4
    from desktop.media_pilot import MAX_AUDIO, MAX_LONG_AUDIO, LONG_MUSIC_TIMEOUT, audio_data, MUSIC_OPTIONS
    # Mock MP3-shaped data exercises the old size cap without any actual musical material.
    raw=b"ID3"+b"x"*(MAX_AUDIO+1)
    encoded=base64.b64encode(raw).decode()
    with pytest.raises(PilotError):
        audio_data(encoded)
    assert audio_data(encoded,MAX_LONG_AUDIO)==raw
    class Response:
        status=200;content_length=None
        def __init__(self,body):self.body=body;self.content=self
        async def __aenter__(self):return self
        async def __aexit__(self,*_):pass
        async def iter_chunked(self,_):yield self.body
    class Client:
        def post(self,url,**kw):
            assert kw["json"]["duration"]==300
            assert kw["json"]["language_code"]=="en" and kw["json"]["guidance_scale"]==10
            assert kw["timeout"].total==LONG_MUSIC_TIMEOUT
            return Response(json.dumps({"audio":encoded,"output_format":"mp3",
                "duration_seconds":300,"inference_status":{"cost":0.3}}).encode())
    async def run():
        async def owner(request):
            return SimpleNamespace(user_id=1,owner_console=True) if request.headers.get("Owner")=="yes" else None
        app=web.Application()
        setup_media_pilot(app,db=db(tmp_path),owner_session=owner,
            same_origin=lambda r:True,provider=DeepInfraPilot(Client(),"fixture"))
        async with TestClient(TestServer(app)) as client:
            headers={"Owner":"yes"}
            meta=await (await client.get(PATH,headers=headers)).json()
            assert meta["music_durations"]==[30,60,120,180,240,300]
            assert meta["music_options"]==MUSIC_OPTIONS
            req={"request_id":str(uuid4()),"model":"music","genre":"rock","mood":"dramatic",
                 "theme":"night","duration":300,"instrumental":False,"language":"en","arrangement":"western"}
            result=await client.post(PATH,json=req,headers=headers)
            assert result.status==200 and await result.read()==raw
            meta=await (await client.get(PATH,headers=headers)).json()
            assert meta["jobs"][0]["reserved"]==600000 and meta["jobs"][0]["actual"]==300000
            assert (await client.post(PATH,json=req,headers=headers)).status==409
    asyncio.run(run())

def test_emotional_music_arc_reaches_payoff_before_ending():
    from uuid import uuid4
    from desktop.media_pilot import studio_spec
    req={"request_id":str(uuid4()),"model":"music","genre":"rock","mood":"dramatic",
         "theme":"hope","duration":180,"instrumental":False,"language":"en","arrangement":"western",
         "structure":"emotional","ending":"fade",
         "description":"Dark electronic rock, punchy drums, distorted electric guitars, expressive male English vocals, climax, bridge, gentle outro, layered harmonies."}
    spec=studio_spec(req)
    prompt=spec["prompt"]
    assert "by the first third" in prompt and "final quarter" in prompt
    assert "Do not spend the entire track building up" in prompt
    assert "approximately 15 seconds" in prompt and "decay naturally into silence" in prompt
    assert "only in English" in prompt and "expressive male vocal" in prompt
    assert "powerful overdriven guitar textures" in prompt and "punchy drums with a strong backbeat" in prompt
    assert "calm gentle mood" not in prompt
    assert (spec["estimate"],spec["reserve"])==(180000,360000)
    instr=studio_spec({**req,"instrumental":True})
    assert "instrumental main theme" in instr["prompt"] and "expanded main theme" in instr["prompt"]
    assert "male vocal" not in instr["prompt"] and "layered vocal harmonies" not in instr["prompt"]
    short=studio_spec({**req,"duration":30})
    assert "Compact emotional arc" in short["prompt"] and "approximately 4 seconds" in short["prompt"]
    drive=studio_spec({**req,"structure":"driving","ending":"resolved"})
    assert "strong rhythmic groove" in drive["prompt"] and "resolved final phrase" in drive["prompt"]
    for bad in ({"structure":"random arbitrary melody"},{"structure":[]},{"ending":False},{"ending":"random"}):
        with pytest.raises(PilotError,match="invalid_music_settings"):
            studio_spec({**req,**bad})
    assert "Structure and ending take priority" not in studio_spec({**req,"structure":"auto","ending":"auto"})["prompt"]
    # A selected arc is not a route to accepting requests to copy an existing melody.
    with pytest.raises(PilotError,match="original_music_only"):
        studio_spec({**req,"description":"Copy the same melody, dark bass"})

def test_director_requires_fixed_count_and_valid_storyboard():
    from uuid import uuid4
    import json
    from desktop.media_pilot import prompt_spec,prompt_answer,PilotError,DIRECTOR_RESERVE,DIRECTOR_MAX_TOKENS
    req={"request_id":str(uuid4()),"model":"director","idea":"A cinematic sunrise over a peaceful lake","settings":{"shot_count":2}}
    result=prompt_spec(req)
    assert result["reserve"]==DIRECTOR_RESERVE and result["max_tokens"]==DIRECTOR_MAX_TOKENS
    assert result["shot_count"]==2
    assert "ORIGINAL" in result["messages"][0]["content"]
    for bad in ({"shot_count":1},{"shot_count":6},{"shot_count":True},{"shot_count":2,"url":"https://evil.example"}):
        with pytest.raises(PilotError): prompt_spec({**req,"settings":bad})
    plan={"title":"A quiet sunrise","script":"The camera moves across a quiet lake with reflections.","shots":[{"title":"Opening shot","image_prompt":"Sunrise above a peaceful lake","video_prompt":"Slow dolly towards the lake","duration":5},{"title":"Final shot","image_prompt":"Warm orange sky and trees","video_prompt":"Pull back gently into wide view","duration":10}],"music":{"description":"Ambient piano, strings and gentle mood","genre":"ambient","mood":"calm","theme":"nature"}}
    assert prompt_answer("director",json.dumps(plan))==plan
    for bad in ({**plan,"url":"https://evil.example"},{**plan,"shots":[]},{**plan,"music":{**plan["music"],"genre":[]}}, {**plan,"shots":[{**plan["shots"][0],"duration":30},plan["shots"][1]]}):
        with pytest.raises(PilotError): prompt_answer("director",json.dumps(bad))


def test_music_advanced_controls_and_original_lyrics():
    import json
    from uuid import uuid4
    from desktop.media_pilot import studio_spec
    raw=b"ID3"+b"original-mock-audio-data"
    lyrics="[verse]\nMorning finds my empty windows\n[chorus]\nI will rise into the day"
    request={"request_id":str(uuid4()),"model":"music","genre":"electronic","mood":"dramatic",
             "theme":"hope","duration":180,"instrumental":False,"language":"ru",
             "description":"Original electronic rock, male vocals, hopeful mood.",
             "tempo":112,"vocal":"powerful_female","instruments":["bass","synth"],
             "lyrics":lyrics,"lyrics_original":True}
    spec=studio_spec(request)
    assert "112 BPM" in spec["prompt"] and "powerful female vocals" in spec["prompt"]
    assert "expressive male vocal" not in spec["prompt"]
    assert "Featured instruments: deep bass, layered synthesizers" in spec["prompt"]
    assert lyrics not in spec["prompt"] and spec["lyrics"]==lyrics
    assert "only in Russian" not in spec["prompt"]
    assert (spec["estimate"],spec["reserve"])==(180000,360000)
    for patch in ({"tempo":True},{"tempo":301},{"tempo":"120"},{"vocal":"artist"},
                  {"instruments":["artist"]},{"instruments":["bass","bass"]},
                  {"instruments":["bass","guitar","drums","piano","strings"]},
                  {"lyrics_original":False},{"lyrics":"[imitate artist]\nWords"},
                  {"lyrics":"[verse]\n[chorus]"},{"lyrics":"x"*4001},
                  {"lyrics":""},{"instrumental":True}):
        with pytest.raises(PilotError,match="invalid_music_settings"):
            studio_spec({**request,**patch})
    class Response:
        status=200;content_length=None
        def __init__(self,body):self.body=body;self.content=self
        async def __aenter__(self):return self
        async def __aexit__(self,*_):pass
        async def iter_chunked(self,_):yield self.body
    calls=[]
    class Client:
        def post(self,url,**kw):
            calls.append(kw["json"])
            return Response(json.dumps({"audio":"data:audio/mpeg;base64,"+base64.b64encode(raw).decode(),
                "output_format":"mp3","duration_seconds":180,"inference_status":{"cost":0.18}}).encode())
    async def run():
        p=DeepInfraPilot(Client(),"fixture-key")
        assert await p.generate_studio(spec)==(raw,"audio/mpeg",180000)
        assert calls[0]["lyrics"]==lyrics and calls[0]["bpm"]==112
        assert "language_code" not in calls[0] and calls[0]["think"] is True
        assert "input_audio" not in calls[0]
        automatic=studio_spec({**request,"lyrics":"","lyrics_original":False,"tempo":None})
        await p.generate_studio(automatic)
        assert calls[1]["lyrics"]=="" and calls[1]["language_code"]=="ru" and "bpm" not in calls[1]
    asyncio.run(run())


def test_private_studio_workspace_assets_and_owner_namespace(tmp_path):
    import re
    from desktop.media_pilot import STUDIO_SCRIPTS
    async def run():
        async def owner(request):
            uid=request.headers.get("Owner")
            return SimpleNamespace(user_id=int(uid),owner_console=True) if uid in ("1","2") else None
        app=web.Application()
        setup_media_pilot(app,db=db(tmp_path),owner_session=owner,same_origin=lambda r:True,provider=None)
        async with TestClient(TestServer(app)) as client:
            scopes=[]
            for uid in ("1","2"):
                response=await client.get("/media-lab",headers={"Owner":uid})
                assert response.status==200
                body=await response.text()
                nonce=re.search(r"script-src 'nonce-([^']+)'",response.headers["Content-Security-Policy"]).group(1)
                scope=re.search(r'data-namespace="([a-f0-9]{64})"',body).group(1)
                scopes.append(scope)
                for name in STUDIO_SCRIPTS:
                    assert f'<script nonce="{nonce}" src="{PATH}/assets/{name}" defer></script>' in body
                    page_asset=await client.get(PATH+"/assets/"+name,headers={"Owner":uid})
                    assert page_asset.status==200 and "application/javascript" in page_asset.headers["Content-Type"]
                    assert "no-store" in page_asset.headers["Cache-Control"]
                    assert len(await page_asset.read())>100
            assert scopes[0]!=scopes[1]
            assert (await client.get("/media-lab")).status==404
            for name in STUDIO_SCRIPTS:
                assert (await client.get(PATH+"/assets/"+name)).status==404
            assert (await client.get(PATH+"/assets/index.html",headers={"Owner":"1"})).status==404
    asyncio.run(run())


def test_music_repaint_owner_provenance_reserve_and_variants(tmp_path):
    import hashlib
    from uuid import uuid4
    original=b"ID3"+b"fixture original media only"
    edited=b"ID3"+b"fixture changed media only"
    digest=hashlib.sha256(original).hexdigest()
    endpoint=PATH+"/music-repaint"
    class Provider:
        calls=[]
        async def generate_studio(self,spec):
            self.calls.append(spec)
            return (edited if spec.get("repaint") else original),"audio/mpeg",60000
    async def run():
        async def owner(request):
            return SimpleNamespace(user_id=int(request.headers["Owner"]),owner_console=True) if "Owner" in request.headers else None
        app=web.Application(); provider=Provider()
        setup_media_pilot(app,db=db(tmp_path),owner_session=owner,same_origin=lambda r:r.headers.get("X-Velia-Request")=="1",provider=provider)
        async with TestClient(TestServer(app)) as client:
            h={"Owner":"1","X-Velia-Request":"1"}
            q=endpoint+"?digest="+digest
            assert (await client.get(q)).status==404
            assert (await client.get(q,headers=h)).status==404
            generation={"request_id":str(uuid4()),"model":"music","genre":"rock","mood":"dramatic","theme":"hope","duration":60,"instrumental":True}
            r=await client.post(PATH,json=generation,headers=h)
            assert r.status==200 and await r.read()==original
            quote=await (await client.get(q,headers=h)).json()
            assert quote=={"duration":60,"instrumental":True,"estimate":60000,"reserve":120000}
            assert (await client.get(q,headers={"Owner":"2"})).status==404
            data={"request_id":str(uuid4()),"confirmed":True,"confirmed_reserve":120000,"start":5,"end":20,"description":"expressive piano, deep bass",
                  "input_audio":"data:audio/mpeg;base64,"+base64.b64encode(original).decode()}
            assert (await client.post(endpoint,json=data,headers={"Owner":"1"})).status==403
            for patch in ({"confirmed":False},{"confirmed_reserve":15000},{"end":61},{"start":True},{"start":0,"end":60},{"description":"copy exact melody"},
                          {"input_audio":"https://example.com/audio.mp3"},{"input_audio":base64.b64encode(b"ID3"+b"unregistered fake media").decode()}):
                assert (await client.post(endpoint,json={**data,**patch},headers=h)).status>=400
            assert len(provider.calls)==1
            r=await client.post(endpoint,json=data,headers=h)
            assert r.status==200 and await r.read()==edited
            spec=provider.calls[-1]
            assert spec["repaint"] is True and spec["input_audio"]==original and (spec["start"],spec["end"])==(5,20)
            assert spec["estimate"]==60000 and spec["reserve"]==120000
            assert (await client.get(q,headers=h)).status==200
            assert (await client.get(endpoint+"?digest="+hashlib.sha256(edited).hexdigest(),headers=h)).status==200
    asyncio.run(run())


def test_music_repaint_provider_multipart_binary():
    import json
    raw=b"ID3"+b"fixture original media"
    out=b"ID3"+b"fixture changed media"
    class Response:
        status=200;content_length=None
        def __init__(self,body):self.body=body;self.content=self
        async def __aenter__(self):return self
        async def __aexit__(self,*_):pass
        async def iter_chunked(self,_):yield self.body
    class Client:
        def post(self,url,**kw):
            assert "json" not in kw
            fields={field[0]["name"]:field[2] for field in kw["data"]._fields}
            assert fields["input_audio"]==raw and fields["task"]=="repaint"
            assert fields["repaint_start"]=="5" and fields["repaint_end"]=="20"
            assert fields["duration"]=="60" and "reference_audio" not in fields
            assert kw["allow_redirects"] is False
            return Response(json.dumps({"audio":"data:audio/mpeg;base64,"+base64.b64encode(out).decode(),
                "output_format":"mp3","duration_seconds":60,"inference_status":{"cost":0.06}}).encode())
    async def run():
        spec={"key":"music","model":"ACE-Step/acestep-v15-xl-sft","kind":"music","duration":60,"prompt":"original music",
              "instrumental":True,"reserve":120000,"repaint":True,"input_audio":raw,"start":5,"end":20}
        assert await DeepInfraPilot(Client(),"fixture").generate_studio(spec)==(out,"audio/mpeg",60000)
    asyncio.run(run())


def test_image_reference_and_transparency_owner_route(tmp_path):
    import json
    from uuid import uuid4
    from PIL import Image
    from io import BytesIO
    from desktop.media_pilot import studio_spec
    def rgba_fixture():
        im=Image.new('RGBA',(256,256),(120,90,10,255))
        im.putpixel((0,0),(1,2,3,0))
        out=BytesIO();im.save(out,format='PNG')
        return 'data:image/png;base64,'+base64.b64encode(out.getvalue()).decode()
    class Response:
        status=200;content_length=None
        def __init__(self,payload): self.payload=payload;self.content=self
        async def __aenter__(self):return self
        async def __aexit__(self,*_):pass
        async def iter_chunked(self,_):yield self.payload
    class Client:
        def __init__(self):self.calls=[]
        def post(self,url,**kw):
            self.calls.append((url,kw))
            return Response(json.dumps({'images':[rgba_fixture()],'nsfw_content_detected':[False],'inference_status':{'cost':0.008}}).encode())
    async def run():
        async def owner(r):return SimpleNamespace(user_id=1,owner_console=True) if r.headers.get('Owner')=='yes' else None
        fake=Client();app=web.Application()
        setup_media_pilot(app,db=db(tmp_path),owner_session=owner,same_origin=lambda r:r.headers.get('Origin')=='https://velia.test',provider=DeepInfraPilot(fake,'fixture'))
        headers={'Owner':'yes','Origin':'https://velia.test'}
        data={'request_id':str(uuid4()),'model':'pimage','prompt':'Combine these references in a new scene', 'reference_images':[rgba_fixture()]+[source_fixture()]*9,'transparent_background':True}
        async with TestClient(TestServer(app)) as client:
            assert (await client.post(PATH,json=data)).status==404
            for patch in ({'reference_images':[]},{'reference_images':[source_fixture()]*11},{'reference_images':['https://example.com/secret.png']},{'reference_images':[source_fixture(),None]},{'reference_images':[source_fixture()]*9+['x'*5_600_000]},{'transparent_background':1},{'model':'ming'}):
                with pytest.raises(PilotError):studio_spec({**data,**patch})
            assert (await client.post(PATH,json={**data,'reference_images':['https://example.com/file.png']},headers=headers)).status==400
            meta=await (await client.get(PATH,headers=headers)).json()
            assert meta['reserved']==0 and not fake.calls
            assert meta['image_reference_option']['max_references']==10
            assert meta['image_reference_option']['estimate']==8000
            response=await client.post(PATH,json=data,headers=headers)
            assert response.status==200 and response.content_type=='image/png'
            with Image.open(BytesIO(await response.read())) as im:assert im.getpixel((0,0))==(1,2,3,0)
            url,call=fake.calls[0]
            assert url.endswith('/v1/inference/PrunaAI/p-image-2')
            payload=call['json']
            assert payload['background']=='transparent' and payload['megapixels']==1 and payload['aspect_ratio']=='1:1' and payload['mode']=='quality'
            assert payload['output_format']=='png' and payload['enable_safety_filter'] and payload['enable_copyright_filter']
            assert len(payload['images'])==10
            raw,_=image_data(payload['images'][0]);assert Image.open(BytesIO(raw)).getpixel((0,0))==(1,2,3,0)
            raw,_=image_data(payload['images'][1]);assert b'private metadata' not in raw
            assert (await client.post(PATH,json=data,headers=headers)).status==409
            status=await (await client.get(PATH,headers=headers)).json()
            assert status['reserved']==30000 and status['jobs'][0]['actual']==8000 and len(fake.calls)==1
            assert 'reference_images' not in str(status)
    asyncio.run(run())


def test_video_aspect_explicit_route_and_provider_payload():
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
        def __init__(self):self.calls=[]
        def post(self,url,**kw):
            self.calls.append(kw['json'])
            return Response(json.dumps({'video_url':'https://api.pruna.ai/v1/predictions/delivery/test/output.mp4','inference_status':{'cost':0.1}}).encode())
        def get(self,url,**kw):return Response(b'\x00\x00\x00\x18ftypisomfixture')
    async def run():
        base={'request_id':str(uuid4()),'model':'pvideo','prompt':'Continue motion from the last frame','aspect_ratio':'9:16'}
        fake=Client();p=DeepInfraPilot(fake,'fixture')
        await p.generate_studio(studio_spec(base))
        assert fake.calls[-1]['aspect_ratio']=='9:16' and fake.calls[-1]['duration']==5
        await p.generate_studio(studio_spec({**base,'source_image':mask_fixture((288,512))}))
        assert 'aspect_ratio' not in fake.calls[-1] and 'image' in fake.calls[-1]
        assert studio_spec({**base,'aspect_ratio':'16:9','source_image':mask_fixture((512,288))})['estimate']==100000
        for update in ({'aspect_ratio':'1:1'},{'aspect_ratio':[]},{'model':'fastwan'},{'source_image':mask_fixture((512,288))}):
            with pytest.raises(PilotError):studio_spec({**base,**update})
        with pytest.raises(PilotError,match='invalid_source_aspect_ratio'):studio_spec({**base,'source_image':source_fixture()})
    asyncio.run(run())


def test_native_transparency_missing_fails_closed():
    from desktop.media_pilot import validate_native_image
    raw,mime=image_data(mask_fixture())
    with pytest.raises(PilotError,match='invalid_image_result'):validate_native_image(raw,mime,True)
    assert validate_native_image(raw,mime,False).startswith(b'\x89PNG')


@pytest.mark.parametrize('aspect_ratio,size',[('1:1',(512,512)),('9:16',(576,1024)),('16:9',(1024,576))])
def test_pimage_explicit_aspect_native_provider(aspect_ratio,size):
    import json
    from uuid import uuid4
    from desktop.media_pilot import studio_spec,validate_native_image
    class Response:
        status=200;content_length=None
        def __init__(self,body):self.body=body;self.content=self
        async def __aenter__(self):return self
        async def __aexit__(self,*_):pass
        async def iter_chunked(self,_):yield self.body
    class Client:
        def post(self,url,**kw):
            assert url.endswith('/v1/inference/PrunaAI/p-image-2')
            p=kw['json'];assert p['aspect_ratio']==aspect_ratio and p['megapixels']==1
            return Response(json.dumps({'images':[mask_fixture(size)],'nsfw_content_detected':[False],'inference_status':{'cost':.008}}).encode())
    payload={'request_id':str(uuid4()),'model':'pimage','prompt':'Create a first frame','aspect_ratio':aspect_ratio}
    spec=studio_spec(payload)
    assert spec['estimate']==8000 and spec['reserve']==30000
    raw,mime,cost=asyncio.run(DeepInfraPilot(Client(),'fixture').generate_studio(spec))
    assert mime=='image/png' and cost==8000
    wrong=mask_fixture((512,512) if aspect_ratio!='1:1' else (576,1024))
    with pytest.raises(PilotError,match='invalid_image_result'):validate_native_image(image_data(wrong)[0],'image/png',False,aspect_ratio)
    for patch in ({'aspect_ratio':'4:3'},{'aspect_ratio':None},{'model':'ming'}):
        with pytest.raises(PilotError):studio_spec({**payload,**patch})


def test_draft_catalog_exact_pricing_and_quote_guard():
    from uuid import uuid4
    from desktop.media_pilot import studio_spec,VIDEO_DRAFT_OPTIONS,VIDEO_OPTIONS
    base={"request_id":str(uuid4()),"model":"pvideo","prompt":"Gentle waves"}
    assert len(VIDEO_DRAFT_OPTIONS)==8
    for option in VIDEO_DRAFT_OPTIONS:
        selection={k:option[k] for k in ("duration","resolution","fps")}
        standard=studio_spec({**base,**selection})
        draft=studio_spec({**base,**selection,"draft":True})
        assert standard["draft"] is False and draft["draft"] is True
        assert standard["estimate"]==draft["estimate"]*4 and standard["reserve"]==draft["reserve"]*4
        assert option["estimate"]==draft["estimate"] and option["reserve"]==draft["reserve"]
        assert studio_spec({**base,**selection,"draft":True,
            "confirmed_estimate":option["estimate"],"confirmed_reserve":option["reserve"]})==draft
    assert len(VIDEO_OPTIONS)==9 and all("draft" not in option for option in VIDEO_OPTIONS)
    for extra in ({"draft":"true"},{"draft":1},{"draft":None},{"model":"fastwan","draft":True},
                  {"model":"fastwan","draft":False},{"model":"pimage","draft":True},
                  {"confirmed_estimate":25000},{"confirmed_reserve":50000},
                  {"draft":True,"confirmed_estimate":100000,"confirmed_reserve":200000},
                  {"confirmed_estimate":100000.0,"confirmed_reserve":200000}):
        with pytest.raises(PilotError):
            studio_spec({**base,**extra})
    assert studio_spec({**base,"model":"pimage","confirmed_estimate":8000,"confirmed_reserve":30000})["estimate"]==8000
    with pytest.raises(PilotError,match="quote_changed"):
        studio_spec({**base,"model":"pimage","confirmed_estimate":8000,"confirmed_reserve":20000})


def test_pvideo_draft_route_reservation_and_provider_flag(tmp_path):
    import json
    from uuid import uuid4
    class Response:
        status=200;content_length=None
        def __init__(self,raw):self.raw=raw;self.content=self
        async def __aenter__(self):return self
        async def __aexit__(self,*_):pass
        async def iter_chunked(self,_):yield self.raw
    class Client:
        def __init__(self):self.flags=[]
        def post(self,url,**kwargs):
            p=kwargs["json"]
            assert url=="https://api.deepinfra.com/v1/inference/PrunaAI/p-video"
            assert (p["duration"],p["resolution"],p["fps"],p["save_audio"])==(10,"1080p",24,False)
            assert kwargs["allow_redirects"] is False
            self.flags.append(p["draft"])
            return Response(json.dumps({"video_url":"/model/inference/fixture.mp4",
              "inference_status":{"cost":0.10 if p["draft"] else 0.40}}).encode())
        def get(self,url,**kwargs):
            assert kwargs["allow_redirects"] is False
            return Response(b"\x00\x00\x00\x18ftypisomfixture")
    async def run():
        async def owner(r):return SimpleNamespace(user_id=1,owner_console=True) if r.headers.get("Owner")=="yes" else None
        provider=Client()
        app=web.Application()
        setup_media_pilot(app,db=db(tmp_path),owner_session=owner,
            same_origin=lambda r:r.headers.get("X-Velia-Request")=="1",provider=DeepInfraPilot(provider,"fake"))
        async with TestClient(TestServer(app)) as client:
            h={"Owner":"yes","X-Velia-Request":"1"}
            draft={"request_id":str(uuid4()),"model":"pvideo","prompt":"Gentle waves",
                   "duration":10,"resolution":"1080p","fps":24,"draft":True,
                   "confirmed_estimate":100000,"confirmed_reserve":200000}
            assert (await client.post(PATH,json=draft)).status==404
            assert (await client.post(PATH,headers={"Owner":"yes"},json=draft)).status==403
            assert (await client.post(PATH,headers=h,json={**draft,"confirmed_reserve":1})).status==409
            assert not provider.flags
            meta=await (await client.get(PATH,headers=h)).json()
            assert any(x["draft"] and x["estimate"]==100000 for x in meta["video_draft_options"])
            assert (await client.post(PATH,headers=h,json=draft)).status==200
            assert (await client.post(PATH,headers=h,json=draft)).status==409
            standard={**draft,"request_id":str(uuid4()),"draft":False,"confirmed_estimate":400000,"confirmed_reserve":800000}
            assert (await client.post(PATH,headers=h,json=standard)).status==200
            state=await (await client.get(PATH,headers=h)).json()
            assert state["reserved"]==1000000 and provider.flags==[True,False]
            assert sorted(job["actual"] for job in state["jobs"])==[100000,400000]
    asyncio.run(run())


def test_quality_route_owner_consent_provider_and_budget(tmp_path,monkeypatch,caplog):
    import json
    from uuid import uuid4
    from PIL import Image
    from io import BytesIO
    from desktop.media_pilot import QUALITY_PATH,QUALITY_RESERVE
    for k,v in {"VELIA_FREE_API_TIERS_ENABLED":"1","VELIA_FLASH_TIER_ROUTING_ENABLED":"1",
        "VELIA_FLASH_TEXT_PROVIDER":"deepinfra","VELIA_FLASH_DEEPINFRA_API_KEY":"fake-quality-secret"}.items():
        monkeypatch.setenv(k,v)
    class Response:
        status=200;content_length=None
        def __init__(self,payload):self.payload=payload;self.content=self
        async def __aenter__(self):return self
        async def __aexit__(self,*_):pass
        async def iter_chunked(self,_):yield self.payload
    class Client:
        def __init__(self):self.calls=[];self.output={"consistency":"match","lettering":"uncertain","artifacts":"difference"};self.cost=.0001
        def post(self,url,**kwargs):
            self.calls.append(url)
            assert url=="https://api.deepinfra.com/v1/openai/chat/completions"
            assert kwargs["allow_redirects"] is False
            body=kwargs["json"]
            assert body["model"]=="deepseek-ai/DeepSeek-V4.1-Flash-1214" and body["max_tokens"]==150
            assert body["reasoning_effort"]=="none" and body["stream"] is False and "tools" not in body
            assert len(body["messages"])==2
            images=[p["image_url"]["url"] for p in body["messages"][1]["content"] if p["type"]=="image_url"]
            assert len(images)==2
            for data in images:
                assert data.startswith("data:image/jpeg;base64,")
                with Image.open(BytesIO(base64.b64decode(data.split(",")[1]))) as im:
                    assert max(im.size)<=768 and not im.getexif()
            return Response(json.dumps({"choices":[{"finish_reason":"stop","message":{"content":json.dumps(self.output)}}],
                "inference_status":{"cost":self.cost},"usage":{"prompt_tokens":900,"completion_tokens":40}}).encode())
    async def run():
        async def owner(r):return SimpleNamespace(user_id=1,owner_console=True) if r.headers.get("Owner")=="yes" else None
        fake=Client();app=web.Application()
        setup_media_pilot(app,db=db(tmp_path),owner_session=owner,
            same_origin=lambda r:r.headers.get("X-Velia-Request")=="1",provider=DeepInfraPilot(fake,"fake"))
        webp=BytesIO();Image.new("RGB",(1000,1000),"red").save(webp,format="WEBP")
        data={"request_id":str(uuid4()),"reference_image":mask_fixture((1024,1024)),
            "result_image":"data:image/webp;base64,"+base64.b64encode(webp.getvalue()).decode(),
            "consent":True,"confirmed_reserve":QUALITY_RESERVE}
        async with TestClient(TestServer(app)) as client:
            h={"Owner":"yes","X-Velia-Request":"1"}
            assert (await client.post(QUALITY_PATH,json=data)).status==404
            assert (await client.post(QUALITY_PATH,headers={"Owner":"yes"},json=data)).status==403
            assert (await client.post(QUALITY_PATH,headers=h,json={**data,"consent":False})).status==403
            assert (await client.post(QUALITY_PATH,headers=h,json={**data,"consent":1})).status==403
            assert (await client.post(QUALITY_PATH,headers=h,json={**data,"confirmed_reserve":1})).status==409
            assert (await client.post(QUALITY_PATH,headers=h,json={**data,"reference_image":"https://evil.example/photo"})).status==400
            assert (await client.post(QUALITY_PATH,headers=h,json={**data,"extra":"secret"})).status==400
            assert not fake.calls
            meta=await (await client.get(PATH,headers=h)).json()
            assert meta["quality_available"] and meta["quality_reserve"]==2000 and meta["quality_max_image_bytes"]==1048576
            response=await client.post(QUALITY_PATH,headers=h,json=data)
            assert response.status==200
            out=await response.json()
            assert out["consistency"]["status"]=="match" and out["lettering"]["status"]=="uncertain"
            assert out["artifacts"]["status"]=="difference" and out["actual_cost"]==100 and out["estimated_cost"]==100
            assert (await client.post(QUALITY_PATH,headers=h,json=data)).status==409
            assert len(fake.calls)==1
            # An unexpected output cannot disclose extracted text; settle failure and do not retry.
            fake.output={"consistency":"match","lettering":"extracted-secret-text","artifacts":"difference"}
            response=await client.post(QUALITY_PATH,headers=h,json={**data,"request_id":str(uuid4())})
            assert response.status==502 and (await response.json())["error"]=="invalid_quality_result"
            # Known cost above reserve uses the existing durable safety stop.
            fake.cost=.003
            response=await client.post(QUALITY_PATH,headers=h,json={**data,"request_id":str(uuid4())})
            assert response.status==502 and (await response.json())["error"]=="provider_price_exceeded"
            state=await (await client.get(PATH,headers=h)).json()
            assert state["reserved"]==6000 and state["budget_closed"] and len(fake.calls)==3
            assert (await client.post(QUALITY_PATH,headers=h,json={**data,"request_id":str(uuid4())})).status==429
            assert len(fake.calls)==3 and "fake-quality-secret" not in caplog.text and "extracted-secret-text" not in caplog.text
    asyncio.run(run())

def test_music_clip_director_accepts_only_bounded_aggregate_audio_descriptors():
    from uuid import uuid4
    from desktop.media_pilot import prompt_spec, PilotError
    clip={"seconds":30,"energy":["low","high","medium"],"onsets":42}
    data={"request_id":str(uuid4()),"model":"director","idea":"A sunrise to a city awakening",
          "settings":{"shot_count":4,"clip":clip}}
    spec=prompt_spec(data)
    assert spec["shot_count"]==4
    assert "music-video storyboard" in spec["messages"][0]["content"]
    assert "Silent video generation" in spec["messages"][0]["content"]
    for bad in [{**clip,"audio":"data:audio/wav;base64,AA"}, {**clip,"seconds":46},
                {**clip,"seconds":False},{**clip,"onsets":206},{**clip,"energy":["low"]},
                {**clip,"energy":["low","high",{"lyrics":"secret"}]},None]:
        with pytest.raises(PilotError,match="invalid_prompt_helper"):
            prompt_spec({**data,"settings":{"shot_count":4,"clip":bad}})


def test_full_music_video_chapter_metadata_is_bounded_and_continues_story():
    from uuid import uuid4
    from desktop.media_pilot import prompt_spec, PilotError
    clip={"seconds":44,"energy":["low","high","medium"],"onsets":80}
    data={"request_id":str(uuid4()),"model":"director","idea":"Continue a coherent visual journey",
          "settings":{"shot_count":5,"clip":clip,"chapter":{"index":2,"total":7,"continuity":"The prior scene enters the city."}}}
    spec=prompt_spec(data)
    assert spec["shot_count"]==5
    assert "Do not resolve the overall story yet" in spec["messages"][0]["content"]
    final=prompt_spec({**data,"settings":{**data["settings"],"chapter":{"index":7,"total":7,"continuity":"The final journey begins."}}})
    assert "Resolve the overall story in the last chapter" in final["messages"][0]["content"]
    for bad in [{"index":0,"total":7},{"index":8,"total":7},{"index":1,"total":8},{"index":True,"total":7},{"index":1,"total":1},{"index":1,"total":7,"track":"secret"}]:
        with pytest.raises(PilotError):
            prompt_spec({**data,"settings":{**data["settings"],"chapter":{"continuity":"",**bad}}})


def test_clip_storyboard_accepts_visual_only_json_and_ignores_legacy_music():
    import json
    from uuid import uuid4
    from desktop.media_pilot import prompt_spec, prompt_answer, PilotError
    spec=prompt_spec({"request_id":str(uuid4()),"model":"director","idea":"A city awakens in the rain",
          "settings":{"shot_count":2,"clip":{"seconds":20,"energy":["low","medium","high"],"onsets":10}}})
    assert spec["clip_visual_only"] is True
    assert "No music metadata" in spec["messages"][0]["content"]
    shot={"title":"Opening shot","image_prompt":"Blue neon lights over an empty wet city","video_prompt":"Camera glides along the sidewalk"}
    plan={"title":"A city awakens","script":"A woman discovers a blue light and brings her city back to life.","shots":[shot,shot]}
    result=prompt_answer("director","```json\n"+json.dumps(plan)+"\n```",clip_visual_only=True)
    assert result["music"]["description"]=="Existing soundtrack only"
    assert result["shots"][0]["duration"]==10
    assert prompt_answer("director",json.dumps({**plan,"music":{"genre":"unrecognized"}}),clip_visual_only=True)==result
    with pytest.raises(PilotError):
        prompt_answer("director",json.dumps(plan))
    with pytest.raises(PilotError):
        prompt_answer("director",json.dumps({**plan,"shots":[{**shot,"video_prompt":"https://example.com"},shot]}),clip_visual_only=True)
    with pytest.raises(PilotError):
        prompt_answer("director",json.dumps({**plan,"url":"https://example.com"}),clip_visual_only=True)
