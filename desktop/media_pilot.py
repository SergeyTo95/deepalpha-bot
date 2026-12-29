"""Owner-only fixed-cost media qualification. Never accepts arbitrary prompts or model IDs."""
import asyncio
import base64
import binascii
from contextlib import closing
from decimal import Decimal, InvalidOperation
import json
import logging
import os
import re
import secrets
import time
from urllib.parse import urlsplit

from aiohttp import ClientSession, ClientTimeout, ClientError, DummyCookieJar, web
from velia_desktop_routes import AuthenticationUnavailable

API = "https://api.deepinfra.com"
PATH = "/web-api/v1/media-pilot"
LIMIT = 2_000_000  # USD micro-units, lifetime pilot (not reset on redeploy).
MAX_IMAGE = 8 * 1024 * 1024
MAX_VIDEO = 24 * 1024 * 1024
MAX_JSON = 12 * 1024 * 1024
HEADERS = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
           "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex, nofollow"}
LOG = logging.getLogger(__name__)
IMAGES = {
    "product": "Photorealistic studio product photograph of a plain ceramic teal travel mug on pale limestone, morning light, delicate shadow, accurate geometry, no lettering, square composition.",
    "portrait": "Photorealistic candid portrait of a fictional adult woman with brown hair wearing a cream linen jacket, natural skin texture and daylight, softly blurred garden, square framing.",
    "poster": "Minimalist editorial poster with clean typography, cobalt and cream colors. Text exactly: 'ВЕЛИЯ' and 'НОВЫЕ ИДЕИ'. No additional lettering. Balanced layout, square composition.",
}
VIDEOS = {
    "nature": "A wide view of ocean waves gently rolling against smooth coastal stones, sunlight reflecting in the water; slow steady camera push forward, realistic fluid motion, no words, no music.",
    "product": "A teal ceramic mug on a rotating display stand in a softly lit studio, smooth single continuous camera orbit, consistent object geometry, photorealistic. No speech or music.",
    "motion": "A fictional adult cyclist in a mustard jacket pedals slowly along a quiet tree-lined road, lateral tracking camera, natural movement and stable background. No speech or music.",
}
# List rate and conservative reservation; exact fixed parameters, one output per case.
MODELS = {
    "pimage": ("PrunaAI/p-image-2", "image", 8_000, 30_000),
    "ming": ("inclusionAI/Ming-Image-0.2-Design", "image", 10_000, 30_000),
    "fastwan": ("FastVideo/FastWan2.2-TI2V-5B-FullAttn-Diffusers", "video", 22_500, 50_000),
    "pvideo": ("PrunaAI/p-video", "video", 100_000, 200_000),
}
CASES = {f"{key}-{case}": (key, model, kind, estimate, reserve, prompt)
         for key, (model, kind, estimate, reserve) in MODELS.items()
         for case, prompt in (IMAGES if kind == "image" else VIDEOS).items()}


class PilotError(Exception):
    def __init__(self, code, status=400):
        self.code, self.status, self.cost = code, status, None


