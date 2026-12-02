import asyncio
from types import SimpleNamespace
from uuid import uuid4

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestClient, TestServer

from desktop import studio_image
from desktop.mission_store import MissionStore

PATH = "/web-api/v1/studio-image"
IMAGE_URL = "https://platform-outputs.agnes-ai.space/images/t2i/test.png?signature=example"


def test_agnes_requests_the_single_image_model_and_restricts_output(monkeypatch):
    async def run():
        async def generate(request):
            assert request.headers["Authorization"] == "Bearer fixture"
            assert await request.json() == {
                "model": "agnes-image-2.5-flash", "size": "2K", "ratio": "1:1", "prompt": "Morning light",
            }
            return web.json_response({"data": [{"url": IMAGE_URL}]})

        app = web.Application()
        app.router.add_post("/v1/images/generations", generate)
        async with TestServer(app) as server, ClientSession() as client:
            monkeypatch.setattr(studio_image, "AGNES_API", str(server.make_url("")).rstrip("/"))
            assert await studio_image.AgnesImage(client, "fixture").generate("Morning light") == IMAGE_URL

    asyncio.run(run())
    assert studio_image.image_url("https://platform-outputs.agnes-ai.space.example/image.png") is None
    assert studio_image.image_url("https://platform-outputs.agnes-ai.space/image.svg") is None
    assert studio_image.image_url("http://platform-outputs.agnes-ai.space/image.png") is None


def test_image_background_job_is_idempotent_and_visible_only_to_its_owner(tmp_path):
    async def run():
        calls = []
        allow_completion = asyncio.Event()

        async def generate(prompt):
            calls.append(prompt)
            await allow_completion.wait()
            return IMAGE_URL

        async def session_for(request):
            user = request.headers.get("Test-User")
            return SimpleNamespace(user_id=int(user)) if user else None

        app = web.Application()
        db = MissionStore(sqlite_path=tmp_path / "image-jobs.db", session_key="fixture")
        studio_image.setup_studio_image(app, store=studio_image.StudioImageStore(db), session_for=session_for,
                                        same_origin=lambda request: request.headers.get("Test-Origin") == "allowed",
                                        json_response=lambda data, status=200: web.json_response(data, status=status), provider=SimpleNamespace(generate=generate))
        async with TestClient(TestServer(app)) as client:
            data = {"id": str(uuid4()), "prompt": "Morning light"}
            first = {"Test-User": "11", "Test-Origin": "allowed"}
            second = {"Test-User": "12", "Test-Origin": "allowed"}
            assert (await client.get(PATH)).status == 401
            assert (await client.post(PATH, json=data, headers={"Test-User": "11"})).status == 403
            for _ in range(2):
                r = await client.post(PATH, json=data, headers=first)
                assert r.status == 200
                assert (await r.json())["jobs"][0]["status"] == "submitting"
            assert (await (await client.get(PATH, headers=second)).json())["jobs"] == []
            allow_completion.set()
            for _ in range(20):
                await asyncio.sleep(0.01)
                result = await (await client.get(PATH, headers=first)).json()
                if result["jobs"][0]["status"] == "ready":
                    break
            assert result["jobs"][0]["url"] == IMAGE_URL
            assert calls == ["Morning light"]

    asyncio.run(run())
