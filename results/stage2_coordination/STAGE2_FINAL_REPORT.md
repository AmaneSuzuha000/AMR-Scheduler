# Stage 2 Research Verdict & Final Deliverables (`IF-CPSA-PHYSICAL-OPERATIONAL-COORDINATION-STAGE2-01` + `WP-Motion`)

> Task 0 Manifest Intact: `True` (Drifted: `[]`) · Track B Checkpoints Unchanged (`58` files): `True` · Blind Seeds (`9001..9010`) Evaluated Single-Shot · All Continuous/Swept ZeroCol: `True`

## Executive Summary Verdict Table (`GO / CONDITIONAL / HOLD / NO-GO`)
| Work Package / Claim | Status | Quantitative Evidence Summary |
|---|---|---|
| **WP0** Equal-WC `CPS-A*` & Global `Lazy-CPBS` | **STRONG GO** | On dev `U5_Coupled`, `B4b` (`69.57%`, `47.6 ms`) beats `CPS-A* 2200exp` (`21.82%`, `8943 ms`) & Global `B5b_LazyPT_CPBS` (`61.18%`, `p=0.03711`); on blind `9001..9010`: `B4b` vs `CPS-A* 2200` = **`+45.84 pp`** (`p=0.0`), vs `B5b` = **`+2.29 pp`** (`p=0.03945`) |
| **WP-Motion** Free-Space (`M2/M6`) vs Structured (`M0`) | **GO (Regime-Dependent)** | Dev `U5_Coupled`: `M2_Continuous_DWA` leads `M0` (`74.05% vs 69.93%`, `+4.12 pp`); blind `U5`: `M2` vs `M0` = **`+0.22 pp`** (`p=0.87085`), `M5_ContRL` vs `M0` = **`-17.97 pp`** |
| **WP1** Symmetric `RAWSimO.Core` (`KinSync_v2 + NativeFB`) | **GO** | `112` dev + `15` blind `.NET` runs (`0` collisions): symmetric `EA_NativeFB` cuts failed reservations `2.3x–3.4x` vs `CPSA_PhysAdapt` (`1154 vs 2660` @ `b=64 Normal`; blind `b=48`: `EA=89.67` ord / `843.0` fail vs `CPSA 83.33` / `1726.3` vs `FAR 87.33` / `170.3`) |
| **WP2** Gazebo 11 ODE Factor Attribution & Unified Motion | **GO (`F4`) / HOLD (Gazebo `M1/M3`)** | Factor sweep `F0..F6` proves `beta=1.35 + gamma_exec=0.75` (`F4`) raises pooled completion **`61.36% -> 75.00%`** (`33/44`) while `stall=0.025m` hurts (`56.82%`). Honest negative finding: continuous `M1/M3` under `0.25s` Gazebo lag cut stops (`2372 -> 811`) yet trail `M0_SpinTurn` (`24.24% vs 65.15%`) |
| **WP3** Multi-Seed GPU RL (`K_legal > 1`, `9001..9010`) | **NO-GO / DOES NOT CLEAR 3% GATE** | Blind `U5`: `PyTorch_PPO_SeqCoord` vs `FIFO` = **`+0.00 pp`** (`95% CI [0.0, 0.0]`, `p=1.0`); `DDQN` vs `FIFO` = **`-0.13 pp`** (`p=0.82925`) — `0` pre/post-shield mismatch |
| **WP4** Track B Cross-Fidelity (`T0 -> T4`, `0` mutations) | **CONDITIONAL GO** | Rank-order inversion `T0 -> T1` (`tau=-0.200`) and `T0 -> T4` (`tau=0.276`); `V20_1_NAJS` holds #1 at `T2` (`6469 vs 18227`) & `T3` (`8116 vs 15353`) with `0` custody viol, blind `T4`: `V20_1=1612.2` (`comp=100.0%`) vs `rule_v10=1664.0` |

