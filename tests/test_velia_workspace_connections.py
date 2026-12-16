import asyncio
import json
from urllib.parse import urlsplit, parse_qs
from types import SimpleNamespace
import sqlite3
import time

from desktop.google_connection_store import GoogleConnectionStore

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer
import desktop.workspace_connections as workspace_module
from desktop.figma_routes import setup_figma_routes
import pytest
from desktop.workspace_connections import WorkspaceConnector, WorkspaceOAuth, safe_cell, GOOGLE_TOOLS
from desktop.figma_connector import FigmaError


@pytest.mark.parametrize('provider',['google','shopify'])
def test_native_oauth_is_owner_bound_and_disconnect_cancels_pending(provider,monkeypatch):
    if provider=='google':
        monkeypatch.setenv('VELIA_GOOGLE_OAUTH_CLIENT_ID','public')
        monkeypatch.setenv('VELIA_GOOGLE_OAUTH_CLIENT_SECRET','private-local-only')
    async def scenario():
        calls=[]
        async def upstream(method,path,*,token,data=None):
            if provider=='google':raise AssertionError('Google OAuth must never call legacy backend')
            assert token=='account-access';calls.append((method,path,data))
            if path.endswith('/begin'):return 200,{'ok':True,'configured':True,'client_id':'public','redirect_uri':'https://backend.example/api/auth/google/callback','scope':'read','state':'signed-state'}
            return 200,{'ok':True,'access_token':'private-access-token','expires_in':3600}
        bridge=WorkspaceConnector(provider);oauth=WorkspaceOAuth(bridge,'https://velia.example',provider,upstream);bridge.oauth=oauth
        if provider=='google':
            async def google_exchange(data):
                assert data['code']=='code' and len(data['code_verifier'])>=43
                return {'ok':True,'access_token':'private-access-token','expires_in':3600}
            oauth.google_exchange=google_exchange
        owner=('7','session-7')
        with oauth.authentication('account-access'):
            start=await oauth.start(owner,options={'shop':'user-shop.myshopify.com'})
            query=parse_qs(urlsplit(start['authorization_url']).query);state=query['state'][0]
            assert query['client_id']==['public'] and 'private-access-token' not in start['authorization_url']
            if provider=='google':
                assert state.startswith('velia_workspace.') and query['code_challenge_method']==['S256']
                assert query['redirect_uri']==['https://velia.example/web-api/v1/velia/oauth/google/callback']
                assert 'private-local-only' not in start['authorization_url']
            with pytest.raises(FigmaError):await oauth.complete(('8','session-8'),state,'code')
            result=await oauth.complete(owner,state,'code',callback_query=[('state',state),('code','code')])
            assert result['connected'] and bridge.connections[owner]['shop']=='user-shop.myshopify.com'
            with pytest.raises(FigmaError):await oauth.complete(owner,state,'code')
            await oauth.start(owner,options={'shop':'user-shop.myshopify.com'})
            bridge.disconnect(owner)
            assert not oauth.pending and not bridge.connections
        assert sum(path.endswith('/token') for _,path,_ in calls)==(0 if provider=='google' else 1)
    asyncio.run(scenario())

def test_google_draft_and_sheet_calls_have_receipts_and_do_not_send_mail():
    async def scenario():
        calls=[]
        async def api(connection,method,path,**kwargs):
            assert connection['token']=='private-access-token';calls.append((method,path,kwargs))
            if path=='/v1/userinfo':return {'email':'user@example.com'}
            if path=='/v4/spreadsheets':return {'spreadsheetId':'sheet-1','spreadsheetUrl':'https://docs.google.com/spreadsheets/d/sheet-1'}
            if path.endswith('/drafts'):return {'id':'draft-1'}
            return {'updatedCells':2}
        bridge=WorkspaceConnector('google',api);owner=('7','s');linked=await bridge.connect(owner,'private-access-token',oauth_expires=4000000000)
        assert (await bridge.verify(owner))['connected']
        base={'connection_id':linked['connection_id'],'request_id':'request-1234','run_id':'run-12345','operation_id':'operation-1234'}
        args={**base,'name':'gmail_draft','arguments':{'to':'client@example.com','subject':'Предложение','body':'Добрый день'}}
        result=await bridge.call(owner,args);assert 'draft-1' in result['text'] and 'false' in result['text']
        assert await bridge.call(owner,args)==result
        await bridge.call(owner,{**base,'operation_id':'operation-2345','name':'sheets_create','arguments':{'title':'Доход','rows':[['A','B'],['Итог','=SUM(B1:B2)']]}})
        assert len([path for _,path,_ in calls if path.endswith('/drafts')])==1
        assert not any('send' in path for _,path,_ in calls)
        assert calls[-1][2]['data']['values'][1][1]=='=SUM(B1:B2)'
        with pytest.raises(FigmaError):await bridge.call(('8','s'),args)
        bridge.disconnect(owner)
        with pytest.raises(FigmaError):await bridge.call(owner,args)
    asyncio.run(scenario())


def test_invalid_rows_do_not_create_an_empty_spreadsheet():
    async def scenario():
        async def api(*args,**kwargs):raise AssertionError('Invalid request must not reach Google')
        bridge=WorkspaceConnector('google',api)
        with pytest.raises(FigmaError):await bridge.execute({},'sheets_create',{'title':'x','rows':[]})
    asyncio.run(scenario())


def test_formulas_cannot_fetch_urls_or_execute_external_commands():
    assert safe_cell('=SUM(B2:B6)')=='=SUM(B2:B6)'
    for value in ['=IMPORTXML("https://example.com","a")','=WEBSERVICE("x")',"=cmd|' /C calc'!A0",'+IMPORTDATA("https://example.com")','\t=IMPORTDATA("x")']:
        assert safe_cell(value).startswith("'")


def test_disconnect_during_authorization_prevents_new_pending_state():
    async def scenario():
        started=asyncio.Event();resume=asyncio.Event()
        async def upstream(*args,**kwargs):
            started.set();await resume.wait()
            return 200,{'ok':True,'configured':True,'client_id':'public','redirect_uri':'https://backend.example/callback','scope':'read','state':'signed-state'}
        bridge=WorkspaceConnector('shopify');oauth=WorkspaceOAuth(bridge,'https://velia.example','shopify',upstream);bridge.oauth=oauth
        owner=('7','s')
        task=asyncio.create_task(oauth.start(owner,options={'shop':'user-shop.myshopify.com'}))
        await started.wait();bridge.disconnect(owner);resume.set()
        with pytest.raises(FigmaError,match='cancelled'):await task
        assert not oauth.pending and not bridge.connections
    asyncio.run(scenario())


