"""Private Company agent builder. Tools are scoped, read-only work recipes."""
import asyncio
from datetime import datetime, timezone, timedelta
import json
import os
import re
import secrets
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from aiohttp import ClientSession, ClientTimeout
from desktop.mission_schema import MissionError, require
from desktop.company_web_agents import text_value

ADMIN = {"owner","manager"}
USERS = ADMIN | {"member"}
SKILLS = {"tasks","dispatch","approvals","payments"}
RESTRICTED = {"approvals","payments"}
HORIZONS = ("today","tomorrow","week")
DISPATCH_MODES = ("all","conflicts")
REF = re.compile(r"[a-f0-9]{32}\Z")
MAX_AGE = 90


def actor_access(doc, actor):
    role=doc["members"].get(actor,{}).get("role")
    require(role in USERS,"company_forbidden",403)
    return role


def eligible(agent, role):
    return role in ADMIN or agent["scope"]=="members"


def agent_find(doc, aid, role):
    a=doc.get("work_agents",{}).get(aid)
    require(a and eligible(a,role),"work_agent_not_found",404)
    return a


def config(data):
    skills=data.get("skills")
    require(isinstance(skills,list) and 1<=len(skills)<=4 and
            all(isinstance(x,str) and x in SKILLS for x in skills)
            and len(set(skills))==len(skills),"work_agent_skills")
    scope=data.get("scope")
    require(scope in ("managers","members") and
            (scope=="managers" or not RESTRICTED.intersection(skills)),
            "work_agent_scope")
    horizon,mode=dispatch_settings(data)
    cap=data.get("credit_cap",0)
    require(type(cap) is int and 0<=cap<=1000000,"work_agent_cap")
    return {"credit_cap":cap,"horizon":horizon,"dispatch_mode":mode if "dispatch" in skills else "all","name":text_value(data.get("name"),64),"goal":text_value(data.get("goal"),280),
            "skills":skills,"scope":scope}


def dispatch_settings(data):
    horizon=data.get("horizon","today")
    mode=data.get("dispatch_mode","all")
    require(horizon in HORIZONS,"work_agent_horizon")
    require(mode in DISPATCH_MODES,"work_agent_dispatch_mode")
    return horizon,mode


def dispatch_preview(store,account,cid,data):
    actor=store.identity(account)
    horizon,mode=dispatch_settings(data)
    scope=data.get("scope")
    require(scope in ("managers","members"),"work_agent_scope")
    with store.transaction() as cur:
        doc=store.read(cur,cid,actor=actor)
        require(actor_access(doc,actor)=="owner","company_forbidden",403)
        agent={"scope":scope,"skills":["dispatch"],"dispatch_mode":"all"}
        preview=make_result(store,doc,actor,agent,horizon,int(store.clock()),compare_dispatch=True)
        return {**preview,"selected_mode":mode}


def catalog(store, account, cid, aid, action, data):
    actor=store.identity(account)
    with store.transaction(action!="list") as cur:
        doc=store.read(cur,cid,lock=action!="list",actor=actor)
        role=actor_access(doc,actor)
        agents=doc.get("work_agents",{})
        if action=="list":
            settings=model_settings()
            return {"agents":[{**{k:v for k,v in a.items() if k!="period_spend" and (k not in {"stats","credit_cap"} or role in ADMIN)},
                               "allows_model":a["credit_cap"]>0}
                             for a in agents.values() if eligible(a,role) and (role in ADMIN or a["enabled"])],
                    "model_cost":settings[3] if settings and store.starter_active(doc) else None}
        require(role=="owner","company_forbidden",403)
        if action=="create":
            require(len(agents)<12,"work_agent_limit",409)
            aid=secrets.token_hex(16)
            agents[aid]={"id":aid,**config(data),"enabled":False,"rev":1,"stats":{"runs":0,"ai_runs":0,"credits":0}}
        else:
            a=agent_find(doc,aid,role)
            require(type(data.get("rev")) is int and data["rev"]==a["rev"],"work_agent_stale",409)
            if action=="update":
                a.update(config(data))
                # A change to scope or tools must be deliberately re-enabled.
                a["enabled"]=False
            else:
                require(action=="toggle" and type(data.get("enabled")) is bool,"work_agent_scope")
                a["enabled"]=data["enabled"]
            a["rev"]+=1
        doc["work_agents"]=agents
        store.audit(doc,doc["members"][actor]["name"],"work_agent."+action)
        store.save(cur,doc)
        return {"id":aid,"rev":agents[aid]["rev"]}


