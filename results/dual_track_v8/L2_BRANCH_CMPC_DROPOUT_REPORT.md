# P05 v8 — Safety Filtering for Multi-Robot Motion under Sensor Dropout

## Decision summary

* **Supported:** H1 (detectable-dropout audit comparison vs legacy) and H2 (nominal completion vs the continuous contingency adaptation). The nominal completion advantage came from the original four scenes; **both controllers completed every OOD corner task**. Legacy finished more tasks than the adaptive filter nominally, and BranchOpt did better in docking and in several prolonged-loss junction cells.
* **Not supported:** H3 (adaptive efficiency over fixed worst-case PSF) and H4 (nominal audit vs bare ORCA). Adaptive and fixed had identical in-model paired completions, total time-to-completion with horizon assignment for unfinished tasks, modified joint ticks, shifted backups, and stall time. The smaller support did not change those observables; this is not a proof of exact command or trajectory equivalence. Against bare ORCA the OOD audit differed on one seed; nominal completion was inconclusive and total completions tied.
* **Baseline limitation narrowed, not erased:** Scene 5 produced distinct suffixes on all 50 DEV/OOD seeds, whereas the original four nominal scenes still produced none. The historical v1.9 disclosure was 0/1,157 distinct suffixes; it is not replaced by the corner statistic.
* **Both theorem assumptions were falsified in stress:** +30% speed and stale payload marked with advancing sequence and capture time each removed truth from adaptive reachable support in both scenes. No adaptive contact in those runs does not restore the guarantee. These are conditional F1/F2 results under centralized known-command replay, not distributed safety or F3 validation.

**Comparison labels.** A = adaptive ORCA filter (`DropoutSafe_OccReach_BackupCBF`); F = fixed `Naive_Inflated_PSF` on the same ORCA proposals; C = `OccAware_CMPC_BranchOpt`; L = retimed v1.8 `OccReach_BackupCBF`; B = bare heterogeneous ORCA. The CMPC benchmark is a matched vehicle-model adaptation of 05-OCCMPC, not the authors' software or a global optimum. Legacy is not a one-factor ablation: it has the original side guidance, first-feasible bank, and missing-frame semantics.

## Frozen confirmatory family

30 OOD seed pairs (5001–5030); exact two-sided signed-rank with midranks and zeros omitted; Holm across four primaries; descriptive 10,000-draw paired-seed percentile intervals. Effects are **adaptive minus comparator**, in percentage points. H1 is the dedicated nominal-latency (0.25 s observation + 0.25 s actuation) 8-s original-junction dropout anchor; H2 and H4 use the five nominal scenes; H3 gives equal weight to nominal and the scene/cell/mode-balanced envelope. Scene distributions and seed IDs for the original four scenes are shared with the archived v7 design: blind to new v8 outcomes, not newly drawn seed IDs or independent v7 replication.

| Primary | Effect (pp) | 95% interval | Nonzero pairs | Exact p | Holm p | Verdict |
| --- | --- | --- | --- | --- | --- | --- |
| H1 | -83.33 | [-96.67, -70.00] | 25 | 5.96e-08 | 2.384e-07 | Supported |
| H2 | 15.11 | [10.67, 19.61] | 30 | 4.88e-07 | 1.464e-06 | Supported |
| H3 | 0.00 | [0.00, 0.00] | 0 | 1 | 1 | Not supported |
| H4 | -0.67 | [-2.00, 0.00] | 1 | 1 | 1 | Not supported |

| Descriptive companion (completion) | Effect (pp) | 95% interval | Nonzero pairs | Unadjusted p |
| --- | --- | --- | --- | --- |
| H1 completion | 77.50 | [64.17, 89.17] | 25 | 5.96e-08 |
| H2 Scenes 1--4 | 18.89 | [13.33, 24.51] | 30 | 4.88e-07 |
| H2 Scene 5 | 0.00 | [0.00, 0.00] | 0 | 1 |
| H3 nominal | 0.00 | [0.00, 0.00] | 0 | 1 |
| H3 envelope | 0.00 | [0.00, 0.00] | 0 | 1 |
| H4 completion | 0.00 | [-1.33, 1.50] | 12 | 1 |

