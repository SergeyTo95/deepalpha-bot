import json
import sqlite3
from services import velia_nutrition_local as local
from services import velia_nutrition_service as n

def test_local_index_and_fallback(tmp_path,monkeypatch):
    db=tmp_path/"foods.sqlite3"
    nutrients=[{"nutrientId":i,"unitName":u,"value":v} for i,u,v in
      [(1008,"KCAL",160),(1003,"G",2),(1004,"G",14.7),(1005,"G",8.5)]]
    with sqlite3.connect(db) as conn:
        local.create_schema(conn)
        for fdc,desc,dtype in [(1,"Avocados, raw, all commercial varieties","SR Legacy"),
                               (2,"Salad with avocado, raw","Survey (FNDDS)"),
                               (3,"Avocado, cooked","Survey (FNDDS)")]:
            conn.execute("INSERT INTO foods VALUES(?,?,?,?,?)",(fdc,desc,dtype,local.index_text(desc),json.dumps(nutrients)))
        conn.execute("INSERT INTO food_search(food_search) VALUES('rebuild')")
        conn.execute("INSERT INTO metadata VALUES('releases','[]')")
    monkeypatch.setenv("VELIA_USDA_LOCAL_DB",str(db))
    local._query.cache_clear()
    n._lookup.cache_clear()
    calls=[]
    monkeypatch.setattr(n,"_json_request",lambda *a,**kw:calls.append(kw) or {"foods":[]})
    result=n.lookup("avocado, raw")
    assert [x["fdc_id"] for x in result]==[1]
    assert result[0]["retrieval"]=="local_usda" and result[0]["per_100g"]["kcal"]==160
    assert not calls
    assert n.lookup("quail eggs")==[] and len(calls)==1
    assert local.snapshot_status()["records"]==3
    assert local.lookup("private name",n.extract_nutrients)==[]
    assert local.lookup("avocado OR *",n.extract_nutrients)==[]
    n._lookup.cache_clear()
    local._query.cache_clear()

def test_raw_and_prepared_not_interchangeable():
    assert local._rank("Avocado, cooked","Survey (FNDDS)",local.tokens("avocado raw")) is None
    assert local._rank("Salad with avocados, raw","Survey (FNDDS)",local.tokens("avocado raw")) is None

def test_local_open_catalog_terms_do_not_go_to_api(monkeypatch):
    monkeypatch.setattr(n,"lookup_local_only",lambda name:[{"fdc_id":42,"name":"Dragon fruit","per_100g":{"kcal":57},"retrieval":"local_usda"}] if name=="dragon fruit" else [])
    monkeypatch.setattr(n,"lookup",lambda name: (_ for _ in ()).throw(AssertionError("unlisted term sent to API")))
    monkeypatch.setattr(n,"lookup_public",lambda name: (_ for _ in ()).throw(AssertionError("unlisted term sent to API")))
    monkeypatch.setattr(n,"research",lambda *a:[])
    result=n.context_for_turn(1,"chat","msg","Что насчёт питахайи?",classify=lambda _: '["dragon fruit","private address"]')
    assert '"fdc_id": 42' in result and "private address" not in result
