import asyncio
from types import SimpleNamespace
from aiohttp import web, ClientSession
from aiohttp.test_utils import TestServer
from desktop.feature_routes import setup_feature_routes, route_allowed, safe_result

def test_feature_paths_are_exact_and_do_not_expose_auth_or_admin():
    assert route_allowed('GET', 'profile')
    assert route_allowed('GET', 'chat-topics')
    assert route_allowed('POST', 'chat-topics')
    assert not route_allowed('PATCH', 'chat-topics')
    assert route_allowed('GET', 'developer/factory/status')
    assert not route_allowed('POST', 'developer/factory/status')
    assert route_allowed('GET', 'developer/projects/project1/pull-requests')
    assert route_allowed('POST', 'developer/projects/project1/pr-reviews')
    assert route_allowed('GET', 'developer/projects/project1/pr-reviews/review1')
    assert route_allowed('POST', 'developer/projects/project1/pr-reviews/review1/publish')
    assert not route_allowed('GET', 'developer/projects/project1/pr-reviews/review1/publish')
    assert route_allowed('GET', 'developer/projects/project1/cloud-shell')
    assert route_allowed('POST', 'developer/projects/project1/test-runs')
    assert route_allowed('GET', 'developer/projects/project1/test-runs/latest')
    assert not route_allowed('POST', 'developer/projects/project1/test-runs/latest')
    assert not route_allowed('GET', 'developer/projects/project1/test-runs/123')
    assert not route_allowed('GET', 'developer/factory/runs/x')
    assert route_allowed('GET', 'agent/schedules/status')
    assert route_allowed('POST', 'agent/schedules/schedule1/enable')
    assert route_allowed('DELETE', 'agent/schedules/schedule1')
    assert not route_allowed('POST', 'agent/schedules/schedule1/run')
    assert not route_allowed('GET', 'agent/schedules/a/b')
    assert route_allowed('POST', 'research/missions/m1/literature')
    assert route_allowed('GET', 'research/missions/m1/runs')
    assert route_allowed('GET', 'research/runs/r1')
    assert route_allowed('POST', 'research/runs/r1/cancel')
    assert not route_allowed('GET', 'research/runs/r1/cancel')
    assert not route_allowed('POST', 'research/runs/a/b/cancel')
    assert not route_allowed('POST', 'profile')
    for path in ('auth/refresh', 'admin', 'profile/../auth/refresh', 'https://example.com', 'research/missions/a/b/literature'):
        assert not route_allowed('GET', path)
        assert not route_allowed('POST', path)

def test_credentials_are_removed_recursively():
    payload = {
        'ok': True, 'access_token': 'secret', 'Authorization': 'secret',
        'nested': [{'api_key': 'secret', 'clientSecret': 'secret', 'worker-url': 'private',
                    'webhook_secret': 'secret', 'public_key': 'public', 'title': 'Keep'}],
    }
    assert safe_result(payload) == {'ok': True, 'nested': [{'public_key': 'public', 'title': 'Keep'}]}


def test_token_catalog_and_balance_require_session_and_expose_no_payment_writes():
    async def scenario():
        seen = []
        async def session_for(request):
            return SimpleNamespace(access='owner-token', user_id=7) if request.headers.get('X-Test') else None
        async def upstream(method, path, **kwargs):
            seen.append((method, path, kwargs))
            return 200, {'ok': True, 'topups': [], 'api_key': 'must-not-leak'}
        app = web.Application()
        setup_feature_routes(app, session_for=session_for, same_origin=lambda r: True,
                             upstream=upstream, json_response=lambda d, status=200: web.json_response(d, status=status))
        async with TestServer(app) as server, ClientSession() as client:
            for path in ('economy/me', 'economy/catalog'):
                url = str(server.make_url('/web-api/v1/features/' + path))
                assert (await client.get(url)).status == 401
                assert not seen
                response = await client.get(url, headers={'X-Test': 'yes'})
                assert response.status == 200
                assert 'api_key' not in await response.json()
                assert seen.pop() == ('GET', '/mobile-api/v1/' + path, {'token': 'owner-token', 'data': None})
                assert (await client.post(url, headers={'X-Test': 'yes'}, json={})).status == 404
            for path in ('economy/checkout', 'economy/google-play/verify', 'economy/webhooks/creem'):
                assert not route_allowed('POST', path)
            assert not seen
    asyncio.run(scenario())

