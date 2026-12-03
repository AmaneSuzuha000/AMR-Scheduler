# Confirmatory Multi-Layer Benchmarks (`v1.9.0`)

Standalone, reproducible Python/C++17 confirmatory benchmarks extending `v1.8.0` (`experiments/decoupled_v6/`) with **30 unseen blind OOD seed clusters (`5001..5030`)**, **small pre-registered Holm families ($m \le 4$)**, **5 independent DEV training initializations** for learned arms, **algebraic initial-feasibility certification (zero post-hoc start tweaks)**, and synchronous double-run deterministic SHA-256 verification. All runners operate without mutating frozen maps (`MAP-01 v1`, `MAP-02 v2`) or sealed holdout archives.

## Reproducible Entrypoints

- **L3 · Liveness–Capacity Pareto Frontier & Finite-Buffer Spillback (`N=50..200`, `Z=3,6,9`, `g++` C++17, ~4.5 s)**:
  ```bash
  python -B experiments/confirmatory_v7/l3_liveness_capacity/run_v7_p04.py
  ```
- **L2 · Staleness-Aware Dropout-Safe Backup CBF, Matched `05-OCCMPC` & `2×4` Same-Candidate Factorial (`g++` C++17, ~8.3 s)**:
  ```bash
  python -B experiments/confirmatory_v7/l2_dropout_safe_backup/run_v7_p05.py --verify
  ```
- **L4 · Scarcity-Constrained NNVFA Confirmatory, 5-Init `2×2×2` Mechanism Attribution & 20-Instance Exact MILP (`g++` C++17 + SciPy HiGHS, ~57 s)**:
  ```bash
  python -B experiments/confirmatory_v7/l4_scarcity_nnvfa/run_v7_p03.py
  ```
- **L3 · `2×2×2` Cross-Executor Granularity × Load × Jitter Diagnostic (`g++` C++17, ~2.4 s)**:
  ```bash
  python -B experiments/confirmatory_v7/l3_executor_diagnostic/run_p01_executor_diagnostic.py
  ```

> **Evidence boundary**: All studies report controlled F1/F2 parametric simulation evidence and formal conditional proofs with explicit failure boundaries and falsifiers. None substitute for hardware-in-the-loop (HIL) validation or real-factory F3 safety certification. See [`results/confirmatory_v7/CONFIRMATORY_V7_SUMMARY_MANIFEST.json`](../../results/confirmatory_v7/CONFIRMATORY_V7_SUMMARY_MANIFEST.json) for full verified metrics and deterministic hashes.
