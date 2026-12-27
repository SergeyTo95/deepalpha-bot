"""Bounded mathematical claims, translated into trusted Lean syntax.

Untrusted model output is *data*: no model-written Lean/Python/shell is executed.
All arithmetic is over mathematical integers. A finite passing search is not a proof.
"""
import ast
import hashlib
import itertools
import json
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time

LEAN = Path('/opt/velia-lean/bin/lean')
LEAN_VERSION = '4.35.0'
MAX_CLAIMS = 3
OPS = {'==':'=', '!=':'≠', '<':'<', '<=':'≤', '>':'>', '>=':'≥'}
VAR_NAMES = ('x','y','z','m','n','v','k','w','t')
SAMPLES = (0,1,-1,2,-2,3,-3,4,-4,5,-5,6,-6,7,-7,8,-8,16,23,31,64)
# One compiler process at a time, even if an interrupted job's thread is finishing.
_LOCK = threading.Lock()
HEADER = 'import Init\nset_option maxHeartbeats 100000\nset_option maxRecDepth 512\n'

class InvalidClaim(ValueError):
    pass

def require(ok):
    if not ok:
        raise InvalidClaim('unsupported_claim')

def expression(src):
    require(isinstance(src,str) and 0<len(src)<=120 and re.fullmatch(r'[Txyzmnvkwt0-9 +*%/()\-^]+',src))
    try:
        tree=ast.parse(src.strip().replace('^','**'),mode='eval').body
    except (SyntaxError,ValueError,RecursionError):
        raise InvalidClaim('unsupported_claim') from None
    require(sum(1 for _ in ast.walk(tree))<=25)
    def parse(n):
        if isinstance(n,ast.Constant) and type(n.value) is int and 0<=n.value<=100000:
            return ('lit',n.value)
        if isinstance(n,ast.Name) and n.id in VAR_NAMES:
            return ('var',n.id)
        # Fixed 9n+1 map, closed literal arguments only. No model-defined functions.
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='T9':
            require(not n.keywords and len(n.args)==1)
            arg=parse(n.args[0]);require(arg[0]=='lit' and 1<=arg[1]<=100000 and arg[1]%2==1)
            return ('T9',arg)
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,(ast.USub,ast.UAdd)):
            return ('neg',parse(n.operand)) if isinstance(n.op,ast.USub) else parse(n.operand)
        if isinstance(n,ast.BinOp):
            a,b=parse(n.left),parse(n.right)
            table={ast.Add:'+',ast.Sub:'-',ast.Mult:'*',ast.Mod:'%',ast.FloorDiv:'/',ast.Pow:'^'}
            op=table.get(type(n.op));require(op is not None)
            if op in ('%','/'):require(b[0]=='lit' and 1<=b[1]<=100000)
            if op=='^':
                # Allow small powers of compound polynomial expressions, but
                # never nested powers (keeps exact arithmetic size bounded).
                def polynomial_base(e):
                    return e[0] in ('lit','var') or e[0] in ('+','-','*','neg') and all(polynomial_base(t) for t in e[1:])
                require(b[0]=='lit' and b[1]<=8 and polynomial_base(a))
            return (op,a,b)
        raise InvalidClaim('unsupported_claim')
    return parse(tree)

def variables(e):
    if e[0]=='var':return {e[1]}
    if e[0]=='lit':return set()
    return set().union(*(variables(a) for a in e[1:]))

def value(e,env):
    op=e[0]
    if op=='lit':return e[1]
    if op=='var':return env[e[1]]
    a=value(e[1],env)
    if op=='neg':return -a
    if op=='T9':
        n=9*a+1
        while n%2==0:n//=2
        return n
    b=value(e[2],env)
    if op=='+':return a+b
    if op=='-':return a-b
    if op=='*':return a*b
    if op=='%':return a%b
    if op=='/':return a//b
    if op=='^':return a**b
    raise InvalidClaim('unsupported_claim')