def test_feature_relay_checks_origin_identity_ownership_and_passes_idempotency():
    async def scenario():
        seen=[]
        async def session_for(request):
            return SimpleNamespace(access='server-only-token',user_id=7) if request.headers.get('X-Test-Session') else None
        async def upstream(method,path,**kwargs):
            seen.append((method,path,kwargs));return 201,{'ok':True,'project':{'title':'Project'},'refresh_token':'secret'}
        app=web.Application()
        setup_feature_routes(app,origin="https://velia.example.com",session_for=session_for,same_origin=lambda r:r.headers.get('Origin')=='https://velia.example.com' and r.headers.get('X-Velia-Request')=='1' and r.content_type=='application/json',upstream=upstream,json_response=lambda data,status=200:web.json_response(data,status=status))
        async with TestServer(app) as server, ClientSession() as client:
            url=str(server.make_url('/web-api/v1/features/projects'))
            assert (await client.get(url)).status==401
            assert (await client.post(url,json={})).status==403
            headers={'Origin':'https://velia.example.com','X-Velia-Request':'1','X-Test-Session':'yes','Idempotency-Key':'feature-key-123'}
            response=await client.post(url,headers=headers,json={'passport':{'title':'Project'}})
            assert response.status==201
            assert 'refresh_token' not in await response.json()
            assert seen[-1][2]['token']=='server-only-token'
            assert seen[-1][2]['idempotency_key']=='feature-key-123'
            assert (await client.get(url+'?unknown=1',headers=headers)).status==400
            assert (await client.get(str(server.make_url('/web-api/v1/features/media/images/id/content?user_id=8')),headers=headers)).status==403
            assert (await client.get(str(server.make_url('/web-api/v1/features/auth/refresh')),headers=headers)).status==404
    asyncio.run(scenario())

def test_history_attachment_metadata_does_not_expose_originals_or_credentials():
    from desktop.account_routes import message
    item={'id':'11111111-1111-1111-1111-111111111111','name':'photo.jpg','mime_type':'image/jpeg','kind':'image','byte_size':42,'content_bytes':'private','extracted_text':'private','content_url':'https://private','access_token':'secret'}
    result=message({'role':'user','content':'Фото','attachments':[item,{'id':'invalid','name':'bad'}]})
    assert result['attachments']==[{key:item[key] for key in ('id','name','mime_type','kind','byte_size')}]


def test_research_progress_and_cancel_preserve_session_and_backend_access_checks():
    async def scenario():
        seen = []
        async def session_for(request):
            return SimpleNamespace(access='owner-token', user_id=7) if request.headers.get('X-Test-Session') else None
        async def upstream(method, path, **kwargs):
            seen.append((method, path, kwargs))
            return 403, {'ok': False, 'error': 'research_run_forbidden'}
        app = web.Application()
        setup_feature_routes(app, origin='https://velia.example.com', session_for=session_for, same_origin=lambda r: r.headers.get('Origin') == 'https://velia.example.com', upstream=upstream, json_response=lambda data, status=200: web.json_response(data, status=status))
        async with TestServer(app) as server, ClientSession() as client:
            progress = str(server.make_url('/web-api/v1/features/research/missions/m1/runs'))
            cancel = str(server.make_url('/web-api/v1/features/research/runs/r1/cancel'))
            assert (await client.get(progress)).status == 401
            assert (await client.post(cancel, json={})).status == 403
            assert not seen
            headers = {'X-Test-Session': 'yes', 'Origin': 'https://velia.example.com'}
            assert (await client.get(progress, headers=headers)).status == 403
            assert seen[-1][2]['token'] == 'owner-token'
            response = await client.post(cancel, headers=headers, json={})
            assert response.status == 403
            assert (await response.json())['error'] == 'research_run_forbidden'
            assert seen[-1][0] == 'POST'
            assert seen[-1][1].endswith('/research/runs/r1/cancel')
            assert seen[-1][2]['token'] == 'owner-token'
    asyncio.run(scenario())


