# v2.10.0 layout co-design, transport scheduling, and dynamic recovery

## Layout co-design under fixed G3

W1 contains 180 saturated traffic runs and 120 production runs. Physical feedback was disabled for this panel. The artifact records 0 safety failures.

The table reports the registered W1 fused layout and planner reference gates.

| Gate | Result |
| --- | --- |
| mean_traveling_at_least_10 | True |
| peak_traveling_at_least_15 | True |
| throughput_gain_at_least_2_5x | True |
| throughput_ratio | 7.9523809523809526 |
| wait_share_below_45_percent | False |
| wait_share_below_60_percent | False |

### Saturated traffic per cell


| Layout | Planner | Fleet or regime | Pairs | jobs_per_hour | reservation_wait_share | mean_traveling |
| --- | --- | --- | --- | --- | --- | --- |
| L0_frozen | T0_contiguous | 40 | 5 | 18.7 | 0.9259954777860135 | 2.5835 |
| L0_frozen | T0_contiguous | 70 | 5 | 18.9 | 0.9612053402163648 | 2.3650277777777777 |
| L0_frozen | T0_contiguous | 100 | 5 | 19.4 | 0.9731748972333056 | 2.3369166666666668 |
| L0_frozen | T3_ea_cpsipp | 40 | 5 | 19.6 | 0.9264161364144364 | 2.566527777777778 |
| L0_frozen | T3_ea_cpsipp | 70 | 5 | 19.6 | 0.9604035699479766 | 2.414527777777778 |
| L0_frozen | T3_ea_cpsipp | 100 | 5 | 19.5 | 0.9729988042919535 | 2.3524166666666666 |
| L0_frozen | T6_sgm_memir | 40 | 5 | 19.5 | 0.9263993452717642 | 2.5683055555555554 |
| L0_frozen | T6_sgm_memir | 70 | 5 | 19.3 | 0.9608134176766017 | 2.3900555555555556 |
| L0_frozen | T6_sgm_memir | 100 | 5 | 19.5 | 0.9729988042919535 | 2.3524166666666666 |
| L1_dock_decoupled | T0_contiguous | 40 | 5 | 23.1 | 0.9075604457226631 | 3.228388888888889 |
| L1_dock_decoupled | T0_contiguous | 70 | 5 | 25.2 | 0.946386614096179 | 3.2743333333333333 |
| L1_dock_decoupled | T0_contiguous | 100 | 5 | 27.3 | 0.9616652078252493 | 3.3434166666666667 |
| L1_dock_decoupled | T3_ea_cpsipp | 40 | 5 | 27.9 | 0.8950862927657876 | 3.6622500000000002 |
| L1_dock_decoupled | T3_ea_cpsipp | 70 | 5 | 28.0 | 0.9399825521381834 | 3.669277777777778 |
| L1_dock_decoupled | T3_ea_cpsipp | 100 | 5 | 28.3 | 0.9593224280060799 | 3.551388888888889 |
| L1_dock_decoupled | T6_sgm_memir | 40 | 5 | 28.2 | 0.8955337575560389 | 3.6451944444444444 |
| L1_dock_decoupled | T6_sgm_memir | 70 | 5 | 27.6 | 0.9422599474673471 | 3.5260833333333332 |
| L1_dock_decoupled | T6_sgm_memir | 100 | 5 | 28.9 | 0.9592094748996216 | 3.558638888888889 |
| L2_dual_staging | T0_contiguous | 40 | 5 | 42.7 | 0.8487284906077043 | 5.24775 |
| L2_dual_staging | T0_contiguous | 70 | 5 | 44.9 | 0.9144114779260945 | 5.197166666666667 |
| L2_dual_staging | T0_contiguous | 100 | 5 | 50.4 | 0.9381255812463745 | 5.353694444444445 |
| L2_dual_staging | T3_ea_cpsipp | 40 | 5 | 53.5 | 0.8320067582199097 | 5.820444444444444 |
| L2_dual_staging | T3_ea_cpsipp | 70 | 5 | 54.0 | 0.895865049369342 | 6.343444444444445 |
| L2_dual_staging | T3_ea_cpsipp | 100 | 5 | 52.1 | 0.9326430301338806 | 5.844805555555555 |
| L2_dual_staging | T6_sgm_memir | 40 | 5 | 51.6 | 0.8444165058097458 | 5.3782499999999995 |
| L2_dual_staging | T6_sgm_memir | 70 | 5 | 50.8 | 0.9056137951595382 | 5.739138888888889 |
| L2_dual_staging | T6_sgm_memir | 100 | 5 | 52.1 | 0.9348303242093322 | 5.6465555555555556 |
| L3_twin_arterial | T0_contiguous | 40 | 5 | 118.3 | 0.5340856412396886 | 15.649277777777778 |
| L3_twin_arterial | T0_contiguous | 70 | 5 | 130.5 | 0.7196148775466498 | 16.438166666666667 |
| L3_twin_arterial | T0_contiguous | 100 | 5 | 138.9 | 0.7987013495914697 | 16.819972222222223 |
| L3_twin_arterial | T3_ea_cpsipp | 40 | 5 | 179.1 | 0.40623908914016016 | 19.791777777777778 |
| L3_twin_arterial | T3_ea_cpsipp | 70 | 5 | 181.3 | 0.6267334659488247 | 21.870666666666665 |
| L3_twin_arterial | T3_ea_cpsipp | 100 | 5 | 161.5 | 0.752756821438707 | 20.691444444444446 |
| L3_twin_arterial | T6_sgm_memir | 40 | 5 | 162.7 | 0.4832751704692719 | 17.19763888888889 |
| L3_twin_arterial | T6_sgm_memir | 70 | 5 | 171.4 | 0.6672529835668874 | 19.464111111111112 |
| L3_twin_arterial | T6_sgm_memir | 100 | 5 | 157.5 | 0.7688321567930708 | 19.329416666666667 |

### Production per cell


| Layout | Planner | Fleet or regime | Pairs | wagon_completions | within_3h_from_arrival_ratio | restricted_turnaround_from_arrival_s |
| --- | --- | --- | --- | --- | --- | --- |
| L0_frozen | T0_contiguous | R1 | 5 | 50 | 0.984 | 8829.220000000001 |
| L0_frozen | T0_contiguous | R3_Cal | 5 | 23.4 | 0.11578947368421053 | 22737.28947368421 |
| L0_frozen | T0_contiguous | R5_Cal | 5 | 22.8 | 0.03888888888888889 | 23042.961666666666 |
| L0_frozen | T6_sgm_memir | R1 | 5 | 50 | 0.992 | 8526.564 |
| L0_frozen | T6_sgm_memir | R3_Cal | 5 | 22.8 | 0.11578947368421053 | 21884.647368421054 |
| L0_frozen | T6_sgm_memir | R5_Cal | 5 | 20.2 | 0.04444444444444444 | 24747.4925 |
| L1_dock_decoupled | T0_contiguous | R1 | 5 | 50 | 0.996 | 8440.503999999999 |
| L1_dock_decoupled | T0_contiguous | R3_Cal | 5 | 30.6 | 0.09999999999999999 | 21959.194736842106 |
| L1_dock_decoupled | T0_contiguous | R5_Cal | 5 | 29.2 | 0.04444444444444444 | 20542.39816666667 |
| L1_dock_decoupled | T6_sgm_memir | R1 | 5 | 50 | 0.996 | 8362.396 |
| L1_dock_decoupled | T6_sgm_memir | R3_Cal | 5 | 33.8 | 0.07368421052631578 | 20842.447368421053 |
| L1_dock_decoupled | T6_sgm_memir | R5_Cal | 5 | 30.2 | 0.07777777777777778 | 20543.889444444445 |
| L2_dual_staging | T0_contiguous | R1 | 5 | 50 | 1.0 | 6958.4439999999995 |
| L2_dual_staging | T0_contiguous | R3_Cal | 5 | 38 | 0.14736842105263157 | 15805.473684210527 |
| L2_dual_staging | T0_contiguous | R5_Cal | 5 | 36 | 0.8777777777777778 | 8704.16711111111 |
| L2_dual_staging | T6_sgm_memir | R1 | 5 | 50 | 1.0 | 6926.304 |
| L2_dual_staging | T6_sgm_memir | R3_Cal | 5 | 38 | 0.23157894736842105 | 13308.436842105264 |
| L2_dual_staging | T6_sgm_memir | R5_Cal | 5 | 36 | 0.9333333333333333 | 8367.261 |
| L3_twin_arterial | T0_contiguous | R1 | 5 | 50 | 1.0 | 6502.028 |
| L3_twin_arterial | T0_contiguous | R3_Cal | 5 | 38 | 1.0 | 7294.257894736842 |
| L3_twin_arterial | T0_contiguous | R5_Cal | 5 | 36 | 0.9722222222222222 | 7761.6014444444445 |
| L3_twin_arterial | T6_sgm_memir | R1 | 5 | 50 | 1.0 | 6514.736 |
| L3_twin_arterial | T6_sgm_memir | R3_Cal | 5 | 38 | 1.0 | 7292.973684210526 |
| L3_twin_arterial | T6_sgm_memir | R5_Cal | 5 | 36 | 0.9777777777777777 | 7762.918777777778 |

