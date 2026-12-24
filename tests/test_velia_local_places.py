import asyncio
import json
from urllib.parse import urlsplit,parse_qs
import pytest
from desktop.local_places import validate_places,query,normalize,prepare_places,wants_places
from desktop.mission_schema import validate_plan,MissionError
from desktop.mission_delivery import planning_prompt

BASE={'city':'Rome','country_code':'IT','categories':['restaurant','mall','supermarket'],'language':'ru'}
def binding(k):return {'value':k}
def row(qid,cat,name,wkt='Point(12.49 41.90)',city='Rome'):
    return {k:binding(v) for k,v in {'place':'http://www.wikidata.org/entity/'+qid,'placeLabel':name,
      'location':wkt,'category':cat,'city':'http://www.wikidata.org/entity/Q220',
      'matchedLabel':city,'center':'Point(12.48 41.89)'}.items()}

def test_query_is_bounded_and_typed():
    p={**BASE,'public_area':'Colosseum','keyword':'Italian'}
    s=query(p)
    assert 'Q11707' in s and 'Q11315' in s and 'Q180846' in s
    assert 'Colosseum' not in s and 'Italian' not in s and 'LIMIT 80' in s
    for changes in ({'city':'Rome" }'}, {'country_code':'IT;'}, {'categories':['unknown']},{'email':'x@y.z'}, {'public_area':'123 Main Street'}):
        with pytest.raises(MissionError):validate_places({**BASE,**changes})

def test_normalize_dedup_and_city_exact():
    raw={'results':{'bindings':[row('Q1','restaurant','Fixture restaurant'),row('Q1','restaurant','Fixture restaurant'),row('Q2','mall','Fixture mall'),row('Q3','shop','Excluded category'),row('Q4','supermarket','Far away','Point(14 42)')]}}
    result=normalize(raw,BASE)
    assert [r['id'] for r in result]==['Q1','Q2'] and result[0]['distance_km']>0
    assert result[0]['source_url']=='https://www.wikidata.org/wiki/Q1'
    bad=row('Q5','restaurant','Other',city='Paris');raw['results']['bindings'].append(bad)
    assert normalize(raw,BASE)==[]

def test_keyword_and_area_handoff_no_fake_data():
    calls=[]
    async def lookup(p):
        calls.append(p)
        return [{'name':'Italian fixture','category':'restaurant','description':'Italian cuisine'},{'name':'Test mall','category':'mall'}]
    result=asyncio.run(prepare_places({**BASE,'keyword':'Italian'},lookup=lookup))
    assert len(result['places'])==1 and result['opening_hours_verified'] is False and result['reserved'] is False
    assert parse_qs(urlsplit(result['handoff'][0]['url']).query)['query']==['Italian рестораны Rome IT']
    result=asyncio.run(prepare_places({**BASE,'public_area':'Colosseum'},lookup=lookup))
    assert len(calls)==1 and result['places']==[] and 'Colosseum' in parse_qs(urlsplit(result['handoff'][0]['url']).query)['query'][0]

def test_mission_planner_routing_and_validation():
    goal='Найди рестораны и магазины в Риме'
    assert wants_places(goal) and wants_places('Find nearby restaurants in Rome')
    assert not wants_places('Создай интернет-магазин') and not wants_places('Рассчитай рынок')
    plan={'title':'Места','steps':[{'id':'s1','title':'Поиск','tool':'local.places','arguments':BASE}]}
    assert validate_plan(plan,goal)==plan
    with pytest.raises(MissionError):validate_plan(plan,'Напиши письмо')
    prompt=planning_prompt({'goal':goal,'time_zone':'UTC'})
    tools=json.loads(prompt[prompt.index('{"goal":'):])['tools']
    assert set(tools)=={'local.places'}
    normal=planning_prompt({'goal':'Напиши письмо','time_zone':'UTC'})
    assert 'local.places' not in json.loads(normal[normal.index('{"goal":'):])['tools']


def test_osm_source_and_bounded_rolling_quota(tmp_path,monkeypatch):
    from desktop import local_places as p
    from desktop.trip_guide import GuideStore
    store=GuideStore(sqlite_path=str(tmp_path/'store.db'))
    monkeypatch.setattr(p,'OSM_DAY_CAP',2)
    assert p.reserve_osm(store) and p.reserve_osm(store)
    assert not p.reserve_osm(store)
    center=(41.89,12.48)
    query=p.osm_query(center,['restaurant','shop'])
    assert '[timeout:8]' in query and 'around:2500' in query and query.count('out center 20')==2
    raw={'elements':[{'type':'node','id':42,'lat':41.89,'lon':12.481,'tags':{'name':'Fixture shop','shop':'clothes'}},
        {'type':'way','id':43,'center':{'lat':41.89,'lon':12.482},'tags':{'name':'Fixture restaurant','amenity':'restaurant'}},
        {'type':'node','id':44,'lat':42,'lon':13,'tags':{'name':'Far shop','shop':'clothes'}}]}
    args={**BASE,'categories':['restaurant','shop']}
    rows=p.osm_normalize(raw,center,args)
    assert [x['category'] for x in rows]==['restaurant','shop']
    assert rows[1]['source_url']=='https://www.openstreetmap.org/node/42'
    async def lookup(a):return {'places':rows,'source':'OpenStreetMap (ODbL)'}
    result=asyncio.run(prepare_places(args,lookup=lookup))
    assert result['source']=='OpenStreetMap (ODbL)' and not result['ratings_verified']
    p.cool_osm(store,3600)
    assert not p.reserve_osm(store)