def lean_expr(e):
    op=e[0]
    if op=='lit':return f'({e[1]} : Int)'
    if op=='var':return e[1]
    if op=='neg':return f'(-{lean_expr(e[1])})'
    if op=='T9':
        # For positive odd literals n<=100000, 9*n+1 < 2^20.
        # 20 stripping steps are therefore sufficient, exactly, not heuristic.
        return f'(Nat.rec (9 * {lean_expr(e[1])} + 1) (fun _ (n : Int) => if n % 2 = 0 then n / 2 else n) 20)'
    if op=='^':return f'({lean_expr(e[1])} ^ {e[2][1]})'
    return f'({lean_expr(e[1])} {op} {lean_expr(e[2])})'

def relation(raw):
    require(isinstance(raw,dict) and set(raw)=={'left','op','right'} and isinstance(raw['op'],str) and raw['op'] in OPS)
    return (raw['op'],expression(raw['left']),expression(raw['right']))

def relation_value(r,env):
    op,a,b=r; a,b=value(a,env),value(b,env)
    return {'==':a==b,'!=':a!=b,'<':a<b,'<=':a<=b,'>':a>b,'>=':a>=b}[op]

def relation_lean(r):
    return f'{lean_expr(r[1])} {OPS[r[0]]} {lean_expr(r[2])}'

def parse_claim(raw):
    require(isinstance(raw,dict) and set(raw)=={'id','assume','left','op','right'})
    require(isinstance(raw['id'],str) and re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,15}',raw['id']))
    require(isinstance(raw['assume'],list) and len(raw['assume'])<=3)
    assumptions=[relation(a) for a in raw['assume']]
    conclusion=relation({k:raw[k] for k in ('left','op','right')})
    names=sorted(set().union(*(variables(r[1])|variables(r[2]) for r in assumptions+[conclusion])))
    require(len(names)<=3)
    return names,assumptions,conclusion

def theorem(names,assumptions,conclusion,proof='omega'):
    args=' '.join(f'({v} : Int)' for v in names)
    premises=' '.join(f'(_h{i} : {relation_lean(r)})' for i,r in enumerate(assumptions))
    return f'theorem velia_claim {args} {premises} : {relation_lean(conclusion)} := by {proof}\n#print axioms velia_claim\n'

def memory_available():
    # Railway cgroup v2 includes the gateway, page cache and this short-lived child.
    # Fail closed when a known container limit cannot accommodate the measured peak.
    try:
        limit=Path('/sys/fs/cgroup/memory.max').read_text().strip()
        if limit!='max':
            return int(limit)-int(Path('/sys/fs/cgroup/memory.current').read_text())>=768*1024**2
    except (OSError,ValueError):pass
    try:
        for line in Path('/proc/meminfo').read_text().splitlines():
            if line.startswith('MemAvailable:'):return int(line.split()[1])>=768*1024
    except (OSError,ValueError,IndexError):pass
    return False

def kernel_check(source,stop=None):
    """Only call with source constructed by theorem()/trusted header.

    No credentials passed to Lean; no model-written code, imports, tactics,
    options, names, or filesystem paths. Bounded resources and wall time.
    """
    if stop is not None and stop.is_set():return 'lean_cancelled',None
    if not LEAN.is_file():return 'lean_unavailable',None
    if not _LOCK.acquire(blocking=False):return 'lean_busy',None
    try:
        if not memory_available():return 'lean_memory_guard',None
        with tempfile.TemporaryDirectory(prefix='velia-claim-') as tmp:
            p=Path(tmp)/'Claim.lean';p.write_text(source,encoding='utf-8')
            try:
                with subprocess.Popen(['/usr/bin/prlimit','--cpu=4:4','--as=8589934592','--fsize=1048576','--core=0','--nofile=64','--',str(LEAN),'-j1','-s8192','-M512',str(p)],
                    cwd=tmp,env={'PATH':'/usr/bin:/bin','HOME':tmp,'TMPDIR':tmp,'LANG':'C.UTF-8'},stdout=subprocess.PIPE,stderr=subprocess.STDOUT) as proc:
                    deadline=time.monotonic()+5
                    while True:
                        if (stop is not None and stop.is_set()) or time.monotonic()>=deadline:
                            proc.kill();proc.communicate()
                            return ('lean_cancelled' if stop is not None and stop.is_set() else 'lean_timeout'),None
                        try:
                            output=proc.communicate(timeout=.1)[0].decode('utf-8',errors='replace').strip()
                            break
                        except subprocess.TimeoutExpired:pass
            except OSError:return 'lean_launch_failed',None
            # Check exact named theorem, forbid warnings/sorry/extra axioms.
            if proc.returncode<0:return 'lean_runtime_error',None
            if proc.returncode or 'error:' in output:return 'lean_unproved',None
            if 'warning:' in output:return 'lean_warning',None
            if output=="'velia_claim' does not depend on any axioms":
                axioms=[]
            else:
                m=re.fullmatch(r"'velia_claim' depends on axioms: \[([^\]]*)\]",output)
                if not m:return 'lean_audit_mismatch',None
                axioms=[v.strip() for v in m[1].split(',')]
                if not set(axioms)<={'propext','Classical.choice','Quot.sound'}:return 'lean_axiom_rejected',None
            return 'lean_verified',axioms
    except OSError:
        return 'lean_unavailable',None
    finally:
        _LOCK.release()

