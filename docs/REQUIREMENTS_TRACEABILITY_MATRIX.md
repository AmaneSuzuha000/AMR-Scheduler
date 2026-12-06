# Requirements traceability matrix — v2.7.0

**Scope:** rail-freight overhaul digital twin. “Verified” below refers to the named software/simulation or in-process HIL contract, not a site acceptance certificate. The A–F labels organize delivery work; the thesis, advisor, and project rows describe different acceptance views of the same system. Links point to versioned repository inputs; Mission A run evidence is under `experiments/v270_commitment_dynamic_opt/`.

## Graduation thesis

| ID | Requirement | Software or simulation evidence | Remaining acceptance boundary |
|---|---|---|---|
| R1 | Represent the main line, four component branches, precedence and kitting. | Versioned [workshop scene](../scenes/rail_freight_workshop_v1.json) and [workshop regression](../Tests/test_workshop_scene.py); Mission A models the nested bogie–wheelset join. | Site work content, buffers and station timing need calibration. |
| R2 | Schedule compatible vehicles and reserve conflict-free routes. | [Dispatch policy contract](../amr_sched/allocation/base.py) and [reservation regression](../Tests/test_reservation.py); Mission A preserves the guarded executor. | Physical swept path, clearance and controller timing need site tests. |
| R3 | Replan on disturbances without undoing committed material. | [Canonical tiers](../amr_sched/cvcr/commitment.py) and [rescheduling baseline](../amr_sched/reschedule.py); Mission A tests live pre-departure rollback and paired rush insertion. | No live robot recovery or historical-policy parity implied. |
| R4 | Present live schedules, states and evidence for inspection. | [Unified HTTP and WebSocket owner](../web/server.py), dual-clock status and a reproducible console check. | Live observation and safety-authorized actuation remain separate. |
| R5 | Quantify capacity, bottlenecks and minimum fleet/bay requirements. | [Stress experiment entry point](../experiments/stress_benchmark.py); Mission A adds realized-work upper bounds, a paired 2×2 intervention and a 48-cell sizing grid. | A tested recommendation is conditional on plant, release window, KPI and seeds; not a purchase specification. |
| R6 | Provide reproducible comparisons and traceable limits. | [Manifest tooling](../tools/data_manifest.py) and [manifest regression](../Tests/test_manifest_robustness.py); Mission A seals its JSON results. | Transfer, broader parity and field replication remain open. |

## Advisor demonstration

| View | Demonstrable outcome | Pending boundary |
|---|---|---|
| 看 | Inspect the [console](../web/server.py): topology, fleet, production and both KPI clocks. | Physical pose calibration and site coverage. |
| 动 | Exercise ordered dispatch and arrival/handoff in the [execution contract](../amr_sched/external_execution.py); Mission A adds a non-actuating HIL order protocol. | No SCOUT Mini motion or contact handoff accepted on site. |
| 调 | Use the [rescheduling interface](../amr_sched/reschedule.py) as historical reference; Mission A probes live urgent insertion and legal pre-departure swaps. | Escalation after departure requires a different safety contract. |
| 研 | Compare controlled experiments using the [stress harness](../experiments/stress_benchmark.py) and the Mission A paired artifacts. | Do not promote historical algorithms to live parity without their gates. |

## Official project and formal KPIs

| ID | Deliverable / KPI | Simulation/software verified or measured | Physical site validation pending |
|---|---|---|---|
| RC1 | Four sublines connected to disassembly/assembly. | [Plant geometry](../scenes/rail_freight_workshop_v1.json); verify end-to-end completion and BOM coverage in the modeled plant. | Validate layouts, equipment and all four handoff chains. |
| RC2 | 100% required cross-line transfers by AGV. | [Execution interface](../amr_sched/external_execution.py) and [workshop navigation regression](../Tests/test_wheelset_navigation_workshop_causal.py); audit transfer and custody evidence, not just issued orders. | Audit every site cross-line transfer and receiving receipt; confirm no manual bypass under the formal denominator. |
| RC3 | Single-wagon turnaround ≤3 h (10,800 s). | [Console API](../web/server.py) publishes **disassembly-start → completion** (started cohort; mean over completers) and **exogenous arrival → completion** (offered cohort; restricted mean truncates unfinished at the frontier). Neither ratio credits unfinished work. Only the former is the disassembly-clock test; upstream waits count on the latter. | Timestamp actual arrivals, disassembly starts and final assembly receipts independently; do not substitute either clock for the other. |
| RC4 | ≥100 heterogeneous AGVs without collision or deadlock in scope. | [Fleet benchmark](../experiments/rust_transition/benchmark_fleet_scale.py) and [console status](../web/server.py); report configured fleet, instantaneous/peak traveling AGVs, and traveled seconds divided by fleet-seconds separately. A configured fleet of 100 does not demonstrate 100 simultaneously traveling. | Calibrate traffic, communications and occupancy; validate site concurrency and watchdog response. |
| RC5 | ≥50 completed wagons/day, with justified industrial capacity and fleet sizes. | [Capacity comparison harness](../experiments/stress_benchmark.py); use the stated 8/16/24 h horizon, count completions, and report both 3 h ratios separately. A sizing or throughput result does not imply a site guarantee. | Repeat observed shifts with real mix, downtime and resource constraints. |
| RC6 | MES/WMS, operational handoff and SOP. | [Receipt execution tests](../Tests/test_execution.py) and [SCOUT transfer fixture](../tools/wheelset_scene/scout_bin_hardware.py); Mission A HIL commits only on fresh matched arrivals and never enables actuation. | Validate site MES/WMS mapping, independent inventory reconciliation, SCOUT/ROS 2/VDA 5050 adapter, safety commissioning and SOP sign-off. |