def test_services_share_city_gate_and_exact_map_tags():
    from desktop.local_places import osm_query, osm_normalize, city_anchor
    args={**BASE,'categories':['plumber','cleaning','clinic','electronics_repair']}
    sql=query(args)
    # Exact city/country resolution only for service categories with no
    # documented WDQS class; no fabricated class or broad SPARQL scan.
    assert 'COUNT(DISTINCT ?candidate) = 1' in sql and 'VALUES (?class ?category)' not in sql
    assert 'P297 "IT"' in sql and 'LIMIT 80' in sql
    raw={'results':{'bindings':[{'matchedLabel':binding('Rome'),'center':binding('Point(12.48 41.89)'),'city':binding('http://www.wikidata.org/entity/Q220')}]}}
    assert city_anchor(raw,'Rome')==(41.89,12.48)
    s=osm_query((41.89,12.48),args['categories'])
    assert all(x in s for x in ('["craft"="plumber"]','["craft"="cleaning"]','["amenity"="clinic"]','["craft"="electronics_repair"]'))
    assert s.count('out center 20')==4 and '[timeout:8]' in s
    fixtures=[('craft','plumber'),('craft','cleaning'),('amenity','clinic'),('craft','electronics_repair'),
              ('shop','electronics'),('amenity','hospital'),('craft','carpenter')]
    raw={'elements':[{'type':'node','id':i+1,'lat':41.89,'lon':12.48,
                       'tags':{'name':f'Fixture {i}',k:v}} for i,(k,v) in enumerate(fixtures)]}
    raw['elements'].append({'type':'node','id':20,'lat':41.89,'lon':12.48,'tags':{'name':'Former','craft':'cleaning','disused:craft':'cleaning'}})
    rows=osm_normalize(raw,(41.89,12.48),args)
    assert [r['category'] for r in rows]==args['categories']
    async def lookup(p):return {'places':rows,'source':'OpenStreetMap (ODbL)'}
    got=asyncio.run(prepare_places(args,lookup=lookup))
    assert got['source']=='OpenStreetMap (ODbL)' and len(got['places'])==4
    assert all(got[k] is False for k in ('verified_offers','reserved','paid','opening_hours_verified','ratings_verified','inventory_verified'))
    assert 'сантехники' in parse_qs(urlsplit(got['handoff'][0]['url']).query)['query'][0]
    # A specific brand or public landmark may appear only in a click handoff,
    # never in the provider's query.
    with_area={**args,'public_area':'Colosseum','keyword':'Samsung'}
    async def bad_lookup(p):raise AssertionError('private/location refinement must stay handoff only')
    got=asyncio.run(prepare_places(with_area,lookup=bad_lookup))
    assert got['status']=='handoff' and not got['places']
    assert 'Colosseum' in parse_qs(urlsplit(got['handoff'][0]['url']).query)['query'][0]
    assert 'Samsung' not in query(with_area) and 'Colosseum' not in query(with_area)
    with pytest.raises(MissionError):validate_places({**args,'categories':['plumber','electrician','cleaning','clinic','dentist','vet','carpenter']})
    with pytest.raises(MissionError):validate_places({**args,'public_area':'123 Main Street'})


def test_services_agent_natural_language():
    args={**BASE,'categories':['electronics_repair']}
    for goal in ('Найди сервисный центр Samsung в Риме','Найди клининговую компанию в Риме','Подбери клинику в Риме','Find a plumber in Rome','Tamir servisi bul Antalya'):
        assert wants_places(goal)
        prompt=planning_prompt({'goal':goal,'time_zone':'UTC'})
        spec=json.loads(prompt[prompt.index('{"goal":'):])['tools']
        assert set(spec)=={'local.places'} and 'electronics_repair' in spec['local.places']['categories']
        assert 'без личных сведений' in prompt
    assert not wants_places('Создай бизнес по ремонту')
    assert not wants_places('Как отремонтировать холодильник')
    plan={'title':'Сервис','steps':[{'id':'s1','title':'Поиск','tool':'local.places','arguments':args}]}
    assert validate_plan(plan,'Найди сервисный центр в Риме')==plan


