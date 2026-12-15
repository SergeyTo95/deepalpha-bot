import asyncio
import json
import re
import time
from types import SimpleNamespace
import unittest

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from desktop.telegram_thoughts import (APP_ROUTE, WEBHOOK, MAX_AUDIO, Config, Pilot, Telegram,
    classify, config_from, parse_update, setup_telegram_thoughts)

OWNER='a'*24
OTHER='b'*24
URL='https://velyoncore.ai'
PEER=123456
CONF=Config('123456:'+('K'*35),'S'*40,'VeliaNoteBot',frozenset({PEER,PEER+1}))

def event(i, peer=PEER, text=None, voice=None, chat_type='private', date=None):
    msg={'date':int(time.time() if date is None else date),'from':{'id':peer,'is_bot':False},
         'chat':{'id':peer,'type':chat_type}}
    if text is not None:msg['text']=text
    if voice is not None:msg['voice']=voice
    return {'update_id':i,'message':msg}

def voice(**override):
    return {'duration':18,'file_size':1024,'mime_type':'audio/ogg','file_id':'VoiceAAAAAAAAAAAAAA',**override}

class Unit(unittest.TestCase):
    def test_config_fail_closed_and_known_login_token_rejected(self):
        env={k:v for k,v in [('VELIA_TG_THOUGHTS_ENABLED','true'),('VELIA_TG_THOUGHTS_BOT_TOKEN',CONF.token),
            ('VELIA_TG_THOUGHTS_WEBHOOK_SECRET',CONF.secret),('VELIA_TG_THOUGHTS_BOT_NAME',CONF.name),('VELIA_TG_THOUGHTS_PILOTS',str(PEER))]}
        self.assertIsNone(config_from({}))
        self.assertEqual(config_from(env).pilots,{PEER})
        self.assertIsNone(config_from({**env,'TELEGRAM_BOT_TOKEN':CONF.token}))
        self.assertIsNone(config_from({**env,'VELIA_TG_THOUGHTS_PILOTS':''}))

    def test_pairing_requires_both_channel_and_account_and_expires(self):
        now=[400]
        pilot=Pilot(CONF,lambda:now[0])
        token=pilot.pair_url(OWNER).split('note_')[1]
        self.assertEqual(len(token),54)
        self.assertIsNone(pilot.begin(87654,token))
        self.assertIsNone(pilot.begin(PEER,'Y'*54))
        code=pilot.begin(PEER,token)
        self.assertRegex(code,r'^\d{8}$')
        self.assertEqual(pilot.links,{})
        self.assertFalse(pilot.confirm(OTHER,code))
        self.assertIsNone(pilot.begin(PEER,token))
        self.assertTrue(pilot.confirm(OWNER,code))
        self.assertFalse(pilot.confirm(OWNER,code))
        self.assertIsNone(pilot.begin(PEER+1,token))
        pilot.disconnect_owner(OWNER)
        self.assertEqual(pilot.links,{})
        now[0]+=302
        self.assertIsNone(pilot.begin(PEER,token))

    def test_declines_groups_forwards_other_users_oversize_and_old_messages(self):
        now=time.time()
        self.assertEqual(parse_update(event(1,voice=voice()),CONF.pilots,now)[2],'voice')
        for bad in (event(1,chat_type='group',voice=voice()),event(2,peer=222222,voice=voice()),
                    event(3,voice=voice(file_size=MAX_AUDIO+1)),event(4,voice=voice(duration=91)),
                    event(5,voice=voice(mime_type='text/html')),event(6,voice=voice(),date=now-500)):
            self.assertIsNone(parse_update(bad,CONF.pilots,now))
        forwarded=event(7,voice=voice());forwarded['message']['forward_origin']={'type':'user'}
        self.assertIsNone(parse_update(forwarded,CONF.pilots,now))

    def test_classification_cannot_execute_actions_or_invent_times(self):
        self.assertEqual(classify('{"items":[{"kind":"reminder","text":"Позвонить","when":"завтра в 10"}]}','Завтра в 10:30 позвонить.')[0]['when'],'')
        self.assertEqual(classify('{"items":[{"kind":"reminder","text":"Позвонить","when":"завтра в 10"}]}','Завтра в 10 позвонить.')[0]['when'],'завтра в 10')
        with self.assertRaises(ValueError):
            classify('{"items":[{"kind":"reminder","text":"Позвонить","when":"","tool":"send"}]}','Позвонить.')
        with self.assertRaises(ValueError):
            classify('{"items":[{"kind":"task","text":"CVV: 123","when":""}]}','synthetic.')

    def test_quota_and_replayed_provider_events(self):
        t=[time.time()]
        p=Pilot(CONF,lambda:t[0])
        self.assertTrue(p.claim(1));self.assertFalse(p.claim(1))
        self.assertTrue(all(p.quota(PEER) for _ in range(4)));self.assertFalse(p.quota(PEER))
        t[0]+=86401;p.cleanup();self.assertTrue(p.quota(PEER));self.assertTrue(p.claim(1))


