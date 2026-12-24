"""Read-only transport search and reviewed static GTFS schedules; no live claims."""
import re
from datetime import date
from urllib.parse import urlencode

from desktop.flight_missions import _city
from desktop.mission_schema import require

MODES=('train','bus','rental_car','transit')
PATTERNS={
 'train':r'поезд(?!к)[а-яё]*|электричк|железнодорож|\btrains?\b|\brail(?:way)?\b|\btren\b|\bzug\b|\btreno\b|火车|列車',
 'bus':r'автобус|\bbus(?:es)?\b|\bcoach(?:es)?\b|otobüs|autobus|巴士',
 'rental_car':r'аренд[а-яё]*.{0,16}(?:авто|машин)|прокат.{0,15}(?:авто|машин)|\b(?:car rental|rental car|rent a car|hire a car)\b|araç kirala|autovermietung|租车',
 'transit':r'общественн[а-яё]*\s+транспорт|метро|трамва[йя]|маршрутка|\b(?:public transport|public transit|subway|metro|tram)\b|toplu taşıma|公共交通',
}
_ACTION=r'найди|подбери|поищи|покажи|сравни|забронируй|расписани|билет|как\s+(?:доехать|добраться)|аренд|прокат|\b(?:find|search|show|compare|book|ticket|schedule|how to get|rent|hire|rental)\b|\b(?:bul|ara|bilet)\b|kirala|寻找|怎么'
_EXCLUSION=r'созда[йть]|разработай|\b(?:build|create|design)\b'

def requested_modes(goal):
    s=str(goal or '')
    return [mode for mode in MODES if re.search(PATTERNS[mode],s,re.I)]

def wants_ground(goal):
    s=str(goal or '')
    return bool(requested_modes(s) and re.search(_ACTION,s,re.I) and not re.search(_EXCLUSION,s,re.I))

def validate_ground(a,goal=None):
    error='mission_ground_invalid'
    require(isinstance(a,dict) and set(a)=={'modes','origin','destination','origin_country','destination_country','departure','return_date','language'},error)
    modes=a['modes'];require(isinstance(modes,list) and 1<=len(modes)<=4 and all(isinstance(m,str) and m in MODES for m in modes) and len(set(modes))==len(modes),error)
    if goal is not None:require(wants_ground(goal) and set(modes)<=set(requested_modes(goal)),error)
    require(_city(a['origin']) and (a['destination'] is None or _city(a['destination'])),error)
    require(a['destination'] is not None or modes==['rental_car'],error)
    require(isinstance(a['origin_country'],str) and re.fullmatch('[A-Z]{2}',a['origin_country']),error)
    require((a['destination'] is None and a['destination_country'] is None) or (a['destination'] is not None and isinstance(a['destination_country'],str) and re.fullmatch('[A-Z]{2}',a['destination_country'])),error)
    require(isinstance(a['language'],str) and re.fullmatch('[a-z]{2}',a['language']),error)
    for field in ('departure','return_date'):
        v=a[field]
        if v is not None:
            try:require(isinstance(v,str) and date.fromisoformat(v).isoformat()==v,error)
            except (ValueError,TypeError):require(False,error)
    require(a['return_date'] is None or (a['departure'] is not None and a['return_date']>=a['departure']),error)
    return a

def _map(kind,**args):
    return 'https://www.google.com/maps/'+kind+'/?'+urlencode({'api':'1',**args})

def prepare_ground(a):
    p=validate_ground(a)
    start=p['origin']+', '+p['origin_country']
    end=p['destination']+', '+p['destination_country'] if p['destination'] else None
    options=[]
    for mode in p['modes']:
        links=[]
        if mode=='rental_car':
            links.append({'kind':'rental_map','url':_map('search',query='Car rental '+start)})
            if end:links.append({'kind':'driving_map','url':_map('dir',origin=start,destination=end,travelmode='driving')})
        else:
            links.append({'kind':'transit_map','url':_map('dir',origin=start,destination=end,travelmode='transit')})
            if mode=='train' and p['origin_country']==p['destination_country']=='TR':
                links.append({'kind':'tcdd','url':'https://ebilet.tcddtasimacilik.gov.tr/'})
            if mode=='bus' and p['origin_country']==p['destination_country']=='TR':
                links.append({'kind':'flixbus','url':'https://www.flixbus.com/'})
        options.append({'mode':mode,'links':links})
    return {'parameters':p,'options':options,'verified_offers':False,'schedule_verified':False,'reserved':False,'paid':False}


def _known_city(name,country):
    """Only canonical public city/country pairs in our existing offline data are sent to search."""
    from desktop.flight_offers import airport_data
    def norm(value):return ' '.join(value.casefold().split())
    names=airport_data()
    if country not in names['countries']:return None
    return next((r[1] for r in names['airports'] if r[2]==country and norm(r[1])==norm(name)),None)


async def prepare_ground_sources(a,goal,search):
    """One existing configured search call, no location inference, no scraping or claims of live fare."""
    from desktop.flight_offers import airport_data
    from desktop.web_search import SearchUnavailable,public_url,text as plain
    validate_ground(a,goal=goal)
    result=prepare_ground(a)
    result.update(sources=[],search_state='handoff_only',retrieved_at=None)
    from desktop.ground_gtfs import published_ground_schedule
    published=await published_ground_schedule(a,goal)
    if published:
        result.update(published_schedule=published,search_state='published_schedule')
        if not set(a['modes'])-{'bus','transit'}:return result
    if not search or not search.available:return result
    start=_known_city(a['origin'],a['origin_country'])
    end=_known_city(a['destination'],a['destination_country']) if a['destination'] else None
    # Unrecognized station names, small towns, addresses or arbitrary user text
    # remain a user-clicked Maps handoff; never forward them to the search tool.
    if start is None or (a['destination'] and end is None):return result
    countries=airport_data()['countries']
    words={'train':'train railway tickets','bus':'bus coach tickets','rental_car':'car rental','transit':'public transport'}
    query=' '.join([start,countries[a['origin_country']],*([end,countries[a['destination_country']]] if end else []),
                    *(words[m] for m in a['modes']),*(v for v in (a['departure'],a['return_date']) if v),'operator timetable fares'])
    try:raw=await search.search(query)
    except SearchUnavailable:return result
    if not isinstance(raw,dict):return result
    seen=set();sources=[]
    for row in (raw.get('results') or [])[:6]:
        if not isinstance(row,dict):continue
        url=public_url(row.get('url'))
        if not url or not url.startswith('https://') or url in seen:continue
        title=plain(row.get('title'),160);snippet=plain(row.get('snippet'),400)
        if not title or not snippet:continue
        combined=(title+' '+snippet).casefold()
        if not any(word.casefold() in combined for word in (start,end) if word):continue
        if not any(re.search(PATTERNS[mode],combined,re.I) for mode in a['modes']):continue
        seen.add(url);sources.append({'title':title,'snippet':snippet,'url':url})
    result.update(sources=sources,retrieved_at=raw.get('retrieved_at'),search_state='published_schedule' if published else 'source_leads' if sources else 'handoff_only')
    return result
