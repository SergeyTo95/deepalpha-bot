import asyncio
from base64 import b64decode
from types import SimpleNamespace
from uuid import uuid4

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestClient, TestServer
import pytest

from desktop import studio_image
from desktop.mission_schema import MissionError
from desktop.mission_store import MissionStore

PATH = "/web-api/v1/studio-image"
IMAGE_URL = "https://platform-outputs.agnes-ai.space/images/t2i/test.png?signature=example"

PRICE_PAGE = """# Agnes Image 2.5 Flash

## Pricing

| Billing item | List price | Angel User Trial Price |
| - | -: | -: |
| 1K output image | `$10 / 1,000 images` | **`$0`** |
| 2K output image | `$18 / 1,000 images` (`$0.018 / image`) | **`$0`** |

## Integration Checklist
"""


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


def test_daily_allowance_uses_the_same_images_after_upgrading(tmp_path):
    db = MissionStore(sqlite_path=tmp_path / "allowance.db", session_key="fixture")
    store = studio_image.StudioImageStore(db, daily_limit=21)
    store.initialize()

    def finish(plan, status="ready"):
        job = str(uuid4())
        assert store.reserve_for_plan(11, job, "Morning light", plan)
        assert not store.reserve_for_plan(11, job, "Morning light", plan)
        store.update(11, job, "submitting", {"status": status})

    finish("free", "failed")
    for _ in range(3):
        finish("free")
    with pytest.raises(MissionError, match="image_account_limit"):
        finish("free")
    for plan in ["plus"] * 15 + ["pro", "max"]:
        finish(plan)
    with pytest.raises(MissionError, match="image_account_limit"):
        finish("max")
    with pytest.raises(MissionError, match="image_daily_limit"):
        store.reserve_for_plan(12, str(uuid4()), "Morning light", "free")


def test_promotion_refreshes_and_stops_when_price_changes(monkeypatch):
    async def run():
        status, page = 200, PRICE_PAGE

        async def pricing(_request):
            return web.Response(status=status, text=page)

        upstream = web.Application()
        upstream.router.add_get("/pricing.md", pricing)
        async with TestServer(upstream) as server, ClientSession() as client:
            monkeypatch.setattr(studio_image, "PRICE_URL", str(server.make_url("/pricing.md")))
            monkeypatch.setattr(studio_image, "PRICE_CHECK_SECONDS", 0)
            promo = studio_image.AgnesImagePromotion(client)
            assert await promo.available()
            page = PRICE_PAGE.replace("(`$0.018 / image`) | **`$0`**", "(`$0.018 / image`) | **`$0.018`**")
            assert not await promo.available()
            status = 503
            assert not await promo.available()
            status, page = 200, PRICE_PAGE
            assert await promo.available()
            promo.disable_for_billing()
            assert not await promo.available()

    asyncio.run(run())


def test_maintenance_keeps_history_and_stops_new_provider_calls(tmp_path):
    async def run():
        db = MissionStore(sqlite_path=tmp_path / "maintenance.db", session_key="fixture")
        store = studio_image.StudioImageStore(db)
        opened = True
        calls = []

        async def available():
            return opened

        def disable_for_billing():
            nonlocal opened
            opened = False

        async def generate(prompt):
            calls.append(prompt)
            raise studio_image.VideoProviderError(402)

        async def session_for(_request):
            return SimpleNamespace(user_id=11)

        app = web.Application()
        studio_image.setup_studio_image(app, store=store, session_for=session_for, same_origin=lambda _: True,
                                        json_response=lambda data, status=200: web.json_response(data, status=status),
                                        provider=SimpleNamespace(generate=generate),
                                        promotion=SimpleNamespace(available=available, disable_for_billing=disable_for_billing))
        async with TestClient(TestServer(app)) as client:
            prior = str(uuid4())
            assert store.reserve_for_plan(11, prior, "Earlier result", "free")
            store.update(11, prior, "submitting", {"status": "ready", "url": IMAGE_URL})
            blocked = str(uuid4())
            assert (await client.post(PATH, json={"id": blocked, "prompt": "Morning light"})).status == 200
            for _ in range(20):
                await asyncio.sleep(0.01)
                data = await (await client.get(PATH)).json()
                jobs = {job["id"]: job for job in data["jobs"]}
                if jobs[blocked]["status"] == "failed":
                    break
            assert data["maintenance"] is True
            assert jobs[blocked]["error"] == "image_maintenance"
            assert jobs[prior]["url"] == IMAGE_URL
            response = await client.post(PATH, json={"id": str(uuid4()), "prompt": "Never submitted"})
            assert response.status == 503
            assert (await response.json())["error"] == "image_maintenance"
            assert calls == ["Morning light"]

    asyncio.run(run())


