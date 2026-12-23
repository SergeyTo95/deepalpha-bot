"""VELIA product administration. The account authority, not the browser, grants access."""
import asyncio
import hashlib
import hmac
import html
import os
import uuid
from aiohttp import web

from db.database import get_connection
from services import velia_admin_control_service as control
from services.velia_admin_security_service import (
    is_admin_user, ensure_velia_admin_tables, insert_admin_audit,
)
from services.velia_mobile_auth_service import authenticate_access_token
from services.velia_mobile_commercial_service import commercial_state_for_user
from services.velia_creem_billing import BillingStore
from services.velia_owner_model_policy import read_policy, update_policy
from services import velia_flash_tiers as tiers
from services import velia_owner_charts as charts
from services import velia_owner_diagnostics as diagnostics

PREFIX = "/admin/owner"
SECTIONS = {"overview":"Обзор", "charts":"Графики", "users":"Пользователи", "models":"Модели",
            "payments":"Оплата", "product":"Разделы", "system":"Система", "diagnostics":"Диагностика", "audit":"Журнал"}
HEADERS = {"Cache-Control":"private, no-store", "Referrer-Policy":"no-referrer",
           "X-Content-Type-Options":"nosniff", "X-Frame-Options":"DENY",
           "Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"}


def e(x):
    return html.escape("Нет данных" if x is None else str(x), quote=True)


def csrf(token):
    return hmac.new(token.encode(), b"velia-owner-console-v1", hashlib.sha256).hexdigest()


async def identity(request):
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return None
    token = auth[7:]
    if not token or len(token) > 256:
        return None
    try:
        account = await asyncio.to_thread(authenticate_access_token, token)
    except Exception:
        raise web.HTTPServiceUnavailable(headers=HEADERS)
    if not account or not is_admin_user(account.get("user_id")):
        return None
    return int(account["user_id"]), csrf(token)


def card(label, value, hint=""):
    return f"<div class='card'><small>{e(label)}</small><strong>{e(value)}</strong><p>{e(hint)}</p></div>"


def table(labels, rows):
    head = "".join(f"<th>{e(label)}</th>" for label in labels)
    body = "".join("<tr>"+"".join(f"<td>{value}</td>" for value in row)+"</tr>" for row in rows)
    return f"<div class='table'><table><thead><tr>{head}</tr></thead><tbody>{body or '<tr><td>Нет записей</td></tr>'}</tbody></table></div>"


