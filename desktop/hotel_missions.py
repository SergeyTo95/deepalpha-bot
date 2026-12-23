"""Hotel research only: constrained search, indicative data, seller handoff."""
import asyncio
from datetime import date,datetime,timezone,timedelta
from decimal import Decimal,InvalidOperation
from functools import lru_cache
import json,os,re
from urllib.parse import urlencode,urlsplit,parse_qs
from zoneinfo import ZoneInfo
from aiohttp import ClientSession,ClientTimeout,DummyCookieJar
from desktop.mission_schema import require
from desktop.flight_queue import FlightQueue
from desktop.flight_octotrip import retry_after

ORIGIN='https://staylist.world'
FIELDS={'city','country_code','checkin','checkout','adults','children_ages','rooms','budget','currency','min_stars','min_rating','free_cancel','hotel_name','amenities'}
def wants_hotel(goal):
    return bool(re.search(r'отел|гостиниц|\bhotels?\b|\baccommodation\b|\botel\b|\bkonaklama\b|hôtel|hotel|酒店',goal,re.I))
def safe_text(s,n=100):
    return isinstance(s,str) and 0<len(s.strip())<=n and not re.search(r'[@\x00-\x1f]|https?://|[<>]',s,re.I)
def validate_hotel(a,today=None):
    code='mission_hotel_invalid'
    require(isinstance(a,dict) and set(a)<=FIELDS and {'city','country_code','checkin','checkout','adults'}<=set(a),code)
    require(safe_text(a['city']) and not any(ch.isdigit() for ch in a['city']) and isinstance(a['country_code'],str) and re.fullmatch('[A-Z]{2}',a['country_code']),code)
    try:
        assert re.fullmatch(r'\d{4}-\d{2}-\d{2}',a['checkin']) and re.fullmatch(r'\d{4}-\d{2}-\d{2}',a['checkout'])
        start,end=date.fromisoformat(a['checkin']),date.fromisoformat(a['checkout'])
        assert 1<=(end-start).days<=30 and (today is None or today<=start<=today+timedelta(days=730))
    except (AssertionError,ValueError,TypeError):require(False,code)
    ages=a.get('children_ages',[]);rooms=a.get('rooms',1);budget=a.get('budget');currency=a.get('currency')
    require(type(a['adults']) is int and 1<=a['adults']<=8 and isinstance(ages,list) and len(ages)<=6 and all(type(x) is int and 0<=x<=17 for x in ages),code)
    require(type(rooms) is int and 1<=rooms<=8,code)
    require(budget is None or type(budget) is int and 0<budget<=1000000 and isinstance(currency,str) and re.fullmatch('[A-Z]{3}',currency),code)
    require(currency is None or isinstance(currency,str) and re.fullmatch('[A-Z]{3}',currency),code)
    stars=a.get('min_stars');rating=a.get('min_rating');cancel=a.get('free_cancel',False);name=a.get('hotel_name');amenities=a.get('amenities',[])
    require(stars is None or type(stars) is int and 1<=stars<=5,code)
    require(rating is None or type(rating) in (int,float) and 0<=rating<=10,code)
    require(type(cancel) is bool and (name is None or safe_text(name)) and isinstance(amenities,list) and len(amenities)<=6 and all(safe_text(x,40) for x in amenities),code)
    return {**a,'city':a['city'].strip(),'children_ages':ages,'rooms':rooms,'budget':budget,'currency':currency,'min_stars':stars,'min_rating':rating,'free_cancel':cancel,'hotel_name':name,'amenities':amenities,'nights':(end-start).days}
def query(p):
    q={k:p[k] for k in ('city','country_code','checkin','checkout','adults')}
    q['limit']=15
    if p['children_ages']:q['children_ages']=','.join(map(str,p['children_ages']))
    if p['min_stars']:q['stars']=','.join(map(str,range(p['min_stars'],6)))
    if p['min_rating'] is not None:q['min_rating']=p['min_rating']
    if p['budget'] and p['currency']=='USD':q['max_price_per_night']=p['budget']/p['nights']
    # No free-text search with possible personal information. Hotel names and
    # constraints are filtered locally against provider data.
    return q
