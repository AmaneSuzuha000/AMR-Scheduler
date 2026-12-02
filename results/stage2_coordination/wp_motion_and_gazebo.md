# Stage 2 `WP-Motion` (Free-Space AMR vs Structured AGV) & `WP2` Gazebo Mechanism Attribution

> Runtime `296.01 s` · All Motion `ZeroCol`: `True` · All Gazebo ODE `ZeroContacts`: `True`

## 1. Continuous `WP-Motion` (`M0–M4, M6`, Shared `B4b` Planner vs `B3 + M3`)
| Regime | Planner | Motion Controller | Comp (%) | Stall (s) | Stop Ticks | Mean Speed | Curv TV | Jerk | Min Clear | Shield Int | Ctrl ms | ZeroCol |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|:---:|
| `U0_Clean` | `B4b_EA_CPSIPP_Filtered` | `M0_SpinTurn_Polyline` | **85.76%** | 79.2 | 784.5 | 0.894 | 0.0674 | 0.00 | 0.366 | 186.8 | 0.000 | `True` |
| `U0_Clean` | `B4b_EA_CPSIPP_Filtered` | `M1_CurvReg_PurePursuit` | **84.69%** | 174.7 | 806.4 | 0.944 | 0.0616 | 0.00 | 0.094 | 515.4 | 0.000 | `True` |
| `U0_Clean` | `B4b_EA_CPSIPP_Filtered` | `M2_Continuous_DWA` | **84.07%** | 91.5 | 601.2 | 0.884 | 0.1054 | 0.00 | 0.062 | 330.1 | 0.000 | `True` |
| `U0_Clean` | `B4b_EA_CPSIPP_Filtered` | `M3_MPPI_TrajOpt` | **78.49%** | 65.0 | 442.2 | 0.858 | 0.2066 | 0.00 | 0.053 | 396.5 | 0.000 | `True` |
| `U0_Clean` | `B4b_EA_CPSIPP_Filtered` | `M4_Curve_RAMP` | **85.19%** | 72.1 | 424.5 | 0.886 | 0.0520 | 0.00 | 0.131 | 174.9 | 0.000 | `True` |
| `U0_Clean` | `B4b_EA_CPSIPP_Filtered` | `M6_ResCoupled_MPPI` | **81.91%** | 8.5 | 149.1 | 0.896 | 0.2124 | 0.00 | 0.046 | 117.5 | 0.000 | `True` |
| `U0_Clean` | `B3_Orig_SIPP_PhysAdapt` | `M3_MPPI_TrajOpt` | **73.78%** | 84.8 | 631.8 | 0.808 | 0.2084 | 0.00 | 0.051 | 561.9 | 0.000 | `True` |
| `U5_Coupled` | `B4b_EA_CPSIPP_Filtered` | `M0_SpinTurn_Polyline` | **69.93%** | 30.0 | 647.0 | 0.763 | 0.0634 | 0.00 | 0.331 | 228.0 | 0.000 | `True` |
| `U5_Coupled` | `B4b_EA_CPSIPP_Filtered` | `M1_CurvReg_PurePursuit` | **68.80%** | 29.0 | 395.5 | 0.768 | 0.0408 | 0.00 | 0.060 | 293.6 | 0.000 | `True` |
| `U5_Coupled` | `B4b_EA_CPSIPP_Filtered` | `M2_Continuous_DWA` | **74.05%** | 39.1 | 409.9 | 0.775 | 0.0928 | 0.00 | 0.069 | 302.1 | 0.000 | `True` |
| `U5_Coupled` | `B4b_EA_CPSIPP_Filtered` | `M3_MPPI_TrajOpt` | **58.79%** | 95.0 | 646.1 | 0.681 | 0.1661 | 0.00 | 0.067 | 635.1 | 0.000 | `True` |
| `U5_Coupled` | `B4b_EA_CPSIPP_Filtered` | `M4_Curve_RAMP` | **66.61%** | 112.8 | 674.6 | 0.732 | 0.0488 | 0.00 | 0.098 | 363.2 | 0.000 | `True` |
| `U5_Coupled` | `B4b_EA_CPSIPP_Filtered` | `M6_ResCoupled_MPPI` | **64.74%** | 58.1 | 428.5 | 0.704 | 0.1681 | 0.00 | 0.047 | 405.5 | 0.000 | `True` |
| `U5_Coupled` | `B3_Orig_SIPP_PhysAdapt` | `M3_MPPI_TrajOpt` | **53.71%** | 196.7 | 1223.0 | 0.635 | 0.1621 | 0.00 | 0.078 | 1195.2 | 0.000 | `True` |

