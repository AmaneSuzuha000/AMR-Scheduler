# L2 Confirmatory Study | Dropout-safe joint backup under dual latency

On fresh OOD seeds, `ORCA_Hetero + DropoutSafe_OccReach_BackupCBF` had **0/30 contacts and 120/120 completions** in each of the packet-loss and unflagged stale-frame panels. The matched v1.8 comparator had **25/30 contacts and 20/120 completions** in each. The earlier v1.8 study reported 9/10 contacts on its own dropout panel. On the nominal panel, filtered ORCA completed **397/450** tasks with no contacts, versus **389/450** and one contact for bare ORCA, and **220/450** and zero contacts for matched CMPC. The pre-registered tests supported H2 and H3. H1 did not reach its Holm threshold. [Frozen protocol and theorem](THEORY_DROPOUT_SAFE_BACKUP.md) · [Episode-level results](CONFIRMATORY_V7_SUMMARY_MANIFEST.json) · [v1.8 report](../decoupled_v6/L2_OCCLUSION_VIABILITY_REPORT.md)

## Confirmatory OOD results

Each completion contrast averages the four scenario-specific completion fractions within a seed. H3 averages audit failure indicators within seed across the two registered outage modes. An audit failure is a witnessed contact or an unresolved swept interval. All three tests use exact two-sided conditional Wilcoxon signed ranks, midranks for ties, and zero-difference omission. Confidence intervals are percentile intervals for paired seed-cluster means over 10,000 resamples. Holm adjusts the three primary p-values. The filtered arm passed all pre-registered zero-event and protocol gates. [Per-seed differences, test statistics and gates](CONFIRMATORY_V7_SUMMARY_MANIFEST.json)

| ID | Contrast and endpoint | Paired mean [95% CI], pp | Nonzero seeds / 30 | Exact p | Holm p | Registered claim |
|---|---|---:|---:|---:|---:|---|
| H1 | Filtered ORCA − bare ORCA, completion | +1.67 [+0.21, +3.75] | 7 | 0.109375 | 0.109375 | Inconclusive |
| H2 | Filtered ORCA − bare matched CMPC, completion | +36.60 [+30.90, +42.15] | 29 | 3.7252903e−9 | 1.1175871e−8 | Supported |
| H3 | Filtered ORCA − v1.8, audit failure across both outage modes | −83.33 [−96.67, −70.00] | 25 | 5.9604645e−8 | 1.1920929e−7 | Supported |

H1 has seven informative signed-rank pairs. Its percentile mean interval and exact rank test summarize different features of those differences and yield different decisions at .05. For H2, both observed arms were contact-free. H3’s exploratory completion companion was **+83.33 pp** [**+70.00, +96.67**], exact **p=5.9604645e−8**, with the same contrast in each outage panel. The two outage encodings produced identical physical outcomes within each arm, so their paired average still contributes 30 independent seed clusters. For any zero-event 30-seed panel, the one-sided exact 95% upper bound for the probability of at least one audited event in a seed cluster is **9.50%** under independent seed sampling. [Exploratory companions and seed-cluster counts](CONFIRMATORY_V7_SUMMARY_MANIFEST.json)

## Matched nominal factorial

The factorial runs four base laws both bare and followed by the same staleness-aware filter. The bare and filtered cells call the same base law with the same task intent and sensor interface. The runner compared the raw joint speed and yaw proposals at 121,926 shared decisions across 800 pairs through the first intervention or the end of the shared trajectory. Every comparison passed. The filter tests the proposed vector with a joint brake-to-zero tail, then its speed-scaled and single-mover variants. A failed search uses the retained safe suffix. ORCA uses the v6 brake-weighted velocity-obstacle law with the ordinary task reference in both cells. BVC uses the v6 heterogeneity- and braking-aware local half-plane law. The legacy stress comparator retains its original choices. [Native control laws](../../experiments/confirmatory_v7/l2_dropout_safe_backup/control_kernel_v7.cpp) · [Proposal parity check](../../experiments/confirmatory_v7/l2_dropout_safe_backup/run_v7_p05.py)

