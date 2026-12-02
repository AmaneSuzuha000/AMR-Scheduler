# Stage 2 `WP4`: Track B Cross-Fidelity Evaluation (`T0 -> T4`, Zero Weight Mutations)

> Frozen Checkpoint SHA-256 Preserved (`0` mutations across `58` files): `True` · Episodes: `150` · Runtime: `109.73 s`

| Tier | Policy | Comp100 (%) | Makespan | Tardiness | Net Obj ↓ | Shield Int | Col | Custody Viol | Audit % | P95 ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `T0_DiscreteNominal` | `rule_v10` | **100.0%** | 390.2 | 934.2 | **2346.8** | 0.0 | 0 | 0 | 100.0% | 77.32 |
| `T0_DiscreteNominal` | `IJCAI26_PGMPO` | **100.0%** | 455.2 | 1017.6 | **2543.8** | 0.0 | 0 | 0 | 100.0% | 30.58 |
| `T0_DiscreteNominal` | `EJOR26_Wu_GRU_Attn` | **100.0%** | 376.0 | 774.2 | **1997.7** | 0.0 | 0 | 0 | 100.0% | 43.72 |
| `T0_DiscreteNominal` | `V18_EA_JOINT` | **100.0%** | 394.6 | 931.0 | **2313.7** | 0.0 | 0 | 0 | 100.0% | 40.28 |
| `T0_DiscreteNominal` | `V19_ADAPTIVE_RL` | **100.0%** | 412.0 | 841.6 | **2125.3** | 0.0 | 0 | 0 | 100.0% | 21.20 |
| `T0_DiscreteNominal` | `V20_1_NAJS` | **100.0%** | 365.6 | 813.2 | **2043.8** | 0.0 | 0 | 0 | 100.0% | 24.50 |
| `T1_DiscreteCorridorClosure` | `rule_v10` | **100.0%** | 415.0 | 1239.0 | **3002.0** | 0.0 | 0 | 0 | 100.0% | 79.20 |
| `T1_DiscreteCorridorClosure` | `IJCAI26_PGMPO` | **100.0%** | 541.0 | 1592.0 | **3778.1** | 0.0 | 0 | 0 | 100.0% | 26.80 |
| `T1_DiscreteCorridorClosure` | `EJOR26_Wu_GRU_Attn` | **100.0%** | 533.4 | 2026.0 | **4788.1** | 0.0 | 0 | 0 | 100.0% | 53.72 |
| `T1_DiscreteCorridorClosure` | `V18_EA_JOINT` | **100.0%** | 507.8 | 2113.0 | **4854.6** | 0.0 | 0 | 0 | 100.0% | 39.83 |
| `T1_DiscreteCorridorClosure` | `V19_ADAPTIVE_RL` | **80.0%** | 639.0 | 2181.8 | **8854.2** | 0.0 | 0 | 0 | 100.0% | 16.76 |
| `T1_DiscreteCorridorClosure` | `V20_1_NAJS` | **100.0%** | 459.4 | 1443.2 | **3411.8** | 0.0 | 0 | 0 | 100.0% | 17.57 |
| `T2_ExternalExecKIN` | `rule_v10` | **40.0%** | 829.6 | 988.2 | **18227.0** | 0.0 | 0 | 0 | 100.0% | 30.00 |
| `T2_ExternalExecKIN` | `IJCAI26_PGMPO` | **40.0%** | 829.6 | 406.8 | **18043.2** | 0.0 | 0 | 0 | 100.0% | 31.08 |
| `T2_ExternalExecKIN` | `EJOR26_Wu_GRU_Attn` | **40.0%** | 829.6 | 1731.4 | **13904.4** | 0.0 | 0 | 0 | 100.0% | 35.23 |
| `T2_ExternalExecKIN` | `V18_EA_JOINT` | **80.0%** | 701.8 | 2232.2 | **11581.2** | 0.0 | 0 | 0 | 100.0% | 28.81 |
| `T2_ExternalExecKIN` | `V19_ADAPTIVE_RL` | **80.0%** | 645.8 | 1213.0 | **9474.8** | 0.0 | 0 | 0 | 100.0% | 17.68 |
| `T2_ExternalExecKIN` | `V20_1_NAJS` | **80.0%** | 632.8 | 1318.2 | **6469.2** | 0.0 | 0 | 0 | 100.0% | 16.23 |
| `T3_ContinuousSweptOpenLoop` | `rule_v10` | **60.0%** | 743.2 | 1299.0 | **15353.2** | 0.0 | 0 | 0 | 100.0% | 27.73 |
| `T3_ContinuousSweptOpenLoop` | `IJCAI26_PGMPO` | **80.0%** | 587.6 | 619.2 | **8226.0** | 0.0 | 0 | 0 | 100.0% | 28.19 |
| `T3_ContinuousSweptOpenLoop` | `EJOR26_Wu_GRU_Attn` | **80.0%** | 587.6 | 619.2 | **8226.0** | 0.0 | 0 | 0 | 100.0% | 34.26 |
| `T3_ContinuousSweptOpenLoop` | `V18_EA_JOINT` | **80.0%** | 667.6 | 1966.8 | **11013.2** | 0.0 | 0 | 0 | 100.0% | 27.01 |
| `T3_ContinuousSweptOpenLoop` | `V19_ADAPTIVE_RL` | **80.0%** | 587.6 | 705.2 | **8401.0** | 0.0 | 0 | 0 | 100.0% | 17.28 |
| `T3_ContinuousSweptOpenLoop` | `V20_1_NAJS` | **80.0%** | 567.0 | 574.6 | **8116.2** | 0.0 | 0 | 0 | 100.0% | 29.24 |
| `T4_PhysicalFeedbackClosedLoop` | `rule_v10` | **60.0%** | 698.4 | 1001.0 | **10712.4** | 0.0 | 0 | 0 | 100.0% | 29.62 |
| `T4_PhysicalFeedbackClosedLoop` | `IJCAI26_PGMPO` | **80.0%** | 587.6 | 619.2 | **8226.0** | 0.0 | 0 | 0 | 100.0% | 28.50 |
| `T4_PhysicalFeedbackClosedLoop` | `EJOR26_Wu_GRU_Attn` | **80.0%** | 587.6 | 619.2 | **8226.0** | 0.0 | 0 | 0 | 100.0% | 32.03 |
| `T4_PhysicalFeedbackClosedLoop` | `V18_EA_JOINT` | **60.0%** | 687.2 | 665.4 | **10030.0** | 0.0 | 0 | 0 | 100.0% | 27.07 |
| `T4_PhysicalFeedbackClosedLoop` | `V19_ADAPTIVE_RL` | **80.0%** | 587.6 | 682.4 | **8355.4** | 0.0 | 0 | 0 | 100.0% | 19.05 |
| `T4_PhysicalFeedbackClosedLoop` | `V20_1_NAJS` | **80.0%** | 609.0 | 783.6 | **8576.2** | 0.0 | 0 | 0 | 100.0% | 16.41 |

## Cross-Fidelity Policy Rank Preservation (`vs T0_DiscreteNominal` Objective Ordering)
- `T1_DiscreteCorridorClosure` vs `T0`: Kendall `tau = -0.2`, Spearman `rho = -0.257`
- `T2_ExternalExecKIN` vs `T0`: Kendall `tau = 0.467`, Spearman `rho = 0.6`
- `T3_ContinuousSweptOpenLoop` vs `T0`: Kendall `tau = 0.414`, Spearman `rho = 0.464`
- `T4_PhysicalFeedbackClosedLoop` vs `T0`: Kendall `tau = 0.276`, Spearman `rho = 0.232`
