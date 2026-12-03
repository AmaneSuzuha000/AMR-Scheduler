# W3 · RF-MARS 异构能力稀缺定价与四分支配齐派单

参数化 F1 仿真，未做现场标定。OOD 主试验为 7 个策略和 1 个 Oracle 参考，另有 4 个机制消融。三张地图各 10 个种子，合计 360 轮。三项范式差异按预设的 12 项主检验共同做 Holm 校正。

### OOD 结论

| 指标 | 七个实用策略中均值最优 | 全部八臂中均值最优 |
|---|---|---|
| ≤3 h 达标率（百分点） | MesoTE_Compat, OR_ScarcityKitting_Shadow, DFL_Counterfactual_Value（91.111111） | MesoTE_Compat, OR_ScarcityKitting_Shadow, DFL_Counterfactual_Value（91.111111） |
| 配齐等待（分钟） | DFL_Counterfactual_Value（48.120424） | DFL_Counterfactual_Value（48.120424） |
| 24 h 完工（辆） | Nearest_Compat, EDF_Compat, CriticalPath_Kitting, MesoTE_Compat, OR_ScarcityKitting_Shadow, DFL_Counterfactual_Value, RL01_ValueGuided_Dispatch（72.000000） | Nearest_Compat, EDF_Compat, CriticalPath_Kitting, MesoTE_Compat, OR_ScarcityKitting_Shadow, DFL_Counterfactual_Value, RL01_ValueGuided_Dispatch, Lookahead_ScarcityKitting_Oracle（72.000000） |
| Heavy 错配（百分点） | DFL_Counterfactual_Value（2.072176） | Lookahead_ScarcityKitting_Oracle（2.048488） |

- **三小时达标率。** OR_ScarcityKitting_Shadow 的样本均值占优（RL01_ValueGuided_Dispatch 减 OR_ScarcityKitting_Shadow -0.278 [-0.463, -0.093]，Holm p=0.500000，未通过 Holm 0.05 阈值）。DFL_Counterfactual_Value 的样本均值占优（RL01_ValueGuided_Dispatch 减 DFL_Counterfactual_Value -0.278 [-0.556, +0.000]，Holm p=1.000000，未通过 Holm 0.05 阈值）。
- **配齐等待。** RL01_ValueGuided_Dispatch 的样本均值占优（RL01_ValueGuided_Dispatch 减 OR_ScarcityKitting_Shadow -0.126 [-0.758, +0.455]，Holm p=1.000000，未通过 Holm 0.05 阈值）。DFL_Counterfactual_Value 的样本均值占优（RL01_ValueGuided_Dispatch 减 DFL_Counterfactual_Value +0.748 [+0.290, +1.158]，Holm p=0.136719，未通过 Holm 0.05 阈值）。
- **吞吐与 Heavy 错配。** RL01_ValueGuided_Dispatch 与 OR_ScarcityKitting_Shadow 均值持平（RL01_ValueGuided_Dispatch 减 OR_ScarcityKitting_Shadow +0.000 [+0.000, +0.000]，Holm p=1.000000，未通过 Holm 0.05 阈值）。RL01_ValueGuided_Dispatch 与 DFL_Counterfactual_Value 均值持平（RL01_ValueGuided_Dispatch 减 DFL_Counterfactual_Value +0.000 [+0.000, +0.000]，Holm p=1.000000，未通过 Holm 0.05 阈值）。OR_ScarcityKitting_Shadow 的样本均值占优（RL01_ValueGuided_Dispatch 减 OR_ScarcityKitting_Shadow +0.240 [+0.076, +0.409]，Holm p=0.333984，未通过 Holm 0.05 阈值）。DFL_Counterfactual_Value 的样本均值占优（RL01_ValueGuided_Dispatch 减 DFL_Counterfactual_Value +0.350 [+0.196, +0.512]，Holm p=0.042969，通过 Holm 0.05 阈值）。

## 1. 问题与隔离

Heavy 能承接四种部件，Medium 能承接轮轴、钩缓和制动阀，Light 只承接制动阀。转向架只能由 Heavy 承运。验证稀缺车型的跨级占用是否推迟转向架、轮轴派单，以及四个回送分支的最大返回时刻是否能由派单策略降低。先完成 DEV 的基线与 Oracle 对照，再审计同状态可控性、训练两个价值模型和写入冻结权重，随后构造 OOD 仿真。

