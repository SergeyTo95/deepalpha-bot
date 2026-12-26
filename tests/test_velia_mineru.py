import asyncio
from types import SimpleNamespace
from aiohttp import web
from aiohttp.test_utils import TestClient,TestServer
from desktop import mineru_routes, mineru_worker

def test_config_fails_closed(monkeypatch):
    monkeypatch.setenv('VELIA_MINERU_ENABLED','true'); monkeypatch.setenv('VELIA_MINERU_INTERNAL_TOKEN','a'*32)
    for url in ['https://external.com:443','http://external.com:80','http://mineru.railway.internal:8080/redirect','http://a@mineru.railway.internal:8080','http://mineru.railway.internal']:
        monkeypatch.setenv('VELIA_MINERU_INTERNAL_URL',url);assert mineru_routes.config() is None
    monkeypatch.setenv('VELIA_MINERU_INTERNAL_URL','http://mineru.railway.internal:8080');assert mineru_routes.config()
    monkeypatch.setenv('VELIA_MINERU_ENABLED','false');assert mineru_routes.config() is None

def test_private_route(monkeypatch):
    async def run():
        monkeypatch.setenv('VELIA_MINERU_INTERNAL_TOKEN','x'*32);monkeypatch.setenv('VELIA_MINERU_ENABLED','true')
        calls=[]
        async def parse(raw,mime):
            calls.append((raw,mime));return {'ok':True,'markdown':'Invoice 42','tier':'basic','structured':{'pages':[]}}
        worker=mineru_worker.create_app(parse)
        async with TestServer(worker) as server:
            monkeypatch.setenv('VELIA_MINERU_INTERNAL_URL',str(server.make_url('/')).rstrip('/'))
            async def session(req):return SimpleNamespace(user_id=1,owner_console=req.headers.get('X-Test-Owner','1')=='1') if req.headers.get('X-Test-Login') else None
            app=web.Application();mineru_routes.setup_mineru_routes(app,session_for=session,same_origin=lambda r:r.headers.get('X-Velia-Request')=='1',json_response=lambda d,s=200:web.json_response(d,status=s))
            async with TestClient(TestServer(app)) as c:
                path='/web-api/v1/documents/recognize';h={'Content-Type':'application/pdf','X-Velia-Request':'1','X-Test-Login':'1','X-Velia-Document-Consent':'1'}
                assert (await c.post(path,data=b'pdf',headers={**h,'X-Velia-Request':'0'})).status==403
                assert (await c.post(path,data=b'pdf',headers={**h,'X-Test-Login':''})).status==401
                assert (await c.post(path,data=b'pdf',headers={**h,'X-Velia-Document-Consent':'0'})).status==400
                assert (await c.post(path,data=b'pdf',headers={**h,'X-Test-Owner':'0'})).status==403
                assert not calls
                assert (await (await c.get('/web-api/v1/documents/recognition',headers=h)).json())['available'] is True
                for _ in range(3):
                    result=await c.post(path,data=b'pdf',headers=h);assert result.status==200;assert (await result.json())['markdown']=='Invoice 42'
                assert (await c.post(path,data=b'pdf',headers=h)).status==429
                assert len(calls)==3
    asyncio.run(run())
