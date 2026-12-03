# EA-02 · Time-varying costs and safe-waiting dominance

The result applies to one low-level search under a frozen reservation and field snapshot. `EA_CPSIPP_NoCone` is the core. The fleet benchmark uses bounded search, replanning and a shared execution shield. The exact numerical audit isolates the low-level pruning rule.

## Model

Let $e=(u,v)$ have departure $t_d$, arrival $t_a$ and positive traversal duration. For a feasible move, define

$$
J(e,t_d,t_a)=c_{\mathrm{motion}}(e)+\lambda_c\int_{t_d}^{t_a}\phi_{\mathrm{slot}}(e,\tau)\,d\tau+\lambda_e\int_{t_d}^{t_a}\phi_{\mathrm{exec}}(e,\tau)\,d\tau.
$$

Safe stationary waiting at $v$ from $t$ to $s$ costs $W_v(t,s)=\int_t^s w_{\mathrm{wait}}(v,\tau)\,d\tau$. The scalar path cost is the sum of move and wait costs. Use nonnegative integrable rates and nonnegative weights. A safe interval $I$ is a contiguous component of admissible stationary occupancy. Boundary inclusions follow the collision convention, and any waiting bridge used in the proof must be feasible at every point including both endpoint states. Motion feasibility may depend on absolute departure time, edge conflicts and the arrival interval. A valid suffix uses the same frozen environment and cost model. An arrival state must encode all history that affects future feasibility or cost. If predecessor heading, velocity, load, a resource budget or task phase affects continuation, extend the state and require the two states to agree after waiting. The reduced label $(v,I,t,g)$ assumes a common stationary configuration with memoryless continuation given $v,t$.

For a field with primitive $F_e(t)=\int_{t_0}^{t}\phi(e,\tau)d\tau$, compute a move exposure as $F_e(t_a)-F_e(t_d)$. On uniform piecewise-constant bins of width $\Delta$, store $F_e(t_0+j\Delta)$ and add $\phi_j(t-t_0-j\Delta)$ for interior queries. This gives exact exposure and $O(1)$ queries after preprocessing. Nonuniform breakpoints take a predecessor lookup unless each query carries its bin index. The same construction gives the waiting primitive $B_v$. The fleet kernel aligns 2 s moves to whole bins with constant wait cost 100 per bin. Its slot rate is defined as $(2b_d+b_{d+1})/\Delta$ summed over destination neighbors, where $b_j$ denotes that a vertex is booked in bin $j$. Its execution rate is the integer forecast in the kernel divided by $\Delta$. Thus the rate times the traversal duration is the exposure charged by the kernel.

## Proposition 1 · Earliest arrival can discard the optimum

Use the directed chain $s\to v\to z$, start $(s,0)$ and horizon 4. Both traversals take one time unit and cost one unit of motion. The vertex intervals allow all stationary waits through time 4. The edge $v\to z$ can depart only at time 3 within this horizon. All wait rates are 1. Set $\lambda_c=1$, all execution rates to zero, and the only nonzero slot rate to $\phi_{\mathrm{slot}}(s\to v,t)=8\mathbf{1}_{[0,1)}(t)$.

Departing at 0 gives $(v,I,1,9)$. It waits two units and moves to $z$ for a total cost of 12. Departing at 1 gives $(v,I,2,2)$ including the unit wait at $s$. It waits one unit at $v$ and reaches $z$ for 4. Four is the exact optimum because two unit motions and two units of total waiting are necessary and all fields are nonnegative. In continuous time the cost for the first departure $d\in[0,2]$ is $4+8\max(0,1-d)$. A time grid of spacing one captures the optimum. Keeping only the earliest label in $I$ discards all lower-cost arrivals. The example uses the same inbound edge and same final arrival time, so the decaying exposure alone creates the tradeoff. The waiting test rejects the putative domination because $9+1>2$.

## Theorem 1 · Exact safe-waiting dominance

