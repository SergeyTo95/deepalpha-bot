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
from services import velia_owner_charts as charts
from services import velia_owner_diagnostics as diagnostics
from services import velia_treasurer as treasurer
from services import velia_treasury_income as income

PREFIX = "/admin/owner"
SECTIONS = {"overview":"Обзор", "charts":"Графики", "users":"Пользователи", "models":"Модели",
            "payments":"Оплата", "treasury":"Казначей", "product":"Разделы", "system":"Система", "diagnostics":"Диагностика", "audit":"Журнал"}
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


SECTION_HELP = {
    "overview": "Главные показатели платформы и состояние сервисов",
    "charts": "Динамика регистраций, активности, расходов и платежей",
    "users": "Управление аккаунтами, балансами и блокировками",
    "models": "Конфигурация и фактическая работа моделей",
    "payments": "Сводка платёжных заявок и подтверждений",
    "treasury": "Поступления, расходы, токены и финансовая сверка. Казначей сам не переводит деньги.",
    "product": "Активность в разделах VELIA",
    "system": "Доступность базы и информация о релизе",
    "diagnostics": "Ошибки, задержки и маршруты ответов",
    "audit": "История административных действий",
}
NAV_GROUPS = (
    ("Аналитика", ("overview", "charts", "treasury")),
    ("Управление", ("users", "models", "payments", "product")),
    ("Инфраструктура", ("system", "diagnostics", "audit")),
)
NAV_ICONS = {
    "overview": '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
    "charts": '<path d="M3 3v18h18M7 17l4-5 4 2 5-8"/>',
    "users": '<circle cx="9" cy="8" r="3"/><path d="M3 20v-2a6 6 0 0 1 12 0v2M17 5a3 3 0 0 1 0 6m4 9v-2a5 5 0 0 0-3-4"/>',
    "models": '<rect x="6" y="6" width="12" height="12" rx="3"/><path d="M9 3v3m6-3v3M9 18v3m6-3v3M3 9h3m-3 6h3m12-6h3m-3 6h3"/><rect x="10" y="10" width="4" height="4"/>',
    "treasury": '<path d="M3 8h18v12H3zM3 8l9-5 9 5M7 12v5m5-5v5m5-5v5"/>',
    "payments": '<rect x="3" y="5" width="18" height="14" rx="3"/><path d="M3 10h18M7 15h4"/>',
    "product": '<path d="M12 3l9 5-9 5-9-5 9-5zm-9 9 9 5 9-5m-18 4 9 5 9-5"/>',
    "system": '<rect x="3" y="3" width="18" height="7" rx="2"/><rect x="3" y="14" width="18" height="7" rx="2"/><path d="M7 6.5h.01M7 17.5h.01M12 7h5m-5 11h5"/>',
    "diagnostics": '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
    "audit": '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 8h6m-6 4h6m-6 4h4"/>',
}


def icon(key):
    return f'<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">{NAV_ICONS[key]}</svg>'


def card(label, value, hint=""):
    return f"<div class='card'><small>{e(label)}</small><strong>{e(value)}</strong>"+(f"<p>{e(hint)}</p>" if hint else "")+"</div>"


def table(labels, rows, *, kind=""):
    head = "".join(f"<th scope='col'>{e(label)}</th>" for label in labels)
    body = "".join("<tr>"+"".join(f"<td data-label='{e(label)}'>{value}</td>" for label,value in zip(labels,row))+"</tr>" for row in rows)
    return f"<div class='table {e(kind)}'><table><thead><tr>{head}</tr></thead><tbody>{body or '<tr><td colspan=99>Нет записей</td></tr>'}</tbody></table></div>"


