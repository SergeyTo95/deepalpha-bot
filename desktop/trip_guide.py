"""Read-only nearby city guide using a single narrowly bounded WDQS query.

Public coordinates (rounded to ~1 km) or exact city name and ISO country
code are the only external inputs. No guest identity, itinerary dates, travel history, budget,
paid maps API, scraping or booking. Google Maps URLs are user-click handoffs,
not route calculations. Public Wikidata data is CC0:
https://www.wikidata.org/wiki/Wikidata:Licensing
WDQS limits and identification:
https://www.wikidata.org/wiki/Wikidata:SPARQL_query_service/API
https://wikitech.wikimedia.org/wiki/Wikidata_Query_Service/Migration/Rewrite_of_Geospatial_Services_and_Functions/Examples
https://developers.google.com/maps/documentation/urls/get-started
"""
import asyncio
from contextlib import closing
from datetime import date, timedelta
from functools import lru_cache
import hashlib
import json
import math
import os
import re
import time
import uuid
from urllib.parse import urlencode,urlsplit

from aiohttp import ClientSession, ClientTimeout, DummyCookieJar
from desktop.flight_missions import _city
from desktop.guest_store import GuestStore
from desktop.mission_schema import require

ENDPOINT = 'https://query-next.wikidata.org/sparql'
PREFIXES = 'PREFIX geof: <http://www.opengis.net/def/function/geosparql/>\nPREFIX geo: <http://www.opengis.net/ont/geosparql#>\nPREFIX schema: <http://schema.org/>\n'
CATEGORIES = ('attraction', 'museum', 'restaurant')
LANGUAGES = {'ar','de','en','es','fr','hi','id','it','ja','ko','nl','pl','pt','ru','tr','uk','vi','zh'}
def safe_language(value):return value if isinstance(value,str) and value in LANGUAGES else 'en'
ATTRACTION_TYPES = {'Q570116': 'attraction', 'Q33506': 'museum', 'Q11707': 'restaurant'}
TYPE_PRIORITY = {'museum': 0, 'attraction': 1, 'restaurant': 2}
RADIUS_KM = 5
MAX_HOTEL_DISTANCE_KM = 4
LOOKUP_TIMEOUT = 9
# A cancelled client query might still use up to 60 server-side processing
# seconds. Reserve the whole processing window rather than retrying.
SPACING = 65
CACHE_SECONDS = 12 * 3600
MAX_CACHE = 256
LOCK_ID = 760391035
WKT = re.compile(r'^Point\(\s*([-+]?\d+(?:\.\d+)?)\s+([-+]?\d+(?:\.\d+)?)\s*\)$', re.I)


def _coordinate_pair(value):
    if (not isinstance(value, (tuple, list)) or len(value) != 2
            or any(type(v) not in (float, int) or not math.isfinite(v) for v in value)):
        return None
    lat, lon = value
    if not -90 <= lat <= 90 or not -180 <= lon <= 180 or (lat == 0 and lon == 0):
        return None
    return float(lat), float(lon)


def _label(value):
    return (isinstance(value, str) and 1 <= len(value.strip()) <= 180
            and not re.search(r'[\x00-\x1f<>@]|https?://', value, re.I))


def _days(params):
    require(isinstance(params, dict) and _city(params.get('city')) and
            isinstance(params.get('country_code'), str) and
            re.fullmatch('[A-Z]{2}', params['country_code']), 'mission_trip_invalid')
    try:
        raw = [params['checkin'], params['checkout']]
        values = [date.fromisoformat(v) for v in raw]
        if raw != [v.isoformat() for v in values]:
            raise ValueError()
        nights = (values[1] - values[0]).days
    except (KeyError, ValueError, TypeError):
        require(False, 'mission_trip_invalid')
    require(1 <= nights <= 30, 'mission_trip_invalid')
    return values[0], values[1], nights


