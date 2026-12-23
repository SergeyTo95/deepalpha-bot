"""A bounded trip dossier: independent supplier leads, indicative budget, map handoffs.

No combined booking, payments, traveller identities, extra model calls or paid
fare provider. Only selected offers from the existing read-only adapters.
"""
import asyncio
from datetime import date,datetime,timedelta
from decimal import Decimal,InvalidOperation,ROUND_DOWN
import re
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
from desktop.mission_schema import require
from desktop.flight_missions import validate_flight,_query,_kayak_link,prepare_flight
from desktop.hotel_missions import validate_hotel,prepare_hotel
from desktop.flight_offers import airport_data

ERROR='mission_trip_invalid'
def wants_trip(goal):
    s=str(goal or '')
    trip=bool(re.search(r'путешеств|поездк|отпуск|тур\s+под\s+ключ|\btrip\b|\bvacation\b|\bholiday\b|\btravel itinerary\b|seyahat|tatil|viaje|reise|voyage|旅行|旅程',s,re.I))
    both=bool(re.search(r'авиабилет|перел[её]т|рейс|\bflights?\b|uçak|vols?|flug',s,re.I) and re.search(r'отел|гостиниц|\bhotels?\b|\botel\b',s,re.I))
    full=trip and bool(re.search(r'(?:организуй|спланируй|собери|составь|подготовь|plan|organize|arrange|organise).{0,50}(?:путешеств|поездк|отпуск|тур|\btrip\b|\bvacation\b|\bholiday\b|\btravel itinerary\b|seyahat|tatil)',s,re.I))
    return full or both or bool(re.search(r'(?:организуй|спланируй|plan).{0,50}(?:недел|\d+\s*(?:дней|дня)|week|days).{0,20}(?:\bв\b|\bin\b)',s,re.I))
def wants_guide(goal):
    return bool(re.search(r'путеводител|достопримечательност|маршрут\s+по\s+город|что\s+посмотреть|посмотреть\s+город|куда\s+сходить|\b(?:city guide|sightseeing|things to see|itinerary|walking route)\b|gezilecek|guía|reiseführer|guide touristique|景点',str(goal or ''),re.I))
def flex_authority(goal):
    s=str(goal or '')
    days=bool(re.search(r'гибк\w*\s+дат|друг\w*\s+дат|соседн\w*\s+дат|раньше|позже|плюс.минус|±|\bflexible dates?\b|\bdates? flexible\b|\b(?:earlier|later)\b|cheaper dates?|esnek tarih',s,re.I))
    airports=bool(re.search(r'соседн\w*\s+аэропорт|друг\w*\s+аэропорт|ближайш\w*\s+аэропорт|альтернативн\w*\s+аэропорт|\b(?:nearby|alternative|other) airports?\b|yakın havaliman',s,re.I))
    return days,airports
PURPOSES={'leisure','business','mixed','unknown'}
LANGUAGES={'ar','de','en','es','fr','hi','id','it','ja','ko','nl','pl','pt','ru','tr','uk','vi','zh'}
def travel_purpose(goal,proposed='unknown'):
    s=str(goal or '').casefold()
    # Explicit negation is not evidence of a work or leisure purpose.
    s=re.sub(r'(?:не|not)\s+(?:для\s+|for\s+)?(?:работ\w*|бизнес\w*|делов\w*|командиров\w*|отдых\w*|туризм\w*|work|business|leisure|vacation)', '',s)
    work=bool(re.search(r'командиров|делов\w*\s+(?:поездк|встреч)|по\s+работ|для\s+работ|бизнес\w*\s+поездк|\bbusiness trip\b|\bfor work\b|\bwork trip\b|iş seyahati|viaje de negocios|geschäftsreise|voyage d.affaires',s))
    leisure=bool(re.search(r'отдых|отпуск|туризм|турист\w*|достопримечательност|экскурси|что\s+посмотреть|посмотреть\s+город|куда\s+сходить|\bvacation\b|\bholiday\b|\bleisure\b|\btouris[mt]\b|sightseeing|tatil|turismo|urlaub|vacances',s))
    if work and leisure:return 'mixed'
    if work:return 'business'
    if leisure:return 'leisure'
    return proposed if proposed in PURPOSES else 'unknown'

