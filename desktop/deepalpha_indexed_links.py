"""Local selection of search-indexed links; no Polymarket calls or content ingest."""
from datetime import date
import re
import unicodedata
from urllib.parse import parse_qs,urlsplit

_SLUG=re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
_LOCALES={"en","ru","es","fr","de","it","pt","pl","tr","ja","ko","zh","uk","hi","id","th","vi","nl","ar"}
_WORDS=re.compile(r"[^\W_]+",re.UNICODE)
_STOP=set("will is at in to by of for and on the or be this that a an market markets contract contracts event outcome polymarket prediction predict forecast price what when how who win wins yes no does do can would either week month day today tomorrow find show link links versus vs football club fc football match soccer футбол футбольный против команды команда будет быть в во за на от по до или ли за и то что какой где когда как кто найти найди покажи рынок рынки полимаркет событие прогноз исход победа победит сегодня завтра вопрос ссылка ссылки".split())
_ALIAS={
 "federal reserve":"fed", "федеральная резервная система":"fed","фрс":"fed",
 "bitcoin":"btc", "биткоин":"btc","биткойн":"btc","эфириум":"eth","ethereum":"eth","ether":"eth",
 "donald trump":"trump","дональд трамп":"trump","трамп":"trump",
 "real madrid":"realmadrid","реал мадрид":"realmadrid","реал":"realmadrid","реала":"realmadrid","rma":"realmadrid",
 "barcelona":"barcelona","барселона":"barcelona","барсы":"barcelona","барса":"barcelona","барселоны":"barcelona",
 "ars":"arsenal","арсенал":"arsenal","арсенала":"arsenal",
 "liv":"liverpool","ливерпуль":"liverpool","ливерпуля":"liverpool",
 "mun":"manunited","manchester united":"manunited","манчестер юнайтед":"manunited",
 "mci":"mancity","manchester city":"mancity","манчестер сити":"mancity",
 "che":"chelsea","челси":"chelsea", "премьер лига":"epl","апл":"epl",
 "champions league":"championsleague","лига чемпионов":"championsleague",
 "world cup":"worldcup","чемпионат мира":"worldcup",
 "interest rate":"rates","interest rates":"rates","ключевая ставка":"rates","процентная ставка":"rates",
 "rate cut":"ratecut","rate cuts":"ratecut","снижение ставки":"ratecut",
 "elections":"election","выборы":"election","выборах":"election",
}
_STRONG={"btc","eth","fed","trump","realmadrid","barcelona","championsleague","worldcup"}
_GENERIC={"election","rates","ratecut","crypto","football","match","sports","politics","президент","ставки","матч","спорт"}
_MONTHS={}
for _i,_names in enumerate(("jan january январь января", "feb february февраль февраля", "mar march март марта", "apr april апрель апреля","may май мая","jun june июнь июня","jul july июль июля","aug august август августа","sep sept september сентябрь сентября","oct october октябрь октября","nov november ноябрь ноября","dec december декабрь декабря"),1):
    _MONTHS.update(dict.fromkeys(_names.split(),_i))
_MONTH_RE="|".join(sorted(_MONTHS,key=len,reverse=True))
_DATES=(
  (re.compile(r"(?<!\d)(20\d{2})[-/. ](0?[1-9]|1[0-2])[-/. ](0?[1-9]|[12]\d|3[01])(?!\d)"),("year","month","day")),
  (re.compile(rf"\b({_MONTH_RE})[ .,-]+(\d{{1,2}})(?:st|nd|rd|th)?[ .,-]+(20\d{{2}})\b"),("month","day","year")),
  (re.compile(rf"\b(\d{{1,2}})[ .,-]+({_MONTH_RE})[ .,-]+(20\d{{2}})\b"),("day","month","year")),
)
_ALIAS_RE=re.compile(r"(?<!\w)(?:"+"|".join(map(re.escape,sorted(_ALIAS,key=len,reverse=True)))+r")(?!\w)")

