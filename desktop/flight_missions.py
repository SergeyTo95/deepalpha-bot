"""Read-only preparation for a flight search / booking handoff.

No live inventory claims, reservation, traveller identity, payment or arbitrary
URL submission. Uses existing public search only for leads, not offer validation.
"""
from datetime import date, datetime, timedelta
import asyncio
import re
import unicodedata
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo

FIELDS = {'origin','destination','departure','return_date','adults','children','cabin','direct_only','baggage','budget','currency'}
CABINS = {'economy','premium_economy','business','first'}
AIRLINE_FIELDS = {'airline','airline_only','destination_country'}
BAGS = {'unknown','personal','carry_on','checked'}
# Fixed booking-search sites. Search results are never treated as booking URLs.
PROVIDERS = {'google.com','skyscanner.net','skyscanner.com','kayak.com','expedia.com','trip.com'}


def wants_flight(goal):
    return bool(re.search(r"авиабилет|авиа\s*билет|самол[её]т|перел[её]т|\bрейс\w*|\bflights?\b|plane ticket|airfare|uçak|uçuş|flug|vuelo|vols?|voos?|航空券|机票|機票|авіаквит|الطيران",str(goal or ""),re.I))


def _city(value):
    return (isinstance(value,str) and 1 <= len(value) <= 70 and value == value.strip()
            and any(c.isalpha() for c in value)
            and all(unicodedata.category(c)[0] in {'L','M'} or c in " -'’.,()" for c in value))


def _date(value):
    if not isinstance(value,str) or len(value)!=10:
        raise ValueError
    parsed=date.fromisoformat(value)
    if parsed.isoformat()!=value:raise ValueError
    return parsed


def validate_flight(a,*,today=None):
    """Strict typed travel parameters; reject names/emails/payment fields."""
    from desktop.mission_schema import require, MissionError
    error='mission_flight_invalid'
    require(isinstance(a,dict) and FIELDS<=set(a)<=FIELDS|AIRLINE_FIELDS,error)
    from desktop.flight_airlines import valid_airline
    airline=a.get('airline');only=a.get('airline_only',airline is not None)
    require((airline is None or valid_airline(airline)) and type(only) is bool and (airline is not None or not only),error)
    country=a.get('destination_country')
    require(country is None or isinstance(country,str) and re.fullmatch('[A-Z]{2}',country),error)
    require(_city(a['origin']) and _city(a['destination']) and a['origin'].casefold()!=a['destination'].casefold(),error)
    try:
        depart=_date(a['departure'])
        ret=_date(a['return_date']) if a['return_date'] is not None else None
    except (TypeError,ValueError):raise MissionError(error) from None
    require(ret is None or ret>=depart,error)
    if today is not None:
        require(today<=depart<=today+timedelta(days=365) and (ret is None or ret<=today+timedelta(days=365)),error)
    require(type(a['adults']) is int and type(a['children']) is int and 1<=a['adults']<=9 and 0<=a['children'] and a['adults']+a['children']<=9,error)
    require(isinstance(a['cabin'],str) and a['cabin'] in CABINS and type(a['direct_only']) is bool and isinstance(a['baggage'],str) and a['baggage'] in BAGS,error)
    budget,currency=a['budget'],a['currency']
    require((budget is None or type(budget) is int and 1<=budget<=1000000) and ((currency is None and budget is None) or (isinstance(currency,str) and len(currency)==3 and currency.isascii() and currency.isupper() and currency.isalpha())),error)
    return {**a,'airline':airline,'airline_only':only,'destination_country':country}


def _query(a):
    q=f"Flights from {a['origin']} to {a['destination']} departing {a['departure']}"
    q+=f" returning {a['return_date']}" if a['return_date'] else " one way"
    q+=f" {a['adults']} adults"
    if a['children']:q+=f" {a['children']} children"
    q+=f" {a['cabin'].replace('_',' ')}"
    if a['direct_only']:q+=" nonstop"
    if a.get('airline'):q+=f" airline {a['airline']}"+(" only" if a['airline_only'] else " preferred")
    return q


def _provider_url(value):
    try:
        u=urlsplit(value)
        host=(u.hostname or '').lower()
        return isinstance(value,str) and len(value)<=512 and u.scheme=='https' and not u.username and not u.password and u.port in {None,443} and any(host==d or host.endswith('.'+d) for d in PROVIDERS)
    except (TypeError,ValueError,AttributeError):return False


def _kayak_link(a):
    # The public route page was smoke-tested for explicit IATA codes. Cities
    # with multiple airports must not be silently narrowed to one airport.
    if a['children'] or a['cabin']!='economy' or not all(re.fullmatch(r"[A-Z]{3}",a[k]) for k in ('origin','destination')):
        return 'https://www.kayak.com/flights'
    route=f"{a['origin']}-{a['destination']}/{a['departure']}"
    if a['return_date']:route+='/'+a['return_date']
    return f"https://www.kayak.com/flights/{route}/{a['adults']}adults?sort=bestflight_a"


async def prepare_flight(a,zone,search=None,*,today=None,user_id=None,letsfg=None,owner=False,free_only=False):
    params=validate_flight(a,today=today or datetime.now(ZoneInfo(zone)).date())
    q=_query(params)
    result={'parameters':params,'search_url':'https://www.google.com/travel/flights?'+urlencode({'q':q}),
        'fallback_url':None if params['airline_only'] else _kayak_link(params),'verified_offers':False,'reserved':False,'paid':False,'leads':[],'search_state':'unavailable'}
    if params['airline']:
        result['airline_site']=None
        result['airline_search_url']='https://www.google.com/search?'+urlencode({'q':params['airline']+' airline official website'})
    from desktop.flight_offers import live_recommendation
    recommendation=None
    if letsfg:
        from desktop.letsfg_connection import available,client_id
        if available(user_id,owner):
            result['letsfg_available']=True
            try:
                result['letsfg_connected']=await asyncio.to_thread(letsfg.store.status,user_id,client_id())
                if result['letsfg_connected']:
                    from desktop.flight_letsfg import search as personal_search
                    recommendation=await asyncio.wait_for(personal_search(letsfg,user_id,params,owner),timeout=35)
            except Exception:pass
    if not recommendation and free_only:
        from desktop.flight_whentofly import enabled,recommendation as free_recommendation
        recommendation=await free_recommendation(params,user_id,owner=owner,metro=True) if enabled(user_id,owner) else {'status':'not_configured','recommendation':None}
    if not recommendation:recommendation=await live_recommendation(params,user_id,owner=owner)
    result['selection']=recommendation
    if search is not None and search.available and (params['airline'] or not (recommendation.get('recommendation') or recommendation.get('indicative'))):
        # Exactly one existing public search. No personal context, passport data,
        # budget, or booking/payment information is sent by this service.
        try:
            public_query=(params['airline']+' airline official website booking '+q) if params['airline'] else q
            raw=await asyncio.wait_for(search.search(public_query),timeout=25)
            if params['airline']:
                from desktop.flight_airlines import airline_site
                result['airline_site']=airline_site(params['airline'],raw.get('results',[]))
            for row in raw.get('results',[])[:8]:
                if not params['airline_only'] and isinstance(row,dict) and _provider_url(row.get('url')) and isinstance(row.get('title'),str):
                    result['leads'].append({'title':row['title'][:160],'url':row['url']})
                if len(result['leads'])>=3:break
            result['search_state']='leads' if result['leads'] else 'empty'
        except Exception:
            # Search outage never invents options or blocks the explicit provider handoff.
            result['search_state']='unavailable'
    return result