- DEV 为 Workshop-A、Workshop-C，种子 2001–2010。OOD 为 Workshop-D、Workshop-E、MAP01_v2，种子 3001–3010。Workshop-D 保留分线工位，Workshop-E 保留随机封锁，MAP01_v2 使用 W2 原有扩容适配。密封种子未使用。
- 每轮 24 h，按 W2 默认分布释放六批共 72 辆货车。车队为 3 Heavy、6 Medium、3 Light。每批另加入 24 笔背景运输，含 3 笔转向架、8 笔轮轴、5 笔钩缓、8 笔制动阀，分两批在到车批次后 35–155 s 和 630–750 s 到达。同种子的外生任务和同地图封锁在各臂共享。背景运输计入竞争与活性，整车 KPI 按 72 辆货车统计。
- 三小时达标率以到期的所有 72 辆为分母，超期及届末未完工均计为失败。日吞吐为 24 h 内完工辆数，业务目标为至少 50 辆。配齐等待沿用 W2 定义，即首件回送到组装开始的时间，含首件至第四件的等件时间及组装排队。只有实际开始组装的货车纳入等待均值。
- Heavy 错配主指标按秒累计。分子为存在已释放且未派单的转向架任务时，Heavy 正在执行低级运输的 AGV·秒。分母为 Heavy 执行全部运输的 AGV·秒，按离开暂存至回库计，含装卸和回空。另保存派单瞬间重叠次数、替代派单总数、转向架排队暴露。

## 2. 确定性基线与共用安全层

- `Nearest_Compat` 按候选 AGV 到提货点的最短行驶时间贪心。`EDF_Compat` 按整车到期时间优先，再按提货距离贪心。`CriticalPath_Kitting` 根据四分支返回时间估算边际瓶颈，优先匹配已回齐件数较多且预计最早配齐的货车的瓶颈任务。
- `MesoTE_Compat` 将 MesoTE-Flow 的凸拥堵势、边际路价和重定价匹配移植到 RF-MARS。将行程投影到物理资源 × 120 s 时间桶，展望 720 s。用已承诺预约与当前封锁估计固定负荷，再对首轮匹配负荷做一次阻尼重定价，在两轮候选中选择更高的拥堵调整后目标值。共享 RF-MARS 的最短路和预约冲突备选路，派单路价作用于匹配。
- 所有候选先经过能力约束和可达性过滤。所有策略通过同一个 RF-MARS 全程预约、资源占用审计和四件回送前置检查。道路预约执行层沿用 W2 的封锁日历，所有臂共用。派单层只读取已承诺占用与已发生封锁。

## 3. 训练前 Oracle 头寸

Oracle 读取未来 480 s 的能力需求，含在制和已排队工序可确定的完成时刻与背景释放，并用相同的四分支边际价值参与匹配。可选择让 Heavy 或 Medium 暂留以等待即将释放的转向架或轮轴类任务。下表为该有信息策略减对应基线的逐种子精确实测差再取均值，括号内为 95% 配对自举区间。它是有界前视参照策略。全日全局最优仍未知。数学上界保留准确的 FIFO 拆解和各转向架工艺湾的单机容量，依据空载车预置、无资源争用的最短运输时间推得工序释放时刻及最迟完工时刻。对各湾按时间窗重叠分组，用子集动态规划逐组精确求松弛问题最多能准时处理的货车数。完工上界沿用 W2 临界路径松弛，等待与错配用零下界。

| 范围 | 基线 | 达标率 pp | 配齐等待 min | 完工辆数 | 错配 pp |
|---|---|---:|---:|---:|---:|
| DEV pooled | CriticalPath_Kitting | +0.556 [-0.139, +1.250] | -0.643 [-1.344, +0.031] | +0.000 [+0.000, +0.000] | -3.149 [-3.766, -2.427] |
| DEV pooled | MesoTE_Compat | -0.556 [-1.250, +0.139] | -2.124 [-2.867, -1.311] | +0.000 [+0.000, +0.000] | -4.441 [-4.870, -4.010] |
| DEV Workshop-A | CriticalPath_Kitting | +0.417 [-0.556, +1.667] | -0.845 [-1.767, +0.087] | +0.000 [+0.000, +0.000] | -3.144 [-3.971, -2.182] |
| DEV Workshop-A | MesoTE_Compat | -0.417 [-1.250, +0.278] | -2.565 [-3.729, -1.287] | +0.000 [+0.000, +0.000] | -4.485 [-5.059, -3.809] |
| DEV Workshop-C | CriticalPath_Kitting | +0.694 [-0.139, +1.528] | -0.441 [-1.301, +0.405] | +0.000 [+0.000, +0.000] | -3.153 [-3.748, -2.462] |
| DEV Workshop-C | MesoTE_Compat | -0.694 [-1.528, +0.139] | -1.683 [-2.556, -0.870] | +0.000 [+0.000, +0.000] | -4.397 [-4.970, -3.790] |
| DEV 合并数学界减基线 | CriticalPath_Kitting | +11.875 [+11.042, +12.639] | -67.659 [-68.609, -66.731] | +0.000 [+0.000, +0.000] | -5.919 [-6.399, -5.332] |
| DEV 合并数学界减基线 | MesoTE_Compat | +10.764 [+10.069, +11.319] | -69.140 [-70.109, -68.061] | +0.000 [+0.000, +0.000] | -7.212 [-7.543, -6.886] |

