import asyncio
import pytest
from urllib.parse import urlparse,parse_qs
from desktop.ground_transport import wants_ground,prepare_ground,validate_ground
from desktop.mission_schema import validate_plan,MissionError
from desktop.mission_delivery import planning_prompt

def args(**kw):
    return dict(modes=['train','bus'],origin='Ankara',destination='Istanbul',origin_country='TR',destination_country='TR',departure='2027-02-01',return_date=None,language='ru',**{})|kw

def test_ground_modes_and_validation():
    goal='Сравни поезд и автобус из Анкары в Стамбул'
    assert wants_ground(goal)
    assert not wants_ground('Спланируй поездку в Рим')
    assert not wants_ground('Создай приложение для автобусов')
    assert wants_ground('Find a rental car in London')
    a=args();validate_ground(a,goal=goal)
    plan={'title':'Наземная поездка','steps':[{'id':'s1','title':'Транспорт','tool':'ground.transport','arguments':a}]}
    validate_plan(plan,goal)
    for change in ({'modes':['rental_car']},{'origin':'ул. 17 @home'},{'return_date':'2027-01-01'},{'destination':None}):
        with pytest.raises(MissionError):validate_ground(a|change,goal=goal)
    result=prepare_ground(a)
    assert not result['verified_offers'] and not result['schedule_verified'] and not result['reserved'] and not result['paid']
    assert [x['mode'] for x in result['options']]==['train','bus']
    link=result['options'][0]['links'][0]['url']
    q=parse_qs(urlparse(link).query)
    assert q['origin']==['Ankara, TR'] and q['destination']==['Istanbul, TR'] and q['travelmode']==['transit']
    assert result['options'][0]['links'][1]['url']=='https://ebilet.tcddtasimacilik.gov.tr/'

def test_ground_prompt_only_and_rental_without_destination():
    a=args(modes=['rental_car'],destination=None,destination_country=None,departure=None)
    result=prepare_ground(a)
    assert result['options'][0]['links'][0]['kind']=='rental_map'
    assert len(result['options'][0]['links'])==1
    prompt=planning_prompt({'goal':'Найди аренду авто в Анкаре','time_zone':'UTC'})
    assert '"ground.transport":' in prompt and '"flight.prepare":' not in prompt and '"hotel.prepare":' not in prompt
    assert '"ground.transport":' not in planning_prompt({'goal':'Привет','time_zone':'UTC'})

def test_ground_search_only_canonical_public_cities_and_bounded_sources():
    async def scenario():
        from desktop.ground_transport import prepare_ground_sources
        from desktop.web_search import SearchUnavailable
        class Search:
            available=True
            def __init__(self):self.calls=[]
            async def search(self,query):
                self.calls.append(query)
                return {'results':[
                    {'title':'Ankara train times','url':'https://example.com/train','snippet':'Istanbul train booking timetable'},
                    {'title':'Ankara train','url':'https://localhost/train','snippet':'Istanbul train'},
                    {'title':'Ankara cafe','url':'https://example.com/cafe','snippet':'Restaurants in Ankara'},
                    {'title':'Rome trains','url':'https://example.com/rome','snippet':'Train Timetable Rome'},
                ]}
        s=Search();goal='Сравни поезд и автобус из Анкары в Стамбул. Мой email alice@example.com'
        result=await prepare_ground_sources(args(),goal,s)
        assert len(s.calls)==1 and 'Ankara Turkey' in s.calls[0] and 'alice' not in s.calls[0]
        assert result['search_state']=='source_leads' and len(result['sources'])==1
        assert not result['verified_offers'] and not result['schedule_verified']
        private=await prepare_ground_sources(args(origin='Private Place'),goal,s)
        assert len(s.calls)==1 and private['search_state']=='handoff_only' and private['options']
        class Unavailable(Search):
            async def search(self,q):raise SearchUnavailable()
        fallback=await prepare_ground_sources(args(),goal,Unavailable())
        assert fallback['search_state']=='handoff_only' and fallback['options']
    asyncio.run(scenario())


