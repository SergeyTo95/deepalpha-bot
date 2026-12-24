"""Read-only venue discovery. Public Wikidata CC0 data, shared bounded query gate.
No rating, menu, inventory, business hours or reservation claims. Map links are
user-click handoffs; no user location, account data, or personal address is sent.
"""
import asyncio
import hashlib
import json
import os
import re
from aiohttp import ClientSession, ClientTimeout, DummyCookieJar
from desktop.flight_missions import _city
from desktop.mission_schema import require
from desktop import trip_guide as guide

OSM_ENDPOINT='https://overpass-api.de/api/interpreter'
OSM_COPYRIGHT='https://www.openstreetmap.org/copyright'
OSM_DAY_CAP=60  # 60 x 8s maximum server processing time < public 10min/day.
OSM_RADIUS_METERS=2500
MAX_CATEGORIES=6
# Documented public OSM tags: https://wiki.openstreetmap.org/wiki/Key:craft
# A named map entry is not a certification, authorization or review.
SERVICES={
    'plumber':('craft','plumber'), 'electrician':('craft','electrician'),
    'locksmith':('craft','locksmith'), 'carpenter':('craft','carpenter'),
    'hvac':('craft','hvac'), 'cleaning':('craft','cleaning'),
    'electronics_repair':('craft','electronics_repair'),
    'car_repair':('shop','car_repair'), 'clinic':('amenity','clinic'),
    'dentist':('amenity','dentist'), 'vet':('amenity','veterinary'),
    'laundry':('shop','laundry'), 'hairdresser':('shop','hairdresser'),
    'pharmacy':('amenity','pharmacy'), 'bicycle_repair':('service:bicycle:repair','yes'),
    'shoemaker':('craft','shoemaker'),
}
OSM_TAGS={'restaurant':'["amenity"="restaurant"]','cafe':'["amenity"="cafe"]',
          'shop':'["shop"]["shop"!~"^(supermarket|mall|department_store|vacant|no)$"]',
          'supermarket':'["shop"="supermarket"]','mall':'["shop"="mall"]',
          'department_store':'["shop"="department_store"]'}
OSM_TAGS.update({c:f'["{k}"="{v}"]' for c,(k,v) in SERVICES.items()})
CLASSES = {'restaurant':'Q11707','cafe':'Q30022','shop':'Q213441','supermarket':'Q180846',
           'mall':'Q11315','department_store':'Q216107'}
# The same OSM budget, global lock and validated city are used. New services
# use only documented OSM tags, not guessed Wikidata class IDs.
CATEGORIES=tuple(OSM_TAGS)
# Public venue intent, not online product purchases or business management.
VENUE = r'сантехник|электрик|слесар|столяр|плотник|клини[нк]|уборк|химчист|прачечн|ремонт|мастерск|мастер(?:а|ов|у)\b|бытов[\w ]{0,9}услуг|сервисн[\w ]{0,12}центр|автосервис|стоматолог|ветеринар|парикмахер|аптек|кондиционер|\b(?:plumbers?|electricians?|locksmiths?|carpenters?|clinics?|dentists?|vets?|veterinarians?|cleaners?|cleaning services?|laundr(?:y|ies)|repair shops?|repair services?|service cent(?:er|re)s?|car repair|electronics repair|hairdressers?|pharmac(?:y|ies)|hvac)\b|tesisatçı|elektrikçi|temizlik|tamir|servis merkezi|klinik|dişçi|veteriner|eczane|kuaför|сантехн|електрик|клінік|прибира|plombier|électricien|nettoyage|réparation|clinique|fontanero|electricista|limpieza|reparación|clínica|Klempner|Elektriker|Reinigung|Werkstatt|Klinik|idraulico|elettricista|riparazione|clinica|维修|诊所|電気工事|修理|عيادة|سباك|рестора|кафе|кофейн|магазин|супермаркет|торгов[\w ]{0,12}центр|\b(?:restaurants?|caf[eé]s?|coffee shops?|shops?|stores?|supermarkets?|malls?|shopping cent(?:er|re)s?)\b|restoran|kafe|mağaza|\bmarket\b|alışveriş merkezi|餐厅|咖啡馆|商店|超市|レストラン|カフェ|ร้านอาหาร|مطعم|متجر|restauracja|magasin|ristorante|negozio|tienda'
FIND = r'найди|подбери|поищи|покажи|посоветуй|порекомендуй|где\s+(?:поесть|купить|найти|отремонтировать|починить)|куда\s+сходить|рядом|\b(?:find|search|show|nearby|near|where to eat|where to shop|recommend|look for)\b|bul|ara|yakın|trouve|busca|trova|suche|寻找|附近|ابحث'
EXCLUDED = r'созда[йть]|разработай|открыть\s+(?:свой|бизнес)|интернет[- ]магазин|инструкци|исследовани|\b(?:manual|tutorial|research paper)\b|\bonline store\b|\b(?:build|create|design)\b'
def wants_places(goal):
    s=str(goal or '')
    return bool(re.search(VENUE,s,re.I) and re.search(FIND,s,re.I) and not re.search(EXCLUDED,s,re.I))

