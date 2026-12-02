# Stage 2 `WP1`: Symmetric `RAWSimO.Core` Closed-Loop Interface & Multi-Load RMFS Benchmark

> Total Episodes: `112` (`UseAcceleration=true, UseTurnDelay=true`) · Wall `271.96 s` · Zero Collisions Total: `True`

## 1. Summary Table Across All Regimes, Fleet Loads & Arrival Stress
| Regime | Stress | Bots | Method | Orders | Items | Turnover (s) | Dist (m) | Failed Res | Col | Pure Algo (s) | Wait Steps | Dijkstra FB | Exec Ev |
|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `RMFS_2Stn_AccelTurn` | `Normal` | 28 | `FAR` | 47.00 | 72.00 | 215.8 | 2799.2 | 117.5 | 0 | 0.053 | 0.0 | 0.0 | 0.0 |
| `RMFS_2Stn_AccelTurn` | `Normal` | 28 | `WHCAv` | 43.50 | 72.00 | 203.0 | 2818.7 | 172.5 | 0 | 5.756 | 0.0 | 0.0 | 0.0 |
| `RMFS_2Stn_AccelTurn` | `Normal` | 28 | `Rust_CPSA_PhysAdapt` | 44.50 | 69.50 | 218.8 | 2875.7 | 564.0 | 0 | 1.294 | 2.5 | 1.0 | 0.0 |
| `RMFS_2Stn_AccelTurn` | `Normal` | 28 | `Rust_Orig_SIPP_KinSync` | 44.00 | 71.00 | 217.1 | 2849.6 | 683.0 | 0 | 1.225 | 10.5 | 1.0 | 0.0 |
| `RMFS_2Stn_AccelTurn` | `Normal` | 28 | `Rust_EA_CPSIPP_KinSync` | 43.50 | 72.50 | 212.0 | 2857.0 | 485.0 | 0 | 1.239 | 9.5 | 0.0 | 297.5 |
| `RMFS_2Stn_AccelTurn` | `Normal` | 28 | `Rust_Orig_SIPP_NativeFeedback` | 46.00 | 72.00 | 211.9 | 2763.2 | 618.0 | 0 | 1.297 | 19.0 | 2.5 | 0.0 |
| `RMFS_2Stn_AccelTurn` | `Normal` | 28 | `Rust_EA_CPSIPP_NativeFeedback` | 43.00 | 72.00 | 204.1 | 2781.5 | 384.5 | 0 | 0.961 | 22.0 | 0.0 | 622.5 |
| `RMFS_4Stn_FastLane` | `Normal` | 16 | `FAR` | 78.50 | 125.50 | 196.6 | 2647.2 | 18.5 | 0 | 0.049 | 0.0 | 0.0 | 0.0 |
| `RMFS_4Stn_FastLane` | `Normal` | 16 | `WHCAv` | 75.50 | 125.00 | 193.7 | 2602.5 | 40.5 | 0 | 0.116 | 0.0 | 0.0 | 0.0 |
| `RMFS_4Stn_FastLane` | `Normal` | 16 | `Rust_CPSA_PhysAdapt` | 78.50 | 126.50 | 195.1 | 2542.9 | 187.0 | 0 | 3.279 | 0.0 | 33.0 | 0.0 |
| `RMFS_4Stn_FastLane` | `Normal` | 16 | `Rust_Orig_SIPP_KinSync` | 71.00 | 120.50 | 210.7 | 2452.2 | 162.5 | 0 | 0.670 | 18.0 | 1.0 | 0.0 |
| `RMFS_4Stn_FastLane` | `Normal` | 16 | `Rust_EA_CPSIPP_KinSync` | 75.00 | 123.50 | 195.1 | 2470.9 | 139.0 | 0 | 0.868 | 13.5 | 0.5 | 123.0 |
| `RMFS_4Stn_FastLane` | `Normal` | 16 | `Rust_Orig_SIPP_NativeFeedback` | 73.00 | 123.00 | 214.3 | 2409.0 | 185.5 | 0 | 0.727 | 7.5 | 2.5 | 0.0 |
| `RMFS_4Stn_FastLane` | `Normal` | 16 | `Rust_EA_CPSIPP_NativeFeedback` | 78.00 | 122.50 | 195.2 | 2573.3 | 102.5 | 0 | 0.739 | 3.0 | 2.5 | 179.0 |
| `RMFS_4Stn_FastLane` | `Normal` | 32 | `FAR` | 86.00 | 140.50 | 188.3 | 3887.0 | 90.0 | 0 | 0.068 | 0.0 | 0.0 | 0.0 |
| `RMFS_4Stn_FastLane` | `Normal` | 32 | `WHCAv` | 87.50 | 142.00 | 193.2 | 4100.0 | 174.5 | 0 | 4.761 | 0.0 | 0.0 | 0.0 |
| `RMFS_4Stn_FastLane` | `Normal` | 32 | `Rust_CPSA_PhysAdapt` | 80.50 | 137.00 | 203.6 | 4006.7 | 686.5 | 0 | 4.824 | 0.0 | 36.5 | 0.0 |
| `RMFS_4Stn_FastLane` | `Normal` | 32 | `Rust_Orig_SIPP_KinSync` | 86.50 | 138.50 | 203.0 | 3974.5 | 662.5 | 0 | 1.884 | 45.5 | 1.5 | 0.0 |
| `RMFS_4Stn_FastLane` | `Normal` | 32 | `Rust_EA_CPSIPP_KinSync` | 85.50 | 139.50 | 200.1 | 3969.2 | 497.0 | 0 | 2.503 | 23.5 | 6.0 | 349.5 |
| `RMFS_4Stn_FastLane` | `Normal` | 32 | `Rust_Orig_SIPP_NativeFeedback` | 86.50 | 140.50 | 184.2 | 3920.6 | 655.0 | 0 | 2.079 | 43.5 | 3.5 | 0.0 |
| `RMFS_4Stn_FastLane` | `Normal` | 32 | `Rust_EA_CPSIPP_NativeFeedback` | 86.00 | 140.50 | 195.5 | 4001.2 | 443.5 | 0 | 2.329 | 31.0 | 4.0 | 747.5 |
| `RMFS_4Stn_FastLane` | `Normal` | 48 | `FAR` | 84.00 | 138.50 | 209.2 | 5246.2 | 161.0 | 0 | 0.082 | 0.0 | 0.0 | 0.0 |
| `RMFS_4Stn_FastLane` | `Normal` | 48 | `WHCAv` | 88.50 | 139.00 | 216.3 | 5307.1 | 397.5 | 0 | 29.262 | 0.0 | 0.0 | 0.0 |
| `RMFS_4Stn_FastLane` | `Normal` | 48 | `Rust_CPSA_PhysAdapt` | 83.00 | 133.00 | 217.0 | 5213.3 | 1645.0 | 0 | 5.510 | 0.0 | 35.0 | 0.0 |
| `RMFS_4Stn_FastLane` | `Normal` | 48 | `Rust_Orig_SIPP_KinSync` | 86.50 | 137.00 | 223.8 | 5242.8 | 1609.5 | 0 | 2.378 | 129.5 | 6.0 | 0.0 |
| `RMFS_4Stn_FastLane` | `Normal` | 48 | `Rust_EA_CPSIPP_KinSync` | 88.50 | 139.00 | 215.0 | 5333.9 | 1172.0 | 0 | 5.136 | 67.0 | 6.0 | 752.5 |
| `RMFS_4Stn_FastLane` | `Normal` | 48 | `Rust_Orig_SIPP_NativeFeedback` | 88.50 | 138.50 | 216.2 | 5083.0 | 1660.0 | 0 | 4.473 | 85.5 | 9.0 | 0.0 |
| `RMFS_4Stn_FastLane` | `Normal` | 48 | `Rust_EA_CPSIPP_NativeFeedback` | 89.00 | 137.00 | 210.7 | 5230.2 | 916.0 | 0 | 4.855 | 59.5 | 6.5 | 1477.5 |
| `RMFS_4Stn_FastLane` | `Normal` | 64 | `FAR` | 84.50 | 138.00 | 221.4 | 6227.6 | 255.5 | 0 | 0.109 | 0.0 | 0.0 | 0.0 |
| `RMFS_4Stn_FastLane` | `Normal` | 64 | `WHCAv` | 87.50 | 141.00 | 212.1 | 6339.2 | 512.0 | 0 | 24.569 | 0.0 | 0.0 | 0.0 |
| `RMFS_4Stn_FastLane` | `Normal` | 64 | `Rust_CPSA_PhysAdapt` | 85.50 | 138.00 | 209.1 | 6116.9 | 2660.5 | 0 | 10.568 | 0.0 | 62.0 | 0.0 |
| `RMFS_4Stn_FastLane` | `Normal` | 64 | `Rust_Orig_SIPP_KinSync` | 78.50 | 130.00 | 222.7 | 6141.4 | 2225.5 | 0 | 4.223 | 101.0 | 20.0 | 0.0 |
| `RMFS_4Stn_FastLane` | `Normal` | 64 | `Rust_EA_CPSIPP_KinSync` | 86.00 | 136.00 | 215.8 | 6120.5 | 1879.0 | 0 | 7.247 | 67.0 | 11.0 | 1274.5 |
| `RMFS_4Stn_FastLane` | `Normal` | 64 | `Rust_Orig_SIPP_NativeFeedback` | 80.00 | 128.50 | 222.5 | 6157.9 | 2149.0 | 0 | 5.329 | 171.0 | 21.5 | 0.0 |
| `RMFS_4Stn_FastLane` | `Normal` | 64 | `Rust_EA_CPSIPP_NativeFeedback` | 84.50 | 140.00 | 215.2 | 6297.9 | 1154.5 | 0 | 5.223 | 61.0 | 9.0 | 1851.5 |
| `RMFS_4Stn_Stress` | `HighArrival_Cap8` | 32 | `FAR` | 86.00 | 139.50 | 217.3 | 3711.1 | 85.0 | 0 | 0.066 | 0.0 | 0.0 | 0.0 |
| `RMFS_4Stn_Stress` | `HighArrival_Cap8` | 32 | `WHCAv` | 90.00 | 138.50 | 220.4 | 3694.2 | 139.0 | 0 | 11.243 | 0.0 | 0.0 | 0.0 |
| `RMFS_4Stn_Stress` | `HighArrival_Cap8` | 32 | `Rust_CPSA_PhysAdapt` | 87.50 | 136.00 | 217.8 | 3519.8 | 920.5 | 0 | 1.721 | 0.0 | 0.0 | 0.0 |
| `RMFS_4Stn_Stress` | `HighArrival_Cap8` | 32 | `Rust_Orig_SIPP_KinSync` | 91.00 | 139.00 | 217.9 | 3820.2 | 587.0 | 0 | 1.674 | 25.0 | 0.0 | 0.0 |
| `RMFS_4Stn_Stress` | `HighArrival_Cap8` | 32 | `Rust_EA_CPSIPP_KinSync` | 86.50 | 137.00 | 223.9 | 3812.1 | 694.0 | 0 | 2.456 | 16.5 | 2.0 | 539.0 |
| `RMFS_4Stn_Stress` | `HighArrival_Cap8` | 32 | `Rust_Orig_SIPP_NativeFeedback` | 91.00 | 139.00 | 222.0 | 3662.6 | 512.5 | 0 | 1.596 | 33.5 | 1.0 | 0.0 |
| `RMFS_4Stn_Stress` | `HighArrival_Cap8` | 32 | `Rust_EA_CPSIPP_NativeFeedback` | 89.00 | 139.00 | 207.3 | 3854.7 | 437.5 | 0 | 2.477 | 20.0 | 1.0 | 741.5 |
| `RMFS_4Stn_Stress` | `HighArrival_Cap8` | 64 | `FAR` | 94.50 | 142.00 | 210.7 | 5568.5 | 329.5 | 0 | 0.132 | 0.0 | 0.0 | 0.0 |
| `RMFS_4Stn_Stress` | `HighArrival_Cap8` | 64 | `WHCAv` | 97.50 | 142.00 | 214.5 | 5516.7 | 416.5 | 0 | 18.012 | 0.0 | 0.0 | 0.0 |
| `RMFS_4Stn_Stress` | `HighArrival_Cap8` | 64 | `Rust_CPSA_PhysAdapt` | 94.50 | 139.00 | 213.6 | 5346.2 | 2832.5 | 0 | 4.260 | 0.0 | 0.0 | 0.0 |
| `RMFS_4Stn_Stress` | `HighArrival_Cap8` | 64 | `Rust_Orig_SIPP_KinSync` | 97.50 | 143.00 | 222.0 | 5250.8 | 2158.5 | 0 | 4.173 | 68.0 | 8.5 | 0.0 |
| `RMFS_4Stn_Stress` | `HighArrival_Cap8` | 64 | `Rust_EA_CPSIPP_KinSync` | 89.50 | 142.00 | 218.7 | 5499.1 | 1148.0 | 0 | 5.132 | 87.5 | 9.5 | 840.5 |
| `RMFS_4Stn_Stress` | `HighArrival_Cap8` | 64 | `Rust_Orig_SIPP_NativeFeedback` | 95.00 | 142.00 | 219.7 | 5393.3 | 2491.0 | 0 | 5.905 | 126.0 | 17.5 | 0.0 |
| `RMFS_4Stn_Stress` | `HighArrival_Cap8` | 64 | `Rust_EA_CPSIPP_NativeFeedback` | 95.50 | 143.50 | 223.3 | 5561.9 | 829.5 | 0 | 3.804 | 56.0 | 5.0 | 1363.5 |
| `RMFS_4Stn_Stress` | `LowArrival` | 32 | `FAR` | 78.50 | 136.50 | 192.4 | 4348.5 | 86.5 | 0 | 0.090 | 0.0 | 0.0 | 0.0 |
| `RMFS_4Stn_Stress` | `LowArrival` | 32 | `WHCAv` | 77.00 | 134.50 | 196.6 | 4542.4 | 261.0 | 0 | 12.947 | 0.0 | 0.0 | 0.0 |
| `RMFS_4Stn_Stress` | `LowArrival` | 32 | `Rust_CPSA_PhysAdapt` | 73.00 | 130.00 | 200.8 | 4449.7 | 655.5 | 0 | 2.123 | 0.0 | 1.0 | 0.0 |
| `RMFS_4Stn_Stress` | `LowArrival` | 32 | `Rust_Orig_SIPP_KinSync` | 76.00 | 136.00 | 191.4 | 4369.7 | 857.5 | 0 | 2.205 | 71.5 | 6.5 | 0.0 |
| `RMFS_4Stn_Stress` | `LowArrival` | 32 | `Rust_EA_CPSIPP_KinSync` | 72.00 | 132.50 | 201.7 | 4541.0 | 556.5 | 0 | 3.066 | 35.0 | 3.0 | 411.0 |
| `RMFS_4Stn_Stress` | `LowArrival` | 32 | `Rust_Orig_SIPP_NativeFeedback` | 77.50 | 136.00 | 187.8 | 4475.1 | 552.5 | 0 | 2.657 | 31.5 | 4.5 | 0.0 |
| `RMFS_4Stn_Stress` | `LowArrival` | 32 | `Rust_EA_CPSIPP_NativeFeedback` | 77.00 | 135.50 | 202.9 | 4610.8 | 276.5 | 0 | 3.025 | 60.5 | 1.5 | 449.5 |

