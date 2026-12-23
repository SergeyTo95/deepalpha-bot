"""OctoTrip pilot (off until provider permits commercial integration).

Only one synthetic request was attempted: provider returned 403 ua_blocked.
Do not change identity, retry 403, or bypass the provider's restrictions.
No API key, payments, reservation, or identifying traveller data.
"""
import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from email.utils import parsedate_to_datetime
import json
import os
import re
from aiohttp import ClientSession, ClientTimeout, DummyCookieJar
from desktop.flight_queue import FlightQueue
from desktop.flight_offers import routes, _carrier_matches

ENDPOINT='https://mcp.octotrip.app/flights/mcp'
MAX_BYTES=2*1024*1024

@lru_cache(maxsize=1)
def shared_queue(dsn):
    return FlightQueue(dsn)

def arguments(route,p):
    return {'origin':route[0],'destination':route[1],'departure_date':p['departure'],
            'return_date':p['return_date'],'adults':p['adults'],'children':0,'infants':0,
            'trip_class':{'economy':'Y','business':'C'}[p['cabin']],
            'currency':p['currency'] or 'EUR','locale':'en'}

def _read_envelope(raw):
    # Streamable HTTP stateless response: one JSON-RPC result in an SSE event.
    try:
        if raw.lstrip().startswith('{'):envelope=json.loads(raw)
        else:
            events=[]
            for event in raw.replace('\r\n','\n').split('\n\n'):
                data='\n'.join(line[5:].lstrip() for line in event.splitlines() if line.startswith('data:'))
                if data:events.append(json.loads(data))
            envelope=next(e for e in events if e.get('id')==1)
        if envelope.get('id')!=1 or envelope.get('error'):return None
        result=envelope['result']
        if result.get('isError'):return None
        if isinstance(result.get('structuredContent'),dict):return result['structuredContent']
        content=result['content']
        if len(content)==1 and content[0].get('type')=='text':return json.loads(content[0]['text'])
    except (ValueError,TypeError,KeyError,StopIteration,AttributeError):pass
    return None

def _clean_leg(leg):
    try:
        origin,dest=leg['departure'],leg['arrival']
        dep=leg['departure_date']+'T'+leg['departure_time'];arr=leg['arrival_date']+'T'+leg['arrival_time']
        if not all(re.fullmatch('[A-Z]{3}',x) for x in (origin,dest)):return None
        datetime.fromisoformat(dep);datetime.fromisoformat(arr)
        number=leg['flight_number'];carrier=leg['carrier']
        if not isinstance(carrier,str) or not 1<=len(carrier)<=100 or not re.fullmatch('[A-Z0-9 ]{2,12}',number):return None
        # Only explicit operating-carrier evidence supports a strict airline requirement.
        operating=leg.get('operating_carrier')
        if not isinstance(operating,str) or len(operating)>100:operating=None
        return {'from':origin,'to':dest,'departure':dep,'arrival':arr,'carrier':carrier,'code':'','flight_number':number,'operating_carrier':operating}
    except (TypeError,ValueError,KeyError):return None

def normalize(data,args,now=None):
    """Cache sanitized evidence only, no affiliate URL, raw text or user identifier."""
    if not isinstance(data,dict):return {'status':'provider_unavailable'}
    if data.get('error')=='rate_limited':return {'status':'rate_limited'}
    if data.get('error')=='no_results':return {'status':'ok','rows':[]}
    query=data.get('query')
    if not isinstance(query,dict) or any(query.get(k)!=v for k,v in args.items() if k!='locale'):return {'status':'provider_unavailable'}
    if not isinstance(data.get('results'),list):return {'status':'provider_unavailable'}
    now=now or datetime.now(timezone.utc)
    rows=[]
    for r in data['results'][:50]:
        try:
            price=Decimal(str(r['price']))
            if not price.is_finite() or price<=0 or price>100000000 or r['currency']!=args['currency']:continue
            packed=[];stops=0;duration=0
            trips=[r['outbound']]
            if args['return_date']:trips.append(r['return'])
            elif r.get('return'):continue
            for i,trip in enumerate(trips):
                origin,dest=(args['origin'],args['destination']) if i==0 else (args['destination'],args['origin'])
                day=args['departure_date'] if i==0 else args['return_date']
                legs=trip['legs']
                if not 1<=len(legs)<=6:raise ValueError
                clean=[_clean_leg(x) for x in legs]
                if any(x is None for x in clean) or clean[0]['from']!=origin or clean[-1]['to']!=dest or clean[0]['departure'][:10]!=day:raise ValueError
                if any(a['to']!=b['from'] for a,b in zip(clean,clean[1:])):raise ValueError
                mins=trip['duration_minutes']
                if type(mins) is not int or not 0<mins<10000:raise ValueError
                duration+=mins;stops+=len(clean)-1;packed.append(clean)
            rows.append({'total':str(price),'currency':args['currency'],'segments':packed,'stops':stops,
                         'duration_minutes':duration,'baggage_confirmed':False,'all_travellers':1,
                         'route':[args['origin'],args['destination']],'retrieved_at':now.isoformat(),
                         'expires_at':(now+timedelta(minutes=2)).isoformat()})
        except (ValueError,TypeError,KeyError,InvalidOperation,AttributeError,IndexError):continue
    return {'status':'ok','rows':rows}