def validate_places(a):
    error='mission_places_invalid'
    require(isinstance(a,dict) and {'city','country_code','categories'}<=set(a)<={'city','country_code','categories','language','public_area','keyword'},error)
    require(_city(a['city']) and isinstance(a['country_code'],str) and re.fullmatch('[A-Z]{2}',a['country_code']),error)
    cats=a['categories']
    require(isinstance(cats,list) and 1<=len(cats)<=MAX_CATEGORIES and all(isinstance(v,str) and v in CATEGORIES for v in cats) and len(set(cats))==len(cats),error)
    # Optional refinements stay local and in clicked map links, never in SPARQL.
    for k in ('public_area','keyword'):
        require(a.get(k) is None or _city(a[k]),error)
    return {**a,'language':guide.safe_language(a.get('language'))}

def query(p):
    p=validate_places(p)
    city,country,language=p['city'],p['country_code'],p['language']
    base=guide.city_guide_query(city,country,language)
    original='(wd:Q570116 "attraction") (wd:Q33506 "museum") (wd:Q11707 "restaurant")'
    values=' '.join(f'(wd:{CLASSES[c]} "{c}")' for c in p['categories'] if c in CLASSES)
    if not values:
        # The only result wanted here is the exact city anchor; no WDQS venue
        # query until a documented Wikidata class is explicitly available.
        return base[:base.index('  VALUES (?class ?category)')]+'} LIMIT 80'
    assert original in base
    # Original exact city/country anchor, unique coordinate requirement. No
    # expensive recursive type scans. Prefer actual local label, also allow
    # English fallback when it exists.
    # The verified city anchor and five-km geofence establish locality.
    # Most shops omit a redundant country statement; don't discard them.
    statement=base.replace(original,values).replace('  ?place wdt:P31 ?class ; wdt:P17 ?country .\n  ?country wdt:P297 "'+country+'" .','  ?place wdt:P31 ?class .').replace('  ?place rdfs:label ?placeLabel .\n  FILTER(lang(?placeLabel) = "en")','  OPTIONAL { ?place rdfs:label ?placeLabel . FILTER(lang(?placeLabel) = "en") }')
    # Keep verified city anchor even if Wikidata has no venue records.
    start=statement.index('  VALUES (?class ?category)')
    end=statement.rfind('} LIMIT 80')
    return statement[:start]+'  OPTIONAL {\n'+statement[start:end]+'  }\n'+statement[end:]


def city_anchor(raw,city):
    if not isinstance(raw,dict) or not isinstance(raw.get('results'),dict):return None
    rows=raw['results'].get('bindings')
    if not isinstance(rows,list):return None
    anchors=set()
    for row in rows[:80]:
        try:
            if row['matchedLabel']['value']!=city:return None
            ident=re.fullmatch(r'https?://www\.wikidata\.org/entity/(Q[1-9]\d{0,11})',row['city']['value'])
            point=guide.WKT.fullmatch(row['center']['value'])
            if not ident or not point:return None
            pos=guide._coordinate_pair([float(point[2]),float(point[1])])
            if not pos:return None
            anchors.add((ident[1],pos))
        except (KeyError,TypeError,ValueError,AttributeError):return None
    return next(iter(anchors))[1] if len(anchors)==1 else None