def _map_url(verb, **params):
    return 'https://www.google.com/maps/' + verb + '/?' + urlencode({'api': 1, **params})


def _coords_text(pair):
    return ','.join(f'{v:.6f}' for v in pair)


def _distance_km(a, b):
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    hav = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return 6371.0088 * 2 * math.asin(math.sqrt(min(1., max(0., hav))))


def guide_query(center, country_code, language='en'):
    """Exact typed and narrow query; user text never enters SPARQL."""
    center = _coordinate_pair(center)
    if center is None or not isinstance(country_code, str) or not re.fullmatch('[A-Z]{2}', country_code):
        raise ValueError('invalid guide query')
    lat, lon = center
    language=safe_language(language)
    # Exact classes keep the query cheap: no recursive class / hierarchy
    # scans. Require known matching country and omit explicitly ended places.
    return PREFIXES + f'''SELECT DISTINCT ?place ?placeLabel ?location ?category ?description ?descriptionEn ?article ?localLabel WHERE {{
  BIND("Point({lon:.2f} {lat:.2f})"^^geo:wktLiteral AS ?center)
  VALUES (?class ?category) {{ (wd:Q570116 "attraction") (wd:Q33506 "museum") (wd:Q11707 "restaurant") }}
  ?place wdt:P31 ?class ; wdt:P17 ?country .
  ?country wdt:P297 "{country_code}" .
  ?place wdt:P625 ?location .
  BIND(geof:distance(?center, ?location) AS ?distance)
  FILTER (?distance <= xsd:decimal("{RADIUS_KM}"))
  FILTER NOT EXISTS {{ ?place wdt:P576 ?closed }}
  ?place rdfs:label ?placeLabel .
  FILTER(lang(?placeLabel) = "en")
  OPTIONAL {{ ?place rdfs:label ?localLabel . FILTER(lang(?localLabel) = "{language}") }}
  OPTIONAL {{ ?place schema:description ?description . FILTER(lang(?description) = "{language}") }}
  OPTIONAL {{ ?place schema:description ?descriptionEn . FILTER(lang(?descriptionEn) = "en") }}
  OPTIONAL {{ ?article schema:about ?place ; schema:isPartOf <https://{language}.wikipedia.org/> . }}
}} LIMIT 80'''


def city_guide_query(city, country_code, language='en'):
    """Resolve one city coordinate by indexed exact labels in one query.

    The subquery rejects multiple entities or multiple conflicting coords.
    A Wikidata coordinate is a representative point, not an official center.
    """
    if not _city(city) or not isinstance(country_code, str) or not re.fullmatch('[A-Z]{2}', country_code):
        raise ValueError('invalid city anchor')
    language=safe_language(language)
    # Language-tagged exact literals, never free-form SPARQL. Fast label-index
    # matching avoids broad case-insensitive scans over the Wikidata graph.
    labels = ' '.join(json.dumps(city, ensure_ascii=False) + '@' + lang
                      for lang in ('en','ru','uk','tr','de','fr','es','it','pt','zh','ja','ko','ar','nl','pl','sv','cs','id'))
    return PREFIXES + f'''SELECT DISTINCT ?place ?placeLabel ?location ?category ?city ?matchedLabel ?center ?description ?descriptionEn ?article ?localLabel WHERE {{
  {{ SELECT (SAMPLE(?candidate) AS ?city) (SAMPLE(?point) AS ?center) (SAMPLE(?label) AS ?matchedLabel) WHERE {{
     VALUES ?label {{ {labels} }}
     VALUES ?cityClass {{ wd:Q515 wd:Q3957 wd:Q5119 wd:Q1549591 wd:Q15284 }}
     ?candidate rdfs:label ?label ; wdt:P31 ?cityClass ; wdt:P625 ?point ; wdt:P17 ?nation .
     ?nation wdt:P297 "{country_code}" .
     FILTER NOT EXISTS {{ ?candidate wdt:P576 ?ended }}
  }} HAVING (COUNT(DISTINCT ?candidate) = 1 && COUNT(DISTINCT ?point) = 1) }}
  VALUES (?class ?category) {{ (wd:Q570116 "attraction") (wd:Q33506 "museum") (wd:Q11707 "restaurant") }}
  ?place wdt:P31 ?class ; wdt:P17 ?country .
  ?country wdt:P297 "{country_code}" .
  ?place wdt:P625 ?location .
  BIND(geof:distance(?center, ?location) AS ?distance)
  FILTER (?distance <= xsd:decimal("{RADIUS_KM}"))
  FILTER NOT EXISTS {{ ?place wdt:P576 ?closed }}
  ?place rdfs:label ?placeLabel .
  FILTER(lang(?placeLabel) = "en")
  OPTIONAL {{ ?place rdfs:label ?localLabel . FILTER(lang(?localLabel) = "{language}") }}
  OPTIONAL {{ ?place schema:description ?description . FILTER(lang(?description) = "{language}") }}
  OPTIONAL {{ ?place schema:description ?descriptionEn . FILTER(lang(?descriptionEn) = "en") }}
  OPTIONAL {{ ?article schema:about ?place ; schema:isPartOf <https://{language}.wikipedia.org/> . }}
}} LIMIT 80'''