def _flex_values(a,goal=None):
    days=a.get('flex_days',0);near=a.get('nearby_airports',False)
    require(type(days) is int and 0<=days<=3 and type(near) is bool,ERROR)
    if goal is not None:
        d,n=flex_authority(goal);require((not days or d) and (not near or n),ERROR)
    return days,near

def validate_trip(a,*,today=None,goal=None):
    require(isinstance(a,dict) and set(a)<={'flight','hotel','budget','currency','local_budget','flex_days','nearby_airports','guide','purpose','language'} and {'flight','hotel','budget','currency'}<=set(a),ERROR)
    days,near=_flex_values(a,goal)
    require(type(a.get('guide',True)) is bool,ERROR)
    purpose=a.get('purpose','unknown');language=a.get('language','en')
    require(isinstance(purpose,str) and purpose in PURPOSES and isinstance(language,str) and language in LANGUAGES,ERROR)
    purpose=travel_purpose(goal,purpose) if goal is not None else purpose
    # A specific goal overrides a model's accidental tourism flag. A bare
    # trip plan from an older pending mission remains backwards compatible.
    guide=a.get('guide',purpose in {'leisure','mixed'} or 'purpose' not in a)
    no_guide=bool(goal and re.search(r'без\s+(?:путеводител\w*|экскурси\w*|достопримечательност\w*)|не\s+(?:предлагай|нужн[аоы]?)\s+(?:экскурси\w*|путеводител\w*|достопримечательност\w*)|\bno sightseeing\b|\bno city guide\b',goal,re.I))
    if no_guide or purpose=='business':guide=False
    elif purpose in {'leisure','mixed'}:guide=True
    budget=a['budget'];currency=a['currency'];local=a.get('local_budget')
    require((budget is None or type(budget) is int and 1<=budget<=1000000) and ((currency is None and budget is None) or (isinstance(currency,str) and re.fullmatch('[A-Z]{3}',currency))),ERROR)
    require(local is None or (currency is not None and type(local) is int and 0<=local<=1000000),ERROR)
    require(isinstance(a['flight'],dict) and isinstance(a['hotel'],dict),ERROR)
    # No independent currency/budget fields may conflict with the trip-wide budget.
    require(a['flight'].get('budget')==budget and a['flight'].get('currency')==currency and a['hotel'].get('budget')==budget and a['hotel'].get('currency')==currency,ERROR)
    f=validate_flight(a['flight'],today=today);h=validate_hotel(a['hotel'],today)
    require(f['return_date'] is not None and f['destination_country'] is None and f['adults']==h['adults'] and f['children']==len(h['children_ages']),ERROR)
    # Must describe the same destination. Explicit IATA codes must be listed
    # in the selected country and airport city must match the hotel city.
    dest=f['destination'];city=h['city']
    if re.fullmatch('[A-Z]{3}',dest):
        def norm(v):return re.sub(r'[^\w]','',v.casefold())
        rows=[r for r in airport_data()['airports'] if r[0]==dest and r[2]==h['country_code']]
        require(any(norm(r[1])==norm(city) or any(norm(part.strip())==norm(city) for part in r[1].split(',')) for r in rows),ERROR)
    else:require(dest.casefold()==city.casefold(),ERROR)
    require(f['departure']<=h['checkin']<=h['checkout']<=f['return_date'] and 0<=(date.fromisoformat(h['checkin'])-date.fromisoformat(f['departure'])).days<=1 and h['checkout']==f['return_date'],ERROR)
    # Return un-normalized hotel arguments: validate_hotel adds 'nights'.
    return {'flight':f,'hotel':dict(a['hotel']),'budget':budget,'currency':currency,'local_budget':local,'flex_days':days,'nearby_airports':near,'guide':guide,'purpose':purpose,'language':language}

def validate_flexible(a,*,today=None,goal=None):
    require(isinstance(a,dict) and set(a)<={'flight','flex_days','nearby_airports'} and 'flight' in a,ERROR)
    days,near=_flex_values(a,goal);require(days or near,ERROR)
    return {'flight':validate_flight(a['flight'],today=today),'flex_days':days,'nearby_airports':near}
def validate_guide(a,*,today=None):
    require(isinstance(a,dict) and {'city','country_code','checkin','checkout'}<=set(a)<={'city','country_code','checkin','checkout','language'},ERROR)
    require(a.get('language','en') in LANGUAGES,ERROR)
    h=validate_hotel({**{k:v for k,v in a.items() if k!='language'},'adults':1},today);return dict(a)

