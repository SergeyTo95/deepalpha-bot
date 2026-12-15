import json
import sqlite3
import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest

from aiohttp import web
from cryptography.fernet import Fernet

from desktop.agent_resume import AgentResumeStore, normalize_card, setup_agent_resume


CARD = {"goal": "Обсудить предложение", "found": "В тарифе B доставка включена",
        "next": "Уточнить сроки", "excluded": "Вариант A"}


class Workspace:
    def __init__(self, path):
        self.path = path
        self.cipher = Fernet(Fernet.generate_key())

    def connect(self):
        return sqlite3.connect(self.path)

    def owner(self, user_id):
        return "owner-" + str(user_id)

    @staticmethod
    def execute(cursor, statement, args):
        return cursor.execute(statement, args)


class StorageTests(unittest.TestCase):
    def test_cross_client_read_replace_clear_and_no_plaintext(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Workspace(Path(directory) / "resume.sqlite")
            first = AgentResumeStore(db, clock=lambda: 42)
            second = AgentResumeStore(db, clock=lambda: 45)
            self.assertIsNone(first.access(1, "read"))
            saved = first.access(1, "save", CARD)
            self.assertEqual(second.access(1, "read"), saved)
            self.assertEqual(saved["saved_at"], 42)
            self.assertIsNone(second.access(2, "read"))
            with db.connect() as conn:
                encrypted = conn.execute("SELECT encrypted FROM velia_agent_resume").fetchone()[0]
                self.assertNotIn(CARD["goal"], encrypted)
                envelope = json.loads(db.cipher.decrypt(encrypted.encode()))
                self.assertEqual(envelope["owner"], "owner-1")
                self.assertEqual(envelope["kind"], "agent_resume_v1")
            second.access(1, "save", {**CARD, "next": "Новый шаг"})
            self.assertEqual(first.access(1, "read")["next"], "Новый шаг")
            first.access(2, "clear")
            self.assertEqual(first.access(1, "read")["next"], "Новый шаг")
            second.access(1, "clear")
            self.assertIsNone(first.access(1, "read"))

    def test_whitespace_missing_fields_and_invalid_unicode(self):
        for card in ({}, {**CARD, "goal": ""}, {**CARD, "goal": "x"*481},
                     {**CARD, "found": "\x00"}, {**CARD, "excluded": "\ud800"}, {**CARD, "extra": ""}):
            with self.subTest(card=card), self.assertRaises(ValueError):
                normalize_card(card)
        self.assertEqual(normalize_card({**CARD, "goal": " OK "})["goal"], "OK")


class RouteTests(unittest.IsolatedAsyncioTestCase):
    async def test_route_checks_auth_origin_owner_and_shapes_before_storage(self):
        with tempfile.TemporaryDirectory() as directory:
            app = web.Application()
            db = Workspace(Path(directory) / "resume.sqlite")
            store = AgentResumeStore(db)
            async def session_for(request):
                return SimpleNamespace(user_id=7) if request.auth else None
            setup_agent_resume(app, store=store, session_for=session_for,
                               same_origin=lambda r: r.same,
                               account_for=lambda session: "account-" + str(session.user_id),
                               json_response=lambda payload,status=200: web.json_response(payload,status=status), auth_unavailable=ConnectionError)
            [route] = list(app.router.routes())
            self.assertEqual(route.resource.canonical, "/web-api/v1/voice/agent/resume")
            class Request:
                def __init__(self, data, same=True, auth=True):
                    self.data, self.same, self.auth = data, same, auth
                def clone(self, **kwargs):
                    return self
                async def json(self):
                    return self.data
            data = {"action": "save", "account": "account-7", "card": CARD}
            for req, status in ((Request(data, same=False), 403), (Request(data, auth=False), 401),
                                (Request({**data, "account":"account-9"}), 409), (Request({**data,"unexpected":1}),400),
                                (Request({"action":["bad"],"account":"account-7"}),400)):
                self.assertEqual((await route.handler(req)).status, status)
            self.assertIsNone(store.access(7, "read"))
            saved = await route.handler(Request(data))
            self.assertEqual(saved.status, 200)
            self.assertEqual(saved.headers["Cache-Control"], "no-store")
            loaded = await route.handler(Request({"action":"read","account":"account-7"}))
            self.assertEqual(json.loads(loaded.text)["card"]["goal"], CARD["goal"])
            await route.handler(Request({"action":"clear","account":"account-7"}))
            self.assertIsNone(store.access(7, "read"))
