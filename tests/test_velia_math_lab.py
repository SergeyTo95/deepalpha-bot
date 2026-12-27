import asyncio
from io import BytesIO
import uuid
from types import SimpleNamespace
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient,TestServer
from pypdf import PdfReader
from desktop.math_lab import LabStore,LabError,polynomial_identity,run_session,report
from desktop.math_lab_routes import setup_math_lab,pdf_bytes,BRAND

@pytest.mark.parametrize('left,right',[('(x+y)^2','x^2+2*x*y+y^2'),('(x-y)*(x+y)','x^2-y^2'),('x/2+x/2','x'),('0','x-x'),('(x+y+z+t)^0','1')])
def test_exact_identity(left,right):
    assert polynomial_identity(left,right)['status']=='verified_identity'

def test_false_identity_and_invalid_expressions():
    assert polynomial_identity('(x+y)^2','x^2+y^2')['difference']==[{'powers':[1,1,0,0],'coefficient':'2'}]
    for expr in ('__import__("os")','x.__class__','1/0','x**99999','x/y','x//2','x[0]','2.5*x','a+x'):
        with pytest.raises(LabError):polynomial_identity(expr,'x')

def data(**kw):return dict(question='Open conjecture test',mode='research',left='',right='',calls=6,minutes=10,public_query='',request_id=str(uuid.uuid4()),**kw)

def test_encrypted_isolation_lease_and_budget(tmp_path):
    t=[100];s=LabStore(sqlite_path=tmp_path/'lab.db',session_key='x'*48,clock=lambda:t[0]);s.initialize()
    payload=data();j=s.create(7,payload);assert s.create(7,payload)['id']==j['id']
    assert s.list(8)==[]
    with pytest.raises(LabError):s.detail(8,j['id'])
    assert b'Open conjecture test' not in (tmp_path/'lab.db').read_bytes()
    x=s.claim(7,j['id'],'planning');s.reserve(7,j['id'],x['lease']);s.control(7,j['id'],'paused')
    with pytest.raises(LabError):s.reserve(7,j['id'],x['lease'])
    x=s.claim(7,j['id'],'planning');t[0]=500
    assert s.detail(7,j['id'])['status']=='interrupted'
    assert s.detail(7,j['id'])['seconds_used']==360


def test_durable_pipeline_model_switch_and_branded_pdf(tmp_path):
    async def scenario():
        s=LabStore(sqlite_path=tmp_path/'lab.db',session_key='x'*48);s.initialize();j=s.create(7,data());calls=[]
        async def identity(session):return {'owner_console':True,'user_id':7}
        async def generate(model,messages,**kw):
            assert kw['strict_cloud'] and kw['max_tokens']==1600
            calls.append(kw['paid']);kw['usage_callback']('flash_luna' if kw['paid'] else 'flash_deepinfra',{'prompt_tokens':100,'completion_tokens':50},0.0001)
            return 'Проверена идея, но гипотеза остаётся недоказанной.'
        for phase in ('planning','running'):
            active=s.claim(7,j['id'],phase);await run_session(s,7,active,object(),identity,generate)
        final=s.detail(7,j['id']);assert final['status']=='completed' and final['used']==6 and calls==[False,False,True,False,True,True]
        assert final['verification']['status']=='not_formally_verified' and abs(final['estimated_cost_usd']-.0006)<1e-8
        text='\n'.join(p.extract_text() for p in PdfReader(BytesIO(pdf_bytes(final))).pages)
        assert BRAND in text and 'формального доказательства нет' in ' '.join(text.split()) and 'гипотеза остаётся' in ' '.join(text.split())
    asyncio.run(scenario())


def test_owner_http_controls_and_cancel_no_further_model_calls(tmp_path):
    async def scenario():
        store=LabStore(sqlite_path=tmp_path/'lab.db',session_key='x'*48);entered=asyncio.Event();release=asyncio.Event();calls=[];owner=SimpleNamespace(user_id=7,owner_console=True,background_jobs=0)
        async def auth(req):return owner if req.headers.get('X-Test-Owner')=='yes' else None
        async def identity(s):return {'owner_console':True,'user_id':7}
        async def gen(*args,**kw):
            calls.append(1);entered.set();await release.wait();return 'test plan'
        app=web.Application();setup_math_lab(app,owner_session=auth,same_origin=lambda r:r.headers.get('X-Velia-Request')=='1',session_identity=identity,handlers={'generate_background':gen,'reserve_background':lambda _:None,'release_background':lambda _:None},store=store)
        async with TestClient(TestServer(app)) as client:
            h={'X-Test-Owner':'yes','X-Velia-Request':'1'};base='/web-api/v1/math-lab'
            assert (await client.get('/math-lab')).status==404
            assert (await client.get(base)).status==404
            assert (await client.post(base,json=data(),headers={'X-Test-Owner':'yes'})).status==403
            assert (await client.get('/math-lab',headers=h)).status==200
            r=await client.post(base,json=data(),headers=h);assert r.status==201;j=(await r.json())['job'];id=j['id']
            assert (await client.get(base+'/'+id+'/pdf')).status==404
            assert (await client.post(base+'/'+id+'/plan',json={},headers=h)).status==200
            await asyncio.wait_for(entered.wait(),2)
            assert (await client.post(base+'/'+id+'/pause',json={},headers=h)).status==200
            await asyncio.sleep(.1);assert store.detail(7,id)['status']=='paused';assert calls==[1]
            assert owner.background_jobs==0
            assert (await client.get(base+'/'+id+'/pdf',headers=h)).status==200
            assert (await client.post(base+'/'+id+'/stop',json={},headers=h)).status==200
            assert (await client.post(base+'/'+id+'/plan',json={},headers=h)).status==409
    asyncio.run(scenario())
