"""Exact finite 9n+1 path checker; model input is strictly bounded data."""
import json
import re

MAX_STEPS=128
MAX_V=256
MAX_SUM=4096
KINDS={'path','inverse_bound_counterexample','orbit_repeat'}

def number(s):
    if type(s) is int:
        if not 1<=s<=10**120:raise ValueError('invalid number')
        n=s
    elif isinstance(s,str) and re.fullmatch(r'[1-9][0-9]{0,119}',s):
        n=int(s)
    else:raise ValueError('invalid number')
    if not n%2:raise ValueError('endpoints must be odd positive integers')
    return n

def unique(pairs):
    out={}
    for k,v in pairs:
        if k in out:raise ValueError('duplicate key')
        out[k]=v
    return out

def direct(n):
    q=9*n+1;v=0
    while q%2==0:q//=2;v+=1
    return q,v

def audit(raw,stop=None):
    if not isinstance(raw,dict) or set(raw) not in ({'id','kind','start','end','valuations'},{'id','kind','start','end','valuations','nodes'}):
        raise ValueError('invalid chain')
    label,kind,word=raw['id'],raw['kind'],raw['valuations']
    if not isinstance(label,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,15}',label) or not isinstance(kind,str) or kind not in KINDS or not isinstance(word,list) or not 1<=len(word)<=MAX_STEPS or any(type(v) is not int or not 1<=v<=MAX_V for v in word) or sum(word)>MAX_SUM:
        raise ValueError('invalid chain')
    start,end=number(raw['start']),number(raw['end'])
    nodes=raw.get('nodes')
    if nodes is not None:
        if not isinstance(nodes,list) or len(nodes)!=len(word)+1:raise ValueError('invalid nodes')
        nodes=list(map(number,nodes))
        if nodes[0]!=start or nodes[-1]!=end:raise ValueError('endpoint mismatch')
    # Independent exact closed expression. No float logarithms or model code.
    W=C=0
    for v in word:
        C=9*C+(1<<W);W+=v
    left=9**len(word)*start
    right=end<<W
    equation=left+C==right
    out={'id':label,'kind':kind,'start':str(start),'end':str(end),'valuations':word,
         'length':len(word),'total_valuation':W,'word_equation':equation}
    n=start;trace=[str(n)];seen={n:0};repeat=None
    for i,v in enumerate(word):
        if stop is not None and stop.is_set():return {**out,'status':'cancelled'}
        nxt,actual=direct(n)
        if actual!=v or nodes is not None and nxt!=nodes[i+1]:
            # Explicitly distinguish false valuation, false intermediate node,
            # and an unsupported general claim.
            return {**out,'status':'invalid_path','first_mismatch':{'step':i+1,'n':str(n),
                'expected_v':v,'actual_v':actual,'expected_next':str(nodes[i+1]) if nodes is not None else None,
                'actual_next':str(nxt)}}
        n=nxt;trace.append(str(n))
        if n in seen and repeat is None:repeat={'first':seen[n],'second':i+1,'value':str(n)}
        seen.setdefault(n,i+1)
    if n!=end:return {**out,'status':'invalid_path','first_mismatch':{'step':len(word),'expected_end':str(end),'actual_end':str(n)}}
    if not equation or not left<right:raise ArithmeticError('word identity mismatch')
    out.update(trace=trace,strict_bound=True)
    if kind=='inverse_bound_counterexample':
        return {**out,'status':'not_counterexample','reason':'Valid path satisfies 9^d*start < 2^W*end.'}
    if kind=='orbit_repeat':
        if start!=1 or repeat is None:return {**out,'status':'not_counterexample','reason':'A repeat in the orbit from 1 is not witnessed.'}
        return {**out,'status':'orbit_repeat_verified','repeat':repeat}
    return {**out,'status':'path_verified'}

def audit_text(text,stop=None):
    blocks=re.findall(r'```math-chain\s*\n(.*?)```',text,re.S)
    out=[]
    for block in blocks[:3]:
        if stop is not None and stop.is_set():break
        try:
            if len(block)>14000:raise ValueError('too large')
            out.append(audit(json.loads(block,object_pairs_hook=unique),stop))
        except (ValueError,TypeError,RecursionError):out.append({'status':'unsupported_chain'})
    return {'claims':out,'omitted':max(0,len(blocks)-len(out)),
            'coverage':'Only these exact finite claims are checked. Any other purported numerical refutation is unverified.'}

def regression(stop=None):
    # Exact real failure from the user's last research report.
    bad=audit({'id':'false_31_7_1','kind':'inverse_bound_counterexample','start':'31','end':'1','nodes':['31','7','1'],'valuations':[4,6]},stop)
    good=audit({'id':'valid_199_7_1','kind':'inverse_bound_counterexample','start':'199','end':'1','nodes':['199','7','1'],'valuations':[8,6]},stop)
    return {'status':'complete' if bad['status']=='invalid_path' and good['status']=='not_counterexample' else 'partial','invalid_example':bad,'valid_example':good}