def _amount(x):
    try:
        a=Decimal(str(x));return a if a.is_finite() and 0<=a<=100000000 else None
    except (InvalidOperation,ValueError,TypeError):return None

def flight_offer(f):
    selection=f.get('selection') or {}
    if selection.get('status')=='recommendation':return selection.get('recommendation')
    if selection.get('status')=='indicative':return selection.get('indicative')
    return None

def trip_budget(f,h,budget,currency,local):
    """Sum only the received comparable stay+flight totals, never a sample rate."""
    rows=[]
    for kind,row in [('flight',flight_offer(f)),('hotel',h.get('recommendation') if h.get('status')=='indicative' else None)]:
        if isinstance(row,dict):
            cost=_amount(row.get('total'));code=row.get('currency')
            if cost and isinstance(code,str) and re.fullmatch('[A-Z]{3}',code):
                rows.append({'kind':kind,'amount':str(cost),'currency':code,'indicative':True})
    codes={r['currency'] for r in rows}
    if currency:codes.add(currency)
    total=None;remaining=None;status='incomplete'
    if len(codes)>1:status='mixed_currencies'
    elif len(rows)==2:
        total=sum(Decimal(r['amount']) for r in rows)
        if local is not None:total+=Decimal(local)
        status='subtotal' if local is None else 'estimate'
        if budget is not None:remaining=Decimal(budget)-total
    return {'rows':rows,'currency':next(iter(codes)) if len(codes)==1 else None,'budget':budget,'local_budget':local,
            'total':str(total) if total is not None else None,'remaining':str(remaining) if remaining is not None else None,
            'status':status,'over_budget':remaining<0 if remaining is not None else None,'local_costs_confirmed':False,
            'excludes':['transfer','food','activities','unconfirmed fees'] if local is None else ['unconfirmed fees'],
            'verified_total':False}

def _maps(origin,destination):
    return 'https://www.google.com/maps/dir/?'+urlencode({'api':1,'origin':origin,'destination':destination,'travelmode':'transit'})
def transfer_plan(f,h):
    offer=flight_offer(f);hotel=h.get('recommendation');out=[]
    if not isinstance(offer,dict) or not isinstance(hotel,dict):return {'status':'unverified','routes':[],'price':None}
    route=offer.get('route')
    if not isinstance(route,list) or len(route)!=2 or not isinstance(route[1],str):return {'status':'unverified','routes':[],'price':None}
    airport=next((r for r in airport_data()['airports'] if r[0]==route[1]),None)
    xy=hotel.get('coordinates')
    if not airport or not isinstance(xy,list) or len(xy)!=2 or not all(type(n) in (int,float) for n in xy) or not -90<=xy[0]<=90 or not -180<=xy[1]<=180:return {'status':'unverified','routes':[],'price':None}
    start=f'{airport[4]},{airport[5]}';end=f'{xy[0]},{xy[1]}'
    # Exact public coordinates only; no user identity, date or payment data.
    out=[{'kind':'arrival','airport':route[1],'hotel':hotel['name'],'url':_maps(start,end)},
         {'kind':'departure','airport':route[1],'hotel':hotel['name'],'url':_maps(end,start)}]
    return {'status':'handoff','routes':out,'price':None}

def stay_alignment(f,hotel):
    offer=flight_offer(f) or {}
    try:
        arrival=offer['segments'][0][-1]['arrival'][:10]
        departure=offer['segments'][1][0]['departure'][:10]
        if date.fromisoformat(arrival).isoformat()!=arrival or date.fromisoformat(departure).isoformat()!=departure:return 'unverified'
        return 'matches' if arrival==hotel['checkin'] and departure==hotel['checkout'] else 'mismatch'
    except (KeyError,TypeError,IndexError,ValueError):return 'unverified'

def _flight_handoff(p):
    return {'parameters':p,'search_url':'https://www.google.com/travel/flights?'+urlencode({'q':_query(p)}),'fallback_url':None if p['airline_only'] else _kayak_link(p),'verified_offers':False,'reserved':False,'paid':False,'leads':[],'search_state':'unavailable','selection':{'status':'provider_unavailable','recommendation':None}}