def next_action(row):
    return {"id":row["id"],"title":row["title"],"when":row.get("due_at")}


def make_result(store,doc,actor,agent,horizon,now,*,compare_dispatch=False):
    require(horizon in HORIZONS,"work_agent_horizon")
    local=ZoneInfo(doc["timezone"])
    today=datetime.fromtimestamp(now,local).date()
    start=today+timedelta(days=horizon=="tomorrow")
    stop=start+timedelta(days=7 if horizon=="week" else 1)
    manager=doc["members"][actor]["role"] in ADMIN
    # Team-wide agents use manager-only policy; employee recipes are always personal,
    # even when a manager launches them, to keep "Мои задачи" consistent.
    team=manager and agent["scope"]=="managers"
    member=doc["members"][actor]["id"]
    rows=[r for r in doc["records"].values() if r["status"]!="done" and (team or r.get("assignee")==member)]

    def date_of(row):
        return datetime.fromisoformat(row["due_at"]).astimezone(local).date() if row.get("due_at") else None

    def section(code,rows,**extra):
        return {"skill":code,"count":len(rows),"items":[next_action(r) for r in rows[:8]],**extra}

    def sorted_rows(items):
        return sorted(items,key=lambda r:(r.get("due_at") or "9999",r["id"]))

    result=[]
    for skill in agent["skills"]:
        if skill=="tasks":
            found=sorted_rows([r for r in rows if r["kind"]=="task" and date_of(r) and start<=date_of(r)<stop])
            overdue=sorted_rows([r for r in rows if r["kind"]=="task" and date_of(r) and date_of(r)<today])
            unplanned=sum(r["kind"]=="task" and not r.get("due_at") for r in rows)
            result.append(section("tasks",found,overdue=len(overdue),overdue_items=[next_action(r) for r in overdue[:5]],undated=unplanned))
        elif skill=="dispatch":
            found=sorted_rows([r for r in rows if r["kind"]=="booking" and date_of(r) and start<=date_of(r)<stop])
            unplanned=sum(r["kind"]=="booking" and (not r.get("due_at") or not r.get("assignee")) for r in rows)
            conflicts=set()
            relevant_ids={r["id"] for r in found}
            by_assignee={}
            for r in rows:
                if r["kind"]=="booking" and r["status"]=="doing" and r.get("due_at") and r.get("assignee"):
                    begin=datetime.fromisoformat(r["due_at"])
                    by_assignee.setdefault(r["assignee"],[]).append((begin,begin+timedelta(minutes=r["duration_min"]),r["id"]))
            for blocks in by_assignee.values():
                blocks.sort()
                for i,(begin,end,rid) in enumerate(blocks):
                    for next_start,_,next_id in blocks[i+1:]:
                        if end<=next_start:
                            break
                        conflicts.update({rid,next_id}&relevant_ids)
            mode=agent.get("dispatch_mode","all")
            overlapping=[r for r in found if r["id"] in conflicts]
            shown=overlapping if mode=="conflicts" else found
            def decorate(rows):
                return [{**next_action(r),"conflict":r["id"] in conflicts} for r in rows[:8]]
            result.append({"skill":"dispatch","count":len(shown),"items":decorate(shown),
                           "unplanned":unplanned,"conflicts":len(overlapping),"total":len(found),"mode":mode,
                           **({"conflict_items":decorate(overlapping)} if compare_dispatch else {})})
        elif skill=="approvals":
            require(team,"company_forbidden",403)
            found=sorted_rows([r for r in rows if r.get("help") or r.get("deadline_request") or
                               (r.get("work_review") or {}).get("state")=="pending"])
            result.append(section("approvals",found,scope="current"))
        elif skill=="payments":
            require(team,"company_forbidden",403)
            finance=store.finance_view(doc)
            found=sorted_rows([r for r in doc["records"].values()
                               if finance["payments"].get(r["id"],{}).get("open_minor",0)>0])
            result.append(section("payments",found,totals=finance["payment_totals"],scope="current"))
    return {"sections":result,"horizon":horizon,"local_start":start.isoformat(),"zone":doc["timezone"]}


