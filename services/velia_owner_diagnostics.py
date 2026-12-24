"""Read-only account-authority diagnostics. No raw logs, prompts, user IDs or secrets."""
from datetime import datetime, timezone
import html
from db.database import get_connection

# Only established machine error codes are allowed to reach the admin UI;
# free-form exceptions, user content, URL fragments and credentials never do.
CODES = {
    "flash_timeout": ("Тайм-аут Flash", "Проверить время ответа worker/API и нагрузку."),
    "flash_provider_error": ("Ошибка провайдера Flash", "Проверить статус провайдера и резерв. Причина не уточняется без логов."),
    "flash_invalid_response": ("Неполный ответ Flash", "Проверить поток ответа; не повторять после показанного текста."),
    "flash_busy": ("Flash занят", "Проверить очередь и параллельность."),
    "flash_unavailable": ("Flash недоступен", "Проверить конфигурацию и доступность резервного маршрута."),
    "flash_daily_user_limit_exceeded": ("Дневной лимит пользователя", "Не является аварией провайдера."),
    "flash_daily_global_limit_exceeded": ("Лимит резервного worker", "Проверить бюджет и доступность основного маршрута."),
    "flash_context_too_long": ("Слишком длинный контекст", "Проверить размер входного текста."),
    "flash_attachments_unsupported": ("Вложения не поддерживаются", "Проверить режим обработки документов."),
    "generation_abandoned": ("Прерванная генерация", "Проверить перезапуски и истечение срока задания."),
    "generation_in_progress": ("Уже выполняется ответ", "Не является аварией провайдера."),
    "quantum_unavailable": ("Quantum недоступен", "Проверить настройки и состояние провайдера."),
    "quantum_timeout": ("Тайм-аут Quantum", "Проверить задержку и соединение."),
    "quantum_provider_error": ("Ошибка провайдера Quantum", "Посмотреть состояние провайдера."),
    "quantum_daily_user_limit_exceeded": ("Лимит пользователя Quantum", "Не является аварией."),
    "quantum_daily_global_limit_exceeded": ("Общий лимит Quantum", "Проверить текущую квоту."),
    "model_request_failed": ("Ошибка ответа модели", "Посмотреть системную диагностику."),
    "other": ("Другая / не классифицирована", "Точный текст ошибки скрыт для безопасности."),
}
PROVIDERS={"bonsai","velia-quantum","gemini","kimi","openai","anthropic","groq","zai","experiential"}
MODELS={"velia-flash:deepseek","velia-flash:qwen","velia-flash:luna","velia-flash","velia-quantum","velia-pro","bonsai"}


def collect(hours):
    hours = hours if hours in (1,24,168) else 24
    conn = get_connection()
    output={}
    args=(hours,)
    # Both queries aggregate in the DB. No content or raw error value leaves
    # storage; unknown values are grouped into a single constant in SQL.
    try:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = '1800ms'")
            cur.execute("""SELECT COUNT(*),
                COUNT(*) FILTER (WHERE status='completed'),COUNT(*) FILTER (WHERE status='error'),
                COUNT(*) FILTER (WHERE status='pending'),AVG(latency_ms),
                COUNT(latency_ms),MAX(created_at)
                FROM velia_messages WHERE role='assistant'
                AND created_at >= NOW() - %s * INTERVAL '1 hour'""",args)
            output["overall"]=cur.fetchone()
            cur.execute("""SELECT CASE WHEN error_code=ANY(%s) THEN error_code ELSE 'other' END AS code,
                COUNT(*),MAX(created_at)
                FROM velia_messages WHERE role='assistant' AND status='error'
                AND created_at >= NOW() - %s * INTERVAL '1 hour'
                GROUP BY 1 ORDER BY 2 DESC""",(list(CODES),hours))
            output["errors"]=cur.fetchall()
            cur.execute("""SELECT CASE WHEN provider=ANY(%s) THEN provider ELSE 'other' END AS route,
                CASE WHEN model=ANY(%s) THEN model ELSE 'other' END AS model_group,
                COUNT(*),COUNT(*) FILTER (WHERE status='completed'),
                COUNT(*) FILTER (WHERE status='error'),AVG(latency_ms),MAX(created_at)
                FROM velia_messages WHERE role='assistant'
                AND created_at >= NOW() - %s * INTERVAL '1 hour'
                GROUP BY 1,2 ORDER BY 3 DESC LIMIT 40""",(list(PROVIDERS),list(MODELS),hours))
            output["routes"]=cur.fetchall()
    finally:
        conn.close()
    return output


