# P03 Track B · Congestion-aware dispatch in RF-MARS

**The full CA policy met the registered workshop-transfer criterion.** Supported hypotheses were H1, H2, H3 (3/4). The total background floor cleared the registered zero-task margin, with a paired difference of **+6.42 [+3.61, +9.21] tasks/day**.

## Operating regime and controls

Each day offers 112 wagons in eight waves and 780 background moves. The fleet has six Heavy, 16 Medium and 12 Light AGVs. The two bays per stage have 1.5× nominal service rate. All arms share the Workshop-E routes, four-branch DAG, DETA, delay marks, closures, and day boundary. The original v8 workshop adapter is the zero-shot comparator. The historical v8 panel reported a loss of 0.64 wagons/day under zero-shot transfer, in a workload where the DETA analytical arm could finish 96/96. Here the baseline leaves room for a dispatch gain.

## Blind confirmation, 8101–8130

| Test | Comparator | Endpoint | Mean difference [95% CI] | Nonzero days | Exact p | Holm p | Supported |
|---|---|---|---:|---:|---:|---:|---|
| H1 | Analytical_OR | wagons | +5.14 [+4.07, +6.25] | 29/30 | 3.7253e-09 | 1.1176e-08 | Yes |
| H2 | Analytical_OR | compliance_pp | +19.04 [+14.48, +24.14] | 30/30 | 1.8626e-09 | 7.4506e-09 | Yes |
| H3 | ZeroShot_SG_LADP | compliance_pp | +18.94 [+14.29, +23.83] | 30/30 | 1.3039e-08 | 2.6077e-08 | Yes |
| H4 | CA_SG_LADP_NoMeso | compliance_pp | -1.10 [-2.65, +0.34] | 28/30 | 0.16174 | 0.16174 | No |

Five-fit means enter the paired differences within each seed. The 10,000-resample paired intervals are pointwise. Compliance includes releases with 3 h of available observation time. H4 masks the shadow term in both scoring passes and the feature vector with the checkpoints held fixed.

| Policy | Wagons/day | Demand % | ≤3 h % | Background/day | Heavy background/day | Heavy misallocation % | Kitting min | P95 h |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Analytical_OR | 100.90 | 90.09 | 70.01 | 745.37 | 409.50 | 0.00 | 63.78 | 3.79 |
| ZeroShot_SG_LADP | 101.17 | 90.33 | 70.11 | 745.50 | 409.63 | 0.03 | 61.47 | 3.79 |
| CA_SG_LADP_NoMeso | 106.53 | 95.12 | 90.15 | 751.63 | 405.39 | 5.07 | 68.44 | 3.18 |
| CA_SG_LADP_Meso | 106.04 | 94.68 | 89.05 | 751.79 | 405.51 | 5.10 | 69.56 | 3.22 |
| Coupled_Analytical_Meso | 106.97 | 95.51 | 89.32 | 748.00 | 401.77 | 5.28 | 68.88 | 3.20 |

Heavy misallocation counts non-Heavy starts on Heavy robots when revealed or announced Heavy work exists. Kitting wait is from first return to assembly start among observed assembly starts. P95 uses finished wagons only. The finite-day WIP accounting below includes unfinished wagons.

| Policy | Heavy occupied % | Assembly busy % | WIP (wagons) | Boundary WIP term | Reverse wait min | Pending background/day |
|---|---:|---:|---:|---:|---:|---:|
| Analytical_OR | 96.90 | 28.77 | 12.46 | 1.23 | 34.83 | 30.17 |
| ZeroShot_SG_LADP | 96.89 | 28.79 | 12.38 | 1.20 | 35.00 | 29.57 |
| CA_SG_LADP_NoMeso | 94.82 | 30.40 | 11.07 | 0.58 | 24.21 | 24.29 |
| CA_SG_LADP_Meso | 94.75 | 30.25 | 11.13 | 0.64 | 24.02 | 24.17 |
| Coupled_Analytical_Meso | 94.77 | 30.51 | 11.12 | 0.53 | 25.36 | 27.90 |

## Paired monitors and initialization sensitivity