| H1 encoding | A tasks | L tasks | A contact / unresolved | L contact / unresolved |
| --- | --- | --- | --- | --- |
| Packet loss | 113/120 | 20/120 | 0/0 | 25/0 |
| Frozen capture | 113/120 | 20/120 | 0/0 | 25/0 |

All adaptive primary in-model audit and invariant gates passed. With no seed-level audit failures in a 30-seed panel, the one-sided exact 95% upper bound for the probability of a seed with any failure on that panel is 9.50% under independent seed sampling from the declared generator. This is not a field rate or a joint bound across selectable panels.

## Nominal panels and continuous recourse

### DEV

| Arm | Scenes 1–4 tasks | Scene 5 tasks | Audit failures (contacts + unresolved) / episodes | Scene-balanced finish (%) |
| --- | --- | --- | --- | --- |
| A | 263/300 | 20/20 | 0 + 0 / 100 | 92.50 |
| F | 263/300 | 20/20 | 0 + 0 / 100 | 92.50 |
| C | 187/300 | 20/20 | 0 + 0 / 100 | 80.33 |
| L | 294/300 | 20/20 | 0 + 0 / 100 | 98.08 |
| B | 231/300 | 20/20 | 8 + 0 / 100 | 85.42 |

| Scene / task denominator | A | F | C | L | B |
| --- | --- | --- | --- | --- | --- |
| 1 / 40 | 40 | 40 | 38 | 40 | 40 |
| 2 / 80 | 74 | 74 | 80 | 79 | 53 |
| 3 / 120 | 94 | 94 | 10 | 120 | 83 |
| 4 / 60 | 55 | 55 | 59 | 55 | 55 |
| 5 / 20 | 20 | 20 | 20 | 20 | 20 |

### OOD

| Arm | Scenes 1–4 tasks | Scene 5 tasks | Audit failures (contacts + unresolved) / episodes | Scene-balanced finish (%) |
| --- | --- | --- | --- | --- |
| A | 391/450 | 30/30 | 0 + 0 / 150 | 92.11 |
| F | 391/450 | 30/30 | 0 + 0 / 150 | 92.11 |
| C | 271/450 | 30/30 | 4 + 0 / 150 | 77.00 |
| L | 439/450 | 30/30 | 0 + 0 / 150 | 97.89 |
| B | 391/450 | 30/30 | 1 + 0 / 150 | 92.11 |

| Scene / task denominator | A | F | C | L | B |
| --- | --- | --- | --- | --- | --- |
| 1 / 60 | 60 | 60 | 50 | 60 | 60 |
| 2 / 120 | 110 | 110 | 104 | 118 | 110 |
| 3 / 180 | 138 | 138 | 27 | 178 | 138 |
| 4 / 90 | 83 | 83 | 90 | 83 | 83 |
| 5 / 30 | 30 | 30 | 30 | 30 | 30 |

| Split/panel | Active branch ticks | Distinct suffix ticks | Distinct (%) | Refined beyond best seed / feasible | No solve ticks |
| --- | --- | --- | --- | --- | --- |
| DEV / original | 713 | 0 | 0.00 | 9323/13115 | 0 |
| DEV / corner | 370 | 330 | 89.19 | 790/822 | 0 |
| OOD / original | 846 | 0 | 0.00 | 14040/19803 | 29 |
| OOD / corner | 555 | 495 | 89.19 | 1193/1236 | 0 |

The 8-hold optimizer has one two-hold shared block and one independently optimized six-hold block per risk. With nested circle constraints on the shared block, feasibility for full risk suffices there. Each projected common coordinate trial resimulates every suffix; a branch trial modifies only its own suffix. The certificate checks exact ramped arcs with chord-error enclosures against disks, walls and risk circles. Shifts, task/turn/yield/brake and single-mover profiles are starting points, not the optimized decision set. Improvement and feasibility counters distinguish refinement from merely generating guesses. On solve failure, braking is **not** counted as a certified CMPC commit. Passage of the CMPC circle checks is not a physical reach-support certificate.

