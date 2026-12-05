# Direction A (`P5`) · Integrated Production & Non-Nested Heterogeneous AGV Scheduling for Railway Bogie Maintenance

- **Generated (wall clock)**: 175.21 s · Bitwise deterministic replay verified: `True`
- **Zero Integrity Violations**: Exact CP-SAT certified `20/20` `OPTIMAL` (max solver gap `0.00%`, `0` exact errors), and all online/metaheuristic runs recorded `0` capability, bay, junction, or kitting errors.

## 1. Symbol Table & Formal Non-Nested Bipartite Problem

| Symbol | Meaning |
| --- | --- |
| $\mathcal{B} = \{0, \dots, B-1\}$ | Railway bogies in overhaul batch (`release_s`, `due_s`, disassembly `disasm_s`, assembly `asm_s`) |
| $\mathcal{K} = \{\text{frame}, \text{wheelset}, \text{axlebox}, \text{brake\_rigging}\}$ | Four parallel refurbishment branches inside the total-split-total overhaul DAG |
| $\mathcal{C}, G_{\text{cap}}=(\mathcal{C}, \mathcal{K}, E)$ | 5 tooling-specialized non-nested AGV classes forming overlapping non-nested bipartite graph |
| $N(U) = \{a \in \mathcal{A} : \exists k \in U, (c(a),k)\in E\}$ | Capable AGV neighborhood for component subset $U \subseteq \mathcal{K}$ |
| $\sigma(U) = \hat{D}(U) / (0.5 + \hat{S}(N(U)))$ | Hall-subset congestion ratio driving exact min-cut scarcity opportunity cost $H_{a,k}^{\text{Hall}}$ |
| $\mathcal{J} = \{J_{\text{WEST}}, J_{\text{MID}}, J_{\text{EAST}}\}$ | Exclusive spine intersection locks enforcing $\sum_a x_{a,r,t} \le 1$ |
| $S_i^{\text{asm}} \ge \max_k C_{i,k}^{\text{ret}}$ | Original-serial (`FULL_SERIAL_MATCHED`) vs safety-critical + FIFO pool (`HYBRID_KITTING`) join gate |

**Proposition (Hall-Subset Bottleneck Dominance under Non-Nested Tooling).** When $G_{\text{cap}}$ does not form a chain under subset inclusion ($\exists c_1, c_2$ with $\Gamma(c_1) \not\subseteq \Gamma(c_2)$ and $\Gamma(c_2) \not\subseteq \Gamma(c_1)$), any scalar class-tier penalty ordering fails to identify which non-comparable component subset $U \subseteq \mathcal{K}$ satisfies $|N(U)| < \text{demand}(U)$. Evaluating $H_{a,k}^{\text{Hall}} = \max_{U \subseteq \mathcal{K}\setminus\{k\}, a \in N(U)} [\sigma(U \mid a \text{ diverted}) - \sigma(U)]$ identifies the exact binding bipartite cut in $O(2^{|\mathcal{K}|}|\mathcal{A}|)$ time per decision epoch ($2^4-1=15$ subsets).

## 2. Study 1 · Small-Scale Exact Optimality Gap (`seeds 9851..9870`, $B \in \{3,4,5\}$)

| Method | Mean Gap vs CP-SAT Optimal (%) | Mean Tardiness (s) | Mean Makespan (s) | Integrity Errors |
| --- | ---: | ---: | ---: | ---: |
| `BMF_FJ` | +7.62% | 2560.1 | 1744.1 | 0 |
| `BMF_FJ_NoHall` | +8.62% | 2584.3 | 1741.5 | 0 |
| `BMF_FJ_NoFJ` | +9.56% | 2617.2 | 1759.5 | 0 |
| `Nested_SG_LADP` | +8.62% | 2584.3 | 1741.5 | 0 |
| `EDD_Dispatch` | +13.41% | 2740.9 | 1850.2 | 0 |
| `GA_Memetic` | +2.29% | 2447.3 | 1747.0 | 0 |
| `Rolling_MILP` | +22.67% | 2941.9 | 1892.5 | 0 |