def test_google_auth_requires_velia_gateway_credentials_not_legacy_backend(monkeypatch):
    monkeypatch.delenv('VELIA_GOOGLE_OAUTH_CLIENT_ID',raising=False)
    monkeypatch.delenv('VELIA_GOOGLE_OAUTH_CLIENT_SECRET',raising=False)
    monkeypatch.setenv('GOOGLE_CLIENT_ID','legacy-client')
    monkeypatch.setenv('GOOGLE_CLIENT_SECRET','legacy-secret')
    bridge=WorkspaceConnector('google')
    async def forbidden(*args,**kwargs):raise AssertionError('legacy Google OAuth backend must not be called')
    oauth=WorkspaceOAuth(bridge,'https://velia.example','google',forbidden)
    assert oauth.google_config()['configured'] is False
    with pytest.raises(FigmaError,match='not_configured'):
        asyncio.run(oauth.start(('7','session-7')))
    assert not oauth.pending


def test_google_token_exchange_is_direct_and_keeps_all_secrets_in_gateway(monkeypatch):
    monkeypatch.setenv('VELIA_GOOGLE_OAUTH_CLIENT_ID','velia-public-client')
    monkeypatch.setenv('VELIA_GOOGLE_OAUTH_CLIENT_SECRET','gateway-private-secret')
    calls=[]
    class Response:
        status=200
        class Content:
            async def read(self,limit):
                assert limit==64001
                return json.dumps({'access_token':'velia-oauth-token-12345','expires_in':3600,
                                   'refresh_token':'must-not-appear','id_token':'also-private'}).encode()
        content=Content()
        async def __aenter__(self):return self
        async def __aexit__(self,*_args):return None
    class Session:
        def __init__(self,**kwargs):
            assert kwargs['trust_env'] is False
        async def __aenter__(self):return self
        async def __aexit__(self,*_args):return None
        def post(self,url,**kwargs):
            calls.append((url,kwargs))
            return Response()
    monkeypatch.setattr(workspace_module,'ClientSession',Session)
    bridge=WorkspaceConnector('google')
    async def forbidden(*args,**kwargs):raise AssertionError('legacy backend not allowed')
    oauth=WorkspaceOAuth(bridge,'https://velia.example','google',forbidden)
    async def scenario():
        assert (await oauth.backend('config'))['configured'] is True
        result=await oauth.google_exchange({'code':'google-code','code_verifier':'v'*64})
        assert result=={'ok':True,'access_token':'velia-oauth-token-12345','refresh_token':'must-not-appear','expires_in':3600}
    asyncio.run(scenario())
    assert calls[0][0]=='https://oauth2.googleapis.com/token'
    assert calls[0][1]['allow_redirects'] is False
    assert calls[0][1]['data']['client_id']=='velia-public-client'
    assert calls[0][1]['data']['client_secret']=='gateway-private-secret'
    assert calls[0][1]['data']['redirect_uri']=='https://velia.example/web-api/v1/velia/oauth/google/callback'
    assert calls[0][1]['data']['code_verifier']=='v'*64
    with pytest.raises(FigmaError,match='invalid_callback'):
        asyncio.run(oauth.google_exchange({'code':'google-code','code_verifier':'short'}))


def test_velia_google_oauth_callback_is_same_origin_session_bound_and_one_use(monkeypatch):
    monkeypatch.setenv('VELIA_GOOGLE_OAUTH_CLIENT_ID','velia-public-client')
    monkeypatch.setenv('VELIA_GOOGLE_OAUTH_CLIENT_SECRET','gateway-private-secret')
    async def scenario():
        bridge=WorkspaceConnector('google')
        async def forbidden(*args,**kwargs):raise AssertionError('must not visit backend for Google')
        oauth=WorkspaceOAuth(bridge,'https://velia.example','google',forbidden)
        exchanges=[]
        async def google_exchange(data):
            exchanges.append(data['code'])
            return {'ok':True,'access_token':'velia-oauth-token-12345','expires_in':3600}
        oauth.google_exchange=google_exchange
        app=web.Application()
        async def session_for(request):
            identity=request.headers.get('X-User')
            return SimpleNamespace(user_id=int(identity),id='session-'+identity,access='access') if identity else None
        setup_figma_routes(app,session_for=session_for,
            same_origin=lambda request:request.headers.get('Origin')=='https://velia.example',
            json_response=lambda data,status=200:web.json_response(data,status=status),
            connector=bridge,oauth=oauth,provider='google',prefix='/web-api/v1/connections/google')
        async with TestServer(app) as server, ClientSession() as browser:
            headers={'Origin':'https://velia.example','X-User':'7'}
            auth=await browser.post(server.make_url('/web-api/v1/connections/google/authorize'),
                                    headers=headers,json={})
            assert auth.status==200
            query=parse_qs(urlsplit((await auth.json())['authorization_url']).query)
            assert query['redirect_uri']==['https://velia.example/web-api/v1/velia/oauth/google/callback']
            assert query['code_challenge_method']==['S256']
            state=query['state'][0]
            callback=server.make_url('/web-api/v1/velia/oauth/google/callback')
            wrong=await browser.get(callback,params={'state':state,'code':'secret-code'},
                                    headers={'X-User':'8'},allow_redirects=False)
            assert wrong.status==303 and wrong.headers['Location']=='/?connection=google&result=error'
            answer=await browser.get(callback,params={'state':state,'code':'secret-code'},
                                     headers=headers,allow_redirects=False)
            assert answer.status==303 and answer.headers['Location']=='/?connection=google&result=connected'
            assert answer.headers['Cache-Control']=='no-store'
            assert answer.headers['Referrer-Policy']=='no-referrer'
            assert 'secret-code' not in answer.headers['Location']
            replay=await browser.get(callback,params={'state':state,'code':'secret-code'},
                                     headers=headers,allow_redirects=False)
            assert replay.headers['Location']=='/?connection=google&result=error'
            assert exchanges==['secret-code']
    asyncio.run(scenario())


def google_durable_store(tmp_path):
    return GoogleConnectionStore(None,sqlite_path=str(tmp_path/'google.db'),
        session_key='temporary-fixture-session-secret-that-is-never-in-repository-config')