# Fixed symbolic lemma: all natural m,n,v, not a bound on sampled literals.
# The hypotheses encode the exact accelerated step, without assuming m>=5.
EXTREMA_SOURCE=HEADER+'theorem velia_claim (m n v : Nat) (_hm : 1 ≤ m) (_step : 2^v*n = 9*m+1) :\n    ((m ≤ n → v ≤ 3) ∧ (n ≤ m → 4 ≤ v)) ∧ n % 3 ≠ 0 := by\n  constructor\n  · constructor\n    · intro h\n      apply Nat.le_of_not_gt\n      intro hv\n      have h4 : 4 ≤ v := by omega\n      have hp : 2^4 ≤ 2^v := Nat.pow_le_pow_right (by decide) h4\n      have hmul : 2^4*m ≤ 2^v*n := Nat.mul_le_mul hp h\n      change 16*m ≤ 2^v*n at hmul\n      omega\n    · intro h\n      apply Nat.le_of_not_gt\n      intro hv\n      have h3 : v ≤ 3 := by omega\n      have hp : 2^v ≤ 2^3 := Nat.pow_le_pow_right (by decide) h3\n      have hmul : 2^v*n ≤ 2^3*m := Nat.mul_le_mul hp h\n      change 2^v*n ≤ 8*m at hmul\n      omega\n\n  · intro h\n    have hn : n = 3*(n/3) := by omega\n    have he : 2^v*n = 3*(2^v*(n/3)) := calc\n        2^v*n = 2^v*(3*(n/3)) := congrArg (fun x => 2^v*x) hn\n        _ = 3*(2^v*(n/3)) := by rw [← Nat.mul_assoc, Nat.mul_comm (2^v) 3, Nat.mul_assoc]\n    omega\n#print axioms velia_claim\n'

def audit_extrema(stop=None):
    scope='universal Nat variables; step identity and m>=1'
    text='For all natural m,n,v: 1<=m and 2^v*n=9*m+1 imply (m<=n -> v<=3) and (n<=m -> 4<=v) and n%3!=0.'
    status,axioms=kernel_check(EXTREMA_SOURCE,stop)
    return {'id':'T9_step_extrema','claim':text,'scope':scope,'status':status,**certificate(status,EXTREMA_SOURCE,axioms)}