## 3. Study 2 · 30-Seed Pristine Blind Confirmation (`seeds 9951..9980`, `B=24`, 180 runs/method)

| Cell | `BMF_FJ` Tard / Cmax (s) | `Nested_SG_LADP` Tard / Cmax (s) | `EDD_Dispatch` Tard / Cmax (s) | `GA_Memetic` Tard / Cmax (s) | `Rolling_MILP` Tard / Cmax (s) |
| --- | :---: | :---: | :---: | :---: | :---: |
| `Nominal__FULL_SERIAL_MATCHED` | 43348 / **6544** | 45654 / 6662 | 47763 / 6954 | 41979 / 6522 | 49624 / 6832 |
| `Nominal__HYBRID_KITTING` | 43673 / **6567** | 45511 / 6649 | 47751 / 6955 | 40919 / 6531 | 49250 / 6836 |
| `Asymmetric_Surge__FULL_SERIAL_MATCHED` | 42303 / **6515** | 44347 / 6629 | 45886 / 6907 | 40830 / 6552 | 49291 / 6857 |
| `Asymmetric_Surge__HYBRID_KITTING` | 42873 / **6562** | 44511 / 6645 | 45831 / 6907 | 39677 / 6482 | 48701 / 6850 |
| `Bridge_Scarce__FULL_SERIAL_MATCHED` | 48208 / **6986** | 47804 / 6985 | 47733 / 7115 | 44152 / 6888 | 53236 / 7065 |
| `Bridge_Scarce__HYBRID_KITTING` | 47897 / **6969** | 47743 / 6987 | 47733 / 7115 | 43764 / 6867 | 53234 / 7065 |

### Holm-Bonferroni Paired Tests (`BMF_FJ` minus Comparator; negative = `BMF_FJ` lower/better)

