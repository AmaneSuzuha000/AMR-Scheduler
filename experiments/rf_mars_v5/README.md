# Plan v5 Reproducible Experiment Entrypoints (`W2–W5`)

Self-contained entry scripts for independently reproducing the parametric **F1/F2** `RF-MARS` benchmarks and OR × Formal Control × RL gates documented in [results/rf_mars_v5/PLAN_V5_EXECUTIVE_SUMMARY.md](../../results/rf_mars_v5/PLAN_V5_EXECUTIVE_SUMMARY.md).

## Commands

- **W2 · 100-AGV Capacity & Liveness Stress Suite** (F1):
  ```bash
  python -B -m pytest -q Tests/test_rf_mars.py
  python -B -m amr_sched.rf_mars.stress_100agv --workers 8
  ```
- **W3 · L4 Heterogeneous Capability Scarcity Pricing & Fork-Join Kitting Gate** (F1):
  ```bash
  python -B experiments/rf_mars_v5/w3_l4_hetero_kitting/run_w3_gate.py --smoke
  python -B experiments/rf_mars_v5/w3_l4_hetero_kitting/run_w3_gate.py
  ```
- **W4 · L3 Multi-Bottleneck Traffic & 100-AGV Liveness Gate** (F1):
  ```bash
  python -B experiments/rf_mars_v5/w4_l3_traffic_liveness/run_w4_gate.py --workers 12
  python -B experiments/rf_mars_v5/w4_l3_traffic_liveness/verify_w4.py
  ```
- **W5 · L2 Unified Formal Control (`ORCA / BVC / CBF-QP / MPC / Shield`) & Parametric Docking Gate** (F2, requires `g++` C++17):
  ```bash
  python -B experiments/rf_mars_v5/w5_l2_control_benchmark/run_w5_gate.py --smoke
  python -B experiments/rf_mars_v5/w5_l2_control_benchmark/run_w5_gate.py
  ```

> **Reproducibility & Model-Scope Notes**:
> - `W1` (`workshop_v1` `+0.72 pp` diagnostic) builds atop a local historical M1 runner not packaged in the public repository; its full diagnostic report and raw-result SHA-256 are archived in [results/rf_mars_v5/W1_WORKSHOP_V1_DIAGNOSTIC_REPORT.md](../../results/rf_mars_v5/W1_WORKSHOP_V1_DIAGNOSTIC_REPORT.md) and [results/rf_mars_v5/RF_MARS_V5_SUMMARY_MANIFEST.json](../../results/rf_mars_v5/RF_MARS_V5_SUMMARY_MANIFEST.json).
> - `W2` `72 wagons/day` reflects 100% absorption of the scheduled 72-wagon demand (not maximum system capacity), with all 100 AGVs entering the road network and a simultaneous active channel occupancy peak of 52 AGVs.
> - `W3` keeps zero collisions, zero deadlocks, and zero livelocks, while dispatch starvation remains non-zero across all arms (see `W3_L4_HETERO_KITTING_REPORT.md`).
> - `W5` controllers (`ORCA_Hetero`, `BVC_Hetero`, `CBF_QP_Formal`, `ShortHorizon_MPC`) are repository-adapted unified heterogeneous unicycle implementations under `0.25 s` observation + `0.25 s` actuation latency, not general upper bounds of those literature families.
> - All `W2–W5` runs are uncalibrated parametric **F1/F2** research models and do not constitute **F3** real-factory certification.
