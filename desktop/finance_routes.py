"""Session authenticated financial calculations and explicit snapshot persistence."""
import asyncio
import logging
import os
from aiohttp import web
from desktop.finance import FinanceError, analyze, fields, today, zone
from desktop.finance_store import FinanceStore
from desktop.finance_center import calculate, catalog
from desktop.finance_import import preview_csv, prepare_import
from desktop.finance_market import ecb_rate, sec_filings
from desktop.finance_advanced import advanced
from desktop.finance_plans import edit_plans, report as plans_report
from desktop.finance_autopilot import build_attention
from desktop.finance_research import sec_annual, peer_comparison, macro_history, country_catalog
from desktop.finance_terminal import indicators, public_candles
from desktop.finance_paper import edit_paper
from desktop.finance_quotes import QuoteCache, configured as quotes_configured
from velia_desktop_routes import AuthenticationUnavailable

logger = logging.getLogger(__name__)


def setup_finance_routes(app, *, session_for, same_origin, json_response, store=None):
    if store is None:
        dsn = os.getenv('VELIA_WEB_GUEST_DATABASE_URL')
        secret = os.getenv('VELIA_WEB_SESSION_KEY')
        if dsn and secret:
            store = FinanceStore(dsn, session_key=secret)
    async def lifecycle(application):
        if store:
            await asyncio.to_thread(store.initialize)
        yield
    app.cleanup_ctx.append(lifecycle)

    async def handle(request):
        if not same_origin(request):
            return json_response({'ok': False, 'error': 'invalid_origin'}, 403)
        try:
            session = await session_for(request)
            if not session:
                return json_response({'ok': False, 'error': 'unauthorized'}, 401)
            data = await request.clone(client_max_size=64*1024).json()
            fields(data, (), ('snapshot', 'reserve_months', 'revision', 'confirmed', 'query', 'edit', 'time_zone', 'operation_id'))
            action = request.match_info['action']
            time_zone = data.get('time_zone', 'UTC')
            zone(time_zone)
            query = data.get('query')
            if query is not None and not isinstance(query, dict):
                raise FinanceError('finance_invalid_period')
            query = {**(query or {})}
            query.setdefault('time_zone', time_zone)
            if action == 'context':
                saved = await asyncio.to_thread(store.load, session.user_id) if store else {'revision': '', 'snapshot': None}
                snapshot = saved['snapshot']
                return json_response({'ok': True, 'configured': store is not None, 'revision': saved['revision'],
                    'today': today(time_zone).isoformat(), 'time_zone': time_zone,
                    'accounts': [{k: a[k] for k in ('id', 'project', 'currency')} for a in snapshot['accounts']] if snapshot else [],
                    'assets': [{**{k: a[k] for k in ('id', 'project', 'asset_type', 'name', 'symbol', 'unit')},
                                'identity': a.get('identity', {})}
                               for a in snapshot.get('assets', [])[:20]] if snapshot else [],
                    'asset_count': len(snapshot.get('assets', [])) if snapshot else 0,
                    'period_start': snapshot['period_start'] if snapshot else None,
                    'period_end': snapshot['period_end'] if snapshot else None,
                    'transaction_count': len(snapshot['transactions']) if snapshot else 0})
            if action == 'analyze' and data.get('snapshot') is not None:
                result = analyze(data['snapshot'], reserve_months=data.get('reserve_months', 6), query=query)
                return json_response({'ok': True, 'report': result, 'saved': False})
            if store is None:
                raise FinanceError('finance_storage_unavailable', 503)
            if action == 'load':
                result = await asyncio.to_thread(store.load, session.user_id)
            elif action == 'analyze':
                saved = await asyncio.to_thread(store.load, session.user_id)
                if saved['snapshot'] is None:
                    raise FinanceError('finance_snapshot_required', 409)
                result = {'report': analyze(saved['snapshot'], reserve_months=data.get('reserve_months', 6), query=query), 'saved': True}
            elif action in ('preview', 'mutate'):
                if not isinstance(data.get('revision'), str) or len(data['revision']) > 64:
                    raise FinanceError('finance_invalid_revision')
                # Validate query/reserve options before committing an accounting edit.
                snapshot, change = await asyncio.to_thread(store.preview_edit, session.user_id, data.get('edit'),
                    data['revision'], time_zone=time_zone, operation_id=data.get('operation_id'))
                report = analyze(snapshot, reserve_months=data.get('reserve_months', 6), query=query)
                result = {'change': change, 'report': report, 'revision': data['revision']}
                if action == 'mutate':
                    if data.get('confirmed') is not True:
                        raise FinanceError('finance_confirmation_required', 409)
                    saved, _ = await asyncio.to_thread(store.apply_edit, session.user_id, data.get('edit'),
                        data['revision'], time_zone=time_zone, operation_id=data.get('operation_id'))
                    result.update(saved)
            elif action in ('save', 'delete'):
                if data.get('confirmed') is not True:
                    raise FinanceError('finance_confirmation_required', 409)
                if not isinstance(data.get('revision'), str) or len(data['revision']) > 64:
                    raise FinanceError('finance_invalid_revision')
                if action == 'save':
                    result = await asyncio.to_thread(store.save, session.user_id, data.get('snapshot'), data['revision'])
                else:
                    await asyncio.to_thread(store.delete, session.user_id, data['revision'])
                    result = {'deleted': True}
            return json_response({'ok': True, **result})
        except FinanceError as exc:
            return json_response({'ok': False, 'error': exc.code}, exc.status)
        except web.HTTPRequestEntityTooLarge:
            return json_response({'ok': False, 'error': 'finance_request_too_large'}, 413)
        except AuthenticationUnavailable:
            return json_response({'ok': False, 'error': 'authentication_unavailable'}, 503)
        except (ValueError, TypeError, UnicodeDecodeError):
            return json_response({'ok': False, 'error': 'finance_invalid_data'}, 400)
        except Exception:
            # Do not log account contents or exception text containing financial values.
            logger.error('VELIA_FINANCE_STORAGE_FAILED')
            return json_response({'ok': False, 'error': 'finance_storage_unavailable'}, 503)
    app.router.add_post('/web-api/v1/finance/{action:context|load|analyze|preview|mutate|save|delete}', handle)

    market_slots = asyncio.Semaphore(2)
    quote_cache = QuoteCache()

    async def center(request):
        if not same_origin(request):
            return json_response({'ok': False, 'error': 'invalid_origin'}, 403)
        try:
            session = await session_for(request)
            if not session:
                return json_response({'ok': False, 'error': 'unauthorized'}, 401)
            data = await request.clone(client_max_size=64*1024).json()
            action = request.match_info['action']
            if action == 'catalog':
                fields(data, ())
                report = catalog()
            elif action == 'calculate':
                fields(data, ('tool', 'inputs', 'currency'))
                report = calculate(data['tool'], data['inputs'], data['currency'])
            elif action == 'import-preview':
                fields(data, ('csv',))
                report = preview_csv(data['csv'])
            elif action in ('import-stage','import-commit'):
                fields(data, ('csv','revision','operation_id') if action=='import-stage'
                       else ('csv','revision','operation_id','preview_hash','confirmed'))
                if store is None:
                    raise FinanceError('finance_storage_unavailable',503)
                saved = await asyncio.to_thread(store.load, session.user_id)
                if saved['revision'] != data['revision']:
                    raise FinanceError('finance_revision_conflict',409)
                candidate, report = await asyncio.to_thread(prepare_import,saved['snapshot'],data['csv'],
                                                            data['revision'],data['operation_id'])
                if action=='import-commit':
                    import hmac
                    if (data['confirmed'] is not True or not isinstance(data['preview_hash'],str)
                            or not hmac.compare_digest(report['preview_hash'],data['preview_hash'])):
                        raise FinanceError('finance_confirmation_required',409)
                    result=await asyncio.to_thread(store.save,session.user_id,candidate,saved['revision'])
                    report={**result,'count':report['count'],'saved':True,'reconciled':False}
            elif action == 'attention':
                fields(data,(),('time_zone',))
                if store is None:
                    raise FinanceError('finance_storage_unavailable',503)
                plans=await asyncio.to_thread(store.load_plans,session.user_id)
                snapshot=await asyncio.to_thread(store.load,session.user_id)
                report=await asyncio.to_thread(build_attention,plans['plans'],snapshot['snapshot'],today(data.get('time_zone','UTC')))
            elif action in ('plans-load','plans-preview','plans-commit','plans-report'):
                if store is None:
                    raise FinanceError('finance_storage_unavailable',503)
                saved=await asyncio.to_thread(store.load_plans,session.user_id)
                if action=='plans-load':
                    fields(data,())
                    report=saved
                elif action=='plans-report':
                    fields(data,('month',),('time_zone',))
                    snapshot=await asyncio.to_thread(store.load,session.user_id)
                    report=await asyncio.to_thread(plans_report,saved['plans'],snapshot['snapshot'],
                                                   data['month'],today(data.get('time_zone','UTC')))
                else:
                    fields(data,('edit','revision') if action=='plans-preview'
                           else ('edit','revision','preview_hash','confirmed'))
                    if saved['revision']!=data['revision']:
                        raise FinanceError('finance_revision_conflict',409)
                    import hashlib, hmac, json
                    candidate,change=edit_plans(saved['plans'],data['edit'])
                    digest=hashlib.sha256(json.dumps({'revision':saved['revision'],'change':change},
                                    ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
                    report={'change':change,'preview_hash':digest,'revision':saved['revision'],'saved':False}
                    if action=='plans-commit':
                        if (data['confirmed'] is not True or not isinstance(data['preview_hash'],str)
                                or not hmac.compare_digest(digest,data['preview_hash'])):
                            raise FinanceError('finance_confirmation_required',409)
                        result=await asyncio.to_thread(store.save_plans,session.user_id,candidate,saved['revision'])
                        report={**result,'saved':True}
            elif action in ('paper-load','paper-preview','paper-commit','paper-delete'):
                if store is None:raise FinanceError('finance_storage_unavailable',503)
                if action=='paper-load':
                    fields(data,())
                    saved=await asyncio.to_thread(store.load_paper,session.user_id)
                    report={'revision':saved['revision'],'report':saved['report']}
                else:
                    fields(data,('revision','confirmed') if action=='paper-delete' else
                           ('revision','edit') if action=='paper-preview' else ('revision','edit','confirmed','preview_hash'))
                    saved=await asyncio.to_thread(store.load_paper,session.user_id)
                    if data['revision']!=saved['revision']:raise FinanceError('finance_revision_conflict',409)
                    if action=='paper-delete':
                        if data['confirmed'] is not True or not saved['revision']:raise FinanceError('finance_confirmation_required',409)
                        await asyncio.to_thread(store.delete_paper,session.user_id,saved['revision'])
                        report={'revision':'','report':None}
                    else:
                        import hashlib,hmac,json
                        fund,result=await asyncio.to_thread(edit_paper,saved['fund'],data['edit'])
                        digest=hashlib.sha256(json.dumps({'revision':saved['revision'],'fund':fund},sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
                        report={'revision':saved['revision'],'report':result,'preview_hash':digest,'saved':False}
                        if action=='paper-commit':
                            if data['confirmed'] is not True or not isinstance(data['preview_hash'],str) or not hmac.compare_digest(digest,data['preview_hash']):
                                raise FinanceError('finance_confirmation_required',409)
                            revision=await asyncio.to_thread(store.save_paper,session.user_id,fund,saved['revision'])
                            report={**revision,'report':result,'saved':True}
            elif action == 'advanced':
                fields(data, ('tool', 'inputs'))
                report = await asyncio.to_thread(advanced, data['tool'], data['inputs'])
            elif action == 'paper-quotes-status':
                fields(data,())
                report={'configured':quotes_configured(),'source':'CoinMarketCap','currency':'USD','cache_seconds':300,'valuation_only':True}
            elif action == 'paper-quotes':
                fields(data,())
                if market_slots.locked():
                    return json_response({'ok':False,'error':'finance_market_busy'},429)
                async with market_slots:
                    report=await asyncio.to_thread(quote_cache.load)
            elif action == 'terminal-analyze':
                fields(data,('candles','interval'))
                from datetime import datetime, timezone
                report=await asyncio.to_thread(indicators,data['candles'],data['interval'],int(datetime.now(timezone.utc).timestamp()))
                report.update(source='User-supplied candles',production_qualified=False)
            elif action == 'terminal-market':
                fields(data,('pair','interval'))
                if market_slots.locked():
                    return json_response({'ok':False,'error':'finance_market_busy'},429)
                async with market_slots:
                    report=await asyncio.to_thread(public_candles,data['pair'],data['interval'])
            elif action == 'research-peers':
                fields(data,('companies',))
                report=peer_comparison(data)
            elif action == 'research-countries':
                fields(data,())
                if market_slots.locked():
                    return json_response({'ok':False,'error':'finance_market_busy'},429)
                async with market_slots:
                    report=await asyncio.to_thread(country_catalog)
            elif action in ('research-annual','research-macro'):
                fields(data,('cik','accession','start','end','as_of') if action=='research-annual'
                       else ('country','indicator'))
                if market_slots.locked():
                    return json_response({'ok':False,'error':'finance_market_busy'},429)
                async with market_slots:
                    if action=='research-annual':
                        report=await asyncio.to_thread(sec_annual, data['cik'],data['accession'],data['start'],data['end'],data['as_of'])
                    else:
                        report=await asyncio.to_thread(macro_history,data['country'],data['indicator'])
            elif action == 'sec':
                fields(data, ('cik',))
                if market_slots.locked():
                    return json_response({'ok': False, 'error': 'finance_market_busy'}, 429)
                async with market_slots:
                    report = await asyncio.to_thread(sec_filings, data['cik'])
            elif action == 'ecb':
                fields(data, ('currency',))
                if market_slots.locked():
                    return json_response({'ok': False, 'error': 'finance_market_busy'}, 429)
                async with market_slots:
                    report = await asyncio.to_thread(ecb_rate, data['currency'])
            else:
                return json_response({'ok': False, 'error': 'unknown_action'}, 404)
            response = json_response({'ok': True, 'result': report})
            response.headers['Cache-Control'] = 'no-store'
            return response
        except FinanceError as exc:
            return json_response({'ok': False, 'error': exc.code}, exc.status)
        except web.HTTPRequestEntityTooLarge:
            return json_response({'ok': False, 'error': 'finance_request_too_large'}, 413)
        except AuthenticationUnavailable:
            return json_response({'ok': False, 'error': 'authentication_unavailable'}, 503)
        except Exception:
            logger.warning('VELIA_FINANCE_CENTER_REQUEST_FAILED')
            return json_response({'ok': False, 'error': 'finance_center_unavailable'}, 503)
    app.router.add_post('/web-api/v1/finance/center/{action:catalog|calculate|import-preview|import-stage|import-commit|ecb|advanced|sec|plans-load|plans-preview|plans-commit|plans-report|attention|research-annual|research-peers|research-macro|research-countries|terminal-analyze|terminal-market|paper-load|paper-preview|paper-commit|paper-delete|paper-quotes-status|paper-quotes}', center)
