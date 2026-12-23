import asyncio
from datetime import date
import pytest
from desktop.trip_missions import validate_trip,trip_budget,prepare_trip,validate_flexible,validate_guide,transfer_plan,stay_alignment,wants_trip
from desktop.mission_schema import MissionError,validate_plan
from desktop.mission_delivery import planning_prompt
from desktop.flight_whentofly import metro_routes

DAY=date(2026,12,23)
F={'origin':'AYT','destination':'Rome','departure':'2027-01-15','return_date':'2027-01-22','adults':2,'children':0,'cabin':'economy','direct_only':False,'baggage':'unknown','budget':1000,'currency':'USD'}
H={'city':'Rome','country_code':'IT','checkin':'2027-01-15','checkout':'2027-01-22','adults':2,'children_ages':[],'rooms':1,'budget':1000,'currency':'USD'}
P={'flight':F,'hotel':H,'budget':1000,'currency':'USD','local_budget':100,'flex_days':0,'nearby_airports':False,'guide':True}
GOAL='Организуй мне поездку в Рим'
def checked_flight(total='250',currency='USD'):
    return {'selection':{'status':'indicative','indicative':{'total':total,'currency':currency,'route':['AYT','FCO']}}}
def checked_hotel(total='500',currency='USD'):
    return {'status':'indicative','recommendation':{'name':'Hotel A','city':'Rome','total':total,'currency':currency,'coordinates':[41.9,12.5]}}
def test_trip_strict_one_round_trip_and_matching_guests():
    assert validate_trip(P,today=DAY,goal=GOAL)['hotel']['checkout']==F['return_date']
    for bad in ({**P,'hotel':{**H,'adults':3}},{**P,'hotel':{**H,'city':'Berlin'}},{**P,'flight':{**F,'return_date':None}},{**P,'hotel':{**H,'checkin':'2027-01-14'}},{**P,'flight':{**F,'budget':500}},{**P,'flex_days':2},{**P,'nearby_airports':True}):
        with pytest.raises(MissionError):validate_trip(bad,today=DAY,goal=GOAL)
    assert validate_trip({**P,'flex_days':2,'nearby_airports':True},goal=GOAL+' гибкие даты и соседние аэропорты')['flex_days']==2
    assert validate_trip({**P,'flight':{**F,'destination':'FCO'}})['hotel']['city']=='Rome'
    assert wants_trip('Организуй мне неделю в Риме на 1000 €')
    assert not wants_trip('Подбери отель для поездки в Рим')
def test_only_one_trip_tool_in_prompt_and_plan():
    plan={'title':'Путешествие','steps':[{'id':'s1','title':'Поездка','tool':'trip.prepare','arguments':P}]}
    assert validate_plan(plan,GOAL)
    with pytest.raises(MissionError):validate_plan(plan,'Напиши письмо')
    with pytest.raises(MissionError):validate_plan({**plan,'steps':plan['steps']+[{'id':'s2','title':'Черновик','tool':'text.draft','arguments':{'instruction':'x'}}]},GOAL)
    assert 'trip.prepare' in planning_prompt({'goal':GOAL,'time_zone':'UTC'})
    assert 'trip.prepare' not in planning_prompt({'goal':'Подготовь текст','time_zone':'UTC'})
def test_budget_only_comparable_totals_and_local_costs():
    b=trip_budget(checked_flight(),checked_hotel(),1000,'USD',100)
    assert (b['total'],b['remaining'],b['status'])==('850','150','estimate')
    assert b['verified_total'] is False
    assert trip_budget(checked_flight(),checked_hotel(),1000,'USD',None)['status']=='subtotal'
    assert trip_budget(checked_flight(),checked_hotel(currency='EUR'),1000,'USD',100)['total'] is None
    assert trip_budget(checked_flight(),{'status':'catalogue','unpriced':[{}]},1000,'USD',100)['total'] is None
    assert trip_budget(checked_flight(),checked_hotel('1000'),1000,'USD',100)['over_budget'] is True
