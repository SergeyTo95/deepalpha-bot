"""Read-only LetsFG OAuth pilot, using the existing encrypted gateway database.
No booking, payment, profile read, card or passport scopes. No shared identity.
"""
import asyncio,base64,hashlib,hmac,json,os,re,secrets,time
from contextlib import closing
from urllib.parse import urlencode,urlsplit
from cryptography.fernet import Fernet
from aiohttp import ClientSession,ClientTimeout,DummyCookieJar,web
from desktop.guest_store import GuestStore
from desktop.flight_octotrip import _read_envelope

ORIGIN='https://letsfg.co'
PREFIX='/web-api/v1/travel/letsfg'
API_PREFIX='/web-api/v1/missions/letsfg'
SCOPE='flights:search'
HOTEL_SCOPE='hotels:search'
TRAVEL_SCOPE=SCOPE+' '+HOTEL_SCOPE
TOOLS={'search_flights','get_flight_results','get_search_allowance','search_hotels','get_hotel_results'}

def client_id():
    value=os.getenv('VELIA_LETSFG_CLIENT_ID','')
    return value if re.fullmatch(r'lfg_client_[A-Za-z0-9_-]{6,300}',value) else None

def available(user,owner=False):
    allowed={s.strip() for s in os.getenv('VELIA_LETSFG_QA_USER_IDS','').split(',') if s.strip()}
    return bool(client_id() and os.getenv('VELIA_LETSFG_ENABLED')=='1' and (owner is True or str(user) in allowed or os.getenv('VELIA_LETSFG_PUBLIC_READY')=='1'))

class Store(GuestStore):
    def __init__(self,dsn,*,session_key,sqlite_path=None):
        super().__init__(dsn,sqlite_path=sqlite_path)
        if len(session_key)<32:raise ValueError('invalid encryption key')
        self.secret=hashlib.sha256(b'velia-letsfg-account-v1:'+session_key.encode()).digest()
        self.cipher=Fernet(base64.urlsafe_b64encode(hashlib.sha256(b'velia-letsfg-token-v1:'+session_key.encode()).digest()))

    def account(self,user):return hmac.new(self.secret,str(user).encode(),hashlib.sha256).hexdigest()

    def change(self,user,func):
        key=self.account(user)
        with closing(self.connect()) as conn,closing(conn.cursor()) as cur:
            try:
                if self.sqlite_path is not None:cur.execute('BEGIN IMMEDIATE')
                cur.execute('CREATE TABLE IF NOT EXISTS velia_letsfg_connections (owner_hash TEXT PRIMARY KEY, encrypted TEXT NOT NULL)')
                start=self.cipher.encrypt(b'{}').decode()
                self.execute(cur,'INSERT INTO velia_letsfg_connections VALUES (?,?) ON CONFLICT (owner_hash) DO NOTHING',(key,start))
                self.execute(cur,'SELECT encrypted FROM velia_letsfg_connections WHERE owner_hash=?'+(' FOR UPDATE' if self.sqlite_path is None else ''),(key,))
                data=json.loads(self.cipher.decrypt(cur.fetchone()[0].encode()))
                result=func(data)
                self.execute(cur,'UPDATE velia_letsfg_connections SET encrypted=? WHERE owner_hash=?',(self.cipher.encrypt(json.dumps(data).encode()).decode(),key))
                conn.commit();return result
            except BaseException:conn.rollback();raise

    def begin(self,user,session,cid,scope=SCOPE):
        def change(data):
            now=time.time()
            if data.get('flow',{}).get('created',0)>now-10:raise ValueError('connection_busy')
            flow={'state':secrets.token_urlsafe(32),'verifier':secrets.token_urlsafe(48),'session':str(session),
                  'created':now,'expires':now+600,'client':cid,'scope':scope,'generation':secrets.token_hex(16)}
            data.clear();data['flow']=flow
            return dict(flow)
        return self.change(user,change)

    def consume(self,user,session,state):
        def change(data):
            f=data.get('flow')
            if not f or f['session']!=str(session) or f['expires']<time.time() or not isinstance(state,str) or not secrets.compare_digest(f['state'],state):return None
            data.clear();data['generation']=f['generation'];return f
        return self.change(user,change)

    def save(self,user,generation,token):
        def change(data):
            if data.get('generation')!=generation:return False
            data.clear();data.update(token);data['generation']=generation;return True
        return self.change(user,change)

    def token(self,user,cid,required_scope=SCOPE):
        def change(data):
            if data.get('client')!=cid or required_scope not in data.get('scope',SCOPE).split():return None
            if data.get('expires',0)>time.time()+30:return {'access':data['access']}
            if not data.get('refresh') or data.get('refreshing',0)>time.time():return None
            data['refreshing']=time.time()+30
            # Rotating token: consume locally before exchanging to prevent unsafe retry.
            return {'refresh':data.pop('refresh'),'generation':data['generation'],'scope':data.get('scope',SCOPE)}
        return self.change(user,change)

    def status(self,user,cid,required_scope=SCOPE):
        return self.change(user,lambda d:bool(d.get('client')==cid and required_scope in d.get('scope',SCOPE).split() and (d.get('expires',0)>time.time() or d.get('refresh'))))

    def disconnect(self,user):self.change(user,lambda d:d.clear())

