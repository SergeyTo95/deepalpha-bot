import asyncio
from datetime import datetime,timezone
from urllib.parse import urlsplit,parse_qs
from desktop.flight_whentofly import make_query,normalize,choose,recommendation,booking_url
from desktop.flight_queue import FlightQueue
from desktop.letsfg_connection import Store,Connector,token_data
from desktop.flight_letsfg import rank,search

P={'origin':'IST','destination':'BER','departure':'2027-01-15','return_date':None,'adults':1,'children':0,'cabin':'economy','direct_only':False,'baggage':'unknown','budget':200,'currency':'EUR','airline':None,'airline_only':False,'destination_country':None}
NOW=datetime(2026,12,23,tzinfo=timezone.utc)
PAIR=('IST','BER')
URL='https://whentofly.io/book/wfi1_test?ch=out-velia'
def test_whentofly_indicative_live_and_cached_are_not_confirmed():
    a=make_query(PAIR,P)
    row={'origin_airport':'IST','destination_airport':'BER','departure_date':P['departure'],'return_date':None,'outside_requested_window':False,
         'price_scope':'per_adult','price':{'amount':111,'currency':'EUR'},'airline':'TK','airline_name':'Turkish Airlines','transfers':1,
         'return_transfers':None,'book_url':URL,'cabin':'economy'}
    body={'metadata':{'freshness':'live_kiwi'},'results':[row,{**row,'price':{'amount':100,'currency':'EUR'},'found_at':'2026-12-20T00:00:00Z'},
        {**row,'price':{'amount':1,'currency':'EUR'},'outside_requested_window':True},
        {**row,'price':{'amount':1,'currency':'EUR'},'origin_airport':'SAW'},
        {**row,'price':{'amount':2,'currency':'EUR'},'book_url':'https://evil.example/book/a?ch=out-velia'}]}
    r=normalize(body,a,NOW);assert len(r['rows'])==2
    assert r['rows'][0]['freshness']=='live_kiwi'
    assert r['rows'][1]['freshness']=='cached_indicators'
    result=choose([PAIR],[r],P)
    assert result['status']=='indicative' and result['recommendation'] is None
    assert result['indicative']['total']=='100' and result['indicative']['book_url']==URL
    assert choose([PAIR],[r],{**P,'airline_only':True,'airline':'Belavia'})['status']=='no_matching_quotes'
    assert booking_url('https://whentofly.io.evil.example/book/test?ch=out-velia') is None

def test_provider_queues_are_isolated(tmp_path):
    db=str(tmp_path/'q.sqlite')
    a,b=FlightQueue(sqlite_path=db),FlightQueue(sqlite_path=db,provider='whentofly')
    key=a.key({'x':1});status,lease=a.take(key);assert status=='run'
    assert a.finish(key,lease,{'status':'provider_blocked'})
    assert b.take(key)[0]=='run'

def test_disabled_whentofly_no_network(monkeypatch):
    monkeypatch.delenv('VELIA_FLIGHT_WHENTOFLY_ENABLED',raising=False)
    assert asyncio.run(recommendation(P,'7'))['status']=='not_configured'

def test_oauth_encrypted_per_user_state_scope_refresh_and_disconnect(tmp_path,monkeypatch):
    monkeypatch.setenv('VELIA_LETSFG_ENABLED','1')
    monkeypatch.setenv('VELIA_LETSFG_CLIENT_ID','lfg_client_fixture')
    monkeypatch.setenv('VELIA_LETSFG_QA_USER_IDS','7')
    s=Store(None,session_key='x'*64,sqlite_path=str(tmp_path/'auth.sqlite'))
    calls=[]
    async def request(path,**kw):
        calls.append((path,kw))
        return {'access_token':'lfg_at_fixturetoken','refresh_token':'lfg_rt_fixturetoken','expires_in':3600,'token_type':'Bearer','scope':'flights:search'}
    c=Connector(s,'https://velyoncore.ai',request)
    async def scenario():
        u=await c.start('7','session-A');q=parse_qs(urlsplit(u).query)
        assert q['scope']==['flights:search'] and q['code_challenge_method']==['S256']
        state=q['state'][0]
        for user,session in [('8','session-A'),('7','session-B')]:
            try:await c.complete(user,session,state,'code')
            except ValueError:pass
            else:raise AssertionError('must reject cross account or session')
        assert not calls
        await c.complete('7','session-A',state,'code')
        assert len(calls)==1
        assert await c.access('7')=='lfg_at_fixturetoken'
        assert await c.access('8') is None
        try:await c.complete('7','session-A',state,'code')
        except ValueError:pass
        else:raise AssertionError('must reject replay')
        try:await c.call('token','book_flight',{})
        except ValueError:pass
        else:raise AssertionError('must deny booking')
        assert len(calls)==1
        s.disconnect('7');assert await c.access('7') is None
    asyncio.run(scenario())
    assert b'lfg_at_fixturetoken' not in (tmp_path/'auth.sqlite').read_bytes()

def test_token_rejects_booking_scope():
    try:token_data({'access_token':'lfg_at_fixturetoken','expires_in':3600,'token_type':'Bearer','scope':'flights:search flights:book'},'lfg_client_fixture')
    except ValueError:pass
    else:raise AssertionError('unexpected scope must be rejected')

def test_letsfg_exact_route_passenger_cabin_price_and_no_booking():
    seg={'origin':'IST','destination':'BER','departure':P['departure']+'T10:00:00','arrival':P['departure']+'T11:45:00','airline':'Turkish Airlines','flight_no':'TK123','duration_seconds':10800}
    offer={'price':111,'currency':'EUR','cabin_class':'M','outbound':{'segments':[seg]},'booking_url':'https://letsfg.co/en/booking/123'}
    result={'passenger_ids':['p1'],'status':'completed','offers':[offer,{**offer,'price':1,'cabin_class':'C'}]}
    r=rank(result,P,PAIR,NOW);assert r['compared']==1 and r['recommendation']['total']=='111'
    assert rank(result,{**P,'airline_only':True,'airline':'Turkish Airlines'},PAIR,NOW) is None
    calls=[]
    class Fake:
        async def access(self,user,owner=False):return 'token'
        async def call(self,token,name,args):calls.append(name);return {**result,'search_id':'ws_fixture'}
    assert asyncio.run(search(Fake(),'7',P))['recommendation']['total']=='111'
    assert calls==['search_flights']
def test_owner_gate_not_public(monkeypatch):
    from desktop.flight_whentofly import enabled
    from desktop.letsfg_connection import available
    monkeypatch.setenv('VELIA_FLIGHT_WHENTOFLY_ENABLED','1');monkeypatch.setenv('VELIA_LETSFG_ENABLED','1')
    monkeypatch.setenv('VELIA_LETSFG_CLIENT_ID','lfg_client_fixture')
    for key in ['VELIA_FLIGHT_WHENTOFLY_PUBLIC_READY','VELIA_FLIGHT_WHENTOFLY_QA_USER_IDS','VELIA_LETSFG_PUBLIC_READY','VELIA_LETSFG_QA_USER_IDS']:
        monkeypatch.delenv(key,raising=False)
    assert enabled('x',True) and available('x',True)
    assert not enabled('x') and not available('x')