| Full CA minus comparator | Background/day | Heavy background/day | Heavy misallocation pp | Kitting min | P95 h | Wagons/day | Compliance pp |
|---|---:|---:|---:|---:|---:|---:|---:|
| Analytical_OR | +6.42 [+3.61, +9.21] | -3.99 [-7.15, -1.07] | +5.10 [+4.91, +5.28] | +5.78 [+3.65, +7.96] | -0.58 [-0.75, -0.42] | +5.14 [+4.07, +6.25] | +19.04 [+14.48, +24.14] |
| CA_SG_LADP_NoMeso | +0.15 [-1.29, +1.63] | +0.12 [-1.31, +1.58] | +0.03 [-0.16, +0.21] | +1.11 [-0.42, +2.80] | +0.03 [-0.02, +0.09] | -0.49 [-0.97, +0.02] | -1.10 [-2.65, +0.34] |
| Coupled_Analytical_Meso | +3.79 [+0.08, +7.81] | +3.74 [+0.05, +7.77] | -0.18 [-0.53, +0.12] | +0.68 [-2.16, +3.49] | +0.01 [-0.10, +0.13] | -0.93 [-1.84, -0.01] | -0.27 [-3.22, +2.61] |

The coupled analytical control uses the new search and analytical costs with zero learned continuation. Its paired contrasts are descriptive and show the incremental effect of the fitted term. The Heavy background row is a separate diagnostic with no registered margin.

| Policy | Wagons/day SD | Compliance pp SD | Background/day SD | Heavy background/day SD | Kitting min SD | P95 h SD |
|---|---:|---:|---:|---:|---:|---:|
| CA_SG_LADP_Meso | 0.324 | 1.055 | 1.712 | 1.761 | 1.172 | 0.056 |
| CA_SG_LADP_NoMeso | 0.176 | 0.636 | 1.799 | 1.784 | 0.792 | 0.051 |

## DEV floor, audits and replay

DEV Analytical OR averaged 102.15 wagons/day, 74.80% compliance and 748.65 background tasks/day. The training multiplier was 9. The deployment multiplier selected by the four-task DEV reserve was **9**.

| Candidate multiplier | Wagon/day | Compliance % | Background Δ/day vs OR | Heavy background/day |
|---|---:|---:|---:|---:|
| 0 | 108.61 | 97.30 | -3.92 | 391.00 |
| 3 | 108.02 | 96.30 | -0.77 | 394.14 |
| 6 | 107.70 | 94.79 | +2.68 | 397.53 |
| 9 | 106.87 | 92.57 | +6.10 | 400.99 |
| 12 | 106.33 | 88.23 | +7.20 | 401.95 |
| 15 | 104.78 | 83.25 | +9.24 | 404.10 |

Audited totals were 0 illegal, 0 resource overlap, 0 blocked overlap, 0 precedence, 0 bay overlaps, 0 booking overlap, 0 booking blocked. The route adapter passed 1,920 receipt and schema checks per build. Every day reconciled the discrete WIP integral with observed completed and censored residence times.

Two clean builds reproduced the DEV checkpoint and 390 OOD day-arm-fit runs per pass in 19.21 s total. Untimed SHA-256 `6af55c0e60ba0851d0c31e0e745fa357835264f9d3a282425a4a6b95afdcfa15`. Protocol SHA-256 `379d668b29c1e35186a385595218c6826afde1964a6a75c766750bbbefcda338`. Checkpoint SHA-256 `708633930309d1eaadc062f00ae9fc6b7d866777ae1118ff26703507bea969f6`.

The toll is the gradient of a convex booking potential over two offset grids. It prices committed reservations via route footprints under a shared snapshot. Temporal admission rechecks each commit. A local congestion price can change who enters a corridor without reducing end-to-end kitting delay. The reported audits and performance apply to modeled F1/F2 execution.

[Frozen protocol](../../experiments/system_evolution_v9/l4_congestion_transfer/protocol.md) · [Registration](../../experiments/system_evolution_v9/l4_congestion_transfer/registration.json) · [DEV checkpoints](../../experiments/system_evolution_v9/l4_congestion_transfer/ca_sg_ladp_dev_weights.json) · [Runner](../../experiments/system_evolution_v9/l4_congestion_transfer/run_track_b_l4_v9.py)
