import asyncio
import pytest
from desktop.mission_schema import MissionError,validate_plan
from desktop.mission_delivery import planning_prompt
from desktop.shopping_missions import candidate_price,prepare_shopping,validate_shopping,wants_shopping
from desktop.web_search import SearchUnavailable

GOAL='Найди где купить Samsung S26 Ultra в Турции и сравни цены'
ARGS={'product':'Samsung S26 Ultra','market':'Турции','currency':None,'alternatives':False}
PLAN={'title':'Покупки','steps':[{'id':'s1','title':'Поиск','tool':'shopping.find','arguments':ARGS}]}

def test_price_only_explicit_unique_currency():
    assert candidate_price('Samsung S26 Ultra 1.250,99 EUR')=={'currency':'EUR','amount':'1250.99','evidence':'1.250,99 EUR'}
    for value in ['от 100 EUR','100 EUR и 120 EUR','100 $','120 EUR доставка','EUR 100 /mo','экономия 50 EUR']:
        assert candidate_price(value) is None

def test_plan_schema_and_privacy():
    assert validate_plan(PLAN,GOAL)==PLAN
    for bad in [{'product':'Samsung S26 Ultra iPhone'}, {'market':'USA'}, {'alternatives':True}, {'product':'email@domain.com'}]:
        with pytest.raises(MissionError):validate_shopping({**ARGS,**bad},GOAL)
    assert not wants_shopping('Найди где купить авиабилет в Турции')
    assert not wants_shopping('Найди магазины в Анталии')
    p=planning_prompt({'goal':GOAL,'time_zone':'Europe/Istanbul'})
    assert '"shopping.find"' in p and '"flight.prepare"' not in p

def test_bounded_source_results_and_unverified_state():
    class Search:
        available=True
        calls=[]
        async def search(self,query):
            self.calls.append(query)
            return {'retrieved_at':'2026-12-24T07:05:00+00:00','results':[
              {'title':'Samsung S26 Ultra 256GB','url':'https://example.com/a','snippet':'Samsung S26 Ultra 50 000 TRY'},
              {'title':'Another phone','url':'https://example.org/a','snippet':'30 000 TRY'},
              {'title':'Samsung S26 Ultra','url':'http://127.0.0.1/private','snippet':'100 TRY'},
              {'title':'bad','url':'javascript:alert(1)','snippet':'100 TRY'},
            ]}
    s=Search();r=asyncio.run(prepare_shopping(ARGS,GOAL,s))
    assert len(s.calls)==1
    assert len(r['results'])==2
    assert r['results'][0]['price_hint']['amount']=='50000'
    assert r['results'][1]['price_hint'] is None
    assert r['verified_offers'] is False and r['background_tracking'] is False and r['paid'] is False

def test_provider_failure_has_manual_handoff():
    class Failed:
        available=True
        async def search(self,query):raise SearchUnavailable()
    r=asyncio.run(prepare_shopping(ARGS,GOAL,Failed()))
    assert r['results']==[] and r['search_state']=='handoff_only'
    assert r['searched_at'] is None
