# v2.7.0 — Commitment-aware scheduling and dynamic control

Run: `v270_mission_b`. Frozen protocol: `72d0ae8144db0cf5e6b91db42f59752a65de1ec451a8b0ec1f2883ddf63886b2`. Mission A P1/P2 inputs were preserved. This report distinguishes executable software/simulation acceptance from confirmation of a scientific effect.

## Engineering Acceptance Scorecard

| Gate | Observed result | Status |
|---|---|---|
| P3 event-time accounting | Loaded, empty, dock, reserved-wait and idle time reconcile to configured fleet × elapsed time on every dev/blind run. Travel time also reconciles to the executor's lane counter. | Verified in scope |
| P3 CVCR shadow | 50 epochs, 0 mismatches. Includes reverted lease/owner transactions and same-time departure boundaries. | Verified RF-MARS adapter; opt-in gate |
| P4 joint shop | 25 instances, 175 search-arm incumbents, 25 references and 25 common starts; zero verifier violations and zero negative certified gaps. | Verified offline |
| P5 PDG | 0/6 false escapes in live controls. Timed-exit SCC and transport controls passed. | Partial: full live DETA-cycle and multi-lever recovery parity not established |
| P5 RC6 | Duplicate workorder, expedite, physical replenishment dispatch and arrival replays tested; one replenishment commit, zero duplicate stock mutations. | Verified in-process |
| P6 development | 100/100 safety/custody passes. Four v2.7 switches default off. All 25 baseline rows matched historical v2.6 cohort completion, on-time, arrival-3 h, restricted turnaround and weighted tardiness metrics. | Software verified; raw no-regression target missed |
| P7 blind engineering | 580/580 safe, no checkpoint residue. Max collisions/deadlocks/infeasible/hard-tier violations **0/0/0/0**; strict conservation **true**; minimum completed-wagon BOM coverage **1.0**. | Pass |

## Scientific Confirmation Scorecard

| Prespecified decision | Result | Status |
|---|---|---|
| Completion non-inferiority vs HJ v2.6, margin −3 pp | 5/5 regimes passed, seed-paired with global Holm adjustment. | Pass |
| No adjusted harm vs HJ v2.6 on major endpoints | 0 adjusted adverse differences. This is not proof of equivalence or zero regression. | Pass the registered criterion |
| At least one adjusted dual-clock improvement vs HJ v2.6 | 0 wins. | Not confirmed |
| PDG or preemption adds value vs matched ablation | Outcomes tied against both matched ablations; no CVCR evaluations or PDG escapes in the blind confirmation. | Not confirmed |
| RC5 preventive pacing improves on reactive baseline | Forecasts ran; the preventive defer predicate did not fire during dev or blind runs. | Not identified |
| S3 recovery | Recovery censored for all 20 S3 runs through the common +2 h follow-up. | Not recovered in observation window |
| I5 promotion | Scientific gate was conjunctive and missed the dual-clock criterion. | Hold; no switches promoted |

## P3 — Event-time fleet accounting and CVCR

The integral is over half-open event intervals after all same-time transitions settle. Configured, busy and traveling fleets are different quantities. Busy includes vehicles booked but still waiting at a berth. Loading/unloading is time at a timed node step; stopped unavailable parked AGVs are idle. Ready-unassigned queue time is the integral of released pending job count, in **job-seconds**, not AGV-seconds. Lock-owner hold time is accrued lease time, not a counterfactual estimate of how much that lock delayed the queue. First-conflict wait labels refer to primary plans and may differ from executed alternatives.

**Blind Full means per seed-run** (seconds unless shown otherwise):

