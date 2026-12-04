# Multi-Layer System Evolution Benchmarks (`v2.1.0`)

Standalone, reproducible Python/C++17 benchmarks extending the `RF-MARS` research stack across five studies: **L3 pristine bounded-waiting confirmation & adaptive handoff margin**, **L2 recurring-traffic headway separation**, **L4 in-domain congestion-aware workshop transfer**, **L2 continuous-physics autonomous docking closed loop**, and **L5 online bottleneck prediction, bottleneck-aware switching & joint CAPEX sizing**. All runners execute cleanly in an isolated checkout without mutating frozen maps (`MAP-01 v1`, `MAP-02 v2`), `amr_sched/rf_mars/`, `tools/wheelset_scene/`, or sealed holdout archives.

## Reproducible Entrypoints

- **L3 · Pristine `8001..8030` Confirmation, Per-Algorithm Audits & Bursty Adaptive Handoff Margin (~11 s)**:
  ```bash
  python -B experiments/system_evolution_v9/l3_pristine_adaptive/run_p04_v9.py
  ```
- **L2 · Headway Separation Theorem & Recurring-Traffic Safety Filtering (`seeds 6001..6030`, 10,650 episodes/pass, ~24 s)**:
  ```bash
  python -B experiments/system_evolution_v9/l2_headway_separation/run_p05_v9.py
  ```
- **L4 · In-Domain `CA-SG-LADP` Workshop Transfer & Shadow-Price Ablation (`seeds 8101..8130`, 5 DEV fits, ~20 s)**:
  ```bash
  python -B experiments/system_evolution_v9/l4_congestion_transfer/run_track_b_l4_v9.py
  ```
- **L2 · 7-Stage Continuous-Physics Autonomous Docking & Wheelset Contract Loop (`seeds 7101..7130`, 38,880 transfers/pass, ~36 s)**:
  ```bash
  python -B experiments/system_evolution_v9/l2_autonomous_docking/run_track_c_docking_v9.py
  ```
- **L5 · Online 4-Regime Bottleneck Classification, Bottleneck-Aware Switching & Joint Fleet/Bay/Policy CAPEX Optimization (`seeds 8201..8230`, 12,470 whole-day runs + 24,000 counterfactual branches/pass, ~53 s)**:
  ```bash
  python -B experiments/system_evolution_v9/l5_bottleneck_system/run_track_d_p07_v9.py
  ```

> **Evidence boundary**: All studies report controlled F1/F2 parametric simulation evidence, contract-compatible receiving verification, and conditional formal proofs with explicit null results and falsifiers. None substitute for Gazebo ODE hardware-in-the-loop (HIL) validation or real-factory F3 certification. See [`results/system_evolution_v9/SYSTEM_EVOLUTION_V9_SUMMARY_MANIFEST.json`](../../results/system_evolution_v9/SYSTEM_EVOLUTION_V9_SUMMARY_MANIFEST.json) for verified summary statistics and deterministic hashes.
