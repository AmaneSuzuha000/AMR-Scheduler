# Decoupled Multi-Layer Research Benchmarks (`v1.8.0`)

Standalone, reproducible Python/C++17 benchmarks implementing decoupled **L2 / L3 / L4** decision contracts and **L3–L4 / L4–L5** cross-layer verification studies. All runners operate without mutating frozen maps (`MAP-01 v1`, `MAP-02 v2`) or sealed holdout archives.

## Reproducible Entrypoints

- **L3 · Time-Varying SIPP Waiting-Bridge Dominance & Continuous `PIE-D` Adapter** (`g++` C++17):
  ```bash
  python -B experiments/decoupled_v6/l3_dominance_closure/run_p01_closure.py
  ```
- **L3–L4 · `MesoTE-Flow` Sharp Perturbation Bounds, Clean-Room Baselines & Exact MILP Gap**:
  ```bash
  python -B experiments/decoupled_v6/l3_l4_mesoteflow_theory/run_p02_deepening.py
  ```
- **L4 · Standalone Heterogeneous Dispatch (`T(a,i,j,t)` Oracle, OR / DFL / LVFA / NNVFA / LPFA / NNPFA / Rollout, Fork-Join Jensen Gap & Exact MILP)**:
  ```bash
  python -B experiments/decoupled_v6/l4_hetero_dispatch/run_p03_l4_study.py
  ```
- **L3 · Finite-Buffer Spillback, Equal-Budget `K=5` `RL-RH-PP` & Bounded-Starvation Liveness (`N=50..200`, `g++` C++17)**:
  ```bash
  python -B experiments/decoupled_v6/l3_traffic_liveness/run_p04_l3_study.py
  ```
- **L2 · Occlusion-Aware Backup-CBF, Viability MPC, Hybrid BVC-ORCA & `GCBF+` Proxy under `0.25 s` Dual Delay (`g++` C++17)**:
  ```bash
  python -B experiments/decoupled_v6/l2_occlusion_viability/run_p05_l2_study.py
  ```
- **L5 · Historical `v1.2.1` Archive Integrity Audit & 2,490-Plan Cross-Fidelity ETA Counterfactual**:
  ```bash
  python -B experiments/decoupled_v6/l5_cross_fidelity_audit/run_p06_audit.py
  ```

> **Evidence boundary**: All studies report synthetic/parametric F1–F2 verification evidence and formal conditional proofs. None substitute for real-robot hardware verification or real-factory F3 certification.