def page(section, body):
    def nav_link(key):
        active = " aria-current='page'" if key == section else ""
        return f"<a href='{PREFIX}/{key}'{active}>{icon(key)}<span>{e(SECTIONS[key])}</span></a>"
    nav = "".join(f"<div class='nav-group'><span class='nav-heading'>{e(group)}</span>{''.join(nav_link(k) for k in keys)}</div>" for group,keys in NAV_GROUPS)
    mobile_nav = "".join(nav_link(k) for _,keys in NAV_GROUPS for k in keys)
    return web.Response(content_type="text/html", headers=HEADERS, text=f"""<!doctype html>
<html lang='ru'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>
<title>{e(SECTIONS[section])} · VELIA Control</title><style>
:root{{color-scheme:dark;--bg:#101118;--panel:#151720;--card:#1b1d27;--line:#303342;--muted:#a9afc1;--text:#f5f6fb;--accent:#b5aaff;--focus:#c7bfff}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--text);font:14px/1.55 system-ui,-apple-system,sans-serif}}a{{color:var(--accent);text-decoration:none}}a:hover{{color:#d9d3ff}}a:focus-visible,summary:focus-visible,input:focus-visible,button:focus-visible{{outline:2px solid var(--focus);outline-offset:3px}}
.topbar{{display:flex;align-items:center;justify-content:space-between;gap:14px;min-height:68px;padding:14px 28px;background:var(--panel);border-bottom:1px solid var(--line)}}.brand{{display:flex;align-items:center;gap:12px;min-width:0}}.brand-mark{{display:grid;place-items:center;width:38px;height:38px;border:1px solid #55506d;border-radius:12px;background:linear-gradient(150deg,#3c345e,#242638);color:#d2c9ff;font-weight:800;font-size:17px;flex:none}}.brand b{{display:block;font-size:16px;letter-spacing:.015em}}.brand small{{display:block;font-size:11px;letter-spacing:.08em;text-transform:uppercase}}.top-actions{{display:flex;align-items:center;gap:16px}}.owner-badge{{font-size:12px;color:#c9c2f6;border:1px solid #4a455e;padding:5px 10px;border-radius:999px;white-space:nowrap}}.back-link{{white-space:nowrap;border:1px solid var(--line);border-radius:9px;padding:8px 12px;font-weight:600}}
.shell{{display:grid;grid-template-columns:230px minmax(0,1fr);max-width:1600px;margin:auto;min-height:calc(100vh - 68px)}}.sidebar{{background:var(--panel);border-right:1px solid var(--line);padding:20px 12px}}.nav-group{{margin:0 0 22px}}.nav-heading{{display:block;padding:0 12px 7px;color:var(--muted);font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.11em}}.sidebar a,.mobile-links a{{display:flex;gap:11px;align-items:center;min-height:44px;border:1px solid transparent;border-radius:9px;padding:9px 11px;color:var(--muted);font-weight:550}}nav a svg{{width:19px;height:19px;flex:none}}nav a:hover{{background:#242635;color:var(--text)}}nav a[aria-current]{{background:#302c46;color:#e2ddff;border-color:#494060}}.sidebar-note{{padding:14px 10px;border-top:1px solid var(--line);color:var(--muted);font-size:12px}}.mobile-nav{{display:none}}
main{{min-width:0;padding:32px 32px 48px;max-width:1370px;width:100%;margin:0 auto}}.section-head{{margin-bottom:22px;padding-bottom:20px;border-bottom:1px solid var(--line)}}.eyebrow{{text-transform:uppercase;font-size:10px;font-weight:750;letter-spacing:.13em;color:var(--accent);margin:0 0 8px}}h1{{font-size:clamp(26px,4vw,34px);letter-spacing:-.035em;line-height:1.2;margin:0 0 8px;font-weight:680}}h2{{font-size:17px;line-height:1.3;margin:28px 0 12px;font-weight:650}}p{{color:var(--muted);margin:8px 0}}.section-head p{{margin:0}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(205px,100%),1fr));gap:14px;margin:18px 0 24px}}.section-overview .grid{{grid-template-columns:repeat(3,minmax(0,1fr))}}.quick-links{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:12px 0 20px}}.quick-link{{display:flex;align-items:flex-start;gap:12px;min-width:0;padding:16px;border:1px solid var(--line);border-radius:12px;background:var(--panel);color:var(--text)}}.quick-link:hover{{background:var(--card);border-color:#514a70}}.quick-link svg{{width:21px;height:21px;flex:none;color:var(--accent)}}.quick-link b{{display:block;font-size:14px}}.quick-link small{{display:block;margin-top:3px;font-size:12px;line-height:1.35}}.card{{padding:17px 18px;border:1px solid var(--line);border-radius:13px;background:var(--card);min-width:0;box-shadow:0 2px 8px #0002}}.card small{{font-weight:600;display:block;line-height:1.35}}.card strong{{font-size:clamp(22px,3vw,31px);line-height:1.2;display:block;margin:12px 0 3px;overflow-wrap:anywhere;letter-spacing:-.035em;font-variant-numeric:tabular-nums}}.card p{{font-size:12px;line-height:1.45;margin:6px 0 0}}small{{color:var(--muted)}}
.table{{overflow-x:auto;border:1px solid var(--line);border-radius:13px;margin:14px 0;background:var(--panel);scrollbar-color:#55536b transparent;max-width:100%}}table{{width:100%;min-width:560px;border-collapse:collapse;table-layout:auto}}td,th{{padding:13px 15px;border-bottom:1px solid var(--line);text-align:left;vertical-align:middle;overflow-wrap:normal}}th{{white-space:nowrap;background:#222431;color:var(--muted);font-size:12px;font-weight:650}}tbody tr:last-child td{{border-bottom:0}}tbody tr:hover{{background:#1e202b}}td{{font-variant-numeric:tabular-nums}}td a{{font-weight:600}}.data-value{{overflow-wrap:anywhere}}.users-table table{{min-width:0}}.account-link{{display:block;line-height:1.4;overflow-wrap:anywhere}}.account-id{{display:block;margin-top:3px;font-size:11px;color:var(--muted);overflow-wrap:anywhere;font-variant-numeric:tabular-nums}}.status-pill{{display:inline-flex;align-items:center;gap:6px;padding:4px 9px;border:1px solid #334d43;border-radius:999px;background:#20342e;color:#9ce5c0;font-size:12px;white-space:nowrap}}.status-pill:before{{content:"";width:6px;height:6px;background:currentColor;border-radius:50%}}.status-pill.blocked{{border-color:#6a3b44;background:#3c252c;color:#ffb9bd}}.manage{{font-size:13px}}.manage summary{{padding:7px 10px;border:1px solid var(--line);border-radius:8px;color:var(--accent);cursor:pointer;white-space:nowrap;display:inline-block}}.manage[open] summary{{margin-bottom:8px}}.manage form{{align-items:flex-start;flex-direction:column}}.manage form label{{font-size:12px}}.manage .danger{{background:#492b34;border-color:#70404b;color:#ffd0d4}}
form{{display:flex;gap:10px;flex-wrap:wrap;align-items:center}}input,button,select{{font:inherit;border:1px solid var(--line);background:var(--panel);color:var(--text);border-radius:9px;padding:10px 13px;min-height:42px;max-width:100%}}input[type=checkbox]{{min-height:0;width:16px;height:16px;accent-color:var(--accent);vertical-align:middle;margin-right:4px}}button{{cursor:pointer;background:#4e437f;border-color:#6657a0;font-weight:650}}button:hover{{background:#605198}}label{{color:var(--muted)}}.search-form{{display:flex;flex-wrap:nowrap;padding:12px;border:1px solid var(--line);background:var(--card);border-radius:13px}}.search-form input{{flex:1;min-width:0}}.search-form button{{flex:none}}.user-count{{display:flex;align-items:baseline;gap:9px;margin:0 0 14px}}.user-count strong{{font-size:26px;letter-spacing:-.03em;font-variant-numeric:tabular-nums}}.user-count span{{color:var(--muted)}}.pagination{{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;margin:16px 0}}.pagination a,.pagination span.disabled{{border:1px solid var(--line);border-radius:9px;padding:8px 12px}}.pagination span.disabled{{opacity:.5}}.tip{{border-left:3px solid var(--accent);background:#201e30;border-radius:0 10px 10px 0;padding:12px 14px;margin:12px 0}}
.charts{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}}.chart{{border:1px solid var(--line);background:var(--card);border-radius:13px;padding:17px;min-width:0}}.chart h2{{margin:0 0 6px}}.chart p{{font-size:12px;line-height:1.45}}.chart svg{{width:100%;height:auto;display:block}}.chart-scale{{display:flex;justify-content:space-between;gap:8px;color:var(--muted);font-size:12px;margin-top:14px}}.chart summary{{cursor:pointer;color:var(--accent);font-size:13px;padding:10px 0}}.chart-table{{max-height:230px}}.chart-table table{{min-width:0}}.model-ranking{{margin-top:16px}}.rank-row{{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:5px 10px;margin:12px 0}}.rank-row span{{overflow-wrap:anywhere}}.rank-track{{grid-column:1/-1;background:#303344;border-radius:8px;height:8px;overflow:hidden}}.rank-track div{{height:100%;background:var(--accent);border-radius:8px}}.periods{{display:flex;gap:6px;margin:16px 0;padding:5px;border:1px solid var(--line);border-radius:11px;background:var(--panel);width:max-content;max-width:100%;flex-wrap:wrap}}.period{{padding:8px 13px;border:1px solid transparent;border-radius:8px;white-space:nowrap}}.period.selected{{background:#302c46;border-color:#494060;color:white}}
@media(max-width:1000px){{.section-overview .grid,.quick-links{{grid-template-columns:repeat(2,minmax(0,1fr))}}.charts{{grid-template-columns:1fr}}main{{padding:26px 22px}}}}
@media(max-width:740px){{.topbar{{padding:12px 14px;min-height:60px}}.brand{{gap:8px}}.brand-mark{{width:32px;height:32px;border-radius:9px;font-size:14px}}.brand b{{font-size:14px}}.brand small{{font-size:9px}}.owner-badge{{display:none}}.back-link{{padding:7px 9px;font-size:12px}}.shell{{display:block}}.sidebar{{display:none}}.mobile-nav{{display:block;background:var(--panel);border-bottom:1px solid var(--line);padding:8px 14px}}.mobile-nav summary{{display:flex;align-items:center;justify-content:space-between;gap:10px;cursor:pointer;min-height:42px;border:1px solid var(--line);border-radius:9px;padding:8px 12px;list-style:none;font-weight:650}}.mobile-nav summary::-webkit-details-marker{{display:none}}.mobile-nav summary span{{color:var(--muted);font-size:12px}}.mobile-links{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:5px;margin:8px 0}}.mobile-links a{{font-size:12px;padding:8px;gap:6px;min-height:43px}}.mobile-links a span{{overflow-wrap:anywhere}}.mobile-links a svg{{width:16px;height:16px}}main{{padding:20px 14px 32px}}.section-head{{margin-bottom:17px;padding-bottom:16px}}h1{{font-size:28px}}.section-head p{{font-size:13px}}.grid{{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}}.card{{padding:13px}}.card strong{{font-size:23px}}.card small{{font-size:12px}}.card p{{font-size:11px}}.chart{{padding:13px}}.table:not(.users-table) td,.table:not(.users-table) th{{padding:11px 12px}}.users-table{{border:0;background:none;overflow:visible}}.users-table table,.users-table tbody{{display:block;min-width:0}}.users-table thead{{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}}.users-table tr{{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:10px;padding:14px;border:1px solid var(--line);border-radius:12px;background:var(--card)}}.users-table td{{display:block;padding:0;border:0;min-width:0;overflow-wrap:anywhere}}.users-table td:first-child,.users-table td:last-child{{grid-column:1/-1}}.users-table td:nth-child(2):before,.users-table td:nth-child(3):before{{content:attr(data-label);display:block;font-size:11px;color:var(--muted);margin-bottom:4px}}.users-table td:first-child{{padding-bottom:9px;border-bottom:1px solid var(--line)}}.users-table td:last-child{{border-top:1px solid var(--line);padding-top:9px}}.users-table td[colspan]{{grid-column:1/-1;border:0;padding:0}}.manage summary{{display:block}}.manage form{{align-items:stretch}}.search-form{{padding:8px}}.pagination a,.pagination span.disabled{{padding:7px 9px;font-size:13px}}.pagination small{{font-size:11px}}}}
@media(max-width:340px){{.section-overview .grid,.quick-links{{grid-template-columns:1fr}}.grid{{grid-template-columns:1fr}}.mobile-links{{grid-template-columns:1fr}}.brand small{{display:none}}.search-form{{flex-wrap:wrap}}.search-form button{{width:100%}}}}
</style></head><body><header class='topbar'><div class='brand'><span class='brand-mark' aria-hidden='true'>V</span><div><b>VELIA Control</b><small>Панель управления</small></div></div><div class='top-actions'><span class='owner-badge'>Только владелец</span><a class='back-link' href='/'>← В Велию</a></div></header>
<div class='shell'><aside class='sidebar'><nav aria-label='Разделы управления'>{nav}</nav><div class='sidebar-note'>Защищённый раздел владельца.<br>Данные обновляются при открытии.</div></aside><div><details class='mobile-nav'><summary>{e(SECTIONS[section])}<span>Все разделы ▾</span></summary><nav class='mobile-links' aria-label='Разделы управления'>{mobile_nav}</nav></details><main class='section-{e(section)}'><div class='section-head'><div class='eyebrow'>Консоль владельца</div><h1>{e(SECTIONS[section])}</h1><p>{e(SECTION_HELP[section])}</p></div>{body}</main></div></div></body></html>""")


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
    links = (("charts","Динамика показателей","7, 30 или 90 дней"),
             ("users","Аккаунты","Поиск, баланс, статус"),
             ("models","Модели","Маршруты и телеметрия"),
             ("payments","Платежи","Заявки и суммы"),
             ("treasury","Казначей","Расходы, токены, подписки"),
             ("diagnostics","Диагностика","Задержки и ошибки"),
             ("system","Система","База и релиз"))
    quick = "".join(f"<a class='quick-link' href='{PREFIX}/{key}'>{icon(key)}<span><b>{e(title)}</b><small>{e(hint)}</small></span></a>" for key,title,hint in links)
    return "<p>Состояние: "+e(data["status"])+"</p><div class='grid'>"+"".join(card(*item) for item in items)+"</div><h2>Быстрый доступ</h2><div class='quick-links'>"+quick+"</div><p>Неизмеренные показатели не заменяются нулями.</p>"


