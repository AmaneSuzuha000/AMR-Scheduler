# WP2: Native `RAWSimO.Core` Kinematics-Aligned & Traffic-Bound RMFS Lab

> Total Episodes: `78` (`UseAcceleration=true`, `UseTurnDelay=true`) · Runtime `491.25 s` · Zero Collisions Total: `True`

| Regime | Bots | Method | Orders | Items | Avg Turnover (s) | Dist (m) | Failed Res | Col | Pure Algo (s) | Total IPC+Plan (s) | Dijkstra FB |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `RMFS_2Stn_AccelTurn` | 28 | `CBS` | 44.00 | 73.00 | 211.0 | 2722.5 | 184.0 | 0 | 15.7158 | 15.7158 | 0.0 |
| `RMFS_2Stn_AccelTurn` | 28 | `FAR` | 47.00 | 72.00 | 215.8 | 2799.2 | 117.5 | 0 | 0.0479 | 0.0478 | 0.0 |
| `RMFS_2Stn_AccelTurn` | 28 | `PAS` | 44.50 | 72.50 | 204.1 | 2815.5 | 274.0 | 0 | 0.1487 | 0.1488 | 0.0 |
| `RMFS_2Stn_AccelTurn` | 28 | `Rust_CPSA_PhysAdapt` | 42.50 | 68.00 | 230.4 | 2834.7 | 550.5 | 0 | 1.1200 | 1.2817 | 1.0 |
| `RMFS_2Stn_AccelTurn` | 28 | `Rust_EA_CPSIPP_KinSync` | 45.50 | 72.00 | 232.5 | 2888.1 | 595.0 | 0 | 0.6172 | 0.7941 | 0.0 |
| `RMFS_2Stn_AccelTurn` | 28 | `Rust_EA_CPSIPP_Legacy` | 43.00 | 72.50 | 226.6 | 2819.4 | 538.0 | 0 | 0.5821 | 0.7687 | 0.0 |
| `RMFS_2Stn_AccelTurn` | 28 | `Rust_Orig_SIPP_KinSync` | 47.00 | 71.00 | 218.0 | 2890.8 | 627.5 | 0 | 0.5352 | 0.7256 | 0.0 |
| `RMFS_2Stn_AccelTurn` | 28 | `Rust_Orig_SIPP_Legacy` | 47.50 | 72.00 | 214.9 | 2804.5 | 613.5 | 0 | 0.4259 | 0.6101 | 1.0 |
| `RMFS_2Stn_AccelTurn` | 28 | `WHCAv` | 43.50 | 72.00 | 203.0 | 2818.7 | 172.5 | 0 | 5.7342 | 5.7342 | 0.0 |
| `RMFS_4Stn_FastLane` | 16 | `CBS` | 81.50 | 130.00 | 193.4 | 2711.3 | 97.5 | 0 | 0.6046 | 0.6046 | 0.0 |
| `RMFS_4Stn_FastLane` | 16 | `FAR` | 78.50 | 125.50 | 196.6 | 2647.2 | 18.5 | 0 | 0.0449 | 0.0449 | 0.0 |
| `RMFS_4Stn_FastLane` | 16 | `PAS` | 76.00 | 122.50 | 201.6 | 2482.5 | 92.5 | 0 | 0.1071 | 0.1071 | 0.0 |
| `RMFS_4Stn_FastLane` | 16 | `Rust_CPSA_PhysAdapt` | 78.50 | 126.50 | 195.1 | 2542.9 | 187.0 | 0 | 2.6125 | 2.7793 | 33.0 |
| `RMFS_4Stn_FastLane` | 16 | `Rust_EA_CPSIPP_KinSync` | 71.50 | 117.50 | 209.8 | 2385.3 | 171.0 | 0 | 0.3631 | 0.5084 | 0.0 |
| `RMFS_4Stn_FastLane` | 16 | `Rust_EA_CPSIPP_Legacy` | 75.00 | 123.50 | 194.0 | 2369.9 | 222.0 | 0 | 0.3989 | 0.5522 | 0.0 |
| `RMFS_4Stn_FastLane` | 16 | `Rust_Orig_SIPP_KinSync` | 73.50 | 120.50 | 203.1 | 2479.6 | 241.5 | 0 | 0.3665 | 0.5260 | 0.0 |
| `RMFS_4Stn_FastLane` | 16 | `WHCAv` | 75.50 | 125.00 | 193.7 | 2602.5 | 40.5 | 0 | 0.1059 | 0.1060 | 0.0 |
| `RMFS_4Stn_FastLane` | 32 | `CBS` | 89.00 | 141.00 | 197.7 | 4005.2 | 270.5 | 0 | 27.3747 | 27.3747 | 0.0 |
| `RMFS_4Stn_FastLane` | 32 | `FAR` | 86.00 | 140.50 | 188.3 | 3887.0 | 90.0 | 0 | 0.0606 | 0.0606 | 0.0 |
| `RMFS_4Stn_FastLane` | 32 | `PAS` | 76.50 | 129.00 | 199.0 | 3685.6 | 1631.5 | 0 | 0.2741 | 0.2741 | 0.0 |
| `RMFS_4Stn_FastLane` | 32 | `Rust_CPSA_PhysAdapt` | 80.50 | 137.00 | 203.6 | 4006.7 | 686.5 | 0 | 3.9604 | 4.2238 | 36.5 |
| `RMFS_4Stn_FastLane` | 32 | `Rust_EA_CPSIPP_KinSync` | 80.50 | 133.00 | 211.4 | 3964.1 | 460.5 | 0 | 0.8560 | 1.1195 | 0.0 |
| `RMFS_4Stn_FastLane` | 32 | `Rust_EA_CPSIPP_Legacy` | 86.50 | 141.00 | 201.1 | 4078.1 | 549.0 | 0 | 0.9106 | 1.1921 | 0.0 |
| `RMFS_4Stn_FastLane` | 32 | `Rust_Orig_SIPP_KinSync` | 82.00 | 137.00 | 194.4 | 4032.1 | 671.5 | 0 | 0.7646 | 1.0489 | 0.0 |
| `RMFS_4Stn_FastLane` | 32 | `WHCAv` | 87.50 | 142.00 | 193.2 | 4100.0 | 174.5 | 0 | 4.7344 | 4.7343 | 0.0 |
| `RMFS_4Stn_FastLane` | 48 | `FAR` | 84.00 | 138.50 | 209.2 | 5246.2 | 161.0 | 0 | 0.0776 | 0.0776 | 0.0 |
| `RMFS_4Stn_FastLane` | 48 | `PAS` | 87.50 | 140.00 | 209.0 | 4589.4 | 2906.5 | 0 | 0.4761 | 0.4762 | 0.0 |
| `RMFS_4Stn_FastLane` | 48 | `Rust_CPSA_PhysAdapt` | 82.00 | 128.50 | 221.3 | 5104.7 | 1659.5 | 0 | 4.8160 | 5.2222 | 35.0 |
| `RMFS_4Stn_FastLane` | 48 | `Rust_EA_CPSIPP_KinSync` | 82.00 | 134.00 | 214.7 | 5315.2 | 1065.0 | 0 | 1.4762 | 1.8470 | 0.0 |
| `RMFS_4Stn_FastLane` | 48 | `Rust_EA_CPSIPP_Legacy` | 86.00 | 134.00 | 214.7 | 5163.1 | 1066.5 | 0 | 1.5682 | 1.9363 | 0.0 |
| `RMFS_4Stn_FastLane` | 48 | `Rust_Orig_SIPP_KinSync` | 78.50 | 127.00 | 234.1 | 5157.9 | 1420.0 | 0 | 1.1946 | 1.6017 | 2.0 |
| `RMFS_4Stn_FastLane` | 48 | `WHCAv` | 88.50 | 139.00 | 216.3 | 5307.1 | 397.5 | 0 | 29.2173 | 29.2174 | 0.0 |
| `RMFS_4Stn_FastLane` | 64 | `FAR` | 84.50 | 138.00 | 221.4 | 6227.6 | 255.5 | 0 | 0.0925 | 0.0925 | 0.0 |
| `RMFS_4Stn_FastLane` | 64 | `PAS` | 83.00 | 134.50 | 205.7 | 5039.6 | 7374.5 | 0 | 1.0836 | 1.0835 | 0.0 |
| `RMFS_4Stn_FastLane` | 64 | `Rust_CPSA_PhysAdapt` | 85.50 | 138.00 | 209.1 | 6116.9 | 2660.5 | 0 | 9.0422 | 9.5662 | 62.0 |
| `RMFS_4Stn_FastLane` | 64 | `Rust_EA_CPSIPP_KinSync` | 81.00 | 131.50 | 219.7 | 6087.0 | 1273.5 | 0 | 2.1704 | 2.6004 | 0.0 |
| `RMFS_4Stn_FastLane` | 64 | `Rust_EA_CPSIPP_Legacy` | 77.00 | 125.00 | 241.4 | 6182.0 | 1429.0 | 0 | 2.3184 | 2.7568 | 2.0 |
| `RMFS_4Stn_FastLane` | 64 | `Rust_Orig_SIPP_KinSync` | 84.50 | 135.00 | 228.8 | 6161.3 | 2412.5 | 0 | 1.8075 | 2.2951 | 0.0 |
| `RMFS_4Stn_FastLane` | 64 | `WHCAv` | 87.50 | 141.00 | 212.1 | 6339.2 | 512.0 | 0 | 24.5096 | 24.5096 | 0.0 |
