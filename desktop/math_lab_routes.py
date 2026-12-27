"""Owner-only UI and durable, budget-bounded research endpoints."""
import asyncio
import html
import io
import json
import os
import secrets
from aiohttp import web
from desktop.math_scientific_report import scientific_report
from desktop.math_lab import BRAND, ACTIVE, LabError, LabStore, check, report, run_session, lean_candidate, lean_certificates

HEADERS={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','X-Frame-Options':'DENY'}
ROOT='/math-lab'
API='/web-api/v1/math-lab'


def pdf_bytes(job):
    from pathlib import Path
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
    from xml.sax.saxutils import escape
    folder=Path('/usr/share/fonts/truetype/dejavu')
    for name,file in [('VeliaMath','DejaVuSans.ttf'),('VeliaMathBold','DejaVuSans-Bold.ttf')]:
        if name not in pdfmetrics.getRegisteredFontNames():pdfmetrics.registerFont(TTFont(name,str(folder/file)))
    normal=ParagraphStyle('Body',fontName='VeliaMath',fontSize=10,leading=15,spaceAfter=7,splitLongWords=True)
    title=ParagraphStyle('Title',fontName='VeliaMathBold',fontSize=20,leading=26,spaceAfter=20,textColor=colors.HexColor('#233569'))
    section=ParagraphStyle('Section',parent=normal,fontName='VeliaMathBold',fontSize=13,leading=18,textColor=colors.HexColor('#233569'))
    flow=[]
    for line in scientific_report(job).splitlines():
        if not line.strip():continue
        line=''.join(c for c in line if c=='\t' or ord(c)>=32)
        style=title if line.startswith('# ') else section if line.startswith('## ') or line.startswith('### ') else normal
        flow.append(Paragraph(escape(line.lstrip('# ') if style is not normal else line),style))
    def footer(canvas,doc):
        canvas.setFont('VeliaMath',8);canvas.setFillColor(colors.HexColor('#5b647a'));canvas.drawString(44,30,BRAND);canvas.drawRightString(A4[0]-44,30,str(doc.page))
    buf=io.BytesIO();SimpleDocTemplate(buf,pagesize=A4,leftMargin=44,rightMargin=44,topMargin=45,bottomMargin=48,title=BRAND,author='Siarhei Dudkin').build(flow,onFirstPage=footer,onLaterPages=footer);return buf.getvalue()


def page(nonce,enabled):
    return r'''<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Velia Math Labs</title><style>
:root{color-scheme:dark;font-family:system-ui,sans-serif;background:#10121b;color:#f1f1f7}body{margin:0 auto;max-width:980px;padding:20px 16px 60px}a{color:#b1bfff}h1{margin:12px 0 4px;letter-spacing:-.035em;font-size:clamp(28px,6vw,45px)}p,small{color:#b8bbce}header{margin:20px 0 22px}.badge{font-size:12px;color:#c4caff;border:1px solid #414c76;padding:5px 10px;border-radius:99px}.card{background:#191c2a;border:1px solid #30364b;border-radius:18px;padding:18px;margin:16px 0}textarea,input,select,button{font:inherit;border:1px solid #41485e;border-radius:10px;padding:10px;background:#131623;color:inherit;box-sizing:border-box;min-width:0}select{max-width:100%;width:100%;margin:6px 0}textarea,input[type=text]{width:100%;margin:6px 0 12px}textarea{min-height:130px;resize:vertical}label{display:block}.row{display:flex;flex-wrap:wrap;gap:10px;margin:10px 0;align-items:center}.row label{flex:1;min-width:115px}.row input,.row select{width:100%}button{cursor:pointer}button.primary{background:#5b64d8;border-color:#7c83f1}button:disabled{opacity:.45;cursor:not-allowed}h2{font-size:19px;margin:0 0 12px;overflow-wrap:anywhere}.state{color:#c6cdff}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#131623;border-radius:10px;padding:13px;font:inherit;line-height:1.55}details{margin:15px 0}summary{cursor:pointer;color:#c4ccff}progress{width:100%;accent-color:#929afa}#error{color:#ffb7b7;min-height:1.3em}[hidden]{display:none!important}.fine{font-size:13px;line-height:1.5}.notice{color:#ffe0a2}nav a{display:inline-block;margin-right:15px}button.small{font-size:14px;padding:8px 12px}
</style></head><body><nav><a href="/">← Велия</a><a href="/admin/owner">Админка</a></nav><header><span class="badge">ПРИВАТНАЯ ЛАБОРАТОРИЯ · OWNER ONLY</span><h1>Velia Math Labs</h1><p>Siarhei Dudkin · математические исследования</p></header>
<section class="card"><h2>Новое исследование</h2><p>Введи задачу, либо выбери <a href="https://github.com/google-deepmind/formal-conjectures" rel="noopener noreferrer" target="_blank">открытую гипотезу</a>. Сначала план, затем отдельное подтверждение запуска.</p><form id="new"><label>Режим<select id="mode"><option value="research">Исследование открытой задачи</option><option value="identity">Точная проверка полиномиального тождества</option><option value="collatz9">Althöfer Prize 2 · 9n+1</option></select></label><label id="question-label">Математическое утверждение<textarea id="question" maxlength="4000" placeholder="Сформулируй гипотезу полностью, с условиями…"></textarea></label><div id="collatz9" hidden><p class="fine">Фиксированная задача: из 1 по правилу 9n+1 с делением на максимальную степень двойки. Велия сначала проверит 4096 шагов точной арифметикой и применит строгую лемму о повторениях, обратные переходы, поиск достижимости и индуктивных инвариантов. <a href="https://althofer.de/collatz-prizes.html" target="_blank" rel="noopener noreferrer">Условие приза</a>. Конечная проверка не доказывает бесконечную расходимость.</p></div><div id="identity" hidden><p class="fine">Точное равенство для рациональных коэффициентов, переменные x, y, z, t. Операции + − * / (на ненулевую константу), ^.</p><label>Левая часть<input type="text" id="left" maxlength="500" placeholder="(x+y)^2"></label><label>Правая часть<input type="text" id="right" maxlength="500" placeholder="x^2+2*x*y+y^2"></label></div><label>Публичный запрос для поиска (необязательно)<input type="text" id="query" maxlength="200" placeholder="Например: Collatz conjecture survey"></label><div class="row"><label>Лимит запросов ИИ<select id="calls"><option>6</option><option>8</option><option>12</option></select></label><label>Лимит активного времени<select id="minutes"><option>10</option><option>30</option><option>60</option></select></label></div><p class="fine">Планировщик делает до двух попыток с разными моделями в пределах общего лимита. Остальные запросы только после запуска. Это предел сессии, не прогноз решения. Текст передаётся настроенным поставщикам ИИ; публичный запрос отдельно отправляется в поиск. Пауза/остановка прекращают новые вызовы, начатый вызов может уже быть тарифицирован. Lean автоматически проверяет поддерживаемые целочисленные леммы, поиск контрпримеров использует точную арифметику. Остальные формулы и общая гипотеза не считаются доказанными. Перед итогом выделяется отдельный этап критики.</p><button class="primary" id="create">Подготовить план</button></form><p id="error" role="alert"></p></section><section><h2>Мои исследования</h2><div id="jobs"></div></section><script nonce="''' + nonce + r'''">
const $=id=>document.getElementById(id),api='/web-api/v1/math-lab',stateLabels={draft:'Черновик',planning:'Создание плана',planned:'План готов',running:'Исследование',paused:'Пауза',completed:'Сессия завершена',cancelled:'Остановлено',interrupted:'Прервано',failed:'Ошибка'};const enabled='''+('true' if enabled else 'false')+r''';
const el=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n};
let openDetails=new Set(),busy=false,requestId=null,lastCreate=null;
async function req(path='',body){const r=await fetch(api+path,{credentials:'same-origin',cache:'no-store',...(body!==undefined?{method:'POST',headers:{'Content-Type':'application/json','X-Velia-Request':'1'},body:JSON.stringify(body)}:{})});if(!r.ok){let v;try{v=await r.json()}catch{}throw Error(v?.error||'HTTP '+r.status)}return r.json()}
function control(card,j,action,label){const b=el('button',label);b.className='small';b.onclick=async()=>{b.disabled=true;try{await req('/'+j.id+'/'+action,{});await refresh()}catch(e){$('error').textContent=e.message;b.disabled=false}};card.append(b);return b}
function render(data){document.querySelectorAll('#jobs details[open]').forEach(d=>openDetails.add(d.dataset.key));const target=$('jobs');target.replaceChildren();if(!data.jobs.length)target.append(el('p','Пока исследований нет.'));for(const j of data.jobs){const card=el('article');card.className='card';card.append(el('h2',j.question));const status=el('p',`${stateLabels[j.status]||j.status} · ${j.used}/${j.max_calls} попыток · ${Math.floor(j.seconds_used/60)} мин`);status.className='state';card.append(status);card.append(el('small','Оценка подтверждённых расходов ИИ: $'+Number(j.estimated_cost_usd||0).toFixed(6)+' (без неизвестных/прерванных вызовов)'));const p=el('progress');p.max=j.max_calls;p.value=j.used;card.append(p);if(j.notice){const n=el('p',j.notice);n.className='notice';card.append(n)}const v=j.verification?.status;card.append(el('p',v==='verified_identity'?'✓ Точное полиномиальное тождество доказано':v==='disproved_identity'?'✗ Точное полиномиальное тождество опровергнуто':v==='disproved_orbit'?'✗ Найдено точное повторение на заданной орбите':j.mode==='collatz9'?'Точная проверка: '+j.verification.finite_computation.steps_checked+' шагов, повторений не найдено. Периоды 1–6 проверены отдельно. Бесконечное утверждение не доказано.':'Формальная проверка общего утверждения ещё не выполнена'));if(j.verification?.cycle_search){const c=j.verification.cycle_search;card.append(el('p','Точный поиск: '+(c.excluded_through?'исключены наименьшие периоды 1–'+c.excluded_through:'непрерывный диапазон пока не исключён')+'; проверено '+c.candidates_checked+' кандидатов. Бесконечное утверждение не доказано.'))}if(j.verification?.growth_profile?.steps){const g=j.verification.growth_profile;card.append(el('p','Рост из 1: '+g.steps+' шагов, сумма показателей '+g.total_v+'; H=3t−V='+g.final_H+'. Конечный эксперимент, не доказательство.'))}if(j.verification?.history_profile?.status==='complete'){const h=j.verification.history_profile;card.append(el('p','История роста: '+h.guard_checks+' проверок динамического барьера, '+h.pair_checked+' абстрактных пар. Бесконечное утверждение не доказано.'))}if(j.verification?.lean_growth){card.append(el('p','Условная оценка роста: '+(j.verification.lean_growth.status==='lean_verified'?'подтверждена при V≤3t+C; сама граница ещё не доказана':'не подтверждена')))}if(j.verification?.lean_word){card.append(el('p','Достаточность слова: '+(j.verification.lean_word.status==='lean_verified'?'подтверждена':'не подтверждена')))}if(j.verification?.lean_chain){card.append(el('p','Общая лемма цепочки: '+(j.verification.lean_chain.status==='lean_verified'?'подтверждена':'не подтверждена')))}if(j.verification?.invariant_search){const i=j.verification.invariant_search;card.append(el('p','Инварианты: '+(i.status==='complete'?i.moduli_checked+' модулей · '+i.edges_checked+' переходов · '+i.strict_invariants+' строгих остаточных инвариантов.':'проверка не завершена.')))}if(j.verification?.inverse_search){const i=j.verification.inverse_search;card.append(el('p',i.status==='complete'?'Обратный поиск: '+i.edges_checked+' переходов, глубина '+i.depth_limit+'; только ограниченная достижимость.':'Обратный поиск не завершён.'))}if(j.verification?.lean_inverse){card.append(el('p','Обратные классы Lean: '+(j.verification.lean_inverse.status==='lean_verified'?'подтверждены':'не подтверждены')))}if(j.verification?.lean_extrema){card.append(el('p','Символьная лемма Lean: '+(j.verification.lean_extrema.status==='lean_verified'?'подтверждена для всех натуральных переменных':'не подтверждена')))}if(j.verification?.lean_control){const lc=j.verification.lean_control;card.append(el('p','Контроль Lean (конечный факт): '+(lc.status==='lean_verified'?'подтверждён':'не подтверждён: '+lc.status)))}const audits=j.history.flatMap(h=>h.claim_audit?.claims||[]);if(j.history.some(h=>h.claim_audit)){const confirmed=audits.filter(c=>c.status==='lean_verified').length,rejected=audits.filter(c=>c.status==='counterexample').length;card.append(el('p','Машинная проверка: '+confirmed+' подтверждено Lean · '+rejected+' контрпримеров · '+(audits.length-confirmed-rejected)+' не проверено. Остальные рассуждения не подтверждены.'))}const buttons=el('div');buttons.className='row';if(['planning','running'].includes(j.status)){control(buttons,j,'pause','Пауза');control(buttons,j,'stop','Остановить')}else if(['draft','planned','paused','failed','interrupted'].includes(j.status)){if(j.used<j.max_calls&&j.seconds_used<j.minutes*60)control(buttons,j,j.plan?'run':'plan',j.plan?'Запустить / продолжить':'Подготовить план');control(buttons,j,'stop','Остановить')}if(!['planning','running'].includes(j.status)){if(j.mode==='research'&&/9\s*\*?\s*n\s*\+\s*1/i.test(j.question)){const preset=el('button','Новый запуск 9n+1 с проверкой');preset.className='small';preset.onclick=()=>{$('mode').value='collatz9';$('mode').onchange();$('query').value=j.public_query||'';$('new').scrollIntoView({behavior:'smooth',block:'start'})};buttons.append(preset)}const a=el('a','PDF отчёт');a.href=api+'/'+j.id+'/pdf';buttons.append(a);if(j.verification?.lean_control?.certificate||j.verification?.lean_extrema?.certificate||j.verification?.lean_inverse?.certificate||j.verification?.lean_chain?.certificate||j.verification?.lean_word?.certificate||j.verification?.lean_pair?.certificate||j.verification?.lean_growth?.certificate||j.verification?.lean_history?.certificate||audits.some(c=>c.certificate)){const verified=el('a','Lean: проверенные леммы');verified.href=api+'/'+j.id+'/certificates';buttons.append(verified)}if(j.history.some(h=>['solver','synthesis'].includes(h.role)&&/```lean/i.test(h.text))){const candidate=el('a','Lean (кандидат)');candidate.href=api+'/'+j.id+'/lean';buttons.append(candidate)}const del=control(buttons,j,'delete','Удалить');del.onclick=async()=>{if(!confirm('Удалить сохранённое исследование?'))return;try{await req('/'+j.id+'/delete',{});await refresh()}catch(e){$('error').textContent=e.message}}}card.append(buttons);for(const [heading,text,key] of [['План',j.plan,'plan'],['Материалы поиска',j.sources.map(s=>s.title+'\n'+s.url+'\n'+s.excerpt).join('\n\n'),'sources'],['Журнал',j.history.map(h=>h.role+' · '+h.route+'\n'+h.text).join('\n\n'),'history'],['Ошибки вызовов',(j.attempt_errors||[]).map(h=>h.role+' · '+h.route+' · '+h.code).join('\n'),'errors'],['Машинная проверка лемм',audits.length?JSON.stringify(audits.map(({certificate,...c})=>c),null,2):'','claims'],['Проверка исторических потенциалов',JSON.stringify(j.history.flatMap(h=>h.history_audit?.claims||[]),null,2),'history-check'],['Проверка гипотез роста',JSON.stringify(j.history.flatMap(h=>h.growth_audit?.claims||[]),null,2),'growth'],['Результат точной проверки',JSON.stringify(j.verification,null,2),'check']]){if(!text)continue;const d=el('details');d.dataset.key=j.id+key;d.open=openDetails.has(d.dataset.key);d.ontoggle=()=>{if(d.open)openDetails.add(d.dataset.key);else openDetails.delete(d.dataset.key)};d.append(el('summary',heading),el('pre',text));card.append(d)}target.append(card)}}
async function refresh(){if(busy)return;busy=true;try{const data=await req();render(data);$('create').disabled=!enabled||data.jobs.some(j=>['planning','running'].includes(j.status));}catch(e){$('error').textContent='Лаборатория недоступна: '+e.message;$('create').disabled=true; $('jobs').replaceChildren()}finally{busy=false}}
$('mode').onchange=()=>{const x=$('mode').value==='identity',c=$('mode').value==='collatz9';$('identity').hidden=!x;$('collatz9').hidden=!c;$('question-label').hidden=x||c;$('create').textContent=x?'Проверить без ИИ':'Подготовить план'};$('new').onsubmit=async e=>{e.preventDefault();$('create').disabled=true;$('error').textContent='';try{const mode=$('mode').value;const data={question:mode==='identity'?'identity':mode==='collatz9'?'Althöfer Prize 2':$('question').value,mode,left:mode==='identity'?$('left').value:'',right:mode==='identity'?$('right').value:'',public_query:$('query').value,calls:Number($('calls').value),minutes:Number($('minutes').value)};const fingerprint=JSON.stringify(data);if(lastCreate!==fingerprint){requestId=crypto.randomUUID();lastCreate=fingerprint}const r=await req('',{...data,request_id:requestId});if(mode!=='identity')await req('/'+r.job.id+'/plan',{});requestId=null;lastCreate=null;$('question').value='';await refresh()}catch(e){$('error').textContent=e.message;$('create').disabled=false}};if(!enabled)$('error').textContent='Хранилище или генерация пока не настроены.';refresh();setInterval(()=>{if(!document.hidden)refresh()},5000);
</script></body></html>'''


def setup_math_lab(app,*,owner_session,same_origin,session_identity,handlers,search=None,store=None,upstream=None,origin=''):
    dsn,key=os.getenv('VELIA_WEB_GUEST_DATABASE_URL'),os.getenv('VELIA_WEB_SESSION_KEY')
    if store is None and dsn and key:store=LabStore(dsn,session_key=key)
    raw_generate=handlers.get('generate_background');tasks={};guard=asyncio.Lock();ready=False
    async def lifecycle(_):
        nonlocal ready
        if store:
            try:
                await asyncio.to_thread(store.initialize);ready=True
            except Exception:
                ready=False  # A research feature must never block the main gateway.
        yield
        pending=list(tasks.values())
        for task in pending:task.cancel()
        if pending:await asyncio.gather(*pending,return_exceptions=True)
    app.cleanup_ctx.append(lifecycle)
    async def auth(request):
        s=await owner_session(request);check(s is not None and s.owner_console is True,'not_found',404);return s
    async def home(request):
        try:await auth(request)
        except LabError:return web.Response(status=404,text='Not found',headers=HEADERS)
        nonce=secrets.token_urlsafe(24);return web.Response(text=page(nonce,bool(ready and raw_generate)),content_type='text/html',headers={**HEADERS,'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-"+nonce+"'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"})
    async def generate(session,model,messages,**kw):
        reserve=handlers.get('reserve_background') or handlers.get('reserve');release=handlers.get('release_background') or handlers.get('release')
        check(reserve is not None and release is not None,'model_unavailable',503)
        check(reserve(session.user_id) is None,'model_busy',429)
        try:return await raw_generate(model,messages,**kw)
        finally:release(session.user_id)
    async def worker(s,j):
        await run_session(store,s.user_id,j,s,session_identity,lambda model,messages,**kw:generate(s,model,messages,**kw),search)
        # Fixed generic notification, no unpublished mathematical ideas in push.
        if upstream and origin:
            try:
                final=await asyncio.to_thread(store.detail,s.user_id,j['id'])
                if final['status'] not in {'planned','completed'}:return
                identity=await session_identity(s)
                if not identity or identity.get('owner_console') is not True:return
                import hashlib, uuid
                from datetime import datetime, timezone, timedelta
                due=datetime.now(timezone.utc)+timedelta(seconds=35)
                payload={'id':str(uuid.uuid5(uuid.UUID(j['id']),final['status'])),'account':hashlib.sha256((origin+':'+str(s.user_id)).encode()).hexdigest()[:24],
                    'title':'Velia Math Labs: '+('план готов' if final['status']=='planned' else 'исследовательский отчёт готов'),'timezone':'UTC',
                    'schedule':{'kind':'once','date':due.date().isoformat(),'time':due.strftime('%H:%M'),'second':due.second},'resource':None,'followup_minutes':0,'respect_quiet':True}
                await asyncio.wait_for(upstream('POST','/mobile-api/v1/pulse',token=s.access,data=payload),15)
            except Exception:pass
    async def handler(request):
        try:
            s=await auth(request);check(ready,'storage_unavailable',503)
            id=request.match_info.get('id');action=request.match_info.get('action');user=s.user_id
            if request.method=='POST':
                check(same_origin(request),'invalid_origin',403)
                data=await request.clone(client_max_size=16000).json();check(isinstance(data,dict))
                if id is None:j=await asyncio.to_thread(store.create,user,data);return web.json_response({'job':store.public(j)},headers=HEADERS,status=201)
                check(not data)
                async with guard:
                    if action=='delete':await asyncio.to_thread(store.delete,user,id);return web.json_response({'ok':True},headers=HEADERS)
                    if action in ('pause','stop'):
                        j=await asyncio.to_thread(store.control,user,id,'paused' if action=='pause' else 'cancelled');task=tasks.get((user,id))
                        if task:task.cancel()
                    elif action in ('plan','run'):
                        check(raw_generate is not None,'model_unavailable',503)
                        check(not any(not t.done() for t in tasks.values()),'lab_busy',409)
                        j=await asyncio.to_thread(store.claim,user,id,'planning' if action=='plan' else 'running')
                        s.background_jobs=getattr(s,'background_jobs',0)+1
                        task=asyncio.create_task(worker(s,j));k=(user,id);tasks[k]=task
                        def done(f):
                            s.background_jobs=max(0,getattr(s,'background_jobs',1)-1)
                            if tasks.get(k) is f:tasks.pop(k,None)
                            if not f.cancelled():f.exception()
                        task.add_done_callback(done)
                    else:raise LabError('not_found',404)
                return web.json_response({'job':store.public(j)},headers=HEADERS)
            if id is None:
                jobs=await asyncio.to_thread(store.list,user);return web.json_response({'jobs':[store.public(j) for j in jobs]},headers=HEADERS)
            j=await asyncio.to_thread(store.detail,user,id)
            if action=='lean':
                check(j['status'] not in ACTIVE,'lab_busy',409);candidate=lean_candidate(j);check(candidate is not None,'not_found',404)
                return web.Response(text=candidate,content_type='text/plain',headers={**HEADERS,'Content-Disposition':'attachment; filename="Velia-unverified-candidate.lean"'})
            if action=='certificates':
                check(j['status'] not in ACTIVE,'lab_busy',409);body=lean_certificates(j);check(body is not None,'not_found',404)
                return web.Response(text=body,content_type='text/plain',headers={**HEADERS,'Content-Disposition':'attachment; filename="Velia-checked-lemmas.lean"'})
            if action=='pdf':
                check(j['status'] not in ACTIVE,'lab_busy',409);body=await asyncio.to_thread(pdf_bytes,j)
                return web.Response(body=body,content_type='application/pdf',headers={**HEADERS,'Content-Disposition':'attachment; filename="Velia-Math-Labs.pdf"'})
            return web.json_response({'job':store.public(j)},headers=HEADERS)
        except LabError as e:return web.json_response({'error':e.code},status=e.status,headers=HEADERS)
        except (ValueError,TypeError,KeyError):return web.json_response({'error':'invalid_request'},status=400,headers=HEADERS)
        except Exception:return web.json_response({'error':'lab_unavailable'},status=503,headers=HEADERS)
    app.router.add_get(ROOT,home)
    app.router.add_get(API,handler);app.router.add_post(API,handler)
    app.router.add_get(API+'/{id}/{action:pdf|lean|certificates}',handler)
    app.router.add_post(API+'/{id}/{action}',handler)
