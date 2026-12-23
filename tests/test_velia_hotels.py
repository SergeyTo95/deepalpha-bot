import asyncio
from datetime import date,datetime,timezone
import pytest
from desktop.hotel_missions import validate_hotel,query,normalize,select,prepare_hotel,letsfg_rows,letsfg_search
from desktop.mission_schema import MissionError,validate_plan
from desktop.mission_delivery import planning_prompt
from desktop.flight_queue import FlightQueue
from desktop.letsfg_connection import token_data,TRAVEL_SCOPE,Store

NOW=datetime(2026,12,23,13,0,tzinfo=timezone.utc)
A={'city':'Berlin','country_code':'DE','checkin':'2027-01-15','checkout':'2027-01-17','adults':2,'budget':300,'currency':'USD'}
P=validate_hotel(A,NOW.date())
Q=query(P)
def hotel(name='Hotel A',total=199,**kw):
    return {'name':name,'city':'Berlin','country':'DE','rating':8.9,'stars':4,'total_price':total,'currency':'USD',
            'price_fetched_at':NOW.isoformat(),'price_source':'provider','url':'https://staylist.world/hotels/test?checkin=2027-01-15&checkout=2027-01-17&adults=2',**kw}
def response(rows,**kwargs):
    return {'demo':False,'stay':{'checkin':A['checkin'],'checkout':A['checkout'],'adults':2,'children_ages':[],'rooms':1},'hotels':rows,**kwargs}
def test_hotel_validate():
    assert P['nights']==2
    for patch in ({'adults':True},{'checkin':'2027-01-18'},{'city':'a@example.com'},{'rooms':0},{'children_ages':[18]},{'currency':'usd'}):
        with pytest.raises(MissionError):validate_hotel({**A,**patch},NOW.date())
    plan={'title':'Отели','steps':[{'id':'s1','title':'Найти отели','tool':'hotel.prepare','arguments':A}]}
    assert validate_plan(plan,'Найди отели')
    with pytest.raises(MissionError):validate_plan(plan,'Подготовь текст')
    assert 'hotel.prepare' in planning_prompt({'goal':'Подбери отели','time_zone':'UTC'})
    assert 'hotel.prepare' not in planning_prompt({'goal':'План урока','time_zone':'UTC'})
def test_staylist_no_fake_price_and_budget():
    raw=response([hotel('expensive',400),hotel('cheap',150),hotel('catalogue',None,sample_estimate={'nightly_usd':5}),hotel('outside',50,price_fetched_at='2026-12-21T13:00:00+00:00'),hotel('other',5,country='FR'),hotel('evil',2,url='https://staylist.world.evil.test/hotels/test')])
    data=normalize(raw,Q,NOW)
    good,unpriced=select(data,P)
    assert [r['name'] for r in good]==['cheap']
    assert [r['name'] for r in unpriced]==['catalogue','outside']
    assert normalize({**raw,'demo':True},Q,NOW)['status']=='provider_unavailable'
    assert normalize({**raw,'stay':{}},Q,NOW)['status']=='provider_unavailable'
    assert not select(data,{**P,'free_cancel':True})[0]
def test_queue_durable_daily_and_minute(tmp_path):
    q=FlightQueue(sqlite_path=str(tmp_path/'hotels.db'),provider='staylist',clock=lambda:100000)
    q._initialize()
    import sqlite3
    with sqlite3.connect(q.sqlite_path) as c:c.executemany('INSERT INTO velia_staylist_quota VALUES (?)',[(99999,)]*28)
    assert q.take('new')[0]=='quota'
    with sqlite3.connect(q.sqlite_path) as c:
        c.execute('DELETE FROM velia_staylist_quota');c.executemany('INSERT INTO velia_staylist_quota VALUES (?)',[(99900,)]*390)
    assert q.take('new')[0]=='quota'
def test_hotel_execution():
    class Queue:
        async def search(self,q,fetch):return normalize(response([hotel('budget',180)]),q,NOW)
    r=asyncio.run(prepare_hotel(A,'UTC',queue=Queue(),today=NOW.date()))
    assert r['recommendation']['name']=='budget'
    assert r['reserved'] is False and r['paid'] is False and r['verified_offers'] is False
    assert asyncio.run(prepare_hotel({**A,'rooms':2},'UTC',queue=Queue(),today=NOW.date()))['status']=='multiple_rooms'
def test_letsfg_scope_and_quote_strict(tmp_path):
    base={'access_token':'lfg_at_fixturetoken','token_type':'Bearer','expires_in':3600}
    assert token_data({**base,'scope':TRAVEL_SCOPE},'lfg_client_fixture',TRAVEL_SCOPE)['scope']==TRAVEL_SCOPE
    with pytest.raises(ValueError):token_data({**base,'scope':TRAVEL_SCOPE+' hotels:book'},'lfg_client_fixture',TRAVEL_SCOPE)
    r={'hotels':[{'name':'Hotel','city':'Berlin','country_code':'DE','stars':4,'rating':8,'booking_url':'https://letsfg.co/hotels/test','offers':[{'price':200,'currency':'USD','refundable':True,'free_cancellation_until':'2027-01-12T12:00:00+00:00','booking_handle':{'checkin':P['checkin'],'checkout':P['checkout'],'adults':2,'child_ages':[]}}]}]}
    rows=letsfg_rows(r,P,NOW)
    assert rows[0]['total']=='200' and rows[0]['free_cancel'] is True and 'booking_handle' not in rows[0]
    assert not letsfg_rows(r,{**P,'adults':3},NOW)

def test_letsfg_search_once_and_uses_personal_scope():
    class Bridge:
        def __init__(self):self.calls=[]
        async def access(self,user,owner,scope):
            assert user=='owner' and scope=='hotels:search';return 'access'
        async def call(self,token,name,args):
            self.calls.append(name)
            assert token=='access' and name=='search_hotels'
            assert args['location']=='Berlin, DE' and args['checkin']==P['checkin']
            return {'status':'completed','search_id':'search_fixture','hotels':[{'name':'Hotel A','city':'Berlin','country_code':'DE','offers':[{'price':200,'currency':'USD','booking_handle':{'checkin':P['checkin'],'checkout':P['checkout'],'adults':2}}]}]}
    bridge=Bridge()
    r=asyncio.run(letsfg_search(bridge,'owner',P,True))
    assert r['recommendation']['total']=='200' and bridge.calls==['search_hotels']

def test_property_photo_coordinates_are_public_and_bounded():
    from desktop.hotel_missions import coordinates
    assert coordinates({'lat':52.51,'lng':13.375})==[52.51,13.375]
    assert coordinates({'latitude':52.51,'longitude':13.375})==[52.51,13.375]
    for bad in ({'lat':'52','lng':13},{'lat':91,'lng':13},{'lat':True,'lng':13},{'lat':0,'lng':0},{'lat':float('nan'),'lng':13}):
        assert coordinates(bad) is None
