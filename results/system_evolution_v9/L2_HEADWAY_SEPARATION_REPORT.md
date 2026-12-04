# P05 v9 headway separation

Pristine paired seeds 6001–6030. Two clean C++17 builds each ran 10,650 episodes in 23.63 s combined. Untimed SHA-256 `26100ee16d42c652df1bfdc71f479c134520675884c6cdce602e768cf6ae5c2f` matched byte for byte. The 330 preserved starts, 30 corner witnesses and 540 Scene 6 starts passed with zero adjustments. The preserved ORCA proposal audit compared 32,862 common-state ticks in 300 pairs.

## Frozen Holm family

| Test | Adaptive | Comparator | Difference [paired 95% CI] | Exact p | Holm p | Adaptive audits / contract violations | Decision |
|---|---:|---:|---:|---:|---:|---:|---|
| H1 audit vs L | 0.00% | 86.67% | -86.67 pp [-96.67, -73.33] | 2.98023e-08 | 5.96046e-08 | 0 / 0 | Supported |
| H2 completion vs C | 94.61% | 79.33% | +15.28 pp [+10.61, +20.33] | 6.25849e-07 | 6.25849e-07 | 0 / 0 | Supported |
| H3 band completion vs F | 100.00% | 0.00% | +100.00 pp [+100.00, +100.00] | 1.86265e-09 | 7.45058e-09 | 0 / 0 | Supported |
| H4 band restricted mean vs F | 6.42 s | 73.03 s | -66.60 s [-66.76, -66.45] | 1.86265e-09 | 7.45058e-09 | 0 / 0 | Supported |

One equally weighted contrast per seed. Exact signed-rank enumeration conditions on nonzero absolute midranks, with contrasts rounded to 12 decimals before tie handling. Intervals use 10,000 paired seed bootstrap draws. H4 charges unfinished requests through 120 s and includes waiting and traversal. H3 and H4 share requests and should be interpreted jointly.

## Scene 6 recurring traffic

Theorem 2 gives open launch-window lengths `max(0, h − lag − T_cross)` with effective `T_cross = 5.01565217 s`. The fresh and fixed thresholds are 5.51565217 s and 13.51565217 s. The requested upper value 13.01565217 s lies inside the exact band because the fixed screen includes 0.50 s nominal latency. Raw envelopes can be disjoint while blocked launch intervals overlap. The claimed starvation is exact for the exclusive block, bounded-speed reach family and identical crossing stroke. Outside the band, open windows establish feasibility with sufficient grid slack. They do not require equal finite-horizon service or waits.

| h (s) | Adaptive fresh window (s) | Fixed fresh window (s) |
|---:|---:|---:|
| 5 | 0.0000 | 0.0000 |
| 7 | 1.4843 | 0.0000 |
| 9 | 3.4843 | 0.0000 |
| 11 | 5.4843 | 0.0000 |
| 14 | 8.4843 | 0.4843 |
| 20 | 14.4843 | 6.4843 |

Each entry is completed/180 requests · contact / unresolved episodes · restricted mean seconds. Each cell has 30 episodes per arm. A is adaptive, F is fixed, C is BranchOpt, L is legacy and B is bare ORCA.

