import asyncio
from types import SimpleNamespace
from uuid import uuid4

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestClient, TestServer

from desktop import studio_video as video
from desktop.mission_store import MissionStore

PATH = "/web-api/v1/studio-video"
ORIGIN = "https://velyoncore.ai"
URL = "https://maas-watermark-prod-new.cn-wlcb.ufileos.com/video/test.mp4?signed=result"
AGNES_URL = "https://platform-outputs.agnes-ai.space/videos/agnes-video-2.5/task-1.mp4?signed=result"


def test_agnes_access_check_is_read_only_and_returns_safe_metadata(monkeypatch):
    async def run():
        checks = []

        async def models(request):
            checks.append(request.method)
            if request.headers["Authorization"] != "Bearer test-key":
                return web.json_response({"error": "private details"}, status=403)
            return web.json_response({"data": [{"id": video.AGNES_MODEL}]})

        remote = web.Application()
        remote.router.add_get("/v1/models", models)
        async with TestServer(remote) as upstream, ClientSession() as session:
            monkeypatch.setattr(video, "AGNES_API", str(upstream.make_url("")).rstrip("/"))
            provider = video.AgnesVideo(session, "test-key")
            assert await provider.access_status() == {"http_status": 200, "model_listed": True}
            assert await provider.access_status() == {"http_status": 200, "model_listed": True}
            assert await video.AgnesVideo(session, "denied").access_status() == {"http_status": 403}
            assert checks == ["GET", "GET"]

    asyncio.run(run())


def test_video_submits_only_agnes_flash_and_polls_using_video_id(monkeypatch):
    async def run():
        requests = []

        async def submit(request):
            requests.append((request.headers["Authorization"], await request.json()))
            return web.json_response({"id": "task-1", "video_id": "video-1", "status": "queued"}, status=202)

        async def result(request):
            assert request.headers["Authorization"] == "Bearer test-key"
            assert request.query["model_name"] == "agnes-video-2.5-flash"
            if request.query["video_id"] == "video-1":
                return web.json_response({"status": "completed", "url": AGNES_URL})
            if request.query["video_id"] == "video-2":
                return web.json_response({"status": "failed", "error": {"message": "provider error"}})
            return web.json_response({"status": "queued"})

        remote = web.Application()
        remote.router.add_post("/v1/videos", submit)
        remote.router.add_get("/agnesapi", result)
        async with TestServer(remote) as upstream, ClientSession() as session:
            monkeypatch.setattr(video, "AGNES_API", str(upstream.make_url("")).rstrip("/"))
            provider = video.AgnesVideo(session, "test-key")
            task = await provider.submit("Morning light", "unique-request")
            assert task == "video-1"
            assert requests == [("Bearer test-key", {"model": "agnes-video-2.5-flash", "prompt": "Morning light",
                                                     "mode": "text", "seconds": "5", "size": "720P",
                                                     "aspect_ratio": "16:9"})]
            assert await provider.status(task) == {"status": "ready", "url": AGNES_URL}
            assert await provider.status("video-2") == {"status": "failed", "error": "video_generation_failed"}
            assert await provider.status("video-3") is None

        assert video.media_url(URL, agnes=True) is None
        assert video.media_url(AGNES_URL.replace("https:", "http:"), agnes=True) is None
        assert video.media_url("https://untrusted.agnes-ai.space/clip.mp4", agnes=True) is None
        assert "https://platform-outputs.agnes-ai.space" in video.MEDIA_CSP.split()

    asyncio.run(run())


def test_video_preserves_bigmodel_results_for_legacy_jobs(monkeypatch):
    async def run():
        async def result(_request):
            return web.json_response({"task_status": "SUCCESS", "video_result": [
                {"url": "https://untrusted.example/clip.mp4"},
                {"url": " " + URL.replace("https:", "http:") + " "},
            ]})

        async def invalid_result(_request):
            return web.json_response({"task_status": "SUCCESS", "video_result": [
                {"url": "https://untrusted.example/clip.mp4?token=signed-result"},
            ]})

        remote = web.Application()
        remote.router.add_get("/async-result/task-1", result)
        remote.router.add_get("/async-result/task-2", invalid_result)
        async with TestServer(remote) as upstream, ClientSession() as session:
            monkeypatch.setattr(video, "BIGMODEL_API", str(upstream.make_url("")).rstrip("/"))
            provider = video.BigModelVideo(session, "test-key")
            assert await provider.status("task-1") == {"status": "ready", "url": URL}
            assert await provider.status("task-2") == {
                "status": "failed", "error": "video_file_unavailable",
                "asset_status": {"entries": 1, "result_type": "list", "host": "untrusted.example",
                                 "mp4": True, "https": True},
            }

        for url in ["http://sfile.chatglm.cn:80/clip.mp4", "https://sfile.chatglm.cn.example/clip.mp4",
                    "https://key@sfile.chatglm.cn/clip.mp4", "https://@sfile.chatglm.cn/clip.mp4",
                    "https://sfile.chatglm.cn/index.html",
                    "https://another-bucket.cn-wlcb.ufileos.com/clip.mp4",
                    "https://maas-watermark-prod-new.cn-wlcb.ufileos.com.example/clip.mp4"]:
            assert video.media_url(url) is None
        assert "https://maas-watermark-prod-new.cn-wlcb.ufileos.com" in video.MEDIA_CSP.split()

    asyncio.run(run())


