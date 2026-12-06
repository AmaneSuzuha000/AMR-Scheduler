# Mission A — v2.7.0 (`v270_mission_a`)

## Software and HIL

- The live console now exposes paced/multi-day workloads, HJ-CoOpt, class mix, matched work, station priority, and opt-in commitment preemption. The collapsed research panel and `/api/status` expose both 3 h clocks and traveling-fleet concurrency. Default workload generation remains one wave. The frontend build passed and regenerated `web/static/`.
- The [Track H registry](track_h_registry.json) promotes **5-Tier Commitment** and **Preempt-Unpicked** to **I4**. The gate exercised actual pending-job replacement, refusal after departure/pickup, stale departure callbacks, cooldown/cap, and exact calendar and assignment rollback after forced failures. Historical parity is still pending for the other assets. See the [traceability matrix](../../docs/REQUIREMENTS_TRACEABILITY_MATRIX.md).
- The physical endpoints passed the SE(2), telemetry freshness, corridor projection, drift/timeout hold, docking, and idempotent arrival/custody/WMS gates. Pickup evidence releases the loaded order phase. Status is `HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT`; the bridge does **not** actuate a robot or establish site acceptance.

## Capacity, fleet and failure decomposition

The [P1 results](p1_bounds_and_fleet_ie.json) contain 25 regime-bound runs, 25 S3 resource runs, 15 schedule-only S3 probes, 120 paired berth/placement runs and 144 sizing runs. Integer upper bounds come from an optimistic time-indexed LP, not an executable schedule. Realized rework is **hindsight**; the expected-work path is a proxy. Compatible loaded travel is charged; the unconditional minimum empty ingress can be zero because chained dropoffs may coincide with pickups.

| Regime (five seeds) | Shift D / U / C | Shift D−U / U−C | Arrival ≤3 h D / U / C | Arrival D−U / U−C | Disassembly / arrival ≤3 h (seed mean) |
|---|---:|---:|---:|---:|---:|
| R1 | 250 / 250 / 250 | 0 / 0 | 250 / 250 / 145 | 0 / 105 | 58.00% / 58.00% |
| R2_Cal | 200 / 200 / 144 | 0 / 56 | 200 / 200 / 21 | 0 / 179 | 14.00% / 10.50% |
| R3_Cal | 190 / 190 / 159 | 0 / 31 | 190 / 190 / 42 | 0 / 148 | 60.53% / 22.11% |
| R4_Cal | 225 / 225 / 160 | 0 / 65 | 225 / 225 / 8 | 0 / 217 | 3.63% / 3.56% |
| R5_Cal | 180 / 180 / 149 | 0 / 31 | 180 / 180 / 6 | 0 / 174 | 3.33% / 3.33% |
| S3 baseline | 265 / 265 / 158 | 0 / 107 | 265 / 260 / 7 | 5 / 253 | 3.21% / 2.64% |

- **Critical path:** zero offered wagons exceeded 10,800 s on the realized-work optimistic path in the five regimes or S3 baseline. This rules out an individual path-length certificate of infeasibility, not plant-wide infeasibility. In S3, the bound identifies `bogie_core` pressure: +1 core raises the arrival-window U from 260 to 265, with C unchanged at 7. Across baseline, +1 core, +1 wheelset, +1 both and +10 AGVs, shift C was **158 / 158 / 160 / 160 / 159**; arrival-window C was **7 / 7 / 7 / 7 / 10**. Every resource arm still had **5/5** non-recoveries. Schedule-only shift C was **156 / 129 / 129** (tight WIP 8 / relaxed WIP 24 / SPT WIP 24); tight WIP raised the mean disassembly-clock ratio to **11.87%** without improving the arrival clock. These interventions identify a bound-certified capacity deficit and policy sensitivity; the remaining LP headroom is not proof of attainable recovery or of scheduling as the sole cause.
- **Fleet reversal:** for 50 wagons with clustered homes, mean completion fell **100% → 94.4%** going from 70 to 100 AGVs at 36 berths; 43 berths or distributed placement at 36 each restored the 100-AGV cell to **100%**. At that operating point the completion effects averaged **+2.8 pp** capacity and **+2.8 pp** placement, with a **−5.6 pp** interaction. At 75 wagons and 70 AGVs, placement averaged **−9.73 pp**, so the benefit is not universal. The JSON reports paired capacity, placement and interaction effects for all three endpoints.
- **Sizing:** none of the 12 load/window points met both full shift completion and the disassembly-clock target in all three seeds at the tested bay configuration. **50 wagons / 24 h / 100 AGVs** was the only tested point with full shift completion in every seed, with **46%** on each 3 h clock. Peak traveling concurrency across the sizing grid was **5**, not 100.

## Preemption pilot

The [P2 results](p2_commitment_preemption_pilot.json) record 60 runs (20 paired cases × 3 arms). Base / generic / commitment completed **700 / 701 / 702** wagons and **80 / 80 / 80** rush wagons. Generic accepted **564/564** attempts; commitment accepted **25/80**, all in R3_Cal. Commitment versus base reduced mean paired rush restricted turnaround by **32.9875 s**, but increased overall restricted turnaround by **36.3083 s**; versus generic, it reduced rush turnaround by **103.675 s** and total reservation wait by **29,984.5 s** per case on average. All pilot runs reported **0 collisions, 0 hard-tier violations and 0 material loss**. These are mixed pilot outcomes, not a claim of dominance.

## Verification

- The 16-worker batch completed all 374 required cases; 15 additional S3 schedule probes completed. The three Mission A JSONs are covered by [the SHA-256 manifest](manifest.sha256).
- The requested seven-suite pytest command, including the real browser console test, reported **94 passed, 0 failures**, with one WebSocket deprecation warning.
- Final audits found zero collisions, headway violations, deadlocks or stalled routes and passing conservation in all **389** diagnostic runs. The **45** frozen files matched the initial byte hashes; the final text scan found no Windows host paths in the Mission A files, and the retired layout token is absent from `web/server.py`.