# Universal code-owned inverse theorem: existence of the positive odd
# predecessor, exclusion of multiples of 3, and exponent periodicity mod 18.
INVERSE_SOURCE=HEADER+'theorem velia_claim (y v : Nat) (_hy : 1 ≤ y) (_odd : y % 2 = 1) (_hv : 1 ≤ v) :\n    ((2^v*y) % 9 = 1 ↔ ∃ m : Nat, 1 ≤ m ∧ m % 2 = 1 ∧ 2^v*y = 9*m+1) ∧\n    ((2^v*y) % 27 = 1 ↔ (2^v*y) % 9 = 1 ∧ ((2^v*y)/9) % 3 = 0) ∧\n    ((2^v*y) % 27 = (2^(v%18)*(y%27)) % 27) ∧\n    (∀ r : Fin 27, r.val % 3 ≠ 0 →\n      ((List.range 18).filter (fun w => (2^w*r.val)%9 == 1 && (2^w*r.val)%27 != 1)).length = 2) := by\n  have hpos : 0 < 2^v*y := Nat.mul_pos (Nat.pow_pos (by decide)) (by omega)\n  have hsucc : v = (v-1).succ := by omega\n  have heven : 2^v*y = 2*(2^(v-1)*y) := calc\n    2^v*y = 2^((v-1).succ)*y := congrArg (fun t => 2^t*y) hsucc\n    _ = 2*(2^(v-1)*y) := by rw [Nat.pow_succ, Nat.mul_comm (2^(v-1)) 2, Nat.mul_assoc]\n  constructor\n  · constructor\n    · intro h\n      have hdiv := Nat.mod_add_div (2^v*y) 9\n      exact ⟨(2^v*y)/9, by omega, by omega, by omega⟩\n    · intro h\n      obtain ⟨m,_,_,hs⟩ := h\n      omega\n  · constructor\n    · omega\n    · constructor\n      · have hv : v = v%18 + 18*(v/18) := (Nat.mod_add_div v 18).symm\n        have hpow : 2^v % 27 = 2^(v%18) % 27 := calc\n          2^v % 27 = 2^(v%18+18*(v/18)) % 27 := congrArg (fun t => 2^t % 27) hv\n          _ = (2^(v%18) * (2^18)^(v/18)) % 27 := by rw [Nat.pow_add, Nat.pow_mul]\n          _ = 2^(v%18) % 27 := by\n            rw [Nat.mul_mod, Nat.pow_mod (2^18) (v/18) 27]\n            simp [show 2^18 % 27 = 1 by decide]\n        rw [Nat.mul_mod, hpow, Nat.mul_mod (2^(v%18)) (y%27) 27, Nat.mod_mod]\n      · decide\n#print axioms velia_claim\n'

def audit_inverse(stop=None):
    scope='All natural y,v with y>=1, y odd and v>=1; exact inverse and modular period, not reachability of arbitrary cycles.'
    text='2^v*y mod9=1 iff a positive odd predecessor m exists with 2^v*y=9*m+1. 2^v*y mod27=1 iff mod9=1 and (2^v*y/9) mod3=0. 2^v*y mod27=(2^(v mod18)*(y mod27)) mod27. Every target residue coprime to 3 has exactly two admissible exponent residues in 0..17.'
    status,axioms=kernel_check(INVERSE_SOURCE,stop)
    return {'id':'T9_inverse_classes','claim':text,'scope':scope,'status':status,**certificate(status,INVERSE_SOURCE,axioms)}


# Universal finite-chain identity and strict bound, no limit on d or valuations.
CHAIN_SOURCE=HEADER+'private def veliaV (v : Nat → Nat) : Nat → Nat\n  | 0 => 0\n  | k+1 => veliaV v k + v k\nprivate def veliaC (v : Nat → Nat) : Nat → Nat\n  | 0 => 0\n  | k+1 => 9 * veliaC v k + 2^(veliaV v k)\ntheorem velia_claim (a v : Nat → Nat) (d : Nat)\n    (_steps : ∀ i : Nat, i < d → 2^(v i)*a (i+1) = 9*a i+1) :\n    2^(veliaV v d)*a d = 9^d*a 0 + veliaC v d ∧\n      (0 < d → 9^d*a 0 < 2^(veliaV v d)*a d) := by\n  induction d with\n  | zero => simp [veliaV, veliaC]\n  | succ k ih =>\n    have hp := (ih (fun i hi => _steps i (by omega))).1\n    have hstep := _steps k (by omega)\n    have heq : 2^(veliaV v (k+1))*a (k+1) = 9^(k+1)*a 0 + veliaC v (k+1) := calc\n      2^(veliaV v (k+1))*a (k+1) =\n          2^(veliaV v k)*(2^(v k)*a (k+1)) := by simp [veliaV, Nat.pow_add, Nat.mul_assoc]\n      _ = 2^(veliaV v k)*(9*a k+1) := by rw [hstep]\n      _ = 9*(2^(veliaV v k)*a k) + 2^(veliaV v k) := by\n        rw [Nat.mul_add, Nat.mul_one, ← Nat.mul_assoc, Nat.mul_comm (2^(veliaV v k)) 9, Nat.mul_assoc]\n      _ = 9*(9^k*a 0 + veliaC v k) + 2^(veliaV v k) := by rw [hp]\n      _ = 9^(k+1)*a 0 + veliaC v (k+1) := by\n        simp only [Nat.mul_add, Nat.pow_succ, veliaC, Nat.add_assoc]\n        rw [Nat.mul_comm (9^k) 9, Nat.mul_assoc]\n    constructor\n    · exact heq\n    · intro _\n      have hpow : 0 < 2^(veliaV v k) := Nat.pow_pos (by decide)\n      rw [veliaC] at heq\n      omega\n#print axioms velia_claim\n'