def users(query, offset, key, owner):
    data = control.list_users(query=query,limit=25,offset=offset)
    rows = []
    total = max(0, int(data.get("total") or 0))
    for item in data.get("items", []):
        uid = int(item["user_id"])
        banned = bool(item.get("is_banned"))
        action = "<small>Владелец</small>" if uid == owner else ""
        if uid != owner:
            action = f"""<details class='manage'><summary>Управление</summary><form method='post' action='{PREFIX}/users/{uid}/ban'><input type='hidden' name='_csrf' value='{e(key)}'><input type='hidden' name='enabled' value='{0 if banned else 1}'><label><input type='checkbox' name='confirmed' value='yes' required> Подтвердить изменение</label><button class='{' ' if banned else 'danger'}'>{'Разблокировать' if banned else 'Заблокировать'}</button></form></details>"""
        account = f"<a class='account-link' href='{PREFIX}/users/{uid}'>{e(item.get('username') or item.get('first_name') or '—')}</a><small class='account-id'>ID {e(uid)}</small>"
        status = f"<span class='status-pill{' blocked' if banned else ''}'>{'Заблокирован' if banned else 'Активен'}</span>"
        rows.append((account,e(item.get("token_balance")),status,action))
    nav = ""
    if not query:
        prev = f"<a href='{PREFIX}/users?offset={max(0,offset-25)}'>← Назад</a>" if offset else "<span class='disabled'>← Назад</span>"
        nxt = f"<a href='{PREFIX}/users?offset={offset+25}'>Далее →</a>" if offset+25 < total else "<span class='disabled'>Далее →</span>"
        nav = f"<div class='pagination'>{prev}<small>{offset+1 if rows else 0}–{offset+len(rows)} из {total}</small>{nxt}</div>"
    return f"<div class='user-count'><strong>{e(total)}</strong><span>аккаунтов{' найдено' if query else ' всего'}</span></div><form class='search-form'><input name='q' aria-label='Поиск аккаунта' maxlength='120' value='{e(query)}' placeholder='ID, имя или username'><button>Найти</button></form><p>Содержимое частных чатов не показывается.</p>"+table(["Аккаунт","Токены","Статус","Действия"],rows,kind="users-table")+nav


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
                import psycopg2.extensions
                fractional_reset=0
                if isinstance(conn,psycopg2.extensions.connection):
                    from services.velia_credit_meter import clear_paid_remainder
                    fractional_reset=clear_paid_remainder(cur,uid)
                insert_admin_audit(cur,admin_user_id=owner,action="owner.balance",target_type="user",target_id=str(uid),
                    request_id=rid,before={"credits":expected,"fractional_remainder_units":fractional_reset},after={"credits":amount,"fractional_remainder_units":0},source="owner_console")
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def models(key):
    # This production authority predates tier routing. Reflect its real configuration;
    # do not offer a toggle that cannot affect the active request path.
    parts = ["<p class='tip'>Маршруты Qwen / Luna в production ещё не подключены. Здесь видна фактическая конфигурация и телеметрия; переключатели появятся после подключения маршрутизации.</p>"]
    data = control.ai_snapshot()
    rows = [(e(x.get("provider")),e(x.get("model")),e(x.get("requests")),e(x.get("success_rate")),
             e(x.get("avg_latency_ms")),e(x.get("estimated_cost_usd"))) for x in data.get("provider_model_breakdown_7d",[])]
    inventory = [(e(n),e(v.get("model")),e(v.get("role")),e(v.get("enabled"))) for n,v in (data.get("routing") or {}).items()]
    from services.velia_flash_service import available as legacy_available
    from velia_quantum_provider import configuration as quantum_config
    qc=quantum_config()
    inventory.extend([("Flash worker","Bonsai / настроенный worker","действующий маршрут",e(legacy_available())),
                      ("Quantum",e(qc.model if qc else None),"отдельная модель",e(qc is not None))])
    return "".join(parts)+"<h2>Настроенные провайдеры</h2>"+table(["Провайдер","Модель","Роль","Включён"],inventory)+"<h2>Фактическая телеметрия за 7 дней</h2>"+table(["Провайдер","Модель","Запросы","Успех %","мс","Расход USD"],rows)+"<p>Ключи не выводятся. Quantum, PRO и специализированные маршруты в этой версии не переключаются.</p>"