### Paired `Comp %` Deltas over `M0_SpinTurn_Polyline` (`B4b` Fixed Coordinator)
- `U0_Clean` `M1_CurvReg_PurePursuit_vs_M0`: **`-1.07 pp`** (95% CI `[-5.71, 3.42]`, `p=0.6875`)
- `U0_Clean` `M2_Continuous_DWA_vs_M0`: **`-1.69 pp`** (95% CI `[-4.71, 1.34]`, `p=0.3125`)
- `U0_Clean` `M3_MPPI_TrajOpt_vs_M0`: **`-7.26 pp`** (95% CI `[-13.39, -1.34]`, `p=0.10938`)
- `U0_Clean` `M4_Curve_RAMP_vs_M0`: **`-0.57 pp`** (95% CI `[-3.66, 3.24]`, `p=0.875`)
- `U0_Clean` `M6_ResCoupled_MPPI_vs_M0`: **`-3.85 pp`** (95% CI `[-7.53, 0.4]`, `p=0.21875`)
- `U5_Coupled` `M1_CurvReg_PurePursuit_vs_M0`: **`-1.14 pp`** (95% CI `[-8.36, 4.41]`, `p=0.71875`)
- `U5_Coupled` `M2_Continuous_DWA_vs_M0`: **`+4.12 pp`** (95% CI `[0.13, 8.75]`, `p=0.15625`)
- `U5_Coupled` `M3_MPPI_TrajOpt_vs_M0`: **`-11.14 pp`** (95% CI `[-16.49, -6.25]`, `p=0.01562`)
- `U5_Coupled` `M4_Curve_RAMP_vs_M0`: **`-3.33 pp`** (95% CI `[-7.5, 0.8]`, `p=0.3125`)
- `U5_Coupled` `M6_ResCoupled_MPPI_vs_M0`: **`-5.19 pp`** (95% CI `[-12.03, 2.44]`, `p=0.14062`)

### Spatiotemporal Safe Corridor Width Tradeoff (`M3_MPPI`, `U5_Coupled`, Dense `BotNeckHub + AisleGrid`)
| Corridor Half-Width (m) | Comp (%) | Stop Ticks | Mean Speed (m/s) | Dist (m) | Shield Int | ZeroCol |
|---:|---:|---:|---:|---:|---:|:---:|
| 0.50 | **61.05%** | 761.0 | 0.688 | 2116.3 | 711.5 | `True` |
| 1.35 | **62.39%** | 933.5 | 0.676 | 2071.2 | 922.5 | `True` |
| 2.20 | **63.06%** | 853.2 | 0.682 | 2086.1 | 844.2 | `True` |

## 2. Gazebo `WP2.1` Factorized Attribution (`beta` × `gamma_exec` × `stall` × `kin_turn`, 4 Scenarios)
| Arm | Beta | GammaExec | Stall (m) | KinTurn | Total Legs | Pooled % | Mean Speed | Total Stops | Shield Brakes | Zero Contacts |
|---|---:|---:|---:|:---:|---:|---:|---:|---:|---:|:---:|
| `F0_Base_B045_G180_S060` | 0.45 | 1.80 | 0.060 | `False` | 27/44 | **61.36%** | 0.561 | 1787 | 1323 | `True` |
| `F1_TurnBetaOnly_B135` | 1.35 | 1.80 | 0.060 | `False` | 30/44 | **68.18%** | 0.570 | 1687 | 1272 | `True` |
| `F2_ExecGentleOnly_G075` | 0.45 | 0.75 | 0.060 | `False` | 23/44 | **52.27%** | 0.477 | 2318 | 1919 | `True` |
| `F3_StallThreshOnly_S025` | 0.45 | 1.80 | 0.025 | `False` | 25/44 | **56.82%** | 0.519 | 2124 | 1686 | `True` |
| `F4_Beta135_Exec075` | 1.35 | 0.75 | 0.060 | `False` | 33/44 | **75.00%** | 0.600 | 1580 | 1198 | `True` |
| `F5_AllThree_TurnCost` | 1.35 | 0.75 | 0.025 | `False` | 29/44 | **65.91%** | 0.536 | 2097 | 1750 | `True` |
| `F6_KinTurnModel_EA` | 1.35 | 0.75 | 0.025 | `True` | 29/44 | **65.91%** | 0.536 | 2097 | 1750 | `True` |

## 3. Gazebo `WP2.2–WP2.3` Unified Motion Interface (`6` Scenarios, `0.25 s` Lag, Scenario Wins Note)
| Arm | Planner | Motion | Total Legs | Pooled % | Mean Speed | Total Stops | Shield Brakes | Mean MinClear (m) | Zero Contacts |
|---|---|---|---:|---:|---:|---:|---:|---:|:---:|
| `CPSA_M0_SpinTurn` | `CPSA` | `M0_SpinTurn` | 39/66 | **59.09%** | 0.615 | 2157 | 1422 | 0.321 | `True` |
| `OrigSIPP_M0_SpinTurn` | `OrigSIPP` | `M0_SpinTurn` | 43/66 | **65.15%** | 0.578 | 2372 | 1956 | 0.209 | `True` |
| `OrigSIPP_M1_CurvPP` | `OrigSIPP` | `M1_CurvPurePursuit` | 15/66 | **22.73%** | 0.342 | 1991 | 1690 | 1.178 | `True` |
| `OrigSIPP_M3_MPPI` | `OrigSIPP` | `M3_MPPI_DelayComp` | 18/66 | **27.27%** | 0.342 | 1531 | 1121 | 0.722 | `True` |
| `EA_M1_CurvPP` | `EA_CPSIPP` | `M1_CurvPurePursuit` | 12/66 | **18.18%** | 0.355 | 1252 | 1048 | 1.427 | `True` |
| `EA_M3_MPPI` | `EA_CPSIPP` | `M3_MPPI_DelayComp` | 16/66 | **24.24%** | 0.379 | 811 | 635 | 0.847 | `True` |