class PilotStore:
    def __init__(self, db, clock=time.time):
        self.db, self.clock = db, clock

    def initialize(self):
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            cur.execute("""CREATE TABLE IF NOT EXISTS velia_media_pilot_v1 (
                case_id TEXT PRIMARY KEY, owner TEXT NOT NULL, reserved INTEGER NOT NULL,
                actual INTEGER, state TEXT NOT NULL, created BIGINT NOT NULL, elapsed_ms INTEGER,
                error TEXT)""")
            conn.commit()

    def reserve(self, user, case_id):
        if case_id not in CASES:
            raise PilotError("invalid_case")
        _, _, _, _, units, _ = CASES[case_id]
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            if self.db.sqlite_path is not None:
                cur.execute("BEGIN IMMEDIATE")
            else:
                cur.execute("SELECT pg_advisory_xact_lock(%s)", (5200173267557462117,))
            self.db.execute(cur, "SELECT 1 FROM velia_media_pilot_v1 WHERE case_id=?", (case_id,))
            if cur.fetchone():
                raise PilotError("case_already_used", 409)
            # All reservations, including timeouts and failures, remain permanently counted.
            cur.execute("SELECT COALESCE(SUM(reserved),0), COUNT(CASE WHEN actual>reserved THEN 1 END) FROM velia_media_pilot_v1")
            spent, exceeded = cur.fetchone()
            if exceeded or spent + units > LIMIT:
                raise PilotError("budget_closed", 429)
            self.db.execute(cur, "SELECT 1 FROM velia_media_pilot_v1 WHERE state='running' AND created>?", (int(self.clock())-240,))
            if cur.fetchone():
                raise PilotError("pilot_busy", 409)
            self.db.execute(cur, """INSERT INTO velia_media_pilot_v1
                (case_id,owner,reserved,state,created) VALUES (?,?,?,?,?)""",
                (case_id, self.db.owner(user), units, "running", int(self.clock())))
            conn.commit()

    def finish(self, user, case_id, state, actual, elapsed, error=None):
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            self.db.execute(cur, """UPDATE velia_media_pilot_v1 SET state=?,actual=?,elapsed_ms=?,error=?
                WHERE case_id=? AND owner=? AND state='running'""",
                (state, actual, elapsed, error, case_id, self.db.owner(user)))
            conn.commit()

    def state(self, user):
        with closing(self.db.connect()) as conn, closing(conn.cursor()) as cur:
            cur.execute("SELECT COALESCE(SUM(reserved),0),COUNT(CASE WHEN actual>reserved THEN 1 END) FROM velia_media_pilot_v1")
            reserved, exceeded = cur.fetchone()
            self.db.execute(cur, """SELECT case_id,state,reserved,actual,elapsed_ms,error,created
                FROM velia_media_pilot_v1 WHERE owner=? ORDER BY case_id""", (self.db.owner(user),))
            rows = cur.fetchall()
        jobs = [{"id":i, "state":"uncertain" if s=="running" and c<=int(self.clock())-240 else s,
                 "reserved":r, "actual":a, "elapsed_ms":e, "error":err}
                for i,s,r,a,e,err,c in rows]
        return {"limit":LIMIT, "reserved":reserved, "budget_closed":bool(exceeded), "jobs":jobs}


def actual_cost(output):
    value = output.get("inference_status", {}).get("cost") if isinstance(output.get("inference_status"), dict) else None
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or amount < 0 or amount > 1000:
            return None
        return int((amount * 1_000_000).to_integral_value(rounding="ROUND_CEILING"))
    except (InvalidOperation, ValueError, OverflowError):
        return None


async def bounded(response, limit):
    if response.status != 200 or (response.content_length is not None and response.content_length > limit):
        raise PilotError(f"provider_http_{response.status}" if response.status != 200 else "output_too_large", 502)
    data = bytearray()
    async for chunk in response.content.iter_chunked(65536):
        data.extend(chunk)
        if len(data) > limit:
            raise PilotError("output_too_large", 502)
    return bytes(data)


def image_data(value):
    if not isinstance(value, str):
        raise PilotError("invalid_image", 502)
    if value.startswith("data:"):
        prefix, sep, value = value.partition(",")
        if not sep or prefix not in {"data:image/png;base64","data:image/jpeg;base64","data:image/webp;base64"}:
            raise PilotError("invalid_image", 502)
    if len(value) > MAX_IMAGE * 4 // 3 + 4:
        raise PilotError("output_too_large", 502)
    try:
        raw = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        raise PilotError("invalid_image", 502)
    if len(raw) > MAX_IMAGE:
        raise PilotError("output_too_large", 502)
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return raw, "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return raw, "image/jpeg"
    if raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
        return raw, "image/webp"
    raise PilotError("invalid_image", 502)