def test_personal_tools_dedicated_selection_and_service_not_shopping():
    import json
    cases=[
        ('Найди поезд и автобус из Анкары в Стамбул','ground.transport'),
        ('Найди цену автобуса из Анкары в Стамбул','ground.transport'),
        ('Найди где купить Samsung S26 Ultra в Турции и сравни цены','shopping.find'),
        ('Найди клинику в Анталии и сравни цены','local.places'),
        ('Найди рестораны и магазины в Риме','local.places'),
        ('Найди авиабилеты и отель в Риме','trip.prepare'),
    ]
    for goal,tool in cases:
        prompt=planning_prompt({'goal':goal,'time_zone':'UTC'})
        payload=json.loads(prompt[prompt.rfind('{"goal":'):])
        assert list(payload['tools'])==[tool],goal


def _gtfs_fixture(**override):
    import io, zipfile
    tables={
        'agency.txt':'agency_timezone\nAmerica/Chicago\n',
        'stops.txt':'stop_id,stop_name,location_type,parent_station\na,Alpha,0,\nb,Beta,0,\nc,Gamma,0,\n',
        'routes.txt':'route_id,route_type,route_short_name\nr,3,27\nrail,2,X\n',
        'trips.txt':'route_id,service_id,trip_id\nr,weekday,t1\nr,weekday,t2\nr,extra,t3\nr,weekday,t4\nrail,weekday,t5\nr,weekday,t6\n',
        'calendar.txt':'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\nweekday,1,1,1,1,1,0,0,20261221,20270101\n',
        'calendar_dates.txt':'service_id,date,exception_type\nextra,20261226,1\nweekday,20261225,2\n',
        'stop_times.txt':('trip_id,stop_id,stop_sequence,departure_time,arrival_time,pickup_type,drop_off_type\n'
                          't1,a,1,12:00:00,12:00:00,0,0\nt1,b,2,12:30:00,12:30:00,0,0\n'
                          't2,a,1,24:30:00,24:30:00,0,0\nt2,b,2,25:00:00,25:00:00,0,0\n'
                          't3,a,1,10:30:00,10:30:00,0,0\nt3,b,2,11:00:00,11:00:00,0,0\n'
                          't4,b,1,10:00:00,10:00:00,0,0\nt4,a,2,11:00:00,11:00:00,0,0\n'
                          't5,a,1,08:00:00,08:00:00,0,0\nt5,b,2,08:30:00,08:30:00,0,0\n'
                          't6,a,1,09:00:00,09:00:00,1,0\nt6,b,2,09:30:00,09:30:00,0,0\n'),
    }
    tables.update(override)
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for k,v in tables.items():z.writestr(k,v)
    return buf.getvalue()


def test_gtfs_exact_date_exception_midnight_and_return():
    from desktop.ground_gtfs import planned_routes
    from datetime import datetime,timezone
    p=args(modes=['bus'],origin='Alpha',destination='Beta',origin_country='US',destination_country='US',departure='2026-12-24',return_date='2026-12-24')
    now=datetime(2026,12,23,8,tzinfo=timezone.utc)
    out=planned_routes(_gtfs_fixture(),p,now)
    assert len(out)==2
    rows=out[0]['departures']
    assert [r['departure'] for r in rows]==['2026-12-24T00:30:00-06:00','2026-12-24T12:00:00-06:00']
    assert [r['arrival'] for r in rows]==['2026-12-24T01:00:00-06:00','2026-12-24T12:30:00-06:00']
    assert all(r['route']=='27' and r['duration_minutes']==30 for r in rows)
    assert out[1]['departures'][0]['from_stop']=='Beta'
    # Cancelled Friday has only the previous Thursday's after-midnight service.
    friday=planned_routes(_gtfs_fixture(),p|{'departure':'2026-12-25','return_date':None},now)
    assert [r['departure'] for r in friday[0]['departures']]==['2026-12-25T00:30:00-06:00']
    # Saturday gets the explicit calendar_dates service addition, not Friday's cancellation.
    saturday=planned_routes(_gtfs_fixture(),p|{'departure':'2026-12-26','return_date':None},now)
    assert [r['departure'] for r in saturday[0]['departures']]==['2026-12-26T10:30:00-06:00']
    assert planned_routes(_gtfs_fixture(),p|{'departure':'2027-03-04','return_date':None},now)==[]
    assert planned_routes(_gtfs_fixture(),p|{'origin':'Alph'},now)==[]
    assert planned_routes(_gtfs_fixture(**{'stops.txt':'stop_id,stop_name\na,Alpha\nb,Beta\nc,Alpha\n'}),p,now)==[]
    # Frequency-based trip templates are not exact departures.
    freq=planned_routes(_gtfs_fixture(**{'frequencies.txt':'trip_id\nt1\n'}),p,now)
    assert len(freq[0]['departures'])==1