def osm_query(center,categories):
    center=guide._coordinate_pair(center)
    if not center or not categories or len(categories)>MAX_CATEGORIES or any(c not in OSM_TAGS for c in categories):raise ValueError('invalid map search')
    lat,lon=center
    return '[out:json][timeout:8][maxsize:10485760];'+''.join(f'nwr(around:{OSM_RADIUS_METERS},{lat:.3f},{lon:.3f}){OSM_TAGS[c]}["name"];out center 20;' for c in categories)


def osm_normalize(raw,center,p):
    elements=raw.get('elements') if isinstance(raw,dict) else None
    if not isinstance(elements,list) or raw.get('remark'):return []
    candidates={}
    for item in elements[:120]:
        try:
            tags=item['tags'];typ=item['type'];ident=item['id']
            if not isinstance(tags,dict) or typ not in {'node','way','relation'} or type(ident) is not int or ident<=0:continue
            pos=guide._coordinate_pair([item.get('lat'),item.get('lon')]) if typ=='node' else guide._coordinate_pair([item.get('center',{}).get('lat'),item.get('center',{}).get('lon')])
            if not pos or guide._distance_km(center,pos)>2.65:continue
            name=tags.get('name:'+p['language']) or tags.get('name')
            if not guide._label(name) or any(k in tags for k in ('disused','abandoned','demolished','disused:shop','disused:amenity','disused:craft','abandoned:shop','abandoned:craft')):continue
            # Prefer an exact requested service over the generic shop label.
            service=next((c for c in p['categories'] if c in SERVICES and tags.get(SERVICES[c][0])==SERVICES[c][1]),None)
            if service:cat=service
            elif tags.get('amenity') in {'restaurant','cafe'}:cat=tags['amenity']
            elif tags.get('shop') in {'supermarket','mall','department_store'}:cat=tags['shop']
            elif tags.get('shop') and tags['shop'] not in {'vacant','no','closed','yes'} and tags.get('amenity') not in {'bar','pub','fast_food','ice_cream','restaurant','cafe'}:cat='shop'
            else:continue
            if cat not in p['categories']:continue
            out={'id':f'osm-{typ}-{ident}','name':name.strip(),'category':cat,
                 'lat':pos[0],'lon':pos[1],'distance_km':round(guide._distance_km(center,pos),2),
                 'source_url':f'https://www.openstreetmap.org/{typ}/{ident}',
                 'map_url':guide._map_url('search',query=guide._coords_text(pos))}
            cuisine=tags.get('cuisine')
            if isinstance(cuisine,str) and guide._label(cuisine):out['description']=cuisine.replace('_',' ').replace(';',', ')
            elif cat=='shop' and guide._label(tags.get('shop')):out['description']=tags['shop'].replace('_',' ')
            if cat in SERVICES:
                # A commercial brand tag is not proof of authorized repairs.
                brand=tags.get('brand')
                if guide._label(brand):out['description']=brand
            candidates.setdefault(out['id'],out)
        except (TypeError,KeyError,AttributeError,ValueError):continue
    rows=sorted(candidates.values(),key=lambda p:(p['distance_km'],p['name'].casefold(),p['id']))
    # Choose one category of source per search; don't combine OSM data with Wikidata.
    return [row for cat in p['categories'] for row in [x for x in rows if x['category']==cat][:5]][:12]


