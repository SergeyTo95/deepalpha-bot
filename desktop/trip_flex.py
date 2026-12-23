"""Bounded, free-only comparison of explicitly flexible flight preferences.

The usual flight search remains independent. This module samples no more
than two additional routes/dates through the existing WhentoFly queue.
It never invokes a paid or personal-oauth provider, reserves or books.
"""
import asyncio
import math
import os
import time
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from desktop.flight_missions import validate_flight
from desktop.flight_offers import airport_data, _name
from desktop import flight_whentofly as whento
from desktop.mission_schema import require

MAX_ALTERNATIVES=2
MAX_FLEX_DAYS=3
MAX_NEARBY_KM=85
MAX_COMPARABLE_AGE_SECONDS=600
MAX_COMPARISON_SECONDS=28
MIN_REMAINING_SECONDS=3


def _km(a,b):
    lat1,lon1,lat2,lon2=map(math.radians,(a[4],a[5],b[4],b[5]))
    h=math.sin((lat2-lat1)/2)**2+math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return 2*6371.0088*math.asin(math.sqrt(min(1,max(0,h))))


def _city_tokens(row):
    # OurAirports city strings are not a universal metro directory; matching
    # only exact comma/parenthesis-separated labels avoids substring guesses.
    import re
    return {_name(x) for x in re.split(r'[,()]',row[1]) if _name(x)}


def _matches(value,rows):
    exact=next((r for r in rows if r[0]==value),None)
    if exact:return [exact]
    matches=[r for r in rows if _name(r[1])==_name(value)]
    # A same-name city in another country (or far away) is ambiguous.
    if matches and (len({r[2] for r in matches})!=1 or any(_km(matches[0],r)>MAX_NEARBY_KM for r in matches[1:])):
        return []
    return sorted(matches,key=lambda r:(not bool(r[3]),r[0]))


def _nearby(base,rows,other,requested):
    candidates=[]
    metro=_city_tokens(base)
    for r in rows:
        if r[0] in {base[0],other[0]} or r[2]!=base[2]:
            continue
        km=_km(base,r)
        if km>MAX_NEARBY_KM:
            continue
        same_metro=bool(metro&_city_tokens(r))
        # An explicitly allowed nearby airport can be in a neighbouring town,
        # but it cannot change the country or move the destination arbitrarily.
        # Prefer co-labelled metro airports and larger scheduled facilities.
        if not same_metro and not r[3]:
            continue
        candidates.append((not same_metro,not bool(r[3]),km,r[0],r))
    candidates.sort(key=lambda v:v[:4])
    result=[]
    for _,_,km,_,r in candidates:
        result.append((r,{'requested':requested,'original_airport':base[0],
                         'airport':r[0],'airport_city':r[1],
                         'straight_line_distance_km':round(km)}))
    return result


def _candidate(kind,flight,airport_changes=()):
    return {'kind':kind,'parameters':flight,
            'airport_changes':list(airport_changes),'transfer_not_included':bool(airport_changes)}