For labels $L_i=(v,I,t_i,g_i)$ with $t_1\le t_2$, assume the waiting bridge above is feasible and ends in the same complete state as $L_2$. If

$$g_1 + W_v(t_1,t_2)\ \le\ g_2,$$

then $L_1$ can replace $L_2$ for every feasible suffix under the frozen model.

**Proof.** Take any feasible suffix $\pi$ after $L_2$ with its absolute action times. Execute the prefix represented by $L_1$, wait at $v$ until $t_2$, and execute $\pi$ at those same times. The bridge stays in $I$ and ends at the state of $L_2$. Therefore the same moves, waits, arrival times and terminal conditions remain feasible. Every suffix transition has the original absolute time and state, so every exposure integral and suffix cost agrees. Add $C(\pi)$ to both sides of the inequality. The replacement cost is at most $g_2+C(\pi)$, which establishes dominance. Equality permits retaining either representative for the optimum. The inequality is necessary and sufficient for this particular wait-and-replay construction to cost no more. Other suffixes can sometimes establish dominance even when the bridge test fails. $\square$

**Bounded-rate corollary.** If $w_{\mathrm{wait}}(v,\tau)\le M_{\mathrm{wait}}$ almost everywhere on the bridge, then $W_v(t_1,t_2)\le M_{\mathrm{wait}}(t_2-t_1)$. Thus $g_1+M_{\mathrm{wait}}(t_2-t_1)\le g_2$ is an exact constant-time sufficient test once $M_{\mathrm{wait}}$ is stored. It equals the integrated test for constant wait rate. The bound is sharp given only the rate bound because the constant rate $M_{\mathrm{wait}}$ attains it. If a waiting primitive is indexed in constant time, the exact pair test itself is

$$t_1\le t_2\quad\text{and}\quad g_1-B_v(t_1)\le g_2-B_v(t_2).$$

For arbitrary $K$, comparing with a stored front takes at most $2K$ pair tests for discard and removal together. Fixed $K$ gives constant work per candidate front, apart from successor and queue operations. The exact equality convention uses integer arithmetic in the audits, with no positive comparison tolerance. Changing reservations or updating either field requires a fresh search or revalidation of the affected labels and paths. The theorem concerns planned occupancy within a frozen search and does not establish execution liveness.

## Proposition 2 · Finite grid and bounded expansion

Let the grid contain $T+1$ timestamps. Use $S$ safe interval keys over the complete states, with $q_i$ legal grid timestamps in key $i$ and $Q=\sum_i q_i$. Require moves of positive integer duration in grid units. For one scalar objective, two labels at the same complete state and timestamp are ordered by their scalar cost. Hence an uncapped active front has at most $q_i\le T+1$ labels, and a capped one at most $\min(K,q_i)$. Summing over keys gives $Q$ and $\sum_i\min(K,q_i)$, respectively. These cardinality bounds are tight in the worst case. A source can wait at zero rate and generate $q_i$ equal-cost arrivals into one safe interval through a unit motion while waiting in the target interval has positive cost. All arrivals then survive the bridge test, because every positive wait from an earlier arrival makes it more expensive. Truncation retains at most $K$ of them.

On the full time-expanded graph, let $A$ count candidate safe transitions including one-step waits. In chronological order, one settled scalar cost per state-time yields exact DP in $\Theta(Q+A)$ for a materialized grid with constant-time arc/cost access. Processing arcs on demand takes $O(Q)$ DP memory, including a predecessor per state-time if needed. For a graph with $|U|$ complete states and $|E_U|$ state transitions with one duration per departure, $Q\le |U|(T+1)$ and $A\le |U|T+|E_U|T$. This worst case is attained in order on fully open grids. A full departure-enumerating interval search can reproduce the grid optimum with exact dominance and no cap or deadline. Each skipped label has a feasible replacement, and departure enumeration lets that replacement wait to the skipped label's chosen departure. Earliest-only successors can miss the optimum even when the label dominance rule is exact.