## Deliverable 1: `WP0` Methodological Reconciliation & Evidence Integrity
- `verify_manifest_unchanged() == (True, [])`; frozen seeds `8001..8010` untouched.
- Both Rust `atc_shield_filter` & Python `BrakingInvariantShield` pass `4/4` curved-arc & lateral-peer tests identically (`exact_parity=True`); SpinTurn arose solely in legacy upstream controllers.
- Right-skewed `U5 B4b vs B5`: mean `+4.28 pp` (`CI [0.13, 8.45]`) vs median `+1.67 pp`, Wilcoxon `W=5.5, n_eff=8, p=0.08594` -> classified `DIRECTIONAL_POSITIVE_UNCONFIRMED`.

## Deliverable 2: `WP-Motion` (`Structured AGV M0` vs `Free-Space AMR M1..M6`)
- **Simulator Distinction**: `U0_Clean` & `U5_Coupled` run in continuous 2D `MetricWorld` (`dt = 0.20s, M_sub = 5` swept two-disc `RustShieldProxy` enforcement; zero collisions across all dev & blind runs).
- **Dev `U5_Coupled` (`B4b`)**: `M2_Continuous_DWA` achieves highest completion (`74.05%` vs `M0=69.93%`, **`+4.12 pp`**), `M6_ResCoupled_MPPI` cuts stops cleanly, while uncoupled `M3` (`58.79%`, `-11.14 pp`) and RL `M5` (`35.68%`) fall behind.
- **Blind Holdout (`9001..9010`, `n=40` pairs under `U5_Coupled` / `n=20` under `U0_Clean`)**:
  - `U0_Clean` `M0_SpinTurn_Polyline`: completion `86.02%`, mean stop ticks `594.9`, mean speed `0.916 m/s`, min clearance `0.070 m`
  - `U0_Clean` `M2_Continuous_DWA`: completion `86.02%`, mean stop ticks `346.8`, mean speed `0.919 m/s`, min clearance `0.046 m`
  - `U0_Clean` `M6_ResCoupled_MPPI`: completion `82.84%`, mean stop ticks `188.8`, mean speed `0.898 m/s`, min clearance `0.037 m`
  - `U5_Coupled` `M0_SpinTurn_Polyline`: completion `70.92%`, mean stop ticks `528.3`, mean speed `0.780 m/s`, min clearance `0.032 m`
  - `U5_Coupled` `M2_Continuous_DWA`: completion `71.14%`, mean stop ticks `439.9`, mean speed `0.778 m/s`, min clearance `0.045 m`
  - `U5_Coupled` `M6_ResCoupled_MPPI`: completion `64.92%`, mean stop ticks `217.8`, mean speed `0.725 m/s`, min clearance `0.033 m`
  - `U5_Coupled` `M5_ContRL_PPO`: completion `52.95%`, mean stop ticks `937.9`, mean speed `0.628 m/s`, min clearance `0.045 m`
  - Paired `U5_Coupled` completion deltas vs `M0`: `M2` = **`+0.22 pp`** (`CI [-1.61, 2.07]`, `p=0.87085`), `M6` = **`-5.99 pp`** (`p=0.0`), `M5_ContRL_PPO` = **`-17.97 pp`** (`p=0.0`).

## Deliverable 3: `WP2` Gazebo 11 ODE Factor Attribution & Unified Motion (`10 Hz, 0.25s` Lag)
- **Factorial Decomposition (`F0..F6`, `44` pooled legs, `0` ODE contacts)**: `beta=1.35 + gamma_exec=0.75` (`F4_Beta135_Exec075`) maximizes Gazebo completion **`61.36% (27/44) -> 75.00% (33/44)`**; `F1_TurnBetaOnly` yields **`68.18% (30/44)`**, while `F2_ExecGentleOnly` (`52.27%`, collapse in `Het_Merge` `1/10`) and tight `F3_StallThreshOnly` (`56.82%`) degrade recovery.
- **Unified Gazebo `M1/M3` Honest Negative Gap (`66` legs)**: `OrigSIPP_M0` leads at **`65.15%` (`43/66`)**, `CPSA_M0` at **`59.09%` (`39/66`)**, whereas continuous `OrigSIPP_M3` (`27.27%`), `EA_M3` (`24.24%`), `OrigSIPP_M1` (`22.73%`), and `EA_M1` (`18.18%`) cut stop events (`2372 -> 811`) and shield brakes (`1956 -> 635`) yet stall under delayed finite-lag wall clearance (`NO-GO` for uncalibrated continuous control in lagged Gazebo).