def link(value):
    if not isinstance(value,str) or len(value)>2000:return None
    try:u=urlsplit(value)
    except ValueError:return None
    if u.scheme=='https' and u.netloc=='staylist.world' and re.fullmatch(r'/hotels/[A-Za-z0-9_-]{1,120}',u.path) and not u.fragment:return value
    return None
def coordinates(h):
    lat=h.get('lat',h.get('latitude'));lng=h.get('lng',h.get('longitude'))
    if type(lat) not in (int,float) or type(lng) not in (int,float) or not -90<=lat<=90 or not -180<=lng<=180 or (lat==0 and lng==0):return None
    return [lat,lng]
def money(value):
    try:
        x=Decimal(str(value))
        if x.is_finite() and 0<x<=1000000:return x
    except (InvalidOperation,ValueError,TypeError):pass
    return None
def normalize(raw,q,now=None):
    now=now or datetime.now(timezone.utc)
    if not isinstance(raw,dict) or raw.get('demo') is not False or not isinstance(raw.get('hotels'),list):return {'status':'provider_unavailable'}
    expect={'checkin':q['checkin'],'checkout':q['checkout'],'adults':q['adults'],'children_ages':[int(i) for i in q.get('children_ages','').split(',') if i],'rooms':1}
    if raw.get('stay')!=expect:return {'status':'provider_unavailable'}
    rows=[]
    for h in raw['hotels'][:20]:
        if not isinstance(h,dict) or not safe_text(h.get('name'),180) or str(h.get('country','')).upper()!=q['country_code']:continue
        if not isinstance(h.get('city'),str) or h['city'].casefold()!=q['city'].casefold():continue
        href=link(h.get('url'))
        if not href:continue
        args=parse_qs(urlsplit(href).query)
        if any(args.get(k)!=[str(q[k])] for k in ('checkin','checkout','adults')):continue
        if expect['children_ages'] and args.get('children_ages')!=[q['children_ages']]:continue
        # No sample_estimate, AI score or unrelated price used as real price.
        total=money(h.get('total_price'));currency=h.get('currency')
        try:stamp=datetime.fromisoformat(h['price_fetched_at'].replace('Z','+00:00'));fresh=timedelta(0)<=now-stamp<=timedelta(hours=1)
        except (TypeError,KeyError,ValueError,AttributeError):fresh=False;stamp=None
        if not (total and fresh and isinstance(currency,str) and re.fullmatch('[A-Z]{3}',currency) and h.get('price_source')):total=None;currency=None
        rating=h.get('rating');stars=h.get('stars')
        if type(rating) not in (int,float) or not 0<=rating<=10:rating=None
        if type(stars) is not int or not 1<=stars<=5:stars=None
        amenities=[x for x in h.get('amenities',[]) if safe_text(x,80)][:24] if isinstance(h.get('amenities'),list) else []
        # The search response's "refundable" does not prove zero cancellation
        # fee or its deadline. A required free cancellation is not verified here.
        free=False
        rows.append({'name':h['name'],'city':str(h.get('city',''))[:100],'stars':stars,'rating':rating,'total':str(total) if total else None,'currency':currency,'fetched_at':stamp.isoformat() if total else None,'url':href,'free_cancel':free,'amenities':amenities,'address':str(h.get('address',''))[:180],'coordinates':coordinates(h)})
    return {'status':'ok','rows':rows}
async def fetch(q):
    async with ClientSession(timeout=ClientTimeout(total=17,connect=5),cookie_jar=DummyCookieJar(),trust_env=False) as c:
        async with c.get(ORIGIN+'/api/hotels/search',params=q,headers={'Accept':'application/json','User-Agent':'VELIA/1.0 (+https://velyoncore.ai)'},allow_redirects=False) as r:
            if r.status==403:return {'status':'provider_blocked'}
            if r.status in (429,503):return {'status':'rate_limited','retry_after':retry_after(r.headers.get('Retry-After'))}
            if r.status!=200:return {'status':'provider_unavailable'}
            body=bytearray()
            async for chunk in r.content.iter_chunked(65536):
                body.extend(chunk)
                if len(body)>2*1024*1024:return {'status':'provider_unavailable'}
            return normalize(json.loads(body),q)