def test_gtfs_archive_and_dst_safeguards():
    from desktop import ground_gtfs as g
    from datetime import date
    from zoneinfo import ZoneInfo
    # GTFS noon-minus-12 rule keeps ordinary daytime trips local even on DST change.
    assert g._local_time(date(2026,3,8),6*3600,ZoneInfo('America/Chicago')).isoformat()=='2026-03-08T06:00:00-05:00'
    with pytest.raises(ValueError):g._archive(b'a'*(g.MAX_BYTES+1))
    with pytest.raises(ValueError):g._archive(_gtfs_fixture(**{str(i):'x' for i in range(40)}))
    p=args(modes=['bus'],origin='Alpha',destination='Beta',origin_country='US',destination_country='US',departure='2026-12-24')
    assert g.eligible(p,'Find bus Corpus Christi Alpha to Beta')
    assert not g.eligible(p,'Find bus Alpha to Beta')
    assert not g.eligible(p|{'origin':'Al'},'Find bus Corpus Christi Alpha to Beta')
    assert not g.eligible(p|{'origin_country':'FR'},'Find bus Corpus Christi Alpha to Beta')


def test_gtfs_provider_cache_and_ground_integration(monkeypatch):
    from desktop import ground_gtfs as g
    from desktop.ground_transport import prepare_ground_sources
    from datetime import datetime,date,timedelta
    from zoneinfo import ZoneInfo
    async def scenario():
        d=(datetime.now(ZoneInfo(g.SOURCE['timezone'])).date()+timedelta(days=1))
        datecode=d.strftime('%Y%m%d')
        data=_gtfs_fixture(**{
            'calendar.txt':'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\nweekday,1,1,1,1,1,1,1,'+datecode+','+datecode+'\n',
            'calendar_dates.txt':'service_id,date,exception_type\n',
        })
        calls=[]
        async def fetch(source):calls.append(1);return data
        monkeypatch.setattr(g,'_fetch',fetch);monkeypatch.setattr(g,'_CACHES',{'ccrta':g.ScheduleCache()})
        p=args(modes=['bus'],origin='Alpha',destination='Beta',origin_country='US',destination_country='US',departure=d.isoformat())
        goal='Find bus Corpus Christi Alpha to Beta'
        results=await asyncio.gather(prepare_ground_sources(p,goal,None),prepare_ground_sources(p,goal,None))
        assert len(calls)==1
        for out in results:
            assert out['search_state']=='published_schedule'
            assert out['published_schedule']['kind']=='gtfs_static' and out['published_schedule']['live'] is False
            assert out['published_schedule']['license']=='CC BY 4.0'
            assert all(out[k] is False for k in ('reserved','paid','verified_offers','schedule_verified'))
        other=await prepare_ground_sources(args(),'Find bus and train in Ankara to Istanbul',None)
        assert len(calls)==1 and 'published_schedule' not in other
        async def busted(source):calls.append(1);raise OSError()
        monkeypatch.setattr(g,'_CACHES',{'ccrta':g.ScheduleCache()});monkeypatch.setattr(g,'_fetch',busted)
        assert (await prepare_ground_sources(p,goal,None))['search_state']=='handoff_only'
        assert (await prepare_ground_sources(p,goal,None))['search_state']=='handoff_only'
        assert len(calls)==2
    asyncio.run(scenario())
