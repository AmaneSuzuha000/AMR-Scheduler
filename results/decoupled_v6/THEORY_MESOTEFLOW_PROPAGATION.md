# End-to-end perturbation bound for a fixed MesoTE matching epoch

**Result.** The frozen double-offset **hard** projection is not Lipschitz on continuous time, before or after its ceiling map. It has a sharp step modulus and an exact discrete Lipschitz constant. An optional **soft** double grid has a genuine continuous Lipschitz bound, but it is not the frozen policy. Linear-assignment value and decision regret have different sharp constants. The step modulus propagates to finite actual tardiness under a uniform congestion-and-surrogate bridge; neither that bridge nor a small global tardiness regret is an unconditional property of the core.

Source: [frozen core](../../experiments/decoupled_v6/l3_l4_mesoteflow_theory/propagation.py), [previous proof audit](../../experiments/decoupled_v6/l3_l4_mesoteflow_theory/propagation.py). The new bound concerns **a fixed domain and a single linear oracle**. The quadratic acceptance rule, changed path feasibility, repeated dispatch, and VDA cancellation are not absorbed into it.

## 1. Timing → occupancy → gradient

Fix the epoch origin, zone and weights of each mark `i`, the same finite mark list in both inputs, and sufficient guard buckets. Marks `(qᵢ,tᵢ,wᵢ)` have `wᵢ≥0` and shifts `|hᵢ|≤ετ`. For offset `o`, write `b_o(t)=floor((t+o)/W)`, `B_o(t)=e_{b_o(t)}`. The core uses **separate** coordinates for offsets `{0,1}`, `W=3`, and adds the full weight to each (no 1/2 in the stored feature; curvature already accounts for two grids). Use `D(t)=⊕_o B_o(t)`. If `k(t,h)=#{o:b_o(t)≠b_o(t+h)}`, the exact identities for a unit mark are

```
||D(t+h)−D(t)||₁ = 2k(t,h)
||D(t+h)−D(t)||₂ = √(2k(t,h))
||D(t+h)−D(t)||∞ = 1{k(t,h)>0}.
```

Each changed block has one +1 and one −1, each unchanged block is zero. Summing with weights yields `||Δz||₁ ≤ 2Σ wᵢ kᵢ`, `||Δz||₂ ≤ Σ wᵢ√(2kᵢ)`, and `||Δz||∞ ≤ max_q Σ_{i:qᵢ=q} wᵢ 1{kᵢ>0}`. Coherent weight shifts in the same zone and at the same boundary attain the bounds when applicable; cancellation can only reduce them.

**Sharp uniform hard modulus.** Distinct offset boundaries have smallest cyclic spacing `g=min(d,W−d)`, where `d` is the separation of the two offsets reduced to `(0,W)`. For `h>0`, count the boundaries in `(t,t+h]`; reverse the roles for `h<0`. Up to `g` at most one family changes, and above `g` two adjacent boundaries from different families can be crossed. Thus `sup_{t,|h|≤ε} k(t,h)` is 0 at ε=0, 1 for `0<ε≤g`, and 2 for `ε>g`. Exact single-offset modulus is 0 at ε=0 and 1 otherwise. For the frozen ceiling (`ceil(t−tol)` on an aligned unit grid), a displacement of at most 1 changes the slot by at most 1; on integer slots with `W=3,{0,1}`, at most one family changes across any adjacent pair and two can change across two slots. As arbitrarily small perturbations can cross a ceiling boundary at just the right phase, the sharp ceiling modulus for the frozen configuration has the same step locations. This is a worst-case statement, not a forecast of the number of crossings.

On the **integer** domain the least per-slot Lipschitz constants in `(ℓ₁,ℓ₂,ℓ∞)` for the unit-weight hard vector are `(2,√2,1)`, for both the single and the frozen double grid. The one-step jump attains each constant; for longer shifts triangle inequality applies. At two slots the double grid can move in both blocks, so there is no general absolute improvement over one grid. For a single mark where a one-slot shift actually changes one of the two blocks, the jump relative to two coincident grids is `1/√2` in ℓ₂. This does not compare two coherent sums for arbitrary phases. Relative to a **normalized** double vector `D/2`, the ℓ₁ step modulus is 1 then 2, vs 2 at any nonzero shift for one unit-mass grid. Normalization conventions must not be mixed.

**No finite real-time Lipschitz constant.** Take `t=b−η`, `t+h=b+η` at a boundary crossed by just one block, with `η→0`. The ℓ₁ jump is 2 (1 with normalized double), independent of `h=2η`. After ceiling, use the corresponding ceiling boundary between two slots that have different keys. A core forecast cutoff can add or delete marks irrespective of crossing counts: if mark lists differ, add up to `2Σw` in ℓ₁ for added/deleted hard marks and `Σ_{zone} w` per coordinate before applying β. New cells or changed hold/dwell counts likewise require extra terms, not just a timing shift of pre-existing marks.