def _normalize_city(raw, city, language='en'):
    if not isinstance(raw, dict) or not isinstance(raw.get('results'), dict):
        return None
    bindings = raw['results'].get('bindings')
    if not isinstance(bindings, list) or not bindings:
        return None
    anchors = set()
    for row in bindings[:80]:
        try:
            if row['matchedLabel']['value'] != city:
                return None
            qid = re.fullmatch(r'https?://www\.wikidata\.org/entity/(Q[1-9]\d{0,11})', row['city']['value'])
            wkt = WKT.fullmatch(row['center']['value'])
            if qid is None or wkt is None:
                return None
            point = _coordinate_pair([float(wkt[2]), float(wkt[1])])
            if point is None:
                return None
            anchors.add((qid[1],point))
        except (ValueError, TypeError, AttributeError, KeyError, OverflowError):
            return None
    if len(anchors) != 1:
        return None
    qid, point = anchors.pop()
    return {'id': qid, 'coordinates': list(point), 'rows': _normalize(raw, point,language)}


def article_link(value,language):
    try:
        u=urlsplit(value);lang=safe_language(language)
        if u.scheme=='https' and u.netloc==lang+'.wikipedia.org' and u.path.startswith('/wiki/') and len(u.path)<=500 and not u.query and not u.fragment:return value
    except (ValueError,TypeError,AttributeError):pass
    return None