def page(section, body):
    nav = "".join(f"<a href='{PREFIX}/{key}' {'aria-current=page' if key==section else ''}>{e(label)}</a>" for key,label in SECTIONS.items())
    return web.Response(content_type="text/html", headers=HEADERS, text=f"""<!doctype html>
<html lang='ru'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>
<title>VELIA · Управление</title><style>
:root{{color-scheme:dark;--bg:#101118;--card:#191b25;--line:#2d3040;--muted:#a5abc0;--accent:#a9a0ff}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:#f7f7fb;font:15px/1.5 system-ui,sans-serif}}a{{color:var(--accent);text-decoration:none}}
header{{padding:20px 24px;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;gap:12px;align-items:center}}header b{{font-size:18px}}header small{{color:var(--muted)}}
.shell{{display:grid;grid-template-columns:210px minmax(0,1fr);max-width:1500px;margin:auto}}nav{{padding:16px 10px;display:flex;flex-direction:column;gap:6px}}nav a{{padding:12px;border-radius:10px;color:var(--muted)}}nav a[aria-current]{{background:#302c4a;color:white}}main{{padding:24px;min-width:0}}
h1{{font-size:26px;margin:0 0 8px}}h2{{font-size:18px;margin:24px 0 12px}}p{{color:var(--muted);margin:6px 0}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:12px;margin:18px 0}}
.card{{padding:16px;border:1px solid var(--line);background:var(--card);border-radius:14px;min-width:0}}.card strong{{font-size:24px;display:block;margin-top:8px;overflow-wrap:anywhere}}small{{color:var(--muted)}}.table{{overflow:auto;border:1px solid var(--line);border-radius:12px;margin:12px 0}}table{{width:100%;border-collapse:collapse;min-width:580px}}td,th{{padding:12px;border-bottom:1px solid var(--line);text-align:left;overflow-wrap:anywhere}}th{{color:var(--muted);background:var(--card)}}form{{display:flex;gap:8px;flex-wrap:wrap;align-items:center}}input,button,select{{font:inherit;border:1px solid var(--line);background:var(--card);color:white;border-radius:9px;padding:11px;max-width:100%}}button{{cursor:pointer;background:#51479c}}button:hover{{background:#675ab9}}label{{color:var(--muted)}}.tip{{border-left:3px solid var(--accent);padding:8px 12px;margin:12px 0}}
.charts{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}}.chart{{border:1px solid var(--line);background:var(--card);border-radius:14px;padding:14px;min-width:0}}.chart h2{{margin:0 0 6px}}.chart svg{{width:100%;height:auto;display:block}}.chart-scale{{display:flex;justify-content:space-between;gap:8px;color:var(--muted);font-size:12px;margin-top:12px}}.chart summary{{cursor:pointer;color:var(--accent);font-size:14px;padding:8px 0}}.chart-table{{max-height:230px}}.model-ranking{{margin-top:16px}}.rank-row{{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:5px 10px;margin:12px 0}}.rank-row span{{overflow-wrap:anywhere}}.rank-track{{grid-column:1/-1;background:#303344;border-radius:8px;height:8px;overflow:hidden}}.rank-track div{{height:100%;background:#a9a0ff;border-radius:8px}}.chart-table table{{min-width:0}}.periods{{display:flex;gap:8px;margin:16px 0}}.period{{padding:9px 12px;border:1px solid var(--line);border-radius:10px}}.period.selected{{background:#302c4a;color:white}}@media(max-width:900px){{.charts{{grid-template-columns:1fr}}}}
@media(max-width:740px){{header{{padding:14px}}.shell{{display:block}}nav{{position:sticky;top:0;z-index:1;background:var(--bg);flex-direction:row;overflow:auto;padding:8px 10px}}nav a{{white-space:nowrap}}main{{padding:15px}}.grid{{grid-template-columns:repeat(2,minmax(0,1fr))}}.card{{padding:13px}}.card strong{{font-size:21px}}}}
</style></head><body><header><div><b>VELIA · Управление</b><br><small>Защищённый раздел владельца</small></div><a href='/'>← В Велию</a></header>
<div class='shell'><nav>{nav}</nav><main><h1>{e(SECTIONS[section])}</h1>{body}</main></div></body></html>""")


def chat_coverage():
    conn=get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = '1500ms'")
            cur.execute("""SELECT COUNT(DISTINCT user_id),COUNT(*),COUNT(estimated_cost_usd)
                FROM velia_messages WHERE role='assistant'
                AND created_at >= NOW() - INTERVAL '24 hours'""")
            return tuple(int(x) for x in cur.fetchone())
    except Exception:
        return None,None,None
    finally:
        conn.close()

def snapshot():
    data = control.overview_snapshot()
    users, ai = data.get("users") or {}, data.get("ai") or {}
    active,total,measured=chat_coverage()
    return {"users":users.get("total"),"active":active,
            "requests":ai.get("requests_24h"),"cost":ai.get("estimated_cost_24h_usd") if measured else None,
            "coverage":f"{measured} из {total} ответов с известной стоимостью" if total is not None else "Нет данных об охвате",
            "latency":ai.get("avg_latency_24h_ms"),"errors":ai.get("error_rate_24h"),
            "status":data.get("velia_status")}


def overview():
    data = snapshot()
    items = [("Пользователи",data["users"],"Зарегистрированные аккаунты"),
             ("Пользователи чата / 24 ч",data["active"],"Уникальные ID в сохранённых ответах"),
             ("Запросы ИИ / 24 ч",data["requests"],"Учтённые вызовы"),
             ("Расход ИИ / 24 ч",data["cost"],"USD · "+data.get("coverage","оценка")),
             ("Задержка, мс",data["latency"],"Среднее за 24 ч"),
             ("Ошибки, %",data["errors"],"За 24 часа")]
    return "<p>Состояние: "+e(data["status"])+"</p><div class='grid'>"+"".join(card(*item) for item in items)+"</div><p><a href='/admin/owner/charts'>Открыть графики за 7, 30 или 90 дней</a>. Биллинг, пользователи и маршрутизация доступны в отдельных вкладках. Неизмеренные показатели не заменяются нулями.</p>"