训练前完成 100 轮确定性仿真。每种子差和阶段提交摘要已保存在 JSON。

## 4. 可控性审计与解析定价

令 c 为当前车辆类别，任务的最低可承运类别来自能力矩阵。以该类专属待派队列、途中车辆的剩余忙期、预计落在候选行程内的工序释放、可用空闲车辆和预计归队车辆构造归一化短缺量 q。跨级承运价格用凸势的离散边际 `π_c = λ_c ([q + 1/n_c]_+² − [q]_+²)`，Heavy、Medium 的 λ 分别为 2050、1750，`n_c` 为该类车数。在线 OR 基于工序已知开工时刻和标称驻留预测管线，不读取未完成工序的真实采样时长。

对货车 i 的候选分支 k，`μ_ik ∝ max(T_k + d, max_{j≠k}T_j) − max(T_k, max_{j≠k}T_j)`。T 用当前队列、在途预约与标称服务估计，d 随同类队列增加，再按已回件数和时限松弛加权。匹配效用共享拥堵、车程、年龄及时限项，OR 加 `1.30 μ` 并扣 `π`，虚拟列允许暂留，有剩余可行配对时 120 s 后复核。长等待获得年龄加权。

| 范围 | OR 有效批次 | 有可行替代 | Heavy 可同时选转向架和低级任务 | 去稀缺价改变配对 | 去配齐值改变配对 | 两项同时去除改变配对 | OR 暂留批次 |
|---|---:|---:|---:|---:|---:|---:|---:|
| DEV 合并 | 13300 | 7253 | 1245 | 364 | 1033 | 1464 | 65 |
| OOD 合并 | 20664 | 11898 | 2657 | 1518 | 2622 | 4280 | 316 |
| Workshop-D | 6938 | 4107 | 992 | 853 | 1135 | 2062 | 122 |
| Workshop-E | 6694 | 3590 | 664 | 182 | 482 | 706 | 42 |
| MAP01_v2 | 7032 | 4201 | 1001 | 483 | 1005 | 1512 | 152 |

同状态比较固定队列、可用车辆与已有预约。改变配对的计数衡量可控性，跨全天效果由第 7 节的独立运行消融估计。

## 5. 两类价值模型

- **DFL_Counterfactual_Value。** 在 DEV 的 OR 轨迹有竞争的决定点抽取候选边。从同一状态复制两份真实 RF-MARS 仿真，分别强制执行该边或禁止当前批次派发该任务，其余配对重新求解，后续共用 OR。标签为禁派与强制的第四件到达时间差，两条支路均截断为 60 min。带岭惩罚的线性模型学习候选边标签，预测经固定裁剪后加入同一匹配器，冻结时使用全部 DEV。
- 反事实样本 226 条，正增益 39 条、负增益 35 条。两支均截断 135 条，强制支路截断 148 条，禁派支路截断 149 条。以种子为簇留一验证的 MAE 为 90.191 s，训练折常数均值参照为 84.341 s。
- **RL01_ValueGuided_Dispatch。** 在同一可行候选内添加固定 Gumbel 探索，执行 DEV 动作轨迹。过渡奖励逐时段积算未配齐车数、首件后未配齐、逾期占用，并奖励完工和按时完工。以实时折扣 `exp(−Δt/2400)` 和 `γ=0.98` 回推 8 步 TD，两个阶段各从 20 条模拟轨迹拟合线性后决策价值。匹配使用 `Q=r + γ V(s⁺)`，即时回报 r 为解析匹配效用及道路拥堵势，V 的动作项为所选候选边的特征和除以车队规模。保留同一 MesoTE 两轮近似搜索和解析 OR 先验。
- 两轮实际采集 13798、13805 个决策转移。第二轮对当轮训练目标的 RMSE 从 0.4147 到 0.1720。状态共有信号和候选边权重随模型与采集轨迹摘要保存。

## 6. 冻结与统计约定

