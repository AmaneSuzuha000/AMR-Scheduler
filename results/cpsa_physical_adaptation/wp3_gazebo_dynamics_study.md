# WP3: Gazebo 11 ODE Finite Chassis Dynamics (`Accel/Decel + 0.25s Lag`) & Perturbation Cascade Study

> Cumulative Runtime `243.6 s` · ODE `max_step_size=0.025 s` · Accel `1.25 m/s^2`, Decel `1.40 m/s^2`, Angular `2.60 rad/s^2`, Delay `0.25 s` · Total Zero Contacts: `True`

| Dynamics Mode | Scenario | Arm | Legs Done | Leg Comp (%) | Completion Time (s) | Shield Brakes | Replans | RL Speed Hist (`0/1/2`) | Min Clear (m) | Zero Contacts |
|---|---|---|---:|---:|---:|---:|---:|---|---:|:---:|
| `chassis_accel_lag` | `GZ_WP3_Bidirectional_Cascade` | `B1_CPSA_PhysAdapt` | 9/10 | **90.0%** | 65.00 | 127 | 15 | `0/0/0` | 0.142 | `True` |
| `chassis_accel_lag` | `GZ_WP3_Bidirectional_Cascade` | `B3_Orig_SIPP_Reactive` | 8/10 | **80.0%** | 65.00 | 335 | 40 | `0/0/0` | 0.142 | `True` |
| `chassis_accel_lag` | `GZ_WP3_Bidirectional_Cascade` | `B4_EA_CPSIPP_Proactive` | 8/10 | **80.0%** | 65.00 | 323 | 40 | `0/0/0` | 0.395 | `True` |
| `chassis_accel_lag` | `GZ_WP3_Bidirectional_Cascade` | `B4_TurnCost_EA_CPSIPP` | 8/10 | **80.0%** | 65.00 | 327 | 38 | `0/0/0` | 0.395 | `True` |
| `chassis_accel_lag` | `GZ_WP3_Bidirectional_Cascade` | `B5_RewardFixed_SafeSpeedGate` | 6/10 | **60.0%** | 65.00 | 622 | 83 | `30/673/161` | 0.408 | `True` |
| `chassis_accel_lag` | `GZ_WP3_Dynamic_Intruder_Waves` | `B1_CPSA_PhysAdapt` | 3/12 | **25.0%** | 65.00 | 492 | 100 | `0/0/0` | 0.425 | `True` |
| `chassis_accel_lag` | `GZ_WP3_Dynamic_Intruder_Waves` | `B3_Orig_SIPP_Reactive` | 9/12 | **75.0%** | 65.00 | 156 | 61 | `0/0/0` | 0.150 | `True` |
| `chassis_accel_lag` | `GZ_WP3_Dynamic_Intruder_Waves` | `B4_EA_CPSIPP_Proactive` | 7/12 | **58.3%** | 65.00 | 278 | 53 | `0/0/0` | 0.309 | `True` |
| `chassis_accel_lag` | `GZ_WP3_Dynamic_Intruder_Waves` | `B4_TurnCost_EA_CPSIPP` | 9/12 | **75.0%** | 65.00 | 123 | 51 | `0/0/0` | 0.115 | `True` |
| `chassis_accel_lag` | `GZ_WP3_Dynamic_Intruder_Waves` | `B5_RewardFixed_SafeSpeedGate` | 5/12 | **41.7%** | 65.00 | 107 | 53 | `14/201/232` | 0.388 | `True` |
| `chassis_accel_lag` | `GZ_WP3_Het_Merge_ActuationLag` | `B1_CPSA_PhysAdapt` | 8/10 | **80.0%** | 65.00 | 111 | 54 | `0/0/0` | 0.209 | `True` |
| `chassis_accel_lag` | `GZ_WP3_Het_Merge_ActuationLag` | `B3_Orig_SIPP_Reactive` | 9/10 | **90.0%** | 65.00 | 103 | 33 | `0/0/0` | 0.420 | `True` |
| `chassis_accel_lag` | `GZ_WP3_Het_Merge_ActuationLag` | `B4_EA_CPSIPP_Proactive` | 7/10 | **70.0%** | 65.00 | 274 | 63 | `0/0/0` | 0.605 | `True` |
| `chassis_accel_lag` | `GZ_WP3_Het_Merge_ActuationLag` | `B4_TurnCost_EA_CPSIPP` | 8/10 | **80.0%** | 65.00 | 219 | 56 | `0/0/0` | 1.024 | `True` |
| `chassis_accel_lag` | `GZ_WP3_Het_Merge_ActuationLag` | `B5_RewardFixed_SafeSpeedGate` | 6/10 | **60.0%** | 65.00 | 449 | 87 | `23/516/195` | 0.347 | `True` |
| `chassis_accel_lag` | `GZ_WP3_Station_Overflow_Wave` | `B1_CPSA_PhysAdapt` | 5/12 | **41.7%** | 65.00 | 745 | 119 | `0/0/0` | 0.144 | `True` |
| `chassis_accel_lag` | `GZ_WP3_Station_Overflow_Wave` | `B3_Orig_SIPP_Reactive` | 7/12 | **58.3%** | 65.00 | 472 | 95 | `0/0/0` | 0.148 | `True` |
| `chassis_accel_lag` | `GZ_WP3_Station_Overflow_Wave` | `B4_EA_CPSIPP_Proactive` | 5/12 | **41.7%** | 65.00 | 365 | 89 | `0/0/0` | 0.327 | `True` |
| `chassis_accel_lag` | `GZ_WP3_Station_Overflow_Wave` | `B4_TurnCost_EA_CPSIPP` | 7/12 | **58.3%** | 65.00 | 473 | 73 | `0/0/0` | 0.280 | `True` |
| `chassis_accel_lag` | `GZ_WP3_Station_Overflow_Wave` | `B5_RewardFixed_SafeSpeedGate` | 6/12 | **50.0%** | 65.00 | 392 | 93 | `28/587/273` | 0.216 | `True` |
| `ideal_twist` | `GZ_WP3_Bidirectional_Cascade` | `B1_CPSA_PhysAdapt` | 9/10 | **90.0%** | 65.00 | 162 | 19 | `0/0/0` | 0.255 | `True` |
| `ideal_twist` | `GZ_WP3_Bidirectional_Cascade` | `B4_EA_CPSIPP_Proactive` | 6/10 | **60.0%** | 65.00 | 688 | 84 | `0/0/0` | 0.304 | `True` |
| `ideal_twist` | `GZ_WP3_Dynamic_Intruder_Waves` | `B1_CPSA_PhysAdapt` | 8/12 | **66.7%** | 65.00 | 103 | 58 | `0/0/0` | 0.365 | `True` |
| `ideal_twist` | `GZ_WP3_Dynamic_Intruder_Waves` | `B4_EA_CPSIPP_Proactive` | 10/12 | **83.3%** | 65.00 | 35 | 41 | `0/0/0` | 0.406 | `True` |
