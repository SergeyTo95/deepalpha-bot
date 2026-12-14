"""Explicit operator-only, read-only report. Never mount in the user relay."""
import asyncio
from html import escape
from aiohttp import web


def display(value, decimals=0):
    if value is None:
        return 'Нет подтверждённых данных'
    try:
        number=int(value)
    except (TypeError, ValueError):
        return 'Нет подтверждённых данных'
    sign='−' if number<0 else ''
    whole, fraction=divmod(abs(number),10**decimals)
    return sign+format(whole,',').replace(',',' ')+(('.'+str(fraction).zfill(decimals).rstrip('0')) if fraction else '')


def render_report(report):
    totals=report.get('totals') or {}
    snapshot=report.get('reserve_snapshot')
    fields=[('Recorded TRON deposits',report.get('deposits_usdt_atomic'),6,'USDT'),
            ('Attested usage revenue',totals.get('attested_revenue_usd_micros'),6,'USD'),
            ('Recorded compute cost',totals.get('recorded_cost_usd_micros'),6,'USD'),
            ('Developer cash allocation (informational)',totals.get('attested_developer_usd_micros'),6,'USD'),
            ('Contribution (not net profit)',totals.get('contribution_usd_micros'),6,'USD'),
            ('Gross developer accrual',totals.get('gross_developer_credits'),0,'credits'),
            ('Paid / bonus / unknown credits: paid',totals.get('paid_credits'),0,'credits'),
            ('Bonus credits',totals.get('bonus_credits'),0,'credits'),
            ('Unknown credits',totals.get('unknown_credits'),0,'credits'),
            ('Open reservations',report.get('reserved_credits'),0,'credits'),
            ('Runs missing costs',totals.get('missing_cost_runs'),0,'runs'),
            ('Runs missing funding',totals.get('missing_funding_runs'),0,'runs')]
    cards=''.join('<article><small>'+escape(label)+'</small><strong>'+escape(display(value,places))+'</strong><span>'+escape(unit)+'</span></article>' for label,value,places,unit in fields)
    reserve='Not observed' if not snapshot else display(snapshot.get('usdt_atomic'),6)+' USDT'+(' (stale)' if snapshot.get('stale') else ' (recorded observation)')
    rows=''.join('<tr><td>'+escape(str(a.get('agent_id','')))+'</td><td>'+escape(display(a.get('runs')))+'</td><td>'+escape(display(a.get('contribution_usd_micros'),6))+'</td><td>'+('Complete' if a.get('evidence_complete') is True else 'Incomplete')+'</td></tr>' for a in (report.get('agents') or [])[:100])
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Agentix Financial Control</title>'
        '<style>body{font:16px system-ui;background:#111827;color:#f3f4f6;margin:0;padding:24px}main{max-width:1100px;margin:auto}h1{font-size:28px}p,small,span{color:#cbd5e1}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}article{border:1px solid #374151;border-radius:10px;padding:15px;display:flex;flex-direction:column;gap:5px}strong{font-size:22px;overflow-wrap:anywhere}table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:10px;border-bottom:1px solid #374151;overflow-wrap:anywhere}.table{overflow:auto}</style></head><body><main>'
        '<h1>Agentix Financial Control</h1><p>Read-only operator report. Payouts disabled. Recorded data is not audited profit or proof of solvency.</p><section class="grid">'+cards+'</section><h2>Treasury</h2><p>'+escape(reserve)+'</p><p>Payout coverage: not established.</p><h2>Agent economics</h2><div class="table"><table><thead><tr><th>Agent</th><th>Runs</th><th>Contribution (USD)</th><th>Evidence</th></tr></thead><tbody>'+rows+'</tbody></table></div></main></body></html>')


def setup_financial_control_routes(app, *, control, authorize_operator, prefix="/internal/agentix/finance"):
    """authorize_operator is an async trusted server-side role check; no default."""
    if prefix not in ('/internal/agentix/finance','/admin/agentix-finance'):
        raise ValueError('invalid_operator_route')
    if not callable(authorize_operator):
        raise TypeError('operator_authorization_required')
    slots = asyncio.Semaphore(2)
    headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
             'Referrer-Policy':'no-referrer','X-Frame-Options':'DENY',
             'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}

    def response(data, status=200):
        return web.json_response(data, status=status, headers=headers)

    async def report(request):
        try:
            if await authorize_operator(request) is not True:
                return response({'ok':False,'error':'forbidden'},403)
            if not control.enabled:
                return response({'ok':False,'error':'financial_control_disabled'},503)
            async with slots:
                result=await asyncio.to_thread(control.report)
            if request.path==prefix:
                return web.Response(text=render_report(result),content_type='text/html',headers=headers)
            return response({'ok':True,'report':result})
        except Exception:
            return response({'ok':False,'error':'financial_report_unavailable'},503)

    app.router.add_get(prefix+'/report',report,allow_head=False)
    app.router.add_get(prefix,report,allow_head=False)
