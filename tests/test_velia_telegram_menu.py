import asyncio
from importlib import util
import os
import sys
import time
from types import ModuleType
import unittest
from unittest.mock import AsyncMock, patch

SECRETS={"VELIA_TELEGRAM_WEB_URL":"https://velyoncore.ai/", "VELIA_TELEGRAM_BOT_USERNAME":"VelyonCoreAI"}
PILOT={**SECRETS,"VELIA_TG_THOUGHTS_BRIDGE_ENABLED":"true","VELIA_TG_THOUGHTS_RELAY_SECRET":"x"*40,"VELIA_TG_THOUGHTS_PILOTS":"123456"}
UID=123456
TOKEN="789012:"+"T"*35


def runtime_source():
    spec=util.spec_from_file_location("source_under_test","services/velia_telegram_runtime.py")
    module=util.module_from_spec(spec)
    db=ModuleType("db.database");db.get_connection=lambda:None;db.ensure_user=lambda *a,**kw:None;db.is_user_banned=lambda uid:False
    with patch.dict(sys.modules,{"db.database":db}):
        spec.loader.exec_module(module)
    return module


def message(text="/start",**changes):
    return {"update_id":97,"message":dict({"from":{"id":UID,"is_bot":False},"chat":{"type":"private","id":UID},
             "date":int(time.time()),"message_id":7,"text":text},**changes)}


def callback(action="velia:menu:new:v1", **changes):
    return {"update_id":98,"callback_query":dict({"data":action,"id":"123","from":{"id":UID,"is_bot":False},
        "message":{"chat":{"type":"private","id":UID},"from":{"id":789012,"is_bot":True}}},**changes)}


class TelegramMenu(unittest.IsolatedAsyncioTestCase):
    async def test_start_shows_valid_buttons_without_promising_unavailable_voice_notes(self):
        tg=runtime_source()
        with patch.dict(os.environ,SECRETS,clear=True):
            bot=tg.Runtime(TOKEN,None)
            bot.api=AsyncMock()
            await bot.handle(message())
        method=bot.api.await_args
        self.assertEqual(method.args,("sendMessage",))
        self.assertNotIn("/flash",method.kwargs["text"])
        rows=method.kwargs["reply_markup"]["inline_keyboard"]
        self.assertEqual(rows[0],[{"text":"Открыть VELIA","url":"https://velyoncore.ai/"}])
        self.assertIn({"text":"➕ Новый чат","callback_data":tg.NEW_CHAT},rows[1])
        self.assertEqual(rows[1][0]["url"],"https://velyoncore.ai/?velia_view=voice")
        self.assertEqual([i["url"].split("=")[-1] for i in rows[2]],["tasks","connections"])
        self.assertEqual(rows[3][0]["url"],"https://t.me/VelyonCoreAI?start=velia_connect")

    async def test_button_resets_only_own_conversation_using_same_new_path(self):
        tg=runtime_source()
        service=ModuleType("services.velia_chat_service");service.is_velia_chat_enabled_for_user=lambda uid:True
        calls=[]
        bot=tg.Runtime(TOKEN,None);bot.api=AsyncMock()
        with patch.dict(sys.modules,{"services.velia_chat_service":service}), \
             patch.object(tg,"conversation",side_effect=lambda bid,uid,**kw:(calls.append((bid,uid,kw)) or ("cid","flash"))):
            await bot.handle(callback())
            await asyncio.gather(*list(bot.tasks))
        self.assertEqual(calls,[(789012,UID,{"reset":True,"mode":None})])
        self.assertEqual(bot.api.await_args_list[0].args,("answerCallbackQuery",))

    async def test_forged_old_or_nonprivate_event_does_not_reset_and_never_reaches_remote_services(self):
        tg=runtime_source()
        bot=tg.Runtime(TOKEN,None)
        bot.api=AsyncMock();bot.dispatch_chat=AsyncMock()
        for cb in (callback("velia:new:attacker"), callback(message={"chat":{"id":UID,"type":"private"},"from":{"id":1,"is_bot":True}}),
                   callback(message={"chat":{"id":UID,"type":"group"},"from":{"id":789012,"is_bot":True}}),
                   callback(**{"from":{"id":UID+1}})):
            await bot.handle(cb)
        await bot.handle(message(date=int(time.time())-301))
        bot.api.assert_not_awaited();bot.dispatch_chat.assert_not_awaited()

    async def test_inline_voice_only_appears_for_pilot_and_gates_one_audio(self):
        tg=runtime_source()
        bot=tg.Runtime(TOKEN,None)
        bot.api=AsyncMock();bot.dispatch_chat=AsyncMock()
        voice={"file_id":"voiceABCDEFABCDEF","duration":18,"file_size":301,"mime_type":"audio/ogg"}
        with patch.dict(os.environ,PILOT,clear=True), patch.object(tg.notebook,"forward",new_callable=AsyncMock) as relay:
            await bot.handle(message(text="",voice=voice))
            relay.assert_not_awaited()
            self.assertEqual(bot.buttons(UID)["inline_keyboard"][1][0]["callback_data"],tg.notebook.CALLBACK)
            self.assertIn("url",bot.buttons(UID+1)["inline_keyboard"][1][0])
            relay.side_effect=["armed","accepted"]
            await bot.handle(callback(tg.notebook.CALLBACK))
            await bot.handle(message(text="",voice=voice))
            await bot.handle(message(text="",voice=voice))
            self.assertEqual(relay.await_count,2)
            self.assertEqual(relay.await_args_list[1].args[0]["message"]["voice"],voice)

    async def test_old_login_and_flash_commands_still_route_as_before(self):
        tg=runtime_source()
        class CancelHandler(Exception):pass
        cancel=ModuleType("aiogram.dispatcher.handler");cancel.CancelHandler=CancelHandler
        pairing=ModuleType("services.velia_telegram_pairing_service")
        admin=ModuleType("services.velia_admin_telegram_auth_service")
        seen=[]
        class Auth:
            async def on_pre_process_message(self,msg,data):
                seen.append((msg.text,msg.from_user.id))
                raise CancelHandler
        pairing.VeliaTelegramPairingMiddleware=admin.VeliaAdminTelegramAuthMiddleware=Auth
        bot=tg.Runtime(TOKEN,None);bot.dispatch_chat=AsyncMock()
        with patch.dict(sys.modules,{"aiogram.dispatcher.handler":cancel,
                 "services.velia_telegram_pairing_service":pairing,"services.velia_admin_telegram_auth_service":admin}):
            await bot.handle(message("/login"))
            self.assertEqual(seen,[("/start velia_connect",UID)])
            bot.dispatch_chat.assert_not_awaited()
            for action in ("/flash","/quantum","/pro"):
                await bot.handle(message(action))
                self.assertEqual(bot.dispatch_chat.await_args.args[3],action)
