# L3 Confirmatory Study | Recovering capacity without a network-wide drain

On 30 paired OOD seeds at **200 AGVs**, equally weighting the 3-, 6-, and 9-zone networks at \(A=12\), `StateDependent_LiveMaxFlow` completed **405.6 trips versus 272.1** for `GlobalDrain_Guard`, cut minority right-censoring by **10.38 percentage points**, and reduced the observed minority maximum wait by **36.42 slots**. `LocalZone_Escalation_Guard` recovered **67.3%** of the capacity lost to global drain and also reduced minority censoring. Both have a finite conflict-rank admission bound. The finite-buffer learning result was different: SMDP beat Myopic MaxPressure, did not resolve its difference from spillback-aware OR, and lost to online CMA-ES on the pre-registered throughput endpoint.

[Theory](THEORY_LOCAL_LIVENESS_CAPACITY.md) · [Frozen protocol](../../experiments/confirmatory_v7/l3_liveness_capacity/protocol.md) · [Results and paired seed data](CONFIRMATORY_V7_SUMMARY_MANIFEST.json) · [Nine-panel Pareto chart](l3_liveness_pareto.svg) · [Runner](../../experiments/confirmatory_v7/l3_liveness_capacity/run_v7_p04.py)

## I. Liveness and capacity

The v1.8 study measured a **−38.4%** capacity tax (257.5→158.6 trips, \(N=200, Z=3, A=12\)) and minority right-censoring of 69.9%→53.2%. The new study uses fresh OOD seeds, spatially concentrated demand, bounded faults and a coupled bidirectional ring. The old controller is implemented by its static escrow, batch objective, and global oldest-head drain rule. The comparison is **against that matched rule on the new workloads**, not against the historical counts. Here the corresponding \(Z=3\) tax is **−36.5%** (242.9→154.2); pooled it is **−32.5%** (403.3→272.1). Pooled global drain raised realized-cohort censoring relative to unbounded escrow, although it lowered censoring for initially released requests. Faster policies can release more requests before the horizon, so realized-cohort censoring is not a fixed-demand estimate of a causal waiting-time effect.

### Pre-registered primary family (Holm \(m=4\))

Differences are new controller minus global drain, at \(N=200,A=12\). Each seed contributes a difference after equal weighting of the three topologies. CIs are 95% paired percentile seed-cluster bootstrap intervals (10,000 resamples); signed-rank p-values are exact two-sided with zeros dropped and tied absolute differences midranked. H2 is supported only when both endpoints improve; its family p-value is the larger of its two exact p-values.

| ID | Contrast and endpoint | Paired mean Δ [95% CI] | Exact p | Holm p |
|---|---|---:|---:|---:|
| H1 | Temporal − Global: completed trips | **+133.50 [+128.52, +138.79]** | 1.86×10⁻⁹ | 7.45×10⁻⁹ |
| H2 | Temporal − Global: minority right-censor share | **−10.38 pp [−12.01, −8.62]** | 1.86×10⁻⁹ | 7.45×10⁻⁹ (joint) |
| H2 | Temporal − Global: max observed minority wait | **−36.42 slots [−42.69, −30.71]** | 1.86×10⁻⁹ | same joint test |
| H3 | Local − Global: completed trips | **+88.23 [+84.11, +92.53]** | 1.86×10⁻⁹ | 7.45×10⁻⁹ |
| H4 | Local − Global: minority right-censor share | **−8.12 pp [−9.74, −6.37]** | 1.30×10⁻⁸ | 1.30×10⁻⁸ |

All four hypotheses met their pre-registered criteria. Exploratory only: Local's observed maximum minority wait was **24.86 slots shorter** [−29.52, −20.36]. The observed maximum includes realized admission waits and lower bounds on those still waiting at slot 360; it is not a maximum eventual wait or a percentile of admitted-only waits. All of the original finite-threshold requests were followed through actual admission in a separate no-new-releases audit; that follow-up is not used in the throughput or censoring endpoints.

### Capacity recovery and limits — descriptive

Means at \(N=200\) across the three topologies; finite thresholds are \(A=12\).

| Controller | Trips | Minority trips | Minority censoring | Mean of observed minority maxima (slots) | Initial-cohort minority censoring |
|---|---:|---:|---:|---:|---:|
| Escrow, unbounded | 403.3 | 91.0 | 35.94% | 284.47 | 15.91% |
| Global drain | 272.1 | 67.4 | 38.74% | 298.28 | 10.30% |
| Local escalation | 360.4 | 90.6 | 30.61% | 273.42 | 3.16% |
| Temporal LiveMaxFlow | 405.6 | 100.8 | 28.36% | 261.86 | 1.82% |
| Banker safe state only | 488.2 | 73.2 | 56.06% | 337.43 | 41.95% |