def _hotel_handoff(p):
    return {'parameters':p,'provider':'Staylist World','verified_offers':False,'reserved':False,'paid':False,'recommendation':None,'options':[],'unpriced':[],'status':'provider_unavailable','search_url':'https://www.google.com/travel/hotels?'+urlencode({'q':p['city']+' '+p['country_code']+' hotels '+p['checkin']+' '+p['checkout']})}

async def _bounded(call,timeout,fallback):
    try:return await asyncio.wait_for(call,timeout)
    except Exception:return fallback

async def prepare_trip(a,zone,*,user_id=None,owner=False,letsfg=None,search=None,today=None,goal=None,flight_fn=prepare_flight,hotel_fn=prepare_hotel,flex_fn=None,guide_fn=None):
    now=today or datetime.now(ZoneInfo(zone)).date();p=validate_trip(a,today=now,goal=goal)
    from desktop.trip_flex import compare_flexible
    from desktop.trip_guide import build_city_guide
    flex_fn=flex_fn or compare_flexible;guide_fn=guide_fn or build_city_guide
    # Separate, bounded read-only providers concurrently; no double booking and
    # total mission timeout remains below the existing 100s step allowance.
    # If there is no user currency, request both quotes in the same standard
    # currency; label EUR as the provider quote currency, not user preference.
    flight_params={**p['flight'],'currency':p['currency'] or 'USD'};hotel_params={**p['hotel'],'currency':p['currency'] or 'USD'}
    f,h=await asyncio.gather(
        _bounded(flight_fn(flight_params,zone,None,today=now,user_id=user_id,letsfg=letsfg,owner=owner,free_only=True),62,_flight_handoff(flight_params)),
        _bounded(hotel_fn(hotel_params,zone,today=now,user_id=user_id,letsfg=letsfg,owner=owner,personal_timeout=28),62,_hotel_handoff(hotel_params)))
    async def empty():return None
    flex,guide=await asyncio.gather(
        _bounded(flex_fn({'flight':flight_params,'flex_days':p['flex_days'],'nearby_airports':p['nearby_airports'],'base':f},zone,user_id=user_id,owner=owner,today=now),32,{'status':'timeout','alternatives':[]}) if p['flex_days'] or p['nearby_airports'] else empty(),
        _bounded(guide_fn({**{k:p['hotel'][k] for k in ('city','country_code','checkin','checkout')},'language':p['language']},hotel=h.get('recommendation'),search=None),16,{'status':'unavailable','places':[],'days':[],'handoff':[]}) if p['guide'] else empty())
    alignment=stay_alignment(f,p['hotel'])
    budget=trip_budget(f,h,p['budget'],p['currency'],p['local_budget'])
    if budget['remaining'] is not None and budget['local_budget'] is None and not budget['over_budget']:
        days=(date.fromisoformat(p['hotel']['checkout'])-date.fromisoformat(p['hotel']['checkin'])).days+1
        budget['local_daily_allowance']=str((Decimal(budget['remaining'])/Decimal(days)).quantize(Decimal('0.01'),rounding=ROUND_DOWN))
    return {'parameters':p,'flight':f,'hotel':h,'budget':budget,
            'transfer':transfer_plan(f,h),'flex':flex,'guide':guide,'verified_offers':False,'reserved':False,'paid':False,
            'separate_bookings':True,'dates_verified':alignment=='matches','stay_alignment':alignment}

async def prepare_flexible(a,zone,*,user_id=None,owner=False,letsfg=None,today=None):
    now=today or datetime.now(ZoneInfo(zone)).date();p=validate_flexible(a,today=now)
    from desktop.trip_flex import compare_flexible
    f=await _bounded(prepare_flight(p['flight'],zone,None,today=now,user_id=user_id,letsfg=letsfg,owner=owner,free_only=True),55,_flight_handoff(p['flight']))
    x=await _bounded(compare_flexible({**p,'base':f},zone,user_id=user_id,owner=owner,today=now),32,{'status':'timeout','alternatives':[]})
    return {'flight':f,'flex':x,'verified_offers':False,'reserved':False,'paid':False}

async def prepare_guide(a,zone,*,today=None):
    p=validate_guide(a,today=today or datetime.now(ZoneInfo(zone)).date())
    from desktop.trip_guide import build_city_guide
    return await _bounded(build_city_guide(p,hotel=None,search=None),20,{'status':'unavailable','city':p['city'],'country_code':p['country_code'],'places':[],'days':[],'handoff':[]})
