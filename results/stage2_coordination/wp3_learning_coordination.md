# Stage 2 `WP3`: Non-Myopic Multi-Seed PyTorch Sequential & Continuous Motion RL

> Device: `cuda:0` (`NVIDIA GeForce RTX 5060 Laptop GPU`) · Train Seeds: `[6001, 6002, 6003, 6004]` · Unseen Eval Seeds: `[6401, 6402, 6403]` · Runtime: `156.85 s` · Pre/Post-Shield Mismatch: `0`

## 1. `WP3.a` Sequential Corridor Priority / Traffic Release (`K_legal > 1` Only)
| Regime | Method | Episodes | Comp (%) | Delta vs FIFO (pp) | 95% CI | p-value | Stall (s) | Shield Int | K>1 Queries | ZeroCol |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|:---:|
| `U0_Clean` | `Rule_FIFO` | 12 | **84.36%** | +0.00 | `[0.0, 0.0]` | `1.00000` | 57.4 | 160.9 | 20.0 | `True` |
| `U0_Clean` | `Rule_MaxPressure` | 12 | **85.22%** | +0.86 | `[-0.63, 2.98]` | `0.75000` | 36.4 | 100.9 | 16.3 | `True` |
| `U0_Clean` | `RollingHorizon_2Step` | 12 | **84.36%** | +0.00 | `[0.0, 0.0]` | `1.00000` | 57.4 | 160.9 | 20.0 | `True` |
| `U0_Clean` | `ContextualBandit_LinUCB` | 12 | **85.25%** | +0.89 | `[0.0, 2.68]` | `1.00000` | 44.4 | 107.6 | 18.5 | `True` |
| `U0_Clean` | `DFL_DiffPriority` | 12 | **84.36%** | +0.00 | `[0.0, 0.0]` | `1.00000` | 57.4 | 160.9 | 20.0 | `True` |
| `U0_Clean` | `PyTorch_PPO_SeqCoord` | 48 | **84.36%** | +0.00 | `[0.0, 0.0]` | `1.00000` | 57.4 | 161.3 | 19.9 | `True` |
| `U0_Clean` | `PyTorch_DDQN_SeqCoord` | 48 | **84.43%** | +0.07 | `[0.0, 0.22]` | `1.00000` | 56.7 | 160.0 | 19.9 | `True` |
| `U5_Coupled` | `Rule_FIFO` | 12 | **68.88%** | +0.00 | `[0.0, 0.0]` | `1.00000` | 27.3 | 209.0 | 15.5 | `True` |
| `U5_Coupled` | `Rule_MaxPressure` | 12 | **68.33%** | -0.56 | `[-2.34, 1.08]` | `0.62500` | 28.3 | 228.7 | 15.2 | `True` |
| `U5_Coupled` | `RollingHorizon_2Step` | 12 | **68.85%** | -0.04 | `[-0.89, 0.78]` | `1.00000` | 26.3 | 208.7 | 14.8 | `True` |
| `U5_Coupled` | `ContextualBandit_LinUCB` | 12 | **69.74%** | +0.86 | `[0.0, 1.75]` | `0.25000` | 23.8 | 207.7 | 13.9 | `True` |
| `U5_Coupled` | `DFL_DiffPriority` | 12 | **68.59%** | -0.30 | `[-0.89, 0.0]` | `1.00000` | 27.1 | 208.8 | 15.1 | `True` |
| `U5_Coupled` | `PyTorch_PPO_SeqCoord` | 48 | **68.60%** | -0.28 | `[-0.77, 0.0]` | `0.50000` | 27.3 | 209.9 | 15.3 | `True` |
| `U5_Coupled` | `PyTorch_DDQN_SeqCoord` | 48 | **68.71%** | -0.18 | `[-1.34, 0.61]` | `1.00000` | 26.2 | 213.4 | 14.9 | `True` |

## 2. `WP3.b` Continuous Corridor Motion RL (`M5_ContRL_PPO` & `M6_ResCoupled_RL`, Multi-Seed)
| Regime | Motion Controller | Episodes | Comp (%) | Stall (s) | Stop Ticks | Mean Speed | Min Clear | Shield Int | ZeroCol |
|---|---|---:|---:|---:|---:|---:|---:|---:|:---:|
| `U0_Clean` | `M5_ContRL_PPO` | 48 | **61.88%** | 78.8 | 527.3 | 0.696 | 0.128 | 396.0 | `True` |
| `U0_Clean` | `M6_ResCoupled_RL` | 48 | **61.76%** | 41.6 | 308.5 | 0.681 | 0.077 | 216.2 | `True` |
| `U5_Coupled` | `M5_ContRL_PPO` | 48 | **35.68%** | 105.5 | 733.4 | 0.485 | 0.096 | 681.7 | `True` |
| `U5_Coupled` | `M6_ResCoupled_RL` | 48 | **33.69%** | 73.8 | 512.3 | 0.471 | 0.069 | 456.9 | `True` |