## Frozen CRC-LNS v3 scheduling evaluation

The 50-instance development panel informed a search revision before all 50 v3 runs were refreshed; its six Holm-adjusted comparisons are therefore **exploratory (post-revision)**. The 12-instance unseen holdout evaluated the frozen solver with zero tuning and independent schedule verification; its six Holm-adjusted comparisons are **confirmatory**. Negative paired differences favor CRC-LNS v3. Holm correction covers six comparisons per panel.

| Panel | Instances | Verified schedules | Dual-certified | Verifier violations | Negative bound gaps | Budget overruns | Largest overrun in seconds |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Exploratory development (post-revision) | 50 | 350 | 50 | 0 | 0 | 31 | 0.06832059999578632 |
| Confirmatory unseen holdout | 12 | 84 | 12 | 0 | 0 | 10 | 0.06120520000695251 |

### Exploratory development (post-revision) paired objective comparisons


| Comparator | Wins | Ties | Losses | Mean delta | 95% paired bootstrap CI | Wilcoxon p | Holm p |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CRC_LNS_v290 | 20 | 11 | 19 | -125.62 | [-230.76149999999998, -39.45950000000004] | 0.026540795901382808 | 0.026540795901382808 |
| TS_BDY23 | 48 | 1 | 1 | -125.4 | [-175.04, -80.31950000000003] | 3.9683811792201595e-12 | 1.9841905896100798e-11 |
| HGTS_XLG23 | 35 | 3 | 12 | -29.94 | [-89.7205, 31.141999999999825] | 0.00504755447556704 | 0.01009510895113408 |
| SPGA_JL26 | 50 | 0 | 0 | -266.08 | [-375.1, -172.98] | 1.7763568394002505e-15 | 1.0658141036401503e-14 |
| CPSAT_Warm15s | 34 | 10 | 6 | -244.16 | [-353.64, -150.84] | 7.73070496506989e-10 | 3.092281986027956e-09 |
| CPSAT_Ref60s | 31 | 11 | 8 | -238.6 | [-347.5815, -145.41950000000003] | 5.2019458962604403e-08 | 1.560583768878132e-07 |

### Confirmatory unseen holdout paired objective comparisons


| Comparator | Wins | Ties | Losses | Mean delta | 95% paired bootstrap CI | Wilcoxon p | Holm p |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CRC_LNS_v290 | 7 | 0 | 5 | -155.41666666666666 | [-296.5833333333333, -22.664583333333518] | 0.12939453125 | 0.2587890625 |
| TS_BDY23 | 12 | 0 | 0 | -161.91666666666666 | [-270.6666666666667, -77.16666666666667] | 0.00048828125 | 0.0029296875 |
| HGTS_XLG23 | 7 | 0 | 5 | -22.333333333333332 | [-161.41875, 115.33541666666648] | 0.6220703125 | 0.6220703125 |
| SPGA_JL26 | 12 | 0 | 0 | -329.9166666666667 | [-457.8354166666667, -206.66666666666666] | 0.00048828125 | 0.0029296875 |
| CPSAT_Warm15s | 12 | 0 | 0 | -345.25 | [-482.5020833333333, -210.91666666666666] | 0.00048828125 | 0.0029296875 |
| CPSAT_Ref60s | 12 | 0 | 0 | -344.1666666666667 | [-481.5854166666667, -209.58125000000018] | 0.00048828125 | 0.0029296875 |

## Online scheduling and dynamic recovery confirmation

### W3 development panel

The panel contains 60 production runs with physical feedback. Safety failures: 0. The tables show five paired dev seeds per arm.
#### Shift end production outcomes


| Regime | Arm | Mean completions | Within 3 h of arrival | Within 3 h of disassembly | Restricted turnaround from arrival (s) |
| --- | --- | --- | --- | --- | --- |
| R1 | T6_SGM_MEMIR | 50 | 1.0 | 1.0 | 7983.224 |
| R1 | T6_OnlineCRC | 50 | 1.0 | 1.0 | 7983.224 |
| R1 | T6_CoOpt_Recovery | 50 | 1.0 | 1.0 | 7983.224 |
| D1 | T6_SGM_MEMIR | 27.4 | 0.003704 | 0.140664 | 32201.565593 |
| D1 | T6_OnlineCRC | 27.8 | 0.003704 | 0.158427 | 32076.687815 |
| D1 | T6_CoOpt_Recovery | 28 | 0.0 | 0.010669 | 32780.494593 |
| D2 | T6_SGM_MEMIR | 26.8 | 0.003704 | 0.08694 | 32196.414259 |
| D2 | T6_OnlineCRC | 27.2 | 0.003704 | 0.086097 | 32300.208556 |
| D2 | T6_CoOpt_Recovery | 28.6 | 0.003704 | 0.010526 | 32337.014926 |
| S3_HeavyReworkSurge | T6_SGM_MEMIR | 32.4 | 0.011321 | 0.013535 | 22451.690792 |
| S3_HeavyReworkSurge | T6_OnlineCRC | 32 | 0.015094 | 0.018297 | 22637.466792 |
| S3_HeavyReworkSurge | T6_CoOpt_Recovery | 32.2 | 0.015094 | 0.017585 | 23018.463585 |

#### Shift end rework trade-offs


| Regime | Arm | Rework completed / offered | Mean rework completion rate | Non-rework completed / offered | Rework unfinished | Mean rework admission wait (s) |
| --- | --- | --- | --- | --- | --- | --- |
| R1 | T6_SGM_MEMIR | 40 / 40 | 1.0 | 210 / 210 | 0 | 0.0 |
| R1 | T6_OnlineCRC | 40 / 40 | 1.0 | 210 / 210 | 0 | 0.0 |
| R1 | T6_CoOpt_Recovery | 40 / 40 | 1.0 | 210 / 210 | 0 | 0.0 |
| D1 | T6_SGM_MEMIR | 32 / 69 | 0.463552 | 105 / 201 | 37 | 21305.62 |
| D1 | T6_OnlineCRC | 34 / 69 | 0.491437 | 105 / 201 | 35 | 21374.97 |
| D1 | T6_CoOpt_Recovery | 35 / 69 | 0.509619 | 105 / 201 | 34 | 19582.57 |
| D2 | T6_SGM_MEMIR | 60 / 112 | 0.536456 | 74 / 158 | 52 | 17914.03 |
| D2 | T6_OnlineCRC | 60 / 112 | 0.536982 | 76 / 158 | 52 | 18247.52 |
| D2 | T6_CoOpt_Recovery | 64 / 112 | 0.575649 | 79 / 158 | 48 | 19059.59 |
| S3_HeavyReworkSurge | T6_SGM_MEMIR | 81 / 133 | 0.615281 | 81 / 132 | 52 | 9737.87 |
| S3_HeavyReworkSurge | T6_OnlineCRC | 79 / 133 | 0.598614 | 81 / 132 | 54 | 9844.13 |
| S3_HeavyReworkSurge | T6_CoOpt_Recovery | 82 / 133 | 0.62249 | 79 / 132 | 51 | 9465.62 |

#### Post-follow-up production outcomes


| Regime | Arm | Mean completions | Within 3 h of arrival | Within 3 h of disassembly | Restricted turnaround from arrival (s) |
| --- | --- | --- | --- | --- | --- |
| R1 | T6_SGM_MEMIR | 50 | 1.0 | 1.0 | 7983.224 |
| R1 | T6_OnlineCRC | 50 | 1.0 | 1.0 | 7983.224 |
| R1 | T6_CoOpt_Recovery | 50 | 1.0 | 1.0 | 7983.224 |
| D1 | T6_SGM_MEMIR | 27.4 | 0.003704 | 0.140664 | 35748.232259 |
| D1 | T6_OnlineCRC | 27.8 | 0.003704 | 0.158427 | 35570.021148 |
| D1 | T6_CoOpt_Recovery | 28 | 0.0 | 0.010669 | 36247.161259 |
| D2 | T6_SGM_MEMIR | 26.8 | 0.003704 | 0.08694 | 35823.080926 |
| D2 | T6_OnlineCRC | 27.2 | 0.003704 | 0.086097 | 35873.541889 |
| D2 | T6_CoOpt_Recovery | 28.6 | 0.003704 | 0.010526 | 35723.681593 |
| S3_HeavyReworkSurge | T6_SGM_MEMIR | 32.4 | 0.011321 | 0.013535 | 25250.181358 |
| S3_HeavyReworkSurge | T6_OnlineCRC | 32 | 0.015094 | 0.018297 | 25490.296981 |
| S3_HeavyReworkSurge | T6_CoOpt_Recovery | 32.2 | 0.015094 | 0.017585 | 25844.123962 |

#### Post-follow-up rework trade-offs


