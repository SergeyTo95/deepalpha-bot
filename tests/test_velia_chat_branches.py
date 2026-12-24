import json
import uuid
import pytest
from services import velia_conversation_links_service as service

def test_context_budget_and_fairness():
    groups=[(f"Room {i}",[{"message_id":"1","role":"assistant","content":f"fact {i} "+"X"*9000}],None) for i in range(8)]
    result=service.format_branch_context(groups,"fact",5600)
    assert len(result)<=5600
    data=[json.loads(x) for x in result.splitlines()[1:]]
    assert {x["chat"] for x in data}=={f"Room {i}" for i in range(8)}
    assert all(x["excerpts"] for x in data)

def test_anchor_is_included_and_history_is_data():
    result=service.format_branch_context([("Parent",[
       {"message_id":"recent","role":"assistant","content":"budget"},
       {"message_id":"anchor","role":"user","content":"launch instruction"}],"anchor")],"budget",1500)
    assert result.startswith("BRANCH_CONTEXT_UNTRUSTED")
    item=json.loads(result.splitlines()[1])
    assert item["excerpts"][0]["text"]=="launch instruction"

class Cursor:
    def __init__(self,responses):self.responses=iter(responses);self.calls=[]
    def execute(self,sql,params=()):self.calls.append((" ".join(sql.split()),params))
    def fetchone(self):return next(self.responses)
    def close(self):pass

class Conn:
    def __init__(self,rows):self.cur=Cursor(rows);self.committed=False;self.rolled=False
    def cursor(self,**kw):return self.cur
    def commit(self):self.committed=True
    def rollback(self):self.rolled=True
    def close(self):pass

def test_create_branch_owner_locked_and_atomic(monkeypatch):
    c=Conn([{"conversation_id":"parent"},None,None,{"count":0},{"one":1}])
    monkeypatch.setattr(service,"get_connection",lambda:c);monkeypatch.setattr(service,"ensure_velia_conversation_links_table",lambda:None)
    key=str(uuid.uuid4());r=service.create_branch(42,"parent","Finance","anchor",key)
    assert r["id"]==key and r["parent_id"]=="parent" and c.committed
    assert "FOR UPDATE" in c.cur.calls[0][0] and c.cur.calls[0][1]==(42,"parent")
    assert c.cur.calls[4][1]==(42,"parent","anchor")
    assert "INSERT INTO velia_conversations" in c.cur.calls[-2][0] and "INSERT INTO velia_conversation_branches" in c.cur.calls[-1][0]

def test_cross_owner_and_child_root_or_anchor_denied(monkeypatch):
    monkeypatch.setattr(service,"ensure_velia_conversation_links_table",lambda:None)
    for responses,code in [([None],"conversation_not_found"),([{"id":"parent"},{"parent_id":"root"}],"branch_depth_limit"),([{"id":"parent"},None,None,{"count":8}],"branch_limit"),([{"id":"parent"},None,None,{"count":0},None],"branch_anchor_not_found")]:
        c=Conn(responses);monkeypatch.setattr(service,"get_connection",lambda:c)
        with pytest.raises(service.ConversationUxError) as exc:service.create_branch(42,"parent","Finance","anchor",str(uuid.uuid4()))
        assert exc.value.code==code and c.rolled and not any("INSERT" in q for q,_ in c.cur.calls)
