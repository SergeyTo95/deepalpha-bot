"""Opt-in recognition via a private CPU worker; disabled unless configured."""
import asyncio
import os
import time
from urllib.parse import urlsplit
from aiohttp import ClientSession, ClientTimeout, ClientError
from desktop.mineru_worker import FORMATS, MAX_BYTES, MAX_TEXT, MAX_RESULT
from velia_desktop_routes import AuthenticationUnavailable


def config():
    if os.getenv('VELIA_MINERU_ENABLED')!='true': return None
    url=os.getenv('VELIA_MINERU_INTERNAL_URL','').rstrip('/')
    token=os.getenv('VELIA_MINERU_INTERNAL_TOKEN','')
    try:
        u=urlsplit(url)
        if u.scheme!='http' or not u.hostname or not (u.hostname.endswith('.railway.internal') or u.hostname in ('127.0.0.1','localhost','::1')) or not u.port or u.username or u.password or u.path or u.query or u.fragment or len(token)<32: return None
    except ValueError: return None
    return url, {'Authorization':'Bearer '+token}


def permitted(session):
    return bool(session and (getattr(session,'owner_console',False) is True or os.getenv('VELIA_MINERU_PUBLIC_ENABLED')=='true'))


def setup_mineru_routes(app,*,session_for,same_origin,json_response):
    slot=asyncio.Lock(); recent={}
    async def capability(req):
        conf=config()
        if not conf: return json_response({'available':False})
        try:
            if not permitted(await session_for(req)): return json_response({'available':False})
            # Capability reads must not wake the sleeping CPU service.
            return json_response({'available':True})
        except (ClientError,TimeoutError,AuthenticationUnavailable,ValueError): return json_response({'available':False})
    async def recognize(req):
        def error(code,status):return json_response({'ok':False,'error':code},status)
        if not same_origin(req):return error('invalid_origin',403)
        try: session=await session_for(req)
        except AuthenticationUnavailable:return error('authentication_unavailable',503)
        if not session:return error('unauthorized',401)
        if not permitted(session):return error('recognition_unavailable',403)
        if req.headers.get('X-Velia-Document-Consent')!='1':return error('consent_required',400)
        conf=config()
        if not conf:return error('recognition_unavailable',503)
        if req.content_type not in FORMATS:return error('invalid_document',400)
        now=time.monotonic()
        for key,times in list(recent.items()):
            times[:]=[t for t in times if t>now-3600]
            if not times:recent.pop(key,None)
        if slot.locked() or len(recent.get(session.user_id,[]))>=3 or len(recent)>=2048:return error('busy',429)
        async with slot:
            try:
                async with asyncio.timeout(110):
                    raw=bytearray()
                    async for part in req.content.iter_chunked(65536):
                        raw.extend(part)
                        if len(raw)>MAX_BYTES:return error('document_too_large',413)
                    if not raw:return error('invalid_document',400)
                    recent.setdefault(session.user_id,[]).append(now)
                    async with ClientSession(timeout=ClientTimeout(total=105),trust_env=False) as client:
                        async with client.post(conf[0]+'/parse',data=bytes(raw),headers={**conf[1],'Content-Type':req.content_type},allow_redirects=False) as r:
                            if r.status!=200:return error('busy' if r.status==429 else 'invalid_document' if r.status==400 else 'recognition_unavailable',r.status if r.status in (400,429) else 503)
                            data=bytearray()
                            async for part in r.content.iter_chunked(65536):
                                data.extend(part)
                                if len(data)>MAX_RESULT*2:return error('recognition_unavailable',503)
                            import json
                            result=json.loads(data)
                            text=result.get('markdown')
                            if result.get('ok') is not True or not isinstance(text,str) or not text.strip() or len(text)>MAX_TEXT or result.get('tier') not in ('basic','flash'):return error('recognition_unavailable',503)
                            return json_response({'ok':True,'engine':'MinerU','tier':result['tier'],'markdown':text,'structured':result.get('structured') if isinstance(result.get('structured'),dict) else None,'warning':'verify_against_original'})
            except (ClientError,TimeoutError,ValueError,TypeError,AttributeError):return error('recognition_unavailable',503)
    app.router.add_get('/web-api/v1/documents/recognition',capability)
    app.router.add_post('/web-api/v1/documents/recognize',recognize)