@lru_cache(maxsize=1)
def shared_queue(dsn):return FlightQueue(dsn,provider='staylist')
def select(raw,p):
    eligible=[];unpriced=[]
    for r in raw.get('rows',[]):
        if p['hotel_name'] and p['hotel_name'].casefold() not in r['name'].casefold():continue
        if p['min_stars'] and (r['stars'] or 0)<p['min_stars']:continue
        if p['min_rating'] is not None and (r['rating'] is None or r['rating']<p['min_rating']):continue
        if p['free_cancel'] and not r['free_cancel']:continue
        if any(not any(x.casefold()==a.casefold() for a in r['amenities']) for x in p['amenities']):continue
        price=money(r['total'])
        if price is None:unpriced.append(r);continue
        if p['currency'] and r['currency']!=p['currency']:continue
        if p['budget'] and price>p['budget']:continue
        eligible.append(r)
    if len({r['currency'] for r in eligible})>1:return [],unpriced[:3]
    eligible.sort(key=lambda x:(money(x['total']),-(x['rating'] or 0),-(x['stars'] or 0)))
    unique=[];names=set()
    for r in eligible:
        if r['name'] not in names:unique.append(r);names.add(r['name'])
    return unique[:3],unpriced[:3]
async def prepare_hotel(a,tz,*,user_id=None,owner=False,queue=None,today=None,letsfg=None,personal_timeout=58):
    p=validate_hotel(a,today or datetime.now(ZoneInfo(tz)).date())
    data={'parameters':p,'provider':'Staylist World','verified_offers':False,'reserved':False,'paid':False,'recommendation':None,'options':[],'unpriced':[],'status':'not_configured',
          'search_url':'https://www.google.com/travel/hotels?'+urlencode({'q':p['city']+' '+p['country_code']+' hotels '+p['checkin']+' '+p['checkout']+' '+str(p['adults'])+' adults'})}
    if p['rooms']!=1:data['status']='multiple_rooms';return data
    enabled=owner is True or os.getenv('VELIA_HOTEL_STAYLIST_PUBLIC_READY')=='1'
    if not enabled and queue is None:return data
    dsn=os.getenv('VELIA_WEB_GUEST_DATABASE_URL')
    if not dsn and queue is None:data['status']='queue_unavailable';return data
    try:
        result=await (queue or shared_queue(dsn)).search(query(p),fetch)
        if result.get('status')!='ok':data['status']=result.get('status','provider_unavailable')
        else:
            options,unpriced=select(result,p)
            data.update(status='indicative' if options else 'catalogue' if unpriced else 'no_matching_quotes',recommendation=options[0] if options else None,options=options,unpriced=unpriced)
    except Exception:data['status']='provider_unavailable'
    if not data['recommendation'] and letsfg is not None:
        try:
            from desktop.letsfg_connection import available,HOTEL_SCOPE,client_id
            if available(user_id,owner):
                data['letsfg_available']=True
                data['letsfg_connected']=await asyncio.to_thread(letsfg.store.status,user_id,client_id(),HOTEL_SCOPE)
                if data['letsfg_connected']:
                    alternative=await asyncio.wait_for(letsfg_search(letsfg,user_id,p,owner),timeout=min(58,max(1,personal_timeout)))
                    if alternative:data.update(alternative)
        except Exception:pass
    return data

def letsfg_link(url):
    if not isinstance(url,str) or len(url)>2000:return None
    try:u=urlsplit(url)
    except ValueError:return None
    if u.scheme=='https' and u.netloc=='letsfg.co' and re.fullmatch(r'/(?:en/)?hotels?/[A-Za-z0-9_./-]{1,300}',u.path) and not u.fragment and '..' not in u.path:return url
    return None