def _normalize(raw, center,language='en'):
    if not isinstance(raw, dict) or not isinstance(raw.get('results'), dict):
        return []
    bindings = raw['results'].get('bindings')
    if not isinstance(bindings, list):
        return []
    rows = {}
    for row in bindings[:80]:
        try:
            uri = row['place']['value']; title = row['placeLabel']['value']
            point = row['location']['value']; category = row['category']['value']
            if not isinstance(uri, str):
                continue
            qid = re.fullmatch(r'https?://www\.wikidata\.org/entity/(Q[1-9]\d{0,11})', uri)
            match = WKT.fullmatch(point)
            if qid is None or match is None or not _label(title) or re.fullmatch('Q[1-9]\\d*', title):
                continue
            pos = _coordinate_pair([float(match[2]), float(match[1])])
            if pos is None or _distance_km(center, pos) > RADIUS_KM + .1 or category not in CATEGORIES:
                continue
            descriptions=[row.get(k,{}).get('value','') for k in ('description','descriptionEn') if isinstance(row.get(k),dict)]
            if any(isinstance(d,str) and re.search(r'\b(?:former|closed|defunct|demolished)\s+(?:museum|restaurant|tourist attraction)|permanently closed|бывш\w*\s+(?:музе|рестора|достопримечательност)|закрыт\w*\s+(?:музе|рестора)',d,re.I) for d in descriptions):continue
            local=row.get('localLabel',{});localized=local.get('value') if isinstance(local,dict) and local.get('xml:lang')==safe_language(language) else None
            if _label(localized) and not re.fullmatch(r'Q[1-9]\d*',localized):title=localized
            ident = qid[1]
            old = rows.get(ident)
            if old and TYPE_PRIORITY[old['category']] <= TYPE_PRIORITY[category]:
                continue
            rows[ident] = {'id': ident, 'name': title.strip(), 'category': category,
                           'lat': pos[0], 'lon': pos[1]}
            for key in ('description','descriptionEn'):
                field=row.get(key,{})
                if isinstance(field,dict) and _label(field.get('value')) and field.get('xml:lang') in LANGUAGES:
                    rows[ident]['description']=field['value'].strip();rows[ident]['description_lang']=field['xml:lang'];break
            field=row.get('article',{})
            if isinstance(field,dict):
                article=article_link(field.get('value'),language)
                if article:rows[ident]['article_url']=article;rows[ident]['article_language']=safe_language(language)
        except (ValueError, TypeError, AttributeError, KeyError, OverflowError):
            continue
    return list(rows.values())


class GuideStore(GuestStore):
    """One durable global request gate and bounded public metadata cache.

    Uses the existing PostgreSQL instance and a distinct advisory lock. The
    exact date, hotel name and account ID are not stored in the shared cache.
    If the database is unavailable, no outbound request is made.
    """
    def _transaction(self, action):
        with closing(self.connect()) as conn, closing(conn.cursor()) as cur:
            try:
                if self.sqlite_path is not None:
                    cur.execute('BEGIN IMMEDIATE')
                    now = time.time()
                else:
                    cur.execute('SELECT pg_advisory_xact_lock(%s)', (LOCK_ID,))
                    cur.execute('SELECT EXTRACT(EPOCH FROM clock_timestamp())')
                    now = float(cur.fetchone()[0])
                cur.execute('CREATE TABLE IF NOT EXISTS velia_trip_guide_gate (id INTEGER PRIMARY KEY, until_at DOUBLE PRECISION NOT NULL, lease TEXT NOT NULL)')
                cur.execute("INSERT INTO velia_trip_guide_gate VALUES(1,0,'') ON CONFLICT(id) DO NOTHING")
                cur.execute('CREATE TABLE IF NOT EXISTS velia_trip_guide_cache (key TEXT PRIMARY KEY, expires DOUBLE PRECISION NOT NULL, body TEXT NOT NULL)')
                result = action(cur, now)
                conn.commit()
                return result
            except BaseException:
                conn.rollback()
                raise

    def take(self, key):
        def action(cur, now):
            self.execute(cur, 'DELETE FROM velia_trip_guide_cache WHERE expires<=?', (now,))
            self.execute(cur, 'SELECT body FROM velia_trip_guide_cache WHERE key=?', (key,))
            row = cur.fetchone()
            if row:
                return 'cached', json.loads(row[0])
            cur.execute('SELECT until_at FROM velia_trip_guide_gate WHERE id=1')
            if cur.fetchone()[0] > now:
                return 'busy', None
            lease = uuid.uuid4().hex
            self.execute(cur, 'UPDATE velia_trip_guide_gate SET until_at=?,lease=? WHERE id=1',
                         (now + SPACING, lease))
            return 'run', lease
        return self._transaction(action)

    def finish(self, key, lease, rows, retry_after=0):
        def action(cur, now):
            cur.execute('SELECT until_at,lease FROM velia_trip_guide_gate WHERE id=1')
            until, current = cur.fetchone()
            if current != lease:
                return False
            if retry_after:
                self.execute(cur, "UPDATE velia_trip_guide_gate SET until_at=?,lease='' WHERE id=1",
                             (max(until, now + retry_after),))
            if rows is not None:
                self.execute(cur, 'INSERT INTO velia_trip_guide_cache VALUES(?,?,?) ON CONFLICT (key) DO UPDATE SET expires=excluded.expires,body=excluded.body',
                             (key, now + CACHE_SECONDS, json.dumps(rows, ensure_ascii=False, allow_nan=False)))
                suffix = ' LIMIT -1 OFFSET ?' if self.sqlite_path else ' OFFSET ?'
                self.execute(cur, 'DELETE FROM velia_trip_guide_cache WHERE key IN (SELECT key FROM velia_trip_guide_cache ORDER BY expires DESC,key' + suffix + ')', (MAX_CACHE,))
            return True
        return self._transaction(action)