PROTOCOL=(
    'Каждый числовой контрпример к рекурсии и каждый заявленный конкретный путь обязательно передай в отдельном блоке ```math-chain: '
    '{"id":"C1","kind":"inverse_bound_counterexample","start":"31","end":"1","nodes":["31","7","1"],"valuations":[4,6]}. '
    'Это специально неверный пример: T(31)=35, поэтому его нельзя использовать. Порядок всегда ПРЯМОЙ от start к end; nodes необязательны, valuations обязательны. '
    'kind=path проверяет путь, inverse_bound_counterexample проверяет именно опровержение 9^d*start<2^W*end, orbit_repeat проверяет повтор только из 1. '
    'До 3 блоков; не более 128 шагов, значения до 120 цифр, показатели 1..256, сумма до 4096. Все переходы и формула слова проверяются независимо. '
    'Любой числовой контрпример без конкретного проверенного свидетельства НЕ подтверждён и не может быть основанием отменять корректную лемму. '
    'invalid_path означает, что контрпример сам неверен; not_counterexample означает, что заявленный путь не опровергает утверждение. '
    'Не выдавай path_verified за доказательство общего утверждения. Если не можешь представить числовое свидетельство, пометь аргумент как непроверенный. '
    'Список показателей v_i пишется в прямом порядке. Используй доказанную общую формулу и неравенство, если статус подтверждён; не повторяй расширение конечного перебора.'
)

def word_terms(word):
    W=C=0
    for v in word:
        C=9*C+(1<<W);W+=v
    return W,C

def audit_pair(raw,stop=None):
    """Two-word exact arithmetic criterion for a reachable cycle from 1.
    Equality suffices only with positive exponents and nonempty cycle.
    We independently replay the concrete orbit before reporting any repeat.
    """
    if not isinstance(raw,dict) or set(raw)!={'id','prefix','cycle'}:
        raise ValueError('invalid word pair')
    label,prefix,cycle=raw['id'],raw['prefix'],raw['cycle']
    if not isinstance(label,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,15}',label) or not isinstance(prefix,list) or not isinstance(cycle,list) or not cycle or len(prefix)+len(cycle)>MAX_STEPS:
        raise ValueError('invalid word pair')
    word=prefix+cycle
    if any(type(v) is not int or not 1<=v<=MAX_V for v in word) or sum(word)>MAX_SUM:
        raise ValueError('invalid word pair')
    if stop is not None and stop.is_set():return {'id':label,'status':'cancelled'}
    U,A=word_terms(prefix);W,B=word_terms(cycle)
    D=(1<<W)-9**len(cycle);N=9**len(prefix)+A
    left=D*N;right=B<<U
    # B>0 and N>0, so equality would force D>0. The exact integer
    # pair identity is (2^W-9^k)*(9^p+C_u) = 2^U*C_w.
    out={'id':label,'prefix':prefix,'cycle':cycle,'prefix_sum':U,'cycle_sum':W,
         'denominator':str(D),'difference':str(left-right),'pair_equation':left==right}
    if left!=right:return {**out,'status':'pair_rejected'}
    if D<=0 or N%(1<<U) or B%D:raise ArithmeticError('pair identity cancellation mismatch')
    a=N>>U
    if a<=0 or a%2!=1 or a!=B//D:raise ArithmeticError('pair identity endpoint mismatch')
    # Independent positive control of both words through the original map.
    # This cannot rely on the proposed equations alone.
    n=1;seen={1:0};first_repeat=None
    for idx,v in enumerate(word,1):
        if stop is not None and stop.is_set():return {**out,'status':'cancelled'}
        n2,actual=direct(n)
        if actual!=v:raise ArithmeticError('pair replay mismatch')
        n=n2
        if idx==len(prefix) and n!=a:raise ArithmeticError('prefix replay mismatch')
        if n in seen and first_repeat is None:first_repeat={'first':seen[n],'second':idx,'value':str(n)}
        seen.setdefault(n,idx)
    if n!=a or first_repeat is None:raise ArithmeticError('cycle replay mismatch')
    return {**out,'status':'orbit_repeat_verified','repeat':first_repeat,'cycle_entry':str(a)}

def audit_pairs(text,stop=None):
    blocks=re.findall(r'```math-cycle-pair\s*\n(.*?)```',text,re.S)
    results=[]
    for b in blocks[:2]:
        if stop is not None and stop.is_set():break
        try:
            if len(b)>4000:raise ValueError('too large')
            results.append(audit_pair(json.loads(b,object_pairs_hook=unique),stop))
        except (ValueError,TypeError,RecursionError):results.append({'status':'unsupported_pair'})
    return {'claims':results,'omitted':max(0,len(blocks)-len(results))}

PAIR_PROTOCOL=(
    'Новая алгебраическая формулировка цели: для слова префикса u длины p из 1 и непустого слова цикла w длины k, '
    'положительные показатели, U=sum u, W=sum w, коррекции A=C(u), B=C(w), D=2^W−9^k. '
    'Повтор равносилен существованию пары слов, для которой D*(9^p+A)=2^U*B. '
    'Действительно, D и B нечётны, B>0; равенство вынуждает D>0, D делит B и 2^U делит (9^p+A) (взаимная простота с 2). '
    'Общая точка a=(9^p+A)/2^U=B/D положительна и нечётна; достаточность конечного слова следует из отдельно проверяемой обратной импликации. '
    'Это эквивалентная арифметическая задача, не решение. Для конкретной пары используй блок ```math-cycle-pair '
    '{"id":"P1","prefix":[1,1],"cycle":[2,1]}; префикс может быть пустым, цикл нет, суммарно до 128 шагов. '
    'Проверяется точное равенство, а при совпадении независимо воспроизводится орбита из 1. '
    'Разработай НОВЫЙ критерий невозможности такого равенства, например ограничение простых делителей C(w), D или сравнение структур префикса и цикла. '
    'Не переписывай известные леммы и конечные границы. Достаточный критерий конечного пути не исключает бесконечный набор пар. '
    'Если первая идея исчерпана, смени направление на независимый арифметический подход. Не выдавай эвристику или отсутствие конкретного решения за доказательство.'
)
