# Task 1: EA-CPSIPP Final Blind Scientific Evidence Audit (`seeds 8001–8010`)

## 1. Sample Structure & Safety Terminology (Exact Accounting)
- **Task 0 Manifest Intact**: `True` (`drifted=0`) | **RL Weights SHA-256**: `129c5aa8db8ab54781a16e4036e785b06cb5cb03ba7a34d7570f4e208fbce36c`
- **Discrete MAPF Blind Runs**: `78` runs (`Official_Map_B` 80×10 + `ScaleA_80x60` 400×3) — **Zero Vertex/Edge Conflicts (`ZeroConf`)**: `True`.
- **Continuous Physical Blind Runs**: `1560` runs = **`120` paired experimental conditions** (`4` unseen topologies × `3` regimes × `10` blind seeds `8001–8010`, **NOT** 1,560 independent instances) evaluated identically across `13` arms — **Zero Detected Swept Collisions (`ZeroCol`)**: `True`.
- **Sustained `N=100 (160 s)` Real-Time Runs**: `9` runs (`8001–8003`, `S0`/`H3`/`H4b`) — **Zero Detected Collisions**: `True`; `H4b_FilteredExec` = `8.26x` RT, `P50/95/99/Max = 4.7/6.2/7.5/8.8 ms`.
- **Historical Outlier Boundary**: Prior `U5 -0.0087 m` remains `UNREPRODUCED_IN_114_PHS_SWEEP`.