@lru_cache(maxsize=1)
def _store(dsn):
    return GuideStore(dsn)


def _retry_after(response):
    value = response.headers.get('Retry-After', '')
    try:
        return max(65, min(86400, int(value)))
    except (TypeError, ValueError):
        return 300


async def _public_fetch(center, country, city=None,language='en'):
    """Return (raw, cacheable, retry seconds), one HTTPS endpoint only."""
    async with ClientSession(timeout=ClientTimeout(total=LOOKUP_TIMEOUT, connect=3),
                             cookie_jar=DummyCookieJar(), trust_env=False) as client:
        async with client.get(ENDPOINT, params={'query': city_guide_query(city, country,language) if city is not None else guide_query(center, country,language), 'format': 'json', 'timeout': '8s'},
                              headers={'User-Agent': 'VELIA/1.0 (+https://velyoncore.ai)',
                                       'Accept': 'application/sparql-results+json'}, allow_redirects=False) as response:
            if response.status in (403, 429, 503):
                return None, False, 86400 if response.status == 403 else _retry_after(response)
            if response.status != 200:
                return None, False, 0
            body = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                body.extend(chunk)
                if len(body) > 256000:
                    return None, False, 0
            try:
                data = json.loads(body)
            except (ValueError, UnicodeError):
                return None, False, 0
            valid = isinstance(data, dict) and isinstance(data.get('results'), dict) and isinstance(data['results'].get('bindings'), list)
            return data, valid, 0


async def _lookup(center, country, city=None,language='en'):
    dsn = os.getenv('VELIA_WEB_GUEST_DATABASE_URL')
    if not dsn:
        return []
    try:
        # Deduplicate all hotels within ~1 km; exact distance is computed later.
        store = _store(dsn)
        language=safe_language(language)
        fingerprint = f'wdqs-city-v4:{city}:{country}:{language}' if city is not None else f'wdqs-v4:{center[0]:.2f}:{center[1]:.2f}:{country}:{language}'
        key = hashlib.sha256(fingerprint.encode()).hexdigest()
        state, value = await asyncio.to_thread(store.take, key)
        if state == 'cached':
            return value
        if state != 'run':
            return []
        raw, valid, retry = await _public_fetch(center, country, city,language)
        rows = (_normalize_city(raw, city,language) if city is not None else _normalize(raw, center,language)) if valid else None
        # If finishing cannot persist the gate/cache, fail closed.
        if not await asyncio.to_thread(store.finish, key, value, rows, retry):
            return []
        return rows or []
    except Exception:
        return []