| Regime | Fleet | Peak traveling | Peak busy | Loaded | Deadhead | Dock/load | Reserved wait | Idle | Ready queue (job-s) | Moving / fleet |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| R1 | 100 | 4.80 | 27.75 | 49,194.1 | 101,831.7 | 17,051.5 | 833,701.8 | 7,638,220.8 | 132,316.8 | 1.748% |
| R2_Cal | 100 | 4.75 | 46.00 | 33,816.4 | 79,924.6 | 12,804.5 | 1,738,297.0 | 3,895,157.6 | 110,275.6 | 1.975% |
| R3_Cal | 40 | 5.05 | 20.25 | 34,820.3 | 101,446.9 | 14,652.8 | 577,469.2 | 1,575,610.6 | 130,248.2 | 5.914% |
| R4_Cal | 100 | 4.95 | 18.35 | 39,030.9 | 79,296.0 | 13,324.5 | 392,503.1 | 5,235,845.5 | 109,681.4 | 2.054% |
| R5_Cal | 85 | 4.65 | 23.45 | 34,257.2 | 79,932.4 | 12,924.8 | 624,806.5 | 4,144,079.1 | 100,847.1 | 2.332% |

Maximum traveling concurrency among the 500 steady runs was **6**, versus maximum busy concurrency **74**. Large reserved-wait totals alongside short loaded/empty motion and low peak traveling show why a snapshot count of five should not be interpreted as only five vehicles doing any work. High idle shares also reflect lack of ready work during production runs; a single constraint cannot be inferred from this decomposition. The per-run records retain the top lock-owner pairs and primary conflict classes.

The immutable snapshot exposes the clock, offered cohort and five commitment tiers, active/pending jobs, nested-operation timing, stockout holds and canonical leases with the calendar epoch. `ReservationSequenceDiff` caches exact guarded plans keyed by effective tour and all relevant reads (exclusive, directional and closure). Any changed dependency invalidates that plan; other unchanged tours may reuse their result. Validation used 50 prediction calls, 183 plan-cache hits, 0 fallbacks and 153.83 ms p99 (including the shadow check); a forced-cache failure separately exercised the fallback. This reuses planning within an isolated executor replay; it does not guarantee incremental replay of the full production transition suffix.

The gate rejects hard tiers before evaluating. It uses the same committed frontier, filters future external releases, compares swap and no-swap across the currently offered cohort, and requires positive gain after churn cost and a non-increasing restricted arrival-clock mean. The positive legal fixture predicted **1262 s** net gain and **0 s** arrival-clock change; it is a transport-only fixture, not proof of real cohort improvement. No safety or material gain is inferred from the absence of naturally eligible blind swaps. In particular, this study does not replicate the Mission A `+36.3 s` regression under a matched active gated intervention.

## P4 — Exact joint-shop repair at equal elapsed budgets

Each arm received the same executable warm start, and the priority maps were preserved for priority-based search. Each search arm had 15 s elapsed budget, one solver thread, and no dropped timeout rows; the reference had 60 s. CRC-LNS seeds its cone from tardy/late-finishing wagons, traverses kit joins and precedence plus bay and vehicle queue neighbors, applies optional slack/adjacency-based exterior freezing, and alternates exact sequence insertion with CP-SAT repair. The exact shop includes deadhead and explicit bay/vehicle constraints but no RF-MARS guarded corridor model. The seventh arm (both off) completes the requested 2×2. Frozen learned L-RHO weights were not ported.

| Search arm | Objective mean | Gap vs reference incumbent | Certified lower bound gap | Paired saving of Full | One-sided 95% lower saving |
|---|---:|---:|---:|---:|---:|
| `B4_BudgetMatched` | 1349.08 | +1.999% | 10.546% | +34.92 | +23.78 |
| `ALNS_Standalone` | 1340.56 | +1.269% | 9.865% | +26.40 | +15.13 |
| `CPSAT_SameBudget` | 1329.56 | +0.350% | 9.006% | +15.40 | +3.61 |
| `CRC_LNS_Full` | 1314.16 | -0.691% | 8.179% | +0.00 | +0.00 |
| `CRC_LNS_NoLRHO` | 1330.56 | +0.494% | 9.169% | +16.40 | +8.07 |
| `CRC_LNS_FullReplay` | 1314.24 | -0.685% | 8.184% | +0.08 | -0.06 |
| `CRC_LNS_BothOff` | 1330.48 | +0.487% | 9.163% | +16.32 | +8.00 |

Full beat the 60 s reference **incumbent** on some instances; a negative incumbent gap is not a lower-bound error. The 60 s reference proved optimality on 12/25 instances. Mean p99 FullReplay/Full evaluation speedup was **0.940×** (one-sided lower bound 0.911×); no incremental speedup was shown. The observed saving from the freeze factor should not be mistaken for a result about the historical learned L-RHO model or a speed advantage under deployment.