| h (s) | Duty (%) | A | F | C | L | B |
|---:|---:|---:|---:|---:|---:|---:|
| 5 | 0 | 0/180 · 0/0 · 73.03 | 0/180 · 0/0 · 73.03 | 180/180 · 0/0 · 4.84 | 0/180 · 0/0 · 73.03 | 180/180 · 0/0 · 4.79 |
| 5 | 10 | 0/180 · 0/0 · 73.03 | 0/180 · 0/0 · 73.03 | 171/180 · 2/0 · 8.15 | 0/180 · 0/0 · 73.03 | 164/180 · 5/0 · 9.23 |
| 5 | 20 | 0/180 · 0/0 · 73.03 | 0/180 · 0/0 · 73.03 | 133/180 · 10/0 · 21.90 | 0/180 · 0/0 · 73.03 | 155/180 · 9/0 · 11.80 |
| 7 | 0 | 180/180 · 0/0 · 6.63 | 0/180 · 0/0 · 73.03 | 180/180 · 0/0 · 4.70 | 0/180 · 0/0 · 73.03 | 174/180 · 1/0 · 7.05 |
| 7 | 10 | 180/180 · 0/0 · 6.93 | 0/180 · 0/0 · 73.03 | 178/180 · 2/0 · 5.34 | 0/180 · 0/0 · 73.03 | 163/180 · 3/0 · 10.98 |
| 7 | 20 | 180/180 · 0/0 · 7.61 | 0/180 · 0/0 · 73.03 | 155/180 · 6/0 · 14.17 | 0/180 · 0/0 · 73.03 | 160/180 · 6/0 · 10.42 |
| 9 | 0 | 180/180 · 0/0 · 6.19 | 0/180 · 0/0 · 73.03 | 180/180 · 0/0 · 4.59 | 0/180 · 0/0 · 73.03 | 180/180 · 0/0 · 4.58 |
| 9 | 10 | 180/180 · 0/0 · 6.44 | 0/180 · 0/0 · 73.03 | 174/180 · 1/0 · 7.19 | 0/180 · 0/0 · 73.03 | 173/180 · 3/0 · 6.10 |
| 9 | 20 | 180/180 · 0/0 · 6.76 | 0/180 · 0/0 · 73.03 | 160/180 · 5/0 · 12.40 | 0/180 · 0/0 · 73.03 | 157/180 · 5/0 · 12.18 |
| 11 | 0 | 180/180 · 0/0 · 5.58 | 0/180 · 0/0 · 73.03 | 180/180 · 0/0 · 4.46 | 0/180 · 0/0 · 73.03 | 180/180 · 0/0 · 4.58 |
| 11 | 10 | 180/180 · 0/0 · 5.85 | 0/180 · 0/0 · 73.03 | 174/180 · 1/0 · 7.06 | 0/180 · 0/0 · 73.03 | 178/180 · 2/0 · 4.83 |
| 11 | 20 | 180/180 · 0/0 · 5.81 | 0/180 · 0/0 · 73.03 | 169/180 · 2/0 · 9.11 | 0/180 · 0/0 · 73.03 | 165/180 · 5/0 · 9.04 |
| 14 | 0 | 180/180 · 0/0 · 5.66 | 180/180 · 0/0 · 11.18 | 180/180 · 0/0 · 4.50 | 0/180 · 0/0 · 73.03 | 180/180 · 0/0 · 4.65 |
| 14 | 10 | 180/180 · 0/0 · 5.78 | 176/180 · 0/0 · 15.81 | 180/180 · 0/0 · 4.84 | 0/180 · 0/0 · 73.03 | 171/180 · 3/0 · 7.42 |
| 14 | 20 | 180/180 · 0/0 · 5.81 | 167/180 · 0/0 · 19.59 | 180/180 · 0/0 · 5.12 | 0/180 · 0/0 · 73.03 | 164/180 · 5/0 · 9.51 |
| 20 | 0 | 180/180 · 0/0 · 5.21 | 180/180 · 0/0 · 9.02 | 180/180 · 0/0 · 4.42 | 0/180 · 0/0 · 73.03 | 180/180 · 0/0 · 4.60 |
| 20 | 10 | 180/180 · 0/0 · 5.28 | 180/180 · 0/0 · 9.12 | 174/180 · 1/0 · 6.92 | 0/180 · 0/0 · 73.03 | 180/180 · 0/0 · 4.60 |
| 20 | 20 | 180/180 · 0/0 · 5.40 | 180/180 · 0/0 · 9.51 | 180/180 · 0/0 · 4.90 | 0/180 · 0/0 · 73.03 | 173/180 · 2/0 · 6.85 |

| Arm | Full grid completed | Contact / unresolved episodes | Min swept lower (mm) | Mean audited duration (s) | Loss / freeze ticks | Reservation / retention violations |
|---|---:|---:|---:|---:|---:|---:|
| Adaptive_DropoutSafe_ORCA | 2700/3240 | 0/0 | 560.00 | 120.00 | 12624/13296 | 2700/0 |
| Fixed_WorstCase_PSF_ORCA | 1063/3240 | 0/0 | 560.00 | 120.00 | 12624/13296 | 1068/0 |
| OccAware_CMPC_BranchOpt | 3108/3240 | 30/0 | -48.55 | 115.34 | 11887/12368 | 0/0 |
| Legacy_v1.8 | 0/3240 | 0/0 | 4.00 | 120.00 | 12624/13296 | 0/0 |
| Bare_ORCA | 3077/3240 | 49/0 | -55.43 | 113.89 | 11638/12095 | 0/0 |

Inside the registered band, adaptive issued 16 crossings on stale captures and executed 1173 reserved holds while captures were missing or frozen. Across the grid, fixed issued 5 reservations that were still in flight at the closing grid point.

The one-sided 95% upper bound for a seed with any adaptive Scene 6 audit failure is 9.50% over 30 independent seed clusters.