def esc(v):
    return html.escape("—" if v is None else str(v),quote=True)


def count(value):
    return esc(int(value)) if value is not None else "—"


def time_label(value):
    return esc(value.isoformat(timespec="minutes") if isinstance(value,datetime) else None)


def render(raw_hours):
    try:
        hours=int(raw_hours)
    except (ValueError,TypeError):
        hours=24
    hours=hours if hours in (1,24,168) else 24
    periods="".join(f"<a class='period {'selected' if n==hours else ''}' href='/admin/owner/diagnostics?hours={n}'>{label}</a>" for n,label in [(1,"1 час"),(24,"24 часа"),(168,"7 дней")])
    top = f"<p>Состояние по сохранённым ответам. Данные не являются проверкой доступности API в реальном времени. Обновляются только при открытии.</p><div class='periods'>{periods}</div>"
    try:
        data=collect(hours)
        total,ok,failed,pending,latency,measured,last=data["overall"]
    except Exception:
        return top+"<p>Диагностика временно недоступна; нули не подставлены.</p>"
    rate=f"{100*failed/total:.1f}%" if total else "—"
    cards=[("Ответы",count(total)),("Завершены",count(ok)),("Ошибки",count(failed)),("Доля ошибок",rate),("В ожидании",count(pending)),
           ("Средняя задержка",f"{float(latency):.0f} мс" if measured and latency is not None else "—")]
    summary="<div class='grid'>"+''.join(f"<div class='card'><small>{esc(label)}</small><strong>{esc(value)}</strong></div>" for label,value in cards)+"</div>"
    entries=[]
    for code,n,seen in data.get("errors") or []:
        title,tip=CODES.get(code,CODES["other"])
        entries.append(f"<tr><td>{esc(title)}<br><small>{esc(code if code in CODES else 'other')}</small></td><td>{count(n)}</td><td>{time_label(seen)}</td><td>{esc(tip)}</td></tr>")
    errors="<div class='table'><table><thead><tr><th>Причина</th><th>Ответы</th><th>Последняя</th><th>Что проверить</th></tr></thead><tbody>"+(''.join(entries) or "<tr><td colspan='4'>Зарегистрированных ошибок за период нет.</td></tr>")+"</tbody></table></div>"
    routes=[]
    for provider,model,n,succeeded,errors_count,avg,seen in data.get("routes") or []:
        routes.append(f"<tr><td>{esc(provider if provider in PROVIDERS else 'Не определён')}</td><td>{esc(model if model in MODELS else 'Другая модель')}</td><td>{count(n)}</td><td>{count(succeeded)}</td><td>{count(errors_count)}</td><td>{esc(round(float(avg))) if avg is not None else '—'}</td><td>{time_label(seen)}</td></tr>")
    breakdown="<div class='table'><table><thead><tr><th>Маршрут</th><th>Модель</th><th>Всего</th><th>Успех</th><th>Ошибки</th><th>мс</th><th>Последний ответ</th></tr></thead><tbody>"+(''.join(routes) or "<tr><td colspan='7'>Нет измерений.</td></tr>")+"</tbody></table></div>"
    return top+summary+f"<p>Последняя запись: {time_label(last)}</p><h2>Причины ошибок</h2>"+errors+"<h2>Маршруты</h2>"+breakdown+"<p>Успешный резервный ответ может скрывать сбой основной модели; для таких случаев пока необходимы серверные логи. Содержимое запросов и ключи не отображаются.</p>"