def test_google_credentials_are_encrypted_per_account_and_can_be_revoked(tmp_path):
    store=google_durable_store(tmp_path)
    now=time.time()
    store.save('user-101',access_token='access-token-not-plaintext-012345',
        refresh_token='refresh-token-not-plaintext-012345',expires_at=now+3600,
        client_id='velia-public-client')
    with sqlite3.connect(str(tmp_path/'google.db')) as connection:
        row=connection.execute('SELECT account_hash,encrypted FROM velia_google_oauth_connections').fetchone()
    assert row and 'user-101' not in str(row)
    assert 'access-token-not-plaintext' not in str(row)
    assert 'refresh-token-not-plaintext' not in str(row)
    assert row[0]!=store._key('user-102')
    assert store.load('user-102',client_id='velia-public-client') is None
    assert store.load('user-101',client_id='other-google-client') is None
    record=store.load('user-101',client_id='velia-public-client')
    assert record['access_token']=='access-token-not-plaintext-012345'
    assert record['refresh_token']=='refresh-token-not-plaintext-012345'
    store.delete('user-101')
    assert store.load('user-101',client_id='velia-public-client') is None


def test_google_connection_survives_gateway_restart_and_new_browser_session(tmp_path,monkeypatch):
    monkeypatch.setenv('VELIA_GOOGLE_OAUTH_CLIENT_ID','velia-public-client')
    monkeypatch.setenv('VELIA_GOOGLE_OAUTH_CLIENT_SECRET','fixture-client-secret')
    store=google_durable_store(tmp_path)
    calls=[]
    async def fake(connection,method,path,**kwargs):
        assert connection['token']=='access-token-not-plaintext-012345'
        calls.append(path)
        if path=='/v1/userinfo':return {'email':'valid@gmail.test'}
        return {'ok':True}
    async def backend_forbidden(*args,**kwargs):
        raise AssertionError('Google must not use legacy backend')
    async def scenario():
        first=WorkspaceConnector('google',request=fake,persistent_store=store)
        first.oauth=WorkspaceOAuth(first,'https://velia.example','google',backend_forbidden)
        await first.connect(('user-101','browser-old'),'access-token-not-plaintext-012345',
            oauth_expires=time.time()+3600,refresh_token='refresh-token-not-plaintext-012345')
        assert first.status(('user-101','browser-old'))['connected']
        # A new gateway process starts with a completely empty in-memory connector.
        restarted=WorkspaceConnector('google',request=fake,persistent_store=store)
        restarted.oauth=WorkspaceOAuth(restarted,'https://velia.example','google',backend_forbidden)
        new_owner=('user-101','browser-new')
        assert restarted.status(new_owner)['connected'] is False
        await restarted.restore(new_owner)
        assert restarted.status(new_owner)['connected'] is True
        assert (await restarted.verify(new_owner))['connected'] is True
        assert 'calendar_events_list' in {t['name'] for t in restarted.catalog(new_owner)}
        assert '/v1/userinfo' in calls
        await restarted.forget(new_owner)
        assert restarted.status(new_owner)['connected'] is False
    asyncio.run(scenario())
    assert store.load('user-101',client_id='velia-public-client') is None


def test_google_refresh_and_invalid_grant_are_handled_without_losing_other_users(tmp_path,monkeypatch):
    monkeypatch.setenv('VELIA_GOOGLE_OAUTH_CLIENT_ID','velia-public-client')
    monkeypatch.setenv('VELIA_GOOGLE_OAUTH_CLIENT_SECRET','fixture-client-secret')
    store=google_durable_store(tmp_path)
    store.save('user-101',access_token='old-access-token-012345',
        refresh_token='refresh-token-not-plaintext-012345',expires_at=time.time()+2,
        client_id='velia-public-client')
    store.save('user-102',access_token='other-access-token-012345',
        refresh_token='other-refresh-token-012345',expires_at=time.time()+3500,
        client_id='velia-public-client')
    async def fake(connection,method,path,**kwargs):
        assert connection['token']=='new-access-token-012345'
        return {'email':'valid@gmail.test'} if path=='/v1/userinfo' else {}
    async def forbidden(*args,**kwargs):raise AssertionError('legacy Google backend invoked')
    async def scenario():
        connector=WorkspaceConnector('google',request=fake,persistent_store=store)
        oauth=WorkspaceOAuth(connector,'https://velia.example','google',forbidden)
        connector.oauth=oauth
        calls=[]
        async def refresh(token):
            calls.append(token)
            return {'ok':True,'access_token':'new-access-token-012345',
                    'refresh_token':None,'expires_in':3600}
        oauth.google_refresh=refresh
        await connector.restore(('user-101','new-session'))
        assert connector.status(('user-101','new-session'))['connected']
        assert calls==['refresh-token-not-plaintext-012345']
        assert (await connector.verify(('user-101','new-session')))['connected']
        record=store.load('user-101',client_id='velia-public-client')
        assert record['access_token']=='new-access-token-012345'
        assert record['refresh_token']=='refresh-token-not-plaintext-012345'
        # A revoked Google token is deleted only for the affected account.
        store.save('user-103',access_token='revoked-access-token-012345',
            refresh_token='revoked-refresh-token-012345',expires_at=time.time()+2,
            client_id='velia-public-client')
        async def revoked(token):
            raise FigmaError('connection_authorization_revoked',409)
        oauth.google_refresh=revoked
        await connector.restore(('user-103','new-session'))
        assert connector.status(('user-103','new-session'))['connected'] is False
        assert store.load('user-103',client_id='velia-public-client') is None
        assert store.load('user-102',client_id='velia-public-client') is not None
    asyncio.run(scenario())



