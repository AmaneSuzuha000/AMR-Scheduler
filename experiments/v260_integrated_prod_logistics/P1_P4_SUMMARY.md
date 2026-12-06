# Plan v14 (`v2.6.0`) — P1–P4 | `v260_p1_p4`

## P1 — Runtime and verification

`integrated_model.py` defines seeded `LIGHT`/`STANDARD`/`HEAVY` assignments, stage multipliers, bogie and wheelset rework draws, class due windows and tardiness weights. `UnifiedSession` accepts five optional schedule controls; existing defaults preserve legacy processing and FIFO. `resolve_preset` resolves `M2-Ext-Matched` without changing the legacy preset inventory. The engine applies the overrides to live carrier inventory, station slots, queue selection and wheelset infeed. Dispatcher context reports due-date slack, downstream queue work and nested parent–child criticality.

The required combined gate (`python -m pytest Tests/test_v260_plan14_gates.py Tests/test_v251_p0_credibility_gates.py Tests/test_v250_plan13_gates.py -q`) exited 0. Repeated with `-o addopts=''` to show the count: **30 passed, 0 failures** (20 Plan v14, 4 v2.5.1, 6 v2.5.0). The extended compatibility suite (RF-MARS, unified session, shifts, custody, whole line, fleet and algorithms) reported **77 passed**. The nested gate completed 4/4 wagons, reconciled receipt-based custody histories, and verified 32 RF delivery receipts, 1.0 completed-wagon BOM coverage and zero unreleased cross-line or ASRS transfers.

## P2 — Bottleneck sweep and regime calibration

`run_p2_bottleneck_sweep.py` ran **162 factorial + 45 calibration runs** with **16 workers** in **1,421.81 s**. The paired sweep covered 50/75/100 wagons, 40/70/100 AGVs and 16/24-hour shifts on seeds 10001–10003. Durations were normalized against the flat model for the same workload and class probabilities; work includes processing, rework and the coupled device recipe, not transfer, queue or calendar dwell.

| Model | Expected work / flat | Mean completion | Mean completed-wagon turnaround (s) |
|---|---:|---:|---:|
| M2-Std | 1.000000 | 38.15% | 27,892.94 |
| M2-Ext | 1.082573 | 42.62% | 30,640.39 |
| M2-Ext-Matched | 1.000000 | 42.57% | 30,198.63 |

Maximum paired relative matching error: **0.0**. Raw nesting added **8.26%** expected machine work on average. At equal work, the nested model still showed higher mean completion and longer mean completed-wagon turnaround than the flat model; turnaround excludes unfinished wagons. Pooled completion was **68.11% / 34.52% / 20.70%** at 50/75/100 wagons, **40.58% / 36.85% / 45.91%** at 40/70/100 AGVs, and **26.33% / 55.89%** at 16/24 hours. The pooled fleet result is not monotonic.

Each cell is **mean completion / mean class-due-date on-time rate / mean turnaround of completions (s)** over three seeds. Due-date and completion rates use all released wagons as the denominator. FIFO/SPT use the same guarded plant, greedy admission and no route chaining; the BMF-FJ configuration also uses coupled station priority and chaining.

| Regime | FIFO + nearest | SPT + nearest | BMF-FJ + coupled lookahead |
|---|---:|---:|---:|
| R1 Nominal joint feasibility | 100.00% / 30.00% / 12,695.05 | 100.00% / 30.00% / 12,545.11 | 100.00% / 48.67% / 8,927.48 |
| R2 Main-line bottleneck | 7.00% / 2.00% / 20,007.92 | 8.00% / 2.00% / 26,710.59 | 17.33% / 1.33% / 26,498.91 |
| R3 Fleet-constrained bottleneck | 13.85% / 1.54% / 25,349.80 | 15.38% / 1.54% / 25,601.38 | 13.33% / 1.54% / 21,806.85 |
| R4 Nested coupling stress | 17.78% / 0.00% / 31,795.28 | 17.33% / 0.00% / 33,627.56 | 25.78% / 0.00% / 32,064.77 |
| R5 Mixed tight-window peak | 4.81% / 0.00% / 29,341.53 | 5.56% / 0.00% / 30,950.88 | 12.59% / 0.00% / 31,414.32 |

R1 BMF-FJ completed **50/50 on each seed**, with per-seed mean turnarounds **9,640.08 / 9,827.86 / 7,314.50 s**. Counts individually within 3 hours were **32 / 31 / 48**; the 3-hour criterion is a mean, not a per-wagon guarantee. Every naive R2–R5 run was below the completion ceiling. R4 and R5 had zero on-time completions under all three tested policies, so on-time rate alone does not distinguish them. R4 drew 21/23/32 wheelset reworks across the three seeds.

## P3–P4 — Exact model and OR baselines

`run_p3_p4_exact_benchmark.py` ran **20 instances** (seeds 10051–10070), with **16 processes**, 2 CP-SAT threads per process and a **60 s** solver time limit per instance in **64.64 s** overall. The integer-minute model uses nested precedence, cumulative bay pools, and compatible AGV tours with loaded durations and sequence-dependent empty moves. CP-SAT proved **11 optimal**; **9 feasible incumbents** retained a nonzero gap. The independent verifier accepted **120/120 schedules**, with **0 errors** and **0 negative gaps** against the lower bound among the 100 baseline schedules.

Each objective entry is **mean objective / mean gap** over five instances. CP-SAT gap is `(incumbent − bound) / incumbent`; baseline gap is `(baseline − bound) / bound`. The latter is a bound-based gap, not a measured distance to the unknown optimum on timed-out instances.

| Wagons | CP-SAT optimal / with gap | CP-SAT | B0 FIFO | B1 EDD | B2 CR | B3 decomposition | B4 local search |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 3 | 5 / 0 | 928.80 / 0.00% | 975.00 / 4.86% | 979.40 / 5.37% | 971.20 / 4.53% | 958.40 / 3.17% | 941.40 / 1.37% |
| 4 | 5 / 0 | 1164.80 / 0.00% | 1261.20 / 8.28% | 1232.40 / 5.96% | 1227.00 / 5.37% | 1244.00 / 6.64% | 1197.60 / 2.75% |
| 5 | 1 / 4 | 1158.60 / 4.68% | 1234.80 / 12.20% | 1253.40 / 14.04% | 1217.20 / 11.08% | 1274.40 / 15.31% | 1199.40 / 9.37% |
| 6 | 0 / 5 | 1328.00 / 16.08% | 1474.40 / 35.99% | 1456.40 / 33.30% | 1437.20 / 32.05% | 1579.40 / 44.20% | 1404.80 / 29.00% |

Artifacts: [P2 sweep](p2_bottleneck_sweep.json), [P3–P4 benchmark](p3_p4_exact_benchmark.json), [SHA-256 manifest](manifest.sha256). The frozen-path diff listed only the pre-existing `amr_sched/simulation.py`, whose Git blob hash was unchanged. `web/server.py` had no `wheelset-1` match. The created/edited artifacts passed the host-path scan.