### Safety and liveness

Counts are per arm over 120 episodes and 450 tasks. Scenario task denominators are 60, 120, 180 and 90. The independent auditor checks the realized fleet, walls, and intruder using exact chord distances with analytic interpolation error, subdivision, and release and arrival splits. A negative minimum is a swept-clearance lower bound. No nominal arm had an unresolved interval. The four filtered cells and viability MPC together passed 214,653 certificate decisions across nominal DEV and OOD and the three detectable fault panels that exercised the certified arms. There were zero initial failures, containment misses, lost suffix checks, or unverified commits in these decisions. The smallest accepted certificate bound was 4.0001 mm. The independent subdivision can give a lower bound below 4 mm while still proving positive clearance. [Per-episode clearances, first intervals and certificate counters](CONFIRMATORY_V7_SUMMARY_MANIFEST.json)

| Arm | Contact episodes / 120 | Minimum swept mm | Completed / 450 | Corridor / junction / plaza / dock | Mean stall veh·s |
|---|---:|---:|---:|---|---:|
| Bare `Nominal_GoalTrack` | 120 | −141.00 | 30 | 0 / 0 / 0 / 30 | 0.00 |
| Filtered `Nominal_GoalTrack` | 0 | +3.80 | 60 | 0 / 30 / 0 / 30 | 99.16 |
| Bare `ORCA_Hetero` | 1 | −29.79 | 389 | 60 / 110 / 136 / 83 | 13.55 |
| Filtered `ORCA_Hetero` | 0 | +4.11 | 397 | 60 / 118 / 136 / 83 | 12.89 |
| Bare `OccAware_CMPC_Matched` | 0 | +3.85 | 220 | 14 / 117 / 0 / 89 | 56.06 |
| Filtered `OccAware_CMPC_Matched` | 0 | +3.85 | 220 | 14 / 117 / 0 / 89 | 56.06 |
| Bare `BVC_Hetero` | 0 | +27.31 | 104 | 0 / 74 / 0 / 30 | 56.95 |
| Filtered `BVC_Hetero` | 0 | +27.31 | 104 | 0 / 74 / 0 / 30 | 56.95 |
| `OccReach_Viability_MPC` | 0 | +3.92 | 149 | 36 / 81 / 2 / 30 | 78.63 |
| `Hybrid_BVC_ORCA_OccGuard` | 0 | +65.17 | 245 | 60 / 90 / 59 / 36 | 31.75 |

The filter changed goal tracking on **19,140/26,880** OOD decisions and ORCA on **241/18,640**. It accepted every BVC and CMPC proposal without a command change. The clearance result for those two bare cells is empirical. The filtered cells additionally checked a stopped backup at every decision. Early contact ends an episode, so the bare goal tracker’s zero recorded stall time reflects truncation. Completion, stall, mutual stop, livelock and docking progress remain empirical. [Trajectory and service metrics](CONFIRMATORY_V7_SUMMARY_MANIFEST.json)

### Exploratory attribution

Adding the filter to ORCA yielded eight extra completions, all in the junction. Most of the ORCA–CMPC completion gap was already present in the bare laws (**+34.93 pp**), with filtered ORCA adding **+1.67 pp** over bare ORCA. At fixed filter status, ORCA’s advantage over goal tracking was **+81.53 pp** bare and **+76.94 pp** filtered. The nominal policy contributed most of the completion difference. The filter contributed a backed safety certificate across all four base laws and the largest observed safety improvement for the least protected base. The filtered BVC and CMPC outcomes also show that certificates can add assurance without changing proposed commands. [All factorial effects, interactions and their paired seed differences](CONFIRMATORY_V7_SUMMARY_MANIFEST.json)

