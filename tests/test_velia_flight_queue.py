import asyncio
from datetime import datetime, timezone
from desktop.flight_queue import FlightQueue, MAX_PENDING, LEASE_SECONDS, CACHE_SECONDS
from desktop.flight_octotrip import arguments, normalize, rank, recommendation, _read_envelope

def test_shared_database_queue_cache_fifo_restart_and_cooldown(tmp_path):
    clock=[1000.]
    a=FlightQueue(sqlite_path=str(tmp_path/'q.sqlite'),clock=lambda:clock[0])
    b=FlightQueue(sqlite_path=str(tmp_path/'q.sqlite'),clock=lambda:clock[0])
    ka,kb,kc=map(lambda x:a.key({'route':x}),['a','b','c'])
    state,lease=a.take(ka);assert state=='run'
    assert b.take(ka)==('wait',None)
    clock[0]+=.1;assert b.take(kb)==('wait',None)
    clock[0]+=.1;assert a.take(kc)==('wait',None)
    assert a.finish(ka,lease,{'status':'ok','rows':[]})
    assert b.take(ka)==('cached',{'status':'ok','rows':[]})
    clock[0]+=1;assert b.take(kb)==('wait',None)
    clock[0]+=.11;assert a.take(kc)==('wait',None)
    state,lease=b.take(kb);assert state=='run'
    clock[0]+=LEASE_SECONDS+.01
    # Old pending tickets expire instead of running unattended later.
    assert a.take(kc,enqueue=False)==('busy',None)
    state,new=a.take(kc);assert state=='run'
    assert not b.finish(kb,lease,{'status':'ok','rows':[]})
    assert a.finish(kc,new,{'status':'provider_blocked'})
    clock[0]+=CACHE_SECONDS+1000
    assert b.take(ka)==('blocked',None)

def test_bound_distinct_search_queue(tmp_path):
    a=FlightQueue(sqlite_path=str(tmp_path/'q.sqlite'))
    for i in range(MAX_PENDING):assert a.take(a.key({'n':i}))[0] in {'run','wait'}
    assert a.take(a.key({'n':999}))==('busy',None)

def test_local_concurrent_identical_searches_only_one_provider_request(tmp_path):
    async def run():
        a=FlightQueue(sqlite_path=str(tmp_path/'q.sqlite'));calls=[]
        async def fake(args):
            calls.append(args);await asyncio.sleep(.05);return {'status':'ok','rows':[]}
        args={'route':'A'}
        results=await asyncio.gather(*(a.search(args,fake) for _ in range(100)))
        assert len(calls)==1 and all(r['status']=='ok' for r in results)
        assert (await a.search(args,fake))['cached']
        assert len(calls)==1
    asyncio.run(run())

P={'origin':'IST','destination':'BER','departure':'2027-01-15','return_date':None,'adults':1,'children':0,'cabin':'economy','baggage':'unknown','direct_only':True,'budget':200,'currency':'EUR','airline':None,'airline_only':False,'destination_country':None}
def test_provider_schema_and_ranking_fail_closed():
    a=arguments(('IST','BER'),P);now=datetime(2026,12,23,tzinfo=timezone.utc)
    leg={'flight_number':'TK123','carrier':'Turkish Airlines','departure':'IST','arrival':'BER','departure_date':P['departure'],'arrival_date':P['departure'],'departure_time':'10:00','arrival_time':'11:30'}
    row={'price':100,'currency':'EUR','outbound':{'legs':[leg],'duration_minutes':150},'return':None,'booking_url':'https://untrusted.example/user'}
    payload={'query':a,'results':[row,{**row,'price':90},{**row,'price':70,'currency':'USD'}]}
    r=normalize(payload,a,now);assert len(r['rows'])==2
    assert 'untrusted' not in str(r)
    pairs=[(('IST','BER'),r)]
    assert rank(pairs,P,now)['recommendation']['total']=='90'
    assert rank(pairs,{**P,'airline':'Turkish Airlines','airline_only':True},now)['recommendation'] is None
    assert normalize({**payload,'query':{**a,'adults':2}},a,now)['status']=='provider_unavailable'
    assert _read_envelope('data: {"jsonrpc":"2.0","id":1,"result":{"structuredContent":{"x":1}}}\n\n')=={'x':1}
    assert _read_envelope('data: {"jsonrpc":"2.0","id":9,"result":{"structuredContent":{"x":1}}}\n\n') is None

def test_pilot_disabled_no_database_or_request(monkeypatch):
    monkeypatch.setenv('VELIA_FLIGHT_OCTOTRIP_ENABLED','1')
    monkeypatch.delenv('VELIA_FLIGHT_OCTOTRIP_PROVIDER_APPROVED',raising=False)
    class NoQueue:
        async def search(self,*a):raise AssertionError('must not call')
    assert asyncio.run(recommendation(P,'abc',queue=NoQueue()))['status']=='not_configured'

def test_two_queue_instances_coalesce_and_throttle_shared_requests(tmp_path):
    async def run():
        import time
        db=str(tmp_path/'global.sqlite')
        a,b=FlightQueue(sqlite_path=db),FlightQueue(sqlite_path=db)
        calls=[]
        async def fake(args):
            calls.append((args['n'],time.monotonic()))
            await asyncio.sleep(.1)
            return {'status':'ok','rows':[]}
        r=await asyncio.gather(a.search({'n':1},fake),b.search({'n':1},fake),b.search({'n':2},fake))
        assert all(x['status']=='ok' for x in r)
        assert len(calls)==2 and calls[1][1]-calls[0][1]>=1.1
    asyncio.run(run())

def test_rate_limited_pauses_other_requests(tmp_path):
    clock=[10.]
    a=FlightQueue(sqlite_path=str(tmp_path/'limit.sqlite'),clock=lambda:clock[0])
    key=a.key({'a':1});other=a.key({'a':2})
    state,lease=a.take(key);assert state=='run'
    assert a.finish(key,lease,{'status':'rate_limited'},cooldown=60)
    assert a.take(other)==('blocked',None)
    clock[0]+=59;assert a.take(other)==('blocked',None)
    clock[0]+=2;assert a.take(other)[0]=='run'
