# Track C autonomous material transfer

4 of 4 registered comparisons met the Holm and direction criteria. Both runs evaluated 38,880 matched transfers per pass in 35.83 s combined. The untimed result, CDF and SVG matched byte for byte. F2 simulation and contract-compatible verification under the frozen assumptions. Gazebo ODE, ROS transport, and F3 factory certification are outside the evaluation.

[Frozen protocol](../../experiments/system_evolution_v9/l2_autonomous_docking/protocol.md) · [SHA-256 lock](../../experiments/system_evolution_v9/l2_autonomous_docking/protocol.sha256) · [CDF](../../experiments/system_evolution_v9/l2_autonomous_docking/handoff_retry_cdf.json) · [Vector figure](docking_handoff_cdf.svg) · [Runner](../../experiments/system_evolution_v9/l2_autonomous_docking/run_track_c_docking_v9.py)

## Verified completion and handoff duration

| Policy | Verified / released | Completion | Mean seed P95 with failures (s) | Pooled verified-only P95 (s) | In-window clear | Tasks with overrun |
|---|---:|---:|---:|---:|---:|---:|
| OpenLoop_NoRetry | 5,092 / 12,960 | 39.29% | 60.00 | 8.70 | 4,944 | 1,164 |
| FixedRetry_Dock | 7,667 / 12,960 | 59.16% | 60.00 | 31.50 | 6,964 | 5,703 |
| AdaptiveServo_Dock | 12,905 / 12,960 | 99.58% | 22.80 | 21.50 | 11,592 | 1,464 |

The primary tail assigns 60 s to unverified tasks. The verified-only tail conditions on receipt acceptance. An independently verified late transfer contributes to physical completion without counting as a clear in-window receipt.

| Adaptive minus baseline | Endpoint | Mean paired effect | Bootstrap 95% CI | Exact p | Holm p | Supported |
|---|---|---:|---:|---:|---:|---|
| OpenLoop_NoRetry | completion_pp | +60.29 | [+59.25, +61.30] | 1.8626e-09 | 7.4506e-09 | Yes |
| OpenLoop_NoRetry | p95_handoff_s | -37.20 | [-38.51, -35.77] | 1.8626e-09 | 7.4506e-09 | Yes |
| FixedRetry_Dock | completion_pp | +40.42 | [+39.68, +41.17] | 1.8626e-09 | 7.4506e-09 | Yes |
| FixedRetry_Dock | p95_handoff_s | -37.20 | [-38.51, -35.77] | 1.8626e-09 | 7.4506e-09 | Yes |

## Recovery, clearance and receiving evidence

| Policy | Retries | Redispatches | Faults / re-seats | Receiver rejects | Wall/bay contacts | Unresolved swept intervals | Min. clearance bound (m) |
|---|---:|---:|---:|---:|---:|---:|---:|
| OpenLoop_NoRetry | 0 | 0 | 952 / 952 | 832 | 0 | 0 | 0.0056 |
| FixedRetry_Dock | 22,533 | 3,689 | 1,488 / 1,488 | 1,846 | 0 | 0 | 0.0046 |
| AdaptiveServo_Dock | 2,450 | 119 | 2,171 / 2,171 | 1,760 | 0 | 0 | 0.1049 |

| Policy | Wall stop relay ticks | Dropout watchdog braking ticks | Clock-limit failures |
|---|---:|---:|---:|
| OpenLoop_NoRetry | 2,012 | 516,972 | 0 |
| FixedRetry_Dock | 3,651 | 822,213 | 699 |
| AdaptiveServo_Dock | 0 | 586,715 | 15 |

The receiving path made **30,102** calls to the original wheelset validator. Every one of the **25,664** accepted receipts passed that validator, measured pose and stop limits, and the original stable-support observer. The adversarial suite rejected **12** injected receipts. The run audited **26,031,947** continuous intervals and recorded **0** uncertified receipts, **0** exclusive-claim violations and **0** quarantined tasks. The separate InspectionCycle checks exercised measured advancement and fault latch.

Terminal reason counts are included per arm in the result. A successful transfer retains exclusive resources until measured stopped refuge clearance. An overrun or abort emits no clear acknowledgement. Stage 7 records continuous `delta_t_realized_s` alongside each accepted transfer’s v8 receipt. L3 updates future padding on the contract’s integer clock and preserves each committed margin.
The common wall stop relay was added on a disjoint DEV smoke and frozen before the blind matrix.

## Track D latency export

| Vehicle | Regime | Verified / tasks | Failure mass | Duration P50 / P95 (s) | Excess P50 / P95 (s) |
|---|---|---:|---:|---:|---:|
| Heavy | nominal | 30 / 30 | 0.00% | 6.60 / 16.75 | 1.20 / 11.40 |
| Heavy | noisy/dropout | 1046 / 1050 | 0.38% | 8.25 / 22.75 | 4.60 / 20.15 |
| Medium | nominal | 30 / 30 | 0.00% | 6.55 / 16.35 | 0.75 / 10.55 |
| Medium | noisy/dropout | 1046 / 1050 | 0.38% | 7.85 / 21.05 | 4.00 / 18.20 |
| Light | nominal | 30 / 30 | 0.00% | 6.20 / 24.50 | 0.30 / 18.70 |
| Light | noisy/dropout | 1050 / 1050 | 0.00% | 7.50 / 20.10 | 3.25 / 16.40 |

The raw table includes failed transfers with null latency, so uniform sampling within a stratum preserves the joint completion, retry and latency distribution. For a successful-handoff replay, sample `delta_t_realized_s` directly from verified rows. Excess uses the nominal handoff of the grant that received the acceptance. The duration clock starts at first terminal entry and includes elapsed time through a redispatch. Regime weights come from the factorial design. The cell geometry, slip and handling constants are uncalibrated. The single-bay adapter provides no multi-vehicle traffic or factory throughput result.

## Reproduction

Untimed bundle SHA-256 `456bb82f26c69c91c2b4065296a6589ae034995cd500bff4b93ef02f778551e8`. Both builds cleaned their temporary directories. Runner verification passed within the 45 s budget.
