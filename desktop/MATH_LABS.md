# Velia Math Labs | Siarhei Dudkin — private pilot

- Entry: `/math-lab`, linked only after the authenticated owner profile is loaded. Every page, API mutation, report, and evidence download revalidates owner identity; no public endpoints or broader privileges are added.
- Uses the current Web gateway, encrypted owner-scoped PostgreSQL records, normal model admission and existing paid-model metering. One active job per owner and one local loop. No new service, daemon, volume, paid search key or pipeline. The optional public query uses the already configured public-research search service once, and only the separately entered query is sent there.
- Planning consumes one bounded call. The owner starts research only after reading the plan. The worker alternates economy Flash and advanced Luna routing, with exact provider receipt labels where available. If Luna is unavailable the existing trusted selection may use the economy provider; there is no implicit retry/fallback within a paid call. Strict cloud mode fails closed if an approved priced route is not available. The session uses at most the selected 6/8/12 dispatches, with a 1,600 output-token cap for planning and identities, 2,400 for research steps and a 10/30/60 minute active-time budget. Actual provider cost is estimated from received usage only; in-flight/cancelled calls or missing usage may still cost money. A provider delay or interrupted execution never implies mathematical progress. No claim of an ETA for an open problem.
- Pause and Stop invalidate the durable lease and cancel the locally active model request. No further model steps can be reserved after cancellation; a request already sent to the provider may still be billed. After process restart an expired lease is marked interrupted; the owner resumes manually with the same remaining budget, never automatic replay. Completion is recorded before a generic Pulse notification is attempted. The durable task list remains the authority if push delivery fails.
- Exact checking for user-entered polynomial identities over Q[x,y,z,t] uses bounded AST parsing and rational coefficient normalization, with no eval or code execution. This proves equality of the explicitly entered polynomials or proves them unequal. General mathematical research stays explicitly unverified, even when several AI roles agree. The last research step is reviewed before synthesis when budget allows; if only one attempt remains after a solver, use it for critique rather than an unreviewed synthesis. Critique receives the actual latest solver and up to two prior critiques, with explicit truncation markers. The report distinguishes same-provider review from a distinct-provider review. Model output is inert text, never executed. A fenced Lean candidate can be downloaded separately; it is clearly marked unverified. PDF uses the exact requested title/footer plus all saved steps, sourced search excerpts, actual verifier output and limitations. No private hypothesis is published automatically.

## Althöfer Prize 2: reproducible exact checks

Select the dedicated 9n+1 mode to bind the fixed statement and seed n_0=1. On creation, independently compute the 2-adic valuation and repeated divisions for each of 4096 transitions; hash the canonical decimal trace, preserve the initial terms and counts. No repeat was observed, which is finite evidence only. A repeat on this exact orbit would be a verifiable disproof, because the recurrence is deterministic. The proof of the equivalence between divergence and no repeated state is included as a code-owned mathematical lemma (not a Lean kernel certificate).

For a positive odd cycle of length k, telescoping gives 2^W = product(9+1/n_i), so 9^k < 2^W ≤ 10^k. Enumerate every possible W and composition of W into k positive valuation exponents for k=1..6. The cycle formula determines n uniquely; check integrality, oddness and actual valuations at each step. This checks 1585 valuation words and finds no cycles of these periods, independent of start. It does not exclude longer cycles. The PDF includes the reproducible counts, primary prize URL and scope of the related paper (floor(sqrt(2)*n+4), not 9n+1). No model output can set the exact-verification fields. Existing sessions keep their original logs, and a new run can select the fixed problem without copying erroneous reasoning.

## Formal verification beyond polynomial identities (next phase)

