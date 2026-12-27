import asyncio
import json
import os
from pathlib import Path
import uuid
import pytest
from desktop import math_claims as c
from desktop.math_lab import LabStore, run_session, lean_certificates, report, model_prompt

def rel(left,op,right):return dict(left=left,op=op,right=right)
def claim(id='L1',assume=None,left='x+y',op='>=',right='x'):
    return {'id':id,'assume':assume or [],**rel(left,op,right)}

@pytest.fixture
def lean(monkeypatch):
    path=Path(os.getenv('VELIA_TEST_LEAN',str(c.LEAN)))
    if not path.is_file():
        assert os.getenv('VELIA_REQUIRE_LEAN_TEST')!='1','Pinned Lean missing from release'
        pytest.skip('Lean not installed in local environment')
    monkeypatch.setattr(c,'LEAN',path)
    # Build/CI check is a deliberate smoke test regardless of host cache accounting.
    monkeypatch.setattr(c,'memory_available',lambda:True)
    return path

def test_kernel_and_wrong_sign(lean):
    good=c.audit_claim(claim(assume=[rel('y','>=','0')]))
    assert good['status']=='lean_verified' and good['sha256'] and good['premises_witnessed']
    bad=c.audit_claim(claim(assume=[rel('y','>','0')],op='<='))
    assert bad['status']=='counterexample' and bad['witness']=={'x':0,'y':1}
    assert bad['lean_status']=='lean_verified' and bad['axioms']==[]
    assert '¬' in bad['certificate']

def test_collatz_modulo_claims(lean):
    false=c.audit_claim(claim(assume=[rel('x','>','0'),rel('x%2','==','1')],left='(9*x+1)%4',op='==',right='2'))
    assert false['status']=='counterexample' and false['witness']=={'x':3} and false['lean_status']=='lean_verified'
    true=c.audit_claim(claim(assume=[rel('x%4','==','1')],left='(9*x+1)%4',op='==',right='2'))
    assert true['status']=='lean_verified'
    # Correct floor division and modulo for negative integers (positive divisor).
    for left,right in [('-3//2','-2'),('-3%2','1'),('2^4','16')]:
        assert c.audit_claim(claim(left=left,op='==',right=right))['status']=='lean_verified'

@pytest.mark.parametrize('expr',['__import__("os")','x.__class__','x/2','x//0','x//y','x%(-1)','x^999','(x^2+y)^4','x; sorry','x\n#eval IO.Process.spawn','(x+1)**(x+1)','a','1.0','x[0]','x**-1','x'*200])
def test_strict_expression_rejection(expr):
    with pytest.raises(c.InvalidClaim):c.expression(expr)

def test_no_proof_when_engine_unavailable(monkeypatch):
    monkeypatch.setattr(c,'LEAN',Path('/no/such/lean'))
    good=c.audit_claim(claim(assume=[rel('y','>=','0')]))
    assert good['status']=='lean_unavailable' and 'certificate' not in good
    bad=c.audit_claim(claim(assume=[rel('y','>','0')],op='<='))
    assert bad['status']=='counterexample' and bad['lean_status']=='lean_unavailable'

def test_bounded_missing_blocks(monkeypatch):
    monkeypatch.setattr(c,'LEAN',Path('/no/such/lean'))
    block='```math-claim\n'+json.dumps(claim(assume=[rel('y','>=','0')]))+'\n```'
    assert c.audit_text('```lean\n#eval IO.println "x"\n```')['claims']==[]
    r=c.audit_text(block*5)
    assert len(r['claims'])==3 and r['omitted']==2
    assert c.audit_text('```math-claim\n{"id":"L"}\n```')['claims']==[{'status':'unsupported_claim'}]

def test_no_certificate_for_unsupported_nonlinear(lean):
    r=c.audit_claim(claim(left='x*x',right='0'))
    assert r['status']=='lean_unproved' and r['tested']>0 and 'certificate' not in r

def test_low_memory_guard(lean,monkeypatch):
    monkeypatch.setattr(c,'memory_available',lambda:False)
    assert c.audit_claim(claim(assume=[rel('y','>=','0')]))['status']=='lean_memory_guard'