def _candidates(params,flight,today):
    """Select deterministic samples, not a full calendar/airport scan."""
    rows=airport_data().get('airports',[])
    origins=_matches(flight['origin'],rows);destinations=_matches(flight['destination'],rows)
    if flight.get('destination_country') or not origins or not destinations:
        return [],'airport_required'
    flex,n= params.get('flex_days',0),params.get('nearby_airports',False)
    if len(origins)!=1 or len(destinations)!=1:
        # The ordinary search deliberately does not guess a city airport.
        # Only explicit nearby-airports permission allows sampling its named airports.
        if not n:
            return [],'airport_required'
        pairs=[]
        for origin in origins:
            for destination in destinations:
                if origin[0]==destination[0]:continue
                changes=[]
                for side,airport in [('origin',origin),('destination',destination)]:
                    if flight[side]!=airport[0] and len(origins if side=='origin' else destinations)>1:
                        changes.append({'side':side,'requested':flight[side],'original_airport':None,
                                        'airport':airport[0],'airport_city':airport[1],'straight_line_distance_km':None})
                f={**flight,'origin':origin[0],'destination':destination[0]}
                pairs.append(_candidate('airport',f,changes))
                if len(pairs)>=MAX_ALTERNATIVES:break
            if len(pairs)>=MAX_ALTERNATIVES:break
        return pairs,'airport_candidates_only'
    origin,destination=origins[0],destinations[0]
    pair={**flight,'origin':origin[0],'destination':destination[0]}
    if origin[0]==destination[0]:
        return [],'airport_required'
    dates=[];airports=[]
    if flex:
        start=date.fromisoformat(flight['departure']);end=date.fromisoformat(flight['return_date']) if flight['return_date'] else None
        # Sample both ends of the allowed window; if either is unavailable,
        # sample nearer future dates. Never extend duration or use past dates.
        shifts=[-flex,flex]+[v for x in range(1,flex) for v in (-x,x)]
        for shift in shifts:
            d=start+timedelta(days=shift)
            ret=end+timedelta(days=shift) if end else None
            if d<today or d>today+timedelta(days=365) or (ret and ret>today+timedelta(days=365)):
                continue
            dates.append(_candidate('date',{**pair,'departure':d.isoformat(),'return_date':ret.isoformat() if ret else None}))
            if len(dates)>=MAX_ALTERNATIVES:break
    if n:
        # One changed endpoint per sample; never change both airports silently.
        choices=[]
        for side,b,other in [('origin',origin,destination),('destination',destination,origin)]:
            for r,change in _nearby(b,rows,other,flight[side])[:2]:
                choices.append((not bool(_city_tokens(b)&_city_tokens(r)),change['straight_line_distance_km'],side,r[0],change))
        choices.sort(key=lambda v:v[:4])
        for _,_,side,code,change in choices[:MAX_ALTERNATIVES]:
            airports.append(_candidate('airport',{**pair,side:code},[{**change,'side':side}]))
    # If both preferences were explicitly requested and feasible, allocate one
    # request to each. Otherwise fill the remaining sample slots from one list.
    if dates and airports:return [dates[0],airports[0]],'sampled_dates_and_airports'
    return (dates or airports)[:MAX_ALTERNATIVES], 'sampled_dates' if dates else 'sampled_airports' if airports else 'no_alternatives'


def _selection(base):
    if not isinstance(base,dict):return None
    if isinstance(base.get('selection'),dict):return base['selection']
    return base


def _comparable(selection,flight,now):
    s=_selection(selection)
    if not isinstance(s,dict) or s.get('provider')!='WhentoFly' or s.get('status')!='indicative':
        return None
    row=s.get('indicative')
    if not isinstance(row,dict):return None
    try:
        amount=Decimal(str(row['total']))
        if not amount.is_finite() or amount<=0 or row['currency']!=(flight['currency'] or 'EUR'):
            return None
        if row.get('freshness') not in {'live_observed','live_kiwi'} or row.get('adults')!=flight['adults']:
            return None
        seen=datetime.fromisoformat(row['retrieved_at'].replace('Z','+00:00'))
        if seen.tzinfo is None:return None
        age=(now-seen.astimezone(timezone.utc)).total_seconds()
        if not -5<=age<=MAX_COMPARABLE_AGE_SECONDS:return None
        if row.get('departure')!=flight['departure'] or row.get('return_date')!=flight['return_date']:
            return None
        if row.get('route')!=[flight['origin'],flight['destination']]:
            return None
        if not whento.booking_url(row.get('book_url')):return None
        return amount
    except (KeyError,TypeError,ValueError,InvalidOperation,AttributeError):
        return None