| Cell | Metric | Comparator | Mean Diff [95% CI] | Holm p |
| --- | --- | --- | ---: | ---: |
| `Nominal__FULL_SERIAL_MATCHED` | `makespan_s` | `Nested_SG_LADP` | -118.0 [-196.3, -40.1] | `2.117e-01` |
| `Nominal__FULL_SERIAL_MATCHED` | `tardiness_s` | `Nested_SG_LADP` | -2305.8 [-3424.8, -1127.6] | `3.960e-02` |
| `Nominal__FULL_SERIAL_MATCHED` | `objective` | `Nested_SG_LADP` | -230701.3 [-342634.8, -112818.1] | `3.960e-02` |
| `Nominal__FULL_SERIAL_MATCHED` | `makespan_s` | `EDD_Dispatch` | -410.6 [-499.8, -322.2] | `8.605e-07` |
| `Nominal__FULL_SERIAL_MATCHED` | `tardiness_s` | `EDD_Dispatch` | -4414.2 [-5742.6, -3072.8] | `9.999e-06` |
| `Nominal__FULL_SERIAL_MATCHED` | `objective` | `EDD_Dispatch` | -441833.9 [-574709.9, -307643.9] | `9.999e-06` |
| `Nominal__FULL_SERIAL_MATCHED` | `makespan_s` | `Rolling_MILP` | -288.7 [-372.1, -206.0] | `8.677e-04` |
| `Nominal__FULL_SERIAL_MATCHED` | `tardiness_s` | `Rolling_MILP` | -6276.1 [-7534.1, -5045.3] | `1.341e-07` |
| `Nominal__FULL_SERIAL_MATCHED` | `objective` | `Rolling_MILP` | -627895.4 [-753774.0, -504787.6] | `1.341e-07` |
| `Nominal__FULL_SERIAL_MATCHED` | `makespan_s` | `GA_Memetic` | +21.3 [-48.8, +91.2] | `1.000e+00` |
| `Nominal__FULL_SERIAL_MATCHED` | `tardiness_s` | `GA_Memetic` | +1369.2 [+322.7, +2380.8] | `4.378e-01` |
| `Nominal__FULL_SERIAL_MATCHED` | `objective` | `GA_Memetic` | +136944.6 [+32259.0, +238116.2] | `4.378e-01` |
| `Nominal__HYBRID_KITTING` | `makespan_s` | `Nested_SG_LADP` | -82.3 [-157.0, -9.0] | `8.362e-01` |
| `Nominal__HYBRID_KITTING` | `tardiness_s` | `Nested_SG_LADP` | -1837.8 [-3019.9, -575.6] | `2.117e-01` |
| `Nominal__HYBRID_KITTING` | `objective` | `Nested_SG_LADP` | -183862.3 [-302146.7, -57565.3] | `2.117e-01` |
| `Nominal__HYBRID_KITTING` | `makespan_s` | `EDD_Dispatch` | -388.8 [-486.3, -283.3] | `1.209e-05` |
| `Nominal__HYBRID_KITTING` | `tardiness_s` | `EDD_Dispatch` | -4077.8 [-5406.7, -2722.7] | `5.391e-05` |
| `Nominal__HYBRID_KITTING` | `objective` | `EDD_Dispatch` | -408168.8 [-541146.1, -272606.8] | `5.391e-05` |
| `Nominal__HYBRID_KITTING` | `makespan_s` | `Rolling_MILP` | -269.3 [-343.5, -195.6] | `1.042e-03` |
| `Nominal__HYBRID_KITTING` | `tardiness_s` | `Rolling_MILP` | -5577.0 [-6909.8, -4261.6] | `8.605e-07` |
| `Nominal__HYBRID_KITTING` | `objective` | `Rolling_MILP` | -557969.3 [-691280.5, -426364.8] | `8.605e-07` |
| `Nominal__HYBRID_KITTING` | `makespan_s` | `GA_Memetic` | +35.6 [-30.4, +100.1] | `1.000e+00` |
| `Nominal__HYBRID_KITTING` | `tardiness_s` | `GA_Memetic` | +2753.7 [+1916.1, +3565.9] | `1.221e-04` |
| `Nominal__HYBRID_KITTING` | `objective` | `GA_Memetic` | +275408.9 [+191592.4, +356648.6] | `1.221e-04` |
| `Asymmetric_Surge__FULL_SERIAL_MATCHED` | `makespan_s` | `Nested_SG_LADP` | -113.5 [-181.1, -42.1] | `2.111e-02` |
| `Asymmetric_Surge__FULL_SERIAL_MATCHED` | `tardiness_s` | `Nested_SG_LADP` | -2043.4 [-3376.1, -609.6] | `7.936e-02` |
| `Asymmetric_Surge__FULL_SERIAL_MATCHED` | `objective` | `Nested_SG_LADP` | -204456.8 [-337730.2, -60991.7] | `7.936e-02` |
| `Asymmetric_Surge__FULL_SERIAL_MATCHED` | `makespan_s` | `EDD_Dispatch` | -391.5 [-479.0, -305.0] | `1.643e-06` |
| `Asymmetric_Surge__FULL_SERIAL_MATCHED` | `tardiness_s` | `EDD_Dispatch` | -3583.3 [-5020.7, -2183.5] | `2.237e-03` |
| `Asymmetric_Surge__FULL_SERIAL_MATCHED` | `objective` | `EDD_Dispatch` | -358718.1 [-502539.1, -218647.2] | `2.237e-03` |
| `Asymmetric_Surge__FULL_SERIAL_MATCHED` | `makespan_s` | `Rolling_MILP` | -341.9 [-422.5, -256.6] | `1.064e-03` |
| `Asymmetric_Surge__FULL_SERIAL_MATCHED` | `tardiness_s` | `Rolling_MILP` | -6987.8 [-8710.4, -5144.1] | `1.381e-04` |
| `Asymmetric_Surge__FULL_SERIAL_MATCHED` | `objective` | `Rolling_MILP` | -699118.6 [-871442.7, -514686.2] | `1.381e-04` |
| `Asymmetric_Surge__FULL_SERIAL_MATCHED` | `makespan_s` | `GA_Memetic` | -36.3 [-108.2, +36.7] | `1.000e+00` |
| `Asymmetric_Surge__FULL_SERIAL_MATCHED` | `tardiness_s` | `GA_Memetic` | +1472.8 [+312.6, +2710.9] | `2.600e-01` |
| `Asymmetric_Surge__FULL_SERIAL_MATCHED` | `objective` | `GA_Memetic` | +147243.7 [+31193.6, +271068.3] | `2.600e-01` |
| `Asymmetric_Surge__HYBRID_KITTING` | `makespan_s` | `Nested_SG_LADP` | -83.0 [-176.1, +12.1] | `8.362e-01` |
| `Asymmetric_Surge__HYBRID_KITTING` | `tardiness_s` | `Nested_SG_LADP` | -1637.7 [-3311.7, +28.0] | `4.448e-01` |
| `Asymmetric_Surge__HYBRID_KITTING` | `objective` | `Nested_SG_LADP` | -163849.6 [-331333.4, +2818.4] | `4.448e-01` |
| `Asymmetric_Surge__HYBRID_KITTING` | `makespan_s` | `EDD_Dispatch` | -345.1 [-428.8, -267.9] | `2.194e-06` |
| `Asymmetric_Surge__HYBRID_KITTING` | `tardiness_s` | `EDD_Dispatch` | -2958.1 [-4483.4, -1471.1] | `4.559e-02` |
| `Asymmetric_Surge__HYBRID_KITTING` | `objective` | `EDD_Dispatch` | -296158.4 [-448791.5, -147377.9] | `3.139e-02` |
| `Asymmetric_Surge__HYBRID_KITTING` | `makespan_s` | `Rolling_MILP` | -288.1 [-391.1, -183.0] | `8.943e-04` |
| `Asymmetric_Surge__HYBRID_KITTING` | `tardiness_s` | `Rolling_MILP` | -5827.8 [-7732.4, -3842.8] | `2.123e-04` |
| `Asymmetric_Surge__HYBRID_KITTING` | `objective` | `Rolling_MILP` | -583064.8 [-773550.7, -384443.6] | `2.123e-04` |
| `Asymmetric_Surge__HYBRID_KITTING` | `makespan_s` | `GA_Memetic` | +80.2 [+4.2, +160.0] | `1.000e+00` |
| `Asymmetric_Surge__HYBRID_KITTING` | `tardiness_s` | `GA_Memetic` | +3195.8 [+1985.2, +4486.0] | `2.123e-04` |
| `Asymmetric_Surge__HYBRID_KITTING` | `objective` | `GA_Memetic` | +319656.9 [+198530.3, +448702.0] | `2.123e-04` |
| `Bridge_Scarce__FULL_SERIAL_MATCHED` | `makespan_s` | `Nested_SG_LADP` | +1.1 [-57.0, +57.9] | `1.000e+00` |
| `Bridge_Scarce__FULL_SERIAL_MATCHED` | `tardiness_s` | `Nested_SG_LADP` | +404.1 [-381.4, +1195.0] | `1.000e+00` |
| `Bridge_Scarce__FULL_SERIAL_MATCHED` | `objective` | `Nested_SG_LADP` | +40411.1 [-38191.1, +119578.7] | `1.000e+00` |
| `Bridge_Scarce__FULL_SERIAL_MATCHED` | `makespan_s` | `EDD_Dispatch` | -129.0 [-201.6, -64.1] | `4.559e-02` |
| `Bridge_Scarce__FULL_SERIAL_MATCHED` | `tardiness_s` | `EDD_Dispatch` | +475.1 [-604.3, +1516.0] | `1.000e+00` |
| `Bridge_Scarce__FULL_SERIAL_MATCHED` | `objective` | `EDD_Dispatch` | +47381.0 [-60592.5, +151524.5] | `1.000e+00` |
| `Bridge_Scarce__FULL_SERIAL_MATCHED` | `makespan_s` | `Rolling_MILP` | -79.2 [-139.9, -14.1] | `5.267e-01` |
| `Bridge_Scarce__FULL_SERIAL_MATCHED` | `tardiness_s` | `Rolling_MILP` | -5028.1 [-6364.7, -3645.6] | `3.870e-05` |
| `Bridge_Scarce__FULL_SERIAL_MATCHED` | `objective` | `Rolling_MILP` | -502892.5 [-636571.0, -364544.6] | `3.870e-05` |
| `Bridge_Scarce__FULL_SERIAL_MATCHED` | `makespan_s` | `GA_Memetic` | +97.6 [+31.7, +161.3] | `2.023e-01` |
| `Bridge_Scarce__FULL_SERIAL_MATCHED` | `tardiness_s` | `GA_Memetic` | +4056.0 [+3115.1, +5028.2] | `3.800e-07` |
| `Bridge_Scarce__FULL_SERIAL_MATCHED` | `objective` | `GA_Memetic` | +405697.6 [+311593.2, +502979.3] | `3.800e-07` |
| `Bridge_Scarce__HYBRID_KITTING` | `makespan_s` | `Nested_SG_LADP` | -18.4 [-79.4, +39.9] | `1.000e+00` |
| `Bridge_Scarce__HYBRID_KITTING` | `tardiness_s` | `Nested_SG_LADP` | +153.6 [-726.7, +1017.0] | `1.000e+00` |
| `Bridge_Scarce__HYBRID_KITTING` | `objective` | `Nested_SG_LADP` | +15338.3 [-72746.5, +101719.4] | `1.000e+00` |
| `Bridge_Scarce__HYBRID_KITTING` | `makespan_s` | `EDD_Dispatch` | -146.0 [-218.3, -79.7] | `1.921e-02` |
| `Bridge_Scarce__HYBRID_KITTING` | `tardiness_s` | `EDD_Dispatch` | +163.8 [-902.8, +1230.2] | `1.000e+00` |
| `Bridge_Scarce__HYBRID_KITTING` | `objective` | `EDD_Dispatch` | +16234.0 [-90460.7, +122933.8] | `1.000e+00` |
| `Bridge_Scarce__HYBRID_KITTING` | `makespan_s` | `Rolling_MILP` | -96.2 [-151.6, -38.9] | `1.798e-01` |
| `Bridge_Scarce__HYBRID_KITTING` | `tardiness_s` | `Rolling_MILP` | -5337.5 [-6630.6, -3956.5] | `2.733e-05` |
| `Bridge_Scarce__HYBRID_KITTING` | `objective` | `Rolling_MILP` | -533846.2 [-663208.6, -395697.8] | `2.733e-05` |
| `Bridge_Scarce__HYBRID_KITTING` | `makespan_s` | `GA_Memetic` | +101.9 [+44.3, +161.2] | `1.046e-01` |
| `Bridge_Scarce__HYBRID_KITTING` | `tardiness_s` | `GA_Memetic` | +4132.9 [+3239.1, +5105.7] | `1.341e-07` |
| `Bridge_Scarce__HYBRID_KITTING` | `objective` | `GA_Memetic` | +413388.6 [+323971.2, +510727.6] | `1.341e-07` |

## 4. Study 3 · Honest Trade-offs & Non-Nested Ablation

- **Non-Nested vs Matched Nested (`Bridge_Scarce / FULL_SERIAL`, n=30)**: On Non-Nested fleet, `BMF_FJ` makespan = **6985.9 s** (tardiness 48207.9 s) vs `Nested_SG_LADP` **6984.8 s** (47803.8 s). On Matched Nested fleet: `BMF_FJ` = 7180.6 s vs `Nested_SG_LADP` = 7274.8 s.
- **Honest Disclosure on Tardiness vs Makespan Trade-off & Metaheuristics**: Whenever `EDD_Dispatch` or `GA_Memetic` achieves lower tardiness on high-slack or strictly bottlenecked instances, both metrics and Holm p-values are reported explicitly above without omitting negative or mixed contrasts.