def audit_chain_theorem(stop=None):
    status,axioms=kernel_check(CHAIN_SOURCE,stop)
    return {'id':'T9_word_identity','claim':'For every finite d and natural sequences a,v, if 2^(v_i)*a_(i+1)=9*a_i+1 for every i<d, then 2^W*a_d=9^d*a_0+C_d, with W=sum v_i and C_0=0, C_(i+1)=9*C_i+2^V_i. For d>0, 9^d*a_0<2^W*a_d.',
            'scope':'Universal finite lengths, exact step identity; not a bound on total valuations or a proof of divergence.',
            'status':status,**certificate(status,CHAIN_SOURCE,axioms)}


# Universal converse of the word identity. All endpoints and intermediate
# values positive and odd, all supplied exponents positive and exact.
WORD_SOURCE=HEADER+'private def wordV (v : Nat → Nat) : Nat → Nat\n  | 0 => 0\n  | k+1 => wordV v k + v k\nprivate def wordC (v : Nat → Nat) : Nat → Nat\n  | 0 => 0\n  | k+1 => 9 * wordC v k + 2^(wordV v k)\nprivate theorem wordCancel (w x : Nat) (h : (2^w*x)%9=0) : x%9=0 := by\n  induction w with\n  | zero => simpa using h\n  | succ w ih =>\n    have e : 2^(w+1)*x=2*(2^w*x) := by\n      rw [Nat.pow_succ, Nat.mul_comm (2^w) 2, Nat.mul_assoc]\n    rw [e] at h\n    exact ih (by omega)\ntheorem velia_claim (v : Nat → Nat) (d m y : Nat)\n    (_hm : 0 < m ∧ m % 2 = 1) (_hy : 0 < y ∧ y % 2 = 1)\n    (_hv : ∀ i : Nat, i < d → 0 < v i)\n    (_eq : 2^(wordV v d)*y = 9^d*m + wordC v d) :\n    ∃ a : Nat → Nat, a 0 = m ∧ a d = y ∧\n      (∀ i : Nat, i ≤ d → 0 < a i ∧ a i % 2 = 1) ∧\n      (∀ i : Nat, i < d → 2^(v i)*a (i+1) = 9*a i+1) := by\n  induction d generalizing y with\n  | zero =>\n    simp [wordV, wordC] at _eq\n    exact ⟨fun _ => m, rfl, _eq.symm, fun _ _ => _hm, fun i hi => by omega⟩\n  | succ k ih =>\n    have hvk : 0 < v k := _hv k (by omega)\n    have hp : 0 < 2^(v k)*y := Nat.mul_pos (Nat.pow_pos (by decide)) _hy.1\n    have heven : 2^(v k)*y = 2*(2^(v k-1)*y) := calc\n      2^(v k)*y = 2^((v k-1).succ)*y := congrArg (fun t => 2^t*y) (by omega)\n      _ = 2*(2^(v k-1)*y) := by rw [Nat.pow_succ, Nat.mul_comm (2^(v k-1)) 2, Nat.mul_assoc]\n    have hsplit : 2^(wordV v k)*(2^(v k)*y) =\n        9*(9^k*m+wordC v k)+2^(wordV v k) := calc\n      2^(wordV v k)*(2^(v k)*y) = 2^(wordV v (k+1))*y := by\n        simp [wordV, Nat.pow_add, Nat.mul_assoc]\n      _ = 9^(k+1)*m+wordC v (k+1) := _eq\n      _ = 9*(9^k*m+wordC v k)+2^(wordV v k) := by\n        simp only [Nat.mul_add, Nat.pow_succ, wordC, Nat.add_assoc]\n        rw [Nat.mul_comm (9^k) 9, Nat.mul_assoc]\n    have hminus : 2^(wordV v k)*(2^(v k)*y-1) = 9*(9^k*m+wordC v k) := by\n      have h := congrArg (fun x => 2^(wordV v k)*x) (show 2^(v k)*y = (2^(v k)*y-1)+1 by omega)\n      rw [Nat.mul_add, Nat.mul_one] at h\n      omega\n    have hmod : (2^(wordV v k)*(2^(v k)*y-1))%9=0 := by omega\n    have hzmod := wordCancel (wordV v k) (2^(v k)*y-1) hmod\n    let z := (2^(v k)*y-1)/9\n    have hzstep : 2^(v k)*y=9*z+1 := by\n      have hdiv := Nat.mod_add_div (2^(v k)*y-1) 9\n      dsimp [z]\n      omega\n    have hz : 0<z ∧ z%2=1 := by omega\n    have hprev : 2^(wordV v k)*z = 9^k*m+wordC v k := by\n      have h := congrArg (fun x => 2^(wordV v k)*x) hzstep\n      rw [Nat.mul_add, Nat.mul_one] at h\n      have hs : 2^(wordV v k)*(9*z)=9*(2^(wordV v k)*z) := by\n        rw [← Nat.mul_assoc, Nat.mul_comm (2^(wordV v k)) 9, Nat.mul_assoc]\n      rw [hs] at h\n      omega\n    obtain ⟨a, ha0, hak, hapos, hastep⟩ := ih z hz (fun i hi => _hv i (by omega)) hprev\n    let b : Nat → Nat := fun i => if i=k+1 then y else a i\n    refine ⟨b, ?_, ?_, ?_, ?_⟩\n    · simp [b, ha0]\n    · simp [b]\n    · intro i hi\n      by_cases h : i=k+1\n      · simpa [b,h] using _hy\n      · simpa [b,h] using hapos i (by omega)\n    · intro i hi\n      by_cases h : i=k\n      · subst i\n        have hne : k ≠ k+1 := by omega\n        simpa [b,hne,hak] using hzstep\n      · have hne : i≠k+1 := by omega\n        have hne2 : i+1≠k+1 := by omega\n        simpa [b,hne,hne2,h] using hastep i (by omega)\n#print axioms velia_claim\n'