def test_agent_settings_relay_preserves_boolean_without_bypassing_owner_authorization():
    async def scenario():
        seen=[]
        async def session_for(request):
            return SimpleNamespace(access='owner-session',user_id=7) if request.headers.get('X-Test') else None
        async def upstream(method,path,**kwargs):
            seen.append((method,path,kwargs))
            return 404,{'ok':False,'error':'velia_agent_builder_agent_not_found'}
        app=web.Application()
        setup_feature_routes(app,session_for=session_for,same_origin=lambda r:r.headers.get('Origin')=='https://velia.example',upstream=upstream,json_response=lambda d,status=200:web.json_response(d,status=status))
        async with TestServer(app) as server,ClientSession() as client:
            url=str(server.make_url('/web-api/v1/features/agents/a-123'))
            assert (await client.patch(url,json={'spec_mode_enabled':True})).status==403
            assert (await client.get(url)).status==401
            h={'Origin':'https://velia.example','X-Test':'1'}
            response=await client.patch(url,headers=h,json={'spec_mode_enabled':False})
            assert response.status==404
            assert seen[-1][2]['data']=={'spec_mode_enabled':False}
            assert seen[-1][2]['token']=='owner-session'
            assert (await client.get(url,headers=h)).status==404
            assert not route_allowed('POST','agents/a-123/execute')
    asyncio.run(scenario())


def test_material_relay_bounds_large_json_after_auth_and_checks_account():
    import hashlib
    async def scenario():
        seen=[]
        origin='https://velia.example'
        account=hashlib.sha256((origin+':7').encode()).hexdigest()[:24]
        async def session_for(request):return SimpleNamespace(access='owner-token',user_id=7) if request.headers.get('X-Test') else None
        async def upstream(method,path,**kwargs):seen.append((method,path,kwargs));return 200,{'ok':True,'owner':'7'}
        app=web.Application(client_max_size=16384)
        setup_feature_routes(app,origin=origin,session_for=session_for,same_origin=lambda r:r.headers.get('Origin')==origin,upstream=upstream,json_response=lambda d,status=200:web.json_response(d,status=status))
        async with TestServer(app) as server,ClientSession() as client:
            url=server.make_url('/web-api/v1/features/notebook/materials/11111111-1111-4111-8111-111111111111')
            headers={'Origin':origin,'X-Test':'yes'}
            assert (await client.put(url,json={'account':account,'owner':'7'})).status==403
            assert (await client.get(url)).status==401
            assert (await client.put(url,headers=headers,json={'account':'b'*24,'owner':'7'})).status==403
            payload={'account':account,'owner':'7','record':{'data':'A'*150000}}
            assert (await client.put(url,headers=headers,json=payload)).status==200
            assert seen[-1][2]['data']==payload and seen[-1][2]['token']=='owner-token'
            assert (await client.delete(url,headers=headers,json={'account':account,'owner':'7'})).status==200
            assert (await client.put(url,headers=headers,data=b'x'*(7*1024*1024+4097))).status==413
            assert len(seen)==2
    asyncio.run(scenario())


