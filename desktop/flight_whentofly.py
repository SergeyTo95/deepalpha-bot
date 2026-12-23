"""Free WhentoFly indicative fare search; public rollout requires provider notice.

https://whentofly.io/terms permits shared backend, caching for ~1 hour and
commercial app integration; unchanged affiliate links are required. Their
integrator guide asks for contact before going public. No payment or booking.
"""
import os
import asyncio
import re
from decimal import Decimal,InvalidOperation
from datetime import datetime,timezone
from urllib.parse import urlsplit
from functools import lru_cache
from aiohttp import ClientSession,ClientTimeout,DummyCookieJar
from desktop.flight_offers import routes,_carrier_matches
from desktop.flight_queue import FlightQueue
from desktop.flight_octotrip import retry_after

ORIGIN='https://whentofly.io'
TAG='out-velia'
MAX_BYTES=2*1024*1024

@lru_cache(maxsize=1)
def shared_queue(dsn):return FlightQueue(dsn,provider='whentofly')

def enabled(user_id,owner=False):
    if os.getenv('VELIA_FLIGHT_WHENTOFLY_ENABLED','')!='1':return False
    allowed={s.strip() for s in os.getenv('VELIA_FLIGHT_WHENTOFLY_QA_USER_IDS','').split(',') if s.strip()}
    return owner is True or str(user_id) in allowed or os.getenv('VELIA_FLIGHT_WHENTOFLY_PUBLIC_READY','')=='1'

def make_query(route,params):
    origin,dest=route
    query={'from':'airport:'+origin,'to':'airport:'+dest,'earliest':params['departure'],
           'latest':params['return_date'] or params['departure'],'currency':params['currency'] or 'EUR',
           'cabin':params['cabin'],'top_n':15,'ch':TAG,'adults':params['adults']}
    if params['return_date']:
        days=(datetime.fromisoformat(params['return_date'])-datetime.fromisoformat(params['departure'])).days
        query.update(min_days=days,max_days=days)
    else:query['one_way']='true'
    if params['direct_only']:query['max_transfers']=0
    return query

def booking_url(value):
    if not isinstance(value,str) or len(value)>1500:return None
    try:u=urlsplit(value)
    except ValueError:return None
    if u.scheme=='https' and u.netloc=='whentofly.io' and re.fullmatch(r'/book/[A-Za-z0-9_-]{1,500}',u.path) and u.query=='ch='+TAG and not u.fragment:return value
    return None

def normalize(data,args,now=None):
    if not isinstance(data,dict) or not isinstance(data.get('results'),list) or not isinstance(data.get('metadata'),dict):return {'status':'provider_unavailable'}
    now=now or datetime.now(timezone.utc)
    meta=data['metadata'];rows=[]
    # A top-level freshness field describes only the top result. Individual
    # provenance is required before treating a row as a live observation.
    for pos,r in enumerate(data['results'][:50]):
        try:
            if r.get('outside_requested_window') is not False or r['origin_airport']!=args['from'][8:] or r['destination_airport']!=args['to'][8:]:continue
            if r['departure_date']!=args['earliest'] or r.get('return_date')!=(None if args.get('one_way') else args['latest']):continue
            if r.get('return_date') and (r.get('return_origin_airport')!=r['destination_airport'] or r.get('return_destination_airport')!=r['origin_airport']):continue
            if r.get('cabin')!=args['cabin'] or r.get('price_scope')!='per_adult':continue
            price=Decimal(str(r['price']['amount']));currency=r['price']['currency']
            if not price.is_finite() or price<=0 or price>100000000 or currency!=args['currency']:continue
            link=booking_url(r.get('book_url'))
            if not link:continue
            stops=r.get('transfers');retstops=r.get('return_transfers')
            if type(stops) is not int or stops<0 or (r.get('return_date') and (type(retstops) is not int or retstops<0)):continue
            if args.get('max_transfers')==0 and (stops or retstops):continue
            code=r.get('airline');name=r.get('airline_name')
            if not isinstance(code,str) or not re.fullmatch('[A-Z0-9]{2,3}',code):continue
            if not isinstance(name,str) or not 1<=len(name)<=100:name=code
            found=r.get('found_at')
            # Live status is verified for top result only unless a row explicitly reports it.
            freshness=r.get('freshness') or (meta.get('freshness') if pos==0 else None)
            if found:freshness='cached_indicators'
            if freshness not in {'live_observed','live_kiwi','cached_indicators'}:freshness='unverified'
            if found:
                try:found=datetime.fromisoformat(found.replace('Z','+00:00')).isoformat()
                except (TypeError,ValueError):found=None
            row={'route':[r['origin_airport'],r['destination_airport']],'departure':r['departure_date'],'return_date':r.get('return_date'),
                 'per_adult':str(price),'total':str(price*args['adults']),'currency':currency,'adults':args['adults'],
                 'carrier':name,'carrier_code':code,'stops':stops,'return_stops':retstops,'book_url':link,
                 'freshness':freshness,'found_at':found,'retrieved_at':now.isoformat()}
            rows.append(row)
        except (ValueError,TypeError,KeyError,InvalidOperation,AttributeError):continue
    return {'status':'ok','rows':rows,'partial':bool(meta.get('failed_months') or meta.get('refresh_hint') or (meta.get('completeness') or {}).get('status') in {'partial','unfinished'})}

