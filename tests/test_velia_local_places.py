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