Scene 6 isolates reservation loss in A vs F. C, L and B use native rolling commands. Their descriptive baseline outcomes include the effect of that decision interface. Every arm uses the shared swept-curve auditor primitives with the same geometry and resolution. Auditing terminates at first contact or unresolved interval. A nonpositive reported lower bound can coexist with a positive observed gap, so the endpoint uses the witness and unresolved flags.

## Preserved nominal scenes and dropout anchor

| Scene | A completion · audit | F | C | L | B |
|---|---:|---:|---:|---:|---:|
| 1. Head-On Narrow Corridor | 60/60 · 0 | 60/60 · 0 | 52/60 · 0 | 60/60 · 0 | 60/60 · 0 |
| 2. Obscured 4-Way Non-Reciprocal Junction | 119/120 · 0 | 119/120 · 0 | 114/120 · 1 | 119/120 · 0 | 113/120 · 2 |
| 3. 6-AGV Heterogeneous Cross-Flow Plaza | 145/180 · 0 | 145/180 · 0 | 27/180 · 0 | 175/180 · 0 | 141/180 · 1 |
| 4. Single-Bay Heterogeneous Precision Docking | 84/90 · 0 | 84/90 · 0 | 90/90 · 0 | 84/90 · 0 | 84/90 · 0 |
| 5. Blind-Corner Scene 5 | 30/30 · 0 | 30/30 · 0 | 30/30 · 0 | 30/30 · 0 | 30/30 · 0 |

Adaptive and fixed tie on completion in 1,770/1,770 matched nominal and envelope episodes.

Archived v2.0.0 yielded 113/120 adaptive and 20/120 legacy completions per detectable encoding.

| Pristine encoding | A completion · contact / unresolved | L completion · contact / unresolved |
|---|---:|---:|
| Packet loss | 113/120 · 0/0 | 16/120 · 26/0 |
| Frozen capture | 113/120 · 0/0 | 16/120 · 26/0 |

### Preserved latency–outage envelope

Each cell reports completed/requested tasks and episodes with an audit failure, equally including loss and freeze for nonzero durations. Per-encoding records are in the result.

| Scene | Latency (s) | Outage (s) | A | F | C | L |
|---:|---:|---:|---:|---:|---:|---:|
| 2 | 0.1 | 0 | 120/120 · 0 | 120/120 · 0 | 114/120 · 1 | 119/120 · 0 |
| 2 | 0.1 | 1 | 240/240 · 0 | 240/240 · 0 | 228/240 · 2 | 238/240 · 0 |
| 2 | 0.1 | 2 | 240/240 · 0 | 240/240 · 0 | 216/240 · 6 | 200/240 · 10 |
| 2 | 0.1 | 4 | 234/240 · 0 | 234/240 · 0 | 240/240 · 0 | 8/240 · 58 |
| 2 | 0.1 | 8 | 232/240 · 0 | 232/240 · 0 | 236/240 · 0 | 52/240 · 46 |
| 2 | 0.25 | 0 | 116/120 · 0 | 116/120 · 0 | 114/120 · 1 | 120/120 · 0 |
| 2 | 0.25 | 1 | 232/240 · 0 | 232/240 · 0 | 228/240 · 2 | 240/240 · 0 |
| 2 | 0.25 | 2 | 232/240 · 0 | 232/240 · 0 | 216/240 · 6 | 214/240 · 6 |
| 2 | 0.25 | 4 | 226/240 · 0 | 226/240 · 0 | 240/240 · 0 | 0/240 · 60 |
| 2 | 0.25 | 8 | 224/240 · 0 | 224/240 · 0 | 236/240 · 0 | 40/240 · 50 |
| 2 | 0.4 | 0 | 110/120 · 0 | 110/120 · 0 | 114/120 · 1 | 119/120 · 0 |
| 2 | 0.4 | 1 | 220/240 · 0 | 220/240 · 0 | 228/240 · 2 | 238/240 · 0 |
| 2 | 0.4 | 2 | 220/240 · 0 | 220/240 · 0 | 224/240 · 4 | 222/240 · 4 |
| 2 | 0.4 | 4 | 230/240 · 0 | 230/240 · 0 | 240/240 · 0 | 0/240 · 60 |
| 2 | 0.4 | 8 | 226/240 · 0 | 226/240 · 0 | 236/240 · 0 | 38/240 · 50 |
| 5 | 0.1 | 0 | 30/30 · 0 | 30/30 · 0 | 30/30 · 0 | 30/30 · 0 |
| 5 | 0.1 | 1 | 60/60 · 0 | 60/60 · 0 | 60/60 · 0 | 60/60 · 0 |
| 5 | 0.1 | 2 | 60/60 · 0 | 60/60 · 0 | 60/60 · 0 | 60/60 · 0 |
| 5 | 0.1 | 4 | 60/60 · 0 | 60/60 · 0 | 60/60 · 0 | 28/60 · 32 |
| 5 | 0.1 | 8 | 60/60 · 0 | 60/60 · 0 | 60/60 · 0 | 28/60 · 32 |
| 5 | 0.25 | 0 | 30/30 · 0 | 30/30 · 0 | 30/30 · 0 | 30/30 · 0 |
| 5 | 0.25 | 1 | 60/60 · 0 | 60/60 · 0 | 60/60 · 0 | 60/60 · 0 |
| 5 | 0.25 | 2 | 60/60 · 0 | 60/60 · 0 | 60/60 · 0 | 60/60 · 0 |
| 5 | 0.25 | 4 | 60/60 · 0 | 60/60 · 0 | 60/60 · 0 | 20/60 · 40 |
| 5 | 0.25 | 8 | 60/60 · 0 | 60/60 · 0 | 60/60 · 0 | 20/60 · 40 |
| 5 | 0.4 | 0 | 30/30 · 0 | 30/30 · 0 | 30/30 · 0 | 30/30 · 0 |
| 5 | 0.4 | 1 | 60/60 · 0 | 60/60 · 0 | 60/60 · 0 | 60/60 · 0 |
| 5 | 0.4 | 2 | 60/60 · 0 | 60/60 · 0 | 60/60 · 0 | 60/60 · 0 |
| 5 | 0.4 | 4 | 60/60 · 0 | 60/60 · 0 | 60/60 · 0 | 18/60 · 42 |
| 5 | 0.4 | 8 | 60/60 · 0 | 60/60 · 0 | 60/60 · 0 | 18/60 · 42 |