def test_weekly_hours_simple_without_current_open_claim():
    from desktop.local_places import parse_weekly_hours
    assert parse_weekly_hours('24/7')=={'kind':'always_listed'}
    hours=parse_weekly_hours('Mo-Fr 09:00-12:00,13:00-17:30; Sa 10:00-13:00; Su off')
    assert hours=={'kind':'weekly_listed','rules':[
        {'days':[0,1,2,3,4],'periods':[{'start':'09:00','end':'12:00','next_day':False},
                                       {'start':'13:00','end':'17:30','next_day':False}]},
        {'days':[5],'periods':[{'start':'10:00','end':'13:00','next_day':False}]},
        {'days':[6],'periods':[]}]}
    assert parse_weekly_hours('Fr-Mo 22:00-02:00')['rules'][0]=={
        'days':[4,5,6,0],'periods':[{'start':'22:00','end':'02:00','next_day':True}]}
    assert parse_weekly_hours('Mo,We 00:00-24:00')['rules'][0]['days']==[0,2]
    # Complex overrides or ambiguity must remain unsupported, not silently
    # displayed as a simpler schedule. No timezone-specific guessing.
    for src in ('Mo-Fr 09:00-17:00; PH off','SH Mo-Fr 09:00-17:00',
                'Mo-Fr 09:00-17:00; We 10:00-13:00','Fr 22:00-02:00; Sa off',
                'Mo-Fr 09:00-19:00,13:00-15:00','Mo 00:00-00:00',
                '24/7; Dec off','Mo sunrise-sunset','Mo 24:01-25:00',
                'Mo 09:00-17:00 || "by appointment"','Mo,Mo 09:00-17:00',
                'Mo 09:00-17:00<script>','Mo 09:00-17:00;','x'*181):
        assert parse_weekly_hours(src) is None,src


def test_public_business_phone_normalization_safe_international_only():
    from desktop.local_places import public_phone
    assert public_phone({'phone':'+39 06 1234 5678'})=='+390612345678'
    assert public_phone({'phone':'+90-242-123-4567','contact:phone':'+90 2421234567'})=='+902421234567'
    for tags in ({'phone':'0242 1234567'},{'phone':'0039 06 12345678'},
                 {'phone':'+44 (0)20 12345678'},{'phone':'+44 20 12345678; +44 20 87654321'},
                 {'phone':'+1 212 555 0100 ext 99'},{'phone':'+44 20 12345678','contact:phone':'+44 20 87654321'},
                 {'phone':'+112'},{'emergency:phone':'+12025550123'},{'mobile':'+12025550123'},
                 {'phone':'+12025550123?foo=1'},{'phone':'+12025550123456789'},
                 {'phone':'+١٢٣٤٥٦٧٨٩'},{'phone':'javascript:alert(1)'}):
        assert public_phone(tags) is None,tags


def test_osm_hours_contact_and_exact_dedup_do_not_merge_branches():
    from desktop.local_places import osm_normalize
    args={**BASE,'categories':['clinic']}
    center=(41.89,12.48)
    common={'name':'Fixture clinic','amenity':'clinic','wikidata':'Q42'}
    a={'type':'node','id':1,'lat':41.89,'lon':12.48,'tags':common}
    b={'type':'way','id':2,'center':{'lat':41.89001,'lon':12.48},
       'tags':{**common,'contact:phone':'+39 06 12345678','opening_hours':'Mo-Fr 09:00-17:00'}}
    # A nearby other branch with same brand identity but without specific
    # entity identity is not deduplicated just on proximity and name.
    c={'type':'node','id':3,'lat':41.89002,'lon':12.48,
       'tags':{'name':'Fixture clinic','amenity':'clinic','brand:wikidata':'Q42','opening_hours':'PH off'}}
    # A conflict is not merged even if the identity matches.
    d={'type':'relation','id':4,'center':{'lat':41.89003,'lon':12.48},
       'tags':{**common,'contact:phone':'+39 06 87654321','opening_hours':'24/7'}}
    rows=osm_normalize({'elements':[a,b,c,d,b]},center,args)
    assert {x['id'] for x in rows}=={'osm-way-2','osm-node-3','osm-relation-4'}
    byid={x['id']:x for x in rows}
    assert byid['osm-way-2']['phone']=='+390612345678'
    assert byid['osm-way-2']['listed_hours']['kind']=='weekly_listed'
    assert byid['osm-node-3']['listed_hours']=={'kind':'unsupported'}
    assert 'phone' not in byid['osm-node-3']
    assert byid['osm-relation-4']['listed_hours']=={'kind':'always_listed'}
    assert all('_address' not in x and '_wikidata' not in x for x in rows)
    async def lookup(p):return {'places':rows,'source':'OpenStreetMap (ODbL)'}
    result=asyncio.run(prepare_places(args,lookup=lookup))
    assert result['opening_hours_verified'] is False
    assert result['ratings_verified'] is False and result['reserved'] is False