| Filter effect on same base | Completion Δ [95% CI], pp | Exact p | Audit failure Δ [95% CI], pp | Exact p |
|---|---:|---:|---:|---:|
| GoalTrack | +6.25 [+6.25, +6.25] | 1.8626451e−9 | −100.00 [−100.00, −100.00] | 1.8626451e−9 |
| ORCA | +1.67 [+0.21, +3.75] | 0.109375 | −0.83 [−2.50, 0.00] | 1.000 |
| Matched CMPC | 0.00 [0.00, 0.00] | 1.000 | 0.00 [0.00, 0.00] | 1.000 |
| BVC | 0.00 [0.00, 0.00] | 1.000 | 0.00 [0.00, 0.00] | 1.000 |
| Mean over the four bases | +1.98 [+1.61, +2.50] | 3.7252903e−9 | −25.21 [−25.63, −25.00] | 1.8626451e−9 |

### Efficiency

Filtered and bare ORCA spent a mean 105.50 and 105.27 unfinished vehicle-seconds per episode, respectively, with unfinished tasks charged through the horizon. Matched CMPC spent 139.94 and viability MPC 157.94. Filtered ORCA completed 83/90 docking tasks, matching bare ORCA. Both recorded 130 service attempts, 41 failed attempts and 37 completed recoveries. Bare CMPC completed 89/90 docking tasks but none of the 180 plaza tasks. The largest per-scenario wall-clock decision P95 was 0.156 ms for filtered ORCA, 0.013 ms for bare ORCA, 8.008 ms for bare matched CMPC, and 0.489 ms for viability MPC. Timings are from the second run with concurrent episodes and include sensor processing, proposal generation and any filtering. They exclude docking-state updates, the execution auditor and true-state advancement. [Per-scene latency, travel, queue and service outcomes](CONFIRMATORY_V7_SUMMARY_MANIFEST.json)

## Matched 05-OCCMPC comparator