def test_pulse_mutations_require_current_web_account_and_preserve_backend_owner_auth():
    import hashlib
    async def scenario():
        origin='https://velia.example';account=hashlib.sha256((origin+':7').encode()).hexdigest()[:24];seen=[]
        async def session_for(request):return SimpleNamespace(access='owner-token',user_id=7) if request.headers.get('X-Test') else None
        async def upstream(method,path,**kwargs):seen.append((method,path,kwargs));return 200,{'ok':True,'items':[]}
        app=web.Application();setup_feature_routes(app,origin=origin,session_for=session_for,same_origin=lambda r:r.headers.get('Origin')==origin,upstream=upstream,json_response=lambda d,status=200:web.json_response(d,status=status))
        async with TestServer(app) as server,ClientSession() as client:
            url=server.make_url('/web-api/v1/features/pulse');headers={'Origin':origin,'X-Test':'yes'}
            assert (await client.get(url)).status==401
            assert (await client.post(url,json={'account':account})).status==403
            assert (await client.post(url,headers=headers,json={'account':'b'*24})).status==403
            assert not seen
            response=await client.get(url,headers=headers);assert (await response.json())['account']==account
            assert (await client.post(url,headers=headers,json={'account':account,'title':'Напомнить'})).status==200
            assert seen[-1][2]['token']=='owner-token'
            assert (await client.patch(str(url)+'/settings',headers=headers,json={'account':account,'telegram':False})).status==200
            assert route_allowed('POST','pulse/notifications/11111111-1111-4111-8111-111111111111/read')
            assert not route_allowed('POST','pulse/send-to-anyone')
    asyncio.run(scenario())


def test_pulse_mission_link_round_trips_through_existing_authority():
    import hashlib
    async def scenario():
        origin='https://velia.example'
        account=hashlib.sha256((origin+':7').encode()).hexdigest()[:24]
        mission='11111111-1111-4111-8111-111111111111'
        seen=[]
        async def session_for(_):
            return SimpleNamespace(access='owner-token',user_id=7)
        async def upstream(method,path,**kwargs):
            assert path=='/mobile-api/v1/pulse' and kwargs['token']=='owner-token'
            if method=='POST':
                resource=kwargs['data']['resource']
                assert resource=={'kind':'chat','id':'mission:'+mission}
                seen.append(resource)
                return 201,{'ok':True,'item':{'resource':resource}}
            return 200,{'ok':True,'items':[{'resource':seen[-1]},{'resource':{'kind':'chat','id':mission}}],
                        'notifications':[{'resource':seen[-1]}]}
        app=web.Application()
        setup_feature_routes(app,origin=origin,session_for=session_for,same_origin=lambda r:r.headers.get('Origin')==origin,
                             upstream=upstream,json_response=lambda d,status=200:web.json_response(d,status=status))
        async with TestServer(app) as server,ClientSession() as client:
            headers={'Origin':origin}
            url=server.make_url('/web-api/v1/features/pulse')
            link={'kind':'mission','id':mission}
            bad=await client.post(url,headers=headers,json={'account':account,'resource':{**link,'id':'invalid'}})
            assert bad.status==400 and not seen
            response=await client.post(url,headers=headers,json={'account':account,'resource':link})
            assert response.status==201 and (await response.json())['item']['resource']==link
            response=await client.get(url)
            state=await response.json()
            assert state['items'][0]['resource']==state['notifications'][0]['resource']==link
            assert state['items'][1]['resource']=={'kind':'chat','id':mission}
    asyncio.run(scenario())


