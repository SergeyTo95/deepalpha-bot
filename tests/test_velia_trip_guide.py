import asyncio
import json
import re
from urllib.parse import parse_qs, urlsplit

import pytest
from desktop.mission_schema import MissionError
from desktop.trip_guide import GuideStore, _distance_km, _lookup, _normalize, build_city_guide, guide_query, city_guide_query

PARAMS = {'city': 'Berlin', 'country_code': 'DE', 'checkin': '2027-01-15', 'checkout': '2027-01-19'}
HOTEL = {'name': 'Example hotel', 'city': 'Berlin', 'coordinates': [52.5103,13.3753]}


def raw_row(qid, label, lat, lon, category='attraction'):
    return {'place': {'value': f'http://www.wikidata.org/entity/{qid}'}, 'placeLabel': {'value': label},
            'location': {'value': f'POINT({lon} {lat})'}, 'category': {'value': category}}


def mock_response(rows):
    return {'results': {'bindings': rows}}


def test_guide_plans_valid_places_and_fixed_route_handoff():
    calls = []
    async def lookup(center, country):
        calls.append((center,country))
        return mock_response([
            raw_row('Q100','Example monument',52.515,13.38),
            raw_row('Q200','Example museum',52.52,13.39,'museum'),
            raw_row('Q300','Example restaurant',52.521,13.391,'restaurant'),
            raw_row('Q400','Second museum',52.525,13.36,'museum'),
            raw_row('Q200','Example museum',52.52,13.39,'attraction'),
            raw_row('Q500','Outside radius',53,13.39),
            raw_row('Q600','https://evil.test',52.51,13.39),
            raw_row('Q7','Q7',52.51,13.39),
            raw_row('Q800','Invalid category',52.51,13.39,'hotel'),
        ])
    result = asyncio.run(build_city_guide(PARAMS,hotel=HOTEL,search=lookup))
    assert result['status'] == 'ready'
    assert calls == [((52.51,13.38),'DE')]
    assert result['source'] == 'Wikidata' and result['attribution'].endswith('(CC0)')
    assert not result['opening_hours_verified'] and not result['availability_verified']
    assert result['distance_kind'] == 'straight_line'
    assert len(result['places']) == 4
    assert {p['category'] for p in result['places']} == {'attraction','museum','restaurant'}
    assert all(p['distance_kind']=='straight_line' and p['source_url'].startswith('https://www.wikidata.org/wiki/Q') for p in result['places'])
    assert all(p['distance_from_hotel_km'] == round(_distance_km(HOTEL['coordinates'],(p['lat'],p['lon'])),2) for p in result['places'])
    assert result['days'][0]['date']=='2027-01-16'
    seen = set()
    for day in result['days']:
        assert day['suggested'] is True
        assert all(i not in seen for i in day['place_indices'])
        seen.update(day['place_indices'])
        assert len(day['place_indices'])<=3
        url=urlsplit(day['route_url']); args=parse_qs(url.query)
        assert url.hostname=='www.google.com' and url.path=='/maps/dir/'
        assert args['api']==['1'] and args['origin']==['52.510300,13.375300']
        assert re.fullmatch(r'[-\d.,]+',args['destination'][0])
        assert '2027-' not in day['route_url']
    json.dumps(result,allow_nan=False)


def test_handoff_without_verified_city_never_invents_coordinates():
    calls=[]
    async def city_lookup(anchor,country):
        calls.append((anchor,country))
        return mock_response([])
    for hotel in (None, {'name':'bad','city':'Vienna','coordinates':[52.51,13.37]},
                  {'name':'bad','city':'Berlin','coordinates':[float('nan'),13.37]},
                  {'name':'bad','city':'Berlin','coordinates':[True,13.37]}):
        result=asyncio.run(build_city_guide(PARAMS,hotel=hotel,search=city_lookup))
        assert result['status']=='handoff' and result['places']==result['days']==[]
        assert result['source'] is None and result['distance_kind'] is None
        assert len(result['handoff'])==3
        for h in result['handoff']:
            u=urlsplit(h['url'])
            assert u.hostname=='www.google.com' and u.path=='/maps/search/'
            assert 'Berlin, DE' in parse_qs(u.query)['query'][0] and '2027-' not in h['url']
    assert calls==[('Berlin','DE')]*4


def test_public_query_is_fixed_and_does_not_send_private_travel_data():
    query=guide_query((52.51,13.38),'DE')
    assert 'Point(13.38 52.51)' in query
    assert 'geof:distance(?center, ?location)' in query and 'xsd:decimal("5")' in query and 'LIMIT 80' in query
    assert 'Q11707' in query and 'Q570116' in query and 'Q33506' in query
    for value in ('DE" }', 'DE\n', '', None):
        with pytest.raises(ValueError):
            guide_query((52.51,13.38),value)
    with pytest.raises(MissionError):
        asyncio.run(build_city_guide(dict(PARAMS,city='Berlin<script>')))


