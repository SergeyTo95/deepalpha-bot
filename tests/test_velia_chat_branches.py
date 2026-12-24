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

def test_family_team_bounds_and_members():
    members={"root":"Root","child":"Research"}
    board=service.team_normalize({"goal":"Launch","brief_revision":2,
        "agents":{"child":{"role":"researcher","task":"Collect evidence","status":"working","brief_revision":1},
                  "outsider":{"role":"analyst","task":"SECRET","status":"done","brief_revision":2}},
        "handoffs":[{"from":"root","to":"child","text":"Price confirmed"},{"from":"outsider","to":"child","text":"PRIVATE"}]},members)
    assert set(board["agents"])=={"child"} and len(board["handoffs"])==1
    context=service.format_team_context(board,members,"child",1800)
    assert "researcher" in context and "needs_review" in context and "Price confirmed" in context
    assert "SECRET" not in context and "PRIVATE" not in context
    assert len(context)<=1800
    for bad in [{"goal":"x"*801},{"agents":{"child":{"role":[],"status":"done"}}},{"handoffs":[{"from":[],"to":"child","text":"x"}]}]:
        with pytest.raises(service.ConversationUxError):service.team_normalize(bad,members)

def test_family_team_payload_encryption_and_conflict(monkeypatch):
    # Use in-memory row fixtures; no production DB access.
    uid=42; members={"root":"Root","child":"Child"}
    monkeypatch.setenv("VELIA_STORAGE_ENCRYPTION_ENABLED","true")
    monkeypatch.setenv("VELIA_STORAGE_ROOT_KEY","Synthetic-test-key-abcdef-0123456789!ABCDEFGH")
    monkeypatch.setattr(service,"ensure_velia_conversation_links_table",lambda:None)
    monkeypatch.setattr(service,"_team_members",lambda cursor,uid,target:("root",members))
    c=Conn([{"conversation_id":"root"},None])
    monkeypatch.setattr(service,"get_connection",lambda:c)
    value=service.family_team(uid,"child",{"revision":0,"board":{"goal":"PRIVATE GOAL","brief_revision":1}})
    assert value["revision"]==1 and c.committed
    payload=c.cur.calls[-1][1][-1]
    assert payload.startswith(service.storage.TEXT_PREFIX) and "PRIVATE GOAL" not in payload
    assert service.storage.open_json(payload,uid,purpose="chat_family_team")["goal"]=="PRIVATE GOAL"
    c=Conn([{"conversation_id":"root"},{"revision":1,"payload":payload}]);monkeypatch.setattr(service,"get_connection",lambda:c)
    with pytest.raises(service.ConversationUxError) as error:service.family_team(uid,"child",{"revision":0,"board":{}})
    assert error.value.status==409 and c.rolled and not c.committed

def test_new_branch_limit_preserves_existing_context(monkeypatch):
    c=Conn([{"conversation_id":"parent"},None,None,{"count":5}])
    monkeypatch.setattr(service,"get_connection",lambda:c);monkeypatch.setattr(service,"ensure_velia_conversation_links_table",lambda:None)
    with pytest.raises(service.ConversationUxError) as e:service.create_branch(42,"parent","Sixth",None,str(uuid.uuid4()))
    assert e.value.code=="branch_limit" and service._MAX_BRANCHES==8