Use [Lean 4](https://github.com/leanprover/lean4), [mathlib4](https://github.com/leanprover-community/mathlib4), and the supported `lake comparator` / `lake check` (see [Comparator](https://github.com/leanprover/comparator/)). Pin Lean and mathlib versions and a trusted immutable theorem statement, for example from [Formal Conjectures](https://github.com/google-deepmind/formal-conjectures), reviewing statement fidelity and source licenses. Run untrusted candidate source only in a disposable non-root isolated executor with network disabled, no credentials, read-only trusted challenge/imports, capped CPU/RAM/disk/time, and a separate clean verification environment. Require equality of the original theorem statement, accepted kernel proof, no `sorryAx` or extra axioms, preserved artifacts, and independent human review of any new formalization. Do not install compiler or execute arbitrary model-produced Lean/Python in the production Web gateway. No general theorem is marked solved until the verification path is implemented, tested, and enabled. Optional [Pantograph](https://github.com/leanprover/Pantograph), [LeanDojo-v2](https://github.com/lean-dojo/LeanDojo-v2), [FunSearch](https://github.com/google-deepmind/funsearch), [SymPy](https://github.com/sympy/sympy), [Z3](https://github.com/Z3Prover/z3) and [Typst](https://github.com/typst/typst) are evaluated candidates, not bundled or installed by this pilot.

## Tests

`python -m pytest tests/test_velia_math_lab.py tests/test_velia_mission_generation.py` — synthetic provider only; no billable requests. `node --test desktop/web/tests/*.test.mjs` tests the existing Web app. Check the live owner account, actual model routing/cost, private PostgreSQL, and Pulse delivery after publication. Do not run real cloud research without the owner's selected budget.

### Machine-checkable lemma audit (Lean 4.35.0)
The solver and critic may submit up to three structured `math-claim` JSON blocks per turn.
The domain is Int, with explicit assumptions. A strict AST parser accepts only bounded
integer arithmetic, comparisons, positive constant floor division/modulo, and small
powers. Python searches a fixed grid for exact counterexamples. Independently the
pinned official Lean kernel checks a trusted generated statement using only `omega`
or `decide`. Counterexamples are certified as closed conjunctions of the premises
and negated conclusion. `#print axioms` must return only standard axioms (or none);
no `sorry`, native evaluation, arbitrary model code, custom names/imports or tactics
are executed. Neither a sampled search passing nor a proof of a narrower formalization
proves the entire question. Claims unsupported by the DSL or unproved by Lean are
explicitly not verified. Even a formally verified implication may have vacuous
premises; the report records whether a sampled witness met the premises.
Source equivalence to the prose requires human/critic review. The overall research
verdict stays not_formally_verified.

No new services, credentials, or storage volume. The slim official Lean runtime is
bundled in Web, spawned only for a bounded check, one process at a time, no inherited
credentials. A memory-headroom guard skips checks if necessary; five-second wall
time, CPU/virtual memory/Lean allocation limits. Model-written Lean candidates remain
inert downloads. Completed sessions export the checked restricted lemmas as a single
Lean file (not the conjecture), and the report distinguishes unverified prose.
The pinned release checksum is verified at image build; the build runs real proof
and rejection tests before release. Reference: https://lean-lang.org/doc/reference/latest/ValidatingProofs/

### First live report correction
The 27 Dec report exposed unused-hypothesis linter warnings: Lean accepted the first
and third encoded statements, but the wrapper rejected warnings. Trusted generated
premise names now use the recommended underscore prefix, preserving the kernel and
axiom requirements. Genuine warnings still prevent certification. Closed true
conclusions independent of their supplied assumptions are marked irrelevant, not
rewarded as proofs of a different lemma. A fixed T9(n) function is available only
for concrete positive odd literals <=100000; the code independently evaluates it
in Python and Lean (20 divisions suffice since 9*n+1 < 2^20). It cannot be used
as an arbitrary symbolic valuation. A separate, code-owned finite modulo-4 control
runs once at the start of Collatz9 research, outside model call counts; it checks
whether the Lean runtime works on a relevant known fact. The control does not count
as a novel result or prove divergence. No new resident resources.

### Stronger exact cycle search and symbolic checks
On authenticated research start (not guest or plan), fixed bounded search for
least periods 1..256 uses exact integer inequalities. In any cycle every element
is positive, odd, and not divisible by 3, and a least-period k cycle has k distinct
elements. With a_i the k smallest positive odds not divisible by 3, the exact
telescoping product satisfies 9^k < 2^W <= product_i (9+1/a_i).
If m is the minimum, 2^W <= (9+1/m)^k, a strictly decreasing function of m.
For every surviving integer pair k,W, binary search gives the largest possible
integer m, then iterate all admissible minima. A return before k, a smaller
element, or cumulative valuation >W rules out that candidate. Any candidate
cycle must be independently verified with actual division/valuation.
Explicit minimum and step budget limits, stop-event cancellation, and unresolved
periods never become proof. Local exact results: 157 periods excluded by product
bound, 99 remaining (k,W) cases, 14199 candidates / 1870219 transitions, no
least-period cycles <=256. Independently reproduced in JS BigInt. No claim of
absence of longer cycles, nor of reachability of any unrelated found cycle.
The full report records case bounds, result and trace hash.

The code-owned Lean proof `T9_step_extrema` establishes for all natural m,n,v,
if 1<=m and 2^v*n=9*m+1, then (m<=n implies v<=3) and (n<=m implies 4<=v), and n is not divisible by 3.
This independently proves the minimum/maximum cycle valuation condition
including the case m=1, NOT the general conjecture. This proof is exported
with the finite control separately from novel model claims. General structured
claims now support compound polynomial bases to constant powers <=8 without
nested powers, and trusted fixed tactics omega, nonnegative product/power,
and grind for some polynomial identities. Any failure remains unproved.
No raw model tactics, native_decide, sorry, network or additional services.

### Reverse transitions and reachability
For admissible positive odd y (not divisible by 3), all positive odd inverse
predecessors are (2^v*y-1)/9, v>=1 and 2^v*y=1 mod 9. For predecessors also
not divisible by 3, exclude 2^v*y=1 mod 27. Since 2^18=1 mod 27, exactly two of
18 exponent residues remain for every target coprime to 3. Lean proves the
universal equivalence, mod-27 reduction and finite residue-class count; the
certificate is available with other checked lemmas. Bound the inverse tree to
depth 12 and exponents <=18, using independent forward division for every edge
and witness. Compare with an exact forward index of 4096 steps: target 1 checks
bounded return, target n_64 supplies a positive control. In the initial local run
16380 edges, no intersection with return tree, 12 known exact intersections
with the control. A bounded no-match never proves unbounded nonreachability,
and no return to 1 does not exclude cycles entered after a transient. Models
are explicitly directed toward an invariant of reachability or a general
obstruction, not repeating the previously excluded periods. No new model calls,
service or permanent process. Structured integer claims accept common variable
aliases but at most three unique variables per claim.

### Exact synthesis and falsification of inductive invariants
The CPU-only invariant engine builds complete abstract residue graphs for 23
fixed odd moduli/powers of two from 3 to 256 on positive odds coprime to 3.
For odd M, each exponent v>=1 is realizable by CRT on n mod M and
n mod 2^(v+1); exponent periodicity modulo M reduces the infinite family.
For M=2^k, if v<k, lifts of the residue yield all possible outputs by j mod
2^v; if v>=k every odd output class is attainable already with v=k.
Each edge has an independently evaluated positive odd integer witness.
The least graph closure from residue 1 must be contained in any inductive
residue set containing 1. All 23 local closures saturate the admissible
domain: 33056 edges and 655 possible single-class omissions (other than
the initial class) eliminated. This rules out strict inductive invariants
depending solely on these residue classes, not other invariants nor
actual reachability of individual integers. Model proposals in restricted
math-invariant JSON (two per turn) independently check initial condition and
all edges, with exact witnesses for failures. No execution of model code.

PDF now uses a separate scientific report, preserving problem, exact results,
proof candidates, criticism, limitations and brand. It omits engine names,
billing, usage receipts, provider names and raw machine records. The private
Web interface and formal certificate export remain intact. Cost reports stay
in the owner console. Existing saved sessions are rendered by the same clean
export path; no data migration.

### Exact chain witnesses and the rejected criticism regression
The previous real report rejected a true strict inequality with an invalid
path: 31 -> 7 -> 1; actual T(31)=35, valuation 3. The corrected path
199 -> 7 -> 1 has forward valuations 8,6 and satisfies 9^2*199<2^14.
Every structured math-chain block is bounded data, needs positive odd
endpoints, forward exponent list, and optional asserted intermediate nodes.
All steps, valuations, endpoints, and the closed integer equation are checked
independently. Invalid paths or valid paths satisfying the bound are not
counterexamples. A repeat is certified only along an exact chain from 1.
Missing blocks never validate prose; critiques must cite checked witnesses.
The UI keeps all private details; scientific PDFs explicitly identify rejected
witnesses without tool or expense names.

The universal kernel-checked theorem for any finite d and natural functions
a,v proves 2^W*a_d=9^d*a_0+C_d from every step equality, where
V_i=sum_{j<i}v_j, W=V_d, C_0=0 and C_{i+1}=9*C_i+2^V_i. For d>0 the
correction is positive, so 9^d*a_0<2^W*a_d. This validates the inequality
for arbitrary finite length, not merely tested cases. It does not bound W,
prove divergence or rule out cycles. The exact endpoint equation also
suffices for a specified positive exponent word and positive odd endpoints
by factoring out the head exponent (remaining factor odd) and induction;
this explanatory lemma is not separately certified by the kernel.
No new servers or model calls.

### Sufficient word criterion and reachable-cycle equation
The converse is now kernel-certified for *all* finite lengths: if m,y are
positive odd, every supplied exponent v_i is positive and the exact
integer equation 2^W*y=9^d*m+C_d holds, a positive odd intermediate
sequence with every exact step exists. Proof inducts backwards: the
equation implies 2^V*(2^v*y−1)=9*(9^(d−1)*m+C_(d−1)); cancel powers of
2 modulo 9, obtaining z=(2^v*y−1)/9 as positive odd. Cancel the last
step, apply the induction hypothesis to the prefix, append y.
This is sufficient for the prescribed word, NOT unbounded nonreachability.

For prefix u from 1, length p, sum U and correction A, and nonempty
cycle word w, length k, sum W and correction B, set N=9^p+A and
D=2^W−9^k. Reachable repetition is equivalent to existence of words
satisfying D*N=2^U*B. Necessity follows from the two word identities.
For sufficiency, B is positive odd, N positive, so equality forces D
positive odd (W>0). A separate universal checked cancellation lemma
gives a positive odd a=N/2^U=B/D; the checked word converse then gives
1→a and a→a. The equation is an equivalent target, not its exclusion.
The bounded math-cycle-pair proposal format checks exact integer identity
and independently replays any proposed witness starting at 1. It never
claims a cycle from an unrelated starting value. No extra model calls.

### Growth strategy (9n+1, start 1)
The solver now studies cumulative valuation V_t and amortized potential H_t=3t−V_t, with a scout, proof-oriented solver and independent critic within the existing model-call budget. Exact integer diagnostics use at most 4096 transitions, independently checked by repeated division; sliding windows report violations, not a proof. The fixed checked theorem is conditional: 9^t≤2^V*n and V≤3t+C imply 9^t≤2^C*8^t*n. An eventual bound V_t≤3t+C would imply divergence; it is NOT established. Finite word realizability via the congruence modulo 2^(W+1) rules out universal bounds on all starts. The bounded math-growth data protocol checks prefixes, windows, or constructs a witness from arbitrary starts (≤128 steps); it never certifies an unbounded claim. Rejected bounds are retained for later attempts and new owner sessions, without new paid model calls. The scientific PDF presents conditional results, numerical counterexamples, and remaining gaps without costs or verifier branding.

### Historical potential and dynamic first-crossing barrier
The exact reserve identity R_t=H_t−min_{s≤t}H_s is established by the checked integer one-step lemma; the clipped reserve cannot prove a lower bound on H_t. Under H_t+C≥0, the next violation occurs iff v_t≥H_t+C+4, equivalently the corresponding dynamic power of two divides 9n_t+1. No unbounded avoidance proof is claimed. For (n mod 256,H mod 64), an actual high-valuation source at t=53 yields all 8192 abstract target pairs via CRT, checked independently; this rules out strict inductive sets of those pairs, not actual orbit reachability. The math-history protocol checks integer residue-corrected potentials on the finite orbit or refutes an excluded abstract pair with a concrete witness. Rejected history claims carry over; solver/critic context prioritizes the dynamic barrier rather than repeating cycle arguments. No additional paid calls.

### Combined certificate build validation
The live verifier still uses one subprocess per claim with the unchanged 512 MiB Lean limit and original wall/CPU guards. Railway's combined export smoke test exceeded that limit because its single compiler process retains eight checked declarations. Only the offline combined-file release test now uses 1024 MiB and a 20-second bound; it still requires all eight named declarations, a successful exit and exclusively the same allowed axioms (no sorryAx, warnings or skipped declarations). The private export includes the matching offline command. Production RAM allocation, model usage and verification limits are unchanged.