def payments():
    from services.velia_admin_payments_service import payment_admin_snapshot
    data = payment_admin_snapshot()
    if not data.get("available"):
        return "<p>Платёжная телеметрия недоступна.</p>"
    s=data.get("summary",{})
    return "<div class='grid'>"+card("Платёжные заявки",s.get("total"))+card("Ожидают оплату",s.get("awaiting_payment"))+card("Начислено",s.get("fulfilled"))+card("Подтверждено за 30 дней",s.get("confirmed_amount_30d_usd"),"USD · не чистая выручка")+"</div>"+table(["Канал","Заявки","Подтверждённая сумма USD"],[(e(x.get("channel")),e(x.get("intents")),e(x.get("confirmed_amount_usd"))) for x in data.get("channels",[])])+"<p>Только наблюдение. Никаких переводов или ручного подтверждения неподтверждённых платежей.</p>"





def treasury_income_panel(period,key,selected_day):
    from decimal import Decimal
    from datetime import datetime,timezone
    period=period if period in income.PERIODS else "30"
    try:
        report=income.report(period)
    except Exception:
        return "<h2>Доходы и расходы</h2><p>Финансовый источник временно недоступен.</p>"
    def amount(value,precision=2):
        return None if value is None else f"{Decimal(value):,.{precision}f}".replace(","," ")
    def cent_amount(value):
        return None if value is None else amount(Decimal(value)/100)
    periods="<div class='periods'>"+"".join(
        f"<a class='period{' selected' if period==code else ''}' href='{PREFIX}/treasury?period={code}'>{e(label)}</a>"
        for code,label in (("today","Сегодня"),("7","7 дней"),("30","30 дней"),("all","Всё время")))+"</div>"
    reconciled=report["reconciled_net_cents"] if report["complete"] else None
    result=("<h2>Доходы и расходы</h2>"+periods+
        "<p>Период UTC. Оплаты учтены по времени подтверждения в системе, а не поступления на банковский счёт.</p><div class='grid'>"+
        card("Оплаты Creem · USD",amount(report["card_usd"]),f"Проверенные счета: {e(report['card_count'])}; не банковские выплаты")+
        card("Получено USDT",amount(report["usdt"],6),f"Привязанные финализированные переводы: {e(report['usdt_count'])}")+
        card("Учтённый общий оборот · USD",amount(report["nominal_gross_usd"]),"Номинально 1 USDT = $1; только известные каналы, до возвратов")+
        card("Чистый результат · USD",cent_amount(reconciled),"По полной ручной сверке дней периода; сегодняшний день предварительный")+
        "</div>")
    result+=("<div class='grid'>"+card("Возвраты Creem · USD",amount(report["refund_usd"]),"Отнесены к исходным проверенным счетам")+card(
        "Учтённая себестоимость ИИ · USD",amount(report["model_cost_usd"],6),
        f"Известные оценки: {e(report['model_priced'])} из {e(report['model_operations'])} операций; не полные счета")+
        card("Результат до остальных расходов · USD",amount(report["known_result_usd"],6),
        "Оборот минус известные возвраты и оценка ИИ; не чистая прибыль")+
        card("Проверено дней",report["verified_days"],("Из "+str(report["expected_days"])) if report["expected_days"] is not None else "Все сохранённые сверки")+"</div>")
    if report["unmatched"]:
        result+="<p class='tip'>Есть финализированные USDT без привязанной продажи: "+e(report["unmatched"])+". В выручку не включены.</p>"
    if report["card_conflicts"]:
        result+="<p class='tip'>Есть счета с расхождениями: "+e(report["card_conflicts"])+". Их суммы исключены.</p>"
    result+="<p>Исторические счета, неподключённые источники, комиссии, налоги, банковские выплаты и все внешние счета ИИ автоматически доступны не полностью. Поэтому нулевое количество означает только отсутствие записей в данном источнике, а не нулевой доход бизнеса. Фактический курс USDT и полные расходы сверяются отдельно.</p>"
    if report["daily"]:
        result+="<h2>Сверенные итоги</h2><div class='grid'>"+card("Выручка сверенных дней",cent_amount(report["reconciled_gross_cents"]))+card("Расходы сверенных дней",cent_amount(report["reconciled_cost_cents"]))+card("Результат сверенных дней",cent_amount(report["reconciled_net_cents"]))+"</div>"+table(
            ["Дата UTC","Выручка USD","Расходы USD","Результат USD"],
            [(e(d["day"]),e(cent_amount(d["gross_cents"])),e(cent_amount(d["cost_cents"])),e(cent_amount(d["net_cents"]))) for d in report["daily"]])
    if not key: return result
    today=datetime.now(timezone.utc).date()
    try: day=income.parse_day(selected_day or today.isoformat())
    except income.IncomeError: day=today
    # The selected date can be outside the report period. Read it separately
    # by using the all-time reconciliation index, not an invented revision.
    entries=report["daily"]
    start=report["start"]
    if (start is not None and day.isoformat()<start) or day.isoformat()>=report["end_exclusive"]:
        try: entries=income.report("all")["daily"]
        except Exception: entries=[]
    existing=next((d for d in entries if d["day"]==day.isoformat()),None)
    values=dict(zip(income.FIELDS,existing["values"])) if existing else {}
    form=(f"<details class='manage'><summary>Сверить реальный доход и расходы за день</summary>"
          f"<form method='get' action='{PREFIX}/treasury'><input type='hidden' name='period' value='{e(period)}'>"
          f"<label>Дата UTC <input type='date' name='close_day' value='{e(day)}' max='{e(today)}' required></label><button>Открыть дату</button></form>"
          f"<p>По отчётам платёжных систем, провайдеров и Railway. Вводятся полные дневные суммы, не добавки к автоматической статистике. Нули указываются явно.</p>"
          f"<form method='post' action='{PREFIX}/treasury/reconcile'>"
          f"<input type='hidden' name='_csrf' value='{e(key)}'><input type='hidden' name='period' value='{e(period)}'>"
          f"<input type='hidden' name='day' value='{e(day)}'><input type='hidden' name='expected' value='{e(existing['revision'] if existing else 0)}'>")
    for field in income.FIELDS:
        value=cent_amount(values.get(field))
        # HTML numeric fields use an ungrouped decimal string.
        clean="" if value is None else value.replace(" ","")
        form+=f"<label>{e(income.LABELS[field])} <input name='{field}' type='number' min='0' max='999999999.99' step='0.01' value='{e(clean)}' required></label>"
    form+="<label><input type='checkbox' name='confirmed' value='yes' required> Подтверждаю полноту и сверку сумм за этот день. Запись не выполняет оплату.</label><button>Сохранить сверку</button></form></details>"
    return result+form