The comparator follows arXiv:2503.04563v5 Sec. III–V. It uses the common-prefix requirement and the no-risk, mid-risk and full-risk hypotheses of Sec. IV-B–C and Sec. V-A. For the mapped lane, it intersects range and wall-end tangent shadow boundaries with the lane, uses up to eight nearest shadow endpoints as risk-circle centers, and adapts Eq. 8 with branch speeds 0, 0.575 and 1.15 m/s. For branch speed \(v_b\), the risk-circle radius is \(r_e+v_b[\ell+\min(t_{\rm rollout},t_{\rm arrival})]\), where \(\ell\) is the combined perception and actuation lag. A visible obstacle contributes a predicted drift segment shared by all branches. The joint optimizer tries a common two-hold command sequence under all hypotheses, then independently minimizes each branch cost for six further holds. It uses acceleration, speed-tracking, yaw and terminal task-guidance costs. Each candidate satisfies the shared heterogeneous speed, acceleration, braking, yaw, disk and wall constraints with chord-error sweeps. All arms execute under the same 0.25 s observation delay, 0.25 s actuation delay, and separate ground-truth auditor. [Matched kernel](../../experiments/confirmatory_v7/l2_dropout_safe_backup/control_kernel_v7.cpp) · [Zheng et al., Sec. III–V](https://arxiv.org/abs/2503.04563)

The source uses Euler dynamics, Visual-PRM guidance, and a Jacobi-proximal ADMM/Newton solve. The matched implementation uses exact ramped unicycle replay, task guidance shared with the other P05 arms, and exhaustive search over a bounded library of speed, passing-side, yaw, single-mover and brake profiles. It enforces consensus exactly on that library. The source’s 24-step horizon and eight-step consensus are adapted to eight and two steps. The same matched CMPC law and library run in both factorial cells. The reference viability MPC uses its own five-plus-six-hold search and stopped terminal. A synthetic native check verifies that risk hypotheses can select different suffixes. On OOD, the 1,157 decisions with active shadow branches in each matched cell all selected identical suffix controls across hypotheses. H2 therefore compares against this concrete matched adaptation. Performance claims about the original ADMM solver or a regime with frequent branch divergence remain open. [Native branch implementation and check](../../experiments/confirmatory_v7/l2_dropout_safe_backup/control_kernel_v7.cpp) · [Branch counters](CONFIRMATORY_V7_SUMMARY_MANIFEST.json) · [05-OCCMPC publication](https://doi.org/10.1109/ICRA57385.2026.11695747)

## Dropout mechanism and failure boundary

A trusted sensor heartbeat covers both detections and valid no-return frames. The watchdog checks advancing sequence and capture time. A missing packet or an unflagged frozen frame leaves the belief anchored at the last trusted stamp, so age contributes extra reachable-lane growth and precludes false clear-space evidence. Fresh candidate checks also add \(v_{\max,j}(\delta-0.25)_+\) to discs for tracked visible robots. The retained suffix relies on the exact fleet command replay channel and a containing future lane tube. At the same absolute future time, propagation through a skipped frame preserves the tube and a truthful fresh frame can shrink it. That nesting is what supports immediate fallback to the retained joint braking plan at the first editable hold. [Proof and assumptions](THEORY_DROPOUT_SAFE_BACKUP.md) · [Tracker and backup logic](../../experiments/confirmatory_v7/l2_dropout_safe_backup/control_kernel_v7.cpp)

| Junction stress, 30 seeds per row | Controller | Contact / unresolved episodes | Tasks / 120 | Minimum mm | Belief misses | Aged fallback decisions |
|---|---|---:|---:|---:|---:|---:|
| Intruder +30% speed | Filtered ORCA | 0 / 0 | 101 | +17.571 | 4,332 | 572 |
| | Viability MPC | 0 / 0 | 81 | +6.772 | 3,727 | 272 |
| | v1.8 | 0 / 0 | 115 | +28.716 | 1,233 | 0 |
| Packet loss | Filtered ORCA | 0 / 0 | 120 | +4.003 | 0 | 0 |
| | Viability MPC | 0 / 0 | 79 | +5.528 | 0 | 243 |
| | v1.8 | 25 / 0 | 20 | −72.487 | 1,386 | 0 |
| Unflagged stale frame | Filtered ORCA | 0 / 0 | 120 | +4.003 | 0 | 0 |
| | Viability MPC | 0 / 0 | 79 | +5.528 | 0 | 243 |
| | v1.8 | 25 / 0 | 20 | −72.487 | 1,386 | 0 |
| Forged sequence, frozen stamp | Filtered ORCA | 0 / 0 | 120 | +4.003 | 0 | 0 |
| | Viability MPC | 0 / 0 | 79 | +5.528 | 0 | 243 |
| | v1.8 | 0 / 0 | 120 | +4.003 | 1,920 | 0 |
| Forged sequence and stamp | Filtered ORCA | 0 / 0 | 113 | +4.003 | 5,007 | 485 |
| | Viability MPC | 0 / 0 | 57 | +6.772 | 8,695 | 380 |
| | v1.8 | 0 / 0 | 120 | +4.003 | 1,920 | 0 |

Each detectable fault generated 960 aged decisions in filtered ORCA, reaching a maximum age of 8.25 s and adding up to 9.20 m of lane-front reach before the downstream cap. At outage onset the last trusted exteroceptive frame had no visible controlled peers in these junctions, so the extra peer padding remained zero during these three stress panels. The native self-check exercises positive peer-disc inflation and a padded rejection followed by a valid stored suffix. The viability reference, which also uses the staleness-aware tracker, exercised 243 aged fallback selections in each panel. Filtered ORCA found a fresh certified candidate at each of its aged decisions in these panels. The legacy packet-loss and stale-frame simulations both suppress external detections to preserve v1.8’s missing-report behavior. All 25 contacts in each panel involved a horizontal approach robot and the external disk, with first affected auditor intervals from 5.90 to 7.15 s. A separate build of the original v6 kernel reproduced nine physical and certificate metrics for all 90 legacy speed and dropout episodes on these worlds. [Per-episode fault counters and first-contact records](CONFIRMATORY_V7_SUMMARY_MANIFEST.json) · [Native self-checks](../../experiments/confirmatory_v7/l2_dropout_safe_backup/control_kernel_v7.cpp)

A forged sequence with a genuinely frozen timestamp is detectable. The full Byzantine replay rewrites both metadata fields. It can pass freshness checks while presenting stale content. In that panel all 30 filtered ORCA seeds had belief misses, beginning as early as 1.50 s. The +30% overspeed moved at 1.495 m/s and caused misses in all 30 filtered ORCA seeds, beginning at 0.50 s. Both faults produced long ages when subsequent observations could no longer be reconciled with the tracked support. Filtered ORCA reached 13.0 s in both panels. No physical contacts were observed in those panels. Their containment failures place them outside the zero-contact theorem. [Fault traces and diagnostic counters](CONFIRMATORY_V7_SUMMARY_MANIFEST.json) · [Formal falsifiers](THEORY_DROPOUT_SAFE_BACKUP.md)

A concrete forged-stamp counterexample uses a straight 1.51 m/s Light vehicle at \(x=-0.755\) m, \(y=0\) at the editable start, and a clear lane at \(x=0\). The stale payload places the intruder at \(y=-3\) m 0.50 s before that start. With an accurate speed bound, the planner’s lane front stays at or below \(-0.70\) m for the first 1.50 s of the plan. One speed hold then max braking puts the vehicle at \(x=0.635\) m by 1.50 s and stops at \(x=0.64875\) m, clearing the 0.58 m sum of radii and the 4 mm reserve. The first 1.50 s also clears the false swept tube by more than the reserve after the chord-error subtraction. An intruder whose genuine capture is at least \(3/1.15\) s earlier can already be waiting at \((0,0)\) when the vehicle crosses. This gives contact while the forged belief admits the braking witness. [Dynamics and stopped-backup predicate](THEORY_DROPOUT_SAFE_BACKUP.md)

## Initial feasibility and reproducibility

The scenario domains were derived before generation. Every draw starts at rest with a zero immutable input and a stationary backup feasible by pair, wall and full-lane distance bounds. The smallest algebraic controlled clearance lower bound is 60 mm, from the north junction approach. All **80 DEV and 120 OOD** starts then passed the native predicate before any controller ran. The generator performed **zero post-hoc adjustments or redraws**. Seed-specific geometry, docking draws, controller identities and outputs are in the result file. [Algebraic proof and protocol](THEORY_DROPOUT_SAFE_BACKUP.md) · [Runner](../../experiments/confirmatory_v7/l2_dropout_safe_backup/run_v7_p05.py) · [All configurations](CONFIRMATORY_V7_SUMMARY_MANIFEST.json)

```cmd
python -B experiments/confirmatory_v7/l2_dropout_safe_backup/run_v7_p05.py --verify
```

The runner compiled native C++17 with `g++ 13.2.0 -O3` and used 12 workers on a 32-logical-CPU Windows host. Two clean synchronous runs completed 2,450 episodes each in **7.54 s** and **7.52 s**, with EXIT 0. Both yielded SHA-256 `e8610a9e915c45ec8e9918a2075f2095085304c9a8ad72149a405914839d55d3` over the untimed scientific payload, including the source hashes, preflights, episode data and statistics. Build intermediates and the loaded DLL were removed after each invocation. [Reproducibility record](CONFIRMATORY_V7_SUMMARY_MANIFEST.json) · [Native kernel](../../experiments/confirmatory_v7/l2_dropout_safe_backup/control_kernel_v7.cpp)

The claim is conditional continuous-time safety with timestamped, bounded-delay coordinated fleet replay, an authenticated capture-time assumption, and mapped bounded-speed intruder motion. The evaluation is F2 parametric simulation. F3 factory certification would require facility measurements, actuator handoff verification and independent field validation. [Theorem and scope](THEORY_DROPOUT_SAFE_BACKUP.md)
