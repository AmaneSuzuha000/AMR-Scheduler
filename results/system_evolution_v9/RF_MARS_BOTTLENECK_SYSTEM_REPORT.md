# Bottleneck-aware planning and control of robotic intralogistics systems

**1/4 registered hypotheses supported.** H4 against reactive switching was **unsupported**. The study ran 12,470 whole-day episodes and 24,000 counterfactual branches per pass. All seven audited violation counters were zero in whole-day runs.

[Protocol](../../experiments/system_evolution_v9/l5_bottleneck_system/protocol.md) · [Lock](../../experiments/system_evolution_v9/l5_bottleneck_system/protocol.sha256) · [Vector figure](bottleneck_capex_pareto.svg)

## D1 · Online classification and warning

Labels identify the largest service-progress gain under a 20-minute same-state relief replay. A fifth outcome records near-zero or tied gains. Macro-F1 averages the four named classes. Entries give recall / false-alarm rate / support. False alarms are one-vs-rest. Lead time conditions on an anticipated onset that persisted at least two epochs. The persistence benchmark has access to the current counterfactual label.

| Horizon | Macro-F1 | Oracle persistence F1 | Bay | Traffic | Heavy | Docking | Alarm when unbound | Mean warning (min) | Anticipated / onsets |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 min | 0.392 | — | 54.6% / 10.3% / 652 | 35.4% / 16.9% / 424 | 51.6% / 16.0% / 570 | 34.0% / 6.2% / 94 | 46.7% | — | — |
| 30 min | 0.317 | 0.254 | 20.1% / 12.8% / 646 | 46.3% / 16.1% / 421 | 47.2% / 13.5% / 570 | 37.0% / 10.7% / 92 | 55.9% | 23.17 | 169 / 360 |
| 60 min | 0.325 | 0.213 | 31.1% / 16.7% / 631 | 44.6% / 15.9% / 404 | 44.1% / 13.4% / 556 | 27.8% / 8.7% / 90 | 53.0% | 56.18 | 157 / 360 |

| Horizon | Bay | Traffic | Heavy | Docking |
|---|---:|---:|---:|---:|
| 30 min | 36/148, 20.0 min | 47/80, 23.0 min | 74/117, 24.3 min | 12/15, 26.2 min |
| 60 min | 59/148, 55.7 min | 39/80, 56.2 min | 51/117, 56.8 min | 8/15, 56.2 min |

The classifier uses 12 causal telemetry features and four imperfect plan channels for forward targets. Each horizon uses a separately regularized set of linear class scores. Raw-scale coefficients, confusion matrices, resource-relief scores and predictions are in the result. Docking labels use a nominal-stratum replacement in replays, so the relief dose and sample support differ from those of fleet or bay relief.

## D2 · Policy transmission and paired tests

The comparison uses 80 releases/day, a (5 Heavy, 7 Medium, 7 Light) fleet and two bays per stage. Daily completions stop at 24 h. Every release has at least three hours of follow-up for compliance. Daily P95 includes unfinished exposure through 27 h and the reported value averages the 30 day-level quantiles. Kitting wait is first branch return to assembly start, among observed starts by day-end.

| Policy | Wagons/day | ≤3 h (%) | Daily P95 (h) | Kitting (min) | Background/day | Heavy background/day | Mean WIP | Overruns (%) | Joint SLO days |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Static_000 | 68.80 | 53.96 | 5.69 | 89.68 | 228.60 | 110.30 | 10.08 | 3.61 | 0/30 |
| Static_L3_Only | 76.60 | 91.33 | 3.33 | 41.70 | 241.67 | 118.80 | 4.89 | 0.06 | 10/30 |
| Static_111_AllOn | 77.03 | 93.21 | 3.10 | 40.30 | 242.40 | 119.53 | 4.76 | 0.11 | 11/30 |
| Reactive_Only | 76.73 | 89.46 | 3.44 | 42.69 | 241.53 | 118.70 | 5.04 | 1.08 | 4/30 |
| P07-BAPC | 76.70 | 89.38 | 3.46 | 41.89 | 241.50 | 118.63 | 5.03 | 1.06 | 5/30 |

Contrasts are BAPC minus comparator. Intervals are marginal, paired day-cluster bootstrap intervals. A joint hypothesis uses the maximum exact endpoint p-value and requires the registered sign on every endpoint.

