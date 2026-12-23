"""Owner-only aggregate charts, calculated on demand, no model calls or client libraries."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import html
from db.database import get_connection

PERIODS = (7, 30, 90)

# These queries are static, bounded by a time range and return no personal records.
QUERIES = {
    "accounts": """SELECT LEFT(created_at,10),COUNT(*) FROM users
        WHERE created_at >= %s AND created_at < %s
          AND LEFT(created_at,10) ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
        GROUP BY LEFT(created_at,10) ORDER BY 1""",
    "chat": """SELECT created_at::date::text, COUNT(*), COUNT(DISTINCT user_id),
        COUNT(*) FILTER (WHERE status='error'), AVG(latency_ms),
        SUM(estimated_cost_usd), COUNT(estimated_cost_usd)
        FROM velia_messages WHERE role='assistant' AND created_at >= %s AND created_at < %s
        GROUP BY created_at::date ORDER BY 1""",
    "payments": """SELECT confirmed_at::date::text, COUNT(*), SUM(expected_amount_usd),
        COUNT(expected_amount_usd)
        FROM velia_payment_intents WHERE status IN ('confirmed','fulfilled')
        AND confirmed_at >= %s AND confirmed_at < %s GROUP BY confirmed_at::date ORDER BY 1""",
    "models": """SELECT COALESCE(model,'unknown'),COUNT(*),SUM(estimated_cost_usd),COUNT(estimated_cost_usd)
        FROM velia_messages WHERE role='assistant' AND provider IS NOT NULL
        AND created_at >= %s AND created_at < %s GROUP BY model ORDER BY 2 DESC LIMIT 12""",
}


def period(value):
    try:
        n=int(value)
    except (ValueError, TypeError):
        return 30
    return n if n in PERIODS else 30


def collect(days, *, today=None):
    days=period(days)
    today=today or datetime.now(timezone.utc).date()
    dates=[(today-timedelta(days=days-1-i)).isoformat() for i in range(days)]
    stop=(today+timedelta(days=1)).isoformat()
    result={"dates":dates}
    try:
        conn=get_connection()
    except Exception:
        return result
    try:
        for name, query in QUERIES.items():
            try:
                with conn.cursor() as cur:
                    cur.execute("SET LOCAL statement_timeout = '1800ms'")
                    cur.execute("SET LOCAL TIME ZONE 'UTC'")
                    cur.execute(query,(dates[0],stop))
                    result[name]=cur.fetchall()
            except Exception:
                # Missing tables, no database connection, or timed-out queries
                # must not masquerade as measured zeroes.
                result[name]=None
            finally:
                conn.rollback()
    finally:
        conn.close()
    return result


def series(data):
    dates=data["dates"]
    output={}
    def rows(name):
        vals=data.get(name)
        return {str(v[0]):v[1:] for v in vals} if vals is not None else None
    accounts,chat,pay=rows("accounts"),rows("chat"),rows("payments")
    for label,source,i in (("accounts",accounts,0),("requests",chat,0),("active",chat,1),
                           ("errors",chat,2),("latency",chat,3),("cost",chat,4),("coverage",chat,5),
                           ("payments",pay,0),("amount",pay,1),("amount_coverage",pay,2)):
        if source is None:
            output[label]=[None]*len(dates)
        else:
            # No request means latency is undefined, not zero milliseconds.
            # Unknown cost values are None; days with no rows have zero known activity.
            default=None if label=="latency" else 0
            output[label]=[source[d][i] if d in source else default for d in dates]
    return output


def number(value):
    if value is None or isinstance(value,bool):
        return None
    try:
        val=Decimal(str(value))
        return val if val.is_finite() and val>=0 else None
    except (InvalidOperation,ValueError):
        return None


def esc(value):
    return html.escape(str(value),quote=True)


def fmt(value):
    val=number(value)
    if val is None:
        return "—"
    if val==val.to_integral():
        return str(int(val))
    return format(val.quantize(Decimal("0.000001")),"f").rstrip("0").rstrip(".")


def chart(title, dates, values, *, unit="", note="", coverage=None):
    vals=[number(v) for v in values]
    known=[v for v in vals if v is not None]
    if not known:
        return f"<article class='chart'><h2>{esc(title)}</h2><p>Нет измеренных данных за период.</p><p>{esc(note)}</p></article>"
    peak=max(known+[Decimal(1) if not unit=="USD" else Decimal("0.000001")])
    n=len(dates)
    width,height=640,184
    left,top,bottom=20,12,152
    span=width-left-20
    step=span/n
    bar_width=max(1,step*.72)
    grid="".join(f'<line x1="{left}" y1="{y}" x2="{width-20}" y2="{y}" stroke="#3c4051" stroke-dasharray="4 4"/>' for y in (top,top+(bottom-top)/2,bottom))
    pieces=[]
    for i,v in enumerate(vals):
        x=left+i*step+(step-bar_width)/2
        if v is None:
            # An explicit marker makes unavailable days distinguishable from measured zero.
            pieces.append(f'<path d="M{x:.2f},{bottom-4} h{bar_width:.2f}" stroke="#b0a98f"><title>{esc(dates[i])} · нет данных</title></path>')
        else:
            h=float(v/peak)*(bottom-top)
            y=bottom-h
            pieces.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{bar_width:.2f}" height="{max(1,h):.2f}" rx="1.5" fill="#a9a0ff"><title>{esc(dates[i])} · {esc(fmt(v))} {esc(unit)}</title></rect>')
    # Table remains available to keyboard/screen-reader users and precise comparisons.
    table_rows="".join(f"<tr><td>{esc(d)}</td><td>{esc(fmt(v))}</td>"+(f"<td>{esc(fmt(coverage[i]))}</td>" if coverage is not None else "")+"</tr>" for i,(d,v) in enumerate(zip(dates,vals)))
    extra="<th>Известных значений</th>" if coverage is not None else ""
    labels=f'<text x="{left}" y="176" fill="#a5abc0" font-size="12">{esc(dates[0][5:])}</text><text x="{width-20}" y="176" fill="#a5abc0" font-size="12" text-anchor="end">{esc(dates[-1][5:])}</text>'
    return f"""<article class='chart'><h2>{esc(title)}</h2><p>{esc(note)}</p>
    <div class='chart-scale'><span>Макс. {esc(fmt(max(known)))} {esc(unit)}</span><span>Минимум 0</span></div>
    <svg viewBox='0 0 {width} {height}' role='img' aria-label='{esc(title)}' xmlns='http://www.w3.org/2000/svg'>{grid}{''.join(pieces)}{labels}</svg>
    <details><summary>Точные значения по дням</summary><div class='table chart-table'><table><thead><tr><th>Дата UTC</th><th>{esc(unit or 'Значение')}</th>{extra}</tr></thead><tbody>{table_rows}</tbody></table></div></details></article>"""


def render(days):
    days=period(days)
    data=collect(days)
    values=series(data)
    dates=data["dates"]
    nav="".join(f"<a class='period {'selected' if n==days else ''}' href='/admin/owner/charts?days={n}'>{n} дней</a>" for n in PERIODS)
    specs=[
        ("Новые регистрации","accounts","","По дате создания аккаунта; записи без корректной даты не учтены.",None),
        ("Активные пользователи чата","active","","Уникальные аккаунты с сохранённым ответом за день, не все посетители сайта.",None),
        ("Запросы ИИ","requests","","Сохранённые ответы, не все внутренние вызовы модели.",None),
        ("Ошибки ответов","errors","","Ответы, завершившиеся со статусом error.",None),
        ("Средняя задержка","latency","мс","Только ответы с измеренной задержкой.",None),
        ("Учтённые расходы ИИ","cost","USD","Сумма известных оценок стоимости, не полный счёт провайдера; пробелы — стоимость неизвестна.","coverage"),
        ("Подтверждённые платежи","payments","","По дню подтверждения платёжной заявки.",None),
        ("Сумма подтверждённых заявок","amount","USD","Номинальная сумма подтверждённых заявок, не чистая выручка и не сверка зачислений.","amount_coverage"),
    ]
    charts="".join(chart(title,dates,values[key],unit=unit,note=note,coverage=values[cov] if cov else None) for title,key,unit,note,cov in specs)
    rows=data.get("models")
    if rows is None:
        model_table="<p>Данные моделей недоступны.</p>"
    elif not rows:
        model_table="<p>Нет сохранённых запросов к моделям.</p>"
    else:
        model_table="<div class='table'><table><thead><tr><th>Модель</th><th>Ответы</th><th>Учтённые USD</th><th>Охват</th></tr></thead><tbody>"+''.join(f"<tr><td>{esc(m)}</td><td>{esc(fmt(n))}</td><td>{esc(fmt(cost))}</td><td>{esc(fmt(c))} из {esc(fmt(n))}</td></tr>" for m,n,cost,c in rows)+"</tbody></table></div>"
    rankings=""
    if rows:
        max_n=max([number(row[1]) or Decimal(0) for row in rows]+[Decimal(1)])
        rankings="<div class='chart model-ranking'><h2>Частота использования</h2>"+''.join(
            f"<div class='rank-row'><span>{esc(m)}</span><strong>{esc(fmt(n))}</strong><div class='rank-track'><div style='width:{float((number(n) or Decimal(0))/max_n)*100:.2f}%'></div></div></div>" for m,n,_,_ in rows)+"</div>"
    return f"<p>История по UTC. Сегодняшний день ещё не завершён. Данные обновляются при открытии страницы; нет фоновых запросов.</p><div class='periods'>{nav}</div><section class='charts'>{charts}</section>{rankings}<h2>Модели по использованию</h2>{model_table}"
