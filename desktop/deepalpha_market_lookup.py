"""On-demand discovery of indexed hyperlinks, not a Polymarket data feed."""
import asyncio
from collections import deque
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import re
import json
from time import monotonic
import unicodedata
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from desktop.deepalpha_indexed_links import indexed_candidates
from desktop.web_search import SearchUnavailable

MARKET_LOOKUP_PATH="/web-api/v1/deepalpha/find-market"
RELATIVE={"сегодня":0,"завтра":1,"today":0,"tonight":0,"tomorrow":1,"bugün":0,"yarın":1}


def public_keywords(value, zone_name, *, now=None):
    if not isinstance(value,str) or not isinstance(zone_name,str) or len(zone_name)>70:
        raise ValueError
    normalized=unicodedata.normalize("NFKC",value).strip()
    stated_dates=set(re.findall(r"(?<!\w)20\d{2}-\d{2}-\d{2}(?!\w)",normalized))
    if len(stated_dates)>1:
        raise ValueError
    for stamp in stated_dates:
        date.fromisoformat(stamp)
    private_scan=re.sub(r"(?<!\w)20\d{2}-\d{2}-\d{2}(?!\w)","",normalized)
    if not 5<=len(normalized)<=240 or re.search(
        r"@|[\x00-\x1f]|https?\s*[:/] |(?<!\w)(?:[+]?\d[\s().-]*){7,}|"
        r"\b(?:password|passphrase|email|пароль|аккаунт|кошел[её]к|секретный)\b",
        private_scan,re.I|re.X
    ):
        raise ValueError
    words=re.findall(r"20\d{2}-\d{2}-\d{2}|[^\W_]+",normalized,flags=re.UNICODE)[:28]
    if not words:
        raise ValueError
    zone=ZoneInfo(zone_name)
    relative={RELATIVE[w.casefold()] for w in words if w.casefold() in RELATIVE}
    if len(relative)>1:
        raise ValueError
    target=None
    if relative:
        now=now or datetime.now(timezone.utc)
        target=(now.astimezone(zone).date()+timedelta(days=relative.pop())).isoformat()
        if stated_dates and target not in stated_dates:
            raise ValueError
        words=[w for w in words if w.casefold() not in RELATIVE and w!=target]
    if len(" ".join(words))<5:
        raise ValueError
    return " ".join(words),target


def setup_market_lookup(app, *, session_for, same_origin, json_response, origin, web_search):
    recent={}
    global_attempts=deque()
    daily=deque()
    slots=set()

    async def handle(request):
        def error(code,status):
            return json_response({"ok":False,"error":code},status)
        if not same_origin(request):
            return error("invalid_origin",403)
        try:
            session=await session_for(request)
        except Exception:
            return error("authentication_unavailable",503)
        if not session:
            return error("unauthorized",401)
        try:
            body=bytearray()
            async for chunk in request.content.iter_chunked(1024):
                if len(body)+len(chunk)>2048:
                    return error("request_too_large",413)
                body.extend(chunk)
            data=json.loads(body)
            if not isinstance(data,dict) or set(data)!={"query","timezone","account"}:
                raise ValueError
            query,target=public_keywords(data["query"],data["timezone"])
        except (ValueError,TypeError,ZoneInfoNotFoundError,UnicodeError):
            return error("market_lookup_invalid",422)
        owner=sha256((origin+":"+str(session.user_id)).encode()).hexdigest()[:24]
        if data["account"]!=owner:
            return error("account_changed",409)
        if not web_search or not web_search.available:
            return error("market_lookup_unavailable",503)
        tick=monotonic()
        for user,last in list(recent.items()):
            if tick-last>=20:
                del recent[user]
        while global_attempts and tick-global_attempts[0]>=60:
            global_attempts.popleft()
        while daily and tick-daily[0]>=86400:
            daily.popleft()
        if owner in slots or owner in recent or len(slots)>=2 or len(global_attempts)>=8 or len(daily)>=120:
            return error("market_lookup_busy",429)
        slots.add(owner)
        recent[owner]=tick
        global_attempts.append(tick)
        daily.append(tick)
        try:
            public_query=" ".join(x for x in (query,target) if x)
            search_query=public_query
            for pattern,name in (
                (r"реал(?:а)?(?: мадрид(?:а)?)?","Real Madrid"),(r"барселон[аыу]|барс[аыу]","Barcelona"),
                (r"арсенал[ау]?","Arsenal"),(r"ливерпул(?:ь|я|ю)","Liverpool"),
                (r"челси","Chelsea"),(r"манчестер юнайтед","Manchester United"),(r"манчестер сити","Manchester City"),
                (r"против","vs"),
            ):
                search_query=re.sub(r"(?<!\w)(?:"+pattern+r")(?!\w)",name,search_query,flags=re.I)
            result=await asyncio.wait_for(web_search.search(search_query,scope="market_discovery"),10)
            candidates=indexed_candidates(public_query,result.get("results") or [],limit=6)
            return json_response({"ok":True,"candidates":candidates,"target_date":target,"verified":False},200)
        except (SearchUnavailable,TimeoutError):
            return error("market_lookup_unavailable",503)
        finally:
            slots.discard(owner)

    app.router.add_post(MARKET_LOOKUP_PATH,handle)