def reserve_osm(store):
    # This is a separate rolling budget within the same existing durable
    # global city-guide lock. Cache hits do not spend a request.
    def action(cur,now):
        cur.execute('CREATE TABLE IF NOT EXISTS velia_local_osm_calls (at DOUBLE PRECISION NOT NULL)')
        cur.execute('CREATE TABLE IF NOT EXISTS velia_local_osm_cooldown (id INTEGER PRIMARY KEY, until_at DOUBLE PRECISION NOT NULL)')
        cur.execute('INSERT INTO velia_local_osm_cooldown VALUES (1,0) ON CONFLICT(id) DO NOTHING')
        store.execute(cur,'DELETE FROM velia_local_osm_calls WHERE at <= ?',(now-86400,))
        cur.execute('SELECT until_at FROM velia_local_osm_cooldown WHERE id=1')
        if cur.fetchone()[0]>now:return False
        cur.execute('SELECT COUNT(*) FROM velia_local_osm_calls')
        if cur.fetchone()[0]>=OSM_DAY_CAP:return False
        store.execute(cur,'INSERT INTO velia_local_osm_calls VALUES (?)',(now,))
        return True
    return store._transaction(action)


def cool_osm(store,seconds):
    def action(cur,now):
        store.execute(cur,'UPDATE velia_local_osm_cooldown SET until_at=? WHERE id=1',(now+seconds,))
    store._transaction(action)


async def fetch_osm(center,p):
    async with ClientSession(timeout=ClientTimeout(total=12,connect=3),cookie_jar=DummyCookieJar(),trust_env=False) as client:
        async with client.post(OSM_ENDPOINT,data={'data':osm_query(center,p['categories'])},headers={'User-Agent':'VELIA/1.0 (+https://velyoncore.ai)','Accept':'application/json'},allow_redirects=False) as response:
            if response.status in (403,429,503,504):
                return [],86400 if response.status==403 else guide._retry_after(response)
            if response.status!=200:return [],0
            body=bytearray()
            async for chunk in response.content.iter_chunked(65536):
                body.extend(chunk)
                if len(body)>256000:return [],0
            return osm_normalize(json.loads(body),center,p),0


def normalize(raw,p):
    p=validate_places(p)
    bindings=raw.get('results',{}).get('bindings',[]) if isinstance(raw,dict) and isinstance(raw.get('results'),dict) else []
    if not isinstance(bindings,list):return []
    anchors=set(); candidates=[]
    for row in bindings[:80]:
        try:
            if row['matchedLabel']['value']!=p['city']:return []
            city_id=re.fullmatch(r'https?://www\.wikidata\.org/entity/(Q[1-9]\d{0,11})',row['city']['value'])
            point=guide.WKT.fullmatch(row['center']['value'])
            if not city_id or not point:return []
            anchor=guide._coordinate_pair([float(point[2]),float(point[1])])
            if anchor is None:return []
            anchors.add((city_id[1],anchor))
            ident=re.fullmatch(r'https?://www\.wikidata\.org/entity/(Q[1-9]\d{0,11})',row['place']['value'])
            loc=guide.WKT.fullmatch(row['location']['value'])
            category=row['category']['value']
            if not ident or not loc or category not in p['categories']:continue
            pos=guide._coordinate_pair([float(loc[2]),float(loc[1])])
            if not pos:continue
            dist=guide._distance_km(anchor,pos)
            if dist>guide.RADIUS_KM+.1:continue
            def val(k):return row.get(k,{}).get('value','')
            name=val('localLabel') or val('placeLabel')
            if not guide._label(name) or re.fullmatch(r'Q[1-9]\d*',name):continue
            desc=val('description') or val('descriptionEn')
            if any(re.search(r'\b(?:former|defunct|closed|demolished)\b|permanently closed|бывш\w*|закрыт\w*',str(val(k)),re.I) for k in ('description','descriptionEn')):continue
            item={'id':ident[1],'name':name.strip(),'category':category,
                  'lat':pos[0],'lon':pos[1],'distance_km':round(dist,2),
                  'source_url':'https://www.wikidata.org/wiki/'+ident[1],
                  'map_url':guide._map_url('search',query=guide._coords_text(pos))}
            if guide._label(desc):item['description']=desc.strip()
            candidates.append(item)
        except (TypeError,ValueError,KeyError,AttributeError,OverflowError):continue
    if len(anchors)!=1:return []
    # Stable dedup and balanced categories, not a popularity ranking.
    found={};result=[]
    for x in sorted(candidates,key=lambda x:(x['distance_km'],x['name'].casefold(),x['id'])):
        found.setdefault(x['id'],x)
    for cat in p['categories']:
        result.extend([x for x in found.values() if x['category']==cat][:5])
    return result[:12]