* Scene 5 DEV: 20/20 seeds with distinct suffixes. Per-episode maximum differences peak at 1.880 m/s² acceleration, 1.630 rad/s yaw and 1.510 m/s endpoint speed.
* Scene 5 OOD: 30/30 seeds with distinct suffixes. Per-episode maximum differences peak at 1.880 m/s² acceleration, 1.630 rad/s yaw and 1.510 m/s endpoint speed.

The fixed geometry and launch domains, common braking prefix, and straight accelerating, speed-holding and braking suffix witnesses are in the [frozen protocol](../../experiments/dual_track_v8/l2_dropout_filtering/protocol.md) and [L2 conditional safety proof](../confirmatory_v7/THEORY_DROPOUT_SAFE_BACKUP.md). They certify different **feasible** futures: the nominal accelerating straight continuation enters the mid-risk disk; speed holding clears mid but enters full risk; continued braking clears full risk. They do not prescribe the particular optimizer solution at every tick. The witnesses are preflight tests, not extra launched episodes.

## Complete latency × outage operating envelope

Entries are **completion % / audit-failure episode count**, with per-mode episode denominator 30. No-outage counts are out of 30 and all other pooled counts are out of 60. A and F are given separately to make the exact tie visible. The last column is BranchOpt distinct / successful active branches. All tested mode pairs (one seed, scene, cell, and method at a time) agreed on completion, audit and clearance between packet loss and frozen capture; the separate mode summaries and the transport counters are retained in `result.json`. Mode agreement is a property of the modeled encodings, not two independent confirmations.

### Scene 2 — Original junction

| Aggregate latency (s) | Outage (s) | A | F | C | L | C distinct / active |
| --- | --- | --- | --- | --- | --- | --- |
| 0.10 | 0 | 94.17 / 0 | 94.17 / 0 | 80.00 / 6 | 99.17 / 0 | 0/766 |
| 0.10 | 1 | 94.17 / 0 | 94.17 / 0 | 80.00 / 12 | 99.17 / 0 | 0/1772 |
| 0.10 | 2 | 94.17 / 0 | 94.17 / 0 | 90.00 / 6 | 82.50 / 10 | 0/2226 |
| 0.10 | 4 | 92.50 / 0 | 92.50 / 0 | 99.17 / 0 | 0.00 / 60 | 60/3064 |
| 0.10 | 8 | 96.67 / 0 | 96.67 / 0 | 100.00 / 0 | 16.67 / 50 | 60/3030 |
| 0.25 | 0 | 95.00 / 0 | 95.00 / 0 | 81.67 / 5 | 98.33 / 0 | 0/865 |
| 0.25 | 1 | 95.00 / 0 | 95.00 / 0 | 81.67 / 10 | 98.33 / 0 | 0/1970 |
| 0.25 | 2 | 95.00 / 0 | 95.00 / 0 | 86.67 / 8 | 89.17 / 6 | 0/2276 |
| 0.25 | 4 | 95.00 / 0 | 95.00 / 0 | 100.00 / 0 | 0.00 / 60 | 66/2884 |
| 0.25 | 8 | 90.00 / 0 | 90.00 / 0 | 100.00 / 0 | 20.00 / 48 | 66/3102 |
| 0.40 | 0 | 95.00 / 0 | 95.00 / 0 | 86.67 / 4 | 100.00 / 0 | 0/829 |
| 0.40 | 1 | 95.00 / 0 | 95.00 / 0 | 86.67 / 8 | 100.00 / 0 | 0/1898 |
| 0.40 | 2 | 95.00 / 0 | 95.00 / 0 | 86.67 / 8 | 95.83 / 2 | 0/2216 |
| 0.40 | 4 | 97.50 / 0 | 97.50 / 0 | 100.00 / 0 | 0.00 / 60 | 54/2858 |
| 0.40 | 8 | 94.17 / 0 | 94.17 / 0 | 97.50 / 0 | 20.00 / 48 | 60/3146 |

### Scene 5 — Branch-divergent corner