def test_live_pipeline_independent_checks_and_pdf(tmp_path,lean):
    async def scenario():
        s=LabStore(sqlite_path=tmp_path/'lab.db',session_key='a'*48);s.initialize()
        payload=dict(question='Test conjecture',mode='research',left='',right='',calls=6,minutes=10,public_query='',request_id=str(uuid.uuid4()))
        j=s.create(7,payload)
        async def identity(session):return {'owner_console':True,'user_id':7}
        prompts=[]
        bad=claim(assume=[rel('y','>','0')],op='<=')
        good=claim(assume=[rel('y','>=','0')])
        async def generate(model,messages,**kw):
            prompts.append(json.loads(messages[1]['content']))
            call=len(prompts)
            kw['usage_callback']('flash_luna' if kw['paid'] else 'flash_deepinfra',{'prompt_tokens':20,'completion_tokens':10},0.0001)
            return 'Candidate\n```math-claim\n'+json.dumps(bad if call==2 else good)+'\n```' if call in (2,3,4,5) else 'Plan or final'
        for phase in ('planning','running'):
            await run_session(s,7,s.claim(7,j['id'],phase),object(),identity,generate)
        j=s.detail(7,j['id'])
        assert j['status']=='completed' and j['used']==6 and j['verification']['status']=='not_formally_verified'
        assert j['history'][1]['claim_audit']['claims'][0]['status']=='counterexample'
        assert j['history'][2]['claim_audit']['claims'][0]['status']=='lean_verified'
        assert prompts[2]['machine_claim_audit'][0]['claims'][0]['witness']=={'x':0,'y':1}
        assert j['estimated_cost_usd']==0.0006
        assert 'Машинный аудит лемм' in report(j)
        source=lean_certificates(j)
        assert source.count('theorem velia_claim_')==4 and source.count('import Init')==1
        import subprocess
        artifact=tmp_path/'certificates.lean';artifact.write_text(source)
        checked=subprocess.run([str(lean),'-j1','-s8192','-M512',str(artifact)],capture_output=True,timeout=10)
        assert checked.returncode==0 and checked.stdout.count(b'velia_claim_')==4
        from aiohttp import web
        from aiohttp.test_utils import TestClient,TestServer
        from types import SimpleNamespace
        from desktop.math_lab_routes import setup_math_lab
        owner=SimpleNamespace(user_id=7,owner_console=True,background_jobs=0)
        async def auth(req):return owner if req.headers.get('X-Test-Owner')=='yes' else None
        app=web.Application();setup_math_lab(app,owner_session=auth,same_origin=lambda r:True,session_identity=identity,handlers={'generate_background':generate,'reserve_background':lambda _:None,'release_background':lambda _:None},store=s)
        async with TestClient(TestServer(app)) as client:
            url='/web-api/v1/math-lab/'+j['id']+'/certificates'
            assert (await client.get(url)).status==404
            response=await client.get(url,headers={'X-Test-Owner':'yes'})
            assert response.status==200 and await response.text()==source
    asyncio.run(scenario())

def test_cancelled_audit_starts_no_compiler(monkeypatch):
    import threading
    stop=threading.Event();stop.set()
    def never(*args,**kw):raise AssertionError('compiler started after cancel')
    monkeypatch.setattr(c,'kernel_check',never)
    block='```math-claim\n'+json.dumps(claim())+'\n```'
    assert c.audit_text(block,stop)['omitted']==1
    assert c.audit_claim(claim(),stop)['status']=='lean_cancelled'

def test_exact_report_regressions(lean):
    # Lean used to accept this but app rejected benign unused-hypothesis warnings.
    good=c.audit_claim(claim(assume=[rel('x','>=','1'),rel('x%2','!=','0')],left='(9*x+1)//2',op='>',right='0'))
    assert good['status']=='lean_verified'
    dummy=c.audit_claim(claim(assume=[rel('x','>=','1'),rel('y','>=','1'),rel('x%2','!=','0')],left='2^(0)+0',op='>=',right='0'))
    assert dummy['status']=='irrelevant_claim' and 'certificate' not in dummy

def test_fixed_T9_real_kernel(lean):
    for n in (1,5,23,99999):
        # Last result is computed independently instead of guessing.
        q=9*n+1
        while q%2==0:q//=2
        x=c.audit_claim(claim(left=f'T9({n})%97',op='==',right=str(q%97)))
        assert x['status']=='lean_verified'
    true=c.audit_claim(claim(left='T9(1)%4',op='!=',right='T9(5)%4'))
    assert true['status']=='lean_verified'
    bad=c.audit_claim(claim(left='T9(1)%4',op='==',right='T9(5)%4'))
    assert bad['status']=='counterexample' and bad['left_value']=='1' and bad['right_value']=='3' and bad['lean_status']=='lean_verified'
    for expr in ['T9(x)','T9(2)','T9(0)','T9(-1)','T9(100001)','T9(3,5)','T9(T9(1))','T9(x=1)','T99(1)']:
        with pytest.raises(c.InvalidClaim):c.expression(expr)

