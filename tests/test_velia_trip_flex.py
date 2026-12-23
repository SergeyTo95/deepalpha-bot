import asyncio
from datetime import date,datetime,timezone
import pytest

from desktop.trip_flex import compare_flexible
from desktop.mission_schema import MissionError

TODAY=date(2027,1,1)
P={'origin':'IST','destination':'BER','departure':'2027-01-15','return_date':'2027-01-20',
   'adults':2,'children':0,'cabin':'economy','direct_only':True,'baggage':'unknown',
   'budget':1000,'currency':'EUR','airline':None,'airline_only':False,'destination_country':None}
URL='https://whentofly.io/book/wfi1_test?ch=out-velia'


class Queue:
    def __init__(self):self.calls=[]
    async def search(self,args,fetch):
        self.calls.append(args)
        return await fetch(args)


def enable(monkeypatch):
    q=Queue()
    monkeypatch.setenv('VELIA_FLIGHT_WHENTOFLY_ENABLED','1')
    monkeypatch.delenv('VELIA_FLIGHT_WHENTOFLY_PUBLIC_READY',raising=False)
    monkeypatch.delenv('VELIA_FLIGHT_WHENTOFLY_QA_USER_IDS',raising=False)
    monkeypatch.setenv('VELIA_WEB_GUEST_DATABASE_URL','fake-db')
    monkeypatch.setattr('desktop.flight_whentofly.shared_queue',lambda dsn:q)
    return q


def observation(args,total='200',freshness='live_kiwi'):
    return {'route':[args['from'][8:],args['to'][8:]],
            'departure':args['earliest'],'return_date':None if args.get('one_way') else args['latest'],
            'total':total,'currency':args['currency'],'adults':args['adults'],'carrier':'Turkish Airlines',
            'carrier_code':'TK','per_adult':str(float(total)/args['adults']),'stops':0,
            'return_stops':0,'freshness':freshness,'found_at':None,
            'retrieved_at':datetime.now(timezone.utc).isoformat(),'book_url':URL}


def base(flight=P,total='400',freshness='live_kiwi'):
    from desktop.flight_whentofly import make_query
    return {'selection':{'provider':'WhentoFly','status':'indicative','indicative':
            observation(make_query((flight['origin'],flight['destination']),flight),total,freshness)}}


def test_no_request_or_public_disabled_makes_no_calls(monkeypatch):
    q=enable(monkeypatch)
    async def fail(_):raise AssertionError('network path not permitted')
    result=asyncio.run(compare_flexible({'flight':P},'UTC',owner=True,today=TODAY,fetch=fail))
    assert result['status']=='not_requested' and not q.calls
    result=asyncio.run(compare_flexible({'flight':P,'flex_days':3},'UTC',owner=False,today=TODAY,fetch=fail))
    assert result['status']=='not_configured' and not q.calls
    with pytest.raises(MissionError):
        asyncio.run(compare_flexible({'flight':P,'flex_days':4},'UTC',today=TODAY))


def test_date_window_preserves_duration_and_budget(monkeypatch):
    q=enable(monkeypatch)
    async def fetch(args):
        return {'status':'ok','rows':[observation(args)]}
    r=asyncio.run(compare_flexible({'flight':P,'flex_days':3,'base':base()},'UTC',owner=True,today=TODAY,fetch=fetch))
    assert len(q.calls)==2
    assert {(x['earliest'],x['latest']) for x in q.calls}=={('2027-01-12','2027-01-17'),('2027-01-18','2027-01-23')}
    assert all(x['min_days']==x['max_days']==5 and x['max_transfers']==0 for x in q.calls)
    assert r['compared']==2 and r['lowest_indicative']['difference']=='200'
    assert r['price_basis']=='indicative_airfare_only' and not r['verified_offers']