先写入包含两个权重向量、分割、代码哈希和阶段记录的冻结检查点，随后才实例化 OOD。冻结后先在 DEV 评价两个学习策略，再执行 OOD 主八臂和四项消融。评价期间固定探索关闭。预先固定负载、拓扑默认配置、目标和推断协议，比较三种方法使用全量四个业务指标。

合并指标先在同一个种子内等权平均三图，再对 10 个配对种子等权。分图仅使用各自 10 个种子。差值的 95% 置信区间由 10,000 次配对种子簇百分位自举生成。Wilcoxon 双侧精确检验舍弃零差值，以并列平均秩穷举所有非零种子的符号翻转。主检验每个范围为三组范式对照 × 四指标共同校正。其余主臂两两比较按指标校正，消融四组另按指标校正。分图推断作为描述性泛化诊断，完整统计见 JSON。同一范围内业务指标恰好同均值记为样本持平。未过 Holm 阈值的差异保留不确定性。

### 冻结后 DEV 范式参照

| 派单策略 | ≤3 h 达标率 % | 配齐等待 min | 24 h 完工 | Heavy 错配 % | P95 决策墙钟 ms |
|---|---:|---:|---:|---:|---:|
| OR_ScarcityKitting_Shadow | 72.153 | 66.904 | 72.000 | 3.002 | 0.736 |
| DFL_Counterfactual_Value | 72.361 | 65.954 | 72.000 | 2.676 | 0.814 |
| RL01_ValueGuided_Dispatch | 72.778 | 67.083 | 72.000 | 3.077 | 0.815 |

决策 P95 为有效批次的配对候选生成和策略求解耗时，含首次路径缓存填充，路权预约执行另计。使用 `perf_counter_ns` 记录 8 个进程并发环境下的墙钟 P95。Python 3.14.2，NumPy 2.4.5，SciPy 1.17.1，逻辑核数 32。

## 7. OOD 泛化与机制归因

### 合并及逐图结果

#### 三图合并

| 派单策略 | ≤3 h 达标率 % | 配齐等待 min | 24 h 完工 | Heavy 错配 % | P95 决策墙钟 ms |
|---|---:|---:|---:|---:|---:|
| Nearest_Compat | 85.231 | 72.121 | 72.000 | 15.867 | 0.194 |
| EDF_Compat | 90.926 | 57.529 | 72.000 | 12.915 | 0.206 |
| CriticalPath_Kitting | 90.833 | 52.607 | 72.000 | 6.431 | 0.312 |
| MesoTE_Compat | 91.111 | 59.883 | 72.000 | 9.355 | 0.875 |
| OR_ScarcityKitting_Shadow | 91.111 | 48.994 | 72.000 | 2.182 | 1.104 |
| DFL_Counterfactual_Value | 91.111 | 48.120 | 72.000 | 2.072 | 1.194 |
| RL01_ValueGuided_Dispatch | 90.833 | 48.868 | 72.000 | 2.422 | 1.181 |
| Lookahead_ScarcityKitting_Oracle | 91.019 | 48.729 | 72.000 | 2.048 | 1.127 |

#### Workshop-D

| 派单策略 | ≤3 h 达标率 % | 配齐等待 min | 24 h 完工 | Heavy 错配 % | P95 决策墙钟 ms |
|---|---:|---:|---:|---:|---:|
| Nearest_Compat | 96.528 | 72.420 | 72.000 | 19.765 | 0.285 |
| EDF_Compat | 100.000 | 57.903 | 72.000 | 12.221 | 0.315 |
| CriticalPath_Kitting | 100.000 | 48.560 | 72.000 | 5.666 | 0.430 |
| MesoTE_Compat | 100.000 | 66.790 | 72.000 | 14.463 | 1.009 |
| OR_ScarcityKitting_Shadow | 100.000 | 44.765 | 72.000 | 1.409 | 1.245 |
| DFL_Counterfactual_Value | 100.000 | 43.888 | 72.000 | 1.295 | 1.340 |
| RL01_ValueGuided_Dispatch | 100.000 | 44.102 | 72.000 | 1.530 | 1.309 |
| Lookahead_ScarcityKitting_Oracle | 100.000 | 44.372 | 72.000 | 1.129 | 1.261 |

#### Workshop-E

