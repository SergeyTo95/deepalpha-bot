"""Deterministic, read-only live-fare recommendation. Disabled by default.

Provider quotes are not guaranteed final prices or reservations. No orders,
payments, traveller identities, user prompts, or arbitrary URL requests.
"""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from functools import lru_cache
import asyncio
import json
import math
import os
import re
import unicodedata
from aiohttp import ClientSession, ClientTimeout, DummyCookieJar
from desktop.flight_airlines import match_airline

MAX_BYTES=4*1024*1024
MAX_RESULTS=300


def _name(text):
    return ''.join(c for c in unicodedata.normalize('NFKC',str(text)).casefold() if c.isalnum())


@lru_cache(maxsize=1)
def airport_data():
    try:return json.loads(Path(__file__).with_name('flight_airports.json').read_text())
    except (OSError,ValueError):return {'airports':[],'countries':{}}


def _airport_code(value):
    if re.fullmatch('[A-Z]{3}',value):return value
    matches={r[0] for r in airport_data()['airports'] if _name(r[1])==_name(value)}
    return next(iter(matches)) if len(matches)==1 else None


def _distance(a,b):
    lat1,lon1,lat2,lon2=map(math.radians,[a[4],a[5],b[4],b[5]])
    return math.sin((lat2-lat1)/2)**2+math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2


def routes(params,limit=1):
    origin=_airport_code(params['origin'])
    if not origin:return [],'airport_required'
    country=params.get('destination_country')
    if country:
        if limit<2:return [],'country_pilot_disabled'
        rows=airport_data()['airports'];origin_row=next((r for r in rows if r[0]==origin),None)
        matches=[r for r in rows if r[2]==country and r[0]!=origin]
        if not matches:return [],'airport_required'
        large=[r for r in matches if r[3]] or matches
        large.sort(key=lambda r:(_distance(origin_row,r) if origin_row else 0,r[0]))
        destinations=list(dict.fromkeys(r[0] for r in large))[:limit]
        return [(origin,d) for d in destinations],'country_sample'
    destination=_airport_code(params['destination'])
    if not destination or destination==origin:return [],'airport_required'
    return [(origin,destination)],'route'


def _iso(value):
    d=datetime.fromisoformat(value.replace('Z','+00:00'))
    if d.tzinfo is None:raise ValueError
    return d


def _place_matches(place,code):
    return isinstance(place,dict) and code in {place.get('iata_code'),place.get('iata_city_code')}


def _carrier_matches(carrier,name):
    if not name:return True
    if not isinstance(carrier,dict):return False
    aliases={_name(name)}
    entry=match_airline(name)
    if entry:aliases.update(_name(v) for v in entry['names']+entry['codes'])
    return bool(aliases & {_name(carrier.get('name','')),_name(carrier.get('iata_code',''))})


def _duration(value):
    m=re.fullmatch(r'P(?:(\d+)D)?T(?:(\d+)H)?(?:(\d+)M)?',str(value))
    return int(m[1] or 0)*1440+int(m[2] or 0)*60+int(m[3] or 0) if m else 999999


def _candidate(offer,params,route,now):
    try:
        if offer.get('live_mode') is False or _iso(offer['expires_at']).timestamp()<=now.timestamp()+60:return None
        amount=Decimal(offer['total_amount']);currency=offer['total_currency']
        if not amount.is_finite() or amount<=0 or amount>100000000 or not re.fullmatch('[A-Z]{3}',currency):return None
        if params.get('budget') is not None and (currency!=params['currency'] or amount>params['budget']):return None
        slices=offer['slices'];passengers=offer['passengers'];headcount=params['adults']+params['children']
        if len(passengers)!=headcount or len(slices)!=(2 if params['return_date'] else 1):return None
        ids={p['id'] for p in passengers}
        if len(ids)!=headcount:return None
        itineraries=[];stops=0;duration=0;preferred=True
        for i,s in enumerate(slices):
            origin,destination=route if i==0 else tuple(reversed(route))
            day=params['departure'] if i==0 else params['return_date']
            segments=s['segments']
            if not 1<=len(segments)<=6 or params['direct_only'] and len(segments)!=1:return None
            if not _place_matches(segments[0]['origin'],origin) or not _place_matches(segments[-1]['destination'],destination) or segments[0]['departing_at'][:10]!=day:return None
            stops+=len(segments)-1;duration+=_duration(s.get('duration'))
            packed=[]
            previous=None
            for seg in segments:
                operating=seg['operating_carrier'];matches=_carrier_matches(operating,params.get('airline'))
                preferred &= matches
                if params.get('airline_only') and not matches:return None
                orig,dest=seg['origin']['iata_code'],seg['destination']['iata_code']
                if previous is not None and previous!=orig:return None
                previous=dest
                if not all(re.fullmatch('[A-Z]{3}',v) for v in (orig,dest)):return None
                per=seg['passengers']
                if len(per)!=headcount or {p['passenger_id'] for p in per}!=ids or any(p.get('cabin_class')!=params['cabin'] for p in per):return None
                bag=params['baggage']
                if bag!='unknown':
                    bagtype={'checked':'checked','carry_on':'carry_on','personal':'personal_item'}[bag]
                    if any(not any(b.get('type')==bagtype and type(b.get('quantity')) is int and b['quantity']>=1 for b in p.get('baggages',[])) for p in per):return None
                dep,arr=seg['departing_at'],seg['arriving_at']
                if 'T' not in dep or 'T' not in arr:return None
                datetime.fromisoformat(dep);datetime.fromisoformat(arr)
                number=str(seg.get('operating_carrier_flight_number',''))[:12]
                packed.append({'from':orig,'to':dest,'departure':dep,'arrival':arr,'carrier':str(operating['name'])[:120],
                               'code':str(operating.get('iata_code',''))[:3],'flight_number':number})
            itineraries.append(packed)
        return {'total':str(amount),'currency':currency,'expires_at':offer['expires_at'],'segments':itineraries,
                'stops':stops,'duration_minutes':duration if duration<999999 else None,'preferred_carrier':preferred,
                'baggage_confirmed':params['baggage']!='unknown','all_travellers':headcount,'route':list(route)}
    except (KeyError,TypeError,ValueError,InvalidOperation,AttributeError,IndexError,OverflowError):return None