| Wagons | Full objective mean | Full certified gap | Same-budget CP-SAT objective | 60 s reference mean |
|---:|---:|---:|---:|---:|
| 3 | 928.80 | 0.000% | 928.80 | 928.80 |
| 4 | 1164.80 | 0.000% | 1164.80 | 1164.80 |
| 5 | 1159.80 | 0.823% | 1158.60 | 1158.60 |
| 6 | 1341.80 | 7.578% | 1365.80 | 1339.80 |
| 8 | 1975.60 | 32.493% | 2029.80 | 2029.80 |

## P5 — PDG and RC6

PDG projects station bays, nested joins, stockout-to-replenishment, scarce carrier supply and guarded locks into a live wait graph. Timed exits suppress false deadlock claims. The Tarjan test rejects an apparent nested SCC with an exit, then recognizes the closed SCC when that exit is removed. The transport negative control leaves an exit-bearing transport dependency to normal dispatch. This is not a demonstrated DETA-solvable live-cycle parity result. Only the CVCR-gated unpicked preemption lever is executable in this adapter; certified idle-blocker evacuation and rework-slot recovery are not implemented here.

Across 20 held-out controlled stockout/AGV fixtures, the pre-intervention graph signatures matched in 20/20 and the target leg moved in the predicted direction in 20/20. The nominated lever reduced target delivery by **1482.5 s** on average relative to no action; fixed queue priority did not revoke the old reservation. These are controlled target-leg comparisons, using a staged hold signature, not full end-to-end production KPI attribution, and not a comparison with multiple independently effective fixed levers. The blind observer saw no relevant intervention episodes.

RC6 binds a message ID to the command payload and reuses the first successful response. Reusing an ID with altered quantity is rejected. The receipt control verified that premature arrival does not commit stock; replay after a genuine arrival does not replenish twice. Snapshot/restore preserves acknowledgments. This does not establish a durable external message journal across process restart.

## P6 — Development ablations

The dev matrix uses seeds 10021–10025 and four arms (baseline, kit-only, preventive-only, Full). Exact accounting held in 100/100 runs. Kit protection applies a bounded shortlist with a baseline fallback using estimated critical work, queues, corridor delay and arrival slack. The bottleneck forecast has a hysteretic clamp; no preventive deferrals fired. Dev traces retain **6 adverse raw regime means**, listed below rather than overwritten or selected away. These estimates were not confirmatory tests.

| Regime | Endpoint | Full minus HJ v2.6 |
|---|---|---:|
| R3_Cal | `completion_ratio` | -0.005263 |
| R3_Cal | `restricted_turnaround_s` | +14.721053 |
| R3_Cal | `weighted_tardiness_s` | +18.768421 |
| R4_Cal | `completion_ratio` | -0.004444 |
| R4_Cal | `restricted_turnaround_s` | +37.412622 |
| R4_Cal | `weighted_tardiness_s` | +135.043556 |

## P7 — Fresh sealed confirmation

The LF-normalized source seal preceded all runs in the blind range. Five regimes × five policies × twenty seeds produced 500 steady runs; four shock variants × four policies × five seeds added 80. The process used 16 workers, per-regime checkpoints, and a paired cohort/shock hash audit. There were 180 two-sided paired Wilcoxon contrasts plus 20 one-sided completion non-inferiority tests. Seeds, not wagons, were replicates; 95% t and paired percentile bootstrap intervals accompany each comparison. Holm controls the whole 200-test family at 0.05. All 20 non-inferiority checks passed; all 14 adjusted wins and eight adjusted adverse directions were vs BMF. The adverse directions were peak busy concurrency or lane utilization, not safety or production harm. These two diagnostics are not monotonically desirable when optimized in isolation.

### Dual-clock and offered-cohort means

Disassembly denominator: actual starts. Arrival denominator: all offered. Neither credits unfinished work; the restricted mean for unfinished wagons is censored at the common horizon. Artifact rows also retain the offered-denominator disassembly ratio and the underlying cohort.