def test_collatz_control_independent_of_model_claims(tmp_path,lean):
    async def scenario():
        s=LabStore(sqlite_path=tmp_path/'control.db',session_key='b'*48);s.initialize()
        j=s.create(7,dict(question='ignored',mode='collatz9',left='',right='',calls=6,minutes=10,public_query='',request_id=str(uuid.uuid4())))
        async def identity(session):return {'owner_console':True,'user_id':7}
        calls=[]
        async def generate(*args,**kw):
            calls.append(1);return 'No supported formulas; not proved'
        for phase in ('planning','running'):
            await run_session(s,7,s.claim(7,j['id'],phase),object(),identity,generate)
        j=s.detail(7,j['id'])
        assert j['status']=='completed' and j['used']==len(calls)==6
        assert j['verification']['status']=='not_formally_verified'
        assert j['verification']['lean_control']['status']=='lean_verified'
        assert 'Контроль Lean (не новое научное открытие)' in report(j)
        assert lean_certificates(j).count('theorem velia_claim_')==8
        assert j['verification']['lean_word']['status']=='lean_verified'
        assert j['verification']['lean_pair']['status']=='lean_verified'
        assert j['verification']['lean_growth']['status']=='lean_verified'
        assert j['verification']['lean_history']['status']=='lean_verified'
        assert j['verification']['lean_chain']['status']=='lean_verified'
        assert j['verification']['chain_regression']['status']=='complete'
        assert j['verification']['lean_inverse']['status']=='lean_verified'
        assert j['verification']['inverse_search']['edges_checked']==16380
        assert 'Обратные переходы и достижимость' in report(j)
        assert 'Символьное свидетельство Lean для обратной динамики' in report(j)
        assert j['verification']['lean_extrema']['status']=='lean_verified'
        assert 'n % 3 ≠ 0' in j['verification']['lean_extrema']['certificate']
        import subprocess
        artifact=tmp_path/'collatz-control.lean';artifact.write_text(lean_certificates(j))
        # Individual certificates above were checked by the production
        # bounded 512 MiB verifier. This separate CI-only check recompiles
        # the eight-declaration notebook as a whole; Lean retains earlier
        # environments until the end of this process (Railway hit -M512).
        # Do not raise the service's per-claim memory limit or skip proofs.
        combined=subprocess.run([str(lean),'-j1','-s8192','-M1024',str(artifact)],
                                capture_output=True,text=True,timeout=20)
        assert combined.returncode==0, combined.stdout+combined.stderr
        assert not combined.stderr.strip(), combined.stderr
        import re
        lines=combined.stdout.strip().splitlines()
        assert len(lines)==8, combined.stdout
        for i,line in enumerate(lines,1):
            name=f"velia_claim_{i}"
            if line==f"'{name}' does not depend on any axioms":continue
            match=re.fullmatch(r"'"+name+r"' depends on axioms: \[([^\]]*)\]",line)
            assert match and set(x.strip() for x in match[1].split(','))<={'propext','Classical.choice','Quot.sound'},line
        assert j['verification']['cycle_search']['excluded_through']==256
        assert 'Символьная лемма Lean' in report(j)
        assert not any(h.get('claim_audit',{}).get('claims') for h in j['history'])
    asyncio.run(scenario())

def test_unbounded_symbolic_extrema_and_polynomials(lean):
    r=c.audit_extrema()
    assert r['status']=='lean_verified' and set(r['axioms'])<={'propext','Quot.sound','Classical.choice'}
    assert '2^v*n = 9*m+1' in r['certificate'] and 'm ≤ n → v ≤ 3' in r['certificate']
    good=c.audit_claim(claim(left='(x+y)^2',op='==',right='x^2+2*x*y+y^2'))
    assert good['status']=='lean_verified'
    bad=c.audit_claim(claim(left='(x+y)^2',op='==',right='x^2+y^2'))
    assert bad['status']=='counterexample' and bad['lean_status']=='lean_verified'
    pos=c.audit_claim(claim(assume=[rel('x','>=','0'),rel('y','>=','0')],left='x*y',op='>=',right='0'))
    assert pos['status']=='lean_verified'
    for expr in ['(x^2+y)^4','(x^2)^2','(x+y)^9','(x%2)^2','(T9(1))^2']:
        with pytest.raises(c.InvalidClaim):c.expression(expr)