def model_settings():
    # No default endpoint or price. Personal chat credentials/quotas never participate.
    raw=os.environ.get("VELIA_COMPANY_AGENT_MODEL_URL","")
    key=os.environ.get("VELIA_COMPANY_AGENT_MODEL_KEY","")
    model=os.environ.get("VELIA_COMPANY_AGENT_MODEL_ID","")
    price=os.environ.get("VELIA_COMPANY_AGENT_RUN_CREDITS","")
    try:
        u=urlsplit(raw)
        if (u.scheme=="https" and u.hostname and not u.username and not u.password
            and not u.query and not u.fragment and u.path.endswith("/chat/completions")
            and key and model and re.fullmatch(r"[1-9][0-9]{0,3}",price)):
            return raw,key,model,int(price)
    except ValueError:
        pass
    return None


def expire(doc, now):
    holds=doc.setdefault("work_agent_holds",{})
    plan=doc.get("starter",{})
    for ref,h in list(holds.items()):
        if h["state"]=="pending" and now-h["at"]>=MAX_AGE:
            if plan.get("start")==h["period"]:
                plan["available"]+=h["cost"]
            h.update(state="released",completed=now)
        if h["state"]!="pending" and now-h.get("completed",now)>86400:
            del holds[ref]
    return holds


def begin(store, account, cid, aid, data, cost=None):
    actor=store.identity(account)
    with store.transaction(True) as cur:
        doc=store.read(cur,cid,lock=True,actor=actor)
        role=actor_access(doc,actor)
        agent=agent_find(doc,aid,role)
        require(role=="owner" or agent["enabled"],"work_agent_not_found",404)
        require(agent["enabled"] or (role=="owner" and cost is None),"work_agent_paused",409)
        require(type(data.get("rev")) is int and data["rev"]==agent["rev"],"work_agent_stale",409)
        now=int(store.clock())
        result=make_result(store,doc,actor,agent,data.get("horizon",agent.get("horizon","today")),now)
        holds=expire(doc,now)
        if cost is not None:
            ref=data.get("ref")
            require(isinstance(ref,str) and REF.fullmatch(ref),"work_agent_invalid")
            require(ref not in holds,"work_agent_duplicate",409)
            require(len(holds)<240 and sum(h["state"]=="pending" for h in holds.values())<2,"work_agent_busy",429)
            plan=doc.get("starter",{})
            # Expired reservations must be released even when the attempted run is rejected.
            if not store.starter_active(doc) or plan["available"]<cost:
                store.save(cur,doc)
                return {"blocked":"company_billing_inactive" if not store.starter_active(doc) else "company_billing_insufficient"}
            spent=agent.get("period_spend",{})
            if spent.get("start")!=plan["start"]:
                spent={"start":plan["start"],"credits":0}
            held=sum(h["cost"] for h in holds.values() if h["state"]=="pending"
                     and h["aid"]==aid and h["period"]==plan["start"])
            if spent["credits"]+held+cost>agent.get("credit_cap",0):
                store.save(cur,doc)
                return {"blocked":"work_agent_cap"}
            agent["period_spend"]=spent
            plan["available"]-=cost
            holds[ref]={"state":"pending","aid":aid,"rev":agent["rev"],"actor":actor,"cost":cost,
                        "at":now,"period":plan["start"]}
        elif agent["enabled"]:
            agent["stats"]["runs"]+=1
            agent["stats"]["last"]=now
        store.save(cur,doc)
        return result