| Regime | Arm | Rework completed / offered | Mean rework completion rate | Non-rework completed / offered | Rework unfinished | Mean rework admission wait (s) |
| --- | --- | --- | --- | --- | --- | --- |
| R1 | T6_SGM_MEMIR | 40 / 40 | 1.0 | 210 / 210 | 0 | 0.0 |
| R1 | T6_OnlineCRC | 40 / 40 | 1.0 | 210 / 210 | 0 | 0.0 |
| R1 | T6_CoOpt_Recovery | 40 / 40 | 1.0 | 210 / 210 | 0 | 0.0 |
| D1 | T6_SGM_MEMIR | 32 / 69 | 0.463552 | 105 / 201 | 37 | 21305.62 |
| D1 | T6_OnlineCRC | 34 / 69 | 0.491437 | 105 / 201 | 35 | 21770.82 |
| D1 | T6_CoOpt_Recovery | 35 / 69 | 0.509619 | 105 / 201 | 34 | 20738.17 |
| D2 | T6_SGM_MEMIR | 60 / 112 | 0.536456 | 74 / 158 | 52 | 18301.5 |
| D2 | T6_OnlineCRC | 60 / 112 | 0.536982 | 76 / 158 | 52 | 18588.04 |
| D2 | T6_CoOpt_Recovery | 64 / 112 | 0.575649 | 79 / 158 | 48 | 19298.99 |
| S3_HeavyReworkSurge | T6_SGM_MEMIR | 81 / 133 | 0.615281 | 81 / 132 | 52 | 10035.31 |
| S3_HeavyReworkSurge | T6_OnlineCRC | 79 / 133 | 0.598614 | 81 / 132 | 54 | 10277.84 |
| S3_HeavyReworkSurge | T6_CoOpt_Recovery | 82 / 133 | 0.62249 | 79 / 132 | 51 | 9569.95 |

#### W3 development paired comparisons


| Track | Regime | Window | Layout | Arm | Reference layout | Reference arm | Interaction control layout | Endpoint | Pairs | Mean paired delta | Wilcoxon p | Global Holm p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| track1 | R1 | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 5 | 0 | 1.0 | 1.0 |
| track1 | R1 | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 5 | 0 | 1.0 | 1.0 |
| track1 | R1 | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 5 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 5 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 5 | 0 | 1.0 | 1.0 |
| track1 | R1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 5 | 0 | 1.0 | 1.0 |
| track1 | R1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 5 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 5 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wagon_completions | 5 | 0 | 1.0 | 1.0 |
| track1 | R1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wagon_completions | 5 | 0 | 1.0 | 1.0 |
| track1 | R1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wheelset_rework_completion_rate | 5 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wheelset_rework_completion_rate | 5 | 0.0 | 1.0 | 1.0 |
| track1 | D1 | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 5 | 0.4 | 0.75 | 1.0 |
| track1 | D1 | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 5 | 0.4 | 0.75 | 1.0 |
| track1 | D1 | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 5 | 0.027884615379999998 | 0.5 | 1.0 |
| track1 | D1 | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 5 | 0.027884615379999998 | 0.5 | 1.0 |
| track1 | D1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 5 | 0.6 | 1.0 | 1.0 |
| track1 | D1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 5 | 0.6 | 1.0 | 1.0 |
| track1 | D1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 5 | 0.04606643356 | 0.25 | 1.0 |
| track1 | D1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 5 | 0.04606643356 | 0.25 | 1.0 |
| track1 | D1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wagon_completions | 5 | 0.2 | 1.0 | 1.0 |
| track1 | D1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wagon_completions | 5 | 0.2 | 1.0 | 1.0 |
| track1 | D1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wheelset_rework_completion_rate | 5 | 0.01818181818 | 1.0 | 1.0 |
| track1 | D1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wheelset_rework_completion_rate | 5 | 0.01818181818 | 1.0 | 1.0 |
| track1 | D2 | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 5 | 0.4 | 0.75 | 1.0 |
| track1 | D2 | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 5 | 0.4 | 0.75 | 1.0 |
| track1 | D2 | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 5 | 0.0005263157800000001 | 1.0 | 1.0 |
| track1 | D2 | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 5 | 0.0005263157800000001 | 1.0 | 1.0 |
| track1 | D2 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 5 | 1.8 | 0.125 | 1.0 |
| track1 | D2 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 5 | 1.8 | 0.125 | 1.0 |
| track1 | D2 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 5 | 0.039192982460000005 | 0.125 | 1.0 |
| track1 | D2 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 5 | 0.039192982460000005 | 0.125 | 1.0 |
| track1 | D2 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wagon_completions | 5 | 1.4 | 0.125 | 1.0 |
| track1 | D2 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wagon_completions | 5 | 1.4 | 0.125 | 1.0 |
| track1 | D2 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wheelset_rework_completion_rate | 5 | 0.03866666666 | 0.5 | 1.0 |
| track1 | D2 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wheelset_rework_completion_rate | 5 | 0.03866666666 | 0.5 | 1.0 |
| track1 | S3_HeavyReworkSurge | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 5 | -0.4 | 1.0 | 1.0 |
| track1 | S3_HeavyReworkSurge | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 5 | -0.4 | 1.0 | 1.0 |
| track1 | S3_HeavyReworkSurge | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 5 | -0.016666666660000003 | 1.0 | 1.0 |
| track1 | S3_HeavyReworkSurge | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 5 | -0.016666666660000003 | 1.0 | 1.0 |
| track1 | S3_HeavyReworkSurge | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 5 | -0.2 | 1.0 | 1.0 |
| track1 | S3_HeavyReworkSurge | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 5 | -0.2 | 1.0 | 1.0 |
| track1 | S3_HeavyReworkSurge | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 5 | 0.00720918866 | 0.75 | 1.0 |
| track1 | S3_HeavyReworkSurge | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 5 | 0.00720918866 | 0.75 | 1.0 |
| track1 | S3_HeavyReworkSurge | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wagon_completions | 5 | 0.2 | 1.0 | 1.0 |
| track1 | S3_HeavyReworkSurge | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wagon_completions | 5 | 0.2 | 1.0 | 1.0 |
| track1 | S3_HeavyReworkSurge | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wheelset_rework_completion_rate | 5 | 0.023875855340000002 | 0.25 | 1.0 |
| track1 | S3_HeavyReworkSurge | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wheelset_rework_completion_rate | 5 | 0.023875855340000002 | 0.25 | 1.0 |
| track2a | R1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 5 | 0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 5 | 0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 5 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 5 | 0.0 | 1.0 | 1.0 |

The completed panel contains 680 runs. The full-run safety gate returned `True`.

Frozen protocol SHA-256 `60477d76e115933545097d03cbc8fa79c40565725ccd96ac28f26244ebc55c12`.

Safety counters include the common follow-up window where applicable.

| Suite | Runs | Check | Applicable runs | Violations |
| --- | --- | --- | --- | --- |
| production | 560 | bom_custody | 560 | 0 |
| production | 560 | cbf_unapplied_interventions | 560 | 0 |
| production | 560 | cbf_violations | 560 | 0 |
| production | 560 | collisions | 560 | 0 |
| production | 560 | conservation | 560 | 0 |
| production | 560 | deadlocks | 560 | 0 |
| production | 560 | event_time_balance | 560 | 0 |
| production | 560 | g3_verifier_rejections | 560 | 0 |
| production | 560 | hard_tier_preempt_violations | 560 | 0 |
| production | 560 | headway_violations | 560 | 0 |
| production | 560 | infeasible_blocks | 560 | 0 |
| production | 560 | livelocks | 560 | 0 |
| production | 560 | native_cbf_evaluated | 560 | 0 |
| production | 560 | safety_refresh | 560 | 0 |
| production | 560 | stale_epoch_rejections | 560 | 0 |
| production | 560 | stranded_tours | 560 | 0 |
| saturated | 120 | bom_custody | 0 | 0 |
| saturated | 120 | cbf_unapplied_interventions | 0 | 0 |
| saturated | 120 | cbf_violations | 0 | 0 |
| saturated | 120 | collisions | 120 | 0 |
| saturated | 120 | conservation | 120 | 0 |
| saturated | 120 | deadlocks | 120 | 0 |
| saturated | 120 | event_time_balance | 120 | 0 |
| saturated | 120 | g3_verifier_rejections | 120 | 0 |
| saturated | 120 | hard_tier_preempt_violations | 120 | 0 |
| saturated | 120 | headway_violations | 120 | 0 |
| saturated | 120 | infeasible_blocks | 120 | 0 |
| saturated | 120 | livelocks | 120 | 0 |
| saturated | 120 | native_cbf_evaluated | 0 | 0 |
| saturated | 120 | safety_refresh | 120 | 0 |
| saturated | 120 | stale_epoch_rejections | 120 | 0 |
| saturated | 120 | stranded_tours | 120 | 0 |


| Shock regime | Primary superiority gate |
| --- | --- |
| D1 | False |
| D2 | False |
| S3_HeavyReworkSurge | False |

### Track 1 blind production

#### Shift end production outcomes