def users(query, offset, key, owner):
    data = control.list_users(query=query,limit=25,offset=offset)
    rows = []
    for item in data.get("items", []):
        uid = int(item["user_id"])
        banned = bool(item.get("is_banned"))
        action = ""
        if uid != owner:
            action = f"""<form method='post' action='{PREFIX}/users/{uid}/ban'><input type='hidden' name='_csrf' value='{e(key)}'><input type='hidden' name='enabled' value='{0 if banned else 1}'><label><input type='checkbox' name='confirmed' value='yes' required> Подтвердить</label><button>{'Разблокировать' if banned else 'Заблокировать'}</button></form>"""
        rows.append((f"<a href='{PREFIX}/users/{uid}'>{e(uid)}</a>",e(item.get("username") or item.get("first_name") or "—"),e(item.get("token_balance")),
                     "Заблокирован" if banned else "Активен",action))
    nav = "" if query else f"<p><a href='{PREFIX}/users?offset={max(0,offset-25)}'>Назад</a> · <a href='{PREFIX}/users?offset={offset+25}'>Далее</a></p>"
    return f"<p>Всего: {e(data.get('total'))}. Содержимое частных чатов не показывается.</p><form><input name='q' maxlength='120' value='{e(query)}' placeholder='ID, имя или username'><button>Найти</button></form>"+table(["ID","Аккаунт","Токены","Статус","Управление"],rows)+nav



def account_detail(uid,key):
    # Do not call the legacy user_detail helper: it loads private analysis text.
    from db.database import get_user
    raw=get_user(uid)
    if not raw:
        raise web.HTTPNotFound(headers=HEADERS)
    commercial=commercial_state_for_user(uid)
    if not commercial.get("ok"):
        raise RuntimeError("account unavailable")
    account=commercial["account"]
    creem=BillingStore().state(uid)
    balance=int(account["credits"])
    return f"<h2>Аккаунт {e(uid)}</h2><div class='grid'>"+card("Токены",balance)+card("Мобильный тариф",account.get("plan_code"))+card("Веб-тариф",creem.get("plan_code"))+"</div>"+f'''
    <p>Изменение баланса не оформляет оплату или подписку. При изменении суммы пользователем после открытия формы операция будет отклонена.</p>
    <form method='post' action='{PREFIX}/users/{uid}/balance'>
    <input type='hidden' name='_csrf' value='{e(key)}'><input type='hidden' name='expected' value='{balance}'>
    <label>Новый баланс <input name='amount' type='number' min='0' max='1000000000' value='{balance}' required></label>
    <label><input type='checkbox' name='confirmed' value='yes' required> Подтверждаю изменение</label><button>Сохранить баланс</button></form>
    <p><a href='{PREFIX}/users'>← К списку пользователей</a></p>'''


def set_balance(owner,uid,expected,amount,rid):
    if not is_admin_user(owner) or uid<=0 or not 0<=amount<=1_000_000_000 or expected<0:
        raise ValueError("invalid balance")
    ensure_velia_admin_tables()
    conn=get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT token_balance FROM users WHERE user_id=%s FOR UPDATE",(uid,))
            row=cur.fetchone()
            if not row or int(row[0] or 0)!=expected:
                return False
            if amount!=expected:
                cur.execute("UPDATE users SET token_balance=%s,updated_at=NOW()::text WHERE user_id=%s",(amount,uid))
                insert_admin_audit(cur,admin_user_id=owner,action="owner.balance",target_type="user",target_id=str(uid),
                    request_id=rid,before={"credits":expected},after={"credits":amount},source="owner_console")
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def models(key):
    try:
        policy = read_policy()
    except Exception:
        policy = None
    enabled = tiers.enabled()
    public = os.getenv("VELIA_FLASH_TIER_PUBLIC_ENABLED","").strip()=="1"
    scope = "Отключено" if not enabled else ("Все пользователи" if public else "Только разрешённые QA-диалоги")
    parts = [f"<p class='tip'>Новая маршрутизация Flash: {e(scope)}. Это настройка допуска, не результат живого запроса. Изменение в этой вкладке не включает публичный запуск.</p>"]
    for route, plan, title, label in (("qwen","free","Qwen3.5 Flash","Free"),("luna","plus","GPT-6 Luna","Plus / Pro / Max")):
        configured = tiers.configuration(plan) is not None
        active = policy and policy.get(route) is True
        state = "Недоступно" if policy is None else ("Основная" if active else "Резервный маршрут")
        form = ""
        if policy is not None:
            form = f"""<form method='post' action='{PREFIX}/models/{route}'><input type='hidden' name='_csrf' value='{e(key)}'><input type='hidden' name='enabled' value='{0 if active else 1}'><label><input type='checkbox' name='confirmed' value='yes' required> Подтвердить</label><button>{'Переключить на резерв' if active else 'Восстановить основную'}</button></form>"""
        parts.append(f"<div class='card'><small>{label}</small><h2>{title}</h2><p>Конфигурация: {'готова' if configured else 'неполная'}</p><p>Политика: {state}</p>{form}</div>")
    data = control.ai_snapshot()
    rows = [(e(x.get("provider")),e(x.get("model")),e(x.get("requests")),e(x.get("success_rate")),
             e(x.get("avg_latency_ms")),e(x.get("estimated_cost_usd"))) for x in data.get("provider_model_breakdown_7d",[])]
    inventory = [(e(n),e(v.get("model")),e(v.get("role")),e(v.get("enabled"))) for n,v in (data.get("routing") or {}).items()]
    from services.velia_flash_service import available as legacy_available
    from velia_quantum_provider import configuration as quantum_config
    qc=quantum_config()
    inventory.extend([("Flash worker","Bonsai / настроенный worker","резерв",e(legacy_available())),
                      ("Quantum",e(qc.model if qc else None),"отдельная модель",e(qc is not None))])
    return "".join(parts)+"<h2>Настроенные провайдеры</h2>"+table(["Провайдер","Модель","Роль","Включён"],inventory)+"<h2>Фактическая телеметрия за 7 дней</h2>"+table(["Провайдер","Модель","Запросы","Успех %","мс","Расход USD"],rows)+"<p>Ключи не выводятся. Quantum, PRO и специализированные маршруты в этой версии не переключаются.</p>"