def safe_video_url(value):
    if not isinstance(value,str) or len(value)>4096 or any(x.isspace() or ord(x)<32 or x=="\\" for x in value):
        raise PilotError("invalid_video_url",502)
    # Official provider result only. No redirects or arbitrary hosts, and no credential
    # forwarding to partner URLs. The provider's undocumented paths fail closed.
    if value.startswith("/model/inference/") and not value.startswith("//"):
        value=API+value
    try:
        p=urlsplit(value)
        allowed=(p.hostname=="api.deepinfra.com" and p.path.startswith("/model/inference/")) or (
            p.hostname=="api.pruna.ai" and p.path.startswith("/v1/predictions/delivery/"))
        if p.scheme=="https" and allowed and p.port in (443,None) and p.username is None and p.password is None and not p.fragment and p.path.lower().endswith(".mp4") and not re.search(r"(^|/)\.\.?(/|$)|%2e|%2f|%5c",p.path,re.I):
            return value
    except ValueError:
        pass
    raise PilotError("invalid_video_url",502)


class DeepInfraPilot:
    def __init__(self, client, key):
        self.client, self.key = client, key

    async def generate(self, case_id):
        key,model,kind,_,_,prompt=CASES[case_id]
        if key=="pimage":
            # Exact public OpenAI Images example; no editing/extra references or arbitrary options.
            path="/v1/openai/images/generations"
            payload={"model":model,"prompt":prompt,"size":"1024x1024","n":1}
        else:
            path="/v1/inference/"+model
            payload={"prompt":prompt}
            if key=="ming":
                payload.update(aspect_ratio="1:1",resolution="1K",num_inference_steps=12,guidance_scale=1.0,seed=42)
            elif key=="fastwan":
                payload.update(seconds=5,resolution="720p",orientation="landscape",seed=42)
            else:
                payload.update(duration=5,resolution="720p",fps=24,aspect_ratio="16:9",draft=False,save_audio=False,prompt_upsampling=False,seed=42)
        async with self.client.post(API+path,json=payload,allow_redirects=False,
            headers={"Authorization":"Bearer "+self.key}) as response:
            output=json.loads(await bounded(response,MAX_JSON))
        if not isinstance(output,dict) or output.get("error"):
            raise PilotError("invalid_provider_response",502)
        cost=actual_cost(output)
        try:
            if cost is not None and cost > CASES[case_id][4]:
                raise PilotError("provider_price_exceeded",502)
            if kind=="image":
                if key=="pimage":
                    rows=output.get("data")
                    value=rows[0].get("b64_json") if isinstance(rows,list) and len(rows)==1 and isinstance(rows[0],dict) else None
                else:
                    rows=output.get("images")
                    if any(x is True for x in (output.get("nsfw_content_detected") or [])):
                        raise PilotError("provider_blocked",502)
                    value=rows[0] if isinstance(rows,list) and len(rows)==1 else None
                raw,mime=image_data(value)
                return raw,mime,cost
            url=safe_video_url(output.get("video_url"))
            headers={"Authorization":"Bearer "+self.key} if urlsplit(url).hostname=="api.deepinfra.com" else {}
            async with self.client.get(url,headers=headers,allow_redirects=False) as response:
                video=await bounded(response,MAX_VIDEO)
            if len(video)<12 or video[4:8]!=b"ftyp":
                raise PilotError("invalid_video_file",502)
            return video,"video/mp4",cost
        except PilotError as exc:
            exc.cost=cost
            raise
        except (ClientError,TimeoutError,ValueError,TypeError,KeyError,AttributeError):
            exc=PilotError("provider_result_unavailable",502)
            exc.cost=cost
            raise exc


