from unittest.mock import MagicMock
from datetime import datetime
from services import velia_owner_diagnostics as d

def test_diagnostics_no_raw_private_errors(monkeypatch):
    monkeypatch.setattr(d,"collect",lambda hours:{"overall":(5,3,2,0,123,5,datetime(2026,12,22)),
        "errors":[("flash_timeout",1,datetime(2026,12,22)),("secret=unknown",1,None)],
        "routes":[("bonsai","velia-flash:qwen",4,3,1,110,None),("token=SECRET","user private message",1,0,1,None,None)]})
    page=d.render("24")
    assert "Тайм-аут Flash" in page and "40.0%" in page and "velia-flash:qwen" in page
    assert "secret=unknown" not in page and "token=SECRET" not in page and "user private message" not in page
    assert "24 часа" in page

def test_unavailable_data_not_reported_as_zero(monkeypatch):
    monkeypatch.setattr(d,"collect",lambda hours: (_ for _ in ()).throw(RuntimeError("private data")))
    page=d.render("not allowed")
    assert "временно недоступна" in page and "private data" not in page
    assert "0.0%" not in page

def test_queries_bounded_and_aggregate(monkeypatch):
    conn=MagicMock(); cur=conn.cursor.return_value.__enter__.return_value
    cur.fetchone.return_value=(0,0,0,0,None,0,None)
    cur.fetchall.return_value=[]
    monkeypatch.setattr(d,"get_connection",lambda:conn)
    data=d.collect(168)
    assert data["overall"][0]==0
    queries=[call.args[0] for call in cur.execute.call_args_list]
    assert all("content" not in q and "user_id" not in q for q in queries)
    assert any("statement_timeout" in q for q in queries)
    conn.close.assert_called_once()
