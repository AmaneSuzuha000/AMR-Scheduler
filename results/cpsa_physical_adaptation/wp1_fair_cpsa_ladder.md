# WP1: Fair `CPS-A* PhysAdapt` Ladder (`B0–B5`) & Causal Gain Decomposition

> Wall `503.8 s` · Non-blind DEV splits (`4` topologies × `2` regimes × `3` seeds `[6301..6303]` = `24` paired conditions/arm, `8001–8010` untouched) · All Continuous `ZeroCol`: `True`

## 1. Discrete MAPF Sanity (`Official_Map_B` 80 AGVs / `ScaleA_Warehouse_80x60` 400 AGVs)
| Map | Arm | Completed | Exp/Call | Anytime Cut (%) | CPU/Wall (s) | ZeroConf |
|---|---|---:|---:|---:|---:|:---:|
| `Official_Map_B` | `B0_CPSA_Default4500` | **568.0** | 574.9 | 0.00% | 1.03s | `True` |
| `Official_Map_B` | `B1b_CPSA_PhysAdapt_Sync` | **568.0** | 723.9 | 0.00% | 1.25s | `True` |
| `Official_Map_B` | `B3_Orig_SIPP_PhysAdapt` | **502.0** | 55.1 | 0.00% | 0.64s | `True` |
| `Official_Map_B` | `B4a_TV_SIPP_Pareto` | **568.0** | 125.2 | 0.00% | 1.58s | `True` |
| `ScaleA_Warehouse_80x60` | `B0_CPSA_Default4500` | **870.0** | 2325.7 | 0.00% | 14.41s | `True` |
| `ScaleA_Warehouse_80x60` | `B1b_CPSA_PhysAdapt_Sync` | **881.0** | 2736.5 | 0.00% | 13.16s | `True` |
| `ScaleA_Warehouse_80x60` | `B3_Orig_SIPP_PhysAdapt` | **877.0** | 324.4 | 0.00% | 5.21s | `True` |
| `ScaleA_Warehouse_80x60` | `B4a_TV_SIPP_Pareto` | **843.0** | 1303.3 | 5.46% | 23.65s | `True` |

## 2. Continuous DEV Ladder (`B0`..`B5`: Adaptation vs Representation vs Algorithmic Gain)
| Regime | Arm | Comp (%) | Stall (s) | Search (ms) | Exp/Call | Anytime Cut (%) | Hold Fallbacks | Shield Intv | ZeroCol |
|---|---|---:|---:|---:|---:|---:|---:|---:|:---:|
| `U0_Clean` | `B0_CPSA_Default4500` | **44.15%** | 1475.9 | 11674.7 | 4457.6 | 0.00% | 1220.3 | 56.7 | `True` |
| `U0_Clean` | `B1a_CPSA_Budget12k` | **68.74%** | 773.6 | 18175.4 | 11403.0 | 0.00% | 642.8 | 83.3 | `True` |
| `U0_Clean` | `B1b_CPSA_PhysAdapt_Sync` | **68.97%** | 768.7 | 24407.1 | 11519.0 | 0.00% | 639.1 | 88.8 | `True` |
| `U0_Clean` | `B1c_CPSA_Macro1s_Adapt` | **66.32%** | 909.5 | 29304.1 | 9805.6 | 0.00% | 754.8 | 69.2 | `True` |
| `U0_Clean` | `B2_CPSA_ExecAware` | **69.56%** | 784.3 | 24651.8 | 11522.3 | 0.00% | 651.0 | 69.1 | `True` |
| `U0_Clean` | `B3_Orig_SIPP_PhysAdapt` | **72.02%** | 149.9 | 16.6 | 115.4 | 0.00% | 1.2 | 358.8 | `True` |
| `U0_Clean` | `B4a_TV_SIPP_Pareto` | **80.48%** | 75.1 | 42.5 | 156.3 | 0.00% | 1.4 | 268.2 | `True` |
| `U0_Clean` | `B4b_EA_CPSIPP_Filtered` | **78.38%** | 113.9 | 47.4 | 150.8 | 0.00% | 1.8 | 403.7 | `True` |
| `U0_Clean` | `B4c_EA_CPSIPP_NoCone` | **78.80%** | 103.9 | 47.0 | 162.3 | 0.00% | 1.3 | 354.8 | `True` |
| `U0_Clean` | `B5_LazyCPBS_ContSIPP` | **80.13%** | 50.4 | 71.3 | 108.1 | 0.00% | 1.0 | 237.7 | `True` |
| `U5_Coupled` | `B0_CPSA_Default4500` | **37.06%** | 1372.1 | 10351.6 | 4446.1 | 0.00% | 1121.8 | 158.3 | `True` |
| `U5_Coupled` | `B1a_CPSA_Budget12k` | **59.04%** | 702.6 | 15618.6 | 11000.0 | 0.00% | 577.7 | 119.1 | `True` |
| `U5_Coupled` | `B1b_CPSA_PhysAdapt_Sync` | **59.04%** | 702.1 | 21350.0 | 11138.4 | 0.00% | 577.3 | 119.1 | `True` |
| `U5_Coupled` | `B1c_CPSA_Macro1s_Adapt` | **55.71%** | 819.4 | 26542.5 | 9783.2 | 0.00% | 674.4 | 128.1 | `True` |
| `U5_Coupled` | `B2_CPSA_ExecAware` | **59.08%** | 714.3 | 25745.3 | 11140.9 | 0.00% | 586.9 | 103.8 | `True` |
| `U5_Coupled` | `B3_Orig_SIPP_PhysAdapt` | **61.56%** | 92.5 | 18.2 | 131.6 | 0.00% | 0.5 | 468.2 | `True` |
| `U5_Coupled` | `B4a_TV_SIPP_Pareto` | **69.01%** | 34.6 | 44.5 | 165.9 | 0.00% | 0.8 | 259.1 | `True` |
| `U5_Coupled` | `B4b_EA_CPSIPP_Filtered` | **69.57%** | 26.4 | 47.6 | 168.5 | 0.00% | 0.8 | 211.2 | `True` |
| `U5_Coupled` | `B4c_EA_CPSIPP_NoCone` | **69.52%** | 74.1 | 46.1 | 164.8 | 0.00% | 0.8 | 270.3 | `True` |
| `U5_Coupled` | `B5_LazyCPBS_ContSIPP` | **65.29%** | 62.4 | 95.2 | 113.5 | 0.00% | 0.5 | 269.3 | `True` |