def _handoff(city, country,language='en'):
    labels={
      'ar':('معالم سياحية','متاحف','مطاعم'),'de':('Sehenswürdigkeiten','Museen','Restaurants'),
      'en':('tourist attractions','museums','restaurants'),'es':('atracciones turísticas','museos','restaurantes'),
      'fr':('attractions touristiques','musées','restaurants'),'hi':('पर्यटन स्थल','संग्रहालय','रेस्तरां'),
      'id':('tempat wisata','museum','restoran'),'it':('attrazioni turistiche','musei','ristoranti'),
      'ja':('観光名所','博物館','レストラン'),'ko':('관광 명소','박물관','식당'),
      'nl':('bezienswaardigheden','musea','restaurants'),'pl':('atrakcje turystyczne','muzea','restauracje'),
      'pt':('atrações turísticas','museus','restaurantes'),'ru':('достопримечательности','музеи','рестораны'),
      'tr':('gezilecek yerler','müzeler','restoranlar'),'uk':('визначні місця','музеї','ресторани'),
      'vi':('điểm tham quan','bảo tàng','nhà hàng'),'zh':('旅游景点','博物馆','餐厅')}
    return [{'category': category, 'url': _map_url('search', query=f'{label} {city}, {country}')}
            for category,label in zip(CATEGORIES,labels[safe_language(language)])]



def _pack_places(rows, origin, anchor='hotel'):
    candidates = []
    seen = set()
    for p in rows[:80] if isinstance(rows, list) else []:
        if not isinstance(p, dict):
            continue
        pos = _coordinate_pair([p.get('lat'), p.get('lon')])
        if (pos is None or not _label(p.get('name')) or p.get('category') not in CATEGORIES
                or not isinstance(p.get('id'), str) or not re.fullmatch(r'Q[1-9]\d{0,11}', p['id'])
                or p['id'] in seen):
            continue
        distance = _distance_km(origin, pos)
        if distance > MAX_HOTEL_DISTANCE_KM:
            continue
        seen.add(p['id'])
        candidates.append({'name': p['name'].strip(), 'category': p['category'], 'lat': pos[0],
                           'lon': pos[1], 'distance_from_hotel_km': round(distance, 2) if anchor=='hotel' else None,
                           'distance_from_city_center_km': round(distance, 2) if anchor=='city_center' else None,
                           'distance_kind': 'straight_line',
                           'source_url': 'https://www.wikidata.org/wiki/' + p['id'],
                           'map_url': _map_url('search', query=_coords_text(pos)),
                           'description':p.get('description') if _label(p.get('description')) else None,
                           'description_lang':p.get('description_lang') if p.get('description_lang') in LANGUAGES else None,
                           'article_url':article_link(p.get('article_url'),p.get('article_language')),
                           'article_language':p.get('article_language') if p.get('article_language') in LANGUAGES else None})
    candidates.sort(key=lambda p: (p['distance_from_hotel_km'] if anchor=='hotel' else p['distance_from_city_center_km'], p['name'].casefold(), p['source_url']))
    # Give independently verified restaurants a chance even in dense tourist areas.
    attractions = [p for p in candidates if p['category'] != 'restaurant'][:14]
    restaurants = [p for p in candidates if p['category'] == 'restaurant'][:7]
    return attractions + restaurants


def _route(origin, indices, places):
    if not indices:
        return None
    points = [(places[i]['lat'], places[i]['lon']) for i in indices]
    # No travel time/distance computed. Walking preview only for compact suggestions.
    params = {'origin': _coords_text(origin), 'destination': _coords_text(points[-1])}
    if len(points) > 1:
        params['waypoints'] = '|'.join(_coords_text(v) for v in points[:-1])
    if all(_distance_km(a, b) <= 2.5 for a, b in zip([origin] + points, points)):
        params['travelmode'] = 'walking'
    return _map_url('dir', **params)


def _schedule(places, origin, checkin, checkout):
    # Suggest actual full dates without inventing arrival/departure schedules.
    full_days = max(0, (checkout - checkin).days - 1)
    count = min(7, max(1, full_days))
    first = checkin + timedelta(days=1) if full_days else checkin
    attractions = [i for i,p in enumerate(places) if p['category'] != 'restaurant']
    restaurants = [i for i,p in enumerate(places) if p['category'] == 'restaurant']
    days = []
    def closest(choices, pos):
        return min(choices, key=lambda i: (_distance_km(pos, (places[i]['lat'], places[i]['lon'])), i))
    for n in range(count):
        if not attractions and not restaurants:
            break
        indices = []
        last = origin
        for _ in range(min(2, len(attractions))):
            i = closest(attractions, last)
            attractions.remove(i); indices.append(i)
            last = (places[i]['lat'], places[i]['lon'])
        if restaurants:
            i = closest(restaurants, last); restaurants.remove(i); indices.append(i)
        day = first + timedelta(days=n)
        days.append({'day': (day - checkin).days + 1, 'date': day.isoformat(),
                     'place_indices': indices, 'route_url': _route(origin, indices, places),
                     'suggested': True})
    return days