| Regime | Policy | Disassembly ≤3 h | Arrival ≤3 h | Completion | Restricted turnaround (s) | Weighted tardiness (s) |
|---|---|---:|---:|---:|---:|---:|
| R1 | `BMF_FJ_Coupled` | 59.10% | 59.10% | 100.00% | 9,845.6 | 5,781.0 |
| R1 | `HJ_CoOpt_v260` | 68.20% | 68.20% | 100.00% | 9,312.6 | 4,758.7 |
| R1 | `V270_NoPDG` | 68.20% | 68.20% | 100.00% | 9,312.6 | 4,758.7 |
| R1 | `V270_NoPreempt` | 68.20% | 68.20% | 100.00% | 9,312.6 | 4,758.7 |
| R1 | `V270_Full` | 68.20% | 68.20% | 100.00% | 9,312.6 | 4,758.7 |
| R2_Cal | `BMF_FJ_Coupled` | 16.00% | 12.38% | 65.75% | 20,460.3 | 8,906.8 |
| R2_Cal | `HJ_CoOpt_v260` | 14.50% | 11.25% | 72.00% | 19,911.7 | 7,442.9 |
| R2_Cal | `V270_NoPDG` | 14.50% | 11.25% | 72.00% | 19,907.7 | 7,434.8 |
| R2_Cal | `V270_NoPreempt` | 14.50% | 11.25% | 72.00% | 19,907.7 | 7,434.8 |
| R2_Cal | `V270_Full` | 14.50% | 11.25% | 72.00% | 19,907.7 | 7,434.8 |
| R3_Cal | `BMF_FJ_Coupled` | 19.74% | 19.74% | 46.71% | 22,437.4 | 11,776.2 |
| R3_Cal | `HJ_CoOpt_v260` | 64.29% | 23.55% | 84.87% | 15,003.6 | 586.6 |
| R3_Cal | `V270_NoPDG` | 65.12% | 23.55% | 84.61% | 15,008.8 | 625.1 |
| R3_Cal | `V270_NoPreempt` | 65.12% | 23.55% | 84.61% | 15,008.8 | 625.1 |
| R3_Cal | `V270_Full` | 65.12% | 23.55% | 84.61% | 15,008.8 | 625.1 |
| R4_Cal | `BMF_FJ_Coupled` | 3.00% | 3.00% | 51.67% | 25,248.6 | 13,644.6 |
| R4_Cal | `HJ_CoOpt_v260` | 3.33% | 3.22% | 71.44% | 20,453.6 | 3,694.0 |
| R4_Cal | `V270_NoPDG` | 3.33% | 3.22% | 71.11% | 20,476.4 | 3,767.6 |
| R4_Cal | `V270_NoPreempt` | 3.33% | 3.22% | 71.11% | 20,476.4 | 3,767.6 |
| R4_Cal | `V270_Full` | 3.33% | 3.22% | 71.11% | 20,476.4 | 3,767.6 |
| R5_Cal | `BMF_FJ_Coupled` | 4.86% | 4.44% | 70.56% | 22,101.9 | 9,630.7 |
| R5_Cal | `HJ_CoOpt_v260` | 5.56% | 5.42% | 79.86% | 19,234.4 | 4,436.3 |
| R5_Cal | `V270_NoPDG` | 5.56% | 5.42% | 80.00% | 19,268.1 | 4,483.7 |
| R5_Cal | `V270_NoPreempt` | 5.56% | 5.42% | 80.00% | 19,268.1 | 4,483.7 |
| R5_Cal | `V270_Full` | 5.56% | 5.42% | 80.00% | 19,268.1 | 4,483.7 |

### Completion non-inferiority against HJ v2.6

| Regime | Difference (pp) | Paired t 95% CI (pp) | Holm p (NI) |
|---|---:|---:|---:|
| R1 | +0.000 | [+0.000, +0.000] | 0.000191 |
| R2_Cal | +0.000 | [+0.000, +0.000] | 0.000191 |
| R3_Cal | -0.263 | [-1.313, +0.786] | 0.001095 |
| R4_Cal | -0.333 | [-1.031, +0.364] | 0.001244 |
| R5_Cal | +0.139 | [-0.525, +0.802] | 0.000191 |