| Aggregate latency (s) | Outage (s) | A | F | C | L | C distinct / active |
| --- | --- | --- | --- | --- | --- | --- |
| 0.10 | 0 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 420/510 |
| 0.10 | 1 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 712/892 |
| 0.10 | 2 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 510/690 |
| 0.10 | 4 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 36.67 / 38 | 300/480 |
| 0.10 | 8 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 36.67 / 38 | 308/488 |
| 0.25 | 0 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 440/530 |
| 0.25 | 1 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 704/884 |
| 0.25 | 2 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 474/654 |
| 0.25 | 4 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 26.67 / 44 | 240/420 |
| 0.25 | 8 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 26.67 / 44 | 240/420 |
| 0.40 | 0 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 487/547 |
| 0.40 | 1 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 880/1000 |
| 0.40 | 2 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 640/760 |
| 0.40 | 4 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 16.67 / 50 | 360/480 |
| 0.40 | 8 | 100.00 / 0 | 100.00 / 0 | 100.00 / 0 | 16.67 / 50 | 728/930 |

### Whole-envelope audit and costs

| Arm | Episodes | Tasks | Contact ep. | Unresolved ep. | Audit locus ext./wall/fleet | Min. lower bound (mm) | Retention fail ticks | Unverified commits |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | 1620 | 3873/4050 | 0 | 0 | 0/0/0 | 4.045 | 0 | 0 |
| F | 1620 | 3873/4050 | 0 | 0 | 0/0/0 | 4.045 | 0 | 0 |
| C | 1620 | 3768/4050 | 67 | 0 | 64/0/3 | -19.549 | 0 | 0 |
| L | 1620 | 2395/4050 | 608 | 0 | 608/0/0 | -85.579 | 1428 | 1396 |

Adaptive operation: 21,600 aged ticks, 3,264 retentions on aged ticks, 3,479 retentions overall, maximum age 8.20 s, and no over-budget age, belief misses, or unverified commits. All nominal/anchor/envelope adaptive and fixed audit/commit gates passed. In the episode selected before outcome analysis for Fig. 1, the fixed-age support from the same anchor extended up to 9.545 m beyond the adaptive front. Despite that geometric difference, the H3 efficiency effect was zero. Completion was not generally monotone in latency or outage. The finite grid supplies no interpolated threshold.

## Boundary falsifiers — not in the confirmatory family

Nominal aggregate latency (0.50 s); overspeed starts at release at 1.495 m/s, above the 1.15 m/s bound; forged replay uses the stale synthetic payload with capture time and sequence both advanced during the 8-s window. This is a model stress, not a network implementation. For speed, prior `{y}` predicts an upper front `y + 1.15 d`; before the cap the faster center is above it by `0.345 d`. For forged replay the apparent capture time is too recent, so a syntactically accepted observation can exclude true motion since the actual capture despite algebraic nesting. These break the two separate containment premises of Theorem 1.

| Scene | Stress | Arm | Seeds with truth outside / 30 | Contact ep. | Unresolved ep. | Completed tasks | Unverified commit ticks |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2 | +30% speed | A | 30 | 0 | 0 | 93/120 | 0 |
| 2 | +30% speed | F | 30 | 0 | 0 | 91/120 | 0 |
| 2 | +30% speed | C | 30 | 1 | 0 | 113/120 | 0 |
| 2 | +30% speed | L | 30 | 0 | 0 | 115/120 | 0 |
| 2 | +30% speed | B | 30 | 1 | 0 | 112/120 | 0 |
| 2 | Forged freshness | A | 30 | 0 | 0 | 90/120 | 0 |
| 2 | Forged freshness | F | 30 | 0 | 0 | 87/120 | 0 |
| 2 | Forged freshness | C | 30 | 12 | 0 | 68/120 | 0 |
| 2 | Forged freshness | L | 30 | 0 | 0 | 120/120 | 0 |
| 2 | Forged freshness | B | 30 | 25 | 0 | 20/120 | 0 |
| 5 | +30% speed | A | 30 | 0 | 0 | 30/30 | 0 |
| 5 | +30% speed | F | 30 | 0 | 0 | 30/30 | 0 |
| 5 | +30% speed | C | 30 | 0 | 0 | 30/30 | 0 |
| 5 | +30% speed | L | 30 | 0 | 0 | 30/30 | 0 |
| 5 | +30% speed | B | 30 | 4 | 0 | 26/30 | 0 |
| 5 | Forged freshness | A | 27 | 0 | 0 | 30/30 | 0 |
| 5 | Forged freshness | F | 27 | 0 | 0 | 30/30 | 0 |
| 5 | Forged freshness | C | 30 | 0 | 0 | 30/30 | 0 |
| 5 | Forged freshness | L | 30 | 26 | 0 | 4/30 | 0 |
| 5 | Forged freshness | B | 27 | 22 | 0 | 8/30 | 0 |

