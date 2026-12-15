import importlib.util
import os
import sys
import time
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from services import velia_telegram_thoughts_bridge as bridge

PEER=123456
ENV={'VELIA_TG_THOUGHTS_BRIDGE_ENABLED':'true','VELIA_TG_THOUGHTS_PILOTS':str(PEER),'VELIA_TG_THOUGHTS_RELAY_SECRET':'Q'*42}

class CancelHandler(Exception):
    pass

class Keyboard:
    def __init__(self, **kw):self.buttons=[]
    def add(self, *children):self.buttons.extend(children)

def load_middleware():
    stubs={'aiogram.dispatcher.handler':{'CancelHandler':CancelHandler},
        'aiogram.dispatcher.middlewares':{'BaseMiddleware':object},
        'aiogram.types':{'Message':object,'InlineKeyboardMarkup':Keyboard,'InlineKeyboardButton':SimpleNamespace},
        'db.database':{'ensure_user':lambda *a,**k:None,'get_connection':lambda:None},
        'services.velia_chat_service':{'is_velia_chat_enabled_for_user':lambda x:True},
        'services.velia_mobile_auth_service':{'format_pairing_code':lambda x:x}}
    modules={}
    for name,obj in stubs.items():
        module=ModuleType(name);module.__dict__.update(obj);modules[name]=module
    spec=importlib.util.spec_from_file_location('actual_pairing_middleware_for_test','services/velia_telegram_pairing_service.py')
    target=importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules,modules):
        spec.loader.exec_module(target)
    return target

def message(text='',voice=None,peer=PEER,chat='private'):
    return SimpleNamespace(message_id=42,date=int(time.time()),text=text,chat=SimpleNamespace(id=peer,type=chat),
        from_user=SimpleNamespace(id=peer,is_bot=False,username=None,first_name=None),voice=voice,answer=AsyncMock())

def voice():
    return SimpleNamespace(file_id='voiceABCDEFGHIJKLMNOP',duration=10,file_size=100,mime_type='audio/ogg')

class Bridge(unittest.IsolatedAsyncioTestCase):
    async def test_auth_payload_unchanged_only_gets_extra_button_for_pilot(self):
        service=load_middleware()
        m=message('/start velia_connect')
        fake={'ok':True,'pairing_code':'ABCD-EFGH-JKLM-NPQR','expires_in':300}
        with patch.dict(os.environ,{**ENV,'VELIA_MOBILE_API_ENABLED':'true'}), \
             patch.object(service,'create_telegram_pairing_code',return_value=fake) as auth, \
             patch.object(bridge,'forward',new_callable=AsyncMock) as send:
            with self.assertRaises(CancelHandler):
                await service.VeliaTelegramPairingMiddleware().on_pre_process_message(m,{})
            self.assertEqual(auth.call_args.args[0],PEER)
            send.assert_not_awaited()
            fields=m.answer.await_args
            self.assertIn('<code>ABCD-EFGH-JKLM-NPQR</code>',fields.args[0])
            self.assertEqual(fields.kwargs['reply_markup'].buttons[0].callback_data,bridge.CALLBACK)

    async def test_voice_is_relayed_only_after_inline_button_and_only_once(self):
        service=load_middleware()
        mw=service.VeliaTelegramPairingMiddleware()
        cb=SimpleNamespace(data=bridge.CALLBACK,id='callback123',message=message(),
            from_user=SimpleNamespace(id=PEER,is_bot=False),answer=AsyncMock())
        with patch.dict(os.environ,ENV),patch.object(bridge,'forward',new_callable=AsyncMock) as send:
            await mw.on_pre_process_message(message(voice=voice()),{})
            send.assert_not_awaited()
            send.side_effect=['armed','accepted']
            with self.assertRaises(CancelHandler):await mw.on_pre_process_callback_query(cb,{})
            cb.answer.assert_awaited_once()
            with self.assertRaises(CancelHandler):await mw.on_pre_process_message(message(voice=voice()),{})
            await mw.on_pre_process_message(message(voice=voice()),{})
            self.assertEqual(send.await_count,2)
            self.assertEqual(send.await_args_list[0].args[0]['message']['text'],'/notebook')
            self.assertEqual(send.await_args_list[1].args[0]['message']['voice']['duration'],10)

    async def test_existing_nonpilot_and_other_payloads_are_not_touched(self):
        service=load_middleware()
        mw=service.VeliaTelegramPairingMiddleware()
        with patch.dict(os.environ,ENV),patch.object(bridge,'forward',new_callable=AsyncMock) as send:
            for m in (message('/start ref_123'), message('/start'), message(voice=voice(),chat='group'),
                      message('/notebook',peer=PEER+1)):
                await mw.on_pre_process_message(m,{})
            await mw.on_pre_process_callback_query(SimpleNamespace(data='buy_tokens'),{})
            send.assert_not_awaited()

    async def test_forwarded_audio_and_auth_codes_are_not_relayed(self):
        m=message(voice=voice());m.forward_origin={'type':'user'}
        self.assertIsNone(bridge.relay_message(m,PEER))
        self.assertIsNone(bridge.relay_message(message('/start velia_connect'),PEER))
        self.assertIsNone(bridge.relay_message(message('ABCD-EFGH-JKLM-NPQR'),PEER))