def test_google_status_and_chat_verify_restore_database_after_railway_sleep(tmp_path,monkeypatch):
    monkeypatch.setenv('VELIA_GOOGLE_OAUTH_CLIENT_ID','velia-public-client')
    monkeypatch.setenv('VELIA_GOOGLE_OAUTH_CLIENT_SECRET','fixture-client-secret')
    store=google_durable_store(tmp_path)
    store.save('7',access_token='access-token-not-plaintext-012345',
        refresh_token='refresh-token-not-plaintext-012345',
        expires_at=time.time()+3600,client_id='velia-public-client')
    async def fake(connection,method,path,**kwargs):
        assert connection['token']=='access-token-not-plaintext-012345'
        return {'email':'valid@gmail.test'} if path=='/v1/userinfo' else {}
    async def forbidden(*args,**kwargs):
        raise AssertionError('The legacy backend is not used by Google OAuth')
    async def scenario():
        bridge=WorkspaceConnector('google',request=fake,persistent_store=store)
        oauth=WorkspaceOAuth(bridge,'https://velia.example','google',forbidden)
        app=web.Application()
        async def session_for(request):
            uid=request.headers.get('X-User')
            return SimpleNamespace(user_id=uid,id='browser-new',access='access') if uid else None
        setup_figma_routes(app,session_for=session_for,
            same_origin=lambda request:request.headers.get('Origin')=='https://velia.example',
            json_response=lambda data,status=200:web.json_response(data,status=status),
            connector=bridge,oauth=oauth,provider='google',prefix='/web-api/v1/connections/google')
        async with TestServer(app) as server, ClientSession() as client:
            status=await client.get(server.make_url('/web-api/v1/connections/google/status'),
                                    headers={'X-User':'7'})
            assert status.status==200
            details=await status.json()
            assert details['connected'] is True
            assert 'access-token-not-plaintext-012345' not in json.dumps(details)
            verify=await client.post(server.make_url('/web-api/v1/connections/google/verify'),
                headers={'X-User':'7','Origin':'https://velia.example'},json={})
            assert verify.status==200
            assert (await verify.json())['connected'] is True
            stranger=await client.get(server.make_url('/web-api/v1/connections/google/status'),
                                      headers={'X-User':'8'})
            assert (await stranger.json())['connected'] is False
            disconnect=await client.post(server.make_url('/web-api/v1/connections/google/disconnect'),
                headers={'X-User':'7','Origin':'https://velia.example'},json={})
            assert disconnect.status==200
            assert (await disconnect.json())['connected'] is False
            again=await client.get(server.make_url('/web-api/v1/connections/google/status'),
                                  headers={'X-User':'7'})
            assert (await again.json())['connected'] is False
    asyncio.run(scenario())
    assert store.load('7',client_id='velia-public-client') is None


def test_calendar_read_errors_are_not_misreported_as_uncertain_writes():
    async def scenario():
        calls=[]
        async def fake(connection,method,path,**kwargs):
            calls.append(path)
            if path=='/v1/userinfo':return {'email':'fixture@example.test'}
            raise FigmaError('connection_calendar_api_disabled',503)
        bridge=WorkspaceConnector('google',request=fake)
        owner=('7','session-a')
        linked=await bridge.connect(owner,'fixture-access-token-012345',oauth_expires=time.time()+3600)
        data={'connection_id':linked['connection_id'],'request_id':'request-calendar-1234',
              'run_id':'run-calendar-1234','operation_id':'read-calendar-1234',
              'name':'calendar_events_list','arguments':{'time_min':'2026-11-10T00:00:00+03:00',
                                                          'time_max':'2026-11-11T00:00:00+03:00'}}
        for _ in range(2):
            with pytest.raises(FigmaError) as error:
                await bridge.call(owner,data)
            assert error.value.code=='connection_calendar_api_disabled'
            assert error.value.status==503
            assert data['operation_id'] not in bridge.connections[owner]['receipts']
        assert calls.count('/calendar/v3/calendars/primary/events')==2
    asyncio.run(scenario())


@pytest.mark.parametrize('provider_status,error_body,expected_code',[
    (403,{'error':{'details':[{'reason':'SERVICE_DISABLED'}]}},'connection_calendar_api_disabled'),
    (403,{'error':{'errors':[{'reason':'accessNotConfigured'}]}},'connection_calendar_api_disabled'),
    (403,{'error':{'details':[{'reason':'ACCESS_TOKEN_SCOPE_INSUFFICIENT'}]}},'connection_calendar_permissions_required'),
    (403,{'error':{'errors':[{'reason':'rateLimitExceeded'}]}},'connection_calendar_rate_limited'),
    (400,{'error':{'message':'private calendar event data must not leak'}},'connection_calendar_request_invalid'),
    (403,{'error':{'message':'confidential user data'}},'connection_access_denied')
])
def test_calendar_api_errors_have_safe_actionable_status(monkeypatch,provider_status,error_body,expected_code):
    class FakeResponse:
        status=provider_status
        class Content:
            async def read(self,limit):
                assert limit==8193
                return json.dumps(error_body).encode()
        content=Content()
        async def __aenter__(self):return self
        async def __aexit__(self,*_args):return None
    class FakeSession:
        def __init__(self,**kwargs):assert kwargs['trust_env'] is False
        async def __aenter__(self):return self
        async def __aexit__(self,*_args):return None
        def request(self,method,url,**kwargs):
            assert url=='https://www.googleapis.com/calendar/v3/calendars/primary/events'
            assert kwargs['allow_redirects'] is False
            return FakeResponse()
    monkeypatch.setattr(workspace_module,'ClientSession',FakeSession)
    bridge=WorkspaceConnector('google')
    with pytest.raises(FigmaError) as raised:
        asyncio.run(bridge.api({'token':'private-google-token-012345'},'GET','/calendar/v3/calendars/primary/events'))
    assert raised.value.code==expected_code
    assert raised.value.code not in json.dumps(error_body)


def test_uncertain_write_receipt_stays_conservative_when_google_write_fails():
    async def scenario():
        async def fake(connection,method,path,**kwargs):
            if path=='/v1/userinfo':return {'email':'fixture@example.test'}
            raise FigmaError('connection_unavailable',503)
        bridge=WorkspaceConnector('google',request=fake)
        owner=('7','session-a')
        linked=await bridge.connect(owner,'fixture-access-token-012345',oauth_expires=time.time()+3600)
        data={'connection_id':linked['connection_id'],'request_id':'request-create-1234',
              'run_id':'run-create-1234','operation_id':'create-event-1234',
              'name':'calendar_event_create','arguments':{'title':'Meeting',
                  'start':'2026-11-10T15:00:00+03:00','end':'2026-11-10T16:00:00+03:00'}}
        with pytest.raises(FigmaError) as error:
            await bridge.call(owner,data)
        assert error.value.code=='figma_execution_uncertain'
        assert data['operation_id'] in bridge.connections[owner]['receipts']
    asyncio.run(scenario())