No adaptive contact occurred under either stress. This is not safety resilience: a certificate of a set that does not contain truth cannot support the claimed physical safety. Witnessed contacts in other arms are also reported even where their apparent completion rates are higher.

## Certificate, implementation and reproduction

The [L2 conditional safety proof](../confirmatory_v7/THEORY_DROPOUT_SAFE_BACKUP.md) states and proves the absolute-time nesting and retained-plan result. For a monotone bounded rail intruder, reach expands the front of each posterior interval and is monotone and a semigroup. An accepted frame intersects the propagated support; an untrusted one supplies no new negative evidence. Matched future supports therefore cannot grow even though relative-age supports do. Certify the first editable hold and the joint braking tail with continuous swept margins. Reapplying the same stored controls starts from the same committed endpoint; appending zero is safe because the tail stops outside the entire reachable lane closure. The fixed PSF uses an 8.50-s lag at all screenings and retains the issuance-anchored physical certificate rather than presuming that newly overpadded screens nest. No peer padding is needed under exact fleet replay.

- **Start/transport checks:** 1,210 seed–scene–cell native preflights, 50 corner witnesses, **0 launch adjustments**. Native self-checks exercise within-hold contact, fractional replay, terminal intrusion, braking-tail rejection, transport gating and the two formal containment counterexamples.
- **Nominal proposal parity:** 500 filter-to-bare comparisons, 56,316 bit-exact paired joint proposals through the first filter modification when reached; thereafter the same law sees different closed-loop states.
- **Reproduction:** run `python -B experiments/dual_track_v8/l2_dropout_filtering/run_p05_v8.py --verify` from the repository root. The native runner always rebuilds and runs twice synchronously and unloads/removes the DLL and build objects on exit. Per pass: 8,450 episodes; 7.22 s and 7.30 s including compilation; **14.53 s total** (60-s target). Canonical untimed SHA-256: `a23fdcf49f4385db219c2eaa942c0f815a1ae77a1c3c8e7f96ef68f544c7dabd` (14,275,671 bytes). Both byte strings and digests matched; timings are excluded.
- **Scholarly packaging:** verified bibliography and all four compilation commands exited 0; 8-page IEEEtran PDF, no undefined citations/references or overfull boxes, three vector figures. The local MiKTeX lacks PSNFSS Times metrics, so the camera-ready layout preview uses the unchanged IEEEtran class with Computer Modern fonts.
- **Scope:** no distributed peer dropout, real packet security, clock synchronization error, asynchronous/jittered actuation, uncertain braking/shape/pose, unexpected objects, map/visibility error, or new entrants. Task deletion assumes a separated exit. No liveness/mission completion theorem. Clock observations are not worst-case execution bounds. F3 would require bounded physical plant deviations, calibrated perception, verified actuation handoff, facility measurement and independent field evaluation.

| Arm | Largest nominal OOD per-scene per-decision P99 (ms) |
| --- | --- |
| A | 0.178 |
| F | 0.170 |
| C | 2.531 |
| L | 0.089 |
| B | 0.021 |

[Protocol](../../experiments/dual_track_v8/l2_dropout_filtering/protocol.md) · [Native kernel](../../experiments/dual_track_v8/l2_dropout_filtering/control_kernel_v8.cpp) · [Runner](../../experiments/dual_track_v8/l2_dropout_filtering/run_p05_v8.py) · [Verified result JSON](DUAL_TRACK_V8_SUMMARY_MANIFEST.json)
