"""Bounded read-only discovery of headlines via the public GDELT DOC API.

Metadata and leads are not evidence of the reported facts. No article fetching,
storage, automatic retries, user identifiers, or model-facing headlines.
See https://gdeltproject.org/about.html for data attribution.
"""
import asyncio
from datetime import datetime, timezone
import json
import re
from time import monotonic
from urllib.parse import urlencode, urlsplit

import aiohttp

ENDPOINT = "https://api.gdeltproject.org/api/v2/doc/doc"
MAX_BYTES = 96 * 1024
STOP = frozenset("will would could should does what about happen today tomorrow when that with and for forecast prediction before after the прогноз будет может какой какая какие сегодня завтра когда что если есть про для или".split())


def news_query(question):
    if not isinstance(question, str) or not 8<=len(question)<=280 or re.search(
        r"@|https?://|(?:\d[\s()+.-]*){7,}|(?:\b(?:my|our)\s+(?:password|account|email|address|calendar|doctor)\b)|(?:\b(?:мой|моя|моё|наш|наша|личный)\s+(?:пароль|аккаунт|почта|адрес|календарь|врач))",
        question, re.I,
    ):
        return None
    words = dict.fromkeys(re.findall(r"[^\W_]+", question.casefold()))
    terms = [w for w in words if len(w)>=3 and (not w.isdigit() or re.fullmatch(r"20\d{2}", w))
             and w not in STOP and len(w)<=36][:6]
    return " ".join(terms) if len(terms)>=2 else None



def discovery_link(question):
    query = news_query(question)
    if not query:
        return ""
    return ENDPOINT+"?"+urlencode({"query":query,"mode":"artlist","format":"html","timespan":"7d","maxrecords":"10"})


def news_leads(payload, excluded, cutoff):
    from desktop.web_search import public_url
    if not isinstance(payload,dict) or not isinstance(payload.get("articles"),list):
        return []
    urls=set(excluded)
    hosts=set()
    headlines=set()
    result=[]
    for row in payload["articles"][:10]:
        if not isinstance(row,dict):
            continue
        url=public_url(row.get("url"))
        raw_title=row.get("title")
        if not url or not isinstance(raw_title,str):
            continue
        host=(urlsplit(url).hostname or "").lower().removeprefix("www.")
        title=" ".join(raw_title.split())[:150].strip()
        key=" ".join(re.findall(r"[^\W_]+",title.casefold()))
        if (len(title)<12 or url in urls or host in hosts or key in headlines
            or host=="polymarket.com" or host.endswith(".polymarket.com")):
            continue
        raw=row.get("seendate")
        try:
            seen=datetime.strptime(raw,"%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        except (ValueError,TypeError):
            continue
        if seen>cutoff:
            continue
        urls.add(url)
        hosts.add(host)
        headlines.add(key)
        result.append({"url":url,"title":title,"seen_date":seen.date().isoformat()})
        if len(result)==4:
            break
    return result


class GdeltLeads:
    def __init__(self, *, clock=monotonic, session_factory=aiohttp.ClientSession):
        self.clock=clock
        self.session_factory=session_factory
        self.next_at=0
        self.busy=False

    async def discover(self, question, excluded, cutoff):
        query=news_query(question)
        tick=self.clock()
        if not query or self.busy or tick<self.next_at:
            return []
        self.next_at=tick+30
        self.busy=True
        try:
            params={"query":query,"mode":"artlist","format":"json","timespan":"7d","maxrecords":"10"}
            async with self.session_factory(timeout=aiohttp.ClientTimeout(total=4),
                headers={"Accept":"application/json","User-Agent":"Velia-DeepAlpha/1.0"}) as session:
                async with session.get(ENDPOINT,params=params,allow_redirects=False) as response:
                    if response.status in (429,503):
                        self.next_at=max(self.next_at,self.clock()+180)
                    if response.status!=200 or response.content_type!="application/json":
                        return []
                    raw=bytearray()
                    async for chunk in response.content.iter_chunked(4096):
                        if len(raw)+len(chunk)>MAX_BYTES:
                            return []
                        raw.extend(chunk)
                    return news_leads(json.loads(raw),excluded,cutoff)
        except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,TypeError,UnicodeError):
            return []
        finally:
            self.busy=False