@pytest.mark.parametrize('args,code',[
    ({'title':'Test Velia','start':'2026-11-11T15:00:00','end':'2026-11-11T15:30:00'}, 'connection_calendar_timezone_required'),
    ({'title':'Test Velia','start':'2026-11-11T15:30:00+03:00',
      'end':'2026-11-11T15:00:00+03:00'}, 'connection_calendar_range_invalid'),
    ({'title':'Test Velia','start':'2026-11-11T15:00:00+00:00',
      'end':'2026-11-11T15:30:00+00:00','time_zone':'Europe/Istanbul'}, 'connection_calendar_timezone_offset_conflict'),
    ({'title':'Test Velia','start':'bad-time','end':'2026-11-11T15:30:00+03:00'}, 'connection_calendar_time_invalid'),
    ({'title':'Test Velia','start':'2026-11-11T15:00:00+03:00',
      'end':'2026-11-11T15:30:00+03:00','attendees':['unauthorized@example.com']}, 'connection_invalid_arguments')
])
def test_calendar_write_preflight_rejects_invalid_inputs_before_any_receipt(args,code):
    async def scenario():
        calls=[]
        async def fake(connection,method,path,**kwargs):
            calls.append(path)
            return {'email':'fixture@example.test'}
        bridge=WorkspaceConnector('google',request=fake)
        owner=('7','session-calendar')
        conn=await bridge.connect(owner,'fixture-access-token-012345',oauth_expires=time.time()+3600)
        payload={'connection_id':conn['connection_id'],'request_id':'calendar-create-12345',
                 'run_id':'calendar-run-12345','operation_id':'create-calendar-12345',
                 'name':'calendar_event_create','arguments':args}
        with pytest.raises(FigmaError) as error:
            await bridge.call(owner,payload)
        assert error.value.code==code
        assert not bridge.connections[owner]['receipts']
        assert not bridge.connections[owner]['runs']
        assert all(not path.startswith('/calendar/') for path in calls)
    asyncio.run(scenario())


def test_calendar_valid_write_can_reuse_operation_after_preflight_rejection():
    async def scenario():
        calls=[]
        async def fake(connection,method,path,**kwargs):
            calls.append(path)
            if path=='/calendar/v3/calendars/primary/events':
                return {'id':'google-event-id-123','summary':kwargs['data']['summary']}
            if path=='/calendar/v3/calendars/primary/events/google-event-id-123':
                return {'id':'google-event-id-123','summary':'Test Velia','status':'confirmed'}
            return {'email':'fixture@example.test'}
        bridge=WorkspaceConnector('google',request=fake)
        owner=('7','session-calendar')
        conn=await bridge.connect(owner,'fixture-access-token-012345',oauth_expires=time.time()+3600)
        base={'connection_id':conn['connection_id'],'request_id':'calendar-create-12345',
              'run_id':'calendar-run-12345','operation_id':'create-calendar-12345',
              'name':'calendar_event_create'}
        with pytest.raises(FigmaError):
            await bridge.call(owner,{**base,'arguments':{
                'title':'Test Velia','start':'2026-11-11T15:00:00','end':'2026-11-11T15:30:00'}})
        result=await bridge.call(owner,{**base,'arguments':{
            'title':'Test Velia','start':'2026-11-11T15:00:00+03:00',
            'end':'2026-11-11T15:30:00+03:00','time_zone':'Europe/Istanbul'}})
        assert 'google-event-id-123' in result['text']
        assert calls.count('/calendar/v3/calendars/primary/events')==1
    asyncio.run(scenario())


# Calendar regression checks run in the existing gateway Docker qualification.
def execute(name, arguments, payload):
    calls = []
    async def fake(connection, method, path, *, data=None, params=None, plain=False):
        calls.append((method, path, data, params))
        return payload
    connector = WorkspaceConnector('google', request=fake)
    result = asyncio.run(connector.execute({'token': 'test-only'}, name, arguments))
    return result, calls


def test_calendar_tools_are_part_of_google_without_displacing_gmail():
    names = {item['name'] for item in GOOGLE_TOOLS}
    assert {'gmail_search', 'gmail_read', 'gmail_draft'} <= names
    assert {'calendar_events_list', 'calendar_freebusy', 'calendar_event_create'} <= names


def test_calendar_list_is_bounded_and_discards_unrequested_personal_data():
    args={'time_min':'2027-01-01T09:00:00+03:00', 'time_max':'2027-01-02T09:00:00+03:00'}
    result, calls=execute('calendar_events_list',args,{'items':[{
        'id':'event-1','summary':'Meeting','start':{'dateTime':args['time_min']},
        'end':{'dateTime':args['time_max']},'description':'private','attendees':[{'email':'private@example.com'}],
        'htmlLink':'https://calendar.google.com/calendar/event?eid=123'}], 'timeZone':'Europe/Istanbul'})
    assert len(result['events'])==1
    assert 'description' not in result['events'][0] and 'attendees' not in result['events'][0]
    assert calls[0][0:2]==('GET','/calendar/v3/calendars/primary/events')
    assert calls[0][3]['singleEvents']=='true'
    assert calls[0][3]['maxResults']<=50


def test_calendar_freebusy_reads_one_primary_calendar_without_writing_events():
    args={'time_min':'2027-01-01T09:00:00+03:00','time_max':'2027-01-02T09:00:00+03:00','time_zone':'Europe/Istanbul'}
    result, calls=execute('calendar_freebusy',args,{'calendars':{'primary':{'busy':[{'start':args['time_min'],'end':args['time_max']}]}}})
    assert len(result['busy'])==1
    assert calls[0][0:2]==('POST','/calendar/v3/freeBusy')
    assert calls[0][2]['items']==[{'id':'primary'}]
    assert calls[0][2]['timeZone']=='Europe/Istanbul'


def test_calendar_create_is_one_event_without_guest_invitations():
    args={'title':'Investor discussion','start':'2027-01-01T12:00:00+03:00',
          'end':'2027-01-01T13:00:00+03:00','time_zone':'Europe/Istanbul','location':'Office'}
    result, calls=execute('calendar_event_create',args,{'id':'created-1','summary':args['title']})
    assert result['created'] and result['verified'] and result['invitations_sent'] is False
    assert len(calls)==2
    assert calls[1][0:2]==('GET','/calendar/v3/calendars/primary/events/created-1')
    assert calls[0][0:2]==('POST','/calendar/v3/calendars/primary/events')
    assert calls[0][3]=={'sendUpdates':'none'}
    assert calls[0][2]['start']['timeZone']=='Europe/Istanbul'
    assert 'attendees' not in calls[0][2]


@pytest.mark.parametrize('arguments',[
    {'time_min':'2027-01-01T12:00:00','time_max':'2027-01-02T12:00:00+03:00'},
    {'time_min':'2027-01-02T12:00:00+03:00','time_max':'2027-01-01T12:00:00+03:00'},
    {'time_min':'2027-01-01T12:00:00+03:00','time_max':'2027-04-01T12:00:00+03:00'},
    {'time_min':'2027-01-01T12:00:00+03:00','time_max':'2027-01-02T12:00:00+03:00','time_zone':'Invalid/Somewhere'}
])
def test_bad_calendar_ranges_fail_before_request(arguments):
    name='calendar_freebusy' if 'time_zone' in arguments else 'calendar_events_list'
    with pytest.raises(FigmaError):
        execute(name,arguments,{})