| Layout | Regime | Arm | Mean completions | Within 3 h of arrival | Within 3 h of disassembly | Restricted turnaround from arrival (s) |
| --- | --- | --- | --- | --- | --- | --- |
| L0_frozen | R1 | T6_SGM_MEMIR | 50 | 1.0 | 1.0 | 8154.336 |
| L0_frozen | R1 | T6_OnlineCRC | 50 | 1.0 | 1.0 | 8154.336 |
| L0_frozen | R1 | T6_CoOpt_Recovery | 50 | 1.0 | 1.0 | 8154.336 |
| L0_frozen | D1 | T6_SGM_MEMIR | 28.2 | 0.001852 | 0.163388 | 32226.910574 |
| L0_frozen | D1 | T6_OnlineCRC | 28.25 | 0.001852 | 0.170196 | 32166.048704 |
| L0_frozen | D1 | T6_CoOpt_Recovery | 28.55 | 0.0 | 0.006618 | 32709.046537 |
| L0_frozen | D2 | T6_SGM_MEMIR | 28.05 | 0.012963 | 0.134652 | 31759.745759 |
| L0_frozen | D2 | T6_OnlineCRC | 28.2 | 0.012963 | 0.145586 | 31669.686046 |
| L0_frozen | D2 | T6_CoOpt_Recovery | 27.1 | 0.001852 | 0.016341 | 32717.961463 |
| L0_frozen | S3_HeavyReworkSurge | T6_SGM_MEMIR | 32.15 | 0.027358 | 0.032177 | 22376.704321 |
| L0_frozen | S3_HeavyReworkSurge | T6_OnlineCRC | 32.15 | 0.025472 | 0.030141 | 22412.88283 |
| L0_frozen | S3_HeavyReworkSurge | T6_CoOpt_Recovery | 31.65 | 0.025472 | 0.030013 | 22763.514642 |

#### Shift end rework trade-offs


| Layout | Regime | Arm | Rework completed / offered | Mean rework completion rate | Non-rework completed / offered | Rework unfinished | Mean rework admission wait (s) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| L0_frozen | R1 | T6_SGM_MEMIR | 126 / 126 | 1.0 | 874 / 874 | 0 | 0.0 |
| L0_frozen | R1 | T6_OnlineCRC | 126 / 126 | 1.0 | 874 / 874 | 0 | 0.0 |
| L0_frozen | R1 | T6_CoOpt_Recovery | 126 / 126 | 1.0 | 874 / 874 | 0 | 0.0 |
| L0_frozen | D1 | T6_SGM_MEMIR | 128 / 259 | 0.489305 | 436 / 821 | 131 | 20133.59 |
| L0_frozen | D1 | T6_OnlineCRC | 126 / 259 | 0.483971 | 439 / 821 | 133 | 19941.08 |
| L0_frozen | D1 | T6_CoOpt_Recovery | 131 / 259 | 0.502951 | 440 / 821 | 128 | 18606.33 |
| L0_frozen | D2 | T6_SGM_MEMIR | 230 / 456 | 0.508389 | 331 / 624 | 226 | 18954.64 |
| L0_frozen | D2 | T6_OnlineCRC | 229 / 456 | 0.505616 | 335 / 624 | 227 | 18639.54 |
| L0_frozen | D2 | T6_CoOpt_Recovery | 223 / 456 | 0.491848 | 319 / 624 | 233 | 19243.77 |
| L0_frozen | S3_HeavyReworkSurge | T6_SGM_MEMIR | 313 / 545 | 0.576704 | 330 / 515 | 232 | 9829.05 |
| L0_frozen | S3_HeavyReworkSurge | T6_OnlineCRC | 312 / 545 | 0.573947 | 331 / 515 | 233 | 9762.74 |
| L0_frozen | S3_HeavyReworkSurge | T6_CoOpt_Recovery | 307 / 545 | 0.564907 | 326 / 515 | 238 | 9407.46 |

#### Post-follow-up production outcomes


| Layout | Regime | Arm | Mean completions | Within 3 h of arrival | Within 3 h of disassembly | Restricted turnaround from arrival (s) |
| --- | --- | --- | --- | --- | --- | --- |
| L0_frozen | R1 | T6_SGM_MEMIR | 50 | 1.0 | 1.0 | 8154.336 |
| L0_frozen | R1 | T6_OnlineCRC | 50 | 1.0 | 1.0 | 8154.336 |
| L0_frozen | R1 | T6_CoOpt_Recovery | 50 | 1.0 | 1.0 | 8154.336 |
| L0_frozen | D1 | T6_SGM_MEMIR | 28.2 | 0.001852 | 0.163388 | 35666.910574 |
| L0_frozen | D1 | T6_OnlineCRC | 28.25 | 0.001852 | 0.170196 | 35599.382037 |
| L0_frozen | D1 | T6_CoOpt_Recovery | 28.55 | 0.0 | 0.006618 | 36102.37987 |
| L0_frozen | D2 | T6_SGM_MEMIR | 28.05 | 0.012963 | 0.134652 | 35219.745759 |
| L0_frozen | D2 | T6_OnlineCRC | 28.2 | 0.012963 | 0.145586 | 35109.686046 |
| L0_frozen | D2 | T6_CoOpt_Recovery | 27.1 | 0.001852 | 0.016341 | 36304.62813 |
| L0_frozen | S3_HeavyReworkSurge | T6_SGM_MEMIR | 32.15 | 0.027358 | 0.032177 | 25209.157151 |
| L0_frozen | S3_HeavyReworkSurge | T6_OnlineCRC | 32.15 | 0.025472 | 0.030141 | 25245.33566 |
| L0_frozen | S3_HeavyReworkSurge | T6_CoOpt_Recovery | 31.65 | 0.025472 | 0.030013 | 25663.892 |

#### Post-follow-up rework trade-offs


| Layout | Regime | Arm | Rework completed / offered | Mean rework completion rate | Non-rework completed / offered | Rework unfinished | Mean rework admission wait (s) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| L0_frozen | R1 | T6_SGM_MEMIR | 126 / 126 | 1.0 | 874 / 874 | 0 | 0.0 |
| L0_frozen | R1 | T6_OnlineCRC | 126 / 126 | 1.0 | 874 / 874 | 0 | 0.0 |
| L0_frozen | R1 | T6_CoOpt_Recovery | 126 / 126 | 1.0 | 874 / 874 | 0 | 0.0 |
| L0_frozen | D1 | T6_SGM_MEMIR | 128 / 259 | 0.489305 | 436 / 821 | 131 | 20133.59 |
| L0_frozen | D1 | T6_OnlineCRC | 126 / 259 | 0.483971 | 439 / 821 | 133 | 20454.1 |
| L0_frozen | D1 | T6_CoOpt_Recovery | 131 / 259 | 0.502951 | 440 / 821 | 128 | 18829.19 |
| L0_frozen | D2 | T6_SGM_MEMIR | 230 / 456 | 0.508389 | 331 / 624 | 226 | 19094.79 |
| L0_frozen | D2 | T6_OnlineCRC | 229 / 456 | 0.505616 | 335 / 624 | 227 | 19090.71 |
| L0_frozen | D2 | T6_CoOpt_Recovery | 223 / 456 | 0.491848 | 319 / 624 | 233 | 19648.0 |
| L0_frozen | S3_HeavyReworkSurge | T6_SGM_MEMIR | 313 / 545 | 0.576704 | 330 / 515 | 232 | 10182.52 |
| L0_frozen | S3_HeavyReworkSurge | T6_OnlineCRC | 312 / 545 | 0.573947 | 331 / 515 | 233 | 10085.2 |
| L0_frozen | S3_HeavyReworkSurge | T6_CoOpt_Recovery | 307 / 545 | 0.564907 | 326 / 515 | 238 | 9407.46 |

### Track 2A blind production

#### Shift end production outcomes


| Layout | Regime | Arm | Mean completions | Within 3 h of arrival | Within 3 h of disassembly | Restricted turnaround from arrival (s) |
| --- | --- | --- | --- | --- | --- | --- |
| L0_frozen | R1 | T0_contiguous | 50 | 1.0 | 1.0 | 8289.799 |
| L0_frozen | R1 | T6_SGM_MEMIR | 50 | 1.0 | 1.0 | 8154.336 |
| L0_frozen | R1 | T6_CoOpt_Recovery | 50 | 1.0 | 1.0 | 8154.336 |
| L3_twin_arterial | R1 | T0_contiguous | 50 | 1.0 | 1.0 | 6588.077 |
| L3_twin_arterial | R1 | T6_SGM_MEMIR | 50 | 1.0 | 1.0 | 6532.954 |
| L3_twin_arterial | R1 | T6_CoOpt_Recovery | 50 | 1.0 | 1.0 | 6532.954 |
| L0_frozen | R3_Cal | T0_contiguous | 30.55 | 0.101316 | 0.231634 | 16992.555263 |
| L0_frozen | R3_Cal | T6_SGM_MEMIR | 31.35 | 0.118421 | 0.269737 | 16454.690789 |
| L0_frozen | R3_Cal | T6_CoOpt_Recovery | 33 | 0.063158 | 0.065789 | 17049.072368 |
| L3_twin_arterial | R3_Cal | T0_contiguous | 38 | 1.0 | 1.0 | 7564.642105 |
| L3_twin_arterial | R3_Cal | T6_SGM_MEMIR | 38 | 1.0 | 1.0 | 7523.084211 |
| L3_twin_arterial | R3_Cal | T6_CoOpt_Recovery | 38 | 1.0 | 1.0 | 7520.411842 |
| L0_frozen | R5_Cal | T0_contiguous | 27.95 | 0.041667 | 0.044444 | 19949.645333 |
| L0_frozen | R5_Cal | T6_SGM_MEMIR | 29.4 | 0.048611 | 0.054167 | 19294.524389 |
| L0_frozen | R5_Cal | T6_CoOpt_Recovery | 28.4 | 0.048611 | 0.054167 | 19625.593583 |
| L3_twin_arterial | R5_Cal | T0_contiguous | 36 | 0.913889 | 0.938889 | 8144.224222 |
| L3_twin_arterial | R5_Cal | T6_SGM_MEMIR | 36 | 0.9125 | 0.947222 | 8161.594847 |
| L3_twin_arterial | R5_Cal | T6_CoOpt_Recovery | 36 | 0.915278 | 0.948611 | 8167.384 |