| 派单策略 | ≤3 h 达标率 % | 配齐等待 min | 24 h 完工 | Heavy 错配 % | P95 决策墙钟 ms |
|---|---:|---:|---:|---:|---:|
| Nearest_Compat | 67.639 | 76.540 | 72.000 | 9.984 | 0.079 |
| EDF_Compat | 72.778 | 65.481 | 72.000 | 10.559 | 0.079 |
| CriticalPath_Kitting | 72.500 | 66.807 | 72.000 | 5.705 | 0.149 |
| MesoTE_Compat | 73.333 | 68.495 | 72.000 | 7.564 | 0.643 |
| OR_ScarcityKitting_Shadow | 73.333 | 67.086 | 72.000 | 2.948 | 0.738 |
| DFL_Counterfactual_Value | 73.333 | 65.946 | 72.000 | 2.965 | 0.842 |
| RL01_ValueGuided_Dispatch | 72.500 | 67.382 | 72.000 | 3.211 | 0.848 |
| Lookahead_ScarcityKitting_Oracle | 73.056 | 66.536 | 72.000 | 2.736 | 0.761 |

#### MAP01_v2

| 派单策略 | ≤3 h 达标率 % | 配齐等待 min | 24 h 完工 | Heavy 错配 % | P95 决策墙钟 ms |
|---|---:|---:|---:|---:|---:|
| Nearest_Compat | 91.528 | 67.404 | 72.000 | 17.851 | 0.192 |
| EDF_Compat | 100.000 | 49.205 | 72.000 | 15.964 | 0.197 |
| CriticalPath_Kitting | 100.000 | 42.453 | 72.000 | 7.922 | 0.300 |
| MesoTE_Compat | 100.000 | 44.364 | 72.000 | 6.039 | 0.880 |
| OR_ScarcityKitting_Shadow | 100.000 | 35.132 | 72.000 | 2.188 | 1.094 |
| DFL_Counterfactual_Value | 100.000 | 34.527 | 72.000 | 1.957 | 1.181 |
| RL01_ValueGuided_Dispatch | 100.000 | 35.120 | 72.000 | 2.526 | 1.185 |
| Lookahead_ScarcityKitting_Oracle | 100.000 | 35.280 | 72.000 | 2.281 | 1.111 |

### 准时率和吞吐的失败边界

| 范围 | 转向架服务松弛的准时率上界 % | 全部八臂最优准时率 % |
|---|---:|---:|
| pooled | 94.352 | 91.111 |
| Workshop-D | 100.000 | 100.000 |
| Workshop-E | 83.056 | 73.333 |
| MAP01_v2 | 100.000 | 100.000 |

这项上界保留各图的拆解和转向架工艺容量，并放宽道路冲突与其他分支。它可以识别仅靠派单仍无法补足的准时率缺口。当前到达量为 72 辆/轮，全部八臂 24 h 均已完工 72 辆。

### 范式比较的 12 项主检验

差值为策略名顺序上的前者减后者。达标率、完工数越高越好，配齐等待和错配越低越好。正、负、零表示配对种子差符号。

| 对照 | 业务指标 | 差值 [95% CI] | 正/负/零 | 精确 p | Holm p |
|---|---|---:|---:|---:|---:|
| RL01_ValueGuided_Dispatch - OR_ScarcityKitting_Shadow | ≤3 h 达标率（百分点） | -0.278 [-0.463, -0.093] | 0/5/5 | 0.062500 | 0.500000 |
| RL01_ValueGuided_Dispatch - OR_ScarcityKitting_Shadow | 配齐等待（分钟） | -0.126 [-0.758, +0.455] | 5/5/0 | 0.921875 | 1.000000 |
| RL01_ValueGuided_Dispatch - OR_ScarcityKitting_Shadow | 24 h 完工（辆） | +0.000 [+0.000, +0.000] | 0/0/10 | 1.000000 | 1.000000 |
| RL01_ValueGuided_Dispatch - OR_ScarcityKitting_Shadow | Heavy 错配（百分点） | +0.240 [+0.076, +0.409] | 8/2/0 | 0.037109 | 0.333984 |
| RL01_ValueGuided_Dispatch - DFL_Counterfactual_Value | ≤3 h 达标率（百分点） | -0.278 [-0.556, +0.000] | 2/6/2 | 0.171875 | 1.000000 |
| RL01_ValueGuided_Dispatch - DFL_Counterfactual_Value | 配齐等待（分钟） | +0.748 [+0.290, +1.158] | 8/2/0 | 0.013672 | 0.136719 |
| RL01_ValueGuided_Dispatch - DFL_Counterfactual_Value | 24 h 完工（辆） | +0.000 [+0.000, +0.000] | 0/0/10 | 1.000000 | 1.000000 |
| RL01_ValueGuided_Dispatch - DFL_Counterfactual_Value | Heavy 错配（百分点） | +0.350 [+0.196, +0.512] | 9/1/0 | 0.003906 | 0.042969 |
| DFL_Counterfactual_Value - OR_ScarcityKitting_Shadow | ≤3 h 达标率（百分点） | -0.000 [-0.370, +0.370] | 3/4/3 | 1.000000 | 1.000000 |
| DFL_Counterfactual_Value - OR_ScarcityKitting_Shadow | 配齐等待（分钟） | -0.874 [-1.244, -0.524] | 0/10/0 | 0.001953 | 0.023438 |
| DFL_Counterfactual_Value - OR_ScarcityKitting_Shadow | 24 h 完工（辆） | +0.000 [+0.000, +0.000] | 0/0/10 | 1.000000 | 1.000000 |
| DFL_Counterfactual_Value - OR_ScarcityKitting_Shadow | Heavy 错配（百分点） | -0.110 [-0.223, +0.018] | 1/9/0 | 0.064453 | 0.500000 |