def test_calendar_create_rejects_naive_or_reverse_times():
    for start,end in [
        ('2027-01-01T12:00:00','2027-01-01T13:00:00+03:00'),
        ('2027-01-01T13:00:00+03:00','2027-01-01T12:00:00+03:00'),
        ('2027-01-01T12:00:00+03:00','2027-01-03T13:00:00+03:00')]:
        with pytest.raises(FigmaError):
            execute('calendar_event_create',{'title':'Meeting','start':start,'end':end},{})

def test_calendar_create_rejects_daylight_saving_offset_conflict():
    with pytest.raises(FigmaError):
        execute('calendar_event_create',{'title':'DST gap',
            'start':'2027-03-14T02:30:00-05:00','end':'2027-03-14T03:30:00-05:00',
            'time_zone':'America/New_York'}, {})


@pytest.mark.parametrize('provider_status,reason,code',[
    (403,'SERVICE_DISABLED','connection_gmail_api_disabled'),
    (403,'ACCESS_TOKEN_SCOPE_INSUFFICIENT','connection_gmail_permissions_required'),
    (429,'rateLimitExceeded','connection_gmail_rate_limited'),
    (400,'invalidArgument','connection_gmail_request_invalid'),
    (503,'backendError','figma_execution_uncertain'),
])
def test_gmail_draft_distinguishes_rejection_from_uncertain_write(monkeypatch,provider_status,reason,code):
    calls=[]
    class Response:
        def __init__(self,status,payload):
            self.status=status
            self.payload=payload
            self.content=self
        async def read(self,limit):return json.dumps(self.payload).encode()
        async def iter_chunked(self,size):
            raw=json.dumps(self.payload).encode()
            for start in range(0,len(raw),7):yield raw[start:start+7]
        async def __aenter__(self):return self
        async def __aexit__(self,*args):return None
    class Session:
        def __init__(self,**kwargs):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*args):return None
        def request(self,method,url,**kwargs):
            calls.append((method,url))
            if url.endswith('/userinfo'):return Response(200,{'email':'fixture@example.test'})
            assert url.endswith('/drafts')
            return Response(provider_status,{'error':{'details':[{'reason':reason}],'message':'private data'}})
    monkeypatch.setattr(workspace_module,'ClientSession',Session)
    async def scenario():
        bridge=WorkspaceConnector('google')
        owner=('7','s')
        linked=await bridge.connect(owner,'private-access-token',oauth_expires=4000000000)
        data={'connection_id':linked['connection_id'],'request_id':'request-1234','run_id':'run-12345',
              'operation_id':'operation-1234','name':'gmail_draft',
              'arguments':{'to':'client@example.com','subject':'Test','body':'Test'}}
        with pytest.raises(FigmaError) as error:
            await bridge.call(owner,data)
        assert error.value.code==code
        assert ('operation-1234' in bridge.connections[owner]['receipts'])==(provider_status==503)
        if provider_status==503:
            with pytest.raises(FigmaError,match='execution_uncertain'):
                await bridge.call(owner,data)
        assert sum(url.endswith('/drafts') for _,url in calls)==1
    asyncio.run(scenario())


def test_gmail_missing_draft_id_is_not_a_success():
    async def scenario():
        async def fake(connection,method,path,**kwargs):
            if path=='/v1/userinfo':return {'email':'fixture@example.test'}
            return {}
        bridge=WorkspaceConnector('google',fake)
        owner=('7','s')
        linked=await bridge.connect(owner,'private-access-token',oauth_expires=4000000000)
        data={'connection_id':linked['connection_id'],'request_id':'request-1234','run_id':'run-12345',
              'operation_id':'operation-1234','name':'gmail_draft',
              'arguments':{'to':'client@example.com','subject':'Test','body':'Test'}}
        with pytest.raises(FigmaError,match='execution_uncertain'):
            await bridge.call(owner,data)
        assert 'operation-1234' in bridge.connections[owner]['receipts']
    asyncio.run(scenario())


def test_google_partial_document_write_remains_uncertain_after_explicit_rejection(monkeypatch):
    calls=[]
    class Response:
        def __init__(self,status,payload):
            self.status=status
            self.payload=payload
            self.content=self
        async def read(self,limit):return json.dumps(self.payload).encode()
        async def iter_chunked(self,size):
            raw=json.dumps(self.payload).encode()
            for start in range(0,len(raw),7):yield raw[start:start+7]
        async def __aenter__(self):return self
        async def __aexit__(self,*args):return None
    class Session:
        def __init__(self,**kwargs):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*args):return None
        def request(self,method,url,**kwargs):
            calls.append((method,url))
            if url.endswith('/userinfo'):return Response(200,{'email':'fixture@example.test'})
            if url.endswith('/v1/documents'):return Response(200,{'documentId':'doc-1'})
            assert url.endswith(':batchUpdate')
            return Response(403,{'error':{'details':[{'reason':'ACCESS_TOKEN_SCOPE_INSUFFICIENT'}]}})
    monkeypatch.setattr(workspace_module,'ClientSession',Session)
    async def scenario():
        bridge=WorkspaceConnector('google')
        owner=('7','s')
        linked=await bridge.connect(owner,'private-access-token',oauth_expires=4000000000)
        data={'connection_id':linked['connection_id'],'request_id':'request-1234','run_id':'run-12345',
              'operation_id':'operation-1234','name':'docs_create',
              'arguments':{'title':'Test','text':'Test'}}
        for _ in range(2):
            with pytest.raises(FigmaError,match='execution_uncertain'):
                await bridge.call(owner,data)
        assert 'operation-1234' in bridge.connections[owner]['receipts']
        assert sum(url.endswith('/v1/documents') for _,url in calls)==1
        assert sum(url.endswith(':batchUpdate') for _,url in calls)==1
    asyncio.run(scenario())


def test_gmail_preflight_does_not_allocate_write_receipt_for_invalid_address():
    async def scenario():
        async def fake(connection,method,path,**kwargs):
            if path=='/v1/userinfo':return {'email':'fixture@example.test'}
            raise AssertionError('invalid draft must not reach Gmail')
        bridge=WorkspaceConnector('google',fake)
        owner=('7','s')
        linked=await bridge.connect(owner,'private-access-token',oauth_expires=4000000000)
        data={'connection_id':linked['connection_id'],'request_id':'request-1234','run_id':'run-12345',
              'operation_id':'operation-1234','name':'gmail_draft',
              'arguments':{'to':'not an email','subject':'Test','body':'Test'}}
        with pytest.raises(FigmaError,match='invalid_arguments'):
            await bridge.call(owner,data)
        assert not bridge.connections[owner]['receipts']
    asyncio.run(scenario())