#### Shift end rework trade-offs


| Layout | Regime | Arm | Rework completed / offered | Mean rework completion rate | Non-rework completed / offered | Rework unfinished | Mean rework admission wait (s) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| L0_frozen | R1 | T0_contiguous | 126 / 126 | 1.0 | 874 / 874 | 0 | 0.0 |
| L0_frozen | R1 | T6_SGM_MEMIR | 126 / 126 | 1.0 | 874 / 874 | 0 | 0.0 |
| L0_frozen | R1 | T6_CoOpt_Recovery | 126 / 126 | 1.0 | 874 / 874 | 0 | 0.0 |
| L3_twin_arterial | R1 | T0_contiguous | 126 / 126 | 1.0 | 874 / 874 | 0 | 0.0 |
| L3_twin_arterial | R1 | T6_SGM_MEMIR | 126 / 126 | 1.0 | 874 / 874 | 0 | 0.0 |
| L3_twin_arterial | R1 | T6_CoOpt_Recovery | 126 / 126 | 1.0 | 874 / 874 | 0 | 0.0 |
| L0_frozen | R3_Cal | T0_contiguous | 82 / 96 | 0.860455 | 529 / 664 | 14 | 5804.85 |
| L0_frozen | R3_Cal | T6_SGM_MEMIR | 85 / 96 | 0.888788 | 542 / 664 | 11 | 5308.95 |
| L0_frozen | R3_Cal | T6_CoOpt_Recovery | 88 / 96 | 0.915038 | 572 / 664 | 8 | 3279.81 |
| L3_twin_arterial | R3_Cal | T0_contiguous | 96 / 96 | 1.0 | 664 / 664 | 0 | 0.0 |
| L3_twin_arterial | R3_Cal | T6_SGM_MEMIR | 96 / 96 | 1.0 | 664 / 664 | 0 | 0.0 |
| L3_twin_arterial | R3_Cal | T6_CoOpt_Recovery | 96 / 96 | 1.0 | 664 / 664 | 0 | 0.0 |
| L0_frozen | R5_Cal | T0_contiguous | 130 / 175 | 0.735781 | 429 / 545 | 45 | 3444.94 |
| L0_frozen | R5_Cal | T6_SGM_MEMIR | 138 / 175 | 0.783164 | 450 / 545 | 37 | 2876.79 |
| L0_frozen | R5_Cal | T6_CoOpt_Recovery | 132 / 175 | 0.751198 | 436 / 545 | 43 | 2677.47 |
| L3_twin_arterial | R5_Cal | T0_contiguous | 175 / 175 | 1.0 | 545 / 545 | 0 | 0.0 |
| L3_twin_arterial | R5_Cal | T6_SGM_MEMIR | 175 / 175 | 1.0 | 545 / 545 | 0 | 0.0 |
| L3_twin_arterial | R5_Cal | T6_CoOpt_Recovery | 175 / 175 | 1.0 | 545 / 545 | 0 | 0.0 |

#### Post-follow-up production outcomes


| Layout | Regime | Arm | Mean completions | Within 3 h of arrival | Within 3 h of disassembly | Restricted turnaround from arrival (s) |
| --- | --- | --- | --- | --- | --- | --- |
| L0_frozen | R1 | T0_contiguous | 50 | 1.0 | 1.0 | 8289.799 |
| L0_frozen | R1 | T6_SGM_MEMIR | 50 | 1.0 | 1.0 | 8154.336 |
| L0_frozen | R1 | T6_CoOpt_Recovery | 50 | 1.0 | 1.0 | 8154.336 |
| L3_twin_arterial | R1 | T0_contiguous | 50 | 1.0 | 1.0 | 6588.077 |
| L3_twin_arterial | R1 | T6_SGM_MEMIR | 50 | 1.0 | 1.0 | 6532.954 |
| L3_twin_arterial | R1 | T6_CoOpt_Recovery | 50 | 1.0 | 1.0 | 6532.954 |
| L0_frozen | R3_Cal | T0_contiguous | 30.55 | 0.101316 | 0.231634 | 18404.134211 |
| L0_frozen | R3_Cal | T6_SGM_MEMIR | 31.35 | 0.118421 | 0.269737 | 17714.690789 |
| L0_frozen | R3_Cal | T6_CoOpt_Recovery | 33 | 0.063158 | 0.065789 | 17996.440789 |
| L3_twin_arterial | R3_Cal | T0_contiguous | 38 | 1.0 | 1.0 | 7564.642105 |
| L3_twin_arterial | R3_Cal | T6_SGM_MEMIR | 38 | 1.0 | 1.0 | 7523.084211 |
| L3_twin_arterial | R3_Cal | T6_CoOpt_Recovery | 38 | 1.0 | 1.0 | 7520.411842 |
| L0_frozen | R5_Cal | T0_contiguous | 27.95 | 0.041667 | 0.044444 | 21559.645333 |
| L0_frozen | R5_Cal | T6_SGM_MEMIR | 29.4 | 0.048611 | 0.054167 | 20614.524389 |
| L0_frozen | R5_Cal | T6_CoOpt_Recovery | 28.4 | 0.048611 | 0.054167 | 21145.593583 |
| L3_twin_arterial | R5_Cal | T0_contiguous | 36 | 0.913889 | 0.938889 | 8144.224222 |
| L3_twin_arterial | R5_Cal | T6_SGM_MEMIR | 36 | 0.9125 | 0.947222 | 8161.594847 |
| L3_twin_arterial | R5_Cal | T6_CoOpt_Recovery | 36 | 0.915278 | 0.948611 | 8167.384 |

#### Post-follow-up rework trade-offs


| Layout | Regime | Arm | Rework completed / offered | Mean rework completion rate | Non-rework completed / offered | Rework unfinished | Mean rework admission wait (s) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| L0_frozen | R1 | T0_contiguous | 126 / 126 | 1.0 | 874 / 874 | 0 | 0.0 |
| L0_frozen | R1 | T6_SGM_MEMIR | 126 / 126 | 1.0 | 874 / 874 | 0 | 0.0 |
| L0_frozen | R1 | T6_CoOpt_Recovery | 126 / 126 | 1.0 | 874 / 874 | 0 | 0.0 |
| L3_twin_arterial | R1 | T0_contiguous | 126 / 126 | 1.0 | 874 / 874 | 0 | 0.0 |
| L3_twin_arterial | R1 | T6_SGM_MEMIR | 126 / 126 | 1.0 | 874 / 874 | 0 | 0.0 |
| L3_twin_arterial | R1 | T6_CoOpt_Recovery | 126 / 126 | 1.0 | 874 / 874 | 0 | 0.0 |
| L0_frozen | R3_Cal | T0_contiguous | 82 / 96 | 0.860455 | 529 / 664 | 14 | 5804.85 |
| L0_frozen | R3_Cal | T6_SGM_MEMIR | 85 / 96 | 0.888788 | 542 / 664 | 11 | 5308.95 |
| L0_frozen | R3_Cal | T6_CoOpt_Recovery | 88 / 96 | 0.915038 | 572 / 664 | 8 | 3279.81 |
| L3_twin_arterial | R3_Cal | T0_contiguous | 96 / 96 | 1.0 | 664 / 664 | 0 | 0.0 |
| L3_twin_arterial | R3_Cal | T6_SGM_MEMIR | 96 / 96 | 1.0 | 664 / 664 | 0 | 0.0 |
| L3_twin_arterial | R3_Cal | T6_CoOpt_Recovery | 96 / 96 | 1.0 | 664 / 664 | 0 | 0.0 |
| L0_frozen | R5_Cal | T0_contiguous | 130 / 175 | 0.735781 | 429 / 545 | 45 | 3444.94 |
| L0_frozen | R5_Cal | T6_SGM_MEMIR | 138 / 175 | 0.783164 | 450 / 545 | 37 | 2876.79 |
| L0_frozen | R5_Cal | T6_CoOpt_Recovery | 132 / 175 | 0.751198 | 436 / 545 | 43 | 2677.47 |
| L3_twin_arterial | R5_Cal | T0_contiguous | 175 / 175 | 1.0 | 545 / 545 | 0 | 0.0 |
| L3_twin_arterial | R5_Cal | T6_SGM_MEMIR | 175 / 175 | 1.0 | 545 / 545 | 0 | 0.0 |
| L3_twin_arterial | R5_Cal | T6_CoOpt_Recovery | 175 / 175 | 1.0 | 545 / 545 | 0 | 0.0 |

### Track 2B saturated blind cell means