## Grand Plan workstreams

| Stream | Mission A touchpoint | Evidence anchor and next gate |
|---|---|---|
| A — Model and requirements | Trace topology, work and interfaces. | [Architecture](architecture/ARCHITECTURE.md); calibrate plant inputs. |
| B — Production and dispatch | Join release, station priority and guarded fleet dispatch. | [Allocation policy interface](../amr_sched/allocation/base.py); retain matched workload comparisons. |
| C — Execution and traffic | Preserve resource capacity and physical commitment. | [Reservation implementation](../amr_sched/reservation.py); validate measured execution bounds on site. |
| D — Dynamic recovery | Promote pre-departure transaction and canonical tiers; defer historical-policy parity. | [Commitment classifier](../amr_sched/cvcr/commitment.py); require legal-edit and rollback gates before promotion. |
| E — Capacity and system evaluation | Separate backlog bounds, berth/placement effects and fleet sizing. | [Experiment manifest](../results/MANIFEST.json); replicate using calibrated resources and workloads. |
| F — Console and physical integration | Converge live diagnostics and a bounded HIL contract. | [Console](../web/server.py) and [SCOUT hardware fixture](../tools/wheelset_scene/scout_bin_hardware.py); retain `HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT` until separate site validation. |

## Mission B closure (separate engineering and scientific decisions)

| ID | Verified status | Remaining boundary |
|---|---|---|
| R1 | Nested join, strict stockout paths, and BOM coverage were measured in the sealed 580-run study. | Live site work content and coupling remain uncalibrated. |
| R2 | 580/580 guarded simulation runs were collision/deadlock/infeasibility clean; 225 exact-shop schedules (including starts and references) independently verified. | Exact-shop vehicle sequencing is not physical corridor certification. |
| R3 | 50/50 incremental vs. full replay epochs matched; legal SOFT swap and hard-tier rejection tested. | No naturally active preemption decisions in blind scope; no recovery after hard commitment. |
| R4 | Session frames expose dual clocks, exact event-time accounting, PDG and CVCR audits; legacy status keys retained. | Not autonomous site control. |
| R5 | Event-time concurrency and common follow-up S3 backlog measured next to P1 bounds. | No 3 h universal guarantee or S3 recovery claim. |
| R6 | Source-normalized frozen protocol, paired tests and output manifest verified; scientific superiority not confirmed. | New treatment attribution and broader transfer remain open. |
| 看 | Inspect both clocks, fleet modes, lock owners, and wait signatures in the session frame. | Site observability validation pending. |
| 动 | Demonstrate guarded reservation and receipt-bound simulated handoff. | No actuation or on-site sign-off. |
| 调 | Show legal pre-departure edit, checked counterfactual and rollback at event boundaries. | Full PDG lever parity and prevention benefit not established. |
| 研 | Inspect 25-instance search, 100 development runs and 580 sealed evaluations separately. | No promotion to operational default. |
| RC1 | Simulated four-line workload and nested process coverage audited. | Site integration pending. |
| RC2 | Completed-wagon BOM coverage was 1.0 in the blind runs; receipt causality checked. | Does not certify uncompleted work or all site movements. |
| RC3 | Both denominators reported; no adjusted dual-clock win over v2.6.0. | The 3 h threshold is not met universally. |
| RC4 | Configured fleet up to 100; exact blind peak traveling 6, not 100. | 100 simultaneously traveling not tested. |
| RC5 | RC5 forecast reviewed bottlenecks but did not trigger preventive pacing on the registered cases. | Benefit and 30/day site capacity not verified. |
| RC6 | Replay-safe workorder/expedite/ASRS dispatch and arrival stock commit tested in process. | Transaction durability across process restart, external MES/SOP and F3 still open. |
| A — Model and requirements | P3 clock, cohort, reservation and event-time contract verified. | Site calibration. |
| B — Production and dispatch | P4 verified incumbents and lower bounds; P6 kit-window ablation executed. | No general claim of heuristic or runtime dominance. |
| C — Execution and traffic | All sealed simulation safety requirements passed. | Physical swept volume and actual controller faults remain outside this result. |
| D — Dynamic recovery | Opt-in CVCR I4; PDG I2 with controlled proxies. | True multi-lever recovery in live loops is unverified. |
| E — Capacity and system evaluation | P1 retained intact, P7 common follow-up and seeded statistical contrasts sealed. | Optimistic ceilings are not executable schedules. |
| F — Console and physical integration | New frame fields and RC6 replay paths; retained existing non-actuating HIL contract. | Physical status remains `HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT`. |

See the [Mission B report](../experiments/v270_commitment_dynamic_opt/V270_COMMITMENT_DYNAMIC_OPT_REPORT.md) for the two scorecards and the corresponding JSON evidence.