## 2. Continuous Blind Performance: Absolute (`pp`) vs Relative (`%`) Effects & Clustered CIs
| Regime | Arm | Comp (%) | vs `Orig_SIPP` Abs (pp) | vs `Orig_SIPP` Rel (%) | Paired 95% CI (pp) | Topology-Clustered 95% CI (pp, df=3) | vs `C1_CPSA*` Abs (pp) | Stall (s) | ZeroCol |
|---|---|---:|---:|---:|---|---|---:|---:|:---:|
| `U0_Clean` | `C0_CAStar` | 69.63% | -8.46 pp | -10.83% | `[-11.83, -5.44]` | `[-18.41, +1.49]` | +25.61 pp | 587.1 | `True` |
| `U0_Clean` | `C1_CPSAStar_L1T1` | 44.01% | -34.07 pp | -43.64% | `[-39.46, -28.88]` | `[-56.82, -11.32]` | +0.00 pp | 1442.3 | `True` |
| `U0_Clean` | `S0_Orig_SIPP` | 78.09% | +0.00 pp | +0.00% | `[+0.00, +0.00]` | `[+0.00, +0.00]` | +34.07 pp | 48.6 | `True` |
| `U0_Clean` | `H0_StaticLTM_SIPP` | 78.67% | +0.58 pp | +0.75% | `[-1.24, +2.70]` | `[-2.24, +3.41]` | +34.66 pp | 52.2 | `True` |
| `U0_Clean` | `H2_TV_SIPP_Single` | 81.67% | +3.58 pp | +4.59% | `[+1.50, +5.86]` | `[+0.06, +7.10]` | +37.65 pp | 18.0 | `True` |
| `U0_Clean` | `H3_TV_SIPP_Pareto` | 81.04% | +2.96 pp | +3.79% | `[+0.77, +5.40]` | `[-1.78, +7.69]` | +37.03 pp | 25.0 | `True` |
| `U0_Clean` | `H4_EA_CPSIPP_Full` | 83.62% | +5.54 pp | +7.09% | `[+3.04, +8.25]` | `[+0.80, +10.27]` | +39.61 pp | 21.2 | `True` |
| `U0_Clean` | `H4b_FilteredExec` | 82.03% | +3.94 pp | +5.05% | `[+1.34, +7.01]` | `[-0.13, +8.01]` | +38.01 pp | 24.3 | `True` |
| `U0_Clean` | `H4b_NoCone` | 83.55% | +5.46 pp | +6.99% | `[+3.04, +8.26]` | `[-0.65, +11.57]` | +39.53 pp | 13.8 | `True` |
| `U0_Clean` | `Det_Adaptive_Mode_Rule` | 81.91% | +3.83 pp | +4.90% | `[+1.05, +6.94]` | `[+0.21, +7.45]` | +37.90 pp | 32.0 | `True` |
| `U0_Clean` | `IDEA_A_SeqPPO_ModeBudget` | 82.05% | +3.96 pp | +5.07% | `[+1.55, +6.66]` | `[-2.22, +10.14]` | +38.03 pp | 29.8 | `True` |
| `U0_Clean` | `IDEA_D_SMDP_DDQN_Fresh` | 81.09% | +3.00 pp | +3.84% | `[+0.67, +5.43]` | `[+0.58, +5.43]` | +37.07 pp | 29.0 | `True` |
| `U0_Clean` | `IDEA_E_SafeSpeedGate_PPO` | 81.27% | +3.18 pp | +4.08% | `[+0.62, +6.22]` | `[-3.60, +9.97]` | +37.26 pp | 44.4 | `True` |
| `U3_ServiceCV0.8` | `C0_CAStar` | 68.11% | -6.80 pp | -9.08% | `[-10.18, -3.55]` | `[-16.93, +3.33]` | +24.11 pp | 571.1 | `True` |
| `U3_ServiceCV0.8` | `C1_CPSAStar_L1T1` | 44.01% | -30.91 pp | -41.26% | `[-36.15, -25.51]` | `[-53.54, -8.28]` | +0.00 pp | 1419.7 | `True` |
| `U3_ServiceCV0.8` | `S0_Orig_SIPP` | 74.92% | +0.00 pp | +0.00% | `[+0.00, +0.00]` | `[+0.00, +0.00]` | +30.91 pp | 69.2 | `True` |
| `U3_ServiceCV0.8` | `H0_StaticLTM_SIPP` | 77.14% | +2.23 pp | +2.97% | `[-0.03, +4.89]` | `[-2.18, +6.64]` | +33.13 pp | 73.1 | `True` |
| `U3_ServiceCV0.8` | `H2_TV_SIPP_Single` | 81.37% | +6.45 pp | +8.61% | `[+3.53, +9.52]` | `[+5.21, +7.69]` | +37.36 pp | 23.3 | `True` |
| `U3_ServiceCV0.8` | `H3_TV_SIPP_Pareto` | 81.50% | +6.59 pp | +8.79% | `[+3.60, +9.79]` | `[+4.86, +8.31]` | +37.50 pp | 21.6 | `True` |
| `U3_ServiceCV0.8` | `H4_EA_CPSIPP_Full` | 80.11% | +5.20 pp | +6.94% | `[+2.34, +8.14]` | `[+2.67, +7.73]` | +36.11 pp | 30.9 | `True` |
| `U3_ServiceCV0.8` | `H4b_FilteredExec` | 81.04% | +6.12 pp | +8.17% | `[+3.17, +9.46]` | `[+4.60, +7.64]` | +37.03 pp | 26.0 | `True` |
| `U3_ServiceCV0.8` | `H4b_NoCone` | 82.78% | +7.87 pp | +10.50% | `[+5.12, +10.85]` | `[+6.13, +9.61]` | +38.78 pp | 8.1 | `True` |
| `U3_ServiceCV0.8` | `Det_Adaptive_Mode_Rule` | 79.93% | +5.02 pp | +6.70% | `[+2.51, +7.90]` | `[+2.17, +7.87]` | +35.93 pp | 22.9 | `True` |
| `U3_ServiceCV0.8` | `IDEA_A_SeqPPO_ModeBudget` | 79.00% | +4.09 pp | +5.46% | `[+1.40, +6.87]` | `[-0.12, +8.29]` | +35.00 pp | 26.9 | `True` |
| `U3_ServiceCV0.8` | `IDEA_D_SMDP_DDQN_Fresh` | 81.37% | +6.46 pp | +8.62% | `[+3.47, +9.88]` | `[+5.33, +7.58]` | +37.36 pp | 24.5 | `True` |
| `U3_ServiceCV0.8` | `IDEA_E_SafeSpeedGate_PPO` | 80.23% | +5.31 pp | +7.09% | `[+2.55, +8.37]` | `[+2.95, +7.68]` | +36.22 pp | 37.6 | `True` |
| `U5_Coupled` | `C0_CAStar` | 58.74% | -5.35 pp | -8.35% | `[-8.21, -2.53]` | `[-9.53, -1.17]` | +18.83 pp | 543.7 | `True` |
| `U5_Coupled` | `C1_CPSAStar_L1T1` | 39.91% | -24.18 pp | -37.73% | `[-28.25, -19.83]` | `[-38.71, -9.66]` | +0.00 pp | 1352.8 | `True` |
| `U5_Coupled` | `S0_Orig_SIPP` | 64.09% | +0.00 pp | +0.00% | `[+0.00, +0.00]` | `[+0.00, +0.00]` | +24.18 pp | 81.1 | `True` |
| `U5_Coupled` | `H0_StaticLTM_SIPP` | 64.85% | +0.75 pp | +1.17% | `[-1.36, +2.90]` | `[-1.69, +3.20]` | +24.94 pp | 44.0 | `True` |
| `U5_Coupled` | `H2_TV_SIPP_Single` | 68.82% | +4.72 pp | +7.37% | `[+1.74, +7.94]` | `[+0.92, +8.52]` | +28.91 pp | 24.1 | `True` |
| `U5_Coupled` | `H3_TV_SIPP_Pareto` | 68.74% | +4.65 pp | +7.25% | `[+1.55, +8.02]` | `[+1.08, +8.21]` | +28.83 pp | 27.2 | `True` |
| `U5_Coupled` | `H4_EA_CPSIPP_Full` | 69.00% | +4.91 pp | +7.66% | `[+2.32, +7.68]` | `[+1.32, +8.50]` | +29.09 pp | 24.9 | `True` |
| `U5_Coupled` | `H4b_FilteredExec` | 69.06% | +4.97 pp | +7.75% | `[+2.01, +8.20]` | `[+1.37, +8.57]` | +29.15 pp | 22.5 | `True` |
| `U5_Coupled` | `H4b_NoCone` | 68.69% | +4.60 pp | +7.17% | `[+2.30, +7.03]` | `[+1.75, +7.44]` | +28.78 pp | 23.9 | `True` |
| `U5_Coupled` | `Det_Adaptive_Mode_Rule` | 69.25% | +5.16 pp | +8.05% | `[+2.65, +7.81]` | `[+1.92, +8.40]` | +29.35 pp | 20.1 | `True` |
| `U5_Coupled` | `IDEA_A_SeqPPO_ModeBudget` | 69.24% | +5.14 pp | +8.02% | `[+2.58, +7.98]` | `[+1.43, +8.85]` | +29.33 pp | 13.4 | `True` |
| `U5_Coupled` | `IDEA_D_SMDP_DDQN_Fresh` | 69.15% | +5.06 pp | +7.89% | `[+2.09, +8.29]` | `[+1.45, +8.67]` | +29.24 pp | 23.1 | `True` |
| `U5_Coupled` | `IDEA_E_SafeSpeedGate_PPO` | 68.29% | +4.19 pp | +6.54% | `[+1.16, +7.42]` | `[-0.06, +8.45]` | +28.38 pp | 42.7 | `True` |

