# Stage 2 `WP0`: Evidence Integrity, Equal-Wall-Clock Budget Curves & Global `Lazy-CPBS` Audit

> Runtime `39.61 s` · `Task 0` Manifest Intact: `True` · Blind `8001–8010` & `9001–9010`: Untouched · All Runs `ZeroCol`: `True`

## 1. Equal-Wall-Clock & Compute-Budget Curve (`U0_Clean` & `U5_Coupled`, `n=12` DEV pairs)
| Regime | Arm | Comp (%) | Search (ms) | Exp/Call | Anytime Cut (%) | Hold Fallbacks | ZeroCol |
|---|---|---:|---:|---:|---:|---:|:---:|
| `U0_Clean` | `B0_CPSA_Default4500` | **44.15%** | 11674.7 | 4457.6 | 0.00% | 1220.3 | `True` |
| `U0_Clean` | `B1a_CPSA_Budget12k` | **68.74%** | 18175.4 | 11403.0 | 0.00% | 642.8 | `True` |
| `U0_Clean` | `B1b_CPSA_PhysAdapt_Sync` | **68.97%** | 24407.1 | 11519.0 | 0.00% | 639.1 | `True` |
| `U0_Clean` | `B3_Orig_SIPP_PhysAdapt` | **72.02%** | 16.6 | 115.4 | 0.00% | 1.2 | `True` |
| `U0_Clean` | `B4a_TV_SIPP_Pareto` | **80.48%** | 42.5 | 156.3 | 0.00% | 1.4 | `True` |
| `U0_Clean` | `B4b_EA_CPSIPP_Filtered` | **78.38%** | 47.4 | 150.8 | 0.00% | 1.8 | `True` |
| `U0_Clean` | `B5_LazyCPBS_ContSIPP` | **80.13%** | 71.3 | 108.1 | 0.00% | 1.0 | `True` |
| `U0_Clean` | `B5b_GlobalLazyPT_CPBS` | **80.53%** | 44.9 | 105.1 | 0.00% | 0.9 | `True` |
| `U5_Coupled` | `B0_CPSA_Default4500` | **37.06%** | 10351.6 | 4446.1 | 0.00% | 1121.8 | `True` |
| `U5_Coupled` | `B1d_CPSA_EqWC_350exp` | **2.51%** | 1666.9 | 350.8 | 0.00% | 1921.2 | `True` |
| `U5_Coupled` | `B1e_CPSA_EqWC_900exp` | **7.32%** | 4147.7 | 899.9 | 0.00% | 1829.6 | `True` |
| `U5_Coupled` | `B1f_CPSA_EqWC_2200exp` | **21.82%** | 8943.2 | 2194.3 | 0.00% | 1556.1 | `True` |
| `U5_Coupled` | `B1a_CPSA_Budget12k` | **59.04%** | 15618.6 | 11000.0 | 0.00% | 577.7 | `True` |
| `U5_Coupled` | `B1b_CPSA_PhysAdapt_Sync` | **59.04%** | 21350.0 | 11138.4 | 0.00% | 577.3 | `True` |
| `U5_Coupled` | `B1g_CPSA_Budget24k` | **68.24%** | 17075.3 | 13690.4 | 0.00% | 220.8 | `True` |
| `U5_Coupled` | `B3_Orig_SIPP_PhysAdapt` | **61.56%** | 18.2 | 131.6 | 0.00% | 0.5 | `True` |
| `U5_Coupled` | `B4a_TV_SIPP_Pareto` | **69.01%** | 44.5 | 165.9 | 0.00% | 0.8 | `True` |
| `U5_Coupled` | `B4b_EA_CPSIPP_Filtered` | **69.57%** | 47.6 | 168.5 | 0.00% | 0.8 | `True` |
| `U5_Coupled` | `B5_LazyCPBS_ContSIPP` | **65.29%** | 95.2 | 113.5 | 0.00% | 0.5 | `True` |
| `U5_Coupled` | `B5b_GlobalLazyPT_CPBS` | **61.18%** | 51.8 | 103.1 | 0.00% | 1.0 | `True` |