def retry_after(value):
    try:
        seconds=int(value)
    except (ValueError,TypeError):
        try:seconds=int((parsedate_to_datetime(value)-datetime.now(timezone.utc)).total_seconds())+1
        except (TypeError,ValueError,OverflowError):seconds=60
    return max(60,min(253402300799,seconds))

async def fetch(args):
    payload={'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'search','arguments':{k:v for k,v in args.items() if v is not None}}}
    async with ClientSession(timeout=ClientTimeout(total=16,connect=5),cookie_jar=DummyCookieJar(),trust_env=False) as session:
        async with session.post(ENDPOINT,json=payload,headers={'Accept':'application/json, text/event-stream'},allow_redirects=False) as response:
            if response.status==403:return {'status':'provider_blocked'}
            if response.status==429:return {'status':'rate_limited','retry_after':retry_after(response.headers.get('Retry-After'))}
            if response.status!=200:return {'status':'provider_unavailable'}
            chunks=[];size=0
            async for chunk in response.content.iter_chunked(65536):
                size+=len(chunk)
                if size>MAX_BYTES:return {'status':'provider_unavailable'}
                chunks.append(chunk)
            return normalize(_read_envelope(b''.join(chunks).decode()),args)

def rank(results,params,now=None):
    now=now or datetime.now(timezone.utc)
    rows=[];scope=[]
    for route,result in results:
        if result.get('status')!='ok':continue
        scope.append(list(route))
        for r in result.get('rows',[]):
            if datetime.fromisoformat(r['expires_at'])<=now:continue
            if params['direct_only'] and r['stops']:continue
            if params['budget'] is not None and (r['currency']!=params['currency'] or Decimal(r['total'])>params['budget']):continue
            legs=[s for trip in r['segments'] for s in trip]
            def matches(s):
                return _carrier_matches({'name':s.get('operating_carrier') or '', 'iata_code':''},params['airline'])
            if params['airline_only'] and any(not s.get('operating_carrier') or not matches(s) for s in legs):continue
            rows.append(r)
    if not rows:
        status='no_matching_quotes' if scope else next((x['status'] for _,x in results if x.get('status') in {'provider_blocked','queue_busy','rate_limited','queue_unavailable'}),'provider_unavailable')
        return {'status':status,'recommendation':None,'compared':0,'searched_routes':scope}
    rows.sort(key=lambda r:(Decimal(r['total']),r['stops'],r['duration_minutes']))
    return {'status':'recommendation','recommendation':rows[0],'compared':len(rows),'searched_routes':scope,'provider':'OctoTrip'}

async def recommendation(params,user_id,*,queue=None):
    # Both permission and owner pilot gates are required. No public activation.
    allowed={s.strip() for s in os.getenv('VELIA_FLIGHT_OCTOTRIP_QA_USER_IDS','').split(',') if s.strip()}
    if os.getenv('VELIA_FLIGHT_OCTOTRIP_ENABLED','')!='1' or os.getenv('VELIA_FLIGHT_OCTOTRIP_PROVIDER_APPROVED','')!='1' or str(user_id) not in allowed:
        return {'status':'not_configured','recommendation':None}
    dsn=os.getenv('VELIA_WEB_GUEST_DATABASE_URL')
    if not dsn and queue is None:return {'status':'queue_unavailable','recommendation':None}
    # Public schema does not clarify price basis for multiple passengers, nor
    # baggage or operating carrier contract. Do not guess.
    if params['adults']!=1 or params['children'] or params['baggage']!='unknown' or params['cabin'] not in {'economy','business'}:
        return {'status':'provider_constraints','recommendation':None}
    pairs,scope=routes(params,3)
    if not pairs:return {'status':scope,'recommendation':None}
    queue=queue or shared_queue(dsn)
    replies=await asyncio.gather(*(queue.search(arguments(route,params),fetch) for route in pairs))
    result=rank(list(zip(pairs,replies)),params)
    return {**result,'scope':scope,'requested_routes':[list(p) for p in pairs]}
