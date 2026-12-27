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

# Exact obstruction to the paired residue invariant proposed in the first
# growth session. These are abstract, not actual-orbit, transitions.
HISTORY_PROTOCOL = ('Для новой проверяемой гипотезы о потенциале выдай math-history JSON: '
    '{"id":"H1","kind":"potential","k":2,"correction":[0,1],"goal":"nonnegative"} '
    'или goal="nondecreasing". P_t=H_t+correction[(n_t mod 2^k)//2], '
    'k=1..6, ровно 2^(k-1) целочисленных поправок от −256 до 256. Проверяются '
    'все первые 4096 переходов из 1; опровержение конкретного условия точно, '
    'успех только конечный. Для предположения об исключённой паре остатков '
    'math-history {"id":"H2","kind":"pair_exclusion","k":8,"M":64,"r":1,"h":1}; '
    'k=2..12, M=2..128, r нечётно и 0<r<2^k, 0≤h<M. Проверяется конструктивное '
    'нарушение индуктивности через достижимый абстрактный класс с v≥k, если такой найден. '
    'Это не утверждение, что вся пара достижима реальной орбитой. До двух блоков.')

def history_trace(stop=None):
    n=1; H=0; low=0; reserve=0
    yield 0,n,H,low,reserve,None
    for t in range(1,LIMIT+1):
        if stop is not None and stop.is_set():return
        nxt,v=direct(n)
        if (9*n+1)!=(nxt<<v) or not nxt%2:raise ArithmeticError('bad transition')
        # Exact first-crossing test for C=0, only under H>=0:
        # H_next<0 iff the specific varying power of 2 divides 9n+1.
        next_H=H+3-v
        if H>=0 and (next_H<0)!=((9*n+1)%(1<<(H+4))==0):
            raise ArithmeticError('first crossing mismatch')
        low=min(low,next_H)
        reserve=max(0,reserve+3-v)
        if reserve!=next_H-low:raise ArithmeticError('reserve identity mismatch')
        n,H=nxt,next_H
        yield t,n,H,low,reserve,v

def pair_anchor(k,M,stop=None):
    """Find an actually reached *source pair* with v>=k."""
    prev=None
    for row in history_trace(stop):
        if row[-1] is not None and row[-1]>=k:
            t,n,H,_,_,_=prev
            return {'index':t,'source_r':n%(1<<k),'source_h':H%M,'actual_v':row[-1]}
        prev=row
    return None

def pair_witness(k,M,anchor,r,h):
    # v>=k and h'=h0+3-v mod M. Choose any such v.
    v=k+(anchor['source_h']+3-h-k)%M
    q=1<<k
    # y is odd with given residue r and 2^v*y == 1 mod9 but !=1 mod27.
    ymod=(pow(pow(2,v,27),-1,27)+9)%27
    y=r+q*(((ymod-r)*pow(q,-1,27))%27)
    m=((y<<v)-1)//9
    if m<=0 or m%2!=1 or m%3==0 or direct(m)!=(y,v):
        raise ArithmeticError('paired transition mismatch')
    if m%q!=anchor['source_r'] or y%q!=r or (anchor['source_h']+3-v)%M!=h:
        raise ArithmeticError('paired class mismatch')
    return {'m':str(m),'y':str(y),'v':v,'source_r':m%q,'source_h':anchor['source_h'],'target_r':r,'target_h':h}

def history_profile(stop=None):
    last=None; crossings=0; min_guard=None; guards=0
    for row in history_trace(stop):
        if last is not None and last[2]>=0:
            guards+=1
            margin=last[2]+3-row[-1]
            min_guard=margin if min_guard is None else min(min_guard,margin)
            crossings+=margin<0
        last=row
    if last is None or last[0]!=LIMIT:return {'status':'partial'}
    anchor=pair_anchor(8,64,stop)
    if anchor is None:return {'status':'partial','steps':last[0]}
    digest=hashlib.sha256();checked=0
    for r in range(1,256,2):
        for h in range(64):
            if stop is not None and stop.is_set():
                return {'status':'partial','steps':last[0],'pair_checked':checked}
            w=pair_witness(8,64,anchor,r,h)
            digest.update(f"{r},{h},{w['m']},{w['v']},{w['y']}\n".encode())
            checked+=1
    return {'status':'complete','steps':last[0],'guard_checks':guards,
            'first_crossings':crossings,'min_guard_margin':min_guard,
            'reserve_final':last[4],'min_H':last[3],
            'pair_k':8,'pair_M':64,'pair_anchor':anchor,'pair_checked':checked,
            'pair_domain':8192,'pair_sha256':digest.hexdigest(),
            'scope':'Exact finite orbit guard checks; full abstract inductive closure for this pair of moduli, not actual orbit reachability.'}

def audit_history(raw,stop=None):
    if not isinstance(raw,dict) or not isinstance(raw.get('id'),str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,15}',raw['id']):
        raise ValueError('bad history claim')
    if raw.get('kind')=='pair_exclusion':
        if set(raw)!={'id','kind','k','M','r','h'}:raise ValueError('bad pair')
        k,M,r,h=(raw[x] for x in ('k','M','r','h'))
        if (any(type(x) is not int for x in (k,M,r,h)) or not 2<=k<=12 or not 2<=M<=128
            or not 0<r<1<<k or r%2!=1 or not 0<=h<M):raise ValueError('bad pair')
        anchor=pair_anchor(k,M,stop)
        if anchor is None:return dict(raw)|{'status':'incomplete_history'}
        return dict(raw)|{'status':'abstract_exclusion_refuted','anchor':anchor,
            'witness':pair_witness(k,M,anchor,r,h)}
    if raw.get('kind')!='potential' or set(raw)!={'id','kind','k','correction','goal'}:
        raise ValueError('bad potential')
    k,c,goal=(raw[x] for x in ('k','correction','goal'))
    if type(k) is not int or not 1<=k<=6 or not isinstance(c,list) or len(c)!=1<<(k-1) or any(type(x) is not int or not -256<=x<=256 for x in c) or goal not in ('nonnegative','nondecreasing'):
        raise ValueError('bad potential')
    prev=None;count=0;minimum=None
    for t,n,H,_,_,v in history_trace(stop):
        r=n%(1<<k)
        P=H+c[r//2];minimum=P if minimum is None else min(minimum,P)
        if (goal=='nonnegative' and P<0) or (goal=='nondecreasing' and prev is not None and P<prev[1]):
            return dict(raw)|{'status':'counterexample','witness':{'t':t,'r':r,'H':H,'P':P,'previous_P':prev[1] if prev else None,'v':v}}
        prev=(t,P);count=t
    return dict(raw)|{'status':'finite_confirmed' if count==LIMIT else 'incomplete_history','checked':count,'minimum':minimum}

def audit_history_text(text,stop=None):
    blocks=re.findall(r'```math-history[ \t]*\n(.*?)```',text,re.S)
    results=[]
    for b in blocks[:2]:
        if stop is not None and stop.is_set():break
        try:results.append(audit_history(json.loads(b,object_pairs_hook=unique),stop))
        except (ValueError,TypeError,OverflowError,RecursionError):results.append({'status':'unsupported_history'})
    return {'claims':results,'omitted':len(blocks)-len(results),'coverage':'Exact bounded witnesses or abstract exclusion refutations. No unbounded growth proof.'}