def treasury():
    report=treasurer.refresh()
    data=report["sources"]
    def money_cents(value):
        return None if value is None else f"{value/100:.2f}"
    def credit_units(value):
        return None if value is None else f"{value/100:.2f}"
    def usd(value):
        return None if value is None else f"{value:.6f}"
    def rows(name, convert):
        value=data.get(name)
        return "<p>Источник недоступен.</p>" if value is None else convert(value)
    alert_html="".join("<p class='tip'>"+e(message)+"</p>" for _,message in report["alerts"])
    usage=data.get("usage")
    shadow=None if usage is None else sum((r[4] or 0) for r in usage if r[1]=="shadow" and r[3]) if any(r[1]=="shadow" and r[3] for r in usage) else None
    plans=data.get("subscriptions")
    invoices=data.get("invoices")
    paid=None if invoices is None or not any(r[3] is not None for r in invoices) else sum(r[3] or 0 for r in invoices)
    refunded=None if paid is None else sum(r[4] or 0 for r in invoices)
    wallets=data.get("wallet")
    units=None if wallets is None or not wallets else wallets[0][1]
    result=("<p>Казначей работает без нейросети, каждые 10 минут сверяет агрегаты и предупреждает о расхождениях. Обновлено: "+e(report["checked_at"])+"</p>"
        +"<div class='grid'>"+card("Счета Creem · USD",money_cents(paid),"Проверено за 30 дней, не банковские зачисления")
        +card("Возвраты Creem · USD",money_cents(refunded),"По проверенным счетам")
        +card("Расход ИИ · USD",usd(shadow),"Теневой учёт; охват ниже")
        +card("Активные подписки Creem",None if plans is None else sum(r[1] for r in plans),"По планам, не общий уникальный итог всех каналов")
        +card("Общий целый остаток",units,"Общая БД VELIA/DeepAlpha, не только купленные токены")
        +card("Режим","Наблюдение","Нет новых списаний")+"</div>")
    result+="<h2>Контроль</h2>"+(alert_html or "<p>По доступным источникам исключений не обнаружено.</p>")
    result+="<h2>Стоимость и токены · 30 дней</h2>"+rows("usage",lambda value:table(
        ["Действие","Кошелёк","Операций","Есть цена","USD","Токены","Ожидают","Без цены"],
        [(e("Своя модель · текст" if r[0]=="byok_text" else r[0]),e(r[1]),e(r[2]),e(r[3] if r[0]!="byok_text" else "Внешняя оплата"),e(usd(r[4]) if r[0]!="byok_text" else "Оплачивает пользователь"),e(credit_units(r[5])),e(r[7]),e(r[8])) for r in value]))
    result+="<p>Shadow показывает расчётные, а не списанные токены. Отсутствующий расход не считается нулём. Данные отдельных сервисов ещё не объединены.</p>"
    result+="<h2>Подписки Creem</h2>"+rows("subscriptions",lambda value:table(
        ["Тариф","Активные аккаунты","Просрочено","Отменено"],[tuple(e(x) for x in r) for r in value]))
    result+="<h2>Заказы Creem · 30 дней</h2>"+rows("orders",lambda value:table(
        ["Тариф","Попытки оформления","Оплачено","Открытые"],[tuple(e(x) for x in r) for r in value]))
    result+="<h2>Проверенные счета Creem · 30 дней</h2>"+rows("invoices",lambda value:table(
        ["Тариф","Тип","Счета","Оплачено USD","Возврат USD","Расхождения"],
        [(e(r[0]),e(r[1]),e(r[2]),e(money_cents(r[3])),e(money_cents(r[4])),e(r[5])) for r in value]))
    result+="<p>Новые проверенные счета учитываются с запуска Казначея; исторические суммы без подтверждённого счёта не оцениваются. Налоги, комиссии, инфраструктура и банковские выплаты не вычтены.</p>"
    result+="<h2>Начисленные и отозванные токены Creem</h2>"+rows("subscription_credits",lambda value:table(
        ["Периоды","Начисления","Отозвано"],[tuple(e(x) for x in r) for r in value]))
    result+="<h2>Платёжные заявки · 30 дней</h2>"+rows("crypto",lambda value:table(
        ["Канал","Заявки","Подтверждено","Ожидаемая сумма USD","Начислено токенов","Просрочено"],[tuple(e(x) for x in r) for r in value]))
    result+="<h2>Мобильные и другие коммерческие начисления</h2>"+rows("mobile",lambda value:table(
        ["Канал","Тип","Записи","Начислено токенов"],[tuple(e(x) for x in r) for r in value]))
    result+=rows("mobile_plans",lambda value:table(["Тариф","Источник","Активные записи"],[tuple(e(x) for x in r) for r in value]))
    result+="<p>Источники не суммируются без сверки: возможны пересекающиеся подписки. Компания имеет отдельный кошелёк: <a href='/admin/owner/treasury-company'>отчёт по компаниям</a>. Казначей не меняет баланс, не оформляет платежи и не читает личные сообщения.</p>"
    return result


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
    # In-memory, read-only monitor; disabled for synthetic test apps unless explicitly enabled.
    if os.getenv("VELIA_TREASURER_ENABLED","").strip().lower() in {"1","true","yes"}:
        app.cleanup_ctx.append(treasurer.monitor)
    async def view(request):
        auth = await identity(request)
        if not auth:
            raise web.HTTPNotFound(headers=HEADERS)
        owner,key = auth
        section=request.match_info.get("section","overview")
        views={"overview":overview,"charts":lambda:charts.render(request.query.get("days")),"users":lambda:users(request.query.get("q","")[:120],max(0,min(100000,int(request.query.get("offset","0")))),key,owner),
            "models":lambda:models(key),"payments":payments,"treasury":lambda:treasury_income_panel(request.query.get("period"),key,request.query.get("close_day"))+treasury(),"product":product,"system":system,"diagnostics":lambda:diagnostics.render(request.query.get("hours")),"audit":audit}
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
                # This authority does not run the tier router; no ineffective control.
                raise web.HTTPConflict(text="Маршрутизация Qwen / Luna не подключена.",headers=HEADERS)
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
    async def reconcile(request):
        auth=await identity(request)
        if not auth:
            raise web.HTTPNotFound(headers=HEADERS)
        if request.content_length is not None and request.content_length>8192:
            raise web.HTTPBadRequest(headers=HEADERS)
        form=await request.post(); owner,key=auth
        if not hmac.compare_digest(str(form.get("_csrf","")),key) or form.get("confirmed")!="yes":
            raise web.HTTPForbidden(headers=HEADERS)
        try:
            day=income.parse_day(form.get("day"))
            expected=int(form.get("expected","-1"))
            values=tuple(income.cents(form.get(field)) for field in income.FIELDS)
            if not await asyncio.to_thread(income.record_day,owner,day,expected,values):
                raise web.HTTPConflict(text="Сверка уже обновлена. Откройте дату заново.",headers=HEADERS)
        except (income.IncomeError,TypeError,ValueError):
            raise web.HTTPBadRequest(text="Проверьте дату и все суммы.",headers=HEADERS)
        except web.HTTPException:
            raise
        except Exception:
            raise web.HTTPServiceUnavailable(headers=HEADERS)
        period=form.get("period") if form.get("period") in income.PERIODS else "30"
        raise web.HTTPSeeOther(PREFIX+"/treasury?period="+period+"&close_day="+day.isoformat(),headers=HEADERS)

    app.router.add_post(PREFIX+"/treasury/reconcile",reconcile)
    app.router.add_get(PREFIX,view)
    app.router.add_get(PREFIX+"/{section}",view)
    app.router.add_post(PREFIX+"/models/{route}",mutate)
    app.router.add_get(PREFIX+"/users/{uid}",user_view)
    app.router.add_post(PREFIX+"/users/{uid}/{operation}",mutate)
