"""Owner treasury's separate Company billing authority, aggregate only."""
import asyncio
import html
from contextlib import closing
from aiohttp import web

HEADERS={"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff",
         "Referrer-Policy":"no-referrer","X-Frame-Options":"DENY",
         "Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'"}

def summary(store):
    if store is None:
        return None
    try:
        with closing(store.connect()) as conn, closing(conn.cursor()) as cur:
            if store.sqlite_path is None:
                cur.execute("SET TRANSACTION READ ONLY")
                cur.execute("SET LOCAL statement_timeout = '1500ms'")
            cur.execute("SELECT COUNT(*) FROM velia_company_v1")
            count=cur.fetchone()[0]
            cur.execute("""SELECT kind,COUNT(*),COALESCE(SUM(amount),0),COUNT(DISTINCT company)
                FROM velia_company_starter_events_v1 GROUP BY kind ORDER BY kind""")
            return {"companies":count,"events":cur.fetchall()}
    except Exception:
        return None

def setup_company_treasury(app, *, store, owner_session):
    async def handler(request):
        try:
            auth=await owner_session(request)
        except Exception:
            return web.Response(status=503,headers=HEADERS,text="Авторизация недоступна")
        if auth is None:
            return web.Response(status=404,headers=HEADERS,text="Not found")
        data=await asyncio.to_thread(summary,store)
        def e(value): return html.escape(str(value),quote=True)
        result="<p>Источник пока недоступен.</p>"
        if data is not None:
            label={"invoice":"Подтверждённые начисления","usage":"Расходы"}
            rows="".join("<tr><td>"+e(label.get(kind,"Другая операция"))+"</td><td>"+e(n)+"</td><td>"+e(total)+"</td><td>"+e(companies)+"</td></tr>" for kind,n,total,companies in data["events"])
            result=("<p>Компаний: "+e(data["companies"])+"</p><table><thead><tr><th>Операция</th><th>Количество</th><th>Токены</th><th>Компании</th></tr></thead><tbody>"+(rows or "<tr><td colspan='4'>Нет записей</td></tr>")+"</tbody></table>")
        return web.Response(content_type="text/html",headers=HEADERS,text="""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Казначей · Компания</title>
<style>body{background:#101118;color:#f5f6fb;font:16px system-ui;margin:24px auto;padding:0 15px;max-width:900px}a{color:#b5aaff}table{margin:20px 0;border-collapse:collapse;width:100%}td,th{padding:10px;border-bottom:1px solid #363747;text-align:left}p{color:#bcbfd1}.wrap{overflow:auto}</style>
<a href="/admin/owner/treasury">← Казначей</a><h1>Компании</h1><p>Отдельный источник корпоративных токенов</p><div class="wrap">"""+result+"""</div><p>Итоги событий за весь срок, не текущий баланс. Личные кошельки, проекты, документы и переписка не читаются. Оплата компании пока в пилоте, автоматический checkout не включён.</p></html>""")
    app.router.add_get("/admin/owner/treasury-company",handler)