def payments():
    from services.velia_admin_payments_service import payment_admin_snapshot
    data = payment_admin_snapshot()
    if not data.get("available"):
        return "<p>Платёжная телеметрия недоступна.</p>"
    s=data.get("summary",{})
    return "<div class='grid'>"+card("Платёжные заявки",s.get("total"))+card("Ожидают оплату",s.get("awaiting_payment"))+card("Начислено",s.get("fulfilled"))+card("Подтверждено за 30 дней",s.get("confirmed_amount_30d_usd"),"USD · не чистая выручка")+"</div>"+table(["Канал","Заявки","Подтверждённая сумма USD"],[(e(x.get("channel")),e(x.get("intents")),e(x.get("confirmed_amount_usd"))) for x in data.get("channels",[])])+"<p>Только наблюдение. Никаких переводов или ручного подтверждения неподтверждённых платежей.</p>"



# Static allowlist: no query can choose its own table/columns and no content is read.
PRODUCT_METRICS = (
    ("Чаты (не удалённые)", "velia_conversations", "WHERE deleted_at IS NULL"),
    ("Запросы к ИИ за 24 ч", "velia_messages", "WHERE role='assistant' AND created_at >= NOW() - INTERVAL '24 hours'"),
    ("Проекты", "velia_projects", ""),
    ("Задания агентов", "velia_agent_jobs", ""),
    ("Исследовательские миссии", "velia_research_missions", ""),
    ("IT: запуски разработки", "velia_software_factory_runs", ""),
    ("Медицинские кейсы (количество)", "velia_medical_cases", ""),
    ("Изображения: записи генераций", "velia_generated_images", ""),
    ("Видео: записи генераций", "velia_generated_videos", ""),
    ("Компании", "velia_company_v1", ""),
    ("Членства в компаниях", "velia_company_members_v1", ""),
)

def product_metrics():
    conn=get_connection()
    results=[]
    try:
        for label, name, condition in PRODUCT_METRICS:
            try:
                with conn.cursor() as cur:
                    cur.execute("SET LOCAL statement_timeout = '800ms'")
                    cur.execute("SELECT to_regclass(%s)",("public."+name,))
                    if cur.fetchone()[0]:
                        cur.execute("SELECT COUNT(*) FROM "+name+" "+condition)
                        value=int(cur.fetchone()[0])
                    else:
                        value=None
            except Exception:
                value=None
            finally:
                conn.rollback()
            results.append((label,value))
    finally:
        conn.close()
    return results

def product():
    return "<p>Только количество записей в базе аккаунтов. Если раздел работает в другом сервисе, счётчик может быть недоступен. Никаких личных сообщений, файлов и медицинских данных.</p><div class='grid'>"+''.join(card(label,value) for label,value in product_metrics())+"</div>"