For the capped priority-queue implementation, let $B$ be the expansion budget, and $D$ the maximum number of outbound edge/departure pairs examined per expansion. There are at most $P=1+BD$ insertions, at most $B$ live expansions, and at most $P$ pops including stale entries. With constant-time arc checks, each candidate incurs $O(K)$ front work and at most $O(\log(1+P))$ heap work. The search therefore uses $O(SK+BD(K+\log(1+BD)))$ time including dense front initialization and $O(SK+P)$ working memory including retained ancestors. The kernel uses dense interval-end addressing, so its initialization uses the number of allocated keys $|V|(T+1)$ in place of $S$. It uses $K=3$ and $B=72$ per search. When every possible departure is scanned, $D\le d_{\max}T$. Retained front size alone places no bound of $SK$ on total insertions or expansions with evictions. A fixed wall-clock cutoff can also interrupt the grid search. Finite budgets, frontier selection and partial paths make the fleet search heuristic. Grid optimality belongs to the complete discrete audit algorithm. Arbitrary continuous rates and endpoints need a separate departure enumeration or approximation result.

## Numerical adversarial audit

`run_p01_closure.py` invokes two independent dynamic programs and three interval searches. The forward time-expanded DP explicitly relaxes wait edges and movement arcs. The backward DP supplies exact suffix costs for every state-time. Interval search enumerates all departures and uses the same transitions with prefix sums for field exposure. It tests the integrated bridge, the per-vertex maximum waiting-rate bound, and a single earliest label per interval with exact cost tie breaking. No cap is used in these theory comparisons. An accepted prune is unsafe against the suffix oracle when the removed label can finish at a strictly lower total cost than its purported replacement. An instance-level mismatch is disagreement with the forward optimum. These denominators answer different questions.

| Family | Instances | Feasible | Earliest optimum mismatches | Unsafe earliest prune decisions |
|---|---:|---:|---:|---:|
| Explicit counterexample | 1 | 1 | 1 | 2 |
| Parametric counterexamples | 600 | 600 | 600 | 3,241 |
| Random decreasing fields | 1,200 | 1,192 | 1,135 | 27,996 |
| Random nonmonotone fields | 1,200 | 1,195 | 766 | 7,411 |
| Total | 3,001 | 2,988 | 2,502 | 38,650 |

Integrated dominance made 297,642 prunes and the upper-bound test made 331,770, with zero oracle violations and zero optimum mismatches for both. The two searches visit different fronts, so their prune counts do not compare the strength of their predicates on identical pairs. Earliest arrival mismatched on exactly $2502/3001=83.3722092636\%$ of cases. All mismatches were higher-cost feasible solutions. The mixture deliberately includes counterexamples and provides a diagnostic rate rather than a prevalence estimate for deployment. [Audit implementation](../../experiments/decoupled_v6/l3_dominance_closure/dominance_audit.py) · [Machine-readable evidence](DECOUPLED_V6_SUMMARY_MANIFEST.json)

## Originality and scope

**已确认存在重合.** The MO-SIPP preprint already stores time and cost at a safe interval and uses a constant-rate, componentwise waiting test. Its scalar specialization is the constant-rate corollary here. PSIPP/CTC supplies the continuous-roadmap safe interval and conflict-annotation baseline. **已确认存在差异.** The frozen scalar model here integrates absolute-time reservation and execution exposure with variable waiting rates and an explicit departure counterexample. **有差异但贡献价值待证.** The extension supplies a checkable correctness condition for pruning. Its empirical effect and publishability depend on the field comparison and execution evidence. **待核验.** The final MO-SIPP RA-L version is pending full-text verification in the registration used here. [S1 originality registry](DECOUPLED_V6_SUMMARY_MANIFEST.json) · [MO-SIPP preprint](https://arxiv.org/abs/2108.00745) · [PSIPP/CTC](https://doi.org/10.1109/LRA.2022.3187265)
