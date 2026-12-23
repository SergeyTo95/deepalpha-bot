"""Encrypted owner-scoped checkpoints, leases and single-use approval receipts."""
import base64
from contextlib import closing
from copy import deepcopy
import hashlib
import hmac
import json
import secrets
import re
import time
import uuid
from cryptography.fernet import Fernet, InvalidToken
from desktop.guest_store import GuestStore
from desktop.mission_schema import MissionError,require,validate_plan,timezone,MODELS,TOOLS,digest,text
from desktop.mission_supervision import state_snapshot,record_transitions,public_supervision,ROLES

ACTIVE={'queued','planning','running','pausing','cancelling'}
NOTICE_STATES={'completed','awaiting_approval','waiting_input','failed','interrupted','uncertain'}
MAX_BYTES=4*1024*1024

class MissionStore(GuestStore):
    def __init__(self,dsn=None,*,session_key,sqlite_path=None,clock=time.time):
        super().__init__(dsn,sqlite_path=sqlite_path);self.clock=clock
        self.secret=hashlib.sha256(b'velia-mission-owner-v1:'+session_key.encode()).digest()
        self.cipher=Fernet(base64.urlsafe_b64encode(hashlib.sha256(b'velia-mission-data-v1:'+session_key.encode()).digest()))
        self.game_cipher=Fernet(base64.urlsafe_b64encode(hashlib.sha256(b'velia-game-link-v1:'+session_key.encode()).digest()))
    def owner(self,user):return hmac.new(self.secret,str(user).encode(),hashlib.sha256).hexdigest()
    def initialize(self):
        with closing(self.connect()) as conn,closing(conn.cursor()) as cur:
            cur.execute('CREATE TABLE IF NOT EXISTS velia_mission_workspace (owner_hash TEXT PRIMARY KEY, encrypted TEXT NOT NULL)');conn.commit()
    def transaction(self,user,change=None):
        owner=self.owner(user)
        with closing(self.connect()) as conn,closing(conn.cursor()) as cur:
            try:
                if self.sqlite_path is not None:cur.execute('BEGIN IMMEDIATE')
                initial=self.cipher.encrypt(json.dumps({'owner':owner,'missions':[]}).encode()).decode()
                self.execute(cur,'INSERT INTO velia_mission_workspace(owner_hash,encrypted) VALUES (?,?) ON CONFLICT(owner_hash) DO NOTHING',(owner,initial))
                self.execute(cur,'SELECT encrypted FROM velia_mission_workspace WHERE owner_hash=?'+(' FOR UPDATE' if self.sqlite_path is None else ''),(owner,))
                doc=json.loads(self.cipher.decrypt(cur.fetchone()[0].encode()));require(doc.get('owner')==owner,'mission_storage_unavailable',503)
                before=json.dumps(doc,ensure_ascii=False)
                previous={m['id']:m['status'] for m in doc['missions']}
                previous_steps={m['id']:state_snapshot(m) for m in doc['missions']}
                for m in doc['missions']:
                    if m['status'] in ACTIVE and m.get('lease_until',0)<self.clock():
                        running=next((s for s in m['steps'] if s['status']=='running'),None)
                        uncertain=bool(running and running.get('dispatched') and TOOLS[running['tool']][1]=='external')
                        if running:running.update(status='uncertain' if uncertain else 'pending',error='mission_execution_uncertain' if uncertain else None)
                        m.update(status='uncertain' if uncertain else 'interrupted',lease=None,lease_until=0,updated_at=self.clock(),revision=m['revision']+1)
                for m in doc['missions']:
                    for notice in m.get('notices',[]):
                        if notice['delivery']=='sending' and notice.get('_sending_at',0)+30<self.clock():notice['delivery']='unknown'
                result=change(doc) if change else doc
                for m in doc['missions']:
                    record_transitions(m,previous_steps.get(m['id']),self.clock())
                    if m['status'] in NOTICE_STATES and previous.get(m['id'])!=m['status']:
                        notices=m.setdefault('notices',[])
                        notices.append({'id':str(uuid.uuid5(uuid.UUID(m['id']),m['status']+':'+str(m['revision']))),'task_status':m['status'],'at':self.clock(),'read':False,'delivery':'pending'})
                        del notices[:-32]
                encoded=json.dumps(doc,ensure_ascii=False,allow_nan=False)
                require(len(encoded.encode())<=MAX_BYTES,'mission_storage_full',413)
                # Reserve checkpoint capacity before any worker can dispatch an effect.
                reserved=sum(max(0,2*1024*1024-len(json.dumps(m,ensure_ascii=False).encode())) for m in doc['missions'] if m['status'] in ACTIVE-{'queued'})
                require(len(encoded.encode())+reserved<=MAX_BYTES-4096,'mission_storage_full',413)
                if encoded!=before:self.execute(cur,'UPDATE velia_mission_workspace SET encrypted=? WHERE owner_hash=?',(self.cipher.encrypt(encoded.encode()).decode(),owner))
                conn.commit();return deepcopy(result)
            except BaseException:conn.rollback();raise
    @staticmethod
    def find(doc,id):
        m=next((m for m in doc['missions'] if m['id']==id),None);require(m is not None,'mission_not_found',404);return m
    @staticmethod
    def touch(m,now):m.update(revision=m['revision']+1,updated_at=now)
    def read_game(self, user, mission_id, step_id):
        owner = self.owner(user)
        with closing(self.connect()) as conn, closing(conn.cursor()) as cur:
            self.execute(cur, 'SELECT encrypted FROM velia_mission_workspace WHERE owner_hash=?', (owner,))
            row = cur.fetchone()
        require(row is not None, 'mission_game_not_found', 404)
        doc = json.loads(self.cipher.decrypt(row[0].encode()))
        require(doc.get('owner') == owner, 'mission_storage_unavailable', 503)
        mission = self.find(doc, mission_id)
        return self.game_step(mission, step_id), mission.get('game_shares', {})

    @staticmethod
    def game_step(mission, step_id):
        step = next((item for item in mission['steps'] if item['id'] == step_id), None)
        result = (step or {}).get('result') or {}
        require(step and step['status'] == 'completed' and result.get('kind') == 'game',
                'mission_game_not_found', 404)
        return result['data']

    def game_recipient(self, user):
        digest = hmac.new(self.secret, ('game-recipient:' + str(user)).encode(), hashlib.sha256).hexdigest()
        return digest[:24]

    def open_game_share(self, token):
        try:
            owner, mission_id, step, nonce = json.loads(self.game_cipher.decrypt(token.encode() + b'=' * (-len(token) % 4)))
            return owner, mission_id, step, nonce
        except (InvalidToken, ValueError, TypeError):
            raise MissionError('mission_game_not_found', 404) from None

    def game_shares(self, user, mission_id, step_id, *, scope=None, recipient=None, revoke=None):
        def change(doc):
            mission = self.find(doc, mission_id)
            self.game_step(mission, step_id)
            shares = mission.setdefault('game_shares', {})
            if revoke:
                entry = shares.get(revoke)
                if entry and entry['step'] == step_id:
                    del shares[revoke]
            elif scope:
                require(len(shares) < 20, 'mission_game_share_limit', 409)
                nonce = secrets.token_hex(16)
                token = self.game_cipher.encrypt(json.dumps([user, mission_id, step_id, nonce]).encode()).decode().rstrip('=')
                shares[nonce] = {'step': step_id, 'url': '/game/share/' + token + '/',
                                 'scope': scope, 'recipient': recipient}
            return [{'id': nonce, **{k: entry[k] for k in ('url', 'scope', 'recipient')}}
                    for nonce, entry in shares.items() if entry['step'] == step_id]
        if not scope and not revoke:
            _, shares = self.read_game(user, mission_id, step_id)
            return [{'id': nonce, **{k: entry[k] for k in ('url', 'scope', 'recipient')}}
                    for nonce, entry in shares.items() if entry['step'] == step_id]
        return self.transaction(user, change)

    def create(self,user,goal,plan,model,zone,key,*,source=None,context='',game_revision=None,
               project=None,parent_id=None,revision_text=None):
        require(text(goal,6000));timezone(zone)
        if plan is not None:validate_plan(plan,goal)
        if source is not None:
            require(isinstance(source,dict) and set(source)=={'chat_id','title','remote'})
            require(isinstance(source['chat_id'],str) and re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}',source['chat_id']) and text(source['title'],160) and type(source['remote']) is bool)
        require(isinstance(context,str) and len(context)<=2000)
        require(model in MODELS and isinstance(key,str) and len(key)<=100 and bool(key.strip()))
        payload=[goal,plan,model,zone,source,context]
        if game_revision is not None:payload.append(game_revision)
        if project is not None:payload.append(project)
        if parent_id is not None:payload.append(parent_id)
        fingerprint=digest(payload)
        def change(doc):
            old=next((m for m in doc['missions'] if m['request_id']==key),None)
            if old:require(old['request_hash']==fingerprint,'mission_request_conflict',409);return old
            require(len(doc['missions'])<10,'mission_limit',429)
            now=self.clock();m={'id':str(uuid.uuid4()),'goal':goal,'original_goal':goal,'title':plan['title'] if plan else goal[:120],'model':model,'time_zone':zone,'request_id':key,'request_hash':fingerprint,'revision':1,'created_at':now,'updated_at':now,'status':'draft','lease':None,'lease_until':0,'conversation_id':None,'source':deepcopy(source),'context':context,'needs_plan':plan is None,'plan_generation':0,'question':None,'notices':[],
              'steps':[{**deepcopy(s),'status':'pending','result':None,'error':None,'approval':None,'approved':None} for s in (plan['steps'] if plan else [])]}
            if game_revision is not None:m['game_revision']=deepcopy(game_revision)
            if project is not None:m['project']=deepcopy(project)
            if parent_id is not None:
                m.update(parent_id=parent_id,revision_text=revision_text)
            doc['missions'].insert(0,m);return m
        return self.transaction(user,change)
    def templates(self, user):
        return self.transaction(user, lambda doc: doc.get('templates', []))

    def save_template(self, user, mission_id):
        def change(doc):
            mission = self.find(doc, mission_id)
            require(mission['status'] == 'completed', 'mission_template_requires_completion', 409)
            templates = doc.setdefault('templates', [])
            existing = next((item for item in templates if item['mission_id'] == mission_id), None)
            if existing:
                return existing
            require(len(templates) < 20, 'mission_template_limit', 409)
            template = {
                'id': str(uuid.uuid4()),
                'mission_id': mission_id,
                'title': mission['title'],
                'goal': mission['goal'],
            }
            templates.insert(0, template)
            return template

        return self.transaction(user, change)

    def delete_template(self, user, template_id):
        def change(doc):
            templates = doc.get('templates', [])
            doc['templates'] = [item for item in templates if item['id'] != template_id]

        self.transaction(user, change)

    def detail(self,user,id):return self.transaction(user,lambda doc:self.find(doc,id))
    def set_deadline(self,user,id,revision,due_at):
        def change(doc):
            m=self.find(doc,id)
            require(m['revision']==revision,'mission_revision_conflict',409)
            if due_at is None:m.pop('due_at',None)
            else:m['due_at']=due_at
            self.touch(m,self.clock());return m
        return self.transaction(user,change)
    def claim(self,user,id,revision):
        def change(doc):
            m=self.find(doc,id)
            if m['status'] in {'running','planning'}:return None
            require(m['revision']==revision,'mission_revision_conflict',409)
            require(m['status'] in {'draft','paused','failed','interrupted'},'mission_cannot_resume',409)
            require(not any(o['id']!=id and o['status'] in ACTIVE for o in doc['missions']),'mission_busy',429)
            require(not any(s['status']=='uncertain' for s in m['steps']),'mission_execution_uncertain',409)
            for s in m['steps']:
                if s['status']=='failed':s.update(status='pending',error=None,attempt=s.get('attempt',0)+1)
            m.update(status='running',lease=secrets.token_hex(16),lease_until=self.clock()+180);self.touch(m,self.clock());return m
        return self.transaction(user,change)
    def enqueue(self,user,id,revision,*,draft_only=False):
        def change(doc):
            m=self.find(doc,id)
            if draft_only and m['status']!='draft':return m
            if m['status'] in {'queued','running','planning'}:return m
            require(draft_only or m['revision']==revision,'mission_revision_conflict',409)
            require(m['status'] in {'draft','paused','failed','interrupted'},'mission_cannot_resume',409)
            require(not any(s['status']=='uncertain' for s in m['steps']),'mission_execution_uncertain',409)
            for s in m['steps']:
                if s['status']=='failed':s.update(status='pending',error=None,attempt=s.get('attempt',0)+1)
            if m.get('needs_plan') and m['status']=='failed':m['plan_generation']=m.get('plan_generation',0)+1
            m.update(planning_error=None,status='queued',lease=secrets.token_hex(16),lease_until=self.clock()+180);self.touch(m,self.clock());return m
        return self.transaction(user,change)
    def activate(self,user,id,lease):
        def change(doc):
            m=self.find(doc,id)
            require(m['lease']==lease and m['status']=='queued','mission_lease_lost',409)
            require(not any(o['id']!=id and o['status'] in ACTIVE-{'queued'} for o in doc['missions']),'mission_busy',429)
            m.update(status='planning' if m.get('needs_plan') else 'running',lease=secrets.token_hex(16),lease_until=self.clock()+180)
            self.touch(m,self.clock());return m
        return self.transaction(user,change)
    def planned(self,user,id,lease,result):
        def change(m):
            if m['status'] in {'pausing','cancelling'}:
                m.update(status='paused' if m['status']=='pausing' else 'cancelled',lease=None,lease_until=0);return
            require(m['status']=='planning','mission_lease_lost',409)
            if 'question' in result:
                m.update(status='waiting_input',question=result['question'],lease=None,lease_until=0)
            else:
                validate_plan(result,m['goal']);m.update(title=result['title'],needs_plan=False,status='running',question=None)
                m['steps']=[{**deepcopy(s),'status':'pending','result':None,'error':None,'approval':None,'approved':None} for s in result['steps']]
        return self.checkpoint(user,id,lease,change)
    def answer(self,user,id,revision,answer,key):
        require(text(answer,2000) and text(key,100),'mission_invalid_request')
        def change(doc):
            m=self.find(doc,id)
            previous=m.get('last_answer')
            if previous and previous['key']==key:
                require(previous['hash']==digest(answer),'mission_request_conflict',409);return m
            require(m['revision']==revision and m['status']=='waiting_input','mission_revision_conflict',409)
            goal=m['goal']+'\nОтвет пользователя: '+answer;require(len(goal)<=6000,'mission_context_too_long')
            m.update(goal=goal,question=None,status='paused',plan_generation=m.get('plan_generation',0)+1,last_answer={'key':key,'hash':digest(answer)})
            self.touch(m,self.clock());return m
        return self.transaction(user,change)
    def inbox(self,user):
        doc=self.transaction(user);notices=[]
        labels={'completed':'Задача выполнена','awaiting_approval':'Нужно ваше подтверждение','waiting_input':'Нужно уточнение','failed':'Задача требует внимания','interrupted':'Задачу можно продолжить','uncertain':'Нужно проверить результат действия'}
        for m in doc['missions']:
            for n in m.get('notices',[]):
                notices.append({**{k:deepcopy(v) for k,v in n.items() if not k.startswith('_')},'transport_cleared':n.get('_cleared') is True,'mission_id':m['id'],'title':labels[n['task_status']]+': '+m['title'],'kind':'task','status':'read' if n['read'] else 'unread','resource':{'kind':'mission','id':m['id'],'chat_id':m.get('source',{}).get('chat_id') if m.get('source') else None}})
        return sorted(notices,key=lambda n:n['at'],reverse=True)[:100]
    def notice(self,user,id,change):
        def update(doc):
            found=next(((m,n) for m in doc['missions'] for n in m.get('notices',[]) if n['id']==id),None)
            require(found is not None,'mission_not_found',404)
            return change(*found)
        return self.transaction(user,update)
    def checkpoint(self,user,id,lease,change):
        def update(doc):
            m=self.find(doc,id);require(m['lease']==lease and m['status'] in ACTIVE,'mission_lease_lost',409)
            result=change(m);self.touch(m,self.clock());return result if result is not None else m
        return self.transaction(user,update)
    def begin(self,user,id,lease):
        def change(m):
            if m['status'] in {'pausing','cancelling'}:
                m.update(status='paused' if m['status']=='pausing' else 'cancelled',lease=None,lease_until=0);return {'stop':True}
            require(not m.get('needs_plan'),'mission_plan_required',409)
            step=next((s for s in m['steps'] if s['status']!='completed'),None)
            if step is None:m.update(status='completed',lease=None,lease_until=0);return {'stop':True}
            require(step['status']=='pending','mission_cannot_resume',409)
            step.update(status='running',error=None,dispatched=False);m['lease_until']=self.clock()+180
            return {'mission':m,'step':step}
        return self.checkpoint(user,id,lease,change)
    def wait_approval(self,user,id,lease,step_id,preview):
        def change(m):
            step=next(s for s in m['steps'] if s['id']==step_id)
            if m['status']!='running':
                step['status']='pending';m.update(status='paused' if m['status']=='pausing' else 'cancelled',lease=None,lease_until=0);return
            step.update(status='awaiting_approval',approval={'token':secrets.token_urlsafe(32),'expires_at':self.clock()+600,'hash':digest(preview),'preview':preview},approved=None)
            m.update(status='awaiting_approval',lease=None,lease_until=0)
        return self.checkpoint(user,id,lease,change)
    def ready(self,user,id,lease,step_id):
        def change(m):
            step=next(s for s in m['steps'] if s['id']==step_id)
            if m['status']!='running':
                step['status']='pending';m.update(status='paused' if m['status']=='pausing' else 'cancelled',lease=None,lease_until=0);return False
            step['dispatched']=True;step['dispatch_count']=step.get('dispatch_count',0)+1;return True
        return self.checkpoint(user,id,lease,change)
    def approve(self,user,id,revision,token,*,refresh=False):
        def change(doc):
            m=self.find(doc,id);require(m['revision']==revision,'mission_revision_conflict',409);require(m['status']=='awaiting_approval','mission_approval_required',409)
            step=next(s for s in m['steps'] if s['status']=='awaiting_approval');a=step['approval']
            if refresh:a.update(token=secrets.token_urlsafe(32),expires_at=self.clock()+600);self.touch(m,self.clock());return m
            require(isinstance(token,str) and hmac.compare_digest(token,a['token']),'mission_approval_invalid',409)
            require(a['expires_at']>self.clock(),'mission_approval_expired',409)
            step.update(status='pending',approved={'hash':a['hash'],'until':self.clock()+600,'at':self.clock()},approval=None)
            m.update(status='paused');self.touch(m,self.clock());return m
        return self.transaction(user,change)
    def control(self,user,id,revision,action):
        def change(doc):
            m=self.find(doc,id);require(m['revision']==revision,'mission_revision_conflict',409)
            if action=='delete':require(m['status'] not in ACTIVE,'mission_busy',409);doc['missions'].remove(m);return {'deleted':True}
            require(m['status'] not in {'completed','cancelled'},'mission_cannot_resume',409)
            require(action in {'pause','cancel'},'mission_invalid_request')
            require(action!='pause' or m['status']!='uncertain','mission_execution_uncertain',409)
            busy=m['status']=='planning' or any(s['status']=='running' for s in m['steps'])
            m['status']=('pausing' if action=='pause' else 'cancelling') if busy else ('paused' if action=='pause' else 'cancelled')
            for s in m['steps']:
                if s['status']=='awaiting_approval':s.update(status='pending',approval=None)
                if s['status']!='running':s['approved']=None
            if not busy:m.update(lease=None,lease_until=0)
            self.touch(m,self.clock());return m
        return self.transaction(user,change)
    @staticmethod
    def public(m,*,summary=False):
        value=deepcopy(m)
        value.pop('history',None)
        if not summary:value['supervision']=public_supervision(m)
        for k in ('lease','lease_until','conversation_id','request_id','request_hash','notices','context','last_answer','original_goal','game_revision','game_shares','revision_text'):value.pop(k,None)
        for step in value.setdefault('steps', []):
            step.pop('approved',None)
            step.pop('dispatched',None)
            step.pop('dispatch_count',None)
            if not summary:step['role']=ROLES.get(step['tool'],'review')
            if summary:step.pop('result',None);step.pop('arguments',None);step.pop('approval',None)
            elif step.get('result'):
                step['result'].pop('file',None)
                if step['result']['kind'] == 'game':
                    step['result']['data']['url'] = '/game/project/' + m['id'] + '/' + step['id'] + '/'
        return value