def letsfg_rows(raw,p,now=None):
    """Only normalize structured offers; never copy booking handles or tokens."""
    now=now or datetime.now(timezone.utc)
    if not isinstance(raw,dict) or not isinstance(raw.get('hotels'),list):return []
    rows=[]
    for h in raw['hotels'][:40]:
        if not isinstance(h,dict):continue
        n=h.get('name') or h.get('hotel_name')
        if not safe_text(n,180):continue
        # The response must identify its destination, not just echo a search.
        country=h.get('country_code',h.get('country'))
        city=h.get('city',h.get('city_name'))
        if not isinstance(country,str) or country.upper()!=p['country_code'] or not isinstance(city,str) or city.casefold()!=p['city'].casefold():continue
        rates=h.get('offers',h.get('rates'))
        if not isinstance(rates,list):continue
        for rate in rates[:20]:
            if not isinstance(rate,dict):continue
            price=money(rate.get('price'));currency=rate.get('currency')
            if not price or currency!=(p['currency'] or 'USD'):continue
            handle=rate.get('booking_handle',{})
            # A matching stay must be independently present in response/handle.
            if not isinstance(handle,dict):continue
            checkin=handle.get('checkin',handle.get('check_in',raw.get('checkin',raw.get('check_in'))))
            checkout=handle.get('checkout',handle.get('check_out',raw.get('checkout',raw.get('check_out'))))
            adults=handle.get('adults',raw.get('adults'))
            ages=handle.get('child_ages',raw.get('child_ages',[]))
            if (checkin,checkout,adults,ages)!=(p['checkin'],p['checkout'],p['adults'],p['children_ages']):continue
            deadline=rate.get('free_cancellation_until');free=False
            if rate.get('refundable') is True and isinstance(deadline,str):
                try:free=datetime.fromisoformat(deadline.replace('Z','+00:00'))>now
                except (ValueError,TypeError):pass
            amenities=[x for x in h.get('amenities',[]) if safe_text(x,80)][:24] if isinstance(h.get('amenities'),list) else []
            rating=h.get('rating');stars=h.get('stars')
            if type(rating) not in (int,float) or not 0<=rating<=10:rating=None
            if type(stars) is not int or not 1<=stars<=5:stars=None
            rows.append({'name':n,'city':city,'stars':stars,'rating':rating,'total':str(price),'currency':currency,'fetched_at':now.isoformat(),
                        'url':letsfg_link(h.get('booking_url')),'free_cancel':free,'amenities':amenities,'address':str(h.get('address',''))[:180],'coordinates':coordinates(h)})
    # Keep the cheapest eligible rate per property after filtering.
    return rows

async def letsfg_search(bridge,user,p,owner):
    from desktop.letsfg_connection import HOTEL_SCOPE
    if p['rooms']!=1:return None
    token=await bridge.access(user,owner,HOTEL_SCOPE)
    if not token:return None
    args={'location':p['city']+', '+p['country_code'],'checkin':p['checkin'],'checkout':p['checkout'],'adults':p['adults'],'currency':p['currency'] or 'USD'}
    if p['children_ages']:args.update(children=len(p['children_ages']),child_ages=p['children_ages'])
    result=await bridge.call(token,'search_hotels',args)
    if not isinstance(result,dict):return None
    sid=result.get('search_id')
    if not isinstance(sid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{5,200}',sid):return None
    # At most one search; subsequent result reads do not consume search credits.
    for j in range(3):
        if result.get('status') in {'failed','cancelled','rate_limited'}:return None
        if result.get('status') in {'completed','succeeded'}:break
        await asyncio.sleep(6)
        result=await bridge.call(token,'get_hotel_results',{'search_id':sid})
        if not isinstance(result,dict) or result.get('search_id',sid)!=sid:return None
    rows=letsfg_rows(result,p)
    if not rows:return None
    options,_=select({'rows':rows},p)
    unique=[];names=set()
    for row in options:
        if row['name'] not in names:unique.append(row);names.add(row['name'])
    if not unique:return None
    return {'status':'indicative','provider':'LetsFG','recommendation':unique[0],'options':unique,'unpriced':[],'partial':result.get('status') not in {'completed','succeeded'}}
