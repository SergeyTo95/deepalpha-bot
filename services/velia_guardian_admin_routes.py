"""Read-only SOC view using existing owner authentication."""
import admin_routes as core
from aiohttp import web
from services import velia_guardian_soc as soc
from services.velia_admin_security_service import is_admin_user


async def authorize(request):
    denied = await core._guard(request)
    if denied is not None:
        return denied
    session = request.get("velia_admin_session") or {}
    if not is_admin_user(session.get("admin_user_id", 0)):
        return web.Response(text="Forbidden", status=403)
    return None


async def status(request):
    denied = await authorize(request)
    if denied is not None:
        return denied
    return web.json_response(soc.snapshot(), headers={"Cache-Control": "no-store",
                                                       "X-Robots-Tag": "noindex, nofollow"})


async def index(request):
    denied = await authorize(request)
    if denied is not None:
        return denied
    data = soc.snapshot()
    escape = core._e
    state = "Включён" if data["enabled"] else "Не активирован"
    rows = "".join(
        f"<tr><td>{escape(x['event'])}</td><td>{escape(x['severity'])}</td>"
        f"<td>{escape(x['count'])}</td><td>{escape(x['age_seconds'])}</td>"
        f"<td>{escape(x['recommendation'])}</td></tr>" for x in data["incidents"]
    ) or "<tr><td colspan='5'>Нет зарегистрированных тревог в этом процессе.</td></tr>"
    body = (
        "<div class='card full'><h2>VELIA Guardian SOC</h2>"
        f"<p>Статус: {state}</p><p>Данные только текущего процесса, до 128 тревог за 24 часа. "
        "Перезапуск сбрасывает историю. Отсутствие тревог не означает отсутствие атак. "
        "Автоматические ответные действия выключены. Личные разговоры не анализируются.</p>"
        "<p><a href='/admin/guardian/status'>JSON status</a></p>"
        "<table><thead><tr><th>Событие</th><th>Риск</th><th>Количество</th>"
        "<th>Секунд назад</th><th>Рекомендация</th></tr></thead><tbody>"
        + rows + "</tbody></table></div>"
    )
    return web.Response(text=core._layout("Guardian", "Guardian", core._key(request), body),
                        content_type="text/html",
                        headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow"})


def setup_guardian_admin_routes(app):
    app.router.add_get("/admin/guardian", index)
    app.router.add_get("/admin/guardian/status", status)