def audit_word_theorem(stop=None):
    status,axioms=kernel_check(WORD_SOURCE,stop)
    return {'id':'T9_word_sufficiency','claim':'For every finite d, positive odd m,y and positive v_i, 2^W*y=9^d*m+C_d implies there exists a sequence a_0=m,...,a_d=y, all positive odd, satisfying 2^(v_i)*a_(i+1)=9*a_i+1 for each i<d. Exact valuations follow from oddness.',
            'scope':'Universal finite words and endpoints. Together with the forward identity, equivalent finite path criterion; not divergence.',
            'status':status,**certificate(status,WORD_SOURCE,axioms)}

PAIR_SOURCE=HEADER+"theorem velia_claim (U D N B : Nat) (_hD : 0<D ∧ D%2=1)\n    (_hN : 0<N) (_hB : 0<B ∧ B%2=1) :\n    D*N=2^U*B ↔ ∃ a : Nat, 0<a ∧ a%2=1 ∧ N=2^U*a ∧ B=D*a := by\n  constructor\n  · intro he\n    induction U generalizing N with\n    | zero =>\n      simp at he\n      have hm : (D*N)%2 = 1 := by rw [he]; exact _hB.2\n      rw [Nat.mul_mod, _hD.2] at hm\n      have ho : N%2=1 := by omega\n      exact ⟨N,_hN,ho,by simp,he.symm⟩\n    | succ u ih =>\n      have hp : 2^(u+1)*B=2*(2^u*B) := by\n        rw [Nat.pow_succ, Nat.mul_comm (2^u) 2, Nat.mul_assoc]\n      have heven : (D*N)%2=0 := by rw [he,hp]; omega\n      rw [Nat.mul_mod, _hD.2] at heven\n      have hn : N%2=0 := by omega\n      let n := N/2\n      have hsplit : N=2*n := by omega\n      have hpos : 0<n := by omega\n      have hmul : D*(2*n)=2*(D*n) := by\n        rw [← Nat.mul_assoc, Nat.mul_comm D 2, Nat.mul_assoc]\n      rw [hsplit,hmul,hp] at he\n      have hprev : D*n=2^u*B := by omega\n      obtain ⟨a,ha,hoa,hn',hb⟩ := ih n hpos hprev\n      refine ⟨a,ha,hoa,?_,hb⟩\n      rw [hsplit,hn',Nat.pow_succ,Nat.mul_comm (2^u) 2,Nat.mul_assoc]\n  · intro h\n    obtain ⟨a,_,_,hn,hb⟩ := h\n    rw [hn,hb,← Nat.mul_assoc,Nat.mul_comm D (2^U),Nat.mul_assoc]\n#print axioms velia_claim\n"