## 2. Paired Comparisons (`Global Lazy-CPBS` vs Local 3-Agent vs `B4b` & Equal-WC `CPS-A*`)
- `U0_Clean` `B4b_vs_B5b_GlobalLazyPT`: **`-2.16 pp`** (95% bootstrap CI `[-6.58, 1.89]`, Wilcoxon `p=0.375`)
- `U0_Clean` `B5b_GlobalLazyPT_vs_B5_Local3`: **`+0.41 pp`** (95% bootstrap CI `[-2.31, 3.91]`, Wilcoxon `p=1.0`)
- `U5_Coupled` `B4b_vs_B5b_GlobalLazyPT`: **`+8.39 pp`** (95% bootstrap CI `[2.1, 14.58]`, Wilcoxon `p=0.03711`)
- `U5_Coupled` `B5b_GlobalLazyPT_vs_B5_Local3`: **`-4.11 pp`** (95% bootstrap CI `[-8.73, 0.04]`, Wilcoxon `p=0.20312`)
- `U5_Coupled` `B4b_vs_B1d_EqWC_350exp`: **`+67.06 pp`** (95% bootstrap CI `[60.74, 73.47]`, Wilcoxon `p=0.00049`)
- `U5_Coupled` `B4b_vs_B1e_EqWC_900exp`: **`+62.25 pp`** (95% bootstrap CI `[55.7, 68.41]`, Wilcoxon `p=0.00049`)
- `U5_Coupled` `B4b_vs_B1g_Budget24k`: **`+1.33 pp`** (95% bootstrap CI `[-1.5, 4.13]`, Wilcoxon `p=0.54688`)

## 3. `WP0.6` Statistical Reconciliation (`U5 B4b vs B5`: `95% CI [0.13, 8.45] pp` vs `p=0.08594`)
- Pairs: `n=12` (`8` non-zero, `4` exact ties `0.0` pp).
- Right-skewed difference mean **`+4.28 pp`** (SD `7.63 pp`) vs median **`+2.5 pp`** -> percentile bootstrap of arithmetic mean gives `[0.13, 8.45] pp`, whereas paired `t` (`p=0.07793`) and exact Wilcoxon signed-rank (`W=5.5`, `p=0.08594`) remain above `0.05`.
- **Classification**: **`DIRECTIONAL_POSITIVE_UNCONFIRMED`** (do not cite combined CI+Wilcoxon as confirmatory significance).

## 4. `WP0.7` Historical `IDEA_E` Pre/Post-Shield Gazebo Forensic Proof
| Scenario | `IDEA_A` Calls | `IDEA_E` Calls | `IDEA_E` Action Hist (`0/1/2`) | `Det == RL` Exact Trajectory Match |
|---|---:|---:|---|:---:|
| `GZ_Corridor_HeadOn` | 3 | 32 | `0/0/32` | `True` |
| `GZ_Intersection_Cross` | 4 | 55 | `0/0/55` | `True` |
| `GZ_Dynamic_Intruder` | 36 | 185 | `0/0/185` | `True` |
| `GZ_Het_Speed_Merge` | 6 | 94 | `0/0/94` | `True` |
| `GZ_Delay_Service_Cascade` | 35 | 185 | `0/0/185` | `True` |

## 5. Rust & Python Safety Shield Continuous Curve Preservation Check
| Test Case | Cmd `(v, w)` | Rust `atc_shield_filter` `(v, w)` | Python `AdaptiveProxy` `(v, w)` | Rust Intervened | Exact Parity |
|---|---|---|---|---|:---:|
| `OpenSpace_LeftCurve` | `[0.85, 0.95]` | `[0.85, 0.95]` | `[0.85, 0.95]` | `False` | `True` |
| `OpenSpace_RightCurve` | `[0.85, -0.95]` | `[0.85, -0.95]` | `[0.85, -0.95]` | `False` | `True` |
| `LateralPeer_CurveClear` | `[0.85, 0.9]` | `[0.85, 0.9]` | `[0.85, 0.9]` | `False` | `True` |
| `FrontPeer_ForcedScaleOrBrake` | `[0.95, 0.65]` | `[0.0, 0.0]` | `[0.0, 0.0]` | `True` | `True` |