| Zones | Unbounded static escrow | Global | Local | Temporal | Loss recovered (Local / Temporal) |
|---:|---:|---:|---:|---:|---:|
| 3 | 242.9 | 154.2 | 213.0 | 249.7 | 66.3% / 107.7% |
| 6 | 410.4 | 284.5 | 366.1 | 411.7 | 64.8% / 101.0% |
| 9 | 556.7 | 377.7 | 502.0 | 555.5 | 69.4% / 99.3% |
| Pooled | 403.3 | 272.1 | 360.4 | 405.6 | **67.3% / 101.8%** |

Recovery divides the trips regained over global drain by the same-panel loss relative to *static* unbounded escrow; >100% is a point estimate, not a test of superiority against that comparator. Against **its own** no-aging temporal control (426.5 trips, 36.48% minority censoring), temporal \(A=12\) still cost **4.9%** of throughput. Banker was faster still in this pooled panel but had no finite queued wait bound. At \(Z=3\), all two-zone routes intersect, so Local's gain cannot be attributed to spatial separation. It also changes arbitration: it holds selected targets for fixed frames and can resume ordinary admission after their grants. At \(N=200,A=12\), global drain froze all traffic for 272.8 of 360 slots on average; the temporal policy admitted an average of **91.7** routes overlapping a still-blocked protected support per episode by keeping their timed reservations compatible. This is a mechanism check, not an isolated causal decomposition.

### Full threshold sweep and Pareto frontier — exploratory

The [chart](l3_liveness_pareto.svg) displays all **153** policy/threshold means across nine \((N,Z)\) cells. Points carry the threshold and maximum wait as hover text; coincident aliases can overlap. [The data](CONFIRMATORY_V7_SUMMARY_MANIFEST.json), key `frontier`, retain every row, with separate nondominance flags for throughput/censoring and throughput/censoring/max observed wait. \(A\in\{6,12,24,48,\infty\}\); Global/Local at infinity are the no-age static escrow alias, while Temporal at infinity still uses a temporal ledger. Banker has no threshold. The table lists the **complete observed three-objective frontier** in each cell. Every cell includes Banker without a bound; all other nondominated points are Temporal. Entries in parentheses join the 3D frontier only, not the 2D one. These are seed-mean frontiers, not statistical dominance tests, certified efficiency boundaries, or a basis for retuning the primary threshold.

| Fleet \(N\) | \(Z=3\): Temporal \(A\) | \(Z=6\): Temporal \(A\) | \(Z=9\): Temporal \(A\) |
|---:|---|---|---|
| 50 | (12), 24, 48 | (12), 24, 48 | 12, (24), 48, ∞ |
| 100 | 6, 24, 48, (∞) | 24, 48, (∞) | 12, 24, 48 |
| 200 | 12, 24, (48), ∞ | 6, (24), 48, ∞ | 12, 48, ∞ |

### What the guarantees cover

- **Safety (discrete only):** time-stamped model decisions respect physical footprint and direction capacity, with independent recomputation of ownership and the relevant escrow ledger. Private accessible bays, service execution and atomic transfer boundaries are assumptions, not outputs of geometry planning. The gate kernel separately asserts capacity and flow conservation.
- **Liveness:** for both new guards, \(W\le A+14J_z+26\), where \(J_z\) counts older pending requests that directly overlap either endpoint. The 14-slot frame is derived from heterogeneous legs and the budget of at most one 3-slot total fault per trip. Static local drain blocks only intersecting claims when a target does not fit. A batch disjoint from the protected routes loses no feasible admission slots to this restriction at the same state. Temporal escrow books a feasible deadline admission and allows new claims that preserve it, including across protected endpoints. Exact batch selection is over current FIFO heads under the stated certificate; not an unrestricted flow or throughput optimum. There is no strict all-state dominance or any finite queued admission bound for no-aging policies.
- **Validation:** zero structural-lock ticks in 4,050 executed OOD live episodes and 180 DEV live episodes; the serial Banker residual check is reported separately from the temporal liveness theorem, which can depend on atomic boundary transfers. Zero analytical bound violations across **1,341,590** fully observed finite-threshold OOD admissions, including **315,530** followed up after the measurement horizon; zero also in **102,926** DEV wait checks. The minimum observed slack was 0 slots. All **4,230** live episode starts passed without adjustments. The native test also checked 720 batch optima against independent Cartesian enumeration, plus two strict-opportunity examples. Overall performance and protection are not asserted for unmodeled shared gates, unbounded faults, or plant-level motion constraints.