async def build_city_guide(params, *, hotel=None, search=None):
    """Guide data. Test injection: search is async callable(anchor,country)->raw WDQS JSON.
    Anchor is a coordinate tuple for hotel lookups, or exact city name otherwise.

    Existing WebSearch connectors are deliberately ignored: their snippets do
    not prove coordinates or operating status and may carry a provider charge.
    """
    checkin, checkout, nights = _days(params)
    city, country = params['city'], params['country_code']
    language=safe_language(params.get('language'))
    handoff = _handoff(city, country,language)
    result = {'status': 'handoff', 'city': city, 'country_code': country, 'nights': nights,
              'places': [], 'days': [], 'handoff': handoff, 'source': None, 'attribution': None,
              'distance_kind': None, 'route_kind': 'external_preview', 'opening_hours_verified': False,
              'availability_verified': False, 'planned_days': 0, 'language':language}
    # Only trust selected hotel coordinates from the verified city-scoped hotel
    # adapter, not user-provided/current device location or arbitrary URLs.
    valid_hotel = isinstance(hotel, dict) and isinstance(hotel.get('city'), str) and hotel['city'].casefold() == city.casefold()
    origin = _coordinate_pair(hotel.get('coordinates')) if valid_hotel else None
    anchor = 'hotel' if origin is not None else 'city_center'
    city_source = None
    try:
        # Stay within the parent mission's shared time budget.
        injected = callable(search) and not hasattr(search, 'search')
        if origin is not None:
            center = tuple(round(v, 2) for v in origin)
            if _coordinate_pair(center) is None:
                return result
            if injected:
                raw = await asyncio.wait_for(search(center, country), timeout=LOOKUP_TIMEOUT)
                rows = _normalize(raw, center,language)
            else:
                rows = await asyncio.wait_for(_lookup(center, country,language=language), timeout=14)
        else:
            if injected:
                raw = await asyncio.wait_for(search(city, country), timeout=LOOKUP_TIMEOUT)
                found = _normalize_city(raw, city,language)
            else:
                found = await asyncio.wait_for(_lookup(None, country, city,language), timeout=14)
            if not isinstance(found, dict) or not isinstance(found.get('id'), str) or not re.fullmatch(r'Q[1-9]\d{0,11}', found['id']):
                return result
            origin = _coordinate_pair(found.get('coordinates'))
            if origin is None:
                return result
            rows = found.get('rows', [])
            city_source = 'https://www.wikidata.org/wiki/' + found['id']
    except Exception:
        return result
    places = _pack_places(rows, origin, anchor)
    if not places:
        return result
    days = _schedule(places, origin, checkin, checkout)
    return {**result, 'status': 'ready' if days else 'partial', 'places': places, 'days': days,
            'planned_days': len(days), 'source': 'Wikidata', 'attribution': 'Structured data: Wikidata contributors (CC0)',
            'distance_kind': 'straight_line', 'anchor_kind': anchor,
            'hotel_name': hotel.get('name') if anchor=='hotel' and _label(hotel.get('name')) else None,
            'hotel_coordinates': list(origin) if anchor=='hotel' else None,
            'city_coordinates': list(origin) if anchor=='city_center' else None,
            'city_source_url': city_source,
            'anchor_note': 'Wikidata representative city coordinate, not a surveyed city centre' if anchor=='city_center' else None}