async def compare_flexible(params,zone,*,user_id=None,owner=False,today=None,fetch=None):
    """Return sampled indicative alternatives; no network unless opted in.

    params: {'flight': standard flight arguments, 'flex_days': integer 0..3,
    'nearby_airports': bool, 'base': optional prepare_flight or WhentoFly
    selection result}. The optional base is provided internally by the trip
    orchestrator; it is never fetched again. Unknown/unsupported fares remain
    unknown, not zero. Transfers and accommodation are excluded.
    """
    result={'status':'not_requested','alternatives':[],'compared':0,
            'lowest_indicative':None,'scope':'explicit_preferences_only','planned':0,'partial':False,'deadline_reached':False,
            'price_basis':'indicative_airfare_only','transfer_prices_included':False,
            'same_trip_duration':True,'verified_offers':False,'reserved':False,'paid':False}
    require(isinstance(params,dict),'mission_flight_invalid')
    flex=params.get('flex_days',0);nearby=params.get('nearby_airports',False)
    require(type(flex) is int and 0<=flex<=MAX_FLEX_DAYS and type(nearby) is bool,'mission_flight_invalid')
    if not flex and not nearby:return result
    today=today or datetime.now(ZoneInfo(zone)).date()
    flight=validate_flight(params.get('flight'),today=today)
    if not whento.enabled(user_id,owner):return {**result,'status':'not_configured'}
    if flight['children'] or flight['baggage']!='unknown' or flight['return_date']==flight['departure']:
        return {**result,'status':'provider_constraints'}
    variants,scope=_candidates(params,flight,today)
    if not variants:return {**result,'status':scope,'scope':scope}
    dsn=os.getenv('VELIA_WEB_GUEST_DATABASE_URL')
    if not dsn:return {**result,'status':'queue_unavailable','scope':scope}
    try:queue=whento.shared_queue(dsn)
    except Exception:return {**result,'status':'queue_unavailable','scope':scope}
    result['planned']=len(variants)
    deadline=time.monotonic()+MAX_COMPARISON_SECONDS
    # The existing shared queue is the only outbound path. Sequential calls
    # avoid own-call contention; failures do not trigger provider retries.
    for v in variants:
        remaining=deadline-time.monotonic()
        if remaining<MIN_REMAINING_SECONDS:
            result['deadline_reached']=True;break
        f=v['parameters'];route=(f['origin'],f['destination'])
        stop=False
        try:
            raw=await asyncio.wait_for(queue.search(whento.make_query(route,f),fetch or whento.fetch),timeout=remaining)
            chosen=whento.choose([route],[raw],f)
            stop=raw.get('status') in {'rate_limited','provider_blocked'}
        except asyncio.TimeoutError:
            chosen={'status':'comparison_timeout','recommendation':None,'provider':'WhentoFly'}
            result['deadline_reached']=True;stop=True
        except Exception:
            chosen={'status':'provider_unavailable','recommendation':None,'provider':'WhentoFly'}
        result['alternatives'].append({**v,'selection':chosen})
        if stop:break
    result['partial']=len(result['alternatives'])<len(variants) or any(v['selection'].get('status')!='indicative' or v['selection'].get('partial') for v in result['alternatives'])
    result['scope']=scope
    result['compared']=sum(v['selection'].get('status')=='indicative' for v in result['alternatives'])
    result['status']='indicative' if result['compared'] else 'no_matching_quotes'
    # A lower price is only a comparable airfare observation, never a best
    # trip/cost claim. Need at least one live alternative and a matching live
    # BASE from the same provider, currency, party and original dates/route.
    now=datetime.now(timezone.utc)
    rows=airport_data().get('airports',[])
    origins=_matches(flight['origin'],rows);destinations=_matches(flight['destination'],rows)
    if len(origins)==len(destinations)==1:
        f={**flight,'origin':origins[0][0],'destination':destinations[0][0]}
        base_amount=_comparable(params.get('base'),f,now)
        if base_amount is not None:
            # No comparison from a different provider or old cached lead.
            valid=[]
            for v in result['alternatives']:
                a=_comparable(v['selection'],v['parameters'],now)
                if a is not None:valid.append((a,v))
            if valid:
                lowest,variant=min(valid,key=lambda v:v[0])
                if lowest<base_amount:
                    result['lowest_indicative']={'kind':variant['kind'],'parameters':variant['parameters'],
                        'currency':flight['currency'] or 'EUR','base_total':str(base_amount),
                        'alternative_total':str(lowest),'difference':str(base_amount-lowest),
                        'scope':'lower_observed_airfare_among_comparable_samples',
                        'transfer_not_included':variant['transfer_not_included']}
    return result
