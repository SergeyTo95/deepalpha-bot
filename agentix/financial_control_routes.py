"""Explicit operator-only, read-only report. Never mount in the user relay."""
import asyncio
from aiohttp import web


def setup_financial_control_routes(app, *, control, authorize_operator):
    """authorize_operator is an async trusted server-side role check; no default."""
    if not callable(authorize_operator):
        raise TypeError('operator_authorization_required')
    slots = asyncio.Semaphore(2)

    def response(data, status=200):
        return web.json_response(data, status=status, headers={'Cache-Control':'no-store',
            'X-Content-Type-Options':'nosniff'})

    async def report(request):
        try:
            if await authorize_operator(request) is not True:
                return response({'ok':False,'error':'forbidden'},403)
            if not control.enabled:
                return response({'ok':False,'error':'financial_control_disabled'},503)
            async with slots:
                result=await asyncio.to_thread(control.report)
            return response({'ok':True,'report':result})
        except Exception:
            return response({'ok':False,'error':'financial_report_unavailable'},503)

    app.router.add_get('/internal/agentix/finance/report',report,allow_head=False)