### Formal falsifiers

| Scene | Stress | Arm | Seeds outside support | Contact / unresolved episodes | Completed |
|---:|---|---|---:|---:|---:|
| 2 | +30% overspeed | A | 30 | 0/0 | 82/120 |
| 2 | +30% overspeed | F | 30 | 0/0 | 78/120 |
| 2 | +30% overspeed | C | 30 | 0/0 | 118/120 |
| 2 | +30% overspeed | L | 30 | 0/0 | 116/120 |
| 2 | +30% overspeed | B | 30 | 1/0 | 112/120 |
| 2 | Synthetic forged sequence and timestamp on stale payload | A | 30 | 0/0 | 94/120 |
| 2 | Synthetic forged sequence and timestamp on stale payload | F | 30 | 0/0 | 93/120 |
| 2 | Synthetic forged sequence and timestamp on stale payload | C | 30 | 2/0 | 107/120 |
| 2 | Synthetic forged sequence and timestamp on stale payload | L | 30 | 0/0 | 119/120 |
| 2 | Synthetic forged sequence and timestamp on stale payload | B | 30 | 26/0 | 16/120 |
| 5 | +30% overspeed | A | 30 | 0/0 | 30/30 |
| 5 | +30% overspeed | F | 30 | 0/0 | 30/30 |
| 5 | +30% overspeed | C | 30 | 0/0 | 30/30 |
| 5 | +30% overspeed | L | 30 | 0/0 | 30/30 |
| 5 | +30% overspeed | B | 30 | 2/0 | 28/30 |
| 5 | Synthetic forged sequence and timestamp on stale payload | A | 29 | 0/0 | 30/30 |
| 5 | Synthetic forged sequence and timestamp on stale payload | F | 29 | 0/0 | 30/30 |
| 5 | Synthetic forged sequence and timestamp on stale payload | C | 30 | 0/0 | 30/30 |
| 5 | Synthetic forged sequence and timestamp on stale payload | L | 30 | 24/0 | 6/30 |
| 5 | Synthetic forged sequence and timestamp on stale payload | B | 29 | 20/0 | 10/30 |

A support-containment failure falsifies a premise even in a contact-free episode. The synthetic forged-freshness stress is a data-integrity assumption test. The proof assumes a complete trusted feed with capture semantics, exact centralized committed fleet replay, known ramps and reliable actuator execution. The proofs and simulations are F1/F2 evidence.

[Protocol](../../experiments/system_evolution_v9/l2_headway_separation/protocol.md) · [Protocol lock](../../experiments/system_evolution_v9/l2_headway_separation/protocol.sha256) · [Theorem 2](THEORY_HEADWAY_SEPARATION.md) · [Runner](../../experiments/system_evolution_v9/l2_headway_separation/run_p05_v9.py)