def system():
    health = control.database_health()
    deploy = control.deployment_snapshot()
    return "<div class='grid'>"+card("База",health.get("status"))+card("Задержка БД, мс",health.get("latency_ms"))+card("Сервис",deploy.get("service"))+card("Коммит",deploy.get("deployed_commit_sha"))+"</div><p>Для исследований и диагностики ядра: <a href='/admin'>Velyon Core (отдельная защищённая консоль)</a>.</p>"


def audit():
    return table(["Время","Действие","Объект","Результат"],[(e(x.get("timestamp")),e(x.get("action")),e(x.get("target_type"))+" "+e(x.get("target_id")),("OK" if x.get("success") else "Ошибка")) for x in control.audit_snapshot(100)])


def setup_owner_console(app):
    async def view(request):
        auth = await identity(request)
        if not auth:
            raise web.HTTPNotFound(headers=HEADERS)
        owner,key = auth
        section=request.match_info.get("section","overview")
        views={"overview":overview,"charts":lambda:charts.render(request.query.get("days")),"users":lambda:users(request.query.get("q","")[:120],max(0,min(100000,int(request.query.get("offset","0")))),key,owner),
            "models":lambda:models(key),"payments":payments,"product":product,"system":system,"diagnostics":lambda:diagnostics.render(request.query.get("hours")),"audit":audit}
        if section not in views:
            raise web.HTTPNotFound(headers=HEADERS)
        try:
            body=await asyncio.to_thread(views[section])
        except Exception:
            body="<p>Данные временно недоступны. Повторите позже.</p>"
        return page(section,body)

    async def user_view(request):
        auth=await identity(request)
        if not auth:
            raise web.HTTPNotFound(headers=HEADERS)
        try:
            uid=int(request.match_info["uid"])
            body=await asyncio.to_thread(account_detail,uid,auth[1])
        except web.HTTPException:
            raise
        except Exception:
            body="<p>Данные аккаунта временно недоступны.</p>"
        return page("users",body)

    async def mutate(request):
        auth=await identity(request)
        if not auth:
            raise web.HTTPNotFound(headers=HEADERS)
        owner,key=auth
        form=await request.post()
        if not hmac.compare_digest(str(form.get("_csrf","")),key) or form.get("confirmed")!="yes":
            raise web.HTTPForbidden(headers=HEADERS)
        value=form.get("enabled")
        operation=request.match_info.get("operation")
        if operation!="balance" and value not in ("0","1"):
            raise web.HTTPBadRequest(headers=HEADERS)
        route=request.match_info.get("route")
        rid=uuid.uuid4().hex
        try:
            if route:
                if route not in ("qwen","luna"):
                    raise web.HTTPNotFound(headers=HEADERS)
                await asyncio.to_thread(update_policy,owner,route,value=="1",request_id=rid)
                section="models"
            else:
                uid=int(request.match_info["uid"])
                if uid<=0:
                    raise web.HTTPBadRequest(headers=HEADERS)
                if operation=="balance":
                    try:
                        amount,expected=int(form["amount"]),int(form["expected"])
                    except (ValueError,KeyError):
                        raise web.HTTPBadRequest(headers=HEADERS)
                    if not 0<=amount<=1_000_000_000 or expected<0:
                        raise web.HTTPBadRequest(headers=HEADERS)
                    if not await asyncio.to_thread(set_balance,owner,uid,expected,amount,rid):
                        raise web.HTTPConflict(text="Баланс изменился. Обновите страницу.",headers=HEADERS)
                    section=f"users/{uid}"
                elif operation=="ban":
                    if uid==owner:
                        raise web.HTTPForbidden(headers=HEADERS)
                    result=await asyncio.to_thread(control.set_user_banned,admin_user_id=owner,user_id=uid,banned=value=="1",source="owner_console",request_id=rid)
                    if not result.get("ok"):
                        raise web.HTTPConflict(headers=HEADERS)
                    section="users"
                else:
                    raise web.HTTPNotFound(headers=HEADERS)
        except web.HTTPException:
            raise
        except Exception:
            raise web.HTTPServiceUnavailable(headers=HEADERS)
        raise web.HTTPSeeOther(PREFIX+"/"+section,headers=HEADERS)
    app.router.add_get(PREFIX,view)
    app.router.add_get(PREFIX+"/{section}",view)
    app.router.add_post(PREFIX+"/models/{route}",mutate)
    app.router.add_get(PREFIX+"/users/{uid}",user_view)
    app.router.add_post(PREFIX+"/users/{uid}/{operation}",mutate)
