"""Exact growth diagnostics for the accelerated 9n+1 orbit.
Finite verification is deliberately distinct from an unbounded proof.
"""
import hashlib
import json
import re

from desktop.math_chains import direct, unique

LIMIT = 4096
WINDOWS = (8, 16, 32, 64, 128)
PROTOCOL = ('Для проверяемой оценки V_t ≤ a*t+C (scope=prefix), '
            'или V_(s+t)-V_s ≤ a*t+C для всех скользящих блоков длины t (scope=window), '
            'или для всех положительных нечётных начальных чисел, не кратных 3 (scope=all), '
            'выдай блок math-growth JSON {"id":"G1","scope":"prefix","a":3,"C":0,"length":4096}. '
            'a=1..16, C=0..256, length=1..4096. prefix проверяет ВСЕ индексы до length из 1; '
            'window проверяет ВСЕ блоки указанной длины внутри первых 4096 шагов; '
            'all проверяет универсальную оценку для указанной длины (до 128) конструктивным контрпримером. '
            'Не более двух блоков на ответ; конечное подтверждение не является доказательством.')

def prefix_trace(length=LIMIT, stop=None):
    if type(length) is not int or not 1 <= length <= LIMIT:
        raise ValueError('bad length')
    n=1
    sums=[0]
    for _ in range(length):
        if stop is not None and stop.is_set():break
        q=9*n+1
        v=(q & -q).bit_length()-1
        nxt=q>>v
        if direct(n)!=(nxt,v):raise ArithmeticError('independent orbit mismatch')
        sums.append(sums[-1]+v)
        n=nxt
    return sums

def growth_profile(stop=None):
    sums=prefix_trace(stop=stop)
    length=len(sums)-1
    if not length:return {'status':'partial','steps':0}
    v=[b-a for a,b in zip(sums,sums[1:])]
    h=[3*t-s for t,s in enumerate(sums)]
    peak=0;drawdown=0
    for x in h:
        peak=max(peak,x);drawdown=max(drawdown,peak-x)
    rows=[]
    for w in WINDOWS:
        if w>length:continue
        total=[sums[i+w]-sums[i] for i in range(length-w+1)]
        worst=max(total)
        rows.append({'length':w,'max_sum':worst,'max_at':total.index(worst),
                     'min_sum':min(total),'above_3t':sum(x>3*w for x in total)})
    digest=hashlib.sha256(','.join(map(str,v)).encode()).hexdigest()
    return {'status':'complete' if length==LIMIT else 'partial','steps':length,
            'total_v':sums[-1],'max_v':max(v),'max_v_at':v.index(max(v)),
            'min_H':min(h),'final_H':h[-1],'max_drawdown_H':drawdown,
            'prefix_C_needed':max(0,-min(h)),'windows':rows,'trace_sha256':digest,
            'scope':'Exact finite prefix only. H_t=3t−V_t. No eventual bound or divergence established.'}

def arbitrary_word(word):
    """Construct an admissible positive odd start for any finite positive word.
    9^d is a unit mod 2^(W+1). Pick odd endpoint by congruence,
    add multiples of 2^(W+1) to avoid multiples of 3, then replay.
    """
    W=C=0
    for v in word:
        C=9*C+(1<<W);W+=v
    mod=1<<(W+1)
    start=(((1<<W)-C)*pow(pow(9,len(word),mod),-1,mod))%mod
    if start==0:start+=mod
    if start%3==0:start+=mod
    n=start
    for v in word:
        n,g=direct(n)
        if v!=g:raise ArithmeticError('word witness mismatch')
    if start%2!=1 or start%3==0 or n<=0 or n%2!=1 or (n<<W)!=9**len(word)*start+C:
        raise ArithmeticError('word equation mismatch')
    return start,n

def audit_growth(raw,sums=None):
    if not isinstance(raw,dict) or set(raw)!={'id','scope','a','C','length'}:raise ValueError('bad claim')
    label,scope,a,C,length=(raw[k] for k in ('id','scope','a','C','length'))
    if (not isinstance(label,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,15}',label)
        or scope not in ('prefix','window','all') or type(a) is not int or not 1<=a<=16
        or type(C) is not int or not 0<=C<=256 or type(length) is not int or not 1<=length<=LIMIT):
        raise ValueError('bad claim')
    out=dict(raw)
    if scope=='all':
        # One arbitrarily large first exponent suffices. Use the remaining
        # length-1 exponents equal to a so the total violates by one.
        word=[a+C+1]+[a]*(length-1)
        # Bounded witness size: for long blocks a shorter witness is not
        # enough. Only construct up to 128 transitions; no false verdict.
        if length>128:return out|{'status':'unsupported_growth','scope_note':'constructive witness limit 128'}
        start,end=arbitrary_word(word)
        return out|{'status':'counterexample','witness':{'start':str(start),'end':str(end),
                     'first_v':word[0],'remaining_v':a,'length':length,'total_v':sum(word),'bound':a*length+C},
                    'scope_note':'Universal bound refuted; start is not necessarily reachable from 1.'}
    if sums is None:sums=prefix_trace()
    if len(sums)<=length:return out|{'status':'incomplete_growth'}
    if scope=='prefix':
        for t in range(1,length+1):
            if sums[t]>a*t+C:
                return out|{'status':'counterexample','witness':{'s':0,'t':t,'total_v':sums[t],'bound':a*t+C}}
        return out|{'status':'finite_confirmed','checked':length,'scope_note':'All tested prefixes only; not a proof.'}
    for s in range(len(sums)-length):
        total=sums[s+length]-sums[s]
        if total>a*length+C:
            return out|{'status':'counterexample','witness':{'s':s,'t':length,'total_v':total,'bound':a*length+C}}
    if len(sums)!=LIMIT+1:return out|{'status':'incomplete_growth'}
    return out|{'status':'finite_confirmed','checked':len(sums)-length,'scope_note':'All tested windows only; not a proof.'}

def audit_growth_text(text,stop=None):
    blocks=re.findall(r'```math-growth[ \t]*\n(.*?)```',text,re.S)
    claims=[]
    sums=None
    for block in blocks[:2]:
        if stop is not None and stop.is_set():break
        try:
            raw=json.loads(block,object_pairs_hook=unique)
            if isinstance(raw,dict) and raw.get('scope') in ('prefix','window') and sums is None:
                sums=prefix_trace(stop=stop)
            claims.append(audit_growth(raw,sums))
        except (ValueError,TypeError,OverflowError,RecursionError):claims.append({'status':'unsupported_growth'})
    return {'claims':claims,'omitted':len(blocks)-len(claims),'coverage':'Exact counterexamples or finite checks; never proof of an unbounded bound.'}