def test_transfer_is_exact_map_handoff_no_cost_and_alignment():
    t=transfer_plan(checked_flight(),checked_hotel())
    assert t['status']=='handoff' and t['price'] is None and len(t['routes'])==2
    assert t['routes'][0]['url'].startswith('https://www.google.com/maps/dir/?api=1')
    assert transfer_plan(checked_flight(),{'recommendation':None})['routes']==[]
    assert stay_alignment(checked_flight(),H)=='unverified'
    data={'selection':{'status':'recommendation','recommendation':{'segments':[[{'arrival':'2027-01-16T10:00'}],[{'departure':'2027-01-22T12:00'}]]}}}
    assert stay_alignment(data,H)=='mismatch'
def test_metro_same_city_only():
    pairs=metro_routes(F)
    assert set(pairs)=={('AYT','CIA'),('AYT','FCO')}
    assert metro_routes({**F,'destination':'London'})==[] # duplicated cities or missing exact matches must not guess
def test_trip_runs_one_base_per_provider_no_flex_when_not_requested():
    calls=[]
    async def ff(*a,**kw):
        calls.append(('flight',kw['free_only']));return checked_flight()
    async def hh(*a,**kw):
        calls.append(('hotel',));return checked_hotel()
    async def gg(*a,**kw):
        calls.append(('guide',kw['hotel']['name']));return {'status':'ready','places':[]}
    async def flex(*a,**kw):raise AssertionError('unexpected flex call')
    r=asyncio.run(prepare_trip(P,'UTC',today=DAY,flight_fn=ff,hotel_fn=hh,guide_fn=gg,flex_fn=flex))
    assert r['budget']['total']=='850'
    assert r['reserved'] is False and r['paid'] is False and r['separate_bookings'] is True
    assert calls==[('flight',True),('hotel',),('guide','Hotel A')]
def test_flexible_goal_and_guide_validation():
    with pytest.raises(MissionError):validate_flexible({'flight':F,'flex_days':2,'nearby_airports':False},goal='Сравни рейсы')
    assert validate_flexible({'flight':F,'flex_days':2,'nearby_airports':False},goal='Сравни рейсы с гибкими датами')['flex_days']==2
    assert validate_guide({k:H[k] for k in ('city','country_code','checkin','checkout')})['city']=='Rome'

def test_purpose_respects_business_and_leisure_without_extra_search():
    a={**P,'purpose':'leisure','guide':True,'language':'ru'}
    assert validate_trip(a,goal='Организуй поездку в Рим по работе')['guide'] is False
    assert validate_trip(a,goal='Организуй поездку в Рим по работе')['purpose']=='business'
    assert validate_trip({**a,'purpose':'business','guide':False},goal='Организуй поездку в Рим на отдых')['guide'] is True
    assert validate_trip(a,goal='Организуй командировку в Рим, вечером хочу посмотреть город')['purpose']=='mixed'
    assert validate_trip(a,goal='Организуй отпуск в Риме без экскурсий')['guide'] is False
    assert validate_trip({**a,'purpose':'unknown','guide':False},goal='Организуй поездку в Рим')['guide'] is False
    assert validate_trip(a,goal='Организуй отдых в Риме, не для работы')['purpose']=='leisure'

def test_business_trip_skips_guide_provider_entirely():
    calls=[]
    async def ff(*a,**kw):return checked_flight()
    async def hh(*a,**kw):return checked_hotel()
    async def gg(*a,**kw):calls.append('guide');return {'status':'ready'}
    r=asyncio.run(prepare_trip({**P,'guide':True,'purpose':'leisure'},'UTC',today=DAY,goal='Организуй поездку в Рим по работе',flight_fn=ff,hotel_fn=hh,guide_fn=gg))
    assert r['guide'] is None and calls==[] and r['parameters']['purpose']=='business'