def test_calendar_readback_failure_never_repeats_creation():
    async def scenario():
        calls=[]
        async def fake(connection,method,path,**kwargs):
            calls.append((method,path))
            if path=='/v1/userinfo':return {'email':'fixture@example.test'}
            if method=='POST':return {'id':'event-verified-1'}
            raise FigmaError('connection_calendar_not_found',404,definitive_rejection=False)
        bridge=WorkspaceConnector('google',request=fake)
        owner=('7','calendar-readback')
        conn=await bridge.connect(owner,'fixture-access-token-012345',oauth_expires=time.time()+3600)
        data={'connection_id':conn['connection_id'],'request_id':'calendar-create-12345','run_id':'calendar-run-12345','operation_id':'calendar-operation-12345','name':'calendar_event_create','arguments':{'title':'QA','start':'2026-12-05T15:00:00+03:00','end':'2026-12-05T15:30:00+03:00'}}
        for _ in range(2):
            with pytest.raises(FigmaError,match='execution_uncertain'):
                await bridge.call(owner,data)
        assert calls.count(('POST','/calendar/v3/calendars/primary/events'))==1
        assert calls.count(('GET','/calendar/v3/calendars/primary/events/event-verified-1'))==1
    asyncio.run(scenario())


def test_drive_exact_file_search_and_bounded_photo_receipt():
    import asyncio
    import io
    from PIL import Image
    from desktop.workspace_connections import WorkspaceConnector
    calls=[]
    buffer=io.BytesIO()
    Image.new('RGB',(640,480),'blue').save(buffer,format='PNG')
    async def api(connection,method,path,**kwargs):
        calls.append((method,path,kwargs))
        if path=='/drive/v3/files':
            return {'files':[]}
        if kwargs.get('binary'):
            return buffer.getvalue()
        return {'id':'photo-1','name':'Holiday.png','mimeType':'image/png'}
    async def scenario():
        connector=WorkspaceConnector('google',api)
        await connector.execute({},'drive_search',{'query':'Holiday','exact_name':True})
        assert "name = 'Holiday'" in calls[0][2]['params']['q']
        result=await connector.execute({},'drive_read',{'file_id':'photo-1'})
        assert result['width']==640 and result['height']==480
        assert len(result['image_preview'])<=10000
        assert calls[-1][2]['params']=={'alt':'media'}
        assert all(method=='GET' for method,_,_ in calls)
    asyncio.run(scenario())


def test_google_personal_tasks_create_readback_and_complete():
    async def scenario():
        calls=[]
        saved={'id':'task-1','title':'VELIA QA Task','notes':'Проверить интеграцию','due':'2026-12-05T00:00:00.000Z','status':'needsAction'}
        async def api(c,method,path,**kwargs):
            calls.append((method,path,kwargs))
            if method=='PATCH':saved.update(kwargs['data'])
            return dict(saved)
        bridge=WorkspaceConnector('google',api)
        result=await bridge.execute({},'tasks_create',{'title':saved['title'],'notes':saved['notes'],'due':'2026-12-05'})
        assert result['verified'] and calls[0][1]=='/tasks/v1/lists/@default/tasks'
        assert calls[0][2]['data']['due']==saved['due'] and calls[-1][0]=='GET'
        result=await bridge.execute({},'tasks_update',{'task_id':'task-1','status':'completed'})
        assert result['task']['status']=='completed'
        before=len(calls)
        with pytest.raises(FigmaError):await bridge.execute({},'tasks_create',{'title':'bad','due':'2026-02-30'})
        assert len(calls)==before
    asyncio.run(scenario())


def test_google_personal_contacts_create_and_update_verification():
    async def scenario():
        calls=[]
        person={'resourceName':'people/c123','names':[{'displayName':'QA User'}],
                'emailAddresses':[{'value':'qa@example.com'}],
                'metadata':{'sources':[{'type':'CONTACT','id':'c123','etag':'version-1'}]}}
        async def api(c,method,path,**kwargs):
            calls.append((method,path,kwargs))
            if method=='PATCH':person.update({'phoneNumbers':kwargs['data']['phoneNumbers']})
            return dict(person)
        bridge=WorkspaceConnector('google',api)
        result=await bridge.execute({},'contacts_create',{'name':'QA User','email':'qa@example.com'})
        assert result['verified'] and calls[-1][0]=='GET'
        result=await bridge.execute({},'contacts_update',{'resource_name':'people/c123','phone':'+12025550123'})
        assert result['contact']['phones']==['+12025550123']
        patch=next(x for x in calls if x[0]=='PATCH')
        assert patch[2]['data']['metadata']['sources'][0]['etag']=='version-1'
        assert patch[2]['params']['updatePersonFields']=='phoneNumbers'
    asyncio.run(scenario())


def test_existing_self_draft_send_requires_confirmation_and_verified_receipt():
    async def scenario():
        calls=[]
        subject='VELIA QA Gmail'
        async def api(connection,method,path,**kwargs):
            calls.append((method,path,kwargs))
            if path=='/v1/userinfo':return {'email':'self@example.com'}
            if path=='/gmail/v1/users/me/drafts':return {'drafts':[{'id':'draft-1'}]}
            if path=='/gmail/v1/users/me/drafts/draft-1':
                return {'id':'draft-1','message':{'id':'message-1','payload':{'headers':[{'name':'To','value':'self@example.com'},{'name':'Subject','value':subject}]}}}
            if path=='/gmail/v1/users/me/drafts/send':
                assert kwargs['data']=={'id':'draft-1'}
                return {'id':'sent-1','labelIds':['SENT']}
            raise AssertionError(path)
        bridge=WorkspaceConnector('google',api)
        owner=('7','session-7')
        linked=await bridge.connect(owner,'private-access-token',oauth_expires=4000000000)
        base={'connection_id':linked['connection_id'],'request_id':'request-1234','run_id':'run-12345','operation_id':'operation-find'}
        result=await bridge.call(owner,{**base,'name':'gmail_self_draft_find','arguments':{'subject':subject}})
        preview=json.loads(result['text'])
        assert preview['found'] and not any(path.endswith('/send') for _,path,_ in calls)
        write={**base,'operation_id':'operation-send','name':'gmail_self_draft_send','arguments':{'approval_id':preview['approval_id'],'confirmed':True}}
        with pytest.raises(FigmaError):
            await bridge.call(owner,{**write,'arguments':{**write['arguments'],'confirmed':False}})
        receipt=await bridge.call(owner,write)
        assert json.loads(receipt['text'])=={'sent':True,'message_id':'sent-1','subject':subject,'to':'self@example.com'}
        assert await bridge.call(owner,write)==receipt
        assert sum(path.endswith('/send') for _,path,_ in calls)==1
    asyncio.run(scenario())