def test_video_rechecks_previous_file_error_once_for_the_owner(tmp_path):
    now = 2 * video.DAY
    db = MissionStore(sqlite_path=tmp_path / "jobs.db", session_key="test-video" * 8)
    store = video.StudioVideoStore(db, clock=lambda: now)
    store.initialize()
    id = str(uuid4())
    store.reserve(11, id, "Morning light")
    store.update(11, id, "submitting", {"status": "failed", "task": "task-1", "error": "video_file_unavailable"})
    with db.connect() as conn:
        conn.execute("UPDATE velia_studio_video_jobs SET next_poll=-1 WHERE id=?", (id,))
    assert store.pollable(12) == []
    assert [job["task"] for job in store.pollable(11)] == ["task-1"]
    assert store.pollable(11) == []
    store.update(11, id, "failed", {"status": "ready", "url": URL})
    assert store.recent(11) == [{"status": "ready", "url": URL, "id": id, "prompt": "Morning light", "created": now}]


def test_video_uses_signed_in_account_shared_quota_and_idempotency(tmp_path):
    async def run():
        now = [2 * video.DAY]
        db = MissionStore(sqlite_path=tmp_path / "jobs.db", session_key="test-video" * 8)
        store = video.StudioVideoStore(db, clock=lambda: now[0], daily_limit=2, account_limit=1)
        submitted, polls, legacy_polls = [], [], []

        async def submit(prompt, id):
            submitted.append(id)
            return id

        async def poll(task):
            polls.append(task)
            return {"status": "ready", "url": AGNES_URL}

        async def poll_legacy(task):
            legacy_polls.append(task)
            return {"status": "ready", "url": URL}

        async def session(request):
            value = request.headers.get("Test-User")
            return SimpleNamespace(user_id=int(value)) if value else None

        app = web.Application()
        video.setup_studio_video(app, store=store, session_for=session, key="",
                                 provider=SimpleNamespace(submit=submit, status=poll),
                                 legacy=SimpleNamespace(status=poll_legacy),
                                 same_origin=lambda request: request.headers.get("Origin") == ORIGIN,
                                 json_response=lambda data, code: web.json_response(data, status=code))
        async with TestClient(TestServer(app)) as client:
            async def call(user=None, data=None, origin=ORIGIN):
                headers = {"Origin": origin}
                if user:
                    headers["Test-User"] = str(user)
                if data:
                    r = await client.post(PATH, headers=headers, json=data)
                else:
                    r = await client.get(PATH, headers=headers)
                assert r.headers["Cache-Control"] == "no-store"
                return r.status, await r.json()

            first = {"id": str(uuid4()), "prompt": "Warm rain on the glass"}
            assert (await call())[0] == 401
            assert (await call(11, first, "https://example.org"))[0] == 403
            assert (await call(11, {**first, "model": "cogvideox-3"}))[0] == 400
            for _ in range(2):
                code, result = await call(11, first)
                assert code == 200
                assert result["jobs"][0]["status"] == "running"
                assert "task" not in result["jobs"][0]
                assert "provider" not in result["jobs"][0]
            assert submitted == [first["id"]]
            assert (await call(11, {**first, "prompt": "A different prompt"}))[0] == 409
            assert (await call(12))[1]["jobs"] == []
            assert (await call(11))[1]["jobs"][0]["status"] == "running"
            assert polls == []
            now[0] += video.MAX_AGE + 20
            assert (await call(11))[1]["jobs"][0]["url"] == AGNES_URL
            assert (await call(11))[1]["jobs"][0]["status"] == "ready"
            assert polls == [first["id"]]
            assert first["prompt"].encode() not in (tmp_path / "jobs.db").read_bytes()
            second = {"id": str(uuid4()), "prompt": "Summer morning"}
            assert (await call(11, second))[1]["error"] == "video_account_limit"
            assert (await call(12, second))[0] == 200
            third = {"id": str(uuid4()), "prompt": "Rolling hills"}
            assert (await call(13, third))[1]["error"] == "video_daily_limit"
            now[0] += video.DAY
            assert (await call(13, third))[0] == 200
            old_job = str(uuid4())
            store.reserve(14, old_job, "Old video", provider="bigmodel")
            store.update(14, old_job, "submitting", {"status": "running", "task": "old-task"})
            now[0] += video.POLL_INTERVAL
            assert (await call(14))[1]["jobs"][0]["url"] == URL
            assert legacy_polls == ["old-task"]
            assert polls == [first["id"]]

    asyncio.run(run())