def test_bad_or_unavailable_provider_response_gives_handoff():
    async def bad(*a):
        raise TimeoutError()
    result=asyncio.run(build_city_guide(PARAMS,hotel=HOTEL,search=bad))
    assert result['status']=='handoff'
    assert _normalize({'results':None},(52.51,13.38))==[]
    assert result['opening_hours_verified'] is False


def test_durable_rate_gate_and_cache(tmp_path):
    path=str(tmp_path/'guide.sqlite3')
    a=GuideStore(sqlite_path=path)
    b=GuideStore(sqlite_path=path)
    state,lease=a.take('same')
    assert state=='run'
    assert b.take('different')==('busy',None)
    rows=[{'id':'Q1','name':'Example','category':'museum','lat':52.51,'lon':13.38}]
    assert a.finish('same',lease,rows)
    assert b.take('same')==('cached',rows)
    assert b.take('different')==('busy',None)


def test_lookup_does_not_call_provider_if_database_missing(monkeypatch):
    monkeypatch.delenv('VELIA_WEB_GUEST_DATABASE_URL',raising=False)
    import desktop.trip_guide as module
    async def fail(*a):
        pytest.fail('remote fetch would exceed shared limits')
    monkeypatch.setattr(module,'_public_fetch',fail)
    assert asyncio.run(_lookup((52.51,13.38),'DE'))==[]


def test_city_center_guide_does_not_mislabel_hotel_distance():
    def anchor(row, cityid='Q64', location='Point(13.405 52.52)'):
        return {**row,'city':{'value':'http://www.wikidata.org/entity/'+cityid},
                'center':{'value':location},'matchedLabel':{'value':'Berlin'}}
    called=[]
    async def city_lookup(city,country):
        called.append((city,country))
        return mock_response([
            anchor(raw_row('Q10','Example museum',52.521,13.406,'museum')),
            anchor(raw_row('Q11','Example restaurant',52.522,13.406,'restaurant'))])
    r=asyncio.run(build_city_guide(PARAMS,search=city_lookup))
    assert r['status']=='ready' and r['anchor_kind']=='city_center'
    assert r['hotel_coordinates'] is None and r['city_coordinates']==[52.52,13.405]
    assert r['city_source_url']=='https://www.wikidata.org/wiki/Q64'
    assert 'representative' in r['anchor_note']
    assert all(p['distance_from_hotel_km'] is None and p['distance_from_city_center_km']>0 for p in r['places'])
    assert called==[('Berlin','DE')]
    async def ambiguous(*_):
        return mock_response([anchor(raw_row('Q10','A museum',52.521,13.406,'museum')),
                              anchor(raw_row('Q11','A restaurant',52.522,13.406,'restaurant'),'Q100')])
    assert asyncio.run(build_city_guide(PARAMS,search=ambiguous))['status']=='handoff'
    s=city_guide_query('Berlin','DE')
    assert '"Berlin"@en' in s and 'wdt:P297 "DE"' in s
    assert 'COUNT(DISTINCT ?candidate) = 1' in s and 'COUNT(DISTINCT ?point) = 1' in s
    assert 'geof:distance(?center, ?location)' in s and 'LIMIT 80' in s
    with pytest.raises(ValueError):
        city_guide_query('Berlin"}','DE')

def test_guide_public_short_description_in_user_language():
    row=raw_row('Q100','Example monument',52.515,13.38)
    row['description']={'value':'исторический памятник','xml:lang':'ru'}
    row['descriptionEn']={'value':'historic monument','xml:lang':'en'}
    async def fetch(*args):return mock_response([row])
    r=asyncio.run(build_city_guide({**PARAMS,'language':'ru'},hotel=HOTEL,search=fetch))
    assert r['places'][0]['description']=='исторический памятник'
    assert r['places'][0]['description_lang']=='ru'
    assert 'lang(?description) = "ru"' in city_guide_query('Berlin','DE','ru')

def test_guide_localized_article_is_verified_to_requested_language():
    from desktop.trip_guide import article_link
    row=raw_row('Q100','Example monument',52.515,13.38)
    row['localLabel']={'value':'Памятник','xml:lang':'ru'}
    row['description']={'value':'исторический памятник','xml:lang':'ru'}
    row['article']={'value':'https://ru.wikipedia.org/wiki/Памятник'}
    async def fetch(*args):return mock_response([row])
    r=asyncio.run(build_city_guide({**PARAMS,'language':'ru'},hotel=HOTEL,search=fetch))
    assert r['places'][0]['name']=='Памятник'
    assert r['places'][0]['article_url']=='https://ru.wikipedia.org/wiki/Памятник'
    assert article_link('https://en.wikipedia.org/wiki/Example','ru') is None
    assert article_link('https://ru.wikipedia.org.evil.test/wiki/Example','ru') is None
    row['descriptionEn']={'value':'former museum in Berlin','xml:lang':'en'}
    assert _normalize(mock_response([row]),(52.51,13.38),'ru')==[]