async def fetch(args):
    async with ClientSession(timeout=ClientTimeout(total=16,connect=5),cookie_jar=DummyCookieJar(),trust_env=False) as session:
        async with session.get(ORIGIN+'/search',params=args,headers={'Accept':'application/json','User-Agent':'VELIA/1.0 (+https://velyoncore.ai)'},allow_redirects=False) as response:
            if response.status==403:return {'status':'provider_blocked'}
            if response.status in (429,503):return {'status':'rate_limited','retry_after':retry_after(response.headers.get('Retry-After'))}
            if response.status!=200:return {'status':'provider_unavailable'}
            chunks=[];size=0
            async for chunk in response.content.iter_chunked(65536):
                size+=len(chunk)
                if size>MAX_BYTES:return {'status':'provider_unavailable'}
                chunks.append(chunk)
            import json
            return normalize(json.loads(b''.join(chunks)),args)

def choose(pairs,results,params):
    rows=[];searched=[];partial=False
    for pair,data in zip(pairs,results):
        if data.get('status')!='ok':partial=True;continue
        searched.append(list(pair));partial|=bool(data.get('partial'))
        for r in data.get('rows',[]):
            if params['airline_only'] and not _carrier_matches({'name':r['carrier'],'iata_code':r['carrier_code']},params['airline']):continue
            if params['budget'] is not None and (r['currency']!=params['currency'] or Decimal(r['total'])>params['budget']):continue
            rows.append(r)
    if not rows:
        reason='no_matching_quotes' if searched else next((r.get('status') for r in results if r.get('status') in {'provider_blocked','queue_busy','rate_limited','queue_unavailable'}),'provider_unavailable')
        return {'status':reason,'recommendation':None,'provider':'WhentoFly'}
    rows.sort(key=lambda r:(Decimal(r['total']),r['stops']+(r['return_stops'] or 0)))
    # Even live rows here are indicative, not verified operating/baggage facts.
    return {'status':'indicative','recommendation':None,'indicative':rows[0],'compared':len(rows),'provider':'WhentoFly',
            'searched_routes':searched,'requested_routes':[list(r) for r in pairs],'partial':partial}

def metro_routes(params):
    """Two exact-airport samples within a single unambiguous named city.
    Never substitutes a nearby town or a different country.
    """
    import math,re
    from desktop.flight_offers import airport_data,_name,_distance
    rows=airport_data()['airports']
    def candidates(value):
        if re.fullmatch('[A-Z]{3}',value):return [r for r in rows if r[0]==value]
        found=[r for r in rows if _name(r[1])==_name(value)]
        if not found or len({r[2] for r in found})!=1:return []
        if any(12742*math.asin(math.sqrt(min(1,_distance(found[0],r))))>85 for r in found):return []
        return sorted(found,key=lambda r:(not bool(r[3]),r[0]))[:2]
    origins,destinations=candidates(params['origin']),candidates(params['destination'])
    pairs=[(o[0],d[0]) for o in origins for d in destinations if o[0]!=d[0]]
    return pairs[:2]

async def recommendation(params,user_id,*,queue=None,owner=False,metro=False):
    if not enabled(user_id,owner):return {'status':'not_configured','recommendation':None}
    dsn=os.getenv('VELIA_WEB_GUEST_DATABASE_URL')
    if not dsn and queue is None:return {'status':'queue_unavailable','recommendation':None}
    if params['children'] or params['baggage']!='unknown' or params['return_date']==params['departure']:
        return {'status':'provider_constraints','recommendation':None}
    pairs,scope=routes(params,3)
    if not pairs and metro and not params.get('destination_country'):
        pairs=metro_routes(params)
        if pairs:scope='metro_sample'
    if not pairs:return {'status':scope,'recommendation':None}
    queue=queue or shared_queue(dsn)
    results=await asyncio.gather(*(queue.search(make_query(route,params),fetch) for route in pairs))
    return {**choose(pairs,results,params),'scope':scope}
