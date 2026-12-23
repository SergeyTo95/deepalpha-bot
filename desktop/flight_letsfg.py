"""Personal read-only search via LetsFG MCP. No booking tool is reachable."""
import asyncio
from decimal import Decimal,InvalidOperation
from datetime import datetime,timezone,timedelta
import re
from urllib.parse import urlsplit
from desktop.flight_offers import routes,_carrier_matches

CLASSES={'economy':'M','premium_economy':'W','business':'C','first':'F'}

def _link(url):
    if not isinstance(url,str) or len(url)>2000:return None
    try:u=urlsplit(url)
    except ValueError:return None
    # Only provider-owned HTTPS links, never arbitrary partner URLs or actions.
    if u.scheme=='https' and u.netloc=='letsfg.co' and u.path.startswith(('/book/','/booking/','/en/book/','/en/booking/')) and not u.fragment:return url
    return None

def rank(result,p,route,now=None):
    now=now or datetime.now(timezone.utc)
    if not isinstance(result,dict) or not isinstance(result.get('offers'),list):return None
    ids=result.get('passenger_ids')
    if not isinstance(ids,list) or len(ids)!=p['adults'] or len(set(ids))!=len(ids):return None
    rows=[]
    for o in result['offers'][:100]:
        try:
            price=Decimal(str(o['price']));currency=o['currency']
            if not price.is_finite() or price<=0 or price>100000000 or not re.fullmatch('[A-Z]{3}',currency):continue
            if p['budget'] is not None and (currency!=p['currency'] or price>p['budget']):continue
            # Explicit cabin is needed; don't infer it from an absent response.
            cabin=o.get('cabin_class',result.get('cabin_class'))
            if cabin not in {CLASSES[p['cabin']],p['cabin']}:continue
            slices=[o['outbound']]
            if p['return_date']:slices.append(o['inbound'])
            elif o.get('inbound'):continue
            legs=[];stops=0;duration=0
            for i,trip in enumerate(slices):
                pair=route if i==0 else tuple(reversed(route));day=p['departure'] if i==0 else p['return_date']
                segments=trip['segments']
                if not 1<=len(segments)<=6:raise ValueError
                if segments[0]['origin']!=pair[0] or segments[-1]['destination']!=pair[1] or segments[0]['departure'][:10]!=day:raise ValueError
                if p['direct_only'] and len(segments)>1:raise ValueError
                stops+=len(segments)-1;packed=[]
                for j,s in enumerate(segments):
                    f,t=s['origin'],s['destination'];dep,arr=s['departure'],s['arrival']
                    if j and segments[j-1]['destination']!=f:raise ValueError
                    if not all(re.fullmatch('[A-Z]{3}',v) for v in (f,t)):raise ValueError
                    datetime.fromisoformat(dep);datetime.fromisoformat(arr)
                    operating=s.get('operating_carrier')
                    if p['airline_only'] and (not isinstance(operating,str) or not _carrier_matches({'name':operating,'iata_code':s.get('operating_carrier_code','')},p['airline'])):raise ValueError
                    carrier=operating or s['airline'];number=s['flight_no']
                    if not isinstance(carrier,str) or not 1<=len(carrier)<=100 or not re.fullmatch('[A-Z0-9 ]{2,12}',number):raise ValueError
                    secs=s.get('duration_seconds')
                    if type(secs) is not int or not 0<secs<100000:raise ValueError
                    duration+=secs;packed.append({'from':f,'to':t,'departure':dep,'arrival':arr,'carrier':carrier,'code':'','flight_number':number})
                legs.append(packed)
            rows.append({'total':str(price),'currency':currency,'segments':legs,'stops':stops,'duration_minutes':duration//60,'baggage_confirmed':False,
                         'all_travellers':p['adults'],'route':list(route),'booking_url':_link(o.get('booking_url')),
                         'expires_at':(now+timedelta(minutes=2)).isoformat()})
        except (TypeError,ValueError,KeyError,InvalidOperation,AttributeError,IndexError):continue
    if not rows or len({x['currency'] for x in rows})!=1:return None
    rows.sort(key=lambda x:(Decimal(x['total']),x['stops'],x['duration_minutes']))
    return {'status':'recommendation','recommendation':rows[0],'compared':len(rows),'provider':'LetsFG','scope':'route','searched_routes':[list(route)],'requested_routes':[list(route)]}

async def search(bridge,user,params,owner=False):
    # Respect personal credits. One search, at most two read-only polls.
    if params['destination_country'] or params['children'] or params['baggage']!='unknown':return None
    pairs,_=routes(params,1)
    if not pairs:return None
    token=await bridge.access(user,owner)
    if not token:return None
    route=pairs[0];args={'origin':route[0],'destination':route[1],'date_from':params['departure'],
        'adults':params['adults'],'cabin_class':CLASSES[params['cabin']],'currency':params['currency'] or 'EUR','response_mode':'full'}
    if params['return_date']:args['return_from']=params['return_date']
    result=await bridge.call(token,'search_flights',args)
    if not isinstance(result,dict):return None
    sid=result.get('search_id')
    if not isinstance(sid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{5,200}',sid):return None
    for i in range(2):
        answer=rank(result,params,route)
        if answer and result.get('status')=='completed':return answer
        if result.get('status') in {'failed','cancelled','rate_limited'}:return None
        await asyncio.sleep(4)
        result=await bridge.call(token,'get_flight_results',{'search_id':sid,'response_mode':'full'})
        if not isinstance(result,dict):return None
    answer=rank(result,params,route)
    if answer:answer['partial']=result.get('status')!='completed'
    return answer