def finish(store,account,cid,ref,success):
    actor=store.identity(account)
    with store.transaction(True) as cur:
        # The requester was authorized at reservation time; permit internal cleanup
        # after a role change, never delivering output or charging a removed member.
        doc=store.read(cur,cid,lock=True)
        now=int(store.clock())
        h=expire(doc,now).get(ref)
        if not h or h["actor"]!=actor or h["state"]!="pending":
            store.save(cur,doc)
            return False
        a=doc.get("work_agents",{}).get(h["aid"])
        role=doc["members"].get(actor,{}).get("role")
        plan=doc.get("starter",{})
        allowed=bool(success and a and a["enabled"] and a["rev"]==h["rev"] and
                     role in USERS and eligible(a,role) and plan.get("start")==h["period"] and
                     store.starter_active(doc))
        h.update(state="charged" if allowed else "released",completed=now)
        if allowed:
            a["stats"]["runs"]+=1
            a["stats"]["ai_runs"]+=1
            a["stats"]["credits"]+=h["cost"]
            a["stats"]["last"]=now
            a["period_spend"]["credits"]+=h["cost"]
        elif plan.get("start")==h["period"]:
            plan["available"]+=h["cost"]
        store.save(cur,doc)
        return allowed


def model_input(result):
    # Only derived numerical observations. No company name, record titles,
    # people, text fields, IDs, payment details or instructions from workspace data.
    allowed={"skill","count","overdue","undated","unplanned","conflicts","total"}
    return {"period":result["horizon"],"sections":[{k:v for k,v in row.items() if k in allowed}
                                                    for row in result["sections"]]}


async def model_summary(settings,facts):
    url,key,model,_=settings
    async with ClientSession(timeout=ClientTimeout(total=14)) as session:
        async with session.post(url,allow_redirects=False,
                  headers={"Authorization":"Bearer "+key},
                  json={"model":model,"max_tokens":240,"temperature":0.15,
                        "messages":[{"role":"system","content":
                            "Вы помощник Велии. На русском предложи не более трёх приоритетов по сводным фактам. "
                            "Не добавляй данные, имена, даты и суммы. Различай рекомендации и факты. "
                            "Не обещай и не имитируй выполнение действий."},
                            {"role":"user","content":json.dumps(facts,separators=(",",":"))}]}) as response:
            require(response.status==200,"work_agent_model_failed",503)
            body=bytearray()
            async for chunk in response.content.iter_chunked(4096):
                body.extend(chunk)
                require(len(body)<=32768,"work_agent_model_failed",503)
            value=json.loads(body)["choices"][0]["message"]["content"]
            return text_value(value,2000)


async def run_model(store,account,cid,aid,data,runner=model_summary):
    settings=model_settings()
    require(settings,"work_agent_model_off",409)
    require(type(data.get("quote")) is int and data["quote"]==settings[3],"work_agent_price",409)
    result=await asyncio.to_thread(begin,store,account,cid,aid,data,settings[3])
    require(not result.get("blocked"),result.get("blocked"),409)
    ok=False
    try:
        comment=text_value(await runner(settings,model_input(result)),2000)
        ok=True
    except Exception as exc:
        raise MissionError("work_agent_model_failed",503) from exc
    finally:
        settled=await asyncio.shield(asyncio.to_thread(finish,store,account,cid,data["ref"],ok))
    require(settled,"work_agent_model_cancelled",409)
    return {**result,"comment":comment,"credits_used":settings[3]}


DECISION_LIMIT = 80
DECISION_TTL = 30 * 60


def booking_edges(row):
    start=datetime.fromisoformat(row["due_at"])
    return start,start+timedelta(minutes=row["duration_min"])


def slot_fits(doc,row,member,start,bounds,unique,now):
    if member not in {p["id"] for p in doc["members"].values() if p["role"] in USERS}:
        return False
    zone=ZoneInfo(doc["timezone"])
    original=datetime.fromisoformat(row["due_at"]).astimezone(zone)
    local=start.astimezone(zone)
    end=start+timedelta(minutes=row["duration_min"])
    local_end=end.astimezone(zone)
    if start.timestamp()<=now or local.date()!=original.date() or local_end.date()!=local.date():
        return False
    shift=bounds(doc.get("schedules",{}).get(member,{}),local.date(),zone)
    if not shift or not shift[0]<=start<end<=shift[1]:
        return False
    if unique(local.replace(tzinfo=None),zone)!=start or unique(local_end.replace(tzinfo=None),zone)!=end:
        return False
    for other in doc["records"].values():
        if other["id"]!=row["id"] and other["kind"]=="booking" and other["status"]=="doing" and other.get("assignee")==member and other.get("due_at"):
            lo,hi=booking_edges(other)
            if start<hi and lo<end:
                return False
    return True