def canonical_polymarket_link(value):
    if not isinstance(value,str) or not 1<=len(value)<=720 or any(c.isspace() or ord(c)<32 for c in value):
        return None
    try:
        url=urlsplit(value)
    except ValueError:
        return None
    if url.scheme!="https" or url.netloc.lower() not in {"polymarket.com","www.polymarket.com"}:
        return None
    parts=url.path.removeprefix("/").removesuffix("/").split("/")
    if len(parts)>1 and parts[0] in _LOCALES:
        parts=parts[1:]
    if (len(parts) not in (2,3) or parts[0] not in {"event","market"}
        or (parts[0]=="market" and len(parts)!=2)
        or any(not 1<=len(p)<=200 or not _SLUG.fullmatch(p) for p in parts[1:])):
        return None
    try:
        params=parse_qs(url.query,keep_blank_values=True,max_num_fields=32)
    except ValueError:
        return None
    target=params.get("marketSlug")
    if target and (len(target)!=1 or not 1<=len(target[0])<=200 or not _SLUG.fullmatch(target[0])
        or (len(parts)==3 or parts[0]=="market") and parts[-1]!=target[0]):
        return None
    kind=("market" if parts[0]=="market" else "outcome" if len(parts)==3 or target else "event")
    market=target[0] if target else parts[-1] if kind!="event" else None
    query="?marketSlug="+market if target and len(parts)==2 and parts[0]=="event" else ""
    return {"url":"https://polymarket.com/"+"/".join(parts)+query,"label":(market or parts[-1]).replace("-"," "),
            "kind":kind,"event_slug":parts[1] if parts[0]=="event" else None,"market_slug":market}

def _normalized(value):
    value=unicodedata.normalize("NFKC",value).casefold()
    dates=set()
    for pattern,keys in _DATES:
        def subst(match):
            parts=dict(zip(keys,match.groups()))
            try:
                month=(_MONTHS[parts["month"]] if parts["month"] in _MONTHS else int(parts["month"]))
                stamp=date(int(parts["year"]),month,int(parts["day"]))
            except (TypeError,ValueError):
                return " datemismatch "
            dates.add(stamp.isoformat())
            return " "+str(stamp.year)+" month"+str(stamp.month)+" "
        value=pattern.sub(subst,value)
    def month_subst(match):
        return " month"+str(_MONTHS[match[1]])+" "+match[2]+" "
    value=re.sub(rf"\b({_MONTH_RE})[ .,-]+(20\d{{2}})\b",month_subst,value)
    value=" ".join(_WORDS.findall(value))
    value=_ALIAS_RE.sub(lambda match:_ALIAS[match[0]],value)
    terms=set(value.split())-_STOP
    return value,terms,dates

def indexed_candidates(query, rows, *, limit=6):
    """Rank by slug evidence only. Ambiguities are returned as candidates, not selected."""
    if not isinstance(query,str) or not 1<=len(query.strip())<=480 or not isinstance(rows,(list,tuple)):
        return []
    if type(limit) is not int or limit<=0:
        return []
    query=query.strip()
    direct=canonical_polymarket_link(query)
    if not direct and ("://" in query or "\\" in query):
        return []
    phrase,terms,wanted_dates=_normalized(query)
    if not direct and (not terms or "datemismatch" in terms):
        return []
    topics={t for t in terms if not t.isdecimal()}
    month_tokens={t for t in topics if re.fullmatch(r"month(?:[1-9]|1[0-2])",t)}
    if not direct and not (topics&_STRONG or (len(topics)>=2 and topics-_GENERIC)):
        return []
    quantities={t for t in terms if t.isdecimal() and not re.fullmatch(r"20\d{2}",t)}
    ranked={}
    for row in rows[:16]:
        if not isinstance(row,dict):
            continue
        candidate=canonical_polymarket_link(row.get("url"))
        if not candidate:
            continue
        url=candidate["url"]
        if direct:
            if url==direct["url"]:
                return [candidate]
            continue
        event=candidate["event_slug"] or ""
        child=candidate["market_slug"] or ""
        _, own_terms, date_keys=_normalized(" ".join((event,child)))
        if re.search(r"^(?:lal|ucl|es1)-[a-z0-9-]*\bbar\b",event or child):
            own_terms.add("barcelona")
        if "datemismatch" in own_terms or (wanted_dates and not wanted_dates<=date_keys):
            continue
        years={t for t in terms if re.fullmatch(r"20\d{2}",t)}
        if (years and not years<=own_terms) or (month_tokens and not month_tokens<=own_terms) or not quantities<=own_terms:
            continue
        matched=topics&own_terms
        if (not matched or not matched-_GENERIC or
            (len(topics)>1 and (len(matched)<2 or len(matched)*3<len(topics)*2))):
            continue
        child_terms=_normalized(child)[1] if child else set()
        child_bonus=len(matched&child_terms)
        # Strong child evidence outranks the parent; different precise candidates
        # with similar labels are not collapsed or auto-selected.
        score=(len(matched), child_bonus, len(wanted_dates&date_keys), -len(own_terms-topics))
        identity=(candidate["kind"],candidate["event_slug"],candidate["market_slug"])
        prior=ranked.get(identity)
        if not prior or (len(url),url)<(len(prior[1]["url"]),prior[1]["url"]):
            ranked[identity]=(score,candidate)
    order=sorted(ranked.values(),key=lambda x:(tuple(-v for v in x[0]),x[1]["url"]))
    return [row for _,row in order[:min(limit,6)]]