| Layout | Planner | Runs | jobs_per_hour | reservation_wait_share |
| --- | --- | --- | --- | --- |
| L0_frozen | T0_contiguous | 20 | 19.275 | 0.973104 |
| L0_frozen | T3_ea_cpsipp | 20 | 19.525 | 0.972921 |
| L0_frozen | T6_sgm_memir | 20 | 19.525 | 0.972921 |
| L3_twin_arterial | T0_contiguous | 20 | 139.6 | 0.796986 |
| L3_twin_arterial | T3_ea_cpsipp | 20 | 161.525 | 0.751854 |
| L3_twin_arterial | T6_sgm_memir | 20 | 155.65 | 0.770898 |

### W3 blind paired comparisons

Track 2B interaction rows subtract the arm-versus-reference effect in the control layout.

| Track | Regime | Window | Layout | Arm | Reference layout | Reference arm | Interaction control layout | Endpoint | Pairs | Mean paired delta | Wilcoxon p | Global Holm p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| track1 | R1 | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track1 | R1 | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track1 | R1 | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track1 | R1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track1 | R1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track1 | R1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track1 | R1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | restricted_turnaround_from_arrival_s | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | restricted_turnaround_from_arrival_s | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track1 | R1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track1 | D1 | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | 0.05 | 0.990234375 | 1.0 |
| track1 | D1 | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | 0.05 | 0.990234375 | 1.0 |
| track1 | D1 | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | -60.861870370375 | 0.8123550415039062 | 1.0 |
| track1 | D1 | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | -67.52853703702999 | 0.7011814117431641 | 1.0 |
| track1 | D1 | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track1 | D1 | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track1 | D1 | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.006808356345000001 | 0.70855712890625 | 1.0 |
| track1 | D1 | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.006808356345000001 | 0.70855712890625 | 1.0 |
| track1 | D1 | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | -0.005334249080000001 | 0.875 | 1.0 |
| track1 | D1 | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | -0.005334249080000001 | 0.875 | 1.0 |
| track1 | D1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | 0.35 | 0.212646484375 | 1.0 |
| track1 | D1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | 0.35 | 0.212646484375 | 1.0 |
| track1 | D1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | 482.135962962975 | 0.0010166168212890625 | 0.243988037109375 |
| track1 | D1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | 435.469296296305 | 0.01531219482421875 | 1.0 |
| track1 | D1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | -0.0018518518500000001 | 0.5 | 1.0 |
| track1 | D1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | -0.0018518518500000001 | 0.5 | 1.0 |
| track1 | D1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | -0.156769728935 | 1.9073486328125e-06 | 0.00066375732421875 |
| track1 | D1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | -0.156769728935 | 1.9073486328125e-06 | 0.00066375732421875 |
| track1 | D1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | 0.01364572927 | 0.3125 | 1.0 |
| track1 | D1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | 0.01364572927 | 0.3125 | 1.0 |
| track1 | D1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wagon_completions | 20 | 0.3 | 0.44244384765625 | 1.0 |
| track1 | D1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wagon_completions | 20 | 0.3 | 0.44244384765625 | 1.0 |
| track1 | D1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | restricted_turnaround_from_arrival_s | 20 | 542.99783333333 | 0.000133514404296875 | 0.033111572265625 |
| track1 | D1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | restricted_turnaround_from_arrival_s | 20 | 502.997833333335 | 0.00365447998046875 | 0.8734207153320312 |
| track1 | D1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | within_3h_from_arrival_ratio | 20 | -0.0018518518500000001 | 0.5 | 1.0 |
| track1 | D1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | within_3h_from_arrival_ratio | 20 | -0.0018518518500000001 | 0.5 | 1.0 |
| track1 | D1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | within_3h_from_disassembly_ratio | 20 | -0.16357808528 | 1.9073486328125e-06 | 0.00066375732421875 |
| track1 | D1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | within_3h_from_disassembly_ratio | 20 | -0.16357808528 | 1.9073486328125e-06 | 0.00066375732421875 |
| track1 | D1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wheelset_rework_completion_rate | 20 | 0.01897997835 | 0.125 | 1.0 |
| track1 | D1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wheelset_rework_completion_rate | 20 | 0.01897997835 | 0.125 | 1.0 |
| track1 | D2 | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | 0.15 | 0.6806640625 | 1.0 |
| track1 | D2 | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | 0.15 | 0.6806640625 | 1.0 |
| track1 | D2 | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | -90.059712962955 | 0.1323699951171875 | 1.0 |
| track1 | D2 | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | -110.059712962965 | 0.2068939208984375 | 1.0 |
| track1 | D2 | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track1 | D2 | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track1 | D2 | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.01093407354 | 0.4585723876953125 | 1.0 |
| track1 | D2 | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.01093407354 | 0.4585723876953125 | 1.0 |
| track1 | D2 | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | -0.002772727275 | 0.375 | 1.0 |
| track1 | D2 | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | -0.002772727275 | 0.375 | 1.0 |
| track1 | D2 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | -0.95 | 0.0206298828125 | 1.0 |
| track1 | D2 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | -0.95 | 0.0206298828125 | 1.0 |
| track1 | D2 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | 958.215703703695 | 3.814697265625e-06 | 0.001033782958984375 |
| track1 | D2 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | 1084.882370370365 | 9.5367431640625e-06 | 0.00247955322265625 |
| track1 | D2 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | -0.011111111105 | 0.03125 | 1.0 |
| track1 | D2 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | -0.011111111105 | 0.03125 | 1.0 |
| track1 | D2 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | -0.11831128204000001 | 1.9073486328125e-06 | 0.00066375732421875 |
| track1 | D2 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | -0.11831128204000001 | 1.9073486328125e-06 | 0.00066375732421875 |
| track1 | D2 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | -0.01654067229 | 0.06689453125 | 1.0 |
| track1 | D2 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | -0.01654067229 | 0.06689453125 | 1.0 |
| track1 | D2 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wagon_completions | 20 | -1.1 | 0.010101318359375 | 1.0 |
| track1 | D2 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wagon_completions | 20 | -1.1 | 0.010101318359375 | 1.0 |
| track1 | D2 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | restricted_turnaround_from_arrival_s | 20 | 1048.27541666666 | 3.814697265625e-06 | 0.001033782958984375 |
| track1 | D2 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | restricted_turnaround_from_arrival_s | 20 | 1194.942083333325 | 1.33514404296875e-05 | 0.003444671630859375 |
| track1 | D2 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | within_3h_from_arrival_ratio | 20 | -0.011111111105 | 0.03125 | 1.0 |
| track1 | D2 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | within_3h_from_arrival_ratio | 20 | -0.011111111105 | 0.03125 | 1.0 |
| track1 | D2 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | within_3h_from_disassembly_ratio | 20 | -0.129245355595 | 1.9073486328125e-06 | 0.00066375732421875 |
| track1 | D2 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | within_3h_from_disassembly_ratio | 20 | -0.129245355595 | 1.9073486328125e-06 | 0.00066375732421875 |
| track1 | D2 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wheelset_rework_completion_rate | 20 | -0.01376794501 | 0.14697265625 | 1.0 |
| track1 | D2 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wheelset_rework_completion_rate | 20 | -0.01376794501 | 0.14697265625 | 1.0 |
| track1 | S3_HeavyReworkSurge | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track1 | S3_HeavyReworkSurge | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track1 | S3_HeavyReworkSurge | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | 36.178509433945 | 0.7561664581298828 | 1.0 |
| track1 | S3_HeavyReworkSurge | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | 36.178509433945 | 0.8694877624511719 | 1.0 |
| track1 | S3_HeavyReworkSurge | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | -0.0018867924500000001 | 0.5 | 1.0 |
| track1 | S3_HeavyReworkSurge | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | -0.0018867924500000001 | 0.5 | 1.0 |
| track1 | S3_HeavyReworkSurge | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | -0.00203639725 | 0.5313720703125 | 1.0 |
| track1 | S3_HeavyReworkSurge | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | -0.00203639725 | 0.5313720703125 | 1.0 |
| track1 | S3_HeavyReworkSurge | shift_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | -0.0027571770549999998 | 0.4375 | 1.0 |
| track1 | S3_HeavyReworkSurge | followup_end | L0_frozen | T6_OnlineCRC | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | -0.0027571770549999998 | 0.4375 | 1.0 |
| track1 | S3_HeavyReworkSurge | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | -0.5 | 0.04736328125 | 1.0 |
| track1 | S3_HeavyReworkSurge | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | -0.5 | 0.04736328125 | 1.0 |
| track1 | S3_HeavyReworkSurge | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | 386.810320754705 | 0.000209808349609375 | 0.05161285400390625 |
| track1 | S3_HeavyReworkSurge | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | 454.73484905659 | 0.0005855560302734375 | 0.14111900329589844 |
| track1 | S3_HeavyReworkSurge | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | -0.0018867924500000001 | 0.5 | 1.0 |
| track1 | S3_HeavyReworkSurge | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | -0.0018867924500000001 | 0.5 | 1.0 |
| track1 | S3_HeavyReworkSurge | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | -0.002164192015 | 0.0986328125 | 1.0 |
| track1 | S3_HeavyReworkSurge | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | -0.002164192015 | 0.0986328125 | 1.0 |
| track1 | S3_HeavyReworkSurge | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | -0.011797569455 | 0.2763671875 | 1.0 |
| track1 | S3_HeavyReworkSurge | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | -0.011797569455 | 0.2763671875 | 1.0 |
| track1 | S3_HeavyReworkSurge | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wagon_completions | 20 | -0.5 | 0.043701171875 | 1.0 |
| track1 | S3_HeavyReworkSurge | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wagon_completions | 20 | -0.5 | 0.043701171875 | 1.0 |
| track1 | S3_HeavyReworkSurge | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | restricted_turnaround_from_arrival_s | 20 | 350.631811320765 | 5.7220458984375e-06 | 0.0015277862548828125 |
| track1 | S3_HeavyReworkSurge | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | restricted_turnaround_from_arrival_s | 20 | 418.556339622655 | 1.33514404296875e-05 | 0.003444671630859375 |
| track1 | S3_HeavyReworkSurge | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track1 | S3_HeavyReworkSurge | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track1 | S3_HeavyReworkSurge | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | within_3h_from_disassembly_ratio | 20 | -0.00012779475999999998 | 0.552001953125 | 1.0 |
| track1 | S3_HeavyReworkSurge | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | within_3h_from_disassembly_ratio | 20 | -0.00012779475999999998 | 0.552001953125 | 1.0 |
| track1 | S3_HeavyReworkSurge | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wheelset_rework_completion_rate | 20 | -0.009040392405 | 0.26953125 | 1.0 |
| track1 | S3_HeavyReworkSurge | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_OnlineCRC |  | wheelset_rework_completion_rate | 20 | -0.009040392405 | 0.26953125 | 1.0 |
| track2a | R1 | shift_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | restricted_turnaround_from_arrival_s | 20 | -1701.722 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R1 | followup_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | restricted_turnaround_from_arrival_s | 20 | -1701.722 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R1 | shift_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | -1621.382 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R1 | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | -1621.382 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R1 | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | restricted_turnaround_from_arrival_s | 20 | -1621.382 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R1 | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | restricted_turnaround_from_arrival_s | 20 | -1621.382 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R1 | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | wagon_completions | 20 | 7.45 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | wagon_completions | 20 | 7.45 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | restricted_turnaround_from_arrival_s | 20 | -9427.91315789474 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | restricted_turnaround_from_arrival_s | 20 | -10839.492105263165 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | within_3h_from_arrival_ratio | 20 | 0.89868421053 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | within_3h_from_arrival_ratio | 20 | 0.89868421053 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | within_3h_from_disassembly_ratio | 20 | 0.76836573416 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | within_3h_from_disassembly_ratio | 20 | 0.76836573416 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | wheelset_rework_completion_rate | 20 | 0.139545454545 | 0.00048828125 | 0.11865234375 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | wheelset_rework_completion_rate | 20 | 0.139545454545 | 0.00048828125 | 0.11865234375 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | 6.65 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | 6.65 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | -8931.606578947365 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | -10191.60657894737 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.88157894737 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.88157894737 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.7302631579100001 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.7302631579100001 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | 0.11121212121 | 0.00390625 | 0.9296875 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | 0.11121212121 | 0.00390625 | 0.9296875 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | wagon_completions | 20 | 5 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | wagon_completions | 20 | 5 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | restricted_turnaround_from_arrival_s | 20 | -9528.6605263158 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | restricted_turnaround_from_arrival_s | 20 | -10476.02894736841 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | within_3h_from_arrival_ratio | 20 | 0.93684210528 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | within_3h_from_arrival_ratio | 20 | 0.93684210528 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | within_3h_from_disassembly_ratio | 20 | 0.93421052633 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | within_3h_from_disassembly_ratio | 20 | 0.93421052633 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | wheelset_rework_completion_rate | 20 | 0.08496212121 | 0.0078125 | 1.0 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | wheelset_rework_completion_rate | 20 | 0.08496212121 | 0.0078125 | 1.0 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | wagon_completions | 20 | 8.05 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | wagon_completions | 20 | 8.05 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | restricted_turnaround_from_arrival_s | 20 | -11805.42111111111 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | restricted_turnaround_from_arrival_s | 20 | -13415.42111111111 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | within_3h_from_arrival_ratio | 20 | 0.872222222215 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | within_3h_from_arrival_ratio | 20 | 0.872222222215 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | within_3h_from_disassembly_ratio | 20 | 0.8944444444499999 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | within_3h_from_disassembly_ratio | 20 | 0.8944444444499999 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | wheelset_rework_completion_rate | 20 | 0.264218975465 | 7.62939453125e-06 | 0.0020294189453125 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | wheelset_rework_completion_rate | 20 | 0.264218975465 | 7.62939453125e-06 | 0.0020294189453125 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | 6.6 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | 6.6 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | -11132.929541666661 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | -12452.929541666661 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.86388888888 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.86388888888 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.8930555555499999 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.8930555555499999 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | 0.21683621933 | 7.62939453125e-06 | 0.0020294189453125 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | 0.21683621933 | 7.62939453125e-06 | 0.0020294189453125 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | wagon_completions | 20 | 7.6 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | wagon_completions | 20 | 7.6 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | restricted_turnaround_from_arrival_s | 20 | -11458.20958333334 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | restricted_turnaround_from_arrival_s | 20 | -12978.20958333334 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | within_3h_from_arrival_ratio | 20 | 0.86666666666 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | within_3h_from_arrival_ratio | 20 | 0.86666666666 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | within_3h_from_disassembly_ratio | 20 | 0.8944444444449999 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | within_3h_from_disassembly_ratio | 20 | 0.8944444444449999 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | wheelset_rework_completion_rate | 20 | 0.248802308795 | 7.62939453125e-06 | 0.0020294189453125 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L0_frozen | T6_CoOpt_Recovery |  | wheelset_rework_completion_rate | 20 | 0.248802308795 | 7.62939453125e-06 | 0.0020294189453125 |
| track2a | R1 | shift_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | restricted_turnaround_from_arrival_s | 20 | -135.463 | 0.01531219482421875 | 1.0 |
| track2a | R1 | followup_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | restricted_turnaround_from_arrival_s | 20 | -135.463 | 0.01531219482421875 | 1.0 |
| track2a | R1 | shift_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | restricted_turnaround_from_arrival_s | 20 | -55.123 | 1.33514404296875e-05 | 0.003444671630859375 |
| track2a | R1 | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | restricted_turnaround_from_arrival_s | 20 | -55.123 | 1.33514404296875e-05 | 0.003444671630859375 |
| track2a | R1 | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R1 | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R3_Cal | shift_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | wagon_completions | 20 | 0.8 | 0.01416015625 | 1.0 |
| track2a | R3_Cal | followup_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | wagon_completions | 20 | 0.8 | 0.01416015625 | 1.0 |
| track2a | R3_Cal | shift_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | restricted_turnaround_from_arrival_s | 20 | -537.8644736842 | 4.76837158203125e-05 | 0.012063980102539062 |
| track2a | R3_Cal | followup_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | restricted_turnaround_from_arrival_s | 20 | -689.44342105263 | 3.62396240234375e-05 | 0.009204864501953125 |
| track2a | R3_Cal | shift_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | within_3h_from_arrival_ratio | 20 | 0.01710526316 | 0.064453125 | 1.0 |
| track2a | R3_Cal | followup_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | within_3h_from_arrival_ratio | 20 | 0.01710526316 | 0.064453125 | 1.0 |
| track2a | R3_Cal | shift_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | within_3h_from_disassembly_ratio | 20 | 0.03810257625 | 0.10044097900390625 | 1.0 |
| track2a | R3_Cal | followup_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | within_3h_from_disassembly_ratio | 20 | 0.03810257625 | 0.10044097900390625 | 1.0 |
| track2a | R3_Cal | shift_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | wheelset_rework_completion_rate | 20 | 0.028333333335000002 | 0.25 | 1.0 |
| track2a | R3_Cal | followup_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | wheelset_rework_completion_rate | 20 | 0.028333333335000002 | 0.25 | 1.0 |
| track2a | R3_Cal | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | 1.65 | 6.103515625e-05 | 0.015380859375 |
| track2a | R3_Cal | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | 1.65 | 6.103515625e-05 | 0.015380859375 |
| track2a | R3_Cal | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | 594.38157894737 | 0.000209808349609375 | 0.05161285400390625 |
| track2a | R3_Cal | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | 281.750000000005 | 0.21616744995117188 | 1.0 |
| track2a | R3_Cal | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | -0.055263157885 | 3.814697265625e-06 | 0.001033782958984375 |
| track2a | R3_Cal | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | -0.055263157885 | 3.814697265625e-06 | 0.001033782958984375 |
| track2a | R3_Cal | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | -0.203947368425 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | -0.203947368425 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2a | R3_Cal | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | 0.026250000000000002 | 0.25 | 1.0 |
| track2a | R3_Cal | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | 0.026250000000000002 | 0.25 | 1.0 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | restricted_turnaround_from_arrival_s | 20 | -41.557894736845 | 0.04844093322753906 | 1.0 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | restricted_turnaround_from_arrival_s | 20 | -41.557894736845 | 0.04844093322753906 | 1.0 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | -2.67236842105 | 0.625 | 1.0 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | -2.67236842105 | 0.625 | 1.0 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R3_Cal | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R3_Cal | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R5_Cal | shift_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | wagon_completions | 20 | 1.45 | 0.0001220703125 | 0.030517578125 |
| track2a | R5_Cal | followup_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | wagon_completions | 20 | 1.45 | 0.0001220703125 | 0.030517578125 |
| track2a | R5_Cal | shift_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | restricted_turnaround_from_arrival_s | 20 | -655.120944444445 | 0.0004825592041015625 | 0.11774444580078125 |
| track2a | R5_Cal | followup_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | restricted_turnaround_from_arrival_s | 20 | -945.120944444445 | 0.0001678466796875 | 0.0414581298828125 |
| track2a | R5_Cal | shift_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | within_3h_from_arrival_ratio | 20 | 0.00694444445 | 0.30712890625 | 1.0 |
| track2a | R5_Cal | followup_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | within_3h_from_arrival_ratio | 20 | 0.00694444445 | 0.30712890625 | 1.0 |
| track2a | R5_Cal | shift_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | within_3h_from_disassembly_ratio | 20 | 0.00972222223 | 0.12890625 | 1.0 |
| track2a | R5_Cal | followup_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | within_3h_from_disassembly_ratio | 20 | 0.00972222223 | 0.12890625 | 1.0 |
| track2a | R5_Cal | shift_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | wheelset_rework_completion_rate | 20 | 0.04738275613 | 0.0703125 | 1.0 |
| track2a | R5_Cal | followup_end | L0_frozen | T6_SGM_MEMIR | L0_frozen | T0_contiguous |  | wheelset_rework_completion_rate | 20 | 0.04738275613 | 0.0703125 | 1.0 |
| track2a | R5_Cal | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | -1 | 0.008544921875 | 1.0 |
| track2a | R5_Cal | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wagon_completions | 20 | -1 | 0.008544921875 | 1.0 |
| track2a | R5_Cal | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | 331.069194444455 | 0.012079238891601562 | 1.0 |
| track2a | R5_Cal | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | 531.069194444455 | 0.009435653686523438 | 1.0 |
| track2a | R5_Cal | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R5_Cal | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R5_Cal | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R5_Cal | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R5_Cal | shift_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | -0.031966089465 | 0.03125 | 1.0 |
| track2a | R5_Cal | followup_end | L0_frozen | T6_CoOpt_Recovery | L0_frozen | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | -0.031966089465 | 0.03125 | 1.0 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | restricted_turnaround_from_arrival_s | 20 | 17.370624999985 | 0.49800872802734375 | 1.0 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | restricted_turnaround_from_arrival_s | 20 | 17.370624999985 | 0.49800872802734375 | 1.0 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | within_3h_from_arrival_ratio | 20 | -0.0013888888850000004 | 1.0 | 1.0 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | within_3h_from_arrival_ratio | 20 | -0.0013888888850000004 | 1.0 | 1.0 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | within_3h_from_disassembly_ratio | 20 | 0.00833333334 | 0.24609375 | 1.0 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | within_3h_from_disassembly_ratio | 20 | 0.00833333334 | 0.24609375 | 1.0 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T6_SGM_MEMIR | L3_twin_arterial | T0_contiguous |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | wagon_completions | 20 | 0 | 1.0 | 1.0 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | 5.7891527777750005 | 0.528167724609375 | 1.0 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | restricted_turnaround_from_arrival_s | 20 | 5.7891527777750005 | 0.528167724609375 | 1.0 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.00277777778 | 0.7265625 | 1.0 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | within_3h_from_arrival_ratio | 20 | 0.00277777778 | 0.7265625 | 1.0 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.00138888889 | 1.0 | 1.0 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | within_3h_from_disassembly_ratio | 20 | 0.00138888889 | 1.0 | 1.0 |
| track2a | R5_Cal | shift_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track2a | R5_Cal | followup_end | L3_twin_arterial | T6_CoOpt_Recovery | L3_twin_arterial | T6_SGM_MEMIR |  | wheelset_rework_completion_rate | 20 | 0.0 | 1.0 | 1.0 |
| track2b | 100_AGV | shift_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | jobs_per_hour | 20 | 120.325 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2b | 100_AGV | shift_end | L3_twin_arterial | T0_contiguous | L0_frozen | T0_contiguous |  | reservation_wait_share | 20 | -0.1761176301 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2b | 100_AGV | shift_end | L3_twin_arterial | T3_ea_cpsipp | L0_frozen | T3_ea_cpsipp |  | jobs_per_hour | 20 | 142.0 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2b | 100_AGV | shift_end | L3_twin_arterial | T3_ea_cpsipp | L0_frozen | T3_ea_cpsipp |  | reservation_wait_share | 20 | -0.22106640968 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2b | 100_AGV | shift_end | L3_twin_arterial | T6_sgm_memir | L0_frozen | T6_sgm_memir |  | jobs_per_hour | 20 | 136.125 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2b | 100_AGV | shift_end | L3_twin_arterial | T6_sgm_memir | L0_frozen | T6_sgm_memir |  | reservation_wait_share | 20 | -0.20202297922 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2b | 100_AGV | shift_end | L0_frozen | T6_sgm_memir | L0_frozen | T0_contiguous |  | jobs_per_hour | 20 | 0.25 | 0.03125 | 1.0 |
| track2b | 100_AGV | shift_end | L0_frozen | T6_sgm_memir | L0_frozen | T0_contiguous |  | reservation_wait_share | 20 | -0.000183240735 | 0.5015869140625 | 1.0 |
| track2b | 100_AGV | shift_end | L0_frozen | T6_sgm_memir | L0_frozen | T3_ea_cpsipp |  | jobs_per_hour | 20 | 0.0 | 1.0 | 1.0 |
| track2b | 100_AGV | shift_end | L0_frozen | T6_sgm_memir | L0_frozen | T3_ea_cpsipp |  | reservation_wait_share | 20 | 0.0 | 1.0 | 1.0 |
| track2b | 100_AGV | shift_end | L3_twin_arterial | T6_sgm_memir | L3_twin_arterial | T0_contiguous |  | jobs_per_hour | 20 | 16.05 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2b | 100_AGV | shift_end | L3_twin_arterial | T6_sgm_memir | L3_twin_arterial | T0_contiguous |  | reservation_wait_share | 20 | -0.02608858986 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2b | 100_AGV | shift_end | L3_twin_arterial | T6_sgm_memir | L3_twin_arterial | T3_ea_cpsipp |  | jobs_per_hour | 20 | -5.875 | 1.1444091796875e-05 | 0.002964019775390625 |
| track2b | 100_AGV | shift_end | L3_twin_arterial | T6_sgm_memir | L3_twin_arterial | T3_ea_cpsipp |  | reservation_wait_share | 20 | 0.019043430465 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2b | 100_AGV | shift_end | L3_twin_arterial | T6_sgm_memir | L3_twin_arterial | T0_contiguous | L0_frozen | jobs_per_hour | 20 | 15.8 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2b | 100_AGV | shift_end | L3_twin_arterial | T6_sgm_memir | L3_twin_arterial | T0_contiguous | L0_frozen | reservation_wait_share | 20 | -0.025905349125 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2b | 100_AGV | shift_end | L3_twin_arterial | T3_ea_cpsipp | L3_twin_arterial | T0_contiguous | L0_frozen | jobs_per_hour | 20 | 21.675 | 1.9073486328125e-06 | 0.00066375732421875 |
| track2b | 100_AGV | shift_end | L3_twin_arterial | T3_ea_cpsipp | L3_twin_arterial | T0_contiguous | L0_frozen | reservation_wait_share | 20 | -0.04494877958 | 1.9073486328125e-06 | 0.00066375732421875 |

