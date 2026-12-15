"""Narrow relay installed by the existing bot's VELIA pairing middleware."""
from contextlib import suppress
from datetime import datetime
import hashlib
import hmac
import json
import os
import re
import time

from aiohttp import ClientSession, ClientTimeout, DummyCookieJar

BUTTON = "🎙 Разобрать голосовое"
CALLBACK = "velia:thoughts:open:v1"
RELAY = "https://velyoncore.ai/integrations/telegram/thoughts-relay"
MAX_AUDIO = 3 * 1024 * 1024
SECRET = re.compile(r"[A-Za-z0-9_-]{32,128}\Z")
PAIR = re.compile(r"/start(?:@[A-Za-z][A-Za-z0-9_]{4,31})? note_([A-Za-z0-9_-]{54})\Z", re.I)


def peer_of(message, user=None):
    actor = user if user is not None else getattr(message, "from_user", None)
    chat = getattr(message, "chat", None)
    peer = getattr(actor, "id", None)
    if (type(peer) is not int or peer <= 0 or getattr(actor,"is_bot",False)
            or getattr(chat,"type",None)!="private" or getattr(chat,"id",None)!=peer):
        return None
    return peer


def secret_for(peer, env=None):
    env = os.environ if env is None else env
    if peer is None or env.get("VELIA_TG_THOUGHTS_BRIDGE_ENABLED")!="true":
        return ""
    value = env.get("VELIA_TG_THOUGHTS_RELAY_SECRET","")
    raw = env.get("VELIA_TG_THOUGHTS_PILOTS","").strip()
    pilots = re.split(r"[ ,]+",raw) if raw else []
    if not SECRET.fullmatch(value) or not 1<=len(pilots)<=24 or any(not re.fullmatch(r"[1-9][0-9]{3,15}",part) for part in pilots):
        return ""
    return value if str(peer) in pilots else ""


def sign(body, stamp, secret):
    return hmac.new(secret.encode(),stamp.encode()+b"."+body,hashlib.sha256).hexdigest()


def compact(peer, kind, event_key, date, **body):
    digest = hashlib.sha256(f"{kind}:{peer}:{event_key}".encode()).digest()
    return {"update_id": int.from_bytes(digest[:8],"big") & (2**63-1),
            "message":{"date":date,"from":{"id":peer,"is_bot":False},
                       "chat":{"id":peer,"type":"private"},**body}}


def relay_message(message, peer):
    if peer is None or any(getattr(message,k,None) for k in
       ("forward_origin","forward_date","forward_from","forward_sender_name","via_bot")):
        return None
    epoch = getattr(message,"date",None)
    if isinstance(epoch,datetime):
        epoch = int(epoch.timestamp())
    mid = getattr(message,"message_id",None)
    if type(epoch) is not int or type(mid) is not int:
        return None
    text = str(getattr(message,"text","") or "").strip()
    match = PAIR.fullmatch(text)
    if match:
        return compact(peer,"start",mid,epoch,text="/start note_"+match[1])
    if text in ("/notebook","/notebook_off"):
        return compact(peer,"command",mid,epoch,text=text)
    voice = getattr(message,"voice",None)
    duration, fid = getattr(voice,"duration",None), getattr(voice,"file_id",None)
    size, mime = getattr(voice,"file_size",None), getattr(voice,"mime_type",None)
    if (type(duration) is not int or not 1<=duration<=90 or not isinstance(fid,str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{16,200}",fid)
            or size is not None and (type(size) is not int or not 1<=size<=MAX_AUDIO)
            or mime not in (None,"audio/ogg","audio/opus")):
        return None
    return compact(peer,"voice",mid,epoch,voice={"file_id":fid,"duration":duration,"file_size":size,"mime_type":mime})


def relay_callback(callback, peer, now=time.time):
    ident = getattr(callback,"id",None)
    if (peer is None or getattr(callback,"data",None)!=CALLBACK or not isinstance(ident,str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",ident)):
        return None
    return compact(peer,"callback",ident,int(now()),text="/notebook")


async def forward(payload, secret):
    stamp=str(int(time.time()))
    body=json.dumps(payload,separators=(",",":"),ensure_ascii=True).encode()
    headers={"Content-Type":"application/json","X-Velia-Telegram-Time":stamp,
             "X-Velia-Telegram-Signature":sign(body,stamp,secret)}
    with suppress(Exception):
        async with ClientSession(timeout=ClientTimeout(total=4),cookie_jar=DummyCookieJar(),trust_env=False) as client:
            async with client.post(RELAY,data=body,headers=headers,allow_redirects=False) as response:
                if response.status==200:
                    result=json.loads(await response.content.read(1025))
                    if result.get("ok") is True and result.get("state") in ("accepted","duplicate","ignored","busy","not_armed","limited","armed"):
                        return result["state"]
    return ""