def token_data(value,cid,requested_scope=SCOPE):
    if not isinstance(value,dict) or str(value.get('token_type','')).lower()!='bearer':raise ValueError('invalid token')
    access=value.get('access_token');refresh=value.get('refresh_token')
    if not isinstance(access,str) or not re.fullmatch(r'lfg_at_[A-Za-z0-9._~-]{8,4000}',access):raise ValueError('invalid token')
    if refresh is not None and (not isinstance(refresh,str) or not re.fullmatch(r'[!-~]{10,4000}',refresh)):raise ValueError('invalid token')
    scope=value.get('scope')
    if scope is not None and (not isinstance(scope,str) or set(scope.split())!=set(requested_scope.split())):raise ValueError('unexpected scope')
    if not set(requested_scope.split())<={SCOPE,HOTEL_SCOPE}:raise ValueError('unexpected scope')
    lifetime=value.get('expires_in')
    if type(lifetime) is not int or not 60<=lifetime<=7200:raise ValueError('invalid expiry')
    return {'client':cid,'access':access,'refresh':refresh,'expires':time.time()+lifetime,'scope':requested_scope}

async def post(path,*,body=None,form=None,token=None):
    if path not in {'/developers/api/oauth/token','/mcp'}:raise ValueError('forbidden path')
    headers={'Accept':'application/json, text/event-stream','User-Agent':'VELIA/1.0 (+https://velyoncore.ai)'}
    if token:headers['Authorization']='Bearer '+token
    async with ClientSession(timeout=ClientTimeout(total=15,connect=5),cookie_jar=DummyCookieJar(),trust_env=False) as s:
        async with s.post(ORIGIN+path,json=body,data=form,headers=headers,allow_redirects=False) as response:
            if response.status!=200:raise ValueError('provider unavailable')
            chunks=[];size=0
            async for chunk in response.content.iter_chunked(65536):
                size+=len(chunk)
                if size>2*1024*1024:raise ValueError('response too large')
                chunks.append(chunk)
            raw=b''.join(chunks).decode()
            return _read_envelope(raw) if path=='/mcp' else json.loads(raw)