## 3. Causal Gain Decomposition (`Delta_total = Delta_adaptation + Delta_repr + Delta_algo`)
### `U0_Clean`
- **`Delta_Budget_B1a_vs_B0`**: **`+24.60 pp`** (95% paired CI `[17.51, 32.86] pp`, `p=0.00049`)
- **`Delta_PhysAdapt_B1b_vs_B0`**: **`+24.82 pp`** (95% paired CI `[18.32, 32.66] pp`, `p=0.00049`)
- **`Delta_Macro1s_B1c_vs_B0`**: **`+22.17 pp`** (95% paired CI `[15.32, 30.68] pp`, `p=0.00049`)
- **`Delta_ExecOnCPSA_B2_vs_B1b`**: **`+0.59 pp`** (95% paired CI `[0.0, 1.49] pp`, `p=0.50000`)
- **`Delta_SIPPRepr_B3_vs_B1b`**: **`+3.05 pp`** (95% paired CI `[-5.39, 10.8] pp`, `p=0.46387`)
- **`Delta_TVPareto_B4a_vs_B3`**: **`+8.46 pp`** (95% paired CI `[2.05, 16.03] pp`, `p=0.01953`)
- **`Delta_EACPSIPP_B4b_vs_B1b`**: **`+9.41 pp`** (95% paired CI `[3.13, 16.23] pp`, `p=0.02197`)
- **`Delta_EACPSIPP_B4b_vs_B2`**: **`+8.82 pp`** (95% paired CI `[2.8, 15.41] pp`, `p=0.02930`)
- **`Delta_EACPSIPP_B4b_vs_LazyCPBS`**: **`-1.75 pp`** (95% paired CI `[-7.06, 3.27] pp`, `p=0.51562`)
### `U5_Coupled`
- **`Delta_Budget_B1a_vs_B0`**: **`+21.98 pp`** (95% paired CI `[14.32, 30.9] pp`, `p=0.00098`)
- **`Delta_PhysAdapt_B1b_vs_B0`**: **`+21.98 pp`** (95% paired CI `[14.32, 30.9] pp`, `p=0.00098`)
- **`Delta_Macro1s_B1c_vs_B0`**: **`+18.65 pp`** (95% paired CI `[10.97, 27.98] pp`, `p=0.00195`)
- **`Delta_ExecOnCPSA_B2_vs_B1b`**: **`+0.04 pp`** (95% paired CI `[-0.78, 0.89] pp`, `p=1.00000`)
- **`Delta_SIPPRepr_B3_vs_B1b`**: **`+2.52 pp`** (95% paired CI `[-4.23, 9.25] pp`, `p=0.53076`)
- **`Delta_TVPareto_B4a_vs_B3`**: **`+7.45 pp`** (95% paired CI `[2.23, 12.28] pp`, `p=0.01758`)
- **`Delta_EACPSIPP_B4b_vs_B1b`**: **`+10.53 pp`** (95% paired CI `[5.5, 15.14] pp`, `p=0.00391`)
- **`Delta_EACPSIPP_B4b_vs_B2`**: **`+10.49 pp`** (95% paired CI `[5.64, 15.02] pp`, `p=0.00391`)
- **`Delta_EACPSIPP_B4b_vs_LazyCPBS`**: **`+4.28 pp`** (95% paired CI `[0.13, 8.45] pp`, `p=0.08594`)
