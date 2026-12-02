# MesoTE-Flow mathematical proof audit

Stage P2_2_THEORY_PROOF_AUDIT. The audited Full core has SHA-256 `c83df44d487bb1d74f5ddcf5c1b58e5e641721c3e33a2e1ec55e6d799dad5d29` from the P2_1B freeze. Algorithmic equalities and inequalities below use real arithmetic on a fixed epoch instance. The implementation uses binary floating point with comparison tolerance `10⁻⁹` and audit tolerance `10⁻⁷`. Candidate replacement tests strict improvement against the stored score minus the comparison tolerance. An expired matching call returns before installation and contributes no accepted epoch. [Frozen core](../mesoteflow_core.py) · [Freeze manifest](../MESOTEFLOW_FROZEN_SHA256.json)

## Theorem 1. First-order regret bound for mesoscopic multi-corridor convex shadow pricing

### Frozen finite decision space

Fix a matching call with integer tick `t` on a nonempty graph, ordered eligible agents `a ∈ I = {0,…,n−1}`, positive integer periods `p_a`, and ordered available tasks `j ∈ J = {0,…,m−1}` with distinct task identifiers. The call requires `n,m≥1` and finite epoch scores. The caller supplies a set of blocked cells and an incumbent binding per agent. Feasible old bindings are injective across agents. Every real option has a corridor index `k ∈ {0,1}`. The frozen graph excludes self-loops. Each real pair has up to two options. The primary concatenates the shortest pickup and delivery legs from the ordered BFS trees. For each leg, the alternate probes at most two primary edges, prioritizing edges incident to choke zones, then proximity to the middle and then index. The search excludes each probed edge in both directions, with a limit of primary length plus four moves. The overlap score counts alternate edges found in the primary in either direction, divided by primary move count. A probe must satisfy the current overlap cap, initialized at `0.8`, and a score at most `0.5` ends probing. The alternate option uses each leg's alternate when available and the primary leg otherwise. A pair with an unreachable leg has no option. [Corridor construction](../mesoteflow_core.py#L137-L158) · [Primary and alternate options](../mesoteflow_core.py#L221-L250)

Let `E` be the finite real options and `X_{a,j,k} ∈ {0,1}` for entries of `E`, with absent entries fixed at zero. The constraints are

```text
for every a:  Σ_{j∈J,k∈{0,1}} X_{a,j,k} ≤ 1,
for every j:  Σ_{a∈I,k∈{0,1}} X_{a,j,k} ≤ 1.
```

A row without a real selection takes its private idle column `m+a` at `k=0`. All other idle-row/corridor combinations have infinite cost. Idle contributes zero task cost and zero footprint. This extension is a bijection between the binary feasible set `𝒳` and choices with exactly one finite option in each row and no repeated column. It also allows the loss of an incumbent binding to be charged when a row goes idle.

