"""Bounded search contract; no network, storage or credentials."""
import ipaddress
import re
from datetime import datetime
from urllib.parse import urlsplit

MAX_BODY=4096
MAX_RESPONSE=32768

class SearchError(ValueError):
    def __init__(self,code,status=400):
        super().__init__(code)
        self.code,self.status=code,status


def normalize(data):
    if not isinstance(data,dict) or set(data)-{'query','limit'}:
        raise SearchError('invalid_request')
    query=data.get('query')
    limit=data.get('limit',3)
    if not isinstance(query,str) or any(ord(c)<32 and c not in '\t\n\r' for c in query):
        raise SearchError('invalid_query')
    query=' '.join(query.split())
    if not 1<=len(query)<=400 or len(query.split())>50:
        raise SearchError('invalid_query')
    try:
        if len(query.encode('utf-8'))>1600:
            raise SearchError('invalid_query')
    except UnicodeError:
        raise SearchError('invalid_query') from None
    if type(limit) is not int or not 1<=limit<=3:
        raise SearchError('invalid_limit')
    return {'query':query,'limit':limit}


def safe_url(value):
    if not isinstance(value,str) or len(value)>512 or any(c.isspace() or ord(c)<32 for c in value):
        return False
    try:
        p=urlsplit(value)
        host=(p.hostname or '').lower().rstrip('.')
        if (p.scheme not in ('https','http') or not host or p.username or p.password or
                p.port not in (None,80,443) or '%' in host or '\\' in value or
                host=='localhost' or host.endswith(('.local','.internal','.localhost'))):
            return False
        try:
            return ipaddress.ip_address(host).is_global
        except ValueError:
            return '.' in host and not re.fullmatch(r'[0-9.]+|0x[0-9a-f]+',host)
    except ValueError:
        return False


def validate_result(value,limit):
    if not isinstance(value,dict) or type(limit) is not int or not 1<=limit<=3:
        raise SearchError('invalid_search_response',502)
    rows=value.get('results')
    timestamp=value.get('retrieved_at')
    try:
        if not isinstance(timestamp,str) or len(timestamp)>40 or datetime.fromisoformat(timestamp).utcoffset() is None:
            raise ValueError()
    except ValueError:
        raise SearchError('invalid_search_response',502) from None
    if not isinstance(rows,list) or not 1<=len(rows)<=3:
        raise SearchError('invalid_search_response',502)
    results=[]
    seen=set()
    for row in rows:
        if not isinstance(row,dict):
            raise SearchError('invalid_search_response',502)
        title,url,snippet=(row.get(k) for k in ('title','url','snippet'))
        if not safe_url(url) or not isinstance(title,str) or not 1<=len(title.strip())<=160 or not isinstance(snippet,str) or not 1<=len(snippet.strip())<=500:
            raise SearchError('invalid_search_response',502)
        identity=urlsplit(url)._replace(fragment='').geturl().rstrip('/')
        if identity in seen:
            continue
        seen.add(identity)
        results.append({'title':title.strip(),'url':url,'snippet':snippet.strip()})
    return {'results':results[:limit],'retrieved_at':timestamp,'content_untrusted':True}
