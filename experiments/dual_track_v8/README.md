# Dual-Track Algorithmic & Unified `RF-MARS` 3-Layer Benchmarks (`v2.0.0`)

Standalone, reproducible Python/C++17 benchmarks combining **single-layer algorithmic & theoretical studies (`L3`, `L2`, `L4`)** with **unified `RF-MARS` 3-layer system integration & $2^3$ end-to-end transmission analysis**. All runners execute cleanly without mutating frozen maps (`MAP-01 v1`, `MAP-02 v2`), `amr_sched/rf_mars/`, or sealed historical holdout archives.

## Reproducible Entrypoints

- **L3 · Bounded-Waiting Traffic Coordination (`DETA_Exact`, `DETA_Greedy`, `LEBA` vs `TE_FCFS`, `Banker_Aging`, `RAS_ZoneBuffer`, Multi-Hop `H=3`, `Z=3..15` Scaling, ~10 s)**:
  ```bash
  python -B experiments/dual_track_v8/l3_bounded_waiting/run_p04_v8.py
  ```
- **L2 · Dropout-Robust Safety Filtering (`OccAware_CMPC_BranchOpt` Branch Divergence, `Naive_Inflated_PSF`, Dual-Latency × Outage Operating Envelope, ~16 s)**:
  ```bash
  python -B experiments/dual_track_v8/l2_dropout_filtering/run_p05_v8.py --verify
  ```
- **L4 · Structure-Guided Linear ADP Pristine Blind Confirmation (`seeds 6001..6030`, 30 Clusters × 5 DEV Fits, Atomic Drop-One Decomposition, 20 Exact MILPs, `N=300` Latency, ~88 s)**:
  ```bash
  python -B experiments/dual_track_v8/l4_structure_adp/run_p03_v8.py
  ```
- **Unified System · `RF-MARS` Non-Saturated Bottleneck Frontier, Frozen 6-Way Contract, L3–L2 Handoff Coupling & $2^3=8$ End-to-End Transmission Study (~34 s)**:
  ```bash
  python -B experiments/dual_track_v8/system_3layer_integration/run_rf_mars_system_v8.py
  ```

> **Evidence boundary**: All studies report controlled F1/F2 parametric simulation evidence and formal conditional proofs with explicit failure boundaries and falsifiers. None substitute for hardware-in-the-loop (HIL) validation or real-factory F3 certification. See [`results/dual_track_v8/DUAL_TRACK_V8_SUMMARY_MANIFEST.json`](../../results/dual_track_v8/DUAL_TRACK_V8_SUMMARY_MANIFEST.json) for verified summary statistics and deterministic hashes.