**Optional continuous projection, not core.** For each offset write `u=(t+o)/W`, `j=floor u`, and `F_o(t)=(1−{u})e_j+{u}e_{j+1}`. The piecewise-linear derivative has ℓ₁ norm `2/W` in each block; integrating over knots proves `||F(t+h)−F(t)||₁≤4 min(|h|/W,1)` for two blocks. The Lipschitz constant `4/W` is attained on any segment not crossing a knot; a single soft grid has `2/W`. Each coordinate is a tent with slope bounded by `1/W`, so `||F(t+h)−F(t)||∞≤min(|h|/W,1)` (sharp for the single-mark ℓ∞ modulus). The exact per-offset ℓ₁ difference is `2(1−Σ_b min(F_o(t)_b,F_o(t+h)_b))`. Both inequalities are halved for a mass-normalized double grid. Do not ceiling the input to this interpolant if the desired property is continuous-time Lipschitzness.

The potential is `Φ(z)=½Σ_r β_r z_r²`, hence `Δp_r=β_r Δz_r`. With per-zone `β_q` constant across offsets and time (as in the core), an observable bound is

```
P_hard = max_q β_q Σ_{i:qᵢ=q} wᵢ 1{kᵢ>0},
P_hard(ε) = 1{ε>0} max_q β_q Σ_{i:qᵢ=q} wᵢ,
P_soft(ε) = min(ε/W,1) max_q β_q Σ_{i:qᵢ=q} wᵢ.
```

Each bounds `||Δp||∞` under its own assumptions. A smaller ℓ₁ jump does **not** imply a smaller ℓ∞ jump. The result is for the gradient in the matching oracle. Self-exclusion, clipping and two-coordinate summation in route tolls are additional maps, not identical to this price norm (with fixed own subtraction the nonnegative clipping is 1-Lipschitz and summing two coordinates costs at most a factor of two; changed own load requires its own bound).

## 2. Gradient → one-shot surrogate matching regret

Let `𝒳` be a finite **unchanged** set of feasible complete row assignments with corridor choices and private idles. No changed locks, task eligibility, horizon cuts, or ties resolved by changing the domain. Define `J_p(x)=C(x)+K(x)+〈p,Ax〉`; `C`, charge `K`, and footprints `A` are fixed for the price-only claim. Constant base-flow terms cancel. Let `x` minimize `J_p` and `y` minimize `J_{p'}`, solving the matching globally (choose the cheapest feasible corridor per row-column, then solve the rectangular distinct-column assignment). Put `E(x)=J_{p'}(x)−J_p(x)`. Adding and subtracting the perturbed objectives gives

```
0 ≤ J_p(y)−J_p(x) ≤ E(x)−E(y) ≤ osc_𝒳 E,
osc_𝒳 E = max_𝒳 E − min_𝒳 E.
```

The first bound is sharper than `2 sup|E|` and ignores any row-wise additive constant. The oscillation is computable by **two more** assignments when `E` is linear. For prices alone,

```
osc E ≤ diam₁(A𝒳) ||Δp||∞ ≤ 2B ||Δp||∞,
B = Σ_rows max_feasible_option ||A_option||₁.
```

The `B` factor is total footprint **mass**, not robot count except for unit mass per row. This is a sharp worst-case constant conditional on just `B`: one row with two disjoint unit-mass options, original costs `(0,2δ−η)` and error `(+δ,−δ)` switches and incurs `2δ−η`; this error can come from a hard one-mark boundary move. The oscillation bound cannot be improved uniformly knowing only the error vector: choose the two extreme-error assignments, nominal costs differing by oscillation minus η, and make other assignments prohibitively costly (the one-row example suffices for the class). Direct value sensitivity is instead `min E ≤ min J_{p'}−min J_p ≤ max E`, giving the sharp `B||Δp||∞` absolute bound. The **argmin itself** can jump; if the strict nominal gap exceeds oscillation it is unchanged. An approximate perturbed oracle with certificate `η_alg` adds at most `η_alg` to regret; wall-time cutoff by itself is not such a certificate.

**If the epoch recomputes footprints, ETA costs, or charges.** Use joint `E=Δ(C+K)+〈Δp,Ax〉+〈p',ΔAx〉`. Its oscillation is bounded by the sum of component oscillations (or by the sum over rows of the ranges of the complete per-option errors). The frozen logistic, Gaussian urgency term and clipped tardiness addend together are Lipschitz in *option delivery ETA* with constant `210/(4·3)+55/(5√e)+0.5`; use `2Σ_i L_C max_jk |ΔETA_ijk|` for the oscillation of direct ETA cost if move counts do not change. The local claims-price shift is not by itself a bound on these option ETA errors. The fixed-epoch Hessian/remainder in prior Theorem 1 is a different assertion: for Pass 1 and charged quadratic objective, the bound is `½Σ β_r(z−z₀)_r²` and the core's accepted candidate has no larger charged objective (up to acceptance tolerance). It is not a delivery bound and does not control perturbed-domain accept/reject flips.

