"""Company-controlled public FAQ agents. No private data, tools or model spending."""
from html import escape
import hashlib
import hmac
import re
import secrets
import unicodedata
import asyncio
from urllib.parse import urlsplit

from aiohttp import web
from desktop.mission_schema import MissionError, require

ID = r"[a-f0-9]{32}"
KEY = re.compile(r"vwk_[A-Za-z0-9_-]{43}\Z")
HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}\Z", re.ASCII)
LIMIT = 150
WIDGET_JS = """'use strict';
const form=document.querySelector('form'), out=document.querySelector('output'), field=form.elements.message;
let working=false;
const history=document.querySelector('ol');
function appendExchange(message, answer){
 const item=document.createElement('li'),question=document.createElement('strong'),reply=document.createElement('p');
 question.textContent=message;reply.textContent=answer;item.append(question,reply);history.append(item);
 while(history.children.length>12)history.firstElementChild.remove();
}
form.addEventListener('submit',async event=>{
 event.preventDefault();if(working||!field.value.trim())return;
 working=true;const button=form.querySelector('button');button.disabled=true;
 const message=field.value.trim();
 out.textContent='Ищу ответ…';
 try{
  const response=await fetch(location.pathname+'/message',{method:'POST',credentials:'omit',
   headers:{'Content-Type':'application/json'},body:JSON.stringify({message})});
  const data=await response.json();
  if(response.ok){appendExchange(message,data.answer);field.value='';out.textContent='Ответ добавлен.';}
  else out.textContent=(response.status===429?'Лимит запросов исчерпан. Попробуйте позже.':'Консультант сейчас недоступен.');
 }catch{out.textContent='Консультант сейчас недоступен.';}
 finally{working=false;button.disabled=false;}
});
"""
WIDGET_CSS = """*{box-sizing:border-box}body{margin:0;padding:1rem;color:#172033;background:#fff;font:1rem system-ui,sans-serif}
form{display:grid;gap:.6rem} input,button{min-height:44px;padding:.6rem;font:inherit} h1{font-size:1.25rem;margin-top:0}
output{display:block;padding:.7rem 0}small{color:#4b5667}
li{margin-top:.7rem;white-space:pre-wrap;overflow-wrap:anywhere}li p{margin:.22rem 0 .5rem}"""


def origin(value, own):
    require(isinstance(value, str) and 9 <= len(value) <= 260 and value.isascii() and value.isprintable(), "agent_origin")
    raw = value.strip().lower()
    u = urlsplit(raw)
    require(u.scheme == "https" and HOST.fullmatch(u.netloc or "") and u.path in ("", "/")
            and not u.query and not u.fragment and raw.rstrip("/") == "https://" + u.netloc
            and "https://" + u.netloc != own, "agent_origin")
    return "https://" + u.netloc


def text_value(value, maximum):
    require(isinstance(value, str) and 0 < len(value.strip()) <= maximum
            and all(not unicodedata.category(c).startswith("C") or c in "\n\t" for c in value), "agent_text")
    return value.strip()


def norm(value):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold().replace("ё","е")))


def bot_reply(agent, message):
    query = norm(text_value(message, 500))
    require(bool(query), "agent_text")
    exact = [row["answer"] for row in agent["faq"] if query == norm(row["question"])]
    if exact:
        return {"answer":exact[0],"matched":True}
    words = set(query.split())
    # A unique complete phrase or strong word overlap; do not invent an answer.
    ranked = []
    for row in agent["faq"]:
        phrase = norm(row["question"])
        expected = set(phrase.split())
        if len(expected) >= 2 and (f" {phrase} " in f" {query} " or
             (len(expected) >= 3 and expected <= words and len(expected)*2 >= len(words))):
            ranked.append(row["answer"])
    return {"answer":ranked[0],"matched":True} if len(ranked)==1 else {"answer":agent["fallback"],"matched":False}