def test_exact_cycle_search_256_and_fail_closed():
    from desktop.math_lab import collatz9_cycle_search
    import threading
    r=collatz9_cycle_search()
    # Independently reproduced by BigInt enumeration, exact counts not rounded.
    assert (r['status'],r['excluded_through'],r['excluded_by_product_bound'])==('complete',256,157)
    assert r['candidates_checked']==14199 and r['transitions_checked']==1870219
    assert not r['cycles'] and not r['unresolved_periods'] and len(r['cases'])==99
    assert r['trace_sha256']=='da507e5342c17512ba4ac4f3993aeaa631caf13423516f0dad1387b1208cf678'
    # Cross-check short periods against independent valuation-word enumeration.
    from desktop.math_lab import short_collatz9_cycles
    assert short_collatz9_cycles()['cycles']==[] and r['excluded_periods'][:6]==list(range(1,7))
    partial=collatz9_cycle_search(max_period=16,min_cap=1)
    assert partial['status']=='partial' and partial['excluded_through']==4 and 5 in partial['unresolved_periods']
    tiny=collatz9_cycle_search(max_period=16,step_cap=1)
    assert tiny['status']=='partial' and tiny['transitions_checked']<=1 and tiny['excluded_through']<=4
    stop=threading.Event();stop.set()
    stopped=collatz9_cycle_search(stop,max_period=6)
    assert stopped['status']=='partial' and stopped['excluded_through']==0 and stopped['unresolved_periods']==list(range(1,7))


