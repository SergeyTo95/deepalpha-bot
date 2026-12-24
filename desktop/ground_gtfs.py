"""Small, reviewed GTFS feed pilot. No arbitrary URLs, no live claims.

Corpus Christi RTA publishes its daily GTFS under CC BY 4.0:
https://www.ccrta.org/knowledge/gtfs-feed
GTFS Schedule reference: https://gtfs.org/documentation/schedule/reference/

Use fixed HTTPS downloads only, no redirect, in-memory bounded cache per
gateway process. Parsing is off the event loop. Journey times are static
agency-local dates, including after-midnight service and calendar exceptions.
"""
import asyncio
import csv
import io
import re
import time
import unicodedata
import zipfile
from collections import OrderedDict, defaultdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from aiohttp import ClientError, ClientSession, ClientTimeout, DummyCookieJar

# Reviewed, code-owned source registry. Future feeds require a fixed official
# URL, confirmed reuse terms, a verified timezone and fixture/live smoke tests.
SOURCE = {
    'id': 'ccrta',
    'coverage': 'Corpus Christi, Texas, US',
    'countries': ('US',),
    'terms': ('corpus christi','ccrta'),
    'route_modes': {'bus':('3',),'transit':('3',)},
    'operator': 'Corpus Christi Regional Transportation Authority (CCRTA)',
    'url': 'https://www.ccrta.org/knowledge/gtfs-feed',
    'download': 'https://gtfs.ccrta.cadavl.com/CCRTA/GTFS/GTFS_CCRTA.zip',
    'license': 'CC BY 4.0',
    'license_url': 'https://creativecommons.org/licenses/by/4.0/',
    'timezone': 'America/Chicago',
}
SOURCES = (SOURCE,)
MAX_BYTES = 6 * 1024 * 1024
MAX_RAW = 32 * 1024 * 1024
MAX_ROWS = 700_000
TABLE_LIMITS={'agency.txt':64,'routes.txt':1000,'stops.txt':12000,'trips.txt':40000,
              'calendar.txt':20000,'calendar_dates.txt':100000,'frequencies.txt':100000}
CACHE_SECONDS = 6 * 3600
ERROR_COOLDOWN = 3600
WEEKDAYS = ('monday','tuesday','wednesday','thursday','friday','saturday','sunday')


def norm(value):
    return ' '.join(unicodedata.normalize('NFKC', str(value or '')).casefold().split())


def eligible(params, goal, source=SOURCE):
    """Only explicitly named local network and both public stop names."""
    g = norm(goal)
    return (
        params.get('origin_country') in source['countries']
        and params.get('destination_country') in source['countries']
        and set(params.get('modes', ())) & source['route_modes'].keys()
        and params.get('departure') is not None
        and any(re.search(r'(?<!\w)'+re.escape(term)+r'(?!\w)',g) for term in source['terms'])
        and all(norm(params.get(k)) and len(norm(params[k])) <= 70
                and re.search(r'(?<!\w)'+re.escape(norm(params[k]))+r'(?!\w)', g)
                for k in ('origin','destination'))
    )


def _archive(data):
    if not isinstance(data, bytes) or len(data) > MAX_BYTES:
        raise ValueError('gtfs_too_large')
    z = zipfile.ZipFile(io.BytesIO(data))
    names = z.namelist()
    if (len(names) > 32 or len(names) != len(set(names)) or
            sum(i.file_size for i in z.infolist()) > MAX_RAW or
            any(i.flag_bits & 1 or i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                for i in z.infolist())):
        z.close()
        raise ValueError('gtfs_unsafe')
    return z