## 3. Surrogate → actual delivery tardiness: required bridge

Define the common cohort `Q`, size `q`, containing the **same** tasks/deadlines for all comparisons. If matching uses idles or chooses a strict subset, specify a finite follow-up service policy and include its completion times for all remaining cohort jobs in the mapping; otherwise the following theorem does not apply to a cohort that changes with the assignment. Let `C_j(x,ξ)` be actual completion under policy `x` and a common disturbance realization `ξ`, and `c_j^0(x)` a nominal free-flow completion including necessary service. Suppose uniformly for candidates used in the comparison:

1. **Finite execution / bounded congestion.** `−e ≤ C_j−c_j^0 ≤ e+W_q`, where `e` bounds direct exogenous execution delay (can use `e=ετ` only if demonstrated) and `W_q` bounds additional waiting. Every job has a well-defined finite completion; these are not assumptions about collision avoidance alone.
2. **Calibration / commensurate costs.** `U(x)=Σ_j[c_j^0(x)−d_j]_+ = a J_p(x)+R(x)` with `a≥0` in delivery units per surrogate unit and a certified finite **residual oscillation** `ρ≥osc R` on the common domain. An offset in `R` is harmless. This is a quantitative assumption, not inferred from Pearson r or acceptable mean regression performance.
3. **Same disturbance for the counterfactual.** All quantities above apply to both decisions on that disturbance (or uniformly for a specified family). Nothing here estimates unsupported tails of an unbounded distribution.

The hinge is monotone and 1-Lipschitz. So `T(x)−U(x)∈[−qe,q(e+W_q)]`, `T=Σ_j[C_j−d_j]_+`. Therefore for the perturbed minimizer `y` and the nominal minimizer `x`, and also as a one-sided upper bound against any comparator in `𝒳` satisfying the bridge,

```
[T(y)−T(x)]_+ ≤ a·osc_𝒳 E + ρ + q(W_q+2e)
                ≤ 2a B P_hard(ετ) + ρ + q(W_q+2e)      (price-only).
```

For any comparator `v`, use `J_p(x)≤J_p(v)`, so `J_p(y)−J_p(v)≤osc E`. If reporting average cohort tardiness, divide both sides by `q`. This is a one-sided performance-loss theorem, not a bound on absolute signed differences or that all jobs are delivered by their deadlines. A sharper formulation bounds `osc(T−aJ_p)` directly if there is a structural certificate. A loose constant can be valid but uninformative: errors in the budget are worst-case simultaneous, the residual may dominate with deadline reward or optional work, `q` multiplies waiting even if very few jobs share a queue, and at nonzero jitter the hard price bound may be as large as a coherent jump of all marks. Neither good coefficient calibration nor the prior frozen theorem removes these terms.

**Constructive finite coupling example.** In a finite nonblocking wave, each job visits one selected corridor queue, nominal ready times sorted per queue independently for each matching, then nonpreemptive ordered service with no outages, at most `b≤q` jobs per queue and service ≤`s_max`. True ready times have ±`e` jitter, queue obeys fixed nominal order, downstream free-flow is bounded and unchanged. Iterating `start_i=max(ready_i,finish_{i−1})`, each earlier ready time is at most current ready time plus `2e`; hence `W_q=(b−1)s_max+2e` suffices. This includes head-of-line waiting under rank preservation. Actual FCFS without the order constraint can use the ready-time order instead, but a multi-stage system needs bounded blockers and service, finite traffic ahead, no starvation, and no cyclic waiting. For instance, one can impose an acyclic finite precedence graph and bound each completion by the longest chain of bounded processing/transfer/setup durations plus latest release; the resulting worst-case waiting can be much looser. For online recurrent simulation with changing feasible sets there is no automatic telescoping argument. One indefinitely blocked corridor gives infinite tardiness despite unchanged prices and zero matching regret; even with finite service, take unbounded nominal downstream work ignored by the surrogate to show why a finite **useful** calibration bound is necessary.

## 4. Numerical falsification

`run_p02_deepening.py` calls [the verifier](../../experiments/decoupled_v6/l3_l4_mesoteflow_theory/propagation.py): 3,600 seeded fixed-domain instances, exactly 600 each of random, near-boundary, coherent, near-tie, wide-jitter and zero-jitter cases; plus 50 approaching-sharpness witnesses. The chain uses exact linear-assignment oracles, integer-ceiled frozen-style keys, a separate soft-grid check, actual deterministic finite queue replay with common drift, and a uniform row-range bound on the calibration residual. Prices are abstract zone curvatures for the stress panel, not fitted quantities from OOD. Count violations with `1e−8` slack, compute exact observed/theoretical ratios in double arithmetic for every positive denominator, and report zero-denominator counts, mean, percentile, max and stratum in [result.json](DECOUPLED_V6_SUMMARY_MANIFEST.json). Exact bounds are analytic; floating point checks are regression tests, not a proof or real-factory validation. In particular a good worst-case reassignment witness and a loose average end-to-end bound can coexist.