def test_download_serves_existing_original_only_to_owner(tmp_path, monkeypatch):
    async def run():
        original = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aA/8AAAAASUVORK5CYII=")
        requests = []

        async def cdn(request):
            requests.append(request.raw_path)
            assert "Authorization" not in request.headers and "Cookie" not in request.headers
            if request.path == "/redirect.png":
                raise web.HTTPFound("/original.png")
            if request.path == "/html.png":
                return web.Response(text="<html>Not an image</html>")
            return web.Response(body=original, content_type="application/octet-stream")

        async def session_for(request):
            user = request.headers.get("Test-User")
            return SimpleNamespace(user_id=int(user)) if user else None

        db = MissionStore(sqlite_path=tmp_path / "downloads.db", session_key="fixture")
        store = studio_image.StudioImageStore(db, daily_limit=3, account_limit=3)
        app = web.Application()
        studio_image.setup_studio_image(app, store=store, session_for=session_for, same_origin=lambda _: True,
                                        json_response=lambda data, status=200: web.json_response(data, status=status),
                                        provider=SimpleNamespace())
        upstream = web.Application()
        upstream.router.add_get("/{name}", cdn)
        async with TestServer(upstream) as server, TestClient(TestServer(app)) as client:
            def local_url(value):
                assert value.startswith("https://platform-outputs.agnes-ai.space/")
                return str(server.make_url("")).rstrip("/") + value.removeprefix("https://platform-outputs.agnes-ai.space")

            monkeypatch.setattr(studio_image, "image_url", local_url)

            def finish_job(path):
                job_id = str(uuid4())
                assert store.reserve(11, job_id, "Morning light")
                store.update(11, job_id, "submitting", {
                    "status": "ready", "url": f"https://platform-outputs.agnes-ai.space/{path}",
                })
                return job_id

            job = finish_job("original.png?signature=EXAMPLE%2F%3D")
            owner, other = {"Test-User": "11"}, {"Test-User": "12"}
            url = f"{PATH}/{job}/download"
            assert (await client.get(url)).status == 401
            assert (await client.get(url, headers=other)).status == 404
            assert (await client.get(f"{PATH}/bad-id/download", headers=owner)).status == 404
            assert requests == []
            result = await client.get(url, headers=owner)
            assert result.status == 200
            assert result.content_type == "image/png"
            assert result.headers["Content-Disposition"] == f'attachment; filename="velia-image-{job[:8]}.png"'
            assert result.headers["Cache-Control"] == "private, no-store"
            assert await result.read() == original
            assert requests == ["/original.png?signature=EXAMPLE%2F%3D"]
            for path in ("redirect.png", "html.png"):
                unavailable = finish_job(path)
                result = await client.get(f"{PATH}/{unavailable}/download", headers=owner)
                assert result.status == 502
                assert "Content-Disposition" not in result.headers
            assert requests[1:] == ["/redirect.png", "/html.png"]

    asyncio.run(run())


def test_explicit_studio_shutdown_preserves_history_and_blocks_generation(tmp_path):
    async def run():
        db = MissionStore(sqlite_path=tmp_path / "studio-disabled.db", session_key="fixture")
        store = studio_image.StudioImageStore(db)
        calls = []

        async def generate(prompt):
            calls.append(prompt)
            return IMAGE_URL

        async def available():
            calls.append("promotion")
            return True

        async def session_for(_request):
            return SimpleNamespace(user_id=11)

        app = web.Application()
        studio_image.setup_studio_image(app, store=store, session_for=session_for,
            same_origin=lambda _: True, json_response=lambda data, status=200: web.json_response(data,status=status),
            provider=SimpleNamespace(generate=generate), promotion=SimpleNamespace(available=available),
            allow_generation=False)
        async with TestClient(TestServer(app)) as client:
            prior = str(uuid4())
            assert store.reserve_for_plan(11, prior, "Earlier result", "free")
            store.update(11, prior, "submitting", {"status":"ready","url":IMAGE_URL})
            data = await (await client.get(PATH)).json()
            assert data["maintenance"] is True
            assert any(job["id"]==prior for job in data["jobs"])
            response = await client.post(PATH,json={"id":str(uuid4()),"prompt":"New landscape"})
            assert response.status == 503
            assert (await response.json())["error"]=="image_maintenance"
            assert calls==[]
    asyncio.run(run())