def rank_quotes(responses,params,now=None):
    """Only live provider responses, exact route/date/party constraints, same currency."""
    now=now or datetime.now(timezone.utc)
    rows=[]
    for route,response in responses:
        data=response.get('data',{}) if isinstance(response,dict) else {}
        if not isinstance(data,dict) or data.get('live_mode') is not True:continue
        offers=data.get('offers')
        if not isinstance(offers,list):continue
        for offer in offers[:MAX_RESULTS]:
            if isinstance(offer,dict):
                candidate=_candidate(offer,params,route,now)
                if candidate:rows.append(candidate)
    if not rows:return {'status':'no_matching_quotes','recommendation':None,'compared':0}
    if len({r['currency'] for r in rows})!=1:return {'status':'mixed_currencies','recommendation':None,'compared':len(rows)}
    rows.sort(key=lambda r:(Decimal(r['total']),r['stops'],r['duration_minutes'] if r['duration_minutes'] is not None else 999999,not r['preferred_carrier']))
    return {'status':'recommendation','recommendation':rows[0],'compared':len(rows),'scope_note':'eligible received quotes, at most 300 per route'}


async def _fetch(token,route,params):
    origin,destination=route
    slices=[{'origin':origin,'destination':destination,'departure_date':params['departure']}]
    if params['return_date']:slices.append({'origin':destination,'destination':origin,'departure_date':params['return_date']})
    payload={'data':{'slices':slices,'passengers':[{'type':'adult'} for _ in range(params['adults'])],
        'cabin_class':params['cabin'],'max_connections':0 if params['direct_only'] else 2}}
    headers={'Authorization':'Bearer '+token,'Duffel-Version':'v2','Accept':'application/json','Content-Type':'application/json'}
    async with ClientSession(timeout=ClientTimeout(total=20,connect=5),cookie_jar=DummyCookieJar(),trust_env=False) as session:
        async with session.post('https://api.duffel.com/air/offer_requests',params={'return_offers':'true','supplier_timeout':'15000'},
                headers=headers,json=payload,allow_redirects=False) as response:
            if response.status not in (200,201):return {}
            chunks=[];size=0
            async for chunk in response.content.iter_chunked(65536):
                size+=len(chunk)
                if size>MAX_BYTES:return {}
                chunks.append(chunk)
            return json.loads(b''.join(chunks))


async def live_recommendation(params,user_id,*,fetch=None,owner=False):
    """Owner-authorised allowlisted pilot only, no requests when disabled."""
    from desktop.flight_whentofly import enabled as whentofly_enabled
    if whentofly_enabled(user_id,owner):
        from desktop.flight_whentofly import recommendation
        return await recommendation(params,user_id,owner=owner)
    if os.getenv('VELIA_FLIGHT_OCTOTRIP_ENABLED','')=='1':
        from desktop.flight_octotrip import recommendation
        return await recommendation(params,user_id)
    token=os.getenv('VELIA_FLIGHT_DUFFEL_API_KEY','').strip()
    allowed={x.strip() for x in os.getenv('VELIA_FLIGHT_DUFFEL_QA_USER_IDS','').split(',') if x.strip()}
    if os.getenv('VELIA_FLIGHT_DUFFEL_LIVE_ENABLED','').lower() not in {'1','true'} or not token or not token.startswith('duffel_live_') or str(user_id) not in allowed:
        return {'status':'not_configured','recommendation':None}
    if params['children']:return {'status':'child_ages_required','recommendation':None}
    try:limit=max(1,min(3,int(os.getenv('VELIA_FLIGHT_DUFFEL_MAX_SEARCHES','1'))))
    except ValueError:limit=1
    pairs,scope=routes(params,limit)
    if not pairs:return {'status':scope,'recommendation':None}
    fetch=fetch or _fetch
    responses=[]
    for route in pairs:
        try:responses.append((route,await fetch(token,route,params)))
        except Exception:continue
    result=rank_quotes(responses,params)
    confirmed=[list(p) for p,x in responses if isinstance(x,dict) and isinstance(x.get('data'),dict) and x['data'].get('live_mode') is True and isinstance(x['data'].get('offers'),list)]
    if not confirmed:result={'status':'provider_unavailable','recommendation':None}
    return {**result,'scope':scope,'searched_routes':confirmed,'requested_routes':[list(p) for p in pairs]}
