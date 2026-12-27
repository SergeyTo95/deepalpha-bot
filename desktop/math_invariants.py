"""Exact, bounded synthesis of inductive residue invariants for 9n+1.

Domain D = positive odd integers prime to 3. An abstract edge r->s
means at least one n in D with n%M=r and T(n)%M=s, not a true orbit path.
Every edge has an integer witness and the enumerations are exhaustive
for the supported moduli, including unbounded valuations.
"""
import hashlib
import json
import re
from collections import deque

MODULI=(3,4,5,7,8,9,11,13,15,16,17,19,21,25,27,31,32,45,64,81,128,243,256)
SCOPE='Exact inductive invariants on residue classes in D, not the exact reachable set of n from 1 or a proof of divergence.'

def forward(n):
    x=9*n+1;v=0
    while x%2==0:x//=2;v+=1
    return x,v

def graph(modulus,stop=None):
    if type(modulus) is not int or modulus not in MODULI:
        raise ValueError('unsupported modulus')
    M=modulus;odd=M%2==1
    nodes=[r for r in range(M) if (odd or r%2) and (M%3 or r%3)]
    result={r:{} for r in nodes}
    if odd:
        order=1;x=2%M
        while x!=1:
            x=2*x%M;order+=1
            if order>M:raise ArithmeticError('invalid order')
        inverse2=[pow(pow(2,v,M),-1,M) for v in range(1,order+1)]
    else:
        k=M.bit_length()-1
    def add(r,s,n,stride,v):
        if n<=0:n+=stride
        if n%3==0:
            if stride%3==0:raise ArithmeticError('invalid domain')
            n+=stride
        y,actual=forward(n)
        if n%2!=1 or n%3==0 or n%M!=r or y%M!=s or actual!=v or s not in result:
            raise ArithmeticError('invalid edge witness')
        result[r].setdefault(s,(n,y,v))
    for r in nodes:
        if stop is not None and stop.is_set():return None
        if odd:
            # Any positive valuation v can occur at this residue by CRT.
            # Its effect on the target residue depends only on v mod order.
            for v,inv2 in enumerate(inverse2,1):
                s=(9*r+1)*inv2%M
                L=1<<(v+1)
                a=((1<<v)-1)*pow(9,-1,L)%L
                n=r+M*((a-r)*pow(M,-1,L)%L)
                add(r,s,n,M*L,v)
        else:
            q=9*r+1
            if q%M:
                v=(q&-q).bit_length()-1
                # All lifts r+M*j have this v. j mod 2^v generates
                # every possible target residue; 3-coprime lift exists.
                for j in range(1<<v):
                    n=r+M*j
                    add(r,(q//(1<<v)+9*(M>>v)*j)%M,n,M<<v,v)
            else:
                # v >= k allows every odd target residue, already
                # witnessed with v=k by solving modulo 2^(2k).
                L=M*M;inv9=pow(9,-1,L)
                for s in nodes:
                    n=(M*s-1)*inv9%L
                    add(r,s,n,L,k)
    return result

def witness(r,s,edge):
    n,y,v=edge
    return {'r':r,'s':s,'n':str(n),'next':str(y),'v':v}

def search(stop=None,moduli=MODULI):
    if not isinstance(moduli,(list,tuple)) or len(moduli)>len(MODULI) or any(type(m) is not int or m not in MODULI for m in moduli) or len(set(moduli))!=len(moduli):
        raise ValueError('unsupported moduli')
    rows=[];digest=hashlib.sha256()
    for M in moduli:
        g=graph(M,stop)
        if g is None:break
        reached={1};q=deque([1]);parent={}
        while q:
            r=q.popleft()
            for s,e in g[r].items():
                if s not in reached:
                    reached.add(s);parent[s]=(r,e);q.append(s)
        # Independent closure certificate. Every residue in the least invariant
        # must be included by induction along the witnessed abstract paths.
        if not all(set(g[r]).issubset(reached) for r in reached):
            raise ArithmeticError('closure mismatch')
        for r,edges in sorted(g.items()):
            for s,e in sorted(edges.items()):
                digest.update(f'{M}:{r}:{s}:{e[0]}:{e[1]}:{e[2]}\n'.encode())
        path=[]
        target=max(reached)
        while target!=1:
            r,e=parent[target];path.append(witness(r,target,e));target=r
        # Every omission from the least closure is incompatible with
        # inductiveness + initial condition, even when omitting multiple classes.
        rows.append({'modulus':M,'domain_classes':len(g),'closure':sorted(reached),
                     'edges':sum(len(edges) for edges in g.values()),
                     'strict_invariant':len(reached)<len(g),
                     'example_abstract_path':list(reversed(path)),
                     'rejected_single_omissions':len(reached)-1})
    return {'status':'complete' if len(rows)==len(moduli) else 'partial','rows':rows,
            'moduli_checked':len(rows),'edges_checked':sum(r['edges'] for r in rows),
            'rejected_single_omissions':sum(r['rejected_single_omissions'] for r in rows),
            'strict_invariants':sum(r['strict_invariant'] for r in rows),'sha256':digest.hexdigest(),'scope':SCOPE}

def audit(raw,stop=None):
    if not isinstance(raw,dict) or set(raw)!={'id','modulus','allowed'}:
        raise ValueError('invalid invariant')
    label,M,A=raw['id'],raw['modulus'],raw['allowed']
    if not isinstance(label,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,15}',label) or type(M) is not int or M not in MODULI or not isinstance(A,list) or len(A)>M or any(type(x) is not int or not 0<=x<M for x in A) or len(set(A))!=len(A):
        raise ValueError('invalid invariant')
    g=graph(M,stop);out={'id':label,'modulus':M,'allowed':A}
    if g is None:return {**out,'status':'cancelled'}
    if 1 not in A:return {**out,'status':'counterexample','witness':{'initial':1}}
    for r in sorted(set(A)&set(g)):
        for s,e in g[r].items():
            if s not in A:return {**out,'status':'counterexample','witness':witness(r,s,e)}
    return {**out,'status':'invariant_verified','nontrivial':bool(set(g)-set(A)),
            'scope':'Inductive on D; no proof that all its members are reachable or nonperiodic.'}

def audit_text(text,stop=None):
    blocks=re.findall(r'```math-invariant\s*\n(.*?)```',text,re.S)
    out=[]
    for block in blocks[:2]:
        if stop is not None and stop.is_set():break
        try:
            if len(block)>2500:raise ValueError('too large')
            out.append(audit(json.loads(block),stop))
        except (ValueError,TypeError,RecursionError):out.append({'status':'unsupported_invariant'})
    return {'claims':out,'omitted':max(0,len(blocks)-len(out))}

PROTOCOL=(
    'Автоматический анализ построил полные графы остатков для ограниченного списка модулей, включая ВСЕ возможные показатели v, не только малые v. '
    'Состояния — классы положительных нечётных чисел, взаимно простых с 3. Замкнутость остаточного множества равносильна замкнутости в графе, но абстрактный путь не означает путь конкретного числа. '
    'Если предлагаешь остаточный инвариант, приложи до двух блоков ```math-invariant с JSON '
    '{"id":"I1","modulus":27,"allowed":[1,5,7]}. Допустимые модули: '+str(MODULI)+'. '
    'Проверка найдёт точный контрпример нарушению замкнутости или подтвердит инвариант на всей области. '
    'Не повторяй уже опровергнутые остаточные кандидаты. Если полный граф насыщает область, ищи более сильный неостаточный инвариант, например зависящий от истории показателей или размера. '
    'Не пытайся доказать невозможный строгий рост конечного множества состояний. При отсутствии результата сформулируй проверяемый новый критерий.'
)