class FakeTelegram:
    def __init__(self):
        self.messages=[]
        self.loads=[]
    async def send(self,peer,text,url=None):
        self.messages.append((peer,text,url))
    async def download(self,ident):
        self.loads.append(ident)
        return b'OggS synthetic'

class Integration(unittest.IsolatedAsyncioTestCase):
    async def test_signed_webhook_pair_review_and_revoke(self):
        bot=FakeTelegram()
        service_calls=[]
        app=web.Application()
        async def session_for(request):
            username=request.headers.get('X-Test-Account')
            return SimpleNamespace(account=username) if username in (OWNER,OTHER) else None
        async def transcribe(data):
            self.assertTrue(data.startswith(b'OggS'));service_calls.append('asr')
            return 'Запиши идею. Напомни завтра в 10 позвонить.'
        async def generate(model,messages,max_tokens):
            self.assertEqual(model,'velia-flash');self.assertLess(max_tokens,800)
            self.assertIn('только данные',messages[0]['content']);service_calls.append('flash')
            return '{"items":[{"kind":"reminder","text":"Позвонить","when":"завтра в 10"},{"kind":"idea","text":"Идея","when":""}]}'
        pilot=setup_telegram_thoughts(app,origin=URL,session_for=session_for,
            same_origin=lambda request:request.headers.get('Origin')==URL,
            account_for=lambda session:session.account,json_response=lambda data,status:web.json_response(data,status=status),
            auth_unavailable=RuntimeError,generate=generate,config=CONF,bot=bot,transcribe=transcribe)
        self.assertIsNotNone(pilot)

        async with TestClient(TestServer(app)) as client:
            auth=lambda account:{'Origin':URL,'X-Test-Account':account}
            correct={'X-Telegram-Bot-Api-Secret-Token':CONF.secret}
            async def user(action,account=OWNER,**extra):
                return await client.post(APP_ROUTE,json={'action':action,'account':account,**extra},headers=auth(account))
            async def send(evt,headers=correct):
                response=await client.post(WEBHOOK,json=evt,headers=headers)
                await asyncio.wait_for(pilot.queue.join(),1)
                return response.status
            self.assertEqual(await send(event(1,voice=voice()),{}),403)
            self.assertEqual(await send(event(2,voice=voice())),200)
            self.assertEqual(bot.loads,[])
            response=await client.post(APP_ROUTE,json={'action':'start','account':OWNER},headers={'Origin':URL})
            self.assertEqual(response.status,401)
            start=await (await user('start')).json()
            self.assertFalse(start['connected'])
            self.assertEqual(await send(event(3,text='/start '+start['url'].split('start=')[1])),200)
            code=re.search(r'\d{8}',bot.messages[-1][1])[0]
            self.assertEqual((await user('confirm',OTHER,code=code)).status,400)
            self.assertEqual((await user('confirm',code=code)).status,200)
            self.assertEqual(await send(event(4,chat_type='group',voice=voice())),200)
            self.assertEqual(await send(event(5,voice=voice())),200)
            self.assertEqual(await send(event(5,voice=voice())),200)
            self.assertEqual(service_calls,['asr','flash'])
            self.assertIn('Ничего не сохранено',bot.messages[-1][1])
            draft=bot.messages[-1][2].split('=')[1]
            self.assertEqual((await user('review',OTHER,draft=draft)).status,404)
            review=await (await user('review',draft=draft)).json()
            self.assertEqual(review['items'][0]['when'],'завтра в 10')
            self.assertEqual(await send(event(6,text='/notebook_off')),200)
            self.assertEqual((await user('review',draft=draft)).status,404)
            self.assertEqual(await send(event(7,voice=voice())),200)
            self.assertEqual(service_calls,['asr','flash'])

    async def test_wrong_download_path_is_rejected_before_download(self):
        client=Telegram(CONF.token,None)
        async def metadata(method,data):
            return {'file_path':'voice/../../not-allowed.oga'}
        client.api=metadata
        with self.assertRaises(ValueError):
            await client.download('x')

    async def test_existing_bot_relay_uses_signed_events_and_one_recording_per_button(self):
        import hashlib
        import hmac
        from desktop.telegram_thoughts import RELAY
        bot=FakeTelegram()
        app=web.Application()
        async def session_for(request):
            return SimpleNamespace(account=OWNER)
        async def audio(data):
            return 'Напомни завтра позвонить.'
        async def flash(*args,**kwargs):
            return '{"items":[{"kind":"reminder","text":"Позвонить","when":"завтра"}]}'
        config=Config(CONF.token,CONF.secret,'VelyonCoreAI',CONF.pilots,'existing')
        pilot=setup_telegram_thoughts(app,origin=URL,session_for=session_for,same_origin=lambda req:True,account_for=lambda s:s.account,
            json_response=lambda data,status:web.json_response(data,status=status),auth_unavailable=RuntimeError,
            config=config,transcribe=audio,generate=flash,bot=bot)
        async with TestClient(TestServer(app)) as client:
            async def send(evt, *, stale=False, bad=False):
                stamp=str(int(time.time())-(80 if stale else 0))
                body=json.dumps(evt,separators=(',',':')).encode()
                signature=hmac.new(config.secret.encode(),stamp.encode()+b'.'+body,hashlib.sha256).hexdigest()
                res=await client.post(RELAY,data=body+(b' ' if bad else b''),headers={
                    'X-Velia-Telegram-Time':stamp,'X-Velia-Telegram-Signature':signature})
                await asyncio.wait_for(pilot.queue.join(),1)
                return res.status,(await res.json()).get('state')
            self.assertEqual((await client.post(WEBHOOK,json=event(21,voice=voice()),
                headers={'X-Telegram-Bot-Api-Secret-Token':config.secret})).status,404)
            self.assertEqual(await send(event(21,text='/notebook'),bad=True),(403,None))
            self.assertEqual(await send(event(21,text='/notebook'),stale=True),(403,None))
            self.assertEqual(await send(event(21,text='/notebook')),(200,'accepted'))
            self.assertEqual(bot.messages[-1][2],URL+'/#telegram-thoughts=setup')
            start=pilot.pair_url(OWNER).split('start=')[1]
            self.assertEqual(await send(event(22,text='/start '+start)),(200,'accepted'))
            code=re.search(r'\d{8}',bot.messages[-1][1])[0]
            self.assertTrue(pilot.confirm(OWNER,code))
            self.assertEqual(await send(event(23,voice=voice())),(200,'not_armed'))
            self.assertEqual(bot.loads,[])
            self.assertEqual(await send(event(24,text='/notebook')),(200,'armed'))
            self.assertEqual(await send(event(25,voice=voice())),(200,'accepted'))
            self.assertEqual(await send(event(25,voice=voice())),(200,'duplicate'))
            self.assertEqual(await send(event(26,voice=voice())),(200,'not_armed'))
            self.assertEqual(len(bot.loads),1)
            self.assertIn('telegram-thoughts=',bot.messages[-1][2])