def replacement(doc,row,bounds,unique,now):
    start,_=booking_edges(row)
    if start.timestamp()<=now:
        return None
    crew=[p["id"] for p in doc["members"].values() if p["role"] in USERS]
    same=row["assignee"]
    candidates=[(same,start+timedelta(minutes=15*n)) for n in range(1,17)]
    candidates.extend((p,start) for p in crew if p!=same)
    for person,when in candidates:
        if slot_fits(doc,row,person,when,bounds,unique,now):
            return {"assignee":person,"due_at":when.isoformat(timespec="seconds")}
    return None


def task_reason(row,today,zone):
    if row["kind"]!="task" or row["status"]=="done":
        return None
    if row.get("help"):
        return "blocked"
    if row.get("due_at") and datetime.fromisoformat(row["due_at"]).astimezone(zone).date()<today:
        return "overdue"
    return None


def decision_projection(doc,agent,now):
    entries=[e for e in doc.get("work_agent_decisions",[]) if e["agent"]==agent["id"]]
    recent=[e for e in entries if e["at"]>=now-30*86400]
    counts={}
    for entry in recent:
        bucket=counts.setdefault(entry["reason"],{"proposed":0,"accepted":0,"rejected":0})
        bucket["proposed"]+=1
        if entry["status"] in ("accepted","rejected"):
            bucket[entry["status"]]+=1
    return {"events":[{**e,"status":"expired" if e["status"]=="pending" and
                       (e["at"]+DECISION_TTL<=now or e["agent_rev"]!=agent["rev"]) else e["status"]} for e in entries[:30]],
            "counts":counts}