| Hypothesis | Comparator | Endpoint | Mean [paired 95% CI] | Exact p | Holm p | Decision |
|---|---|---|---:|---:|---:|---|
| H1 | Static_000 | compliance_pp | +35.417 [+25.958, +45.167] | 1.8626e-09 | 5.9605e-08 | Supported |
| H1 | Static_000 | wagons | +7.900 [+5.733, +10.200] | 1.4901e-08 | 5.9605e-08 | Supported |
| H2 | Static_L3_Only | compliance_pp | -1.958 [-3.250, -0.708] | 0.0080798 | 0.024239 | Unsupported |
| H3 | Static_111_AllOn | kit_min | +1.589 [-0.012, +3.235] | 0.087939 | 0.17588 | Unsupported |
| H3 | Static_111_AllOn | p95_h | +0.365 [+0.268, +0.462] | 2.0489e-07 | 0.17588 | Unsupported |
| H4 | Reactive_Only | compliance_pp | -0.083 [-1.458, +1.333] | 0.88335 | 0.88335 | Unsupported |

| Diagnostic contrast | Wagons/day | Compliance (pp) | Daily P95 (h) | Kitting (min) | Background/day | WIP |
|---|---:|---:|---:|---:|---:|---:|
| BAPC_minus_no_pacing | -0.067 | -0.750 | +0.088 | -0.672 | -0.433 | +0.039 |
| BAPC_minus_reactive | -0.033 | -0.083 | +0.015 | -0.806 | -0.033 | -0.011 |