def settings(data, own):
    faq = data.get("faq")
    require(isinstance(faq,list) and 1 <= len(faq) <= 20, "agent_faq")
    rows, seen = [], set()
    for item in faq:
        require(isinstance(item,dict), "agent_faq")
        question = text_value(item.get("question"),140)
        normalized = norm(question)
        require(normalized and normalized not in seen, "agent_faq")
        seen.add(normalized)
        rows.append({"question":question,"answer":text_value(item.get("answer"),600)})
    return {"name":text_value(data.get("name"),60),"site":origin(data.get("site"),own),
            "faq":rows,"fallback":text_value(data.get("fallback"),300)}


def _key_hash(key):
    return hashlib.sha256(key.encode("ascii")).hexdigest()


def _get(doc, aid, public=False):
    agent = doc.get("site_agents", {}).get(aid)
    require(agent and (not public or agent.get("public")), "agent_not_found",404)
    return agent


def owner_action(store, account, cid, aid, action, data):
    actor = store.identity(account)
    write = action not in {"list","preview"}
    with store.transaction(write) as cur:
        doc = store.read(cur,cid,lock=write,actor=actor)
        person=doc["members"].get(actor)
        require(person and person["role"]=="owner","company_forbidden",403)
        agents=doc.get("site_agents",{})
        day=int(store.clock()//86400)
        if action=="list":
            return {"agents":[{**{k:v for k,v in a.items() if k not in {"key_hash","days","public"}},
                    "published":bool(a.get("public")),"published_site":(a.get("public") or {}).get("site"),"has_key":bool(a.get("key_hash")),
                    "draft_changed":bool(a.get("public") and a["draft"]!=a["public"]),
                    "stats":{"widget":sum(r[0] for d,r in a.get("days",{}).items() if day-29<=int(d)<=day),
                             "api":sum(r[1] for d,r in a.get("days",{}).items() if day-29<=int(d)<=day),
                             "matched":sum(r[2] for d,r in a.get("days",{}).items() if day-29<=int(d)<=day),
                             "credits":0}} for a in agents.values()]}
        answer={}
        if action=="create":
            require(len(agents)<8,"agent_limit",409)
            draft=settings(data,store.origin)
            aid=secrets.token_hex(16)
            agents[aid]={"id":aid,"draft":draft,"rev":1}
        else:
            a=_get(doc,aid)
            if action=="preview":
                return bot_reply(a["draft"],data.get("message"))
            require(type(data.get("rev")) is int and a["rev"]==data["rev"],"agent_stale",409)
            if action=="update":
                a["draft"]=settings(data,store.origin)
            elif action=="publish":
                require(data.get("confirm_public") is True,"agent_confirm",400)
                a["public"]=a["draft"]
            elif action=="pause":
                a.pop("public",None)
                a.pop("key_hash",None)
            elif action=="key":
                require(a.get("public"),"agent_not_found",404)
                key="vwk_"+secrets.token_urlsafe(32)
                a["key_hash"]=_key_hash(key)
                answer["key"]=key
            elif action=="revoke":
                a.pop("key_hash",None)
            else:
                require(False,"agent_not_found",404)
            a["rev"]+=1
        doc["site_agents"]=agents
        store.audit(doc,person["name"],"site_agent."+action)
        store.save(cur,doc)
        return {"id":aid,"rev":agents[aid]["rev"],**answer}


def public_state(store,cid,aid):
    with store.transaction() as cur:
        return _get(store.read(cur,cid),aid,True)["public"]


def public_message(store,cid,aid,channel,key,data):
    with store.transaction(True) as cur:
        doc=store.read(cur,cid,lock=True)
        a=_get(doc,aid,True)
        if channel==1:
            require(isinstance(key,str) and KEY.fullmatch(key) and a.get("key_hash")
                    and hmac.compare_digest(_key_hash(key),a["key_hash"]),"agent_key",401)
        day=int(store.clock()//86400)
        days={d:r for d,r in a.get("days",{}).items() if day-29<=int(d)<=day}
        bucket=days.setdefault(str(day),[0,0,0])
        require(bucket[0]+bucket[1]<LIMIT,"agent_rate",429)
        result=bot_reply(a["public"],data.get("message"))
        bucket[channel]+=1
        bucket[2]+=int(result["matched"])
        a["days"]=days
        store.save(cur,doc)
        return {**result,"credits_used":0}


def add_public_routes(app, store, enabled):
    frame = r"/embed/v1/company/{cid:"+ID+r"}/{iid:"+ID+r"}"
    api = r"/api/v1/company/{cid:"+ID+r"}/agents/{iid:"+ID+r"}/message"
    slots=asyncio.Semaphore(4)

    async def serve(request):
        reply=lambda data,status=200:web.json_response(data,status=status,headers={"Cache-Control":"no-store"})
        try:
            require(store and enabled[0],"agent_unavailable",503)
            require(not slots.locked(),"agent_rate",429)
            ids=(request.match_info["cid"],request.match_info["iid"])
            kind=request.match_info.route.name
            if kind=="company-agent.frame":
                async with slots:
                    a=await asyncio.to_thread(public_state,store,*ids)
                name=escape(a["name"])
                body = (f'<!doctype html><html lang="ru"><head><meta charset="utf-8">'
                        f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{name}</title>'
                        '<link rel="stylesheet" href="/embed/v1/company/widget.css"></head><body>'
                        f'<h1>{name}</h1><form><label for="message">Ваш вопрос</label>'
                        '<input required id="message" name="message" autocomplete="off" maxlength="500">'
                        '<button>Спросить</button><small>Не вводите личные данные.</small></form>'
                        '<output aria-live="polite"></output><ol aria-label="Вопросы и ответы"></ol>'
                        '<script defer src="/embed/v1/company/widget.js"></script></body></html>')
                return web.Response(text=body,content_type="text/html",headers={
                    "Content-Security-Policy":"default-src 'none'; script-src 'self'; style-src 'self'; "
                    "connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors "+a["site"],
                    "Cache-Control":"no-store","Referrer-Policy":"no-referrer","X-Content-Type-Options":"nosniff"})
            h=request.headers
            browser=kind=="company-agent.widget"
            if browser:
                require(h.get("Origin")==store.origin and h.get("Sec-Fetch-Site")=="same-origin",
                        "agent_origin",403)
                key=None
            else:
                auth=h.get("Authorization","")
                key=auth[7:] if auth.startswith("Bearer ") else ""
                require(KEY.fullmatch(key),"agent_key",401)
            async with slots:
                require(request.content_type=="application/json","agent_text",415)
                data=await request.clone(client_max_size=4096).json()
                require(isinstance(data,dict),"agent_text")
                result=await asyncio.to_thread(public_message,store,*ids,0 if browser else 1,key,data)
            return reply(result)
        except web.HTTPRequestEntityTooLarge:
            return reply({"error":"agent_text"},413)
        except MissionError as exc:
            return reply({"error":exc.code},exc.status)
        except (ValueError,TypeError,UnicodeError):
            return reply({"error":"agent_text"},400)
        except Exception:
            return reply({"error":"agent_unavailable"},503)

    async def assets(request):
        css=request.path.endswith(".css")
        return web.Response(text=WIDGET_CSS if css else WIDGET_JS,
                            content_type="text/css" if css else "text/javascript",
                            headers={"Cache-Control":"public,max-age=300","X-Content-Type-Options":"nosniff"})

    app.router.add_get("/embed/v1/company/widget.js",assets)
    app.router.add_get("/embed/v1/company/widget.css",assets)
    app.router.add_get(frame,serve,name="company-agent.frame")
    app.router.add_post(frame+"/message",serve,name="company-agent.widget")
    app.router.add_post(api,serve,name="company-agent.api")
