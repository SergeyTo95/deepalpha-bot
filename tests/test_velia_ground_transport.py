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