## Closed-loop HIL protocol exercise

A simulated robot twin exchanged telemetry and commands with the bridge over local TCP. The artifact declares `HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT` with actuation set to `False`.

| Drill | Worker mode | Pose samples | SE(2) residual (m) | Fault count | Recovery scope | Status | Actuation |
| --- | --- | --- | --- | --- | --- | --- | --- |
| nominal | subprocess | 319 | 0.014117810493536352 | 0 | — | PASS | False |
| comms_timeout | subprocess | 59 | 0.014117810493536352 | 1 | — | PASS | False |
| pose_drift | subprocess | 60 | 0.014117810493536352 | 1 | — | PASS | False |
| bridge_crash_restart | subprocess | 321 | 0.014117810493536352 | 0 | in_process_bridge_reopen_and_wal_reconciliation | PASS | False |

### Evidence artifacts

- [W1 layout co-design](w1_layout_codesign.json)
- [W2 CRC-LNS v3 development panel](w2_crc_lns_v3.json)
- [W2 CRC-LNS v3 holdout](w2_crc_lns_v3_holdout.json)
- [Closed-loop HIL audit](w4_hil_closed_loop_audit.json)
- [W3 development panel](w3_v2100_dev_runtime.json)
- [W3 confirmation](w3_v2100_blind_confirmation.json)