def decisions(store,account,cid,aid,action,data,bounds,unique,parse_due):
    actor=store.identity(account)
    write=action!="journal"
    with store.transaction(write) as cur:
        doc=store.read(cur,cid,lock=write,actor=actor)
        role=actor_access(doc,actor)
        require(role in ADMIN,"company_forbidden",403)
        agent=agent_find(doc,aid,role)
        require(agent["scope"]=="managers","company_forbidden",403)
        now=int(store.clock())
        if action=="journal":
            return decision_projection(doc,agent,now)
        require(agent["enabled"] and type(data.get("rev")) is int and data["rev"]==agent["rev"],
                "work_agent_stale",409)
        entries=doc.setdefault("work_agent_decisions",[])
        member=doc["members"][actor]
        team={p["id"]:p["name"] for p in doc["members"].values() if p["role"] in USERS}
        zone=ZoneInfo(doc["timezone"])
        today=datetime.fromtimestamp(now,zone).date()
        if action=="propose":
            horizon=data.get("horizon",agent.get("horizon","today"))
            report=make_result(store,doc,actor,{**agent,"dispatch_mode":"conflicts"},horizon,now)
            drafts=[]
            unresolved=0
            for sec in report["sections"]:
                if sec["skill"]=="dispatch":
                    for item in sec["items"][:5]:
                        row=doc["records"][item["id"]]
                        move=replacement(doc,row,bounds,unique,now)
                        if move is None:
                            unresolved+=1
                            continue
                        drafts.append(("dispatch",row,move,"Перенести выезд"))
                elif sec["skill"] in {"tasks","approvals"}:
                    picks=sec.get("overdue_items",[]) if sec["skill"]=="tasks" else sec["items"]
                    for item in picks[:5]:
                        row=doc["records"][item["id"]]
                        reason=task_reason(row,today,zone)
                        if reason:
                            verb="Устранить блокер: " if reason=="blocked" else "Уточнить план по просрочке: "
                            drafts.append((reason,row,{"assignee":row.get("assignee"),"due_at":None},(verb+row["title"])[:150]))
            added=0
            for reason,row,after,label in drafts:
                matching=[e for e in entries if e["source"]==row["id"] and e["reason"]==reason]
                if any(e["status"]=="pending" and e["source_rev"]==row["revision"] and e["at"]+DECISION_TTL>now
                       and e["agent"]==aid and e["agent_rev"]==agent["rev"] and e["after"]==after for e in matching):
                    continue
                if reason!="dispatch" and any(e["status"]=="accepted" and doc["records"].get(e.get("result"),{}).get("status") in ("todo","doing")
                                              for e in matching):
                    continue
                if any(e["status"]=="rejected" and e["source_rev"]==row["revision"] and e["after"]==after for e in matching):
                    continue
                before={"assignee":row.get("assignee"),"due_at":row.get("due_at")}
                entries.insert(0,{"id":secrets.token_hex(16),"agent":aid,"agent_rev":agent["rev"],"source":row["id"],
                                  "source_rev":row["revision"],"source_title":row["title"],"title":label,"reason":reason,
                                  "before":before,"after":after,"at":now,"status":"pending",
                                  "before_name":team.get(before["assignee"]),"after_name":team.get(after["assignee"])})
                added+=1
            if added:
                del entries[DECISION_LIMIT:]
                store.save(cur,doc)
            return {**decision_projection(doc,agent,now),"added":added,"unresolved":unresolved}
        decision_id=data.get("decision_id")
        require(isinstance(decision_id,str) and REF.fullmatch(decision_id),"work_agent_decision")
        e=next((x for x in entries if x["agent"]==aid and x["id"]==decision_id),None)
        require(e and e["status"]=="pending" and e["agent_rev"]==agent["rev"] and now-e["at"]<DECISION_TTL,
                "work_agent_decision_stale",409)
        if action=="dismiss":
            e.update(status="rejected",decided=now,by=member["name"])
        else:
            require(action=="confirm" and data.get("confirm") is True,"work_agent_decision")
            row=doc["records"].get(e["source"])
            require(row and row["revision"]==e["source_rev"] and row["status"]!="done","work_agent_decision_stale",409)
            if e["reason"]=="dispatch":
                require(row["kind"]=="booking" and row["status"]=="doing" and row.get("due_at"),
                        "work_agent_decision_stale",409)
                lo,hi=booking_edges(row)
                def collides(other):
                    if (other["id"]==row["id"] or other["kind"]!="booking" or other["status"]!="doing"
                        or other.get("assignee")!=row["assignee"] or not other.get("due_at")):
                        return False
                    start,end=booking_edges(other)
                    return start<hi and lo<end
                target=datetime.fromisoformat(e["after"]["due_at"])
                require(any(collides(r) for r in doc["records"].values()) and
                        slot_fits(doc,row,e["after"]["assignee"],target,bounds,unique,now),
                        "work_agent_decision_stale",409)
                saved=store.record(doc,{**e["after"],"revision":row["revision"]},row["id"],role,member["id"])
            else:
                require(task_reason(row,today,zone)==e["reason"],"work_agent_decision_stale",409)
                require(not any(x["source"]==row["id"] and x["reason"]==e["reason"] and x["status"]=="accepted"
                                and doc["records"].get(x.get("result"),{}).get("status") in ("todo","doing") for x in entries),
                        "work_agent_decision_stale",409)
                assignee=data.get("assignee") or None
                require(assignee is None or isinstance(assignee,str) and assignee in team,"company_assignee_invalid")
                due=parse_due(data.get("due_at") or None)
                require(due is None or datetime.fromisoformat(due).timestamp()>now,"company_invalid_time")
                saved=store.record(doc,{"kind":"task","title":data.get("title",e["title"]),"assignee":assignee,
                                     "due_at":due,"project_id":row.get("project_id")},
                                     role=role,member_id=member["id"])
                e.update(title=saved["title"],after={"assignee":assignee,"due_at":due},after_name=team.get(assignee))
            e.update(status="accepted",decided=now,by=member["name"],result=saved["id"])
            store.audit(doc,member["name"],"work_agent."+("reschedule" if e["reason"]=="dispatch" else "task_created"))
        store.save(cur,doc)
        return decision_projection(doc,agent,now)