## Deliverable 4: `WP1` `RAWSimO.Core` Blind Confirmation (`4Stn_FastLane b=48, seeds 201..203`)
| Method | Orders (Mean) | Failed Res (Mean) | Pure Algo (s) | Collisions |
|---|---:|---:|---:|---:|
| `FAR` | 87.33 | 170.3 | 0.078 | 0 |
| `WHCAv` | 88.00 | 409.7 | 26.734 | 0 |
| `Rust_CPSA_PhysAdapt` | 83.33 | 1726.3 | 5.054 | 0 |
| `Rust_Orig_SIPP_NativeFeedback` | 90.00 | 1871.0 | 2.357 | 0 |
| `Rust_EA_CPSIPP_NativeFeedback` | 89.67 | 843.0 | 2.479 | 0 |

## Deliverable 5: `WP3` Multi-Seed PyTorch Sequential RL (`K_legal > 1` Dev vs Blind `9001..9010`)
- **Trained GPU Multi-Seed Ensemble (`4` seeds `6001..6004`, `12` `.pt` weights, `0` pre/post-shield mismatch)**:
- `H4_SeqPPO_vs_FIFO_U5`: **`+0.00 pp`** (`70.92%` vs `70.92%`, `95% CI [0.0, 0.0]`, Wilcoxon `p=1.0`)
- `H4_SeqPPO_vs_MaxPress_U5`: **`-0.13 pp`** (`70.92%` vs `71.05%`, `p=1.0`)
- `H4_SeqDDQN_vs_FIFO_U5`: **`-0.13 pp`** (`70.79%` vs `70.92%`, `p=0.82925`)
- **Honest Gate Decision**: Both discrete sequential RL (`PyTorch_PPO_SeqCoord`, `PyTorch_DDQN_SeqCoord`) and continuous corridor RL (`M5_ContRL_PPO` `-17.97 pp`) fail to clear the pre-registered `>= +3.0 pp` engineering threshold over strong deterministic policies and carry formal verdict **`NO-GO / DOES NOT CLEAR 3% GATE`**.

## Deliverable 6: `WP4` Track B Cross-Fidelity (`T0 -> T4`) & Blind `T4` Confirmation
| Policy | Dev `T0` Obj | Dev `T2` Obj | Dev `T4` Obj | Blind `T4` Comp100 | Blind `T4` Obj | Custody Viol |
|---|---:|---:|---:|---:|---:|---:|
| `rule_v10` | 2346.8 | 18227.0 | 10712.4 | 100.0% | 1664.0 | 0 |
| `V19_ADAPTIVE_RL` | 2125.3 | 9474.8 | 8355.4 | 100.0% | 1612.2 | 0 |
| `V20_1_NAJS` | 2043.8 | 6469.2 | 8576.2 | 100.0% | 1612.2 | 0 |

## Deliverable 7: `WP5 / WP6` Pre-Registered Blind Audit & Platform Asset Registry (`v2.0.0`)
- **Pre-Registration & Single-Shot Seal**: Hypotheses `H1–H5` and dev-winning seeds frozen in `STAGE2_PREREGISTERED_HYPOTHESES.json` prior to single-shot evaluation on `9001..9010`, `RAWSimO 201..203`, and `Track B 201..202` (blind runtime `722.79 s`, `0` collisions, `0` shield mismatch).
- **Stage 2 Versioned Platform Assets (`amr_sched/platform/registry.py`)**: Registered `4` `v2.0.0` assets (`track_a_search_sipp_v2`, `wp_motion_free_space_v2`, `rawsimo_kinsync_v2`, `track_b_physical_najs_v2`) alongside preserved `6` Stage 1 assets (`PLATFORM_ASSET_REGISTRY`) verified by `Tests/test_stage2_coordination.py`.