def test_single_date_sample_and_airport_change_only_one_side(monkeypatch):
    q=enable(monkeypatch)
    async def fetch(args):return {'status':'ok','rows':[observation(args)]}
    r=asyncio.run(compare_flexible({'flight':P,'flex_days':2,'nearby_airports':True,'base':base()},'UTC',owner=True,today=TODAY,fetch=fetch))
    assert len(q.calls)==2
    assert {a['kind'] for a in r['alternatives']}=={'date','airport'}
    airport=next(a for a in r['alternatives'] if a['kind']=='airport')
    assert airport['transfer_not_included'] and len(airport['airport_changes'])==1
    assert airport['airport_changes'][0]['straight_line_distance_km']<=85
    assert airport['parameters']['departure']==P['departure']
    assert airport['parameters']['return_date']==P['return_date']
    assert (airport['parameters']['origin']!=P['origin'])!=(airport['parameters']['destination']!=P['destination'])


def test_no_age_comparison_and_unsupported_constraints(monkeypatch):
    q=enable(monkeypatch)
    async def fetch(args):return {'status':'ok','rows':[observation(args,'100','cached_indicators')]}
    r=asyncio.run(compare_flexible({'flight':P,'flex_days':1,'base':base()},'UTC',owner=True,today=TODAY,fetch=fetch))
    assert r['compared']==2 and r['lowest_indicative'] is None
    r=asyncio.run(compare_flexible({'flight':{**P,'children':1},'flex_days':1},'UTC',owner=True,today=TODAY,fetch=fetch))
    assert r['status']=='provider_constraints' and len(q.calls)==2


def test_ambiguous_metro_requires_explicit_airport_flex(monkeypatch):
    q=enable(monkeypatch)
    async def fetch(args):return {'status':'ok','rows':[observation(args)]}
    flight={**P,'origin':'Rome'}
    r=asyncio.run(compare_flexible({'flight':flight,'flex_days':1},'UTC',owner=True,today=TODAY,fetch=fetch))
    assert r['status']=='airport_required' and not q.calls
    r=asyncio.run(compare_flexible({'flight':flight,'nearby_airports':True},'UTC',owner=True,today=TODAY,fetch=fetch))
    assert len(q.calls)==2 and r['scope']=='airport_candidates_only'
    assert all(a['transfer_not_included'] and a['parameters']['origin'] in {'CIA','FCO'} for a in r['alternatives'])
    assert r['lowest_indicative'] is None


def test_date_window_never_queries_past_or_paid_provider(monkeypatch):
    q=enable(monkeypatch)
    async def fetch(args):return {'status':'rate_limited','retry_after':30}
    flight={**P,'departure':TODAY.isoformat(),'return_date':'2027-01-06'}
    r=asyncio.run(compare_flexible({'flight':flight,'flex_days':3},'UTC',owner=True,today=TODAY,fetch=fetch))
    assert len(q.calls)<=2 and all(x['earliest']>=TODAY.isoformat() for x in q.calls)
    assert r['lowest_indicative'] is None and not r['compared']


def test_global_deadline_preserves_first_completed_alternative(monkeypatch):
    q=enable(monkeypatch)
    monkeypatch.setattr('desktop.trip_flex.MAX_COMPARISON_SECONDS',.1)
    monkeypatch.setattr('desktop.trip_flex.MIN_REMAINING_SECONDS',.01)
    async def fetch(args):
        if len(q.calls)==1:return {'status':'ok','rows':[observation(args)]}
        await asyncio.sleep(1)
        raise AssertionError('comparison deadline must cancel the wait')
    r=asyncio.run(compare_flexible({'flight':P,'flex_days':1,'base':base()},'UTC',owner=True,today=TODAY,fetch=fetch))
    assert r['compared']==1 and r['deadline_reached'] and r['partial']
    assert r['alternatives'][0]['selection']['status']=='indicative'
    assert r['alternatives'][1]['selection']['status']=='comparison_timeout'
    assert r['lowest_indicative']['difference']=='200'


def test_global_deadline_does_not_start_if_insufficient_time(monkeypatch):
    q=enable(monkeypatch)
    monkeypatch.setattr('desktop.trip_flex.MAX_COMPARISON_SECONDS',.1)
    monkeypatch.setattr('desktop.trip_flex.MIN_REMAINING_SECONDS',.2)
    async def fetch(_):raise AssertionError('no request if insufficient remaining')
    r=asyncio.run(compare_flexible({'flight':P,'flex_days':1},'UTC',owner=True,today=TODAY,fetch=fetch))
    assert r['deadline_reached'] and r['partial'] and not q.calls