## 3. Equal-Weight Regime Averages (`120` Conditions / Arm) & Key Mechanism Caveats
- **`H4b_FilteredExec` vs `S0_Orig_SIPP`**: `72.36% -> 77.37%` (**`+5.01 pp`** absolute, **`+6.92%`** relative, 120-condition paired CI `[3.35, 6.79] pp`). Notice `U0=+3.94 pp (+5.05%)`, `U3=+6.12 pp (+8.17%)`, `U5=+4.97 pp (+7.75%)`.
- **`PartialCone` Conditioning (`U3_ServiceCV0.8`)**: `H4b_NoCone` (`82.78%`) exceeded `H4b_FilteredExec` with `PartialCone` (`81.04%`) by **`+1.75 pp`** (`95%` paired CI `[0.14, 3.6] pp`, cluster CI `[-0.55, 4.04] pp`). Thus `Physical PDG + PartialCone` is **`CONDITIONAL GO`**, not universally additive.
- **`C1_CPSAStar_L1T1` Comparison Boundary**: Represents our continuous swept-shield configuration (`L=1, T=1`, `max_expansions=4500`) under continuous kinematics; it must NOT be conflated with the full discrete paper configuration of original `CPS-A*`.
- **RL `3%` Gate Failure**: `IDEA_A`, `IDEA_D`, and `IDEA_E` all achieved `ZeroCol=True` (`0/1560` detected collisions) and in `U5` `IDEA_A` reached `69.24%` (`-0.01%` relative vs `Det_Adaptive_Mode_Rule 69.25%`, stall `13.4 s`), but across regimes relative gain vs strongest deterministic baseline stayed `-4.57%` to `-0.01%` (strictly `< +3.0%`).
- **Dominance & Optimality Scope**: `exact_wait_dom=True` guarantees domination only under exact static-graph wait accumulation; configuration-dependent turn penalties (`beta > 0`) and finite `pareto_labels` / `deadline_us` bounds classify the solver as **anytime bounded-label heuristic search** with **NO proved $\varepsilon$-suboptimality bound**.