## II. Confirmatory finite-buffer spillback study

The native gate kernel is byte-identical to v1.8. Two phase-controlled gates feed a shared finite store in opposing directions, with downstream departures first and one-slot reversals. Traffic waves and exit closures are paired across controllers in 144-slot episodes. The four tested arms share the guarded transition. CMA-ES uses 12 DEV calibration iterations and adapts online only from already observed 18-slot windows. The five independent 20-weight linear SARSA/SMDP fits use only `2001..2020` (56 shuffled passes per fit); weights stay fixed in OOD `5001..5030`. The test averages the three storage sizes and five trained fits inside each seed cluster. It generalizes across the sampled traffic seeds for these fits, not over all possible trained policies.

| ID | SMDP minus comparator | Δ trips [95% paired CI] | Exact p | Holm p |
|---|---|---:|---:|---:|
| G1 | Myopic MaxPressure | **+5.37 [+3.70, +6.98]** | 3.23×10⁻⁶ | 9.69×10⁻⁶ |
| G2 | Spillback-aware OR | **−0.96 [−2.45, +0.57]** | 0.21104 | 0.21104 |
| G3 | OnlineGGO CMA-ES | **−2.61 [−4.39, −0.76]** | 0.01043 | 0.02086 |

G1 is supported; G2 is inconclusive (not equivalence); G3 is significant in the **opposite** direction to the superiority prediction. All p-values are exact signed-rank and adjusted only within this three-test family. Buffer-specific results below are descriptive (trips / spillback slots / westbound trips / switches):

| Policy | \(B=2\) | \(B=4\) | \(B=8\) |
|---|---:|---:|---:|
| Myopic MaxPressure | 89.0 / 130.7 / 17.4 / 14.5 | 92.6 / 115.8 / 26.9 / 27.5 | 98.1 / 91.3 / 39.0 / 36.0 |
| Spillback-aware OR | 94.7 / 49.1 / 17.0 / 5.2 | 98.2 / 33.3 / 23.9 / 12.6 | 105.9 / 10.9 / 37.4 / 23.4 |
| OnlineGGO CMA-ES | 93.7 / 128.7 / 21.1 / 9.7 | 100.5 / 105.6 / 32.4 / 17.8 | 109.4 / 69.7 / 46.3 / 23.7 |
| SMDP spillback | 96.6 / 109.7 / 31.4 / 11.7 | 97.2 / 76.8 / 33.1 / 13.5 | 102.1 / 35.4 / 40.1 / 16.1 |

SMDP lowered spillback against both Myopic and CMA-ES at all three buffer sizes without matching OR's spillback levels. SMDP led in mean trips at \(B=2\) but trailed CMA-ES at \(B=4,8\). Initialization sensitivity is substantial: mean SMDP-minus-CMA trip differences for fits 0..4 were **−1.39, +3.76, −7.64, −11.77, +4.00**. Differences versus OR were **+0.26, +5.40, −6.00, −10.12, +5.64**. The mean effect does not justify claiming general SMDP or RL superiority.

## III. Decision latency and reproduction

Isolated single-process P95 at \(N=200,Z=9\) (10,800 decisions per arm/threshold, sequential after joining bulk workers; one of the two runs): **0.0005 ms** static escrow; **0.0010 ms** global \(A=12\); **0.0012 ms** Banker; **0.0005 ms** local \(A=12\); **0.0015 ms** temporal \(A=12\). All thresholds are included in the result. Timings enclose decision construction and optimization/Banker checking, not transfers, validation assertions outside the optimizer, PLC communication or command delivery. Clock granularity and the small active head set constrain interpretation; these are kernel timing measurements, not control-loop latency guarantees.

```cmd
python -B experiments/confirmatory_v7/l3_liveness_capacity/run_v7_p04.py
```

The Windows C++17 `-O3` runner auto-builds and removes its temporary DLL and object files. Two full synchronous runs exited 0 in **3.812 s** and **3.818 s** (runner clock) and produced the same untimed canonical SHA-256: `2b41d0c1f988e0d0daf3454df6de3b099665108f8d22952dfb36441dc857b0bc`.

**Scope and operational boundary:** The direct-conflict bound and temporal escrow make a defensible conditional methods result. The gain over global drain survives the pre-registered study, but a physical deployment would need executable transfer synchronization and refuge access under audited fault budgets, stronger reservation baselines on a common motion model, and nonsynthetic traffic. This is F1/F2 simulation evidence, **not F3 factory certification**.
