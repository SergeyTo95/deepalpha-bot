from concurrent.futures import ThreadPoolExecutor

import pytest

from desktop.company import CHAT_PAGE, CHAT_RATE_COUNT, CompanyStore
from desktop.mission_schema import MissionError
from desktop.mission_store import MissionStore


def setup(tmp_path):
    stamped = [1797600000]
    store = CompanyStore(MissionStore(session_key="company-chat-test", sqlite_path=tmp_path/"company.sqlite3"),
                         "https://velyoncore.ai", clock=lambda: stamped[0])
    store.initialize()
    store.initialize_chat()
    owner, member, viewer, other = [store.account(i) for i in (1,2,3,4)]
    cid = store.create(owner,"Анна",{"name":"Склад"})["company"]["id"]
    for account,name,role in ((member,"Борис","member"),(viewer,"Вера","viewer")):
        invite = store.edit(owner,"Анна",cid,"invite.create",{"target":store.invite_code(account),"role":role})["invite"]
        store.accept(account,name,invite["id"])
    return store,stamped,owner,member,viewer,other,cid


def test_chat_scoped_to_members_and_encrypted_at_rest(tmp_path):
    store,_,owner,member,viewer,other,cid=setup(tmp_path)
    draft={"body":"не обычный личный диалог <script>","client_id":"b"*32}
    assert store.chat_send(owner,cid,draft)["message"]["mine"] is True
    listing=store.chat_list(member,cid)
    assert listing["messages"]==[{"seq":1,"body":draft["body"],"author":"Анна",
                                  "at":"2026-12-18T13:20:00+00:00","mine":False}]
    with store.transaction() as cur:
        store.q(cur,"SELECT encrypted FROM velia_company_chat_v1 WHERE company=?",cid)
        assert draft["body"] not in cur.fetchone()[0]
    for actor,code in ((viewer,403),(other,404)):
        for operation in (lambda:store.chat_list(actor,cid),lambda:store.chat_send(actor,cid,draft)):
            with pytest.raises(MissionError) as error:
                operation()
            assert error.value.status==code
    second=store.create(owner,"Анна",{"name":"Другая компания"})["company"]["id"]
    assert store.chat_list(owner,second)=={"messages":[],"more":False}
    worker_id=next(m["id"] for m in store.view(owner,cid)["members"] if m["role"]=="member")
    store.edit(owner,"Анна",cid,"member.remove",{},worker_id)
    with pytest.raises(MissionError) as error:
        store.chat_list(member,cid)
    assert error.value.status==404


def test_chat_repeat_paging_rate_and_input(tmp_path):
    store,now,owner,member,_,_,cid=setup(tmp_path)
    first={"body":"одно сообщение","client_id":"a"*32}
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert {r["message"]["seq"] for r in pool.map(lambda _:store.chat_send(owner,cid,first),range(4))}=={1}
    with pytest.raises(MissionError) as conflict:
        store.chat_send(owner,cid,{**first,"body":"другой текст"})
    assert conflict.value.status==409
    for idx in range(2,CHAT_RATE_COUNT+1):
        store.chat_send(owner,cid,{"body":str(idx),"client_id":f"{idx:032x}"})
    with pytest.raises(MissionError) as limited:
        store.chat_send(owner,cid,{"body":"слишком часто","client_id":"b"*32})
    assert limited.value.status==429
    assert store.chat_send(owner,cid,first)["message"]["seq"]==1
    for idx in range(CHAT_RATE_COUNT+1,CHAT_PAGE+5):
        now[0]+=21
        store.chat_send(owner,cid,{"body":str(idx),"client_id":f"{idx:032x}"})
    latest=store.chat_list(member,cid)
    assert latest["more"] and len(latest["messages"])==CHAT_PAGE
    prior=store.chat_list(member,cid,before=str(latest["messages"][0]["seq"]))
    after=store.chat_list(member,cid,after="42")
    assert [m["seq"] for m in prior["messages"]]==[1,2,3,4]
    assert [m["seq"] for m in after["messages"]]==[43,44]
    for body in ("    ","x"*2001,"\ud800"):
        with pytest.raises(MissionError) as err:
            store.chat_send(owner,cid,{"body":body,"client_id":"c"*32})
        assert err.value.status==400
    with pytest.raises(MissionError):
        store.chat_list(owner,cid,before="1",after="1")
