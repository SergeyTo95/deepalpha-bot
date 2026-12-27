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