def page(nonce):
    return """<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>VELIA Media Lab</title><style>body{font:15px system-ui;background:#11151e;color:#eef1f7;margin:auto;max-width:1050px;padding:18px}a{color:#a4d2ff}h1{font-size:26px}header,section,article{border:1px solid #343d4a;background:#191f2a;padding:15px;border-radius:14px;margin-bottom:14px}small,p{color:#bac5d7}button{background:#334568;border:0;border-radius:9px;padding:11px;color:#fff;font:inherit;cursor:pointer}button:disabled{opacity:.45;cursor:default}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:12px}img,video{max-width:100%;border-radius:10px;display:block;margin:10px 0}output{display:block;margin:10px 0}b{color:#b9e4cf}</style>
<a href="/">← Велия</a><h1>VELIA Media Lab</h1><header>Закрытый тест · только владелец<p>12 фиксированных тестов. Лимит резервов $2; не повторяем запросы даже при ошибках. Цены ориентировочные; лимит резервов приложения не заменяет лимит платежей у провайдера. Фактическую стоимость показывает API, если вернул её. Никаких личных фотографий, произвольных промптов или фоновых генераций. Сохраняй результаты до обновления страницы.</p><output id="status" role="status">Загрузка…</output></header>
<section><h2>Фото и видео: сравнение на одинаковых заданиях</h2><div class="grid" id="cases"></div></section>
<section><h2>Музыка — расчёт, без генерации</h2><p>ACE-Step 1.5 XL: $0.001/сек, 30 сек = $0.03, 60 сек = $0.06, 180 сек = $0.18. У fal ACE-Step — $0.0002/сек, другие версия и условия. MiniMax Music 2.0 через fal — $0.03 за генерацию, длительность может отличаться. Качество не проверено. Для запуска музыки потребуется отдельная квалификация прав и тарифа.</p></section>
<script nonce="NONCE">
const api='/web-api/v1/media-pilot',status=document.getElementById('status'),root=document.getElementById('cases'),cards=new Map();let busy=false,ready=false,closed=false,rows={};
const el=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n};
const usd=n=>'$'+(n/1000000).toFixed(4);
function controls(){for(const [id,c] of cards){const j=rows[id];c.button.disabled=busy||!ready||closed||Boolean(j);c.info.textContent=j?j.state+' · резерв '+usd(j.reserved)+(j.actual===null?' · факт неизвестен':' · API '+usd(j.actual))+(j.elapsed_ms===null?'':' · '+(j.elapsed_ms/1000).toFixed(1)+' с')+(j.error?' · '+j.error:''):'Оценка '+usd(c.data.estimate)+' · резерв '+usd(c.data.reserve);}}
async function refresh(){const r=await fetch(api,{cache:'no-store'});if(!r.ok)throw Error('Нет доступа или хранилище недоступно');const d=await r.json();ready=d.available===true;closed=d.budget_closed===true;rows=Object.fromEntries(d.jobs.map(j=>[j.id,j]));status.textContent='Зарезервировано '+usd(d.reserved)+' из '+usd(d.limit)+(ready?'':' · API/хранилище недоступно')+(closed?' · бюджет закрыт':'');for(const t of d.cases){if(cards.has(t.id))continue;const card=el('article'),title=el('h3',t.model),desc=el('p',t.prompt),info=el('output'),button=el('button','Запустить 1 тест'),result=el('div');card.append(title,desc,info,button,result);root.append(card);cards.set(t.id,{button,info,result,data:t});button.onclick=()=>run(t.id)}controls();}
async function run(id){if(busy||!ready||closed||rows[id])return;busy=true;controls();status.textContent='Генерация…';const c=cards.get(id);try{const r=await fetch(api,{method:'POST',headers:{'Content-Type':'application/json','X-Velia-Request':'1'},body:JSON.stringify({case_id:id})});if(!r.ok){const e=await r.json().catch(()=>({}));throw Error(e.error||'Запрос не завершён')}const blob=await r.blob();const type=blob.type;if(!['image/png','image/jpeg','image/webp','video/mp4'].includes(type))throw Error('Неизвестный формат');const url=URL.createObjectURL(blob),m=el(type==='video/mp4'?'video':'img');m.src=url;if(type==='video/mp4'){m.controls=true;m.playsInline=true;m.muted=true;}else m.alt='Результат теста';const a=el('a','Скачать результат');a.href=url;a.download=id+'.'+(type==='video/mp4'?'mp4':type.split('/')[1]);c.result.replaceChildren(m,a);}catch(e){c.result.textContent=e.message;}finally{busy=false;try{await refresh()}catch(e){ready=false;status.textContent=e.message;controls()}}}
refresh().catch(e=>{status.textContent=e.message;ready=false;controls()});
</script></html>""".replace("NONCE",nonce)


