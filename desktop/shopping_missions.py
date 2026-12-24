"""Read-only, bounded retail discovery using the existing public search provider.

Snippet amounts are indicative, not offers or checkout quotes. No scraping,
recurring polling, purchases, account addresses or payment information.
"""
import re
from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone
from urllib.parse import urlencode
from desktop.mission_schema import require
from desktop.web_search import public_url, SearchUnavailable, text as public_text
from desktop.flight_missions import _city

# Services and regulated items must not be routed into retail price search.
SERVICE = re.compile(r'клиник|стоматолог|ветеринар|сантехник|электрик|ремонт|автосервис|сервисн[\w ]{0,12}центр|химчист|прачечн|уборк|\b(?:clinic|dentist|veterinary|plumber|electrician|repair service|service cent(?:er|re)|cleaning service|laundry)\b|klinik|dişçi|tesisatçı|elektrikçi|tamir|servis merkezi', re.I)
INTENT = re.compile(r'цен[ауые]|стоимост|подешевле|дешевле|купить|покупк|скидк|товар|\b(?:price|prices|buy|shopping|purchase|discount|cheaper|deals?)\b|fiyat|satın al|indirim|prix|precio|prezzo|preis', re.I)
NEGATIVE = re.compile(r'авиабилет|отел|гостиниц|брон|\b(?:flight|hotel|booking|tickets?|stock|shares|crypto)\b|билет|акци[ияй]\s+компани|крипт|аренд|\brent\b|рецепт|лекарств|оружи|патрон|\b(?:weapon|ammunition|firearms?|prescription)\b|(?:ресторан|кафе)\s|\b(?:restaurant|cafe)\b', re.I)
ACTION = re.compile(r'найди|подбери|поищи|где|сравни|проверь|отследи|хочу|ищу|\b(?:find|search|compare|where|track|check|looking for|buy)\b|bul|ara|karşılaştır|busca|trouve|trova|suche', re.I)
PRIVATE = re.compile(r'@|https?://|[\r\n]|\b(?:passport|address|password|credit card|cvv|pin code|api key)\b|паспорт|домашн\w*\s+адрес|парол|номер\s+карт|код\s+доступа|(?:\d[\s-]*){9,}',re.I)
CODES='USD EUR GBP TRY RUB BYN PLN CAD AUD JPY CHF AED INR BRL MXN CNY UAH SEK NOK DKK CZK HUF RON KRW SGD NZD SAR ZAR'.split()
MARKERS={c:c for c in CODES}|{'€':'EUR','£':'GBP','₺':'TRY','₽':'RUB','US$':'USD','руб.':'RUB','руб':'RUB','TL':'TRY'}
MARKER='|'.join(re.escape(c) for c in sorted(MARKERS,key=len,reverse=True))
AMOUNT=r'\d{1,9}(?:[ .\u202f\u00a0,]\d{3})*(?:[.,]\d{1,2})?'
PRICE=re.compile(r'(?<![\w.])(?:(?P<before>'+MARKER+r')\s*(?P<a>'+AMOUNT+r')|(?P<b>'+AMOUNT+r')\s*(?P<after>'+MARKER+r'))(?![\w.])',re.I)
DISALLOWED_PRICE=re.compile(r'от\s+|from\s+|до\s+|up to|monthly|per month|/mo|(?:в\s+месяц)|installment|рассроч|в\s+кредит|shipping|delivery|доставк|эконом|saving|скидк|discount|\bwas\b',re.I)

def wants_shopping(goal):
    return isinstance(goal,str) and bool(INTENT.search(goal) and ACTION.search(goal) and not NEGATIVE.search(goal) and not SERVICE.search(goal))

def _clean(s,n):
    return isinstance(s,str) and 1<=len(s.strip())<=n and not PRIVATE.search(s) and not re.search(r'[<>\x00-\x1f]',s)

def validate_shopping(a,goal):
    require(isinstance(a,dict) and set(a)=={'product','market','currency','alternatives'} and wants_shopping(goal),'mission_shopping_invalid')
    # Literal product and market names only (no unrelated private query context).
    norm=lambda s:' '.join(s.casefold().split())
    require(_clean(a['product'],100) and norm(a['product']) in norm(goal),'mission_shopping_invalid')
    require(_clean(a['market'],60) and _city(a['market']) and norm(a['market']) in norm(goal),'mission_shopping_invalid')
    require(a['currency'] is None or a['currency'] in CODES,'mission_shopping_invalid')
    require(type(a['alternatives']) is bool,'mission_shopping_invalid')
    if a['alternatives']:
        require(bool(re.search(r'аналог|альтернатив|замен|\b(?:alternatives?|similar|substitute)\b|alternatif|muadil',goal,re.I)),'mission_shopping_invalid')
    return a

def _decimal(value):
    value=re.sub(r'[ \u00a0\u202f]','',value)
    # Last separator with 1–2 digits is decimal; groups of three are thousands.
    parts=re.split(r'[,.]',value)
    if len(parts)>1 and len(parts[-1])<=2: value=''.join(parts[:-1])+'.'+parts[-1]
    else: value=''.join(parts)
    try:
        amount=Decimal(value)
        if Decimal('0')<amount<=Decimal('999999999'):return format(amount,'f')
    except InvalidOperation:pass
    return None

def candidate_price(snippet):
    if not isinstance(snippet,str) or DISALLOWED_PRICE.search(snippet):return None
    matches=list(PRICE.finditer(snippet))
    if len(matches)!=1:return None
    m=matches[0]
    currency=MARKERS.get((m.group('before') or m.group('after')).upper())
    if currency is None:currency=MARKERS.get(m.group('before') or m.group('after'))
    amount=_decimal(m.group('a') or m.group('b'))
    return {'amount':amount,'currency':currency,'evidence':m.group(0)} if amount and currency else None

def normalize_results(raw,a):
    rows=[]; seen=set(); product=' '.join(a['product'].casefold().split())
    for r in (raw.get('results') or [])[:6]:
        if not isinstance(r,dict):continue
        url=public_url(r.get('url'));title=public_text(r.get('title'),160);snippet=public_text(r.get('snippet'),500)
        if not url or not url.startswith('https://') or url in seen or not title or not snippet:continue
        seen.add(url)
        match=product in ' '.join(title.casefold().split())
        # The textual match is not an identity guarantee (variants/condition may differ).
        price=candidate_price(snippet)
        if price and a['currency'] and a['currency']!=price['currency']:price=None
        rows.append({'title':title[:160],'url':url,'snippet':snippet[:500],
            'match':'name_in_title' if match else 'related_source','price_hint':price if match else None,
            'delivery_verified':False,'availability_verified':False})
    return rows

async def prepare_shopping(a,goal,search):
    validate_shopping(a,goal)
    query=f"{a['product']} {a['market']} price retailer delivery"
    if a['currency']:query+=' '+a['currency']
    if a['alternatives']:query+=' alternatives'
    raw={}
    if search and search.available:
        try:raw=await search.search(query)
        except SearchUnavailable:pass
    if not isinstance(raw,dict):raw={}
    rows=normalize_results(raw,a)
    return {'parameters':a,'results':rows,'searched_at':raw.get('retrieved_at'),
        'checked_at':datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'search_url':'https://www.google.com/search?'+urlencode({'q':query}),
        'verified_offers':False,'paid':False,'ordered':False,'background_tracking':False,
        'search_state':'source_leads' if rows else 'handoff_only'}
