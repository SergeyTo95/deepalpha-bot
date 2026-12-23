"""CC0 carrier directory and conservative website matching.

A directory claim is never a booking offer. Return a direct site link only when
a unique exact directory identity has a matching domain in current public
search results. Unknown carriers still get a named search, without invented URLs.
"""
import json
from pathlib import Path
import re
import unicodedata
from functools import lru_cache
from urllib.parse import urlsplit
import ipaddress


def valid_airline(value):
    return isinstance(value,str) and 1<=len(value)<=80 and value==value.strip() and any(c.isalpha() for c in value) and all(unicodedata.category(c)[0] in {'L','M','N'} or c in " -'’.,()&" for c in value)


def _key(value):
    return ' '.join(''.join(c if c.isalnum() else ' ' for c in unicodedata.normalize('NFKC',str(value)).casefold()).split())


def _host(url):
    try:
        u=urlsplit(url)
        host=(u.hostname or '').lower().rstrip('.')
        if (u.scheme!='https' or not host.isascii() or u.username or u.password or u.port not in {None,443}
                or not re.fullmatch(r'[a-z0-9][a-z0-9.-]*\.[a-z]{2,}',host)
                or host.endswith(('.local','.internal','.localhost'))):return None
        try:ipaddress.ip_address(host);return None
        except ValueError:pass
        return host.removeprefix('www.')
    except (TypeError,ValueError,AttributeError):return None


@lru_cache(maxsize=1)
def directory():
    try:
        value=json.loads(Path(__file__).with_name('airline_directory.json').read_text(encoding='utf-8'))
        rows=value['airlines']
        return tuple(row for row in rows if isinstance(row,dict) and _host(row.get('website')))
    except (OSError,ValueError,KeyError,TypeError):return ()


def match_airline(name,rows=None):
    if not valid_airline(name):return None
    key=_key(name)
    # IATA codes are only treated as codes if the requester supplies a 2-character code.
    code=name.upper() if re.fullmatch(r'[A-Za-z0-9]{2}',name) else None
    hits=[r for r in (directory() if rows is None else rows)
          if key in {_key(n) for n in r.get('names',[])} or code and code in r.get('codes',[])]
    unique={r.get('qid'):r for r in hits if re.fullmatch(r'Q[1-9][0-9]*',str(r.get('qid',''))) and _host(r.get('website'))}
    return next(iter(unique.values())) if len(unique)==1 else None


def airline_site(name,results,rows=None):
    carrier=match_airline(name,rows)
    if carrier is None:return None
    website=carrier['website']
    domain=_host(website)
    for r in results:
        if not isinstance(r,dict):continue
        host=_host(r.get('url'))
        if host and (host==domain or host.endswith('.'+domain)):
            return {'website':website,'domain':domain,'source':'https://www.wikidata.org/wiki/'+carrier['qid'],'basis':'directory_and_search'}
    return None