class Connector:
    def __init__(self,store,origin,request=post):
        self.store=store;self.callback=origin.rstrip('/')+PREFIX+'/callback';self.request=request
        u=urlsplit(origin)
        if u.scheme!='https' or not u.netloc or u.username or u.password or u.path not in {'','/'} or u.query or u.fragment:raise ValueError('bad origin')

    async def start(self,user,session,owner=False,scope=SCOPE):
        if not available(user,owner):raise ValueError('not available')
        flow=await asyncio.to_thread(self.store.begin,user,session,client_id(),scope)
        challenge=base64.urlsafe_b64encode(hashlib.sha256(flow['verifier'].encode()).digest()).decode().rstrip('=')
        return ORIGIN+'/connect?'+urlencode({'response_type':'code','client_id':flow['client'],'redirect_uri':self.callback,'scope':scope,
             'state':flow['state'],'code_challenge':challenge,'code_challenge_method':'S256'})

    async def complete(self,user,session,state,code,owner=False):
        if not available(user,owner) or not isinstance(code,str) or not 1<=len(code)<=2000:raise ValueError('invalid callback')
        flow=await asyncio.to_thread(self.store.consume,user,session,state)
        if not flow or flow['client']!=client_id():raise ValueError('invalid callback')
        result=await self.request('/developers/api/oauth/token',form={'grant_type':'authorization_code','code':code,
                         'client_id':flow['client'],'redirect_uri':self.callback,'code_verifier':flow['verifier']})
        if not await asyncio.to_thread(self.store.save,user,flow['generation'],token_data(result,flow['client'],flow.get('scope',SCOPE))):raise ValueError('cancelled')

    async def access(self,user,owner=False,required_scope=SCOPE):
        if not available(user,owner):return None
        cid=client_id();record=await asyncio.to_thread(self.store.token,user,cid,required_scope)
        if not record:return None
        if 'access' in record:return record['access']
        result=await self.request('/developers/api/oauth/token',form={'grant_type':'refresh_token','refresh_token':record['refresh'],'client_id':cid})
        new=token_data(result,cid,record.get("scope",SCOPE))
        if not await asyncio.to_thread(self.store.save,user,record['generation'],new):return None
        return new['access']

    async def call(self,token,name,args):
        if name not in TOOLS:raise ValueError('forbidden tool')
        return await self.request('/mcp',body={'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':name,'arguments':args}},token=token)

def setup(app,*,session_for,same_origin,json_response,origin,dsn,key):
    bridge=Connector(Store(dsn,session_key=key),origin) if dsn and key and origin.startswith('https://') else None
    async def action(request):
        try:
            s=await session_for(request)
            if not s:return json_response({'ok':False,'error':'unauthorized'},401)
            if request.method=='POST' and not same_origin(request):return json_response({'ok':False,'error':'invalid_origin'},403)
            enabled=bool(bridge and available(s.user_id,getattr(s,"owner_console",False)))
            which=request.match_info['action']
            if which=='status':
                connected=enabled and await asyncio.to_thread(bridge.store.status,s.user_id,client_id())
                hotel_connected=connected and await asyncio.to_thread(bridge.store.status,s.user_id,client_id(),HOTEL_SCOPE)
                return json_response({'ok':True,'available':enabled,'connected':connected,'hotel_connected':hotel_connected})
            if which=='disconnect' and bridge:
                await asyncio.to_thread(bridge.store.disconnect,s.user_id);return json_response({'ok':True,'connected':False})
            if not enabled:return json_response({'ok':False,'error':'not_configured'},503)
            return json_response({'ok':True,'authorization_url':await bridge.start(s.user_id,s.id,getattr(s,"owner_console",False),TRAVEL_SCOPE)})
        except Exception:return json_response({'ok':False,'error':'letsfg_unavailable'},503)
    async def callback(request):
        outcome='error'
        try:
            s=await session_for(request)
            states=request.query.getall('state',[]);codes=request.query.getall('code',[])
            if bridge and s and len(states)==len(codes)==1 and not request.query.get('error') and request.query.get('iss') in {None,ORIGIN+'/developers/api'}:
                await bridge.complete(s.user_id,s.id,states[0],codes[0],getattr(s,"owner_console",False));outcome='connected'
        except Exception:pass
        raise web.HTTPSeeOther('/?connection=letsfg&result='+outcome,headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'})
    app.router.add_get(API_PREFIX+'/{action:status}',action)
    app.router.add_post(API_PREFIX+'/{action:authorize|disconnect}',action)
    app.router.add_get(PREFIX+'/callback',callback)
    return bridge
