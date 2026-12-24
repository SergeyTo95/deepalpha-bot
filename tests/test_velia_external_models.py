import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from desktop.external_models import ExternalModelError, ExternalModelStore, setup_external_models

KEY_A = "sk-or-v1-" + "a" * 64
KEY_B = "sk-or-v1-" + "b" * 64
MODEL_A = "sample/alpha"
MODEL_B = "sample/beta"
MESSAGES = [{"role": "user", "content": "Привет"}]
BASE = "/web-api/v1/external-model/"


class FakeProvider:
    def __init__(self):
        self.calls = []
        self.wait = None
        self.started = asyncio.Event()

    async def model_catalog(self):
        return {MODEL_A: "Alpha", MODEL_B: "Beta"}

    async def validate_key(self, key):
        if key not in {KEY_A, KEY_B}:
            raise ExternalModelError("external_model_key_rejected", 422)

    @staticmethod
    def check_status(status):
        assert status == 200

    @asynccontextmanager
    async def completion(self, key, model, messages):
        self.calls.append((key, model, messages))
        self.started.set()
        if self.wait:
            await self.wait.wait()
        yield SimpleNamespace(status=200, content_type="text/event-stream", content=None)


class ExternalModelRoutesTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.database = Path(directory) / "private.sqlite"
        self.store = ExternalModelStore(session_key="test-session-key-" * 4, sqlite_path=self.database)
        self.provider = FakeProvider()
        self.meter_enabled=False
        self.meters=[]
        self.frames=[b'data: {"choices":[{"delta":{"content":"hi"},"finish_reason":"stop"}]}\n\n', b"data: [DONE]\n\n"]
        self.reserve_error=None
        self.finish_error=False
        test=self
        from desktop import agent_credit_client as billing
        class FakeMeter:
            def __init__(self,owner):
                self.owner=owner; self.started=False; self.finished=False; self.calls=[]; test.meters.append(self)
            async def reserve(self):
                self.calls.append("reserve")
                if test.reserve_error:raise test.reserve_error
                self.started=True
            async def finish(self,success):
                self.calls.append(success); self.finished=True
                if test.finish_error and success: raise billing.MeterError("credit_meter_unavailable")
        self.enterContext(patch("desktop.external_models.billing.enabled", side_effect=lambda:self.meter_enabled))
        self.enterContext(patch("desktop.external_models.billing.ByokAdmission", FakeMeter))
        self.enterContext(patch("desktop.external_models.OpenRouter", return_value=self.provider))
        app = web.Application()

        async def session_for(request):
            user = request.headers.get("Test-User")
            return SimpleNamespace(user_id=int(user)) if user else None

        async def frames(request, source):
            for frame in self.frames:yield frame

        setup_external_models(app, store=self.store, session_for=session_for,
                              same_origin=lambda request: request.headers.get("Origin") == "https://velia.example",
                              json_response=lambda value, status=200: web.json_response(value, status=status),
                              stream_frames=frames, persona="VELIA")
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def post(self, action, user, body):
        return await self.client.post(BASE + action, json=body,
                                      headers={"Test-User": str(user), "Origin": "https://velia.example"})

    async def connect(self, user, model, key):
        return await self.post("connect", user, {"model": model, "key": key})

    async def test_signed_in_free_account_can_stream_and_credentials_are_isolated(self):
        self.assertEqual((await self.client.get(BASE + "status")).status, 401)
        invalid_origin = await self.client.post(BASE + "connect", json={}, headers={"Test-User": "1"})
        self.assertEqual(invalid_origin.status, 403)

        response = await self.connect(1, MODEL_A, KEY_A)
        self.assertEqual(await response.json(), {"ok": True, "model": MODEL_A})
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual((await self.connect(2, MODEL_B, KEY_B)).status, 200)
        with sqlite3.connect(self.database) as conn:
            encrypted = conn.execute("SELECT encrypted_key FROM velia_external_model_connections").fetchall()
        self.assertEqual(len(encrypted), 2)
        self.assertTrue(all(KEY_A not in value and KEY_B not in value for (value,) in encrypted))

        wrong = await self.post("chat", 1, {"model": MODEL_B, "messages": MESSAGES})
        self.assertEqual(wrong.status, 409)
        self.assertFalse(self.provider.calls)
        response = await self.post("chat", 1, {"model": MODEL_A, "messages": MESSAGES})
        self.assertEqual(response.status, 200)
        self.assertIn("data: [DONE]", await response.text())
        self.assertEqual(self.provider.calls, [(KEY_A, MODEL_A, [{"role": "system", "content": "VELIA"}, *MESSAGES])])

        self.assertEqual((await self.post("disconnect", 1, {})).status, 200)
        self.assertEqual((await self.post("chat", 1, {"model": MODEL_A, "messages": MESSAGES})).status, 409)
        status = await self.client.get(BASE + "status", headers={"Test-User": "2"})
        self.assertEqual(await status.json(), {"ok": True, "model": MODEL_B})

    async def test_rejected_update_keeps_saved_key_and_can_change_model_with_existing_key(self):
        self.assertEqual((await self.connect(1, MODEL_A, KEY_A)).status, 200)
        self.assertEqual((await self.connect(1, MODEL_B, "sk-or-v1-" + "c" * 64)).status, 422)
        self.assertEqual(self.store.load(1), (MODEL_A, KEY_A))
        self.assertEqual((await self.connect(1, "openrouter/auto", KEY_A)).status, 400)
        self.assertEqual((await self.connect(1, MODEL_B, "")).status, 200)
        self.assertEqual(self.store.load(1), (MODEL_B, KEY_A))
        malformed = await self.post("chat", 1, {"model": MODEL_B, "messages": MESSAGES, "tools": []})
        self.assertEqual(malformed.status, 400)
        self.assertFalse(self.provider.calls)

    async def test_same_account_cannot_start_parallel_streams(self):
        self.assertEqual((await self.connect(1, MODEL_A, KEY_A)).status, 200)
        self.provider.wait = asyncio.Event()
        attempt = asyncio.create_task(self.post("chat", 1, {"model": MODEL_A, "messages": MESSAGES}))
        try:
            await asyncio.wait_for(self.provider.started.wait(), 2)
            duplicate = await self.post("chat", 1, {"model": MODEL_A, "messages": MESSAGES})
            self.assertEqual(duplicate.status, 429)
            self.assertEqual(len(self.provider.calls), 1)
        finally:
            self.provider.wait.set()
            response = await attempt
            await response.read()

    async def test_meter_charges_only_completed_owner_stream(self):
        self.meter_enabled=True
        self.assertEqual((await self.connect(1, MODEL_A, KEY_A)).status, 200)
        response=await self.post("chat",1,{"model":MODEL_A,"messages":MESSAGES})
        self.assertIn("data: [DONE]",await response.text())
        self.assertEqual(self.meters[0].owner,1)
        self.assertEqual(self.meters[0].calls,["reserve",True])
        self.assertEqual(self.provider.calls[0][0],KEY_A)

    async def test_meter_budget_and_unavailable_fail_before_provider(self):
        from desktop.agent_credit_client import MeterError
        self.meter_enabled=True
        self.assertEqual((await self.connect(1, MODEL_A, KEY_A)).status, 200)
        for code,status in [("daily_budget_exhausted",402),("insufficient_credits",402),("credit_meter_unavailable",503)]:
            self.reserve_error=MeterError(code,status)
            response=await self.post("chat",1,{"model":MODEL_A,"messages":MESSAGES})
            self.assertEqual(response.status,status)
            self.assertEqual((await response.json())["error"],code)
        self.assertEqual(self.provider.calls,[])

    async def test_meter_releases_incomplete_or_error_stream(self):
        self.meter_enabled=True
        self.assertEqual((await self.connect(1, MODEL_A, KEY_A)).status, 200)
        incomplete=[b'data: {"choices":[{"delta":{"content":"hi"},"finish_reason":null}]}\n\n']
        for frames in (incomplete,incomplete+[b"data: [DONE]\n\n"],
                       [b'data: {"error":{"message":"provider error"}}\n\n'],
                       [b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n',b"data: [DONE]\n\n"]):
            self.frames=frames
            response=await self.post("chat",1,{"model":MODEL_A,"messages":MESSAGES})
            text=await response.text()
            self.assertNotIn("data: [DONE]",text)
            self.assertIn("external_model_unavailable",text)
            self.assertEqual(self.meters[-1].calls,["reserve",False])

    async def test_meter_unconfirmed_finish_has_sanitized_error_not_done(self):
        self.meter_enabled=True
        self.finish_error=True
        self.assertEqual((await self.connect(1, MODEL_A, KEY_A)).status, 200)
        response=await self.post("chat",1,{"model":MODEL_A,"messages":MESSAGES})
        text=await response.text()
        self.assertEqual(response.status,200)
        self.assertNotIn("data: [DONE]",text)
        self.assertIn("credit_meter_unavailable",text)
        self.assertEqual(self.meters[-1].calls,["reserve",True])


class ByokAdmissionTest(unittest.IsolatedAsyncioTestCase):
    async def test_idempotent_finish_retry_uses_same_ref_and_no_model_data(self):
        from desktop.agent_credit_client import ByokAdmission,MeterError
        meter=ByokAdmission(123);calls=[]
        async def call(op,body):
            calls.append((op,body,meter.ref))
            if op=="reserve":return {"ok":True,"reserved":True}
            if len(calls)==2:raise MeterError("credit_meter_unavailable")
            return {"ok":True,"state":"settled","duplicate":True}
        with patch.object(meter,"call",side_effect=call):
            await meter.reserve()
            await meter.finish(True)
            await meter.finish(True)
        self.assertEqual(calls,[("reserve",{},meter.ref),("finish",{"success":True},meter.ref),("finish",{"success":True},meter.ref)])

    async def test_explicit_preview_and_exempt_do_not_settle(self):
        from desktop.agent_credit_client import ByokAdmission
        for value in ("preview","exempt"):
            meter=ByokAdmission(123)
            with patch.object(meter,"call",return_value={"ok":True,value:True}) as call:
                await meter.reserve()
                self.assertFalse(meter.started)
                await meter.finish(True)
                call.assert_called_once_with("reserve",{})
