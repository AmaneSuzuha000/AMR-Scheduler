# Task 3a: Gazebo 11 ODE + RL + RAWSim-O WPF Causal & Fidelity Audit

## 1. Reproducible Evidence Index
- **Logged Stream Source**: `out/rawsimo_p0_threeway/streams/*_stream.jsonl` (`15` complete Gazebo ODE runs, `0/0/0` contacts).
- **WPF Screenshot Animated Replay (from 22 live PNG captures)**: `results/ea_cpsipp_closure/gazebo_wpf_threeway_replay.gif` (22 frames).
- **Telemetry Curve Plot (from real JSONL stream)**: `results/ea_cpsipp_closure/gazebo_threeway_telemetry_summary.png`.
- **Launch Command**: `python -m experiments.ea_cpsipp_closure.rawsimo_threeway_sync` (drives WSL `gzserver` + `libamr_closed_loop_plugin.so` + live `RAWSimO.Visualization.dll --schedule 127.0.0.1:<port>` under `AMR_WPF_SOFTWARE=1`).

## 2. RL Action Adoption & Control Causal Chain Verification (`EA_CPSIPP_Det` vs `EA_CPSIPP_RL`)
| Scenario | Det Comp / Time | RL Comp / Time | `IDEA_A` (`0:K1`) Frame Obs | `IDEA_E` Call Hist (`Hold/Slow/Go`) | Shield Interventions | Replans |
|---|---|---|---:|---|---|---:|
| `GZ_Corridor_HeadOn` | 100.0% / 13.42s | 100.0% / 13.42s | `{0: 43}` | `0/0/32` | `{}` | 0 (0 frame-obs) |
| `GZ_Delay_Service_Cascade` | 66.7% / 14.5s | 66.7% / 14.5s | `{0: 82}` | `0/0/185` | `{'service_pause': 15, 'intruder_brake': 125}` | 10 (32 frame-obs) |
| `GZ_Dynamic_Intruder` | 66.7% / 12.5s | 66.7% / 12.5s | `{0: 60}` | `0/0/185` | `{'intruder_brake': 128}` | 10 (33 frame-obs) |
| `GZ_Het_Speed_Merge` | 100.0% / 13.69s | 100.0% / 13.69s | `{0: 128}` | `0/0/94` | `{'peer_yield:R_00': 20}` | 2 (2 frame-obs) |
| `GZ_Intersection_Cross` | 100.0% / 11.25s | 100.0% / 11.25s | `{0: 62}` | `0/0/55` | `{'peer_yield:R_03': 1}` | 0 (0 frame-obs) |

### Causal Audit Finding (Honest Attribution)
- **RL Policies Ran Genuine Forward Passes, Not Speed Reduction in These 5 Scenes**: Across all 5 Gazebo scenarios (`rl_e_calls = 32, 55, 185, 94, 185`), frozen `IDEA_E_PPO` selected action `2` (`NominalGo`, multiplier `1.0`) on **100.0% of inferences**, and `IDEA_A_PPO` selected action `0` (`ModeK1`). Consequently, actual physical braking/yielding (`intruder_brake`, `peer_yield`) and detours (`10` summary replan calls across `32`–`33` frame-level annotations in `GZ_Dynamic_Intruder` / `GZ_Delay_Service_Cascade`) were executed identically by the deterministic `EA-CPSIPP` replanner + braking shield, matching `EA_CPSIPP_Det` arrival times (`12.50 s`, `14.50 s`) across all 5 runs.
- **Gazebo Actuation Fidelity Boundary**: `AmrClosedLoopPlugin` directly applies body twist commands via `model->SetLinearVel(...)` and `model->SetAngularVel(...)` inside Gazebo 11 ODE (`0 SetWorldPose`). While ODE rigid-body collisions, intruder crossings, and delayed poses are physically simulated, direct velocity setting **bypasses wheel slip, drive motor torque/inertia curves, and low-level PID velocity ramp lag** of a physical chassis (e.g., AgileX SCOUT Mini CAN).

## 3. Verified Live WPF Screenshots Checksums (`22` PNG Captures)
| File | Size (Bytes) | SHA-256 (prefix 16) |
|---|---:|---|
| `wpf_GZ_Dynamic_Intruder_EA_CPSIPP_RL_step001.png` | 127283 | `311beebec4b10c36` |
| `wpf_GZ_Dynamic_Intruder_EA_CPSIPP_RL_step011.png` | 126411 | `b6f65481593fd051` |
| `wpf_GZ_Dynamic_Intruder_EA_CPSIPP_RL_step021.png` | 126462 | `d24bf99a9c4b7054` |
| `wpf_GZ_Dynamic_Intruder_EA_CPSIPP_RL_step031.png` | 126993 | `7ad9624c958657fe` |
| `wpf_GZ_Dynamic_Intruder_EA_CPSIPP_RL_step041.png` | 126403 | `66d4495952cda1cd` |
| `wpf_GZ_Dynamic_Intruder_EA_CPSIPP_RL_step051.png` | 125991 | `a5a91c173c161e78` |
| `wpf_GZ_Dynamic_Intruder_EA_CPSIPP_RL_step061.png` | 126543 | `9df314cba0bf6d44` |
| `wpf_GZ_Dynamic_Intruder_EA_CPSIPP_RL_step071.png` | 125800 | `f2afd7bac6e530e7` |
| `wpf_GZ_Dynamic_Intruder_EA_CPSIPP_RL_step081.png` | 125743 | `7b478f1486d774b6` |
| `wpf_GZ_Dynamic_Intruder_EA_CPSIPP_RL_step091.png` | 126031 | `3cefe46ae63cdfe5` |
| `wpf_GZ_Dynamic_Intruder_EA_CPSIPP_RL_step101.png` | 126175 | `8f865134efb37bd0` |
| `wpf_GZ_Dynamic_Intruder_EA_CPSIPP_RL_step111.png` | 125392 | `a9653b1aae9d91bf` |
| `wpf_GZ_Dynamic_Intruder_EA_CPSIPP_RL_step121.png` | 126064 | `33a3fa97e3b74dd5` |
| `wpf_GZ_Dynamic_Intruder_EA_CPSIPP_RL_step131.png` | 126105 | `0235dd30f8bee01f` |
| `wpf_GZ_Dynamic_Intruder_EA_CPSIPP_RL_step141.png` | 125674 | `7fb94ec8281dea3f` |
| `wpf_GZ_Dynamic_Intruder_EA_CPSIPP_RL_step151.png` | 126034 | `2c8bc07c59de3357` |
| `wpf_GZ_Dynamic_Intruder_EA_CPSIPP_RL_step161.png` | 126100 | `59c616f7554d3700` |
| `wpf_GZ_Dynamic_Intruder_EA_CPSIPP_RL_step171.png` | 127206 | `c77ac8bc99ba899c` |
| `wpf_GZ_Dynamic_Intruder_EA_CPSIPP_RL_step181.png` | 127401 | `69409788e021c23b` |
| `wpf_GZ_Dynamic_Intruder_EA_CPSIPP_RL_step191.png` | 126348 | `ba2f3ff34f62a9b3` |
| `wpf_GZ_Dynamic_Intruder_EA_CPSIPP_RL_step201.png` | 129548 | `998c01fbd4d75bb3` |
| `wpf_GZ_Dynamic_Intruder_EA_CPSIPP_RL_final.png` | 131939 | `3edd6acab8991f0b` |