def _rows(z, name, required=()):
    if name not in z.namelist():
        raise ValueError('gtfs_missing')
    with z.open(name) as fh, io.TextIOWrapper(fh, encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or not set(required) <= set(reader.fieldnames):
            raise ValueError('gtfs_schema')
        for n, row in enumerate(reader):
            if n >= TABLE_LIMITS.get(name, MAX_ROWS) or None in row:
                raise ValueError('gtfs_rows')
            yield row


def _day(raw):
    return datetime.strptime(raw, '%Y%m%d').date()


def _active(z, days):
    """Resolve base weekday ranges and exact service additions/removals."""
    active = {d: set() for d in days}
    if 'calendar.txt' in z.namelist():
        for row in _rows(z,'calendar.txt',('service_id','start_date','end_date',*WEEKDAYS)):
            start, end = _day(row['start_date']), _day(row['end_date'])
            for d in days:
                if start <= d <= end and row[WEEKDAYS[d.weekday()]] == '1':
                    active[d].add(row['service_id'])
    if 'calendar_dates.txt' in z.namelist():
        seen = {}
        for row in _rows(z,'calendar_dates.txt',('service_id','date','exception_type')):
            d = _day(row['date'])
            key = (row['service_id'], d)
            exc = row['exception_type']
            if key in seen and seen[key] != exc or exc not in {'1','2'}:
                raise ValueError('gtfs_exception')
            seen[key] = exc
            if d in active:
                if exc == '1': active[d].add(row['service_id'])
                else: active[d].discard(row['service_id'])
    return active


def _seconds(value):
    # GTFS supports hours beyond midnight. This small pilot handles <48h.
    if not re.fullmatch(r'\d{1,2}:[0-5]\d:[0-5]\d', value or ''):
        return None
    h,m,s=map(int,value.split(':'))
    return h*3600+m*60+s if h<48 else None


def _local_time(day, seconds, tz):
    # GTFS defines time relative to local noon minus 12 elapsed hours.
    noon = datetime(day.year,day.month,day.day,12,tzinfo=tz)
    return (noon.astimezone(timezone.utc)+timedelta(seconds=seconds-43200)).astimezone(tz)


def _resolve(stops, query):
    q = norm(query)
    exact = {key for key, r in stops.items()
             if q in (norm(r['stop_name']),norm(r.get('tts_stop_name')))
             and r.get('location_type', '') in ('','0','1')}
    groups = {stops[k].get('parent_station') or k for k in exact}
    if len(groups) != 1:
        return set()  # unknown or different stations with an identical label
    return {key for key,r in stops.items()
            if (r.get('parent_station') or key) in groups and r.get('location_type','') in ('','0')}


def _good_label(value, maximum=100):
    return isinstance(value,str) and 0<len(value)<=maximum and not any(ord(c)<32 for c in value)


def planned_routes(data, params, now=None, source=SOURCE):
    """Only verified direct stop pairs on the requested calendar date(s)."""
    now=now or datetime.now(timezone.utc)
    tz=ZoneInfo(source['timezone'])
    requested=[(date.fromisoformat(params['departure']),params['origin'],params['destination'])]
    if params.get('return_date'):
        requested.append((date.fromisoformat(params['return_date']),params['destination'],params['origin']))
    # A stale historical timetable is not a planning result.
    today=now.astimezone(tz).date()
    if any(d<today or d>today+timedelta(days=180) for d,_,_ in requested):
        return []
    days={day+timedelta(days=offset) for day,_,_ in requested for offset in (-1,0)}
    with _archive(data) as z:
        agency=list(_rows(z,'agency.txt',('agency_timezone',)))
        if not agency or any(r['agency_timezone']!=source['timezone'] for r in agency):
            raise ValueError('gtfs_timezone')
        stops={r['stop_id']:r for r in _rows(z,'stops.txt',('stop_id','stop_name'))}
        requests=[(d,_resolve(stops,a),_resolve(stops,b)) for d,a,b in requested]
        if any(not a or not b or a&b for _,a,b in requests):
            return []
        active=_active(z,days)
        route_types={rt for m in params['modes'] for rt in source['route_modes'].get(m,())}
        routes={r['route_id']:r for r in _rows(z,'routes.txt',('route_id','route_type')) if r['route_type'] in route_types}
        service_ids=set().union(*active.values())
        trips={r['trip_id']:r for r in _rows(z,'trips.txt',('route_id','service_id','trip_id')) if r['service_id'] in service_ids and r['route_id'] in routes}
        # Frequency-based service is not an exact timetable; don't treat template times as departures.
        if 'frequencies.txt' in z.namelist():
            for r in _rows(z,'frequencies.txt',('trip_id',)):
                trips.pop(r['trip_id'],None)
        chosen=set().union(*(a|b for _,a,b in requests)); events=defaultdict(list)
        for r in _rows(z,'stop_times.txt',('trip_id','stop_id','stop_sequence','departure_time','arrival_time')):
            if r['trip_id'] in trips and r['stop_id'] in chosen:
                try:seq=int(r['stop_sequence'])
                except ValueError:continue
                if len(events[r['trip_id']])<=128:events[r['trip_id']].append((seq,r))
        sections=[]
        for index,(target,origins,dests) in enumerate(requests):
            departures={}
            for trip_id, ev in events.items():
                if len(ev)>128:continue
                ordered=sorted(ev,key=lambda e:e[0])
                tr=trips[trip_id];route=routes[tr['route_id']]
                label=route.get('route_short_name') or route.get('route_long_name')
                if not _good_label(label,80):continue
                # Search strict forward ride; no transfers, no boarding on-demand.
                for i,(start_seq,first) in enumerate(ordered):
                    if first['stop_id'] not in origins or first.get('pickup_type','') not in ('','0'):continue
                    dep=_seconds(first['departure_time'])
                    if dep is None:continue
                    later=next((last for end_seq,last in ordered[i+1:]
                                if end_seq>start_seq and last['stop_id'] in dests and last.get('drop_off_type','') in ('','0')
                                and _seconds(last['arrival_time']) is not None and _seconds(last['arrival_time'])>=dep),None)
                    if not later:continue
                    arr=_seconds(later['arrival_time'])
                    if arr-dep>24*3600:continue
                    start_name=stops[first['stop_id']]['stop_name'];end_name=stops[later['stop_id']]['stop_name']
                    if not all(_good_label(x) for x in (start_name,end_name)):continue
                    for d in (target-timedelta(days=1),target):
                        if tr['service_id'] not in active[d]:continue
                        dt=_local_time(d,dep,tz);at=_local_time(d,arr,tz)
                        if dt.date()!=target or dt.astimezone(timezone.utc)<now.astimezone(timezone.utc):continue
                        key=(dt.isoformat(),at.isoformat(),label,start_name,end_name)
                        departures[key]={'route':label,'from_stop':start_name,'to_stop':end_name,
                                         'departure':dt.isoformat(timespec='seconds'),'arrival':at.isoformat(timespec='seconds'),
                                         'duration_minutes':(arr-dep+59)//60}
            items=sorted(departures.values(),key=lambda r:(r['departure'],r['arrival'],r['route']))[:6]
            if items:sections.append({'date':target.isoformat(),'direction':'outbound' if index==0 else 'return','departures':items})
        return sections


async def _fetch(source=SOURCE):
    async with ClientSession(timeout=ClientTimeout(total=8),cookie_jar=DummyCookieJar(),trust_env=False) as s:
        async with s.get(source['download'], allow_redirects=False, headers={'Accept':'application/zip','User-Agent':'VELIA/1.0 (GTFS schedule reader)'}) as r:
            if r.status!=200 or (r.content_length is not None and r.content_length>MAX_BYTES):
                raise ValueError('gtfs_unavailable')
            data=bytearray()
            async for chunk in r.content.iter_chunked(65536):
                data.extend(chunk)
                if len(data)>MAX_BYTES:raise ValueError('gtfs_too_large')
            return bytes(data)


class ScheduleCache:
    def __init__(self,source=SOURCE):
        self.source=source
        self.lock=asyncio.Lock()
        self.data=None;self.fetched=0;self.retry=0;self.timestamp=None;self.pending=0;self.results=OrderedDict()

    async def schedule(self, params, goal):
        if not eligible(params,goal,self.source) or self.pending>=4:return None
        # One download/parse at once, at most four requests waiting on this process.
        self.pending+=1
        try:
            async with self.lock:
                tick=time.monotonic()
                if tick<self.retry:return None
                if self.data is None or tick-self.fetched>=CACHE_SECONDS:
                    self.data=None;self.results.clear()
                    try:
                        data=await _fetch(self.source)
                        with _archive(data):pass
                    except (ValueError, OSError, RuntimeError, ClientError, zipfile.BadZipFile, asyncio.TimeoutError):
                        self.retry=time.monotonic()+ERROR_COOLDOWN;return None
                    self.data=data;self.fetched=time.monotonic();self.timestamp=datetime.now(timezone.utc).isoformat()
                now=datetime.now(timezone.utc)
                key=(norm(params['origin']),norm(params['destination']),params['departure'],params.get('return_date'),tuple(sorted(params['modes'])),now.strftime('%Y%m%d%H%M'))
                if key not in self.results:
                    try:
                        worker=asyncio.create_task(asyncio.to_thread(planned_routes,self.data,params,now,self.source))
                        try:sections=await asyncio.shield(worker)
                        except asyncio.CancelledError:
                            try:await worker
                            except Exception:pass
                            raise
                    except (ValueError, KeyError, TypeError, OSError, RuntimeError, zipfile.BadZipFile, csv.Error):
                        self.data=None;self.retry=time.monotonic()+ERROR_COOLDOWN;return None
                    self.results[key]=sections
                    while len(self.results)>32:self.results.popitem(last=False)
                sections=[{'date':s['date'],'direction':s['direction'],'departures':[r for r in s['departures'] if datetime.fromisoformat(r['departure']).astimezone(timezone.utc) >= now.astimezone(timezone.utc)]} for s in self.results[key]]
                sections=[s for s in sections if s['departures']]
                if not sections:return None
                return {'kind':'gtfs_static','operator':self.source['operator'],'coverage':self.source['coverage'],'source_url':self.source['url'],
                        'license':self.source['license'],'license_url':self.source['license_url'],'timezone':self.source['timezone'],
                        'retrieved_at':self.timestamp,'sections':sections,'live':False,'direct_only':True}
        finally:
            self.pending-=1

# Gateway runs one service process per replica; no external state or polling loop.
_CACHES = {source['id']:ScheduleCache(source) for source in SOURCES}


async def published_ground_schedule(params,goal):
    candidates=[source for source in SOURCES if eligible(params,goal,source)]
    if len(candidates)!=1:return None
    return await _CACHES[candidates[0]['id']].schedule(params,goal)