@pytest.mark.parametrize('stored_matches',[True,False])
def test_docs_create_reads_complete_chunked_receipt_and_verifies_actual_text(monkeypatch,stored_matches):
    calls=[]
    content='VELIA QA — text on two lines\nSecond line'
    class Response:
        status=200
        def __init__(self,payload):
            self.payload=payload
            self.content=self
        async def read(self,limit):
            raise AssertionError('Success response must be read until EOF')
        async def iter_chunked(self,size):
            raw=json.dumps(self.payload,ensure_ascii=False).encode()
            for start in range(0,len(raw),5):yield raw[start:start+5]
        async def __aenter__(self):return self
        async def __aexit__(self,*args):return None
    class Session:
        def __init__(self,**kwargs):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*args):return None
        def request(self,method,url,**kwargs):
            calls.append((method,url,kwargs))
            if url.endswith('/userinfo'):return Response({'email':'fixture@example.test'})
            if method=='POST' and url.endswith('/v1/documents'):
                return Response({'documentId':'doc-verified'})
            if method=='POST' and url.endswith('/doc-verified:batchUpdate'):
                assert kwargs['json']['requests'][0]['insertText']['text']==content
                return Response({'documentId':'doc-verified','replies':[{}]})
            if method=='GET' and url.endswith('/doc-verified'):
                lines=(content+'\n').splitlines(keepends=True) if stored_matches else ['\n']
                return Response({'documentId':'doc-verified','body':{'content':[
                    {'paragraph':{'elements':[{'textRun':{'content':line}}]}} for line in lines]}})
            raise AssertionError((method,url))
    monkeypatch.setattr(workspace_module,'ClientSession',Session)
    async def scenario():
        bridge=WorkspaceConnector('google')
        owner=('7','session-7')
        linked=await bridge.connect(owner,'private-access-token',oauth_expires=4000000000)
        data={'connection_id':linked['connection_id'],'request_id':'request-1234','run_id':'run-12345',
              'operation_id':'operation-1234','name':'docs_create',
              'arguments':{'title':'Test','text':content}}
        if stored_matches:
            result=await bridge.call(owner,data)
            assert json.loads(result['text'])['document_id']=='doc-verified'
            assert await bridge.call(owner,data)==result
        else:
            for _ in range(2):
                with pytest.raises(FigmaError,match='execution_uncertain'):
                    await bridge.call(owner,data)
        assert sum(method=='POST' and url.endswith('/v1/documents') for method,url,_ in calls)==1
        assert sum(url.endswith(':batchUpdate') for _,url,_ in calls)==1
        assert sum(method=='GET' and url.endswith('/doc-verified') for method,url,_ in calls)==1
    asyncio.run(scenario())


@pytest.mark.parametrize('mode',['ok','duplicate','ambiguous','conflict','bad_readback'])
def test_docs_append_existing_only_revision_and_readback(mode):
    async def scenario():
        calls=[]
        title='VELIA QA'
        addition='Document editing test completed'
        existing='Original text\n'+(addition+'\n' if mode=='duplicate' else '')
        doc='doc-append'
        def snapshot(value):
            return {'documentId':doc,'revisionId':'rev-1','body':{'content':[{'paragraph':{'elements':[{'textRun':{'content':value}}]}}]}}
        reads=0
        async def api(c,method,path,**kwargs):
            nonlocal reads
            calls.append((method,path,kwargs))
            if path=='/drive/v3/files':
                files=[{'id':doc,'name':title,'mimeType':workspace_module.DRIVE_DOC}]
                if mode=='ambiguous':files.append({'id':'doc-2','name':title,'mimeType':workspace_module.DRIVE_DOC})
                return {'files':files}
            if method=='GET' and path=='/v1/documents/'+doc:
                reads+=1
                return snapshot(existing if reads==1 or mode=='bad_readback' else existing+addition+'\n')
            if method=='POST' and path=='/v1/documents/'+doc+':batchUpdate':
                assert kwargs['data']=={'writeControl':{'requiredRevisionId':'rev-1'},'requests':[{'insertText':{'endOfSegmentLocation':{},'text':'\n'+addition}}]}
                if mode=='conflict':raise FigmaError('connection_docs_request_invalid',400,definitive_rejection=True)
                return {'documentId':doc}
            raise AssertionError((method,path))
        bridge=WorkspaceConnector('google',api)
        args={'title':title,'text':addition}
        if mode in ('conflict','bad_readback'):
            with pytest.raises(FigmaError):await bridge.execute({},'docs_append',args)
        else:
            receipt=await bridge.execute({},'docs_append',args)
            assert receipt['appended']==(mode=='ok')
            if mode=='duplicate':assert receipt['already_present'] is True
        assert sum(path.endswith(':batchUpdate') for _,path,_ in calls)==(0 if mode in ('duplicate','ambiguous') else 1)
        assert not any(method=='POST' and path=='/v1/documents' for method,path,_ in calls)
    asyncio.run(scenario())


@pytest.mark.parametrize('response',[{}, {'busy':[None]}, {'busy':[{'start':'unknown','end':'unknown'}]}])
def test_missing_or_invalid_calendar_windows_are_not_reported_as_free(response):
    args={'time_min':'2027-01-01T09:00:00Z','time_max':'2027-01-01T18:00:00Z','time_zone':'Europe/Istanbul'}
    with pytest.raises(FigmaError) as error:
        execute('calendar_freebusy',args,{'calendars':{'primary':response}})
    assert error.value.code=='connection_calendar_availability_unavailable'


def test_sheets_read_unformatted_explicitly_requested_for_calculations():
    _, calls=execute('sheets_read',{'spreadsheet_id':'budget-1','range':'A:C','unformatted':True},
        {'range':'Sheet1!A1:C1000','majorDimension':'ROWS','values':[['Project','Income','Expenses'],['A',1500,500]]})
    assert calls==[('GET','/v4/spreadsheets/budget-1/values/A%3AC',None,{'valueRenderOption':'UNFORMATTED_VALUE'})]