def test_push_routes_are_exact_and_bind_the_trusted_origin_and_current_account():
    import hashlib
    for method,path in [('GET','pulse/push/config'),('POST','pulse/push/devices'),('POST','pulse/push/receipt'),('DELETE','pulse/push/devices/11111111-1111-4111-8111-111111111111')]:
        assert route_allowed(method,path)
    for method,path in [('GET','pulse/push/devices'),('POST','pulse/push/config'),('GET','pulse/push/private'),('DELETE','pulse/push/devices/anything'),('POST','pulse/push/devices/a/b')]:
        assert not route_allowed(method,path)
    async def scenario():
        origin='https://velia.example.com';seen=[];account=hashlib.sha256((origin+':7').encode()).hexdigest()[:24]
        async def session_for(request):return SimpleNamespace(access='server-only',user_id=7)
        async def upstream(method,path,**kwargs):seen.append(kwargs['data']);return 200,{'ok':True,'device_id':'device'}
        app=web.Application();setup_feature_routes(app,origin=origin,session_for=session_for,same_origin=lambda r:r.headers.get('Origin')==origin,upstream=upstream,json_response=lambda data,status=200:web.json_response(data,status=status))
        async with TestServer(app) as server,ClientSession() as client:
            url=server.make_url('/web-api/v1/features/pulse/push/devices');headers={'Origin':origin}
            assert (await client.post(url,headers=headers,json={'account':'another-owner'})).status==403
            assert not seen
            response=await client.post(url,headers=headers,json={'account':account,'origin':'https://attacker.example','subscription':{},'binding_id':'id'})
            assert response.status==200 and (await response.json())['account']==account
            assert seen[0]['origin']==origin
    asyncio.run(scenario())


def test_creem_writes_require_origin_and_session_and_never_expose_webhook_relay():
    async def scenario():
        seen=[]
        async def session_for(request):
            return SimpleNamespace(access='owner-session',user_id=7) if request.headers.get('X-Test') else None
        async def upstream(method,path,**kwargs):
            seen.append((method,path,kwargs)); return 200,{'ok':True}
        app=web.Application()
        setup_feature_routes(app,session_for=session_for,
            same_origin=lambda r:r.headers.get('Origin')=='https://velyoncore.ai' and r.headers.get('X-Velia-Request')=='1',
            upstream=upstream,json_response=lambda data,status=200:web.json_response(data,status=status))
        async with TestServer(app) as server,ClientSession() as client:
            for namespace in ('creem','creem-test'):
                url=server.make_url('/web-api/v1/features/economy/'+namespace+'/checkout')
                body={'plan':'plus','attempt':'opaque'}
                assert (await client.post(url,json=body)).status==403
                headers={'Origin':'https://velyoncore.ai','X-Velia-Request':'1'}
                assert (await client.post(url,headers=headers,json=body)).status==401
                assert not seen
                headers['X-Test']='yes'
                assert (await client.post(url,headers=headers,json=body)).status==200
                assert seen.pop()==('POST','/mobile-api/v1/economy/'+namespace+'/checkout',{'token':'owner-session','data':body})
                assert not route_allowed('POST','economy/'+namespace+'/webhook')
            for namespace in ('creem','creem-test'):
                upgrade=server.make_url('/web-api/v1/features/economy/'+namespace+'/upgrade-plus')
                assert (await client.post(upgrade,headers={'X-Test':'yes'},json={})).status==403
                assert (await client.post(upgrade,headers=headers,json={})).status==200
                assert seen.pop()==('POST','/mobile-api/v1/economy/'+namespace+'/upgrade-plus',{'token':'owner-session','data':{}})
    asyncio.run(scenario())


def test_nutrition_feature_routes_are_explicit():
    from desktop.feature_routes import route_allowed
    assert route_allowed("GET","nutrition/status")
    assert route_allowed("POST","nutrition/conversations")
    assert route_allowed("GET","nutrition/conversations")
    assert route_allowed("DELETE","nutrition/diary")
    assert not route_allowed("POST","nutrition/status")
    assert not route_allowed("GET","nutrition/admin")
    from desktop.account_routes import conversation
    assert conversation({"id":"12345678-1234-4234-8234-123456789abc","nutrition_center":True})["nutrition_center"] is True

def test_family_team_proxy_only_owner_routes():
    from desktop.feature_routes import route_allowed
    assert route_allowed("GET","conversations/abc/team")
    assert route_allowed("PATCH","conversations/abc/team")
    for method,path in [("POST","conversations/abc/team"),("DELETE","conversations/abc/team"),("GET","conversations/abc/team/other"),("PATCH","conversations/abc/other/team")]:
        assert not route_allowed(method,path)