def audit_pair_theorem(stop=None):
    status,axioms=kernel_check(PAIR_SOURCE,stop)
    return {'id':'T9_word_pair_cancellation','claim':'For all natural U,D,N,B with D,B positive odd and N positive, D*N=2^U*B iff there exists a positive odd a with N=2^U*a and B=D*a.',
            'scope':'Exact algebraic cancellation; combines with both word theorems to characterize reachable cycles, not their exclusion.',
            'status':status,**certificate(status,PAIR_SOURCE,axioms)}



GROWTH_SOURCE=HEADER+'theorem velia_claim (t V C n : Nat)\n    (_orbit : 9^t ≤ 2^V*n) (_bound : V ≤ 3*t+C) :\n    9^t ≤ 2^C*8^t*n := by\n  have hp : 2^V ≤ 2^(3*t+C) := Nat.pow_le_pow_right (by decide) _bound\n  have hm := Nat.mul_le_mul_right n hp\n  have he : 2^(3*t+C)*n = 2^C*8^t*n := by\n    rw [Nat.pow_add,Nat.pow_mul]\n    change 8^t*2^C*n = 2^C*8^t*n\n    rw [Nat.mul_comm (8^t) (2^C)]\n  rw [he] at hm\n  exact Nat.le_trans _orbit hm\n#print axioms velia_claim\n'

def audit_growth_theorem(stop=None):
    status,axioms=kernel_check(GROWTH_SOURCE,stop)
    return {'id':'T9_conditional_growth','claim':'9^t ≤ 2^V*n and V ≤ 3*t+C imply 9^t ≤ 2^C*8^t*n','scope':'Universal pointwise implication; the eventual bound V_t ≤ 3*t+C is NOT established. Combined with the exact path identity from 1, that bound would imply divergence by geometric growth.','status':status,**certificate(status,GROWTH_SOURCE,axioms)}

HISTORY_SOURCE=HEADER+'theorem velia_claim :\n  (∀ (H L x R : Int), R=H-L → max 0 (R+x)=(H+x)-min L (H+x)) ∧\n  (∀ (t V C v : Nat), V≤3*t+C →\n    (3*(t+1)+C<V+v ↔ 3*t+C-V+4≤v)) := by\n  constructor\n  · intro H L x R hr\n    omega\n  · intro t V C v hb\n    omega\n#print axioms velia_claim\n'

def audit_history_theorem(stop=None):
    status,axioms=kernel_check(HISTORY_SOURCE,stop)
    return {'id':'T9_history_guard','claim':'R=H−L implies max(0,R+x)=H+x−min(L,H+x); V≤3t+C implies (3(t+1)+C<V+v iff 3t+C−V+4≤v)','scope':'Universal one-step reserve identity and first-crossing threshold; neither establishes no crossing for all t.','status':status,**certificate(status,HISTORY_SOURCE,axioms)}