async def _fetch(p):
    async with ClientSession(timeout=ClientTimeout(total=9,connect=3),cookie_jar=DummyCookieJar(),trust_env=False) as client:
        async with client.get(guide.ENDPOINT,params={'query':query(p),'format':'json','timeout':'8s'},headers={'User-Agent':'VELIA/1.0 (+https://velyoncore.ai)','Accept':'application/sparql-results+json'},allow_redirects=False) as response:
            if response.status in (403,429,503):return None,86400 if response.status==403 else guide._retry_after(response)
            if response.status!=200:return None,0
            body=bytearray()
            async for chunk in response.content.iter_chunked(65536):
                body.extend(chunk)
                if len(body)>256000:return None,0
            raw=json.loads(body)
            if not isinstance(raw,dict) or not isinstance(raw.get('results'),dict) or not isinstance(raw['results'].get('bindings'),list):return None,0
            return {"places":normalize(raw,p),"center":city_anchor(raw,p["city"]),"source":"Wikidata (CC0)"},0

async def _lookup(p):
    dsn=os.getenv('VELIA_WEB_GUEST_DATABASE_URL')
    if not dsn:return []
    # Share existing city's global gate and bounded public metadata cache.
    key=hashlib.sha256(json.dumps(['local-places-v3',p['city'],p['country_code'],sorted(p['categories']),p['language']],ensure_ascii=False).encode()).hexdigest()
    try:
        store=guide._store(dsn)
        state,lease=await asyncio.to_thread(store.take,key)
        if state=='cached':return lease
        if state!='run':return []
        fetched,retry=await _fetch(p)
        result={'places':fetched['places'],'source':fetched['source']} if fetched else None
        if fetched and fetched.get('center') and await asyncio.to_thread(reserve_osm,store):
            try:
                osm,delay=await fetch_osm(fetched['center'],p)
                if delay:await asyncio.to_thread(cool_osm,store,delay)
                if osm and len({x['category'] for x in osm})>=len({x['category'] for x in fetched['places']}):result={'places':osm,'source':'OpenStreetMap (ODbL)'}
            except Exception:
                pass
        if not await asyncio.to_thread(store.finish,key,lease,result,retry):return []
        return result or []
    except Exception:return []