## 2. Symmetric Causal Attribution (`KinSync_v2` & `NativeFeedback` Deltas vs `FAR` & `OrigSIPP`)
- `4Stn Normal b=16`: `FAR=78.5 (18 fail)` · `WHCAv=75.5 (40)` · `CPSA=78.5 (187)` · `OrigSIPP_KinSync=71.0 (162)` · `EA_KinSync=75.0 (139)` · `OrigSIPP_NativeFB=73.0 (186)` · **`EA_NativeFB=78.0 (102 fail)`**
- `4Stn Normal b=32`: `FAR=86.0 (90 fail)` · `WHCAv=87.5 (174)` · `CPSA=80.5 (686)` · `OrigSIPP_KinSync=86.5 (662)` · `EA_KinSync=85.5 (497)` · `OrigSIPP_NativeFB=86.5 (655)` · **`EA_NativeFB=86.0 (444 fail)`**
- `4Stn Normal b=48`: `FAR=84.0 (161 fail)` · `WHCAv=88.5 (398)` · `CPSA=83.0 (1645)` · `OrigSIPP_KinSync=86.5 (1610)` · `EA_KinSync=88.5 (1172)` · `OrigSIPP_NativeFB=88.5 (1660)` · **`EA_NativeFB=89.0 (916 fail)`**
- `4Stn Normal b=64`: `FAR=84.5 (256 fail)` · `WHCAv=87.5 (512)` · `CPSA=85.5 (2660)` · `OrigSIPP_KinSync=78.5 (2226)` · `EA_KinSync=86.0 (1879)` · `OrigSIPP_NativeFB=80.0 (2149)` · **`EA_NativeFB=84.5 (1154 fail)`**