def audit_claim(raw,stop=None):
    names,assumptions,conclusion=parse_claim(raw)
    result={'id':raw['id'],'claim':raw,'scope':'universal integers with explicit assumptions' if names else 'closed integer fact'}
    # A true closed formula with hypotheses cannot establish an orbit/cycle
    # lemma depending on those hypotheses. Do not reward this known substitution.
    conclusion_vars=variables(conclusion[1])|variables(conclusion[2])
    if assumptions and not conclusion_vars and relation_value(conclusion,{}):
        return {**result,'status':'irrelevant_claim','reason':'true closed conclusion independent of supplied assumptions'}
    count=0;matching=0
    for point in itertools.product(SAMPLES,repeat=len(names)):
        env=dict(zip(names,point));count+=1
        if stop is not None and stop.is_set():return {**result,'status':'lean_cancelled','tested':count}
        if not all(relation_value(r,env) for r in assumptions):continue
        matching+=1
        if not relation_value(conclusion,env):
            # Lean can independently certify this closed counterexample too.
            subst=lambda e: ('lit',env[e[1]]) if e[0]=='var' and env[e[1]]>=0 else ('neg',('lit',-env[e[1]])) if e[0]=='var' else e if e[0]=='lit' else (e[0],*(subst(a) for a in e[1:]))
            inst=lambda r: (r[0],subst(r[1]),subst(r[2]))
            # Closed proposition asserts all premises and NEGATED conclusion.
            # Premises must be PROVEN, not merely implication with false premises.
            statement=' ∧ '.join(['('+relation_lean(inst(r))+')' for r in assumptions]+['¬ ('+relation_lean(inst(conclusion))+')'])
            source=HEADER+'theorem velia_claim : '+statement+' := by decide\n#print axioms velia_claim\n'
            status,axioms=kernel_check(source,stop)
            return {**result,'status':'counterexample','witness':env,'left_value':str(value(conclusion[1],env)),'right_value':str(value(conclusion[2],env)),'tested':count,'lean_status':status,**certificate(status,source,axioms)}
    source=HEADER+theorem(names,assumptions,conclusion,'decide' if not names and not assumptions else 'first | omega | (apply Int.mul_nonneg <;> omega) | (apply Int.pow_nonneg <;> omega) | grind')
    status,axioms=kernel_check(source,stop)
    return {**result,'status':status,'tested':count,'matching_assumptions':matching,'premises_witnessed':matching>0,**certificate(status,source,axioms)}

def certificate(status,source,axioms):
    if status!='lean_verified':return {}
    return {'lean_version':LEAN_VERSION,'axioms':axioms,'certificate':source,'sha256':hashlib.sha256(source.encode()).hexdigest()}

def unique_object(pairs):
    obj={}
    for key,val in pairs:
        require(key not in obj)
        obj[key]=val
    return obj

def audit_text(text,stop=None):
    """Each structured block is checked, never trust model-asserted verdicts."""
    matches=re.findall(r"```math-claim\s*\n(.*?)```",text,re.S)
    results=[]
    for block in matches[:MAX_CLAIMS]:
        if stop is not None and stop.is_set():break
        try:
            require(len(block)<=1000)
            raw=json.loads(block,object_pairs_hook=unique_object)
            results.append(audit_claim(raw,stop))
        except (InvalidClaim,ValueError,TypeError,RecursionError):
            results.append({'status':'unsupported_claim'})
    return {'claims':results,'omitted':max(0,len(matches)-len(results)),'coverage':'Only explicit supported claims; all other prose is unverified.'}

CLAIM_PROTOCOL=(
    'Для каждой существенной новой леммы, которую можно выразить целочисленной формулой, '
    'приложи до 3 отдельных блоков ```math-claim с одной JSON-записью вида '
    '{"id":"L1","assume":[{"left":"x","op":">=","right":"0"}],"left":"x+1","op":">","right":"x"}. '
    'Переменные x,y,z,m,n,v,k,w,t — целые, не более 3 различных имён в одной формуле; ограничения только явно в assume (до 3). '
    'Выражения: +,-,*,%,// (положительный постоянный делитель), ^ (степень 0..8 полинома без вложенных степеней), '
    'целые числа; операторы ==,!=,<,<=,>,>=. Для конкретного шага 9n+1 доступно T9(1), T9(5), T9(23) и другие нечётные положительные литералы до 100000; T9(x) не поддерживается. Например, T9(1)%4 != T9(5)%4. Это точная проверка конечного факта, не общего утверждения. Формализация обязана точно соответствовать тексту; '
    'если настоящая лемма не выразима, напиши НЕ ФОРМАЛИЗОВАНА и причину, НЕ подменяй её другой формулой. Не отправляй тавтологии и нерелевантные проверки. Используй уникальный id для каждой новой леммы; исправления обозначай новым id. '
    'Не пиши статус Lean сам. Если найден контрпример, откажись от соответствующей леммы, '
    'а не исправляй уже проверенное утверждение задним числом.'
)