The repaired reference `X̄` keeps each incumbent whose task column has a primary option. It uses the alternate only if the remembered preference is for that task, its pickup path contains the current agent cell, and the suffix from the first occurrence of that cell equals the current alternate pickup leg. Other rows use idle. `K(X̄)=0`. The reference is feasible by injectivity and private idles. On a row with a surviving incumbent, every other column costs the same switching charge `κ_a` from Theorem 2, and the incumbent column costs zero for either corridor. On a row with no surviving incumbent, every column costs zero. Thus `K(X)` sums the charges of the surviving bindings that change task column. [Reference and cost arrays](../mesoteflow_core.py#L519-L573)

### Frozen feature map and objective

The spatial map `q(c)` assigns each cell to exactly one zone. Chokes in supplied order claim themselves and their neighbors by first assignment. The next pass groups still-unassigned connected cells of degree at most two according to the graph iteration order and the frozen traversal. Each remaining cell `(x,y)` uses its `('area',(x//2,y//2))` zone. In first-encounter zone order, each zone owns two adjacent positions in the stride. Write `b(q)` for the first position, `S = 2·#zones` for the stride, `w = 3` for the width, and `O = (0,1)` for the two offsets. Define `r₀ = t mod lcm(w,p₀,…,p_{n−1})` and `s = t−r₀`. For an actual or predicted integer slot `u` the two keys are

```text
key(c,u,o) = floor((u − s + o)/3) · S + b(q(c)) + o,     o ∈ {0,1}.
```

Equivalently each feature is indexed by `(bucket integer, zone, offset)` and each offset indexes a shifted disjoint family of buckets. The two families overlap one another in time. The stored feature vector has `S·B` entries, with `B` equal to the larger of `floor((22+2·3+1)/3)+1 = 10` and `floor((r₀+22+1)/3)+1`. This includes the unused coordinates in the actual arrays. On every repeat of zone `q` and offset `o`, set `β_r = 3·(2 if q is a choke, else 1)/(3·2·cap(q))`, where `cap(q)=sqrt(|q|)` for an area and `1` otherwise. All entries are positive for a nonempty graph. [Zone construction and feature keys](../mesoteflow_core.py#L161-L211) · [Epoch coordinate range](../mesoteflow_core.py#L512-L536)

Define the projection of a weighted slot `(c,u,ω)` by adding `ω` to both keys. The base vector `z_base` is the sum of those projections for the input claims with `t < u ≤ t+22` and `c` in the geometry. Claims may include immutable prefixes and other vehicles' fixed claims. The owner identifier is immaterial to this sum. Each column `A_meso[:,a,j,k]` is the projection of the following deterministic multiset for the option's pickup and delivery paths.

1. In relative coordinates, the first leg starts at `r₀ + ceil(prefix_seconds − 10⁻⁹)`, the cutoff is `r₀ + 22`, and the dwell is `max(1,round(service_mean))` using Python rounding. The pickup weight is `1`, and the delivery weight is `0.55`.
2. The discrete arrival slots on a leg starting at `u₀` in these coordinates are `u₀ + ((−u₀) mod p_a) + 1 + p_a·(i−1)` for the `i`th move. The shift `s` is a multiple of every `p_a`, so the departure phase agrees in absolute coordinates. In continuous mode, relative arrivals add `ceil(τ_i−10⁻⁹)` to the leg start, where `τ_i` is the frozen `physical_arrivals` time. That routine splits a path into maximal same-heading runs. A run of length `ℓ` starts and ends at rest, uses `v_peak=min(1.5,sqrt(ℓ·1.0))`, ramps of length `v_peak²/(2·1.0)`, and total time `2v_peak/1.0 + (ℓ−2·ramp)/v_peak`. At an internal node at distance `x` it uses `sqrt(2x/1.0)` on acceleration, `total−sqrt(2(ℓ−x)/1.0)` on deceleration, and `v_peak/1.0+(x−ramp)/v_peak` on cruise. The terminal node uses total time. It rounds each within-run time by `R(y)=0.1·ceil((y−10⁻⁹)/0.1)` and adds the preceding runs' accumulated rounded terminal times. The grid pitch is `1.5 m`.
3. From a previous node/time `(c,u)` to a next node/time `(c',u')`, emit the previous node for integer slots `u < v < u'` up to the cutoff and the next node at `u'` if that arrival is within the cutoff. Stop stepping along the leg at the first arrival at or after the cutoff. Emit the final processed node on the next dwell slots up to the cutoff. A zero-move leg follows the same dwell rule from its starting node. Start the second leg at the final processed arrival plus dwell, provided that time is strictly before the cutoff. Convert each emitted relative slot to an absolute slot by adding `s` before applying `key`.

The arrays coalesce repeated indices by addition, so, coordinate by coordinate,

```text
z_r(X) = (z_base)_r + Σ_{(a,j,k)∈E} (A_meso)_{r,a,j,k} X_{a,j,k}.
```

At an epoch all coefficients of this affine map are fixed, including `z_base`. Let `c_{a,j,k}` be the frozen `task_cost` evaluated at the option's `_eta`. Explicitly, for move counts `d_P,d_D` and slack `σ=due−ETA`,

```text
c = −150 − 210·s_on − 55·exp(−0.5·((σ−2.5)/5)²)
    + 3.75·d_P + 1.25·d_D + 0.5·min(30,max(0,−σ)).
s_on = 1/(1+exp(−min(700,b))) for b≥0,
       exp(b)/(1+exp(b)) for b<0, where b=(σ+0.5)/3.
```

In Full, the nominal leg durations `e,l` are `phase_distance` in discrete and the terminal `physical_arrivals` duration in continuous. The loaded-leg clock starts at `t+round(e+service_mean)`. The empty estimate is `(prefix_seconds+e)·empty_stretch`. Continuous mode takes its maximum with the observed mean ACK for a new binding or the agent's `pending_ack` estimate for the same binding. The final ETA is `t + empty_estimate + l·loaded_stretch + 2·service_mean`. The online estimates are fixed inputs to this epoch's minimization. The service estimator averages the last eight durations with a minimum of four, and uses prior `1` otherwise. A leg stretch is the observed sum of actual durations plus the prior divided by the nominal sum plus the same prior, capped then floored by its density factor. Discrete uses prior `32`, cap `1.35`, and floor `1+min(0.35,1.8·active/|V|)·scale` with pickup scale `1` and delivery scale `0.6`. Continuous uses prior `2·run_time(4·1.5)=11 s`, cap `3`, and floor `1`. The prior uses two nominal straight legs of length `6 m`, each starting and ending at rest with nominal time `5.5 s`. [Footprints and estimators](../mesoteflow_core.py#L252-L392) · [Cost and ETA](../mesoteflow_core.py#L467-L502)

Use the notation `C(X)=Σ c_{a,j,k}X_{a,j,k}`, `G(z)=½Σ_r β_r z_r²`, `F(X)=C(X)+G(z(X))`, `H(X)=F(X)+K(X)`, and `z₀=z(X̄)`. The stored `objective` is `F`. The oracle and acceptance use `K` in addition.

### Convexity, sharp smoothness and regret

For any two real feature vectors `z,z'`, write `d=z'−z`. Expanding each square gives

```text
∇G(z) = diag(β)z,      ∇²G = diag(β),
G(z') − G(z) − ⟨∇G(z),d⟩ = ½Σ_r β_r d_r².                      (1)
```

Every `β_r>0`, so the Hessian is positive definite on the feature space and `G` is convex. Equation (1) is the requested feature-weighted upper bound with equality for every pair. Further,

```text
‖∇G(z')−∇G(z)‖₂² = Σ_r β_r²d_r² ≤ (max_r β_r)²‖d‖₂².
```

A coordinate vector on any maximal-curvature entry attains equality for distinct vectors, proving `L_meso=max_r β_r` is the least Euclidean Lipschitz constant on the ambient feature space. Repetition of the stored stride leaves the maximum unchanged. Composing with the affine map preserves convexity on the continuous extension of `𝒳`.

For a fixed reference `z_ref`, the frozen oracle minimizes `C(X)+K(X)+⟨∇G(z_ref),z(X)⟩` over `𝒳`. Indeed the base dot product is constant, the price of an option is the dot product with its footprint, and the charge for a fixed row and column is independent of corridor. Replacing each row-column coefficient by its minimum over the available corridors preserves the linear minimum, and a minimizing corridor can be recovered independently for every chosen edge. The rectangular linear assignment selects distinct columns, including private idles, with all rows assigned. Thus it is an integer linear minimizer. Ties may select any minimizing assignment.

Let `X⁽⁰⁾` be the oracle output with `z_ref=z₀`. For any integer comparator `Y∈𝒳`, define `d_X=z(X)−z₀` and `Q(d)=½Σ_r β_r d_r²`. Subtract the two exact expansions (1) at the common reference.

```text
H(X⁽⁰⁾) − H(Y)
  = C(X⁽⁰⁾)+K(X⁽⁰⁾)+⟨∇G(z₀),d_{X⁽⁰⁾}⟩
    −[C(Y)+K(Y)+⟨∇G(z₀),d_Y⟩] + Q(d_{X⁽⁰⁾}) − Q(d_Y)
  ≤ Q(d_{X⁽⁰⁾}) − Q(d_Y)
  ≤ Q(d_{X⁽⁰⁾})
  ≤ (L_meso/2)‖z(X⁽⁰⁾)−z₀‖₂².                              (2)
```

The first inequality is oracle optimality, the second uses `Q(d_Y)≥0`, and the final inequality uses `β_r≤L_meso` on each squared coordinate. A minimizer `X*_H` exists since `𝒳` is finite and nonempty. Substituting `Y=X*_H` gives nonnegative regret and the frozen Pass-1 bound. For the minimizer `X*_F` of the uncharged objective, the exact implication is

```text
F(X⁽⁰⁾)−F(X*_F) ≤ Q(d_{X⁽⁰⁾})−Q(d_{X*_F})+K(X*_F)−K(X⁽⁰⁾). (3)
```

The requested uncharged bound follows whenever `K(X*_F)≤K(X⁽⁰⁾)`, including when all charges vanish, for instance at an epoch with only unbound agents. The upper bound can fail with Full hysteresis. For a single discrete agent at `(0,0)` on the two-cell line with neighbor `(1,0)`, take tick `0`, period `1`, progress `0`, no claims, both pickups at `(0,0)`, both drop-offs at `(1,0)`, and old and new due times `6` and `7`. Both options have identical predicted footprint, each is much cheaper than idle, and the new task is cheaper than the old task by a strictly positive amount less than `12`. These facts follow by substitution into `task_cost` with ETA `3.21` for one active agent and the default observations. The `12` fee preserves the incumbent in Pass 1, giving `Q(d_{X⁽⁰⁾})=0` and strictly positive uncharged regret. The executable audit checks this witness with the actual frozen oracle. [Oracle, candidate scoring and local smoothness audit](../mesoteflow_core.py#L582-L626)

### Acceptance over the two priced passes

Pass 2 sets `z_ref=(1−0.5)z₀+0.5z(X⁽⁰⁾)` and obtains the second integer candidate `X⁽¹⁾`. The averaged load is a reference in feature space. The matching installed on a completed call is one of `{X̄,X⁽⁰⁾,X⁽¹⁾}`. The running best starts at `H(X̄)=F(X̄)` and replaces it only if a candidate's score is smaller by more than `10⁻⁹`. Each replacement decreases the running score, which proves

```text
F(X_acc)+K(X_acc) ≤ F(X̄).                                      (4)
```

The tolerance can preserve the earlier candidate when another is better by at most `10⁻⁹` in the exact-arithmetic selection rule. For two comparisons, a final score at most `10⁻⁹` above the exact minimum follows by considering the step that first considered any minimizer. In particular, the exact non-increase (4) does not incur a per-epoch tolerance term. [Acceptance and cutoff](../mesoteflow_core.py#L605-L645)

### Timing jitter at the frozen bucket resolution

Fix the epoch, curvature, spatial cell, and weight `ω>0` of one occupancy mark. Assume its original and realized timestamps stay inside the forecast and quantize to integer slots `u,u+d`. A bound `|δτ|≤Δ_max` on a real timestamp implies `|d|≤ceil(Δ_max)` for a common ceiling or floor quantizer. With intrinsically discrete jitter `|d|≤floor(Δ_max)` holds. Define `q_d` as the number of offsets whose bucket index changes. For each offset retained, the occupancy contribution stays at the same feature key. For each changed offset, one coordinate loses `ω` and another gains `ω`. The two families have disjoint coordinates and the same zone curvature `β`. Because the price is linear in the load, this holds with any fixed background and gives

```text
‖Δ∇G_meso‖₂² = 2 q_d β²ω²,
‖∇G_meso from the unshifted mark‖₂² = 2β²ω².
```

A Dirac pixel prices each cell-slot separately. With any positive common curvature `β_D` for the two involved pixels, a nonzero shift has squared price error `2β_D²ω²` and unshifted mark norm squared `β_D²ω²`. Therefore, for `d≠0`, the relative gradient-error magnitude for the bucketed mark divided by that of the Dirac mark is `sqrt(q_d/2)`. With `d=±1`, crossing times for the two offset families have distinct residues, so `q_d≤1` and the ratio is at most `1/sqrt(2)`. For a uniform timing phase on the three residues and fixed nonzero `d`, each family changes index on a fraction `min(|d|/3,1)` of phases. By linearity of expectation, the phase-averaged squared relative error divided by the Dirac squared relative error is `min(|d|/3,1)`. This also bounds the phase-averaged ratio by `min(ceil(Δ_max)/3,1)` when the conditional phase is uniform for the realized step. The two retained channels can thus distinguish a one-boundary crossing from wholesale pixel relocation.

Both offsets can change even for `|d|=2`, for example from relative slot `1` to `3`, so their relative errors can equal the Dirac relative error. Absolute errors depend on curvature calibration. Multiple marks can add coherently in a spatial zone. For example, shift six unit marks at six distinct cells of a single aisle from relative slot `2` to `3`. Exactly one offset changes. The aisle curvature `0.5` produces two price changes of magnitude `3`, with squared norm `18`; six independent unit-curvature Dirac pixel pairs give squared norm `12`. Consequently, universal absolute or strict worst-case improvement for arbitrary loads is false. The bounded jitter alone provides neither a uniform phase distribution nor a real-time Lipschitz estimate at hard bucket boundaries. Forecast clipping can insert or delete marks and lies outside the one-mark comparison. For multiple in-window marks the triangle inequality bounds the joint absolute error by the sum of their absolute errors. [Feature weighting and keys](../mesoteflow_core.py#L181-L211)

## Theorem 2. Amortized voluntary commitment churn under progress, braking and ACK penalties

### Epoch semantics and fees

VDA 5050 v3.0.0 defines the Base as the prefix of released nodes and edges, and the Horizon as the unreleased suffix. The Base is locked against ordinary order updates, and the Horizon can be edited or deleted by such an update. The standard provides a separate `cancelOrder` instant action. In the frozen execution model the Base comprises released waypoints that are retained in order until executed, including issued waypoints awaiting ACK. The Horizon is the tentative, revocable suffix. The continuous adapter starts eligible dispatch agents at the tail of their current Base, passes committed-prefix time, and supplies fixed Base claims for projection within the forecast, also retaining Horizon claims for ineligible robots. Service and loaded custody are outside the revocable dispatch set, as are assigned robots within the docking lock. Shared hard admission decides which proposed Horizon waypoints are released. A task-switch cancellation may brake and wait for ACK while the old Base remains in the issued ledger. The partition and ledger invariant describe the simulator's operating contract for the audited run. [R2 adapter](../p2_1_unify_dev/run_dev.py#L64-L93) · [Continuous claims](../p2_1_unify_dev/run_dev.py#L224-L269) · [Execution ledger](../../project_goal_stage2_continuous_kinematics/run_continuous_kinematics.py#L468-L531) · [VDA 5050 v3.0.0, §§ 6.1.1–6.1.3](https://github.com/VDA5050/VDA5050/blob/3.0.0/VDA5050_EN.md#61-orders)

Index the completed matching epochs by `t=1,…,T`, with epoch-specific objective `f_t=F_t` from Theorem 1. Reconstruct `X̄_t` from the current state. A former binding absent from the available columns or lacking its primary corridor is mandatory-repaired to its private idle option and contributes zero switching charge. New work for a previously idle row and a corridor change within a task column cost zero. Let `B_t` be the agents with a surviving real incumbent whose accepting column differs from its incumbent column. These are the charged voluntary binding breaks. Continuous task-switch events include mandatory repairs, and other `reroute` cancellations arise outside the assignment charge. The result below bounds the voluntary subset of dispatch-induced braking cancellations. [Repair and switch accounting](../mesoteflow_core.py#L560-L573) · [Accepted counters](../mesoteflow_core.py#L631-L645) · [Continuous cancellation check](../p2_1b_route_hyst_dev/run_route_dev.py#L70-L85)

For a broken binding `i` in Full, use progress `p_i`, speed `v_i∈[0,v_max]`, and the acknowledgement estimate `τ̂=(4·1+Σ_{observed, last 32} latency)/(4+#observed)`, in seconds. The continuous charge is exactly

```text
κ_i = 12 + 25·max(0,min(1,p_i)) + κ_phys(v_i,τ̂),
κ_phys(v,τ̂) = (3.75·v_max/pitch)·(max(R(v/a_max),τ̂)+v/a_max),
d_brake(v) = v²/(2a_max),   a_max=1 m/s²,   v_max=pitch=1.5 numerically,
R(y)=0.1·ceil((y−10⁻⁹)/0.1).
```

Here `v_max` is measured in m/s and `pitch` in m. The estimator consumes ACKs observed by the decision time. For Full discrete, `κ_phys=0`. Since ACK delays, speed and clamped progress are nonnegative, `κ_i≥κ_min+κ_phys>0` with `κ_min=12` in both Full modes. The keep charge is zero. Ablations that zero a component still have the acceptance property with their own `K`, and the Full positive floors require their corresponding enabled components. [Penalty functions and parameters](../mesoteflow_core.py#L17-L127) · [ACK estimator](../mesoteflow_core.py#L324-L357)

### Telescoping with zero slack

Let `X_t` be the accepted matching at epoch `t`. Write `C_t^break=Σ_{i∈B_t}κ_i=K_t(X_t)`. From (4), the accepted value plus the charge is at most the repaired incumbent value. Let `f_0(X_0)` denote the initial reference score. Under frozen audit initialization it is `f_1(X̄_1)`. Any chosen other initial score uses its own first drift term. Then

```text
C_t^break ≤ f_t(X̄_t)−f_t(X_t)
          = f_{t−1}(X_{t−1})−f_t(X_t)
            + f_t(X̄_t)−f_{t−1}(X_{t−1})
          ≤ f_{t−1}(X_{t−1})−f_t(X_t)
            + [f_t(X̄_t)−f_{t−1}(X_{t−1})]_+.
```

The identity only compares two scalar values across epochs, so changes in tasks, eligibility, claims, traffic, estimator state and repairs can change the domain. For any real `x`, `[x]_+=max(x,0)≥x`. Summing cancels each intermediate accepted value and yields

```text
Σ_{t=1}^T Σ_{i∈B_t}κ_i ≤ D_T,
D_T = f_0(X_0)−f_T(X_T)+Σ_{t=1}^T [f_t(X̄_t)−f_{t−1}(X_{t−1})]_+.
```

The proof has `ε_t=0`. With the frozen initial reference the first positive-part term is zero. `Audit.accept` adds each subsequent positive drift against the previously accepted value, stores the new uncharged value, sums the paid charge, and records a lower bound from progress floor plus actual physical charge. A cutoff epoch leaves its change to the next completed epoch's comparison. `Audit.summary` checks the aggregate with floating audit tolerance. [Audit accumulator](../mesoteflow_core.py#L407-L441)

### Braking corollary and the exact frozen coefficient

Let `c_b=4·3.75/1.5=10` in objective units per meter, the coefficient used by `Audit.summary`. Define `b=v/a_max`, `q=3.75·v_max/pitch`, and `ε=10⁻⁹`. The inequality `κ_phys≥c_b·d_brake(v)` is equivalent to `max(R(b),τ̂)+b≥2b·v/v_max`. The clock rounder guarantees `R(b)≥b−ε`, and the max is nonnegative. For `v≤v_max/2`, the left side is at least `b`, which already proves the bound. For `0.75<v≤1.4+ε` in the frozen units, `2b·(1−v/v_max)≥2·0.75·(1−(1.4+ε)/1.5)>ε`, so `2b−ε≥2b·v/v_max`. For `1.4+ε<v≤1.5`, the ceiling gives `R(b)≥1.5≥b`, and `2b≥2b·v/v_max`. The cases cover the capped speed range and incorporate the rounder's tolerance. Equality in the physical-distance bound is possible at `v=v_max` when `τ̂≤1.5 s`.

Let `M_t` be the moving subset of `B_t`. For any coefficient `c_b>0` satisfying `κ_phys≥c_b·v_i²/(2a_max)` on that subset, summing the per-break floors and applying the telescoping bound gives

```text
κ_min Σ_t |B_t| + (c_b/(2a_max)) Σ_t Σ_{i∈M_t} v_i² ≤ D_T.
```

In particular the summed modeled braking distance of the voluntary moving cancellations is at most `D_T/c_b`. For any specified threshold `v_floor>0`, their count with speed at least `v_floor` is at most `D_T/(κ_min+c_b·v_floor²/(2a_max))`. The count of all voluntary cancellations, moving or stationary, is at most `D_T/κ_min`. Each conclusion uses nonnegative fees for all excluded breaks. The braking distance in the bound is the kinematic stopping-distance accounting at cancellation speed. [Distance and fee](../mesoteflow_core.py#L103-L127) · [Braking audit](../mesoteflow_core.py#L432-L441)

### Corollary. Route-level VDA 5050 braking hysteresis

Consider a continuous replanning call with the guard enabled, an unchanged task binding, and a nonempty incumbent Horizon. Replay the stored waypoints and their preceding integer waits from the current Base tail and its projected departure slot. The replay is feasible for this guard if the stopped-release check passes, the start differs from the goal, each move follows a non-self edge and never leaves the goal, the wait and move arrival slots and reverse-edge departures are clear of other owners, the endpoint has a finite free-space distance to the goal, and elapsed replay time is at most `12` slots. The adapter flags the stopped-release check when a prior release was blocked, the Base is empty, speed is at most `10⁻⁹ m/s`, and another robot currently owns the next waypoint. Write `P̄` for a feasible replay and `P` for a nonempty timed candidate path returned by the preceding router. [Frozen replay and guard](../mesoteflow_core.py#L672-L725) · [Continuous adapter](../p2_1b_route_hyst_dev/run_route_dev.py#L30-L52)

For a path `Q=((c₀,u₀),…,(c_ℓ,u_ℓ))`, define its score and the route charge by

```text
S(Q) = u_ℓ − u₀ + d_free(c_ℓ,g) + Σ_{i=1}^ℓ min(0.9, raw_toll(c_i,u_i)),
κ_route(v,τ̂) = κ_phys(v,τ̂)/3.75
              = (v_max/pitch)·(max(R(v/a_max),τ̂) + v/a_max).
```

The toll sum uses all represented slots after the start, including waits, with missing tolls set to zero. The tail distance is the unpriced free-space move count, expressed in nominal router slots. The frozen `v_max/pitch` is one cruise cell per second, matching the one-second routing slot. Let `W(Q)` list the move destinations produced by `pack_path` after dropping waits from the geometry comparison. For a candidate whose waypoint list fails to preserve the entire `W(P̄)` as a prefix, the guard returns `P` if and only if `W(P)` is nonempty and `S(P̄)−S(P)>κ_route+10⁻⁹`. In particular, any such approved diversion satisfies

```text
S(P) + κ_route + 10⁻⁹ < S(P̄),
κ_route ≥ (10/3.75)·d_brake(v) = (8/3)·d_brake(v).
```

The first inequality follows by rearranging the strict branch condition. The second divides the dispatch physical floor by the positive pickup move cost. At rest `κ_route=(v_max/pitch)·τ̂`, which is positive under the frozen ACK prior. The simulator uses the same prefix test when installing a Horizon and issues a `reroute` cancellation for a published shortening or divergence of the still-present incumbent. A candidate with unchanged waypoints requires a strictly better score, and a proper extension preserving the entire prefix passes without a score test. Both are ordinary updates if they change the stored Horizon and publication is eligible. With a feasible replay, a missing candidate or a failed charge test retains the replay. Infeasible replays, changed bindings, empty incumbents, and disabled guards pass the candidate through. These cases establish the local result by exhaustion of the branch conditions. [Frozen scoring](../mesoteflow_core.py#L130-L134) · [Toll cap](../../project_goal_research_phase_r1/r1_shadow_pricing/routing.py#L132-L140) · [Waypoint packing](../../project_goal_stage2_continuous_kinematics/run_continuous_kinematics.py#L246-L254) · [Simulator installation](../../project_goal_stage2_continuous_kinematics/run_continuous_kinematics.py#L449-L464)

The inequality applies to guarded diversions evaluated under one set of prices and reservations. Proper extensions can increase `S`, and repairs and forecast changes can change the reference. The dispatch budget `D_T` therefore covers the charged binding breaks from Theorem 2. Aggregate reroute counts also include decisions outside this corollary. The simulator's cancellation classification governs the reported VDA events. [P2_1B model and results](../p2_1b_route_hyst_dev/report.md#L13-L19)

## Proposition 3. Exact phase-aware admissible heuristic under a gated clock

Fix an agent with integer period `p≥1` at grid node `v` at integer time `t`, target `g`, and cardinal unit-edge moves. Departures can move to a neighboring node only on transitions `u→u+1` with `u mod p=0`. Waiting is allowed if the next node-slot is clear. Reservations can block a vertex at arrival or a reverse-edge crossing at departure. They can also reject a terminal node-slot if a mandatory forced wait there cannot be held. Let `d(v,g)` be the static minimum move count in the routing graph. A Manhattan lower bound can replace `d` on a cardinal grid. The core uses this clock on move counts in `phase_distance`; the R2 shared discrete router evaluates it on a static BFS distance. [Frozen phase clock](../mesoteflow_core.py#L95-L96) · [Shared R2 router](../../project_goal_research_phase_r1/r1_shadow_pricing/routing.py#L44-L105)

For `d=d(v,g)>0`, write `r=(−t) mod p`, the least nonnegative integer such that `t+r` is a legal departure. A successful route must perform at least `d` moves. Its first departure is no earlier than `t+r`, and consecutive departure times having residue zero differ by at least `p`. Hence its `d`th move lands no earlier than `t+r+1+p(d−1)`. With `d=0` the zero lower bound follows from nonnegative time. Thus

```text
h_exact(v,t,g;p) = 0                          if d=0,
                   ((−t) mod p)+1+p(d−1)      if d>0.
```

For disconnected nodes the goal is unreachable on the static graph; the router reports no path in its ordinary static-domain case. For connected nodes, the reservation-free lower bound with static `d` is attained by waiting to the first gate and traversing a shortest static path on consecutive gates. This proves exactness for the relaxed arrival-time problem. With reservations and terminal checks, all successful paths continue to obey the move-count and clock arguments. Nonnegative tolls and any charged hold time can only increase their cost. If a generalized terminal condition requires holding all forced slots through the next legal departure sample, it checks offsets `1,…,((−u) mod p)` after arrival at `u`. If those slots are charged, the earliest possible completion with a static shortest path is `t+h_exact+((−(t+h_exact)) mod p)` in the reservation-free model. This expression is a lower bound with reservations since rounding an arrival time up to the next gate is nondecreasing. The router's elapsed path score uses the arrival time and checks terminal occupancy as a feasibility constraint.

For R2 periods `p=1,2`, the shared guard `period == 1 or tick % 2 == 0 or next_slot_clear` is exactly the generalized forced-slot test. The source's `reserve_plan` also attempts to reserve two extra terminal slots via `setdefault`. This ledger operation is distinct from the forced-wait gate. The general-period formula for `h_exact` remains valid for any positive integer period. The shared guard is parity-specific and cannot certify holds for arbitrary periods. For example, with period `3` at arrival time `2`, a blocked slot at `3` must prevent a full terminal hold, whereas the parity guard accepts time `2`. Earlier C0-28 uses Manhattan distance with the same phase expression, and its search has no terminal-hold gate. [Shared terminal test and reservations](../../project_goal_research_phase_r1/r1_shadow_pricing/routing.py#L53-L59) · [Reservation insertion](../../project_goal_research_phase_r1/r1_shadow_pricing/routing.py#L196-L204) · [C0-28 phase search](../../project_goal_exact_phase_hetero_dev_28/run_c028.py#L53-L117)

The legacy `p·d` expression overestimates when the first departure is already enabled and `p>1`, even after a single move if scoring is by arrival. A parity example has a single unobstructed edge, `t=0,p=2`. Arrival is at time `1`, forced hold occupies the goal at time `2` if clear, and the arrival heuristic is exactly `1`. The proposition concerns successful goal arrival. A window-end prefix carries a heuristic estimate for later continuation. Returned prefixes, wall-clock cutoffs, and pruning goal arrivals that fail terminal clearance are properties of the bounded router outside the lower-bound conclusion.

## Reproducible verification

The verifier checks the frozen core, shared router, continuous adapter and execution-source digests, along with the unified parameter block and route constants. Deterministic Horizon controls exercise the frozen route guard with the simulator's waypoint packer and the shared capped price view. They cover the strict floating-point boundary, shortening, divergence, retiming, a score-increasing extension, reservation and replay failures, observed ACK changes and policy bypasses. It uses 20 independent synthetic seed clusters with 100 dispatch instances, 25 churn sequences and 25 routing grids per cluster. The dispatch audit observes both frozen oracle outputs, independently projects the returned corridors and fixed claims, and enumerates all integer assignments to obtain the charged and uncharged optima. The numerical comparison uses the frozen absolute audit tolerance, so the exhaustive search is combinatorially exact and its scores use floating arithmetic. The churn sequences inject task-release jitter, delayed observed ACKs, varied service, task withdrawals and speed boundary cases. They replay the frozen match and independently accumulate fees and drift, with synthetic Base claims supplied as inputs. The routing audit uses an independent breadth-first search in space-time with node and edge reservations and mandatory terminal holds. After the last finite reservation, the search deduplicates states by cell and clock phase, making unreachable cases decidable without a fixed time truncation. Descriptive diagnostics include bound tightness. Exploratory paired seed-level comparisons use exact Wilcoxon signed ranks with zero removal and tied midranks, Holm–Bonferroni correction, and 10,000 seed-cluster bootstrap resamples for pointwise 95% intervals. [Verifier](verify_theorems_numerically.py) · [Results](audit_result.json)

## Mathematical honesty note

The two-pass damped pricing scheme is an anytime receding-horizon descent operator with an exact single-epoch integer regret bound for the charged objective, exact accepted-epoch non-increase, and an episode-wide voluntary churn bound with explicit drift. Its mathematical scope excludes an infinite-horizon competitive ratio against an offline clairvoyant oracle, a hard RTOS worst-case execution-time proof, and a numerical confirmation-performance inference. The audit exercises finite synthetic instances and exposes where the proposed uncharged regret and universal timing-jitter claims exceed the frozen implementation's guarantees. [Executable verifier](verify_theorems_numerically.py) · [Machine-readable results](audit_result.json)