### Dynamic shocks and P1 S3 comparison

Recovery requires three consecutive five-minute observations in the pre-shock backlog band. A recovery time of zero means the first observed post-shock window was already in band. S3 extends the **observation** horizon by 7,200 s for all four policies, without changing the 16-hour shift schedule. No recovery mean is imputed for censored traces.

| Shock | Policy | Mean shift C | Mean C at common follow-up | Censored (of 5) | Observed recovery mean (s) |
|---|---|---:|---:|---:|---:|
| S1_BogieBayOutage | `BMF_FJ_Coupled` | 23.4 | 23.4 | 5 | — |
| S1_BogieBayOutage | `HJ_CoOpt_v260` | 31.8 | 31.8 | 0 | 17,100 |
| S1_BogieBayOutage | `V270_NoPDG` | 32.2 | 32.2 | 0 | 17,700 |
| S1_BogieBayOutage | `V270_Full` | 32.2 | 32.2 | 0 | 17,700 |
| S2_FleetAttrition20pct | `BMF_FJ_Coupled` | 17.8 | 17.8 | 5 | — |
| S2_FleetAttrition20pct | `HJ_CoOpt_v260` | 31.0 | 31.0 | 0 | 16,440 |
| S2_FleetAttrition20pct | `V270_NoPDG` | 31.2 | 31.2 | 0 | 16,800 |
| S2_FleetAttrition20pct | `V270_Full` | 31.2 | 31.2 | 0 | 16,800 |
| S3_HeavyReworkSurge | `BMF_FJ_Coupled` | 20.6 | 20.6 | 5 | — |
| S3_HeavyReworkSurge | `HJ_CoOpt_v260` | 31.4 | 31.4 | 5 | — |
| S3_HeavyReworkSurge | `V270_NoPDG` | 31.4 | 31.4 | 5 | — |
| S3_HeavyReworkSurge | `V270_Full` | 31.4 | 31.4 | 5 | — |
| S4_UrgentRushInsertion | `BMF_FJ_Coupled` | 21.2 | 21.2 | 5 | — |
| S4_UrgentRushInsertion | `HJ_CoOpt_v260` | 28.4 | 28.4 | 1 | 34,425 |
| S4_UrgentRushInsertion | `V270_NoPDG` | 28.4 | 28.4 | 1 | 33,825 |
| S4_UrgentRushInsertion | `V270_Full` | 28.4 | 28.4 | 1 | 33,825 |

S3 offered 53 wagons per seed; the fresh P1-method optimistic shift ceilings were **53, 53, 53, 53, 53** and the arrival-3 h ceilings were **53, 52, 52, 52, 53** (seed order). By 16 h, Full completed **31.4** wagons on average; it remained at **31.4** through common follow-up. This gap is headroom relative to an optimistic, partially hindsight resource bound, not proof of executable capacity or of any one causal bottleneck. Mission A's historical S3 resource/placement conclusions are kept separate from these fresh data.

## Promotion, reproducibility, and physical scope

`CVCR-IR / Seq-Diff` is I4 for its guarded adapter only; `Preempt-Unpicked` and five-tier commitments remain I4. `PDG 2.0` and the L-RHO-inspired shop freeze are I2. No I5 promotions. The engines were not retuned on the blind samples. Evidence artifacts and all JSON checksums are in this directory; the v2.6.0 baseline assets and Mission A P1/P2 data remain unchanged. The [traceability matrix](../../docs/REQUIREMENTS_TRACEABILITY_MATRIX.md) separates system requirements from remaining acceptance work.

The eight requested pytest suites finished with **102 passed, 0 failed** and one upstream WebSocket deprecation warning. The output manifest matched **8/8** JSON files. A before/after raw-byte audit matched **57/57** frozen files (including the two READMEs and the pre-existing `simulation.py` copy); no host paths were found in the changed files, and the prohibited web identifier remained absent.

**F3 disclaimer:** All results are simulation (F1/F2) or in-process protocol/HIL checks. `HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT` is not a robot actuation, safe physical traffic or handoff, throughput, MES deployment, or shop-floor acceptance claim. Not all offered wagons met the 3 h target, and a configured fleet of 100 is not 100 concurrent movers.