def test_reverse_exact_classes_and_bounded_intersection(lean):
    from desktop.math_lab import inverse_classes,collatz9_inverse_search
    import threading
    result=c.audit_inverse()
    assert result['status']=='lean_verified' and 'Fin 27' in result['certificate']
    assert set(result['axioms'])<={'propext','Classical.choice','Quot.sound'}
    for y in range(1,300,2):
        if y%3==0:continue
        residues=inverse_classes(y)
        assert len(residues)==2
        # Independent brute force over exponents up to 4 full periods.
        for v in range(1,73):
            a=(2**v*y-1)
            expected=a%9==0 and (a//9)%3!=0
            assert ((v-1)%18+1 in residues)==expected
    r=collatz9_inverse_search()
    assert r['status']=='complete' and r['edges_checked']==16380
    assert r['trace_sha256']=='b206cadd2195edd89a3d91ef8161afed1c78d45bdf73cbf0925958d44b069877'
    assert len(r['residue_classes'])==18
    assert r['targets'][0]['matches']==[]
    control=r['targets'][1]
    assert control['complete_depth']==12 and control['layer_counts']==[2**i for i in range(13)]
    assert [x['forward_index'] for x in control['matches']]==list(range(63,51,-1))
    for witness in control['matches']:
        n=int(witness['value'])
        for v in witness['forward_valuations']:
            a=9*n+1; n=a//2**v
            assert a==n*2**v and n%2==1
        assert n==int(control['target_value'])
    limited=collatz9_inverse_search(edge_cap=3)
    assert limited['status']=='partial' and limited['edges_checked']==3
    assert limited['targets'][0]['complete_depth']==1
    stop=threading.Event();stop.set()
    assert collatz9_inverse_search(stop)=={'status':'cancelled'}

def test_claim_variable_aliases_remain_bounded(lean):
    assert c.audit_claim(claim(assume=[rel('m','>=','0')],left='m+1',op='>',right='0'))['status']=='lean_verified'
    with pytest.raises(c.InvalidClaim):
        c.parse_claim(claim(left='x+y+z+m',right='0'))


def test_complete_residue_invariants_and_candidate_refutation():
    from desktop.math_invariants import MODULI,graph,search,audit,audit_text,forward
    import threading
    r=search()
    assert r['status']=='complete' and r['moduli_checked']==23
    assert r['edges_checked']==33056 and r['rejected_single_omissions']==655
    assert r['strict_invariants']==0
    assert r['sha256']=='6839de9256079d06912e70c7be98681ddb293a33548501c4278efe0bcc6ecfff'
    for row in r['rows']:
        M=row['modulus'];g=graph(M)
        assert row['domain_classes']==len(row['closure'])==len(g)
        for a,targets in g.items():
            for b,(n,y,v) in targets.items():
                assert n>0 and n%2 and n%3 and n%M==a and y%M==b and 9*n+1==2**v*y and y%2
        # Independent direct evaluation over 2500 positive odds.
        for n in range(1,5000,2):
            if n%3:
                y,v=forward(n);assert y%M in g[n%M]
    case={'id':'I1','modulus':27,'allowed':[1,5,7]}
    bad=audit(case)
    assert bad['status']=='counterexample'
    w=bad['witness'];assert int(w['n'])%27 in case['allowed'] and int(w['next'])%27 not in case['allowed']
    good=audit({'id':'I2','modulus':27,'allowed':[r for r in range(27) if r%3]})
    assert good['status']=='invariant_verified' and not good['nontrivial']
    assert audit({'id':'I3','modulus':27,'allowed':[5]})['witness']=={'initial':1}
    with pytest.raises(ValueError):audit({'id':'invalid','modulus':100000,'allowed':[1]})
    block='```math-invariant\n'+json.dumps(case)+'\n```'
    assert len(audit_text(block*3)['claims'])==2 and audit_text(block*3)['omitted']==1
    stop=threading.Event();stop.set()
    assert search(stop)['status']=='partial' and search(stop)['moduli_checked']==0


def test_invariant_live_session_used_by_critic_and_clean_pdf(tmp_path,lean):
    from desktop.math_lab_routes import pdf_bytes
    from desktop.math_scientific_report import scientific_report
    from pypdf import PdfReader
    from io import BytesIO
    async def scenario():
        s=LabStore(sqlite_path=tmp_path/'inv.db',session_key='q'*48);s.initialize()
        j=s.create(7,dict(question='ignored',mode='collatz9',left='',right='',calls=6,minutes=10,public_query='',request_id=str(uuid.uuid4())))
        async def identity(session):return {'owner_console':True,'user_id':7}
        prompts=[]
        async def generate(model,messages,**kw):
            prompts.append(json.loads(messages[1]['content']))
            kw['usage_callback']('flash_luna' if kw['paid'] else 'flash_deepinfra',{'prompt_tokens':50,'completion_tokens':20},0.012345)
            return 'Математическая лемма: Lean подтверждает частный факт.\nРасход ИИ — USD 0.012345.\n```math-invariant\n{"id":"I1","modulus":27,"allowed":[1,5,7]}\n```'
        for phase in ('planning','running'):
            await run_session(s,7,s.claim(7,j['id'],phase),object(),identity,generate)
        j=s.detail(7,j['id'])
        assert j['status']=='completed' and j['used']==6
        assert j['verification']['invariant_search']['strict_invariants']==0
        assert prompts[2]['invariant_candidate_audit'][0]['claims'][0]['status']=='counterexample'
        assert j['history'][1]['invariant_audit']['claims'][0]['status']=='counterexample'
        assert j['estimated_cost_usd']>0
        assert j['verification']['lean_inverse']['status']=='lean_verified'
        pdf=' '.join(' '.join(p.extract_text().split()) for p in PdfReader(BytesIO(pdf_bytes(j))).pages)
        for term in ('Velia Math Labs | Siarhei Dudkin','33056','655','контрпример','формального доказательства нет'):
            assert term in pdf
        for term in ('lean','leam','usd','0.012345','0.074070','estimated_cost','flash_luna','расход ии','math-invariant'):
            assert term not in pdf.lower(),term
        assert 'Математическая лемма:' in pdf
        assert 'Lean' in report(j) and 'estimated_cost_usd' not in scientific_report(j)
    asyncio.run(scenario())


def test_chain_counterexample_regression_and_exact_word_theorem(lean):
    from desktop.math_chains import audit,regression,direct,audit_text
    import threading
    cert=c.audit_chain_theorem()
    assert cert['status']=='lean_verified' and '∀ i : Nat' in cert['certificate']
    r=regression()
    assert r['status']=='complete'
    bad=r['invalid_example'];good=r['valid_example']
    assert bad['status']=='invalid_path' and bad['first_mismatch']['actual_next']=='35'
    assert bad['first_mismatch']['actual_v']==3 and not bad['word_equation']
    assert good['status']=='not_counterexample' and good['word_equation'] and good['strict_bound']
    # Independent deterministic paths with many lengths and values.
    for n in range(1,200,2):
        start=n;word=[];C=W=0
        for j in range(1,16):
            y,v=direct(n);word.append(v);C=9*C+2**W;W+=v;n=y
            assert 2**W*n==9**j*start+C and 9**j*start<2**W*n
            item=audit({'id':'C','kind':'path','start':str(start),'end':str(n),'valuations':word})
            assert item['status']=='path_verified'
    # A path word with an incorrect intermediate node is not a witness,
    # despite correct endpoints and correct valuation word.
    wrong=audit({'id':'C','kind':'path','start':'199','end':'1','nodes':['199','9','1'],'valuations':[8,6]})
    assert wrong['word_equation'] and wrong['status']=='invalid_path'
    repeat=audit({'id':'C','kind':'orbit_repeat','start':'199','end':'1','valuations':[8,6]})
    assert repeat['status']=='not_counterexample'
    for candidate in ({'id':'C','kind':'path','start':'1','end':'5','valuations':[0]},
                      {'id':'C','kind':'path','start':'1','end':'2','valuations':[1]},
                      {'id':'C','kind':'path','start':'1','end':'5','valuations':[True]},
                      {'id':'C','kind':'path','start':'1','end':'5','valuations':[257]},
                      {'id':'C','kind':'path','start':'1','end':'5','valuations':[1]*129}):
        with pytest.raises(ValueError):audit(candidate)
    stop=threading.Event();stop.set()
    assert audit({'id':'C','kind':'path','start':'1','end':'5','valuations':[1]},stop)['status']=='cancelled'
    assert audit_text('A numeric counterexample without certificate')['claims']==[]
    assert audit_text('```math-chain\n{"id":"A","id":"B"}\n```')['claims']==[{'status':'unsupported_chain'}]

def test_chain_pipeline_critic_witness_and_clean_pdf(tmp_path,lean):
    from desktop.math_lab_routes import pdf_bytes
    from pypdf import PdfReader
    from io import BytesIO
    async def scenario():
        s=LabStore(sqlite_path=tmp_path/'chain.db',session_key='y'*48);s.initialize()
        j=s.create(7,dict(question='ignored',mode='collatz9',left='',right='',calls=6,minutes=10,public_query='',request_id=str(uuid.uuid4())))
        async def identity(session):return {'owner_console':True,'user_id':7}
        prompts=[]
        bad={'id':'C1','kind':'inverse_bound_counterexample','start':'31','end':'1','nodes':['31','7','1'],'valuations':[4,6]}
        block='```math-chain\n'+json.dumps(bad)+'\n```'
        async def generate(model,messages,**kw):
            prompts.append(json.loads(messages[1]['content']))
            return 'Исследовательский кандидат\n'+block
        for phase in ('planning','running'):
            await run_session(s,7,s.claim(7,j['id'],phase),object(),identity,generate)
        j=s.detail(7,j['id'])
        assert j['status']=='completed' and j['verification']['status']=='not_formally_verified'
        assert j['history'][1]['chain_audit']['claims'][0]['status']=='invalid_path'
        assert prompts[2]['chain_candidate_audit'][0]['claims'][0]['first_mismatch']['actual_next']=='35'
        assert prompts[-1]['trusted_facts']['chain_theorem']['status']=='lean_verified'
        pdf=' '.join(' '.join(p.extract_text().split()) for p in PdfReader(BytesIO(pdf_bytes(j))).pages)
        assert 'Общая лемма о конечной цепочке' in pdf and '31→35' in pdf and 'Путь неверен' in pdf
        for term in ('lean','math-chain','usd','estimated_cost'):assert term not in pdf.lower()
    asyncio.run(scenario())


def test_sufficient_word_and_pair_certificates(lean):
    from desktop.math_chains import audit_pair,word_terms,audit_pairs,direct
    from itertools import product
    import threading
    word=c.audit_word_theorem();pair=c.audit_pair_theorem()
    assert word['status']=='lean_verified' and pair['status']=='lean_verified'
    assert '∃ a : Nat → Nat' in word['certificate'] and '0 < v i' in word['certificate']
    assert 'D*N=2^U*B ↔' in pair['certificate']
    # Independent exhaustive check of the finite word equivalence for small inputs.
    for start in range(1,100,2):
        for length in range(1,4):
            for vs in product(range(1,6),repeat=length):
                n=start;valid=True
                for v in vs:
                    n,actual=direct(n)
                    if actual!=v:valid=False;break
                W,C=word_terms(vs);end,rem=divmod(9**length*start+C,2**W)
                assert valid==(not rem and end>0 and end%2==1)
                if valid:assert n==end
    # No false cycle witnesses for short words; independent actual replay.
    for p in range(3):
        for k in range(1,4):
            for vs in product(range(1,5),repeat=p+k):
                raw={'id':'P1','prefix':list(vs[:p]),'cycle':list(vs[p:])}
                a=audit_pair(raw)
                assert a['status']=='pair_rejected' and not a['pair_equation']
    for bad in ({'id':'P1','prefix':[],'cycle':[]},{'id':'P1','prefix':[True],'cycle':[1]},
                {'id':'P1','prefix':[],'cycle':[0]},{'id':'P1','prefix':[],'cycle':[1]*129}):
        with pytest.raises(ValueError):audit_pair(bad)
    stop=threading.Event();stop.set();assert audit_pair({'id':'P1','prefix':[],'cycle':[1]},stop)['status']=='cancelled'
    raw={'id':'P1','prefix':[1,1],'cycle':[2,1]}
    block='```math-cycle-pair\n'+json.dumps(raw)+'\n```'
    assert audit_pairs(block)['claims'][0]['status']=='pair_rejected'
    assert audit_pairs(block*3)['omitted']==1

def test_new_pair_criterion_pipeline_and_pdf(tmp_path,lean):
    from desktop.math_lab_routes import pdf_bytes
    from pypdf import PdfReader
    from io import BytesIO
    async def scenario():
        s=LabStore(sqlite_path=tmp_path/'word.db',session_key='g'*48);s.initialize()
        j=s.create(7,dict(question='ignored',mode='collatz9',left='',right='',calls=6,minutes=10,public_query='',request_id=str(uuid.uuid4())))
        async def identity(session):return {'owner_console':True,'user_id':7}
        prompts=[]
        raw={'id':'P1','prefix':[1,1],'cycle':[2,1]}
        block='```math-cycle-pair\n'+json.dumps(raw)+'\n```'
        async def generate(model,messages,**kw):
            prompts.append(json.loads(messages[1]['content']))
            return 'Кандидат\n'+block
        for phase in ('planning','running'):
            await run_session(s,7,s.claim(7,j['id'],phase),object(),identity,generate)
        j=s.detail(7,j['id'])
        assert j['status']=='completed' and j['verification']['status']=='not_formally_verified'
        assert j['verification']['lean_word']['status']=='lean_verified'
        assert j['verification']['lean_pair']['status']=='lean_verified'
        assert j['verification']['lean_growth']['status']=='lean_verified'
        assert j['verification']['lean_history']['status']=='lean_verified'
        assert j['history'][1]['pair_audit']['claims'][0]['status']=='pair_rejected'
        assert prompts[2]['pair_candidate_audit'][0]['claims'][0]['status']=='pair_rejected'
        assert 'тогда и только тогда' in prompts[-1]['trusted_facts']['reachable_cycle_criterion']
        pdf=' '.join(' '.join(p.extract_text().split()) for p in PdfReader(BytesIO(pdf_bytes(j))).pages)
        assert 'Необходимый и достаточный критерий конечного пути' in pdf
        assert 'Эквивалентная диофантова задача' in pdf and 'формального доказательства нет' in pdf
        assert 'Точное диофантово равенство не выполнено' in pdf
        for token in ('lean','usd','math-cycle-pair','estimated_cost'):assert token not in pdf.lower()
    asyncio.run(scenario())

def test_growth_profile_and_exact_bounds():
    from desktop.math_growth import growth_profile,audit_growth,arbitrary_word,prefix_trace,audit_growth_text
    from desktop.math_chains import direct
    r=growth_profile()
    assert (r['steps'],r['total_v'],r['min_H'],r['final_H'])==(4096,8181,0,4107)
    assert r['max_drawdown_H']==20 and r['windows'][0]['above_3t']==130
    sums=prefix_trace()
    for scope,a,C,length,status in [('prefix',3,0,4096,'finite_confirmed'),('prefix',1,0,4096,'counterexample'),('window',3,0,8,'counterexample'),('window',3,0,64,'finite_confirmed'),('all',3,0,8,'counterexample'),('all',3,256,128,'counterexample')]:
        result=audit_growth(dict(id='G1',scope=scope,a=a,C=C,length=length),sums)
        assert result['status']==status
        if scope=='all':
            w=result['witness'];n=int(w['start'])
            assert n%2==1 and n%3!=0
            total=0
            for i in range(length):
                n,v=direct(n);assert v==(a+C+1 if i==0 else a);total+=v
            assert total>a*length+C and n==int(w['end'])
    for word in ([4]*32,[1,2,5,1],[40,1,40]):
        n,end=arbitrary_word(word)
        for exponent in word:
            n,v=direct(n);assert v==exponent
        assert n==end
    assert audit_growth_text('```math-growth\n{"id":"G1","id":"G2"}\n```')['claims']==[{'status':'unsupported_growth'}]

def test_growth_roles_and_history(tmp_path,lean):
    from desktop.math_lab import model_prompt
    from desktop.math_lab_routes import pdf_bytes
    from pypdf import PdfReader
    from io import BytesIO
    async def scenario():
        s=LabStore(sqlite_path=tmp_path/'growth.db',session_key='g'*48);s.initialize()
        data=dict(question='ignored',mode='collatz9',left='',right='',calls=6,minutes=10,public_query='',request_id=str(uuid.uuid4()))
        j=s.create(7,data)
        async def identity(session):return {'owner_console':True,'user_id':7}
        prompts=[]
        block='```math-growth\n'+json.dumps(dict(id='G1',scope='window',a=3,C=0,length=8))+'\n```'
        async def generate(model,messages,**kw):
            prompts.append(messages)
            return 'Гипотеза\n'+block
        for phase in ('planning','running'):
            await run_session(s,7,s.claim(7,j['id'],phase),object(),identity,generate)
        j=s.detail(7,j['id'])
        assert j['used']==len(prompts)==6 and j['verification']['status']=='not_formally_verified'
        assert j['verification']['lean_growth']['status']=='lean_verified'
        assert j['verification']['lean_history']['status']=='lean_verified'
        assert 'разведчик роста' in prompts[1][0]['content']
        assert 'опровергатель роста' in prompts[2][0]['content']
        assert 'Роль: доказатель' in prompts[3][0]['content']
        ctx=json.loads(prompts[2][1]['content'])
        assert ctx['growth_candidate_audit'][0]['claims'][0]['status']=='counterexample'
        assert ctx['rejected_growth_bounds']==[dict(scope='window',a=3,C=0,length=8)]
        j2=s.create(7,data|{'request_id':str(uuid.uuid4())})
        assert j2['prior_growth_rejections']==ctx['rejected_growth_bounds']
        pdf=' '.join(' '.join(p.extract_text().split()) for p in PdfReader(BytesIO(pdf_bytes(j))).pages)
        assert 'Исследование накопленного роста' in pdf and 'Найден точный контрпример' in pdf and 'формального доказательства нет' in pdf
        for term in ('lean','math-growth','usd','estimated_cost'):assert term not in pdf.lower()
    asyncio.run(scenario())

def test_history_profile_and_exact_pair():
    from desktop.math_growth import history_profile, audit_history, pair_anchor, pair_witness
    from desktop.math_chains import direct
    h=history_profile()
    assert h['status']=='complete' and h['pair_checked']==h['pair_domain']==8192
    assert h['pair_anchor']==dict(index=53,source_r=199,source_h=62,actual_v=10)
    assert h['first_crossings']==0 and h['min_guard_margin']==2 and h['guard_checks']==4096
    for k,M in [(2,3),(6,17),(8,64),(12,128)]:
        a=pair_anchor(k,M);assert a
        for r,h in [(1,0),((1<<k)-1,M-1)]:
            w=pair_witness(k,M,a,r,h)
            assert direct(int(w['m']))==(int(w['y']),w['v'])
            assert int(w['m'])%3!=0 and int(w['m'])%(1<<k)==a['source_r']
            assert (a['source_h']+3-w['v'])%M==h and int(w['y'])%(1<<k)==r
    r=audit_history(dict(id='P1',kind='potential',k=2,correction=[0,0],goal='nondecreasing'))
    assert r['status']=='counterexample' and r['witness']['t']==3
    assert audit_history(dict(id='P2',kind='potential',k=2,correction=[0,0],goal='nonnegative'))['status']=='finite_confirmed'
    assert audit_history(dict(id='P3',kind='pair_exclusion',k=8,M=64,r=1,h=1))['status']=='abstract_exclusion_refuted'

def test_history_audits_end_to_end(tmp_path,lean):
    from desktop.math_lab_routes import pdf_bytes
    from pypdf import PdfReader
    from io import BytesIO
    async def scenario():
        s=LabStore(sqlite_path=tmp_path/'history.db',session_key='g'*48);s.initialize()
        data=dict(question='ignored',mode='collatz9',left='',right='',calls=6,minutes=10,public_query='',request_id=str(uuid.uuid4()))
        j=s.create(7,data)
        async def identity(session):return {'owner_console':True,'user_id':7}
        prompts=[]
        raw=dict(id='P1',kind='pair_exclusion',k=8,M=64,r=1,h=1)
        block='```math-history\n'+json.dumps(raw)+'\n```'
        async def generate(model,messages,**kw):
            prompts.append(json.loads(messages[1]['content']))
            return 'Кандидат\n'+block
        for phase in ('planning','running'):
            await run_session(s,7,s.claim(7,j['id'],phase),object(),identity,generate)
        j=s.detail(7,j['id'])
        assert j['used']==len(prompts)==6 and j['verification']['status']=='not_formally_verified'
        assert j['verification']['lean_history']['status']=='lean_verified'
        assert prompts[2]['history_candidate_audit'][0]['claims'][0]['status']=='abstract_exclusion_refuted'
        assert prompts[2]['trusted_facts']['history_profile']['pair_checked']==8192
        assert 'reachable_cycle_criterion' not in prompts[1]['trusted_facts']
        assert 'reachable_cycle_criterion' in prompts[-1]['trusted_facts']
        new=s.create(7,data|{'request_id':str(uuid.uuid4())})
        assert len(new['prior_history_rejections'])==1
        assert new['prior_history_rejections'][0]['kind']=='pair_exclusion'
        pdf=' '.join(' '.join(p.extract_text().split()) for p in PdfReader(BytesIO(pdf_bytes(j))).pages)
        assert 'Проверка парного инварианта' in pdf and 'Опровергнута индуктивность' in pdf and 'формального доказательства нет' in pdf
        for term in ('lean','math-history','usd','estimated_cost'):assert term not in pdf.lower()
    asyncio.run(scenario())
