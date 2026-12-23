"""Account-authenticated mission execution; no model can grant approval."""
import asyncio
import base64
import hashlib
import logging
import json
import os
import re
from urllib.parse import quote
from aiohttp import web
from desktop.mission_schema import MissionError,require,MODELS,TOOLS,text
from desktop.mission_store import MissionStore
from desktop.mission_runtime import MissionTools,run_mission,leased_text_call
from desktop.mission_delivery import MissionDelivery
from desktop.document_exports import MIME
from velia_desktop_routes import AuthenticationUnavailable

SESSION=web.RequestKey('mission_session',object)
BODY=web.RequestKey('mission_body',dict)
ID=re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z')
PROJECT_FIELDS={'goal':'Цель','audience':'Аудитория','style':'Стиль','constraints':'Ограничения','decisions':'Решения'}

def setup_mission_routes(app,*,session_for,same_origin,json_response,upstream,upstream_stream,authorize_model,authenticate,handlers,google=None,connections=None,web_search=None,store=None,tools=None,origin='',session_identity=None):
    dsn,key=os.getenv('VELIA_WEB_GUEST_DATABASE_URL'),os.getenv('VELIA_WEB_SESSION_KEY')
    if store is None and dsn and key:store=MissionStore(dsn,session_key=key)
    if tools is None:
        from desktop.finance_store import FinanceStore
        from desktop.crm_store import CrmStore
        tools=MissionTools(upstream=upstream,upstream_stream=upstream_stream,authorize_model=authorize_model,handlers=handlers,google=google,search=web_search,origin=origin,
            finance=FinanceStore(dsn,session_key=key) if dsn and key else None,crm=CrmStore(dsn,session_key=key) if dsn and key else None)
    from desktop.letsfg_connection import setup as setup_letsfg
    letsfg=setup_letsfg(app,session_for=session_for,same_origin=same_origin,json_response=json_response,origin=origin,dsn=dsn,key=key)
    if hasattr(tools,'letsfg'):tools.letsfg=letsfg
    tasks={};slots=asyncio.Semaphore(1);owners={};deliveries={};start_guard=asyncio.Lock()
    delivery=MissionDelivery(store,upstream,origin) if store else None
    def flush(session):
        if not delivery or session.user_id in deliveries:return
        task=asyncio.create_task(delivery.flush(session));deliveries[session.user_id]=task
        def finished(future):
            deliveries.pop(session.user_id,None)
            if not future.cancelled():future.exception()
        task.add_done_callback(finished)
    async def lifecycle(application):
        if store:await asyncio.to_thread(store.initialize)
        yield
        pending=list(tasks.values())+list(deliveries.values())
        for task in pending:task.cancel()
        await asyncio.gather(*pending,return_exceptions=True)
    app.cleanup_ctx.append(lifecycle)
    @web.middleware
    async def boundary(request,handler):
        if not request.path.startswith('/web-api/v1/missions') or request.path=='/web-api/v1/missions/plan':return await handler(request)
        if request.method!='GET' and not same_origin(request):return json_response({'ok':False,'error':'invalid_origin'},403)
        try:
            session=await session_for(request);require(session is not None,'unauthorized',401);request[SESSION]=session
            id=request.match_info.get('mission_id');require(id is None or ID.fullmatch(id),'mission_not_found',404)
            if request.method!='GET':
                request[BODY]=await request.clone(client_max_size=65536).json();require(isinstance(request[BODY],dict))
                account=hashlib.sha256((origin+':'+str(session.user_id)).encode()).hexdigest()[:24]
                require(request[BODY].pop('account',None)==account,'mission_account_changed',403)
            response=await handler(request)
            if isinstance(response,web.Response) and response.content_type=='application/json':
                value=json.loads(response.body);value['account']=hashlib.sha256((origin+':'+str(session.user_id)).encode()).hexdigest()[:24]
                response.body=json.dumps(value,ensure_ascii=False).encode()
            return response
        except MissionError as exc:return json_response({'ok':False,'error':exc.code},exc.status)
        except AuthenticationUnavailable:return json_response({'ok':False,'error':'unauthorized'},401)
        except web.HTTPRequestEntityTooLarge:return json_response({'ok':False,'error':'mission_request_too_large'},413)
        except (ValueError,TypeError,KeyError):return json_response({'ok':False,'error':'mission_invalid_request'},400)
        except Exception:
            logging.getLogger(__name__).error('VELIA_MISSION_REQUEST_FAILED')
            return json_response({'ok':False,'error':'mission_service_unavailable'},503)
    app.middlewares.append(boundary)
    def configured():require(store is not None,'mission_storage_unavailable',503)
    def revision(request):
        value=request[BODY].get('revision');require(type(value) is int and value>0,'mission_invalid_request');return value
    async def catalog(request):
        return json_response({'ok':True,'available':store is not None,'tools':[{'name':name,'title':title,'effect':effect,'arguments':args} for name,(title,effect,args) in TOOLS.items()]})
    async def listing(request):
        configured();doc=await asyncio.to_thread(store.transaction,request[SESSION].user_id)
        flush(request[SESSION])
        return json_response({'ok':True,'missions':[store.public(m,summary=True) for m in doc['missions']]})
    async def create(request):
        configured();data=request[BODY];require(set(data)=={'goal','plan','model','time_zone','request_id'})
        m=await asyncio.to_thread(store.create,request[SESSION].user_id,data['goal'],data['plan'],data['model'],data['time_zone'],data['request_id'])
        return json_response({'ok':True,'mission':store.public(m)},201)
    async def templates(request):
        configured()
        user = request[SESSION].user_id
        if request.method == 'GET':
            return json_response({'ok': True, 'templates': await asyncio.to_thread(store.templates, user)})
        require(not request[BODY], 'mission_invalid_request')
        if request.method == 'DELETE':
            template_id = request.match_info['template_id']
            require(ID.fullmatch(template_id), 'mission_template_not_found', 404)
            await asyncio.to_thread(store.delete_template, user, template_id)
            return json_response({'ok': True})
        template = await asyncio.to_thread(store.save_template, user, request.match_info['mission_id'])
        return json_response({'ok': True, 'template': template}, 201)

    async def detail(request):
        configured();m=await asyncio.to_thread(store.detail,request[SESSION].user_id,request.match_info['mission_id'])
        return json_response({'ok':True,'mission':store.public(m)})
    async def worker(session,queued):
        user,id,lease=session.user_id,queued['id'],queued['lease'];lock=owners.setdefault(user,asyncio.Lock());held=[]
        try:
            for gate in (lock,slots):
                while True:
                    try:await asyncio.wait_for(gate.acquire(),30);held.append(gate);break
                    except asyncio.TimeoutError:
                        await asyncio.to_thread(store.checkpoint,user,id,lease,lambda m:m.update(lease_until=store.clock()+180))
            while True:
                try:m=await asyncio.to_thread(store.activate,user,id,lease);lease=m['lease'];break
                except MissionError as exc:
                    if exc.code!='mission_busy':raise
                    await asyncio.sleep(5)
                    await asyncio.to_thread(store.checkpoint,user,id,lease,lambda m:m.update(lease_until=store.clock()+180))
            async def authenticated(_):return await session_identity(session) if session_identity else await authenticate(session.access)
            identity=await authenticated(session.access);require(identity and identity['user_id']==user,'unauthorized',401)
            session.owner_console=identity.get('owner_console') is True
            if isinstance(identity.get('language'),str):session.language=identity['language']
            if m.get('needs_plan'):
                async def save(cid):await asyncio.to_thread(store.checkpoint,user,id,lease,lambda m:m.update(conversation_id=cid))
                result=await leased_text_call(store,user,id,lease,tools.plan(session,m,save))
                m=await asyncio.to_thread(store.planned,user,id,lease,result)
                if m['status']!='running':return
            await run_mission(store,user,m,session,tools,authenticated)
        except BaseException as exc:
            def fail(m):m.update(status='paused' if m['status']=='pausing' else 'cancelled' if m['status']=='cancelling' else 'interrupted' if isinstance(exc,asyncio.CancelledError) else 'failed',planning_error=getattr(exc,'code','mission_step_failed'),lease=None,lease_until=0)
            try:await asyncio.to_thread(store.checkpoint,user,id,lease,fail)
            except Exception:pass
            if isinstance(exc,asyncio.CancelledError):raise
        finally:
            for gate in reversed(held):gate.release()
            # Fixed state/code only: no goals, credentials, draft text or approvals.
            try:
                final=await asyncio.to_thread(store.detail,user,id)
                code=final.get('planning_error') or next((s.get('error') for s in final['steps'] if s.get('error')),None) or 'none'
                if not re.fullmatch(r'[a-z0-9_]{1,80}',str(code)):code='mission_step_failed'
                logger=logging.getLogger(__name__)
                log=logger.warning if final['status'] in {'failed','interrupted','uncertain'} else logger.info
                log('VELIA_MISSION_STATE task_id=%s model=%s state=%s code=%s completed=%d total=%d',id,final['model'],final['status'],code,sum(s['status']=='completed' for s in final['steps']),len(final['steps']))
            except Exception:pass
            # The result is already durable before any notification is attempted.
            if not asyncio.current_task().cancelling():flush(session)
    async def start(session,id,expected,*,submitted=False):
        configured();key=(session.user_id,id)
        if key in tasks:return
        require(len(tasks)<64,'mission_busy',429)
        m=await asyncio.to_thread(store.detail,session.user_id,id)
        if submitted and m['status']!='draft':return
        permission=await authorize_model(session.access,m['model'])
        if permission:raise MissionError(permission[0],permission[1])
        async with start_guard:
            if key in tasks:return
            require(len(tasks)<64,'mission_busy',429)
            queued=await asyncio.to_thread(store.enqueue,session.user_id,id,expected,draft_only=submitted)
            if queued['status'] not in {'queued'}:return
            session.background_jobs=getattr(session,'background_jobs',0)+1
            task=asyncio.create_task(worker(session,queued));tasks[key]=task
            def done(future):
                session.background_jobs=max(0,session.background_jobs-1)
                if tasks.get(key) is future:tasks.pop(key,None)
                if not any(k[0]==session.user_id for k in tasks):owners.pop(session.user_id,None)
                if not future.cancelled():future.exception()
            task.add_done_callback(done)
    async def submit(request):
        configured();data=request[BODY]
        required={'goal','model','time_zone','request_id','source','context'}
        project_keys={'project_id','project_fields'}
        require(set(data) in (required,required|project_keys,required|project_keys|{'project_resource_ids'}),'mission_invalid_request')
        source=data['source'];require(isinstance(source,dict),'mission_invalid_request')
        if source.get('remote'):
            require(isinstance(source.get('chat_id'),str) and ID.fullmatch(source['chat_id']),'mission_invalid_request')
            status,value=await upstream('GET','/mobile-api/v1/conversations/'+source['chat_id']+'/messages?limit=1',token=request[SESSION].access)
            require(status==200 and value.get('ok') is True,'mission_source_unavailable',404)
        context=data['context'];require(isinstance(context,str) and len(context)<=2000)
        project=None
        if 'project_id' in data:
            fields=data['project_fields']
            require(isinstance(fields,list) and len(fields)<=len(PROJECT_FIELDS)
                    and all(isinstance(k,str) and k in PROJECT_FIELDS for k in fields)
                    and len(set(fields))==len(fields))
            passport=await owned_project(request,data['project_id'])
            brief=await asyncio.to_thread(read_brief,request[SESSION].user_id,data['project_id'])
            passport={**passport,'decisions':brief['decisions']}
            project={'id':data['project_id'],'title':passport['title'],'fields':fields}
            excerpts=[PROJECT_FIELDS[k]+': '+passport[k][:240] for k in fields if passport.get(k)]
            selected=data.get('project_resource_ids',[])
            require(isinstance(selected,list) and len(selected)<=3 and all(isinstance(key,str) and ID.fullmatch(key) for key in selected)
                    and len(set(selected))==len(selected))
            if selected:
                status,value=await upstream('GET','/mobile-api/v1/project-resources?project_id='+data['project_id'],
                                            token=request[SESSION].access)
                require(status==200 and value.get('ok') is True,'mission_project_unavailable',503)
                resources={item['id']:item for item in value['resources']}
                require(all(key in resources for key in selected),'mission_project_unavailable',404)
                project['resources']=[{'id':key,'title':resources[key]['title']} for key in selected]
                excerpts.extend('Материал «'+resources[key]['title']+'»: '+resources[key]['seed_query'][:100] for key in selected)
            excerpt='\n'.join(excerpts)
            if excerpt:context=('Материалы проекта:\n'+excerpt+'\n\n'+context).strip()[:2000]
        m=await asyncio.to_thread(store.create,request[SESSION].user_id,data['goal'],None,data['model'],data['time_zone'],data['request_id'],source=source,context=context,project=project)
        if m['status']=='draft':await start(request[SESSION],m['id'],m['revision'],submitted=True)
        m=await asyncio.to_thread(store.detail,request[SESSION].user_id,m['id'])
        return json_response({'ok':True,'mission':store.public(m)},201)
    async def owned_project(request,project_id):
        require(isinstance(project_id,str) and ID.fullmatch(project_id),'mission_project_unavailable',404)
        status,value=await upstream('GET','/mobile-api/v1/projects/'+project_id,token=request[SESSION].access)
        require(status==200 and value.get('ok') is True,'mission_project_unavailable',404 if status==404 else 503)
        return value['project']['passport']

    def read_brief(user,project_id):
        return store.transaction(user,lambda doc:doc.get('project_briefs',{}).get(project_id,{'decisions':'','revision':0}))

    async def project_brief(request):
        configured();project_id=request.match_info['project_id'];user=request[SESSION].user_id
        await owned_project(request,project_id)
        if request.method=='GET':
            brief=await asyncio.to_thread(read_brief,user,project_id)
        else:
            data=request[BODY];require(set(data)=={'decisions','revision'} and type(data['revision']) is int
                                      and isinstance(data['decisions'],str) and len(data['decisions'])<=1200)
            def change(doc):
                briefs=doc.setdefault('project_briefs',{})
                current=briefs.get(project_id,{'decisions':'','revision':0})
                require(current['revision']==data['revision'],'mission_revision_conflict',409)
                brief={'decisions':data['decisions'].strip(),'revision':current['revision']+1}
                briefs[project_id]=brief
                return brief
            brief=await asyncio.to_thread(store.transaction,user,change)
        return json_response({'ok':True,'brief':brief})

    from desktop.secretary_routes import setup_secretary_routes
    secretary_store = setup_secretary_routes(app, workspace=store, google=google, connections=connections or {}, upstream=upstream,
                           origin=origin, session_key=SESSION, body_key=BODY, require_project=owned_project,
                           json_response=json_response)

    async def coordinator_projects(request):
        configured()
        status,value=await upstream('GET','/mobile-api/v1/projects',token=request[SESSION].access)
        require(status==200 and value.get('ok') is True,'mission_project_unavailable',503)
        projects=[{'id':p['id'],'title':p['passport']['title']} for p in value.get('projects',[])
                  if isinstance(p,dict) and ID.fullmatch(str(p.get('id','')))
                  and isinstance(p.get('passport'),dict) and isinstance(p['passport'].get('title'),str)]
        return json_response({'ok':True,'projects':projects,'partial':value.get('next_offset') is not None})

    async def project_overview(request):
        from desktop.project_overview import snapshot
        configured()
        project_id=request.match_info['project_id']
        passport=await owned_project(request,project_id)
        result=await asyncio.to_thread(snapshot,store,request[SESSION].user_id,project_id,passport,secretary_store is not None)
        return json_response({'ok':True,'overview':result})

    async def deadline(request):
        configured();data=request[BODY];require(set(data)=={'revision','due_at'})
        due_at=data['due_at']
        require(due_at is None or type(due_at) is int and 0<due_at<4102444800,
                'mission_invalid_deadline')
        value=await asyncio.to_thread(store.set_deadline,request[SESSION].user_id,request.match_info['mission_id'],
                                      revision(request),due_at)
        return json_response({'ok':True,'mission':store.public(value)})

    async def revise(request):
        configured();data=request[BODY]
        require(set(data)=={'instruction','request_id'} and text(data['instruction'],1500))
        session=request[SESSION]
        parent=await asyncio.to_thread(store.detail,session.user_id,request.match_info['mission_id'])
        require(parent['status']=='completed','mission_cannot_revise',409)
        draft=next((s for s in reversed(parent['steps']) if (s.get('result') or {}).get('kind')=='draft'),None)
        require(draft is not None,'mission_cannot_revise',409)
        instruction=data['instruction'].strip()
        steps=[{'id':'s1','tool':'text.draft','title':'Доработать исходный результат',
                'arguments':{'instruction':'Внеси изменения, указанные пользователем.'}}]
        for step in parent['steps']:
            if step['tool']=='document.export' and step['arguments']['source_step']==draft['id'] and step['status']=='completed':
                steps.append({'id':'s'+str(len(steps)+1),'tool':'document.export','title':step['title'],
                              'arguments':{**step['arguments'],'source_step':'s1'}})
        title=parent['title']
        if not title.startswith('Доработка · '):title=('Доработка · '+title)[:160]
        m=await asyncio.to_thread(store.create,session.user_id,instruction,{'title':title,'steps':steps},
                                  parent['model'],parent['time_zone'],data['request_id'],
                                  project=parent.get('project'),parent_id=parent['id'],
                                  revision_text=draft['result']['data']['text'])
        if m['status']=='draft':await start(session,m['id'],m['revision'],submitted=True)
        m=await asyncio.to_thread(store.detail,session.user_id,m['id'])
        return json_response({'ok':True,'mission':store.public(m)},201)
    async def inbox(request):
        configured();return json_response({'ok':True,'notifications':await asyncio.to_thread(store.inbox,request[SESSION].user_id)})
    async def detach_chat(request):
        configured();data=request[BODY];require(set(data)=={'chat_id'} and isinstance(data['chat_id'],str) and ID.fullmatch(data['chat_id']),'mission_invalid_request')
        def detach(doc):
            for m in doc['missions']:
                if (m.get('source') or {}).get('chat_id')==data['chat_id']:
                    m['source']['detached']=True;store.touch(m,store.clock())
        await asyncio.to_thread(store.transaction,request[SESSION].user_id,detach)
        return json_response({'ok':True})
    async def read_notice(request):
        configured();id=request.match_info['notice_id'];require(ID.fullmatch(id) and not request[BODY],'mission_invalid_request')
        await asyncio.to_thread(store.notice,request[SESSION].user_id,id,lambda m,n:n.update(read=True))
        flush(request[SESSION])
        return json_response({'ok':True})
    async def answer(request):
        configured();data=request[BODY];require(set(data)=={'revision','answer','request_id'},'mission_invalid_request')
        session=request[SESSION]
        mission_id=request.match_info['mission_id']
        task_key=(session.user_id,mission_id)
        previous_worker=tasks.get(task_key)
        m=await asyncio.to_thread(store.answer,session.user_id,mission_id,revision(request),data['answer'],data['request_id'])
        if m['status']=='paused':
            # The question can be visible while its worker is still shutting down.
            # Wait only for that worker, never for a concurrent resumption.
            if previous_worker is not None:
                await asyncio.shield(previous_worker)
                if tasks.get(task_key) is previous_worker:
                    tasks.pop(task_key)
            await start(session,mission_id,m['revision'])
        m=await asyncio.to_thread(store.detail,session.user_id,mission_id)
        return json_response({'ok':True,'mission':store.public(m)})
    async def action(request):
        configured();data=request[BODY];name=request.match_info['action'];expected=revision(request)
        require(set(data)==({'revision','token'} if name=='approve' else {'revision'}),'mission_invalid_request')
        user,id=request[SESSION].user_id,request.match_info['mission_id']
        if name in {'approve','refresh-approval'}:
            m=await asyncio.to_thread(store.approve,user,id,expected,data.get('token'),refresh=name=='refresh-approval')
            if name=='approve':
                try:await start(request[SESSION],id,m['revision'])
                except MissionError as exc:
                    if exc.code!='mission_busy':raise
        elif name=='run':await start(request[SESSION],id,expected)
        else:await asyncio.to_thread(store.control,user,id,expected,name)
        m=await asyncio.to_thread(store.detail,user,id)
        return json_response({'ok':True,'mission':store.public(m)})
    async def delete(request):
        configured();require(set(request[BODY])=={'revision'});result=await asyncio.to_thread(store.control,request[SESSION].user_id,request.match_info['mission_id'],revision(request),'delete')
        return json_response({'ok':True,**result})
    async def game_step(request):
        configured()
        user = request[SESSION].user_id
        mission = await asyncio.to_thread(store.detail, user, request.match_info['mission_id'])
        return mission, store.game_step(mission, request.match_info['step_id'])

    async def game_shares(request):
        configured()
        data = request.get(BODY, {})
        user = request[SESSION].user_id
        mission_id, step_id = request.match_info['mission_id'], request.match_info['step_id']
        scope = recipient = revoke = None
        if request.method == 'POST':
            scope, recipient = data.get('scope'), data.get('recipient')
            require((scope == 'public' and set(data) == {'scope'}) or
                    (scope == 'personal' and set(data) == {'scope', 'recipient'} and
                     isinstance(recipient, str) and re.fullmatch(r'[a-f0-9]{24}', recipient)),
                    'mission_game_share_invalid', 400)
        if request.method == 'DELETE':
            require(not data, 'mission_game_share_invalid', 400)
            revoke = request.match_info['share_id']
        shares = await asyncio.to_thread(store.game_shares, user, mission_id, step_id,
                                         scope=scope, recipient=recipient, revoke=revoke)
        return json_response({'ok': True, 'shares': shares})

    async def revise_game(request):
        from desktop.game_missions import GAME_REVISION_PREFIX, game_plan, saved_game_spec

        parent, result = await game_step(request)
        data = request[BODY]
        require(set(data) == {'instruction','model','request_id'} and isinstance(data['instruction'], str)
                and 0 < len(data['instruction'].strip()) <= 1500
                and isinstance(data['model'], str) and data['model'] in MODELS, 'mission_game_invalid', 400)
        edit = parent.get('game_revision') or {}
        root = edit.get('root_id', parent['id'])
        previous = [saved_game_spec(result['url']), *edit.get('previous_specs', [])][:10]
        source = parent.get('source')
        if source and source.get('detached'):
            source = None
        goal = GAME_REVISION_PREFIX + data['instruction'].strip()
        session = request[SESSION]
        mission = await asyncio.to_thread(
            store.create, session.user_id, goal, game_plan(goal, previous_title=result['title']), data['model'],
            parent['time_zone'], data['request_id'], source=source,
            game_revision={'root_id': root, 'previous_specs': previous},
        )
        if mission['status'] == 'draft':
            await start(session, mission['id'], mission['revision'], submitted=True)
        value = await asyncio.to_thread(store.detail, session.user_id, mission['id'])
        return json_response({'ok': True, 'mission': store.public(value)}, 201)

    async def game_github(request):
        from desktop.game_missions import saved_game_spec

        mission, result = await game_step(request)
        session = request[SESSION]
        edit = mission.get('game_revision') or {}
        root = edit.get('root_id', mission['id'])
        action = request.match_info.get('action')
        if action == 'target':
            value = await asyncio.to_thread(
                store.transaction, session.user_id,
                lambda doc: doc.get('game_github_targets', {}).get(root),
            )
            return json_response({'ok': True, 'target': value})
        if request.method == 'POST':
            data = request[BODY]
            require(set(data) == {'installation_id', 'repository_id'} and all(
                type(data[key]) is int and 0 < data[key] < 2**53 for key in data
            ), 'mission_game_invalid', 400)
            path = '/mobile-api/v1/developer/github/game-export'
            data = {**data, 'game_id': root, 'spec': saved_game_spec(result['url'])}
            if edit:
                data['previous_specs'] = edit['previous_specs']
        else:
            data = None
            if action == 'installations':
                path = '/mobile-api/v1/developer/installations'
            else:
                installation = request.query.get('installation_id', '')
                require(re.fullmatch(r'[1-9][0-9]{0,15}', installation) and int(installation) < 2**53,
                        'mission_game_invalid', 400)
                path = '/mobile-api/v1/developer/repositories?installation_id=' + installation
        status, value = await upstream(request.method, path, token=session.access, data=data)
        if request.method == 'POST' and status == 201 and value.get('ok') is True:
            receipt = value.get('export') or {}
            target = {key: data[key] for key in ('installation_id','repository_id')}
            if isinstance(receipt.get('branch'), str):
                target['branch'] = receipt['branch'][:240]

                def remember(doc):
                    targets = doc.setdefault('game_github_targets', {})
                    targets.pop(root, None)
                    targets[root] = target
                    while len(targets) > 20:
                        targets.pop(next(iter(targets)))
                await asyncio.to_thread(store.transaction, session.user_id, remember)
        return json_response(value, status)

    async def file(request):
        configured();m=await asyncio.to_thread(store.detail,request[SESSION].user_id,request.match_info['mission_id'])
        step=next((s for s in m['steps'] if s['id']==request.match_info['step_id'] and s['status']=='completed'),None)
        require(step and step.get('result',{}).get('kind')=='file','mission_file_not_found',404)
        result=step['result'];body=base64.b64decode(result['file'],validate=True);data=result['data']
        require(hashlib.sha256(body).hexdigest()==data['sha256'],'mission_file_invalid',503)
        return web.Response(body=body,content_type=MIME[data['format']],headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','Content-Disposition':"attachment; filename*=UTF-8''"+quote(data['title']+'.'+data['format'],safe='')})
    async def accept_conversation(session,cid,content,model,request_id):
        # This entry is already authenticated by account_routes and cannot set a
        # user/recipient/approval. Verify the native conversation before creating work.
        configured()
        status,value=await upstream('GET','/mobile-api/v1/conversations/'+cid+'/messages?limit=20',token=session.access)
        require(status==200 and value.get('ok') is True,'conversation_not_found',404)
        key='conversation:'+hashlib.sha256((cid+'\0'+request_id).encode()).hexdigest()
        doc=await asyncio.to_thread(store.transaction,session.user_id)
        existing=next((m for m in doc['missions'] if m['request_id']==key),None)
        if existing:
            require(existing.get('original_goal',existing['goal'])==content and existing['model']==model and (existing.get('source') or {}).get('chat_id')==cid,'mission_request_conflict',409);m=existing
        else:
            context='\n'.join(str(v.get('role',''))+': '+str(v.get('content','')) for v in value.get('messages',[])[-4:])[-2000:]
            zone='UTC'
            try:
                from zoneinfo import ZoneInfo
                pulse_status,pulse=await asyncio.wait_for(upstream('GET','/mobile-api/v1/pulse',token=session.access),2)
                candidate=pulse.get('settings',{}).get('timezone')
                if pulse_status==200 and isinstance(candidate,str) and len(candidate)<=80:ZoneInfo(candidate);zone=candidate
            except Exception:pass
            try:
                m=await asyncio.to_thread(store.create,session.user_id,content,None,model,zone,key,
                    source={'chat_id':cid,'title':content[:70],'remote':True},context=context)
            except MissionError as exc:
                if exc.code!='mission_request_conflict':raise
                current=await asyncio.to_thread(store.transaction,session.user_id)
                m=next((x for x in current['missions'] if x['request_id']==key),None)
                require(m and m.get('original_goal',m['goal'])==content and m['model']==model and (m.get('source') or {}).get('chat_id')==cid,'mission_request_conflict',409)
        if m['status']=='draft':await start(session,m['id'],m['revision'],submitted=True)
        m=await asyncio.to_thread(store.detail,session.user_id,m['id'])
        return store.public(m)
    async def detach_conversation(user,cid):
        if not store:return
        def detach(doc):
            for m in doc['missions']:
                source=m.get('source') or {}
                if source.get('chat_id')==cid and not source.get('detached'):
                    source['detached']=True;store.touch(m,store.clock())
        await asyncio.to_thread(store.transaction,user,detach)
    async def conversation_history(user,cid):
        if not store:return []
        from desktop.mission_chat import conversation_messages
        return conversation_messages(await asyncio.to_thread(store.transaction,user),cid,origin)
    app.router.add_get('/web-api/v1/missions/inbox',inbox)
    app.router.add_post('/web-api/v1/missions/inbox/{notice_id}/read',read_notice)
    app.router.add_post('/web-api/v1/missions/submit',submit)
    app.router.add_get('/web-api/v1/missions/project/{project_id}/brief',project_brief)
    app.router.add_get('/web-api/v1/missions/coordinator/projects',coordinator_projects)
    app.router.add_get('/web-api/v1/missions/coordinator/project/{project_id}',project_overview)
    app.router.add_patch('/web-api/v1/missions/project/{project_id}/brief',project_brief)
    app.router.add_post('/web-api/v1/missions/detach-chat',detach_chat)
    app.router.add_post('/web-api/v1/missions/{mission_id}/answer',answer)
    app.router.add_get('/web-api/v1/missions/catalog',catalog)
    app.router.add_get('/web-api/v1/missions/templates', templates)
    app.router.add_delete('/web-api/v1/missions/templates/{template_id}', templates)
    app.router.add_post('/web-api/v1/missions/{mission_id}/template', templates)
    app.router.add_get('/web-api/v1/missions',listing)
    app.router.add_post('/web-api/v1/missions',create)
    app.router.add_get('/web-api/v1/missions/{mission_id}',detail)
    app.router.add_patch('/web-api/v1/missions/{mission_id}/deadline',deadline)
    app.router.add_post('/web-api/v1/missions/{mission_id}/revise',revise)
    app.router.add_delete('/web-api/v1/missions/{mission_id}',delete)
    app.router.add_post('/web-api/v1/missions/{mission_id}/{action:run|pause|cancel|approve|refresh-approval}',action)
    game_path = '/web-api/v1/missions/{mission_id}/games/{step_id:s[1-8]}'
    app.router.add_post(game_path + '/revise', revise_game)
    app.router.add_get(game_path + '/shares', game_shares)
    app.router.add_post(game_path + '/shares', game_shares)
    app.router.add_delete(game_path + r'/shares/{share_id:[a-f0-9]{32}}', game_shares)
    app.router.add_get(game_path + '/github/{action:installations|repositories|target}', game_github)
    app.router.add_post(game_path + '/github', game_github)
    app.router.add_get('/web-api/v1/missions/{mission_id}/files/{step_id:s[1-8]}',file)

    return {'enabled':store is not None,'store':store,'secretary_store':secretary_store,'accept':accept_conversation,'messages':conversation_history,'detach':detach_conversation,'origin':origin}