### OOD Oracle 外推头寸

| 范围 | 基线 | 达标率 pp | 配齐等待 min | 完工辆数 | 错配 pp |
|---|---|---:|---:|---:|---:|
| pooled | CriticalPath_Kitting | +0.185 [-0.139, +0.463] | -3.878 [-4.212, -3.517] | +0.000 [+0.000, +0.000] | -4.383 [-4.777, -3.990] |
| pooled | MesoTE_Compat | -0.093 [-0.278, +0.139] | -11.154 [-11.418, -10.915] | +0.000 [+0.000, +0.000] | -7.307 [-7.687, -6.919] |
| Workshop-D | CriticalPath_Kitting | +0.000 [+0.000, +0.000] | -4.188 [-4.705, -3.699] | +0.000 [+0.000, +0.000] | -4.538 [-5.028, -4.082] |
| Workshop-D | MesoTE_Compat | +0.000 [+0.000, +0.000] | -22.418 [-23.053, -21.740] | +0.000 [+0.000, +0.000] | -13.334 [-13.731, -12.944] |
| Workshop-E | CriticalPath_Kitting | +0.556 [-0.417, +1.389] | -0.271 [-0.842, +0.277] | +0.000 [+0.000, +0.000] | -2.969 [-3.630, -2.271] |
| Workshop-E | MesoTE_Compat | -0.278 [-0.833, +0.417] | -1.959 [-2.571, -1.244] | +0.000 [+0.000, +0.000] | -4.829 [-5.482, -4.157] |
| MAP01_v2 | CriticalPath_Kitting | +0.000 [+0.000, +0.000] | -7.174 [-8.059, -6.236] | +0.000 [+0.000, +0.000] | -5.640 [-6.167, -5.108] |
| MAP01_v2 | MesoTE_Compat | +0.000 [+0.000, +0.000] | -9.084 [-9.808, -8.358] | +0.000 [+0.000, +0.000] | -3.758 [-4.261, -3.201] |

### 全轨迹消融及失败模式

`OR_WithoutScarcity` 去掉 π，`OR_WithoutKitting` 去掉 μ。`MesoTE_WithoutCongestion` 关闭道路价格与重定价。`Oracle_WithoutFuture` 将精确时刻替换为 OR 的在线管线估计，因此与 OR 共用同一决策规则。

| 派单策略 | ≤3 h 达标率 % | 配齐等待 min | 24 h 完工 | Heavy 错配 % | P95 决策墙钟 ms |
|---|---:|---:|---:|---:|---:|
| OR_WithoutScarcity | 91.065 | 54.187 | 72.000 | 5.436 | 1.011 |
| OR_WithoutKitting | 91.204 | 50.595 | 72.000 | 2.249 | 0.958 |
| MesoTE_WithoutCongestion | 91.019 | 60.054 | 72.000 | 9.366 | 0.257 |
| Oracle_WithoutFuture | 91.111 | 48.994 | 72.000 | 2.182 | 1.087 |