def setup_media_pilot(app, *, db, owner_session, same_origin, provider=None):
    store=PilotStore(db) if db is not None else None
    # Existing credential is reused server-side only. No credential is exposed or copied.
    key=os.getenv("VELIA_FLASH_DEEPINFRA_API_KEY","").strip()
    ready=False

    async def lifecycle(_app):
        nonlocal ready,provider
        if store:
            try:
                await asyncio.to_thread(store.initialize)
                ready=True
            except Exception:
                LOG.error("VELIA_MEDIA_PILOT_STORAGE_UNAVAILABLE")
        async with ClientSession(timeout=ClientTimeout(total=175,connect=8,sock_read=150),cookie_jar=DummyCookieJar()) as client:
            if provider is None and key:
                provider=DeepInfraPilot(client,key)
            yield
    app.cleanup_ctx.append(lifecycle)

    async def auth(request):
        try:
            s=await owner_session(request)
        except AuthenticationUnavailable:
            raise PilotError("authentication_unavailable",503)
        if not s or s.owner_console is not True:
            raise PilotError("not_found",404)
        return s

    async def home(request):
        try:
            await auth(request)
        except PilotError as exc:
            return web.Response(status=exc.status,text="Not found",headers=HEADERS)
        nonce=secrets.token_urlsafe(24)
        return web.Response(text=page(nonce),content_type="text/html",headers={**HEADERS,
            "Content-Security-Policy":f"default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-{nonce}'; connect-src 'self'; img-src blob:; media-src blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"})

    async def route(request):
        try:
            s=await auth(request)
            if not ready:
                raise PilotError("storage_unavailable",503)
            if request.method=="GET":
                result=await asyncio.to_thread(store.state,s.user_id)
                result.update(available=provider is not None,cases=[{"id":i,"model":m,"kind":k,"estimate":e,"reserve":r,"prompt":p}
                    for i,(_,m,k,e,r,p) in CASES.items()])
                return web.json_response(result,headers=HEADERS)
            if not same_origin(request):
                raise PilotError("invalid_origin",403)
            if provider is None:
                raise PilotError("provider_unavailable",503)
            data=await request.clone(client_max_size=1024).json()
            if not isinstance(data,dict) or set(data)!={"case_id"} or not isinstance(data["case_id"],str) or data["case_id"] not in CASES:
                raise PilotError("invalid_case")
            case_id=data["case_id"]
            await asyncio.to_thread(store.reserve,s.user_id,case_id)
            start=time.monotonic();state="uncertain";cost=None;error="request_interrupted"
            try:
                raw,mime,cost=await asyncio.wait_for(provider.generate(case_id),210)
                state="ready";error=None
                return web.Response(body=raw,content_type=mime,headers=HEADERS)
            except PilotError as exc:
                state="failed";error=exc.code;cost=exc.cost;raise
            except (ClientError,TimeoutError,ValueError,TypeError,KeyError,AttributeError):
                error="provider_result_unavailable"
                raise PilotError(error,502)
            finally:
                # Reserve stays charged even if the client disconnects or settlement fails.
                try:
                    await asyncio.shield(asyncio.to_thread(store.finish,s.user_id,case_id,state,cost,int((time.monotonic()-start)*1000),error))
                except Exception:
                    LOG.error("VELIA_MEDIA_PILOT_SETTLEMENT_UNAVAILABLE")
        except PilotError as exc:
            return web.json_response({"error":exc.code},status=exc.status,headers=HEADERS)
        except (ValueError,TypeError,web.HTTPRequestEntityTooLarge):
            return web.json_response({"error":"invalid_request"},status=400,headers=HEADERS)
        except Exception:
            LOG.error("VELIA_MEDIA_PILOT_INTERNAL")
            return web.json_response({"error":"pilot_unavailable"},status=503,headers=HEADERS)
    app.router.add_get("/media-lab",home)
    app.router.add_get(PATH,route)
    app.router.add_post(PATH,route)