LABELS={
 'en':('restaurants','cafes','shops','supermarkets','shopping centers','department stores'),
 'ru':('рестораны','кафе','магазины','супермаркеты','торговые центры','универмаги'),
 'tr':('restoranlar','kafeler','mağazalar','süpermarketler','alışveriş merkezleri','mağazalar'),
 'de':('Restaurants','Cafés','Geschäfte','Supermärkte','Einkaufszentren','Kaufhäuser'),
 'fr':('restaurants','cafés','magasins','supermarchés','centres commerciaux','grands magasins'),
 'es':('restaurantes','cafeterías','tiendas','supermercados','centros comerciales','grandes almacenes'),
 'it':('ristoranti','caffè','negozi','supermercati','centri commerciali','grandi magazzini'),
 'uk':('ресторани','кафе','магазини','супермаркети','торгові центри','універмаги'),
 'ar':('مطاعم','مقاهي','متاجر','سوبر ماركت','مراكز تسوق','متاجر كبرى'),
 'zh':('餐厅','咖啡馆','商店','超市','购物中心','百货商店'),
 'ja':('レストラン','カフェ','店','スーパーマーケット','ショッピングセンター','百貨店'),
 'ko':('식당','카페','상점','슈퍼마켓','쇼핑몰','백화점'),
 'hi':('रेस्तरां','कैफे','दुकानें','सुपरमार्केट','शॉपिंग सेंटर','डिपार्टमेंट स्टोर'),
 'id':('restoran','kafe','toko','supermarket','pusat perbelanjaan','toserba'),
 'nl':('restaurants','cafés','winkels','supermarkten','winkelcentra','warenhuizen'),
 'pl':('restauracje','kawiarnie','sklepy','supermarkety','centra handlowe','domy towarowe'),
 'pt':('restaurantes','cafés','lojas','supermercados','centros comerciais','lojas de departamento'),
 'vi':('nhà hàng','quán cà phê','cửa hàng','siêu thị','trung tâm mua sắm','cửa hàng bách hóa'),
}
SERVICE_LABELS={
 'en':('plumbers','electricians','locksmiths','carpenters','air conditioning repair','cleaning services','electronics repair','car repair','clinics','dentists','veterinary clinics','laundry','hairdressers','pharmacies','bicycle repair','shoemakers'),
 'ru':('сантехники','электрики','слесари и замки','столяры','ремонт кондиционеров','клининговые услуги','ремонт электроники','автосервис','клиники','стоматологи','ветеринарные клиники','прачечные','парикмахерские','аптеки','ремонт велосипедов','сапожники'),
 'tr':('tesisatçı','elektrikçi','çilingir','marangoz','klima servisi','temizlik şirketi','elektronik tamiri','oto tamiri','klinik','diş hekimi','veteriner','çamaşırhane','kuaför','eczane','bisiklet tamiri','ayakkabı tamiri'),
 'uk':('сантехніки','електрики','слюсарі','столяри','ремонт кондиціонерів','клінінгові послуги','ремонт електроніки','автосервіс','клініки','стоматологи','ветеринарні клініки','пральні','перукарні','аптеки','ремонт велосипедів','ремонт взуття'),
 'de':('Klempner','Elektriker','Schlüsseldienst','Tischler','Klimaservice','Reinigungsdienst','Elektronikreparatur','Autowerkstatt','Kliniken','Zahnärzte','Tierarztpraxen','Wäscherei','Friseure','Apotheken','Fahrradreparatur','Schuhreparatur'),
 'es':('fontaneros','electricistas','cerrajeros','carpinteros','reparación de aire acondicionado','limpieza','reparación electrónica','taller mecánico','clínicas','dentistas','veterinarias','lavanderías','peluquerías','farmacias','reparación de bicicletas','reparación de calzado'),
 'fr':('plombiers','électriciens','serruriers','menuisiers','réparation climatisation','nettoyage','réparation électronique','garages automobiles','cliniques','dentistes','vétérinaires','laveries','coiffeurs','pharmacies','réparation vélos','cordonniers'),
 'it':('idraulici','elettricisti','fabbri','falegnami','riparazione climatizzatori','pulizie','riparazione elettronica','autofficine','cliniche','dentisti','veterinari','lavanderie','parrucchieri','farmacie','riparazione biciclette','calzolai'),
}
async def prepare_places(a,*,lookup=None):
    p=validate_places(a)
    labels={**dict(zip(CLASSES,LABELS[p['language']])),**dict(zip(SERVICES,SERVICE_LABELS.get(p['language'],SERVICE_LABELS['en'])))}
    handoff=[{'category':c,'url':guide._map_url('search',query=' '.join(x for x in [p.get('keyword'),labels[c],p.get('public_area'),p['city'],p['country_code']] if x))}
             for c in p['categories']]
    # Specific area is a user-controlled map handoff, not a guessed geocode.
    # A keyword narrows returned names/descriptions; it never invents cuisines.
    found=[] if p.get('public_area') else await (lookup or _lookup)(p)
    source=found.get('source','Wikidata (CC0)') if isinstance(found,dict) else 'Wikidata (CC0)'
    rows=found.get('places',[]) if isinstance(found,dict) else found
    if p.get('keyword'):
        key=p['keyword'].casefold()
        rows=[x for x in rows if key in (x['name']+' '+x.get('description','')).casefold()]
    return {'city':p['city'],'country_code':p['country_code'],'language':p['language'],
            'categories':p['categories'],'places':rows,'handoff':handoff,
            'source':source,'status':'found' if rows else 'handoff',
            'distance_kind':'straight_line_from_representative_city_point',
            'opening_hours_verified':False,'ratings_verified':False,'inventory_verified':False,
            'reserved':False,'paid':False,'verified_offers':False}