| 对照 | 业务指标或中介量 | 差值 [95% CI] | 正/负/零 | 精确 p | Holm p |
|---|---|---:|---:|---:|---:|
| OR_ScarcityKitting_Shadow - OR_WithoutScarcity | ≤3 h 达标率（百分点） | +0.046 [-0.139, +0.231] | 3/2/5 | 1.000000 | 1.000000 |
| OR_ScarcityKitting_Shadow - OR_WithoutScarcity | 配齐等待（分钟） | -5.192 [-5.662, -4.775] | 0/10/0 | 0.001953 | 0.007812 |
| OR_ScarcityKitting_Shadow - OR_WithoutScarcity | 24 h 完工（辆） | +0.000 [+0.000, +0.000] | 0/0/10 | 1.000000 | 1.000000 |
| OR_ScarcityKitting_Shadow - OR_WithoutScarcity | Heavy 错配（百分点） | -3.255 [-3.719, -2.796] | 0/10/0 | 0.001953 | 0.007812 |
| OR_ScarcityKitting_Shadow - OR_WithoutScarcity | Heavy 替代派单（笔） | -6.767 [-7.733, -5.833] | 0/10/0 | 0.001953 | 0.007812 |
| OR_ScarcityKitting_Shadow - OR_WithoutScarcity | 转向架有排队（分钟） | -28.217 [-32.898, -23.682] | 0/10/0 | 0.001953 | 0.007812 |
| OR_ScarcityKitting_Shadow - OR_WithoutKitting | ≤3 h 达标率（百分点） | -0.093 [-0.278, +0.093] | 1/3/6 | 0.625000 | 1.000000 |
| OR_ScarcityKitting_Shadow - OR_WithoutKitting | 配齐等待（分钟） | -1.601 [-2.095, -1.067] | 1/9/0 | 0.003906 | 0.011719 |
| OR_ScarcityKitting_Shadow - OR_WithoutKitting | 24 h 完工（辆） | +0.000 [+0.000, +0.000] | 0/0/10 | 1.000000 | 1.000000 |
| OR_ScarcityKitting_Shadow - OR_WithoutKitting | Heavy 错配（百分点） | -0.067 [-0.194, +0.067] | 2/8/0 | 0.275391 | 0.550781 |
| OR_ScarcityKitting_Shadow - OR_WithoutKitting | Heavy 替代派单（笔） | +0.000 [-0.233, +0.267] | 2/3/5 | 1.000000 | 1.000000 |
| OR_ScarcityKitting_Shadow - OR_WithoutKitting | 转向架有排队（分钟） | +3.739 [+0.267, +6.976] | 8/2/0 | 0.064453 | 0.193359 |
| MesoTE_Compat - MesoTE_WithoutCongestion | ≤3 h 达标率（百分点） | +0.093 [-0.093, +0.278] | 3/1/6 | 0.625000 | 1.000000 |
| MesoTE_Compat - MesoTE_WithoutCongestion | 配齐等待（分钟） | -0.172 [-0.582, +0.207] | 5/5/0 | 0.556641 | 1.000000 |
| MesoTE_Compat - MesoTE_WithoutCongestion | 24 h 完工（辆） | +0.000 [+0.000, +0.000] | 0/0/10 | 1.000000 | 1.000000 |
| MesoTE_Compat - MesoTE_WithoutCongestion | Heavy 错配（百分点） | -0.011 [-0.288, +0.311] | 4/6/0 | 0.625000 | 0.625000 |
| MesoTE_Compat - MesoTE_WithoutCongestion | Heavy 替代派单（笔） | +0.600 [-0.033, +1.300] | 7/3/0 | 0.160156 | 0.480469 |
| MesoTE_Compat - MesoTE_WithoutCongestion | 转向架有排队（分钟） | -2.485 [-6.933, +3.317] | 2/8/0 | 0.275391 | 0.550781 |
| Lookahead_ScarcityKitting_Oracle - Oracle_WithoutFuture | ≤3 h 达标率（百分点） | -0.093 [-0.463, +0.278] | 3/4/3 | 0.765625 | 1.000000 |
| Lookahead_ScarcityKitting_Oracle - Oracle_WithoutFuture | 配齐等待（分钟） | -0.265 [-0.706, +0.140] | 6/4/0 | 0.625000 | 1.000000 |
| Lookahead_ScarcityKitting_Oracle - Oracle_WithoutFuture | 24 h 完工（辆） | +0.000 [+0.000, +0.000] | 0/0/10 | 1.000000 | 1.000000 |
| Lookahead_ScarcityKitting_Oracle - Oracle_WithoutFuture | Heavy 错配（百分点） | -0.133 [-0.294, +0.033] | 4/6/0 | 0.160156 | 0.480469 |
| Lookahead_ScarcityKitting_Oracle - Oracle_WithoutFuture | Heavy 替代派单（笔） | -0.067 [-0.400, +0.267] | 3/3/4 | 0.750000 | 1.000000 |
| Lookahead_ScarcityKitting_Oracle - Oracle_WithoutFuture | 转向架有排队（分钟） | +0.628 [-1.356, +2.734] | 5/5/0 | 0.769531 | 0.769531 |

