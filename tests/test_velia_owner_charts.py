from decimal import Decimal
from datetime import date
from unittest.mock import MagicMock
from services import velia_owner_charts as c

def test_validated_periods():
    assert c.period("7")==7 and c.period("90")==90
    assert c.period("1000")==30 and c.period("7; DROP TABLE users")==30

def test_gaps_and_zeroes_are_distinct():
    d={"dates":["2026-12-20","2026-12-21","2026-12-22"],"accounts":None,
       "chat":[("2026-12-21",2,2,0,Decimal(120),None,0),
               ("2026-12-22",2,1,1,Decimal(200),Decimal("0.03"),1)],
       "payments":[]}
    s=c.series(d)
    assert s["accounts"]==[None,None,None]
    assert s["requests"]==[0,2,2]
    assert s["latency"]==[None,120,200]
    assert s["cost"]==[0,None,Decimal("0.03")]
    assert s["coverage"]==[0,0,1]
    assert s["amount"]==[0,0,0]

def test_chart_escapes_labels_and_reports_missing():
    html=c.chart("<img src=x>",["2026-12-20","2026-12-21"],[None,1])
    assert "&lt;img" in html and "<img src=x>" not in html
    assert "нет данных" in html and "<svg" in html
    assert "<svg" not in c.chart("Unavailable",["2026-12-20"],[None])

def test_query_bounds(monkeypatch):
    conn=MagicMock()
    cur=conn.cursor.return_value.__enter__.return_value
    cur.fetchall.return_value=[]
    monkeypatch.setattr(c,"get_connection",lambda:conn)
    result=c.collect(7,today=date(2026,12,22))
    assert result["dates"]==[f"2026-12-{x}" for x in range(16,23)]
    for query in c.QUERIES.values():
        cur.execute.assert_any_call(query,("2026-12-16","2026-12-23"))
    assert conn.rollback.call_count==4
    conn.close.assert_called_once()

def test_render_with_injection_and_unknown_cost(monkeypatch):
    monkeypatch.setattr(c,"collect",lambda days:{"dates":["2026-12-22"],"models":[("<script>",2,None,0)]})
    html=c.render(30)
    assert "90 дней" in html and "Нет измеренных данных" in html
    assert "&lt;script&gt;" in html and "<script>" not in html
    assert "0 из 2" in html