The pacing ablation switches off the hold while retaining the classifier, temporal admission and other levers. This estimates the incremental pacing effect in the switched stack. The older +43.21 minute kitting contrast used a different workload and policy pair. [v8 premature queueing panel](../dual_track_v8/RF_MARS_3LAYER_TRANSMISSION_REPORT.md#4-station-attenuation-and-bottleneck-classification)

## D3 · Joint fleet, bay and policy sizing

Objective units are **parametric relative CAPEX weights**. Vendor and installation prices were outside the study. The exact minimizer is the least-cost feasible point among the frozen finite grid. The sample average of daily completions must meet the target, the pooled compliance must reach 95%, and the pooled nearest-rank P95 must stay within 3 h. All modeled violation counts must be zero. Pooled P95 and pooled compliance are equivalent threshold checks at 3 h given identical wagon denominators here. Day-level joint SLO counts in the result show variability. These are scenario-sample recommendations. The same held-out seeds estimate and select candidate designs.

Each feasible policy cell shows relative cost and (Heavy, Medium, Light, bays per stage). Gaps are comparator minus BAPC in policy column order. Positive means BAPC is cheaper. A dash indicates an infeasible search or undefined gap.

| Cost weights | Demand | Target | Static 000 | L3 only | All on | BAPC | Gaps vs BAPC | Joint optimum |
|---|---:|---:|---|---|---|---|---|---|
| (3.0, 1.8, 1.0, 8.0) | 60 | 50 | — | 35.8 (5, 6, 2, 1) | 35.8 (5, 6, 2, 1) | 35.8 (5, 6, 2, 1) | — / +0.0 / +0.0 | 35.8, Static_L3_Only / Static_111_AllOn / P07-BAPC |
| (3.0, 1.8, 1.0, 8.0) | 60 | 72 | — | — | — | — | — / — / — | Infeasible |
| (3.0, 1.8, 1.0, 8.0) | 80 | 50 | — | 49.6 (6, 7, 3, 2) | 49.6 (6, 7, 3, 2) | 49.6 (6, 7, 3, 2) | — / +0.0 / +0.0 | 49.6, Static_L3_Only / Static_111_AllOn / P07-BAPC |
| (3.0, 1.8, 1.0, 8.0) | 80 | 72 | — | 49.6 (6, 7, 3, 2) | 49.6 (6, 7, 3, 2) | 49.6 (6, 7, 3, 2) | — / +0.0 / +0.0 | 49.6, Static_L3_Only / Static_111_AllOn / P07-BAPC |
| (3.0, 1.8, 1.0, 8.0) | 96 | 50 | — | 52.6 (7, 7, 3, 2) | 52.6 (7, 7, 3, 2) | 52.6 (7, 7, 3, 2) | — / +0.0 / +0.0 | 52.6, Static_L3_Only / Static_111_AllOn / P07-BAPC |
| (3.0, 1.8, 1.0, 8.0) | 96 | 72 | — | 52.6 (7, 7, 3, 2) | 52.6 (7, 7, 3, 2) | 52.6 (7, 7, 3, 2) | — / +0.0 / +0.0 | 52.6, Static_L3_Only / Static_111_AllOn / P07-BAPC |
| (2.0, 1.4, 1.0, 6.0) | 60 | 50 | — | 26.4 (5, 6, 2, 1) | 26.4 (5, 6, 2, 1) | 26.4 (5, 6, 2, 1) | — / +0.0 / +0.0 | 26.4, Static_L3_Only / Static_111_AllOn / P07-BAPC |
| (2.0, 1.4, 1.0, 6.0) | 60 | 72 | — | — | — | — | — / — / — | Infeasible |
| (2.0, 1.4, 1.0, 6.0) | 80 | 50 | — | 36.8 (6, 7, 3, 2) | 36.8 (6, 7, 3, 2) | 36.8 (6, 7, 3, 2) | — / +0.0 / +0.0 | 36.8, Static_L3_Only / Static_111_AllOn / P07-BAPC |
| (2.0, 1.4, 1.0, 6.0) | 80 | 72 | — | 36.8 (6, 7, 3, 2) | 36.8 (6, 7, 3, 2) | 36.8 (6, 7, 3, 2) | — / +0.0 / +0.0 | 36.8, Static_L3_Only / Static_111_AllOn / P07-BAPC |
| (2.0, 1.4, 1.0, 6.0) | 96 | 50 | — | 38.8 (7, 7, 3, 2) | 38.8 (7, 7, 3, 2) | 38.8 (7, 7, 3, 2) | — / +0.0 / +0.0 | 38.8, Static_L3_Only / Static_111_AllOn / P07-BAPC |
| (2.0, 1.4, 1.0, 6.0) | 96 | 72 | — | 38.8 (7, 7, 3, 2) | 38.8 (7, 7, 3, 2) | 38.8 (7, 7, 3, 2) | — / +0.0 / +0.0 | 38.8, Static_L3_Only / Static_111_AllOn / P07-BAPC |
| (4.5, 2.2, 1.0, 12.0) | 60 | 50 | — | 49.7 (5, 6, 2, 1) | 49.7 (5, 6, 2, 1) | 49.7 (5, 6, 2, 1) | — / +0.0 / +0.0 | 49.7, Static_L3_Only / Static_111_AllOn / P07-BAPC |
| (4.5, 2.2, 1.0, 12.0) | 60 | 72 | — | — | — | — | — / — / — | Infeasible |
| (4.5, 2.2, 1.0, 12.0) | 80 | 50 | — | 69.4 (6, 7, 3, 2) | 69.4 (6, 7, 3, 2) | 69.4 (6, 7, 3, 2) | — / +0.0 / +0.0 | 69.4, Static_L3_Only / Static_111_AllOn / P07-BAPC |
| (4.5, 2.2, 1.0, 12.0) | 80 | 72 | — | 69.4 (6, 7, 3, 2) | 69.4 (6, 7, 3, 2) | 69.4 (6, 7, 3, 2) | — / +0.0 / +0.0 | 69.4, Static_L3_Only / Static_111_AllOn / P07-BAPC |
| (4.5, 2.2, 1.0, 12.0) | 96 | 50 | — | 73.9 (7, 7, 3, 2) | 73.9 (7, 7, 3, 2) | 73.9 (7, 7, 3, 2) | — / +0.0 / +0.0 | 73.9, Static_L3_Only / Static_111_AllOn / P07-BAPC |
| (4.5, 2.2, 1.0, 12.0) | 96 | 72 | — | 73.9 (7, 7, 3, 2) | 73.9 (7, 7, 3, 2) | 73.9 (7, 7, 3, 2) | — / +0.0 / +0.0 | 73.9, Static_L3_Only / Static_111_AllOn / P07-BAPC |

The figure shows baseline relative weights. Points are policy-wise nondominated on cost, daily output, compliance and pooled P95. Steps show the best of each displayed outcome attained at or below a cost. The result stores all three weight panels, joint and per-policy Pareto membership, seed rows and pooled duration histograms.

## Execution scope and reproduction

F1/F2 evidence combines a graph-level Workshop-E replay with a continuous-simulation handoff distribution. The 72 s reservation envelope covers every realized audited interval, while a receipt overrun can incur a 12 s interlock hold before work resumes. The shared route adapter passed 1,920 schema checks per build. F3 certification requires vehicle, sensor, material-handling and site acceptance evidence.

Two C++17 builds produced identical untimed JSON and SVG in 52.544 s. Untimed JSON SHA-256 `2e46c07c297e9c5f1cb3b17c381a314a0d66acaabb24cf4037f80f9de5fbd232`. SVG SHA-256 `69b49a6350d8e7861f02a235a3bfa268010e217c276d81e2a356250fcd86bd3e`. Both native build directories were removed.

[Runner](../../experiments/system_evolution_v9/l5_bottleneck_system/run_track_d_p07_v9.py) · [Docking raw handoff export](../../experiments/system_evolution_v9/l2_autonomous_docking/handoff_retry_cdf.json) · [Frozen L4 weights](../../experiments/system_evolution_v9/l4_congestion_transfer/ca_sg_ladp_dev_weights.json)