- **能力机会成本。** 加入 π 后，Heavy 跨级派单差 -6.767 [-7.733, -5.833] 笔/轮，转向架有排队的时长差 -28.217 [-32.898, -23.682] min/轮，Heavy 错配差 -3.255 [-3.719, -2.796] pp。对应达标率差 +0.046 [-0.139, +0.231] pp（Holm p=1.000000）。
- **配齐权重与拥堵。** 加入 μ 后，配齐等待差 -1.601 [-2.095, -1.067] min，达标率差 -0.093 [-0.278, +0.093] pp。加入道路重定价后，MesoTE 的达标率差 +0.093 [-0.093, +0.278] pp，配齐等待差 -0.172 [-0.582, +0.207] min。逐指标消融量化了各处理的全轨迹总效应，其中包含道路预约顺序、同类工艺排队和后续分支释放的联动。
- **前视信息。** Oracle 的 Heavy 精确释放表在 16009 个有效批次与标称释放表有差异。替换时刻信息后，Oracle 相对在线 OR 的达标率差 -0.093 [-0.463, +0.278] pp，配齐等待差 -0.265 [-0.706, +0.140] min。
- **学习改变的动作。** DFL 在自身 OOD 状态上相对 OR 改变 1659/20668 次配对。RL01 为 2855/20505。DFL 标签衡量 60 min 内的单车配齐，RL 信号聚合跨车、跨分支后果，二者都会改变后续队列。与各自状态下的 OR 配对相比，DFL 增加/移除的 Heavy 跨级匹配为 9/20 条，RL01 为 21/11 条。这些是同状态边变化，错配的全日净效应以成对仿真为准。

### 安全、活性与车辆业务目标

DEV 评价轮次 200，OOD 360 轮的离散碰撞、容量、能力、装卸驻留和配齐前置违规均为 0。训练采集轮次同样逐轮通过这些断言。所有轮次在制量时间积分与整车记录对平。碰撞来自资源占用重叠校验，活性来自等待环、反复占用和等待时长。

下表为 OOD 各 30 轮累计。派单饥饿为释放至派单或截止至少 30 min，预约等待饥饿为已派车辆等待同一阈值。两项均可在无闭合等待环时发生。

| 派单策略 | 死锁环 | 活锁 | 预约等待饥饿 | 派单饥饿 | 截止未完成运输 | 截止未完成货车 | 已观测配齐等待 | ≥50 辆/日轮次 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Nearest_Compat | 0 | 0 | 0 | 1537 | 0 | 0 | 2160 | 30/30 |
| EDF_Compat | 0 | 0 | 0 | 2264 | 0 | 0 | 2160 | 30/30 |
| CriticalPath_Kitting | 0 | 0 | 0 | 1959 | 0 | 0 | 2160 | 30/30 |
| MesoTE_Compat | 0 | 0 | 0 | 696 | 0 | 0 | 2160 | 30/30 |
| OR_ScarcityKitting_Shadow | 0 | 0 | 0 | 562 | 0 | 0 | 2160 | 30/30 |
| DFL_Counterfactual_Value | 0 | 0 | 0 | 579 | 0 | 0 | 2160 | 30/30 |
| RL01_ValueGuided_Dispatch | 0 | 0 | 0 | 419 | 0 | 0 | 2160 | 30/30 |
| Lookahead_ScarcityKitting_Oracle | 0 | 0 | 0 | 553 | 0 | 0 | 2160 | 30/30 |
| OR_WithoutScarcity | 0 | 0 | 0 | 685 | 0 | 0 | 2160 | 30/30 |
| OR_WithoutKitting | 0 | 0 | 0 | 364 | 0 | 0 | 2160 | 30/30 |
| MesoTE_WithoutCongestion | 0 | 0 | 0 | 661 | 0 | 0 | 2160 | 30/30 |
| Oracle_WithoutFuture | 0 | 0 | 0 | 562 | 0 | 0 | 2160 | 30/30 |

### 证据范围与复现

这些数据支持针对指定 12 车、到车波次、背景负载和离散安全层的参数化 F1 结论。配齐等待受右删失及组装排队影响，日吞吐可能受 72 辆供给上限限制。班组、真实工位、测得的服务分布和现场安全留待 F2/F3 验证。

`python -B out\project_goal_rf_mars_v5\w3_l4_hetero_kitting\run_w3_gate.py`。JSON 包含逐图逐种子结果、所有比较、权重、冻结前阶段记录、源图哈希和各轮轨迹摘要。
 [运行脚本](RF_MARS_V5_SUMMARY_MANIFEST.json) · [机器可读结果](RF_MARS_V5_SUMMARY_MANIFEST.json) · [冻结检查点](RF_MARS_V5_SUMMARY_MANIFEST.json)
