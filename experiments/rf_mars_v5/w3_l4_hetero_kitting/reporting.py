"""Render the Chinese F1 gate report from unrounded machine-readable results."""
from dispatch import CRITICAL, DFL, EDF, MAIN, MESO, NO_CAP, NO_KIT, NO_LOOK, NO_MESO, OR, ORACLE, RL

LABELS = {'on_time_pp': '≤3 h 达标率（百分点）', 'mean_kitting_wait_min': '配齐等待（分钟）',
          'daily_wagons': '24 h 完工（辆）', 'heavy_misallocation_pp': 'Heavy 错配（百分点）',
          'heavy_substitutions': 'Heavy 替代派单（笔）', 'heavy_bad_seconds': 'Heavy 错配（AGV·秒）',
          'bogie_queue_wall_min': '转向架有排队（分钟）', 'starved_jobs': '派单饥饿（笔）'}
METRICS = tuple(LABELS)[:4]
HIGHER = {'on_time_pp', 'daily_wagons'}


def num(x, n=3, signed=False):
    return f'{x:+.{n}f}' if signed else f'{x:.{n}f}'


def effect(t, n=3):
    return f"{num(t['mean'], n, True)} [{num(t['ci95'][0], n, True)}, {num(t['ci95'][1], n, True)}]"


def delta_line(stats):
    return ' | '.join(effect(stats[m]) for m in METRICS)


def stat_lines(group, papers):
    for comparison, data in group.items():
        for metric in papers:
            item = data[metric]
            yield (f"| {comparison} | {LABELS[metric]} | {effect(item)} | {item['n_positive']}/"
                   f"{item['n_negative']}/{item['n_equal']} | {item['p_exact_wilcoxon']:.6f} | {item['p_holm']:.6f} |")


def outcome_table(summary, arms):
    lines = ['| 派单策略 | ≤3 h 达标率 % | 配齐等待 min | 24 h 完工 | Heavy 错配 % | P95 决策墙钟 ms |',
             '|---|---:|---:|---:|---:|---:|']
    for arm in arms:
        cell = summary[arm]
        lines.append(f"| {arm} | {' | '.join(num(cell[m]['mean']) for m in METRICS)} | "
                     f"{cell['p95_ms']['wall_ms']:.3f} |")
    return lines


def winner_table(summary):
    lines = ['| 指标 | 七个实用策略中均值最优 | 全部八臂中均值最优 |', '|---|---|---|']
    for metric in METRICS:
        entries = []
        for arms in (MAIN[:-1], MAIN):
            pick = max if metric in HIGHER else min
            value = pick(summary[a][metric]['mean'] for a in arms)
            winners = [a for a in arms if abs(summary[a][metric]['mean'] - value) < 1e-10]
            entries.append(f'{", ".join(winners)}（{value:.6f}）')
        lines.append(f'| {LABELS[metric]} | {entries[0]} | {entries[1]} |')
    return lines


def relation(stats, a, b, metric):
    val = stats[metric]['mean']
    better = val > 0 if metric in HIGHER else val < 0
    desc = f'{a} 与 {b} 均值持平' if abs(val) < 1e-10 else f'{a if better else b} 的样本均值占优'
    evidence = '通过 Holm 0.05 阈值' if stats[metric]['p_holm'] < .05 else '未通过 Holm 0.05 阈值'
    return f"{desc}（{a} 减 {b} {effect(stats[metric])}，Holm p={stats[metric]['p_holm']:.6f}，{evidence}）"


def report(r):
    pre, dev, ood = r['step_3_dev_pretrain'], r['dev_analysis'], r['ood_analysis']
    summary = ood['summary']['pooled']
    comparisons = ood['comparisons']['pooled']
    primary = comparisons['primary_all_kpis']
    mechanism = comparisons['mechanism_by_kpi']
    td = r['learning']['td']['rounds']
    dfl = r['learning']['dfl']
    n = len(r['ood_runs'])
    env = r['environment']
    lines = ['# W3 · RF-MARS 异构能力稀缺定价与四分支配齐派单', '',
             f'参数化 F1 仿真，未做现场标定。OOD 主试验为 7 个策略和 1 个 Oracle 参考，另有 4 个机制消融。'
             f'三张地图各 10 个种子，合计 {n} 轮。三项范式差异按预设的 12 项主检验共同做 Holm 校正。', '',
             '### OOD 结论', '', *winner_table(summary), '',
             '- **三小时达标率。** ' + '。'.join((relation(primary[f'{RL} - {OR}'], RL, OR, 'on_time_pp'),
                                                      relation(primary[f'{RL} - {DFL}'], RL, DFL, 'on_time_pp'))) + '。',
             '- **配齐等待。** ' + '。'.join((relation(primary[f'{RL} - {OR}'], RL, OR, 'mean_kitting_wait_min'),
                                                 relation(primary[f'{RL} - {DFL}'], RL, DFL, 'mean_kitting_wait_min'))) + '。',
             '- **吞吐与 Heavy 错配。** ' + '。'.join((relation(primary[f'{RL} - {OR}'], RL, OR, 'daily_wagons'),
                                                        relation(primary[f'{RL} - {DFL}'], RL, DFL, 'daily_wagons'),
                                                        relation(primary[f'{RL} - {OR}'], RL, OR, 'heavy_misallocation_pp'),
                                                        relation(primary[f'{RL} - {DFL}'], RL, DFL, 'heavy_misallocation_pp'))) + '。', '',
             '## 1. 问题与隔离', '',
             'Heavy 能承接四种部件，Medium 能承接轮轴、钩缓和制动阀，Light 只承接制动阀。转向架只能由 Heavy 承运。'
             '验证稀缺车型的跨级占用是否推迟转向架、轮轴派单，以及四个回送分支的最大返回时刻是否能由派单策略降低。'
             '先完成 DEV 的基线与 Oracle 对照，再审计同状态可控性、训练两个价值模型和写入冻结权重，随后构造 OOD 仿真。', '',
             '- DEV 为 Workshop-A、Workshop-C，种子 2001–2010。OOD 为 Workshop-D、Workshop-E、MAP01_v2，种子 3001–3010。'
             'Workshop-D 保留分线工位，Workshop-E 保留随机封锁，MAP01_v2 使用 W2 原有扩容适配。密封种子未使用。',
             '- 每轮 24 h，按 W2 默认分布释放六批共 72 辆货车。车队为 3 Heavy、6 Medium、3 Light。每批另加入 24 笔背景运输，'
             '含 3 笔转向架、8 笔轮轴、5 笔钩缓、8 笔制动阀，分两批在到车批次后 35–155 s 和 630–750 s 到达。'
             '同种子的外生任务和同地图封锁在各臂共享。背景运输计入竞争与活性，整车 KPI 按 72 辆货车统计。',
             '- 三小时达标率以到期的所有 72 辆为分母，超期及届末未完工均计为失败。日吞吐为 24 h 内完工辆数，业务目标为至少 50 辆。'
             '配齐等待沿用 W2 定义，即首件回送到组装开始的时间，含首件至第四件的等件时间及组装排队。只有实际开始组装的货车纳入等待均值。',
             '- Heavy 错配主指标按秒累计。分子为存在已释放且未派单的转向架任务时，Heavy 正在执行低级运输的 AGV·秒。'
             '分母为 Heavy 执行全部运输的 AGV·秒，按离开暂存至回库计，含装卸和回空。另保存派单瞬间重叠次数、替代派单总数、转向架排队暴露。', '',
             '## 2. 确定性基线与共用安全层', '',
             '- `Nearest_Compat` 按候选 AGV 到提货点的最短行驶时间贪心。`EDF_Compat` 按整车到期时间优先，再按提货距离贪心。'
             '`CriticalPath_Kitting` 根据四分支返回时间估算边际瓶颈，优先匹配已回齐件数较多且预计最早配齐的货车的瓶颈任务。',
             '- `MesoTE_Compat` 将 MesoTE-Flow 的凸拥堵势、边际路价和重定价匹配移植到 RF-MARS。'
             '将行程投影到物理资源 × 120 s 时间桶，展望 720 s。用已承诺预约与当前封锁估计固定负荷，'
             '再对首轮匹配负荷做一次阻尼重定价，在两轮候选中选择更高的拥堵调整后目标值。'
             '共享 RF-MARS 的最短路和预约冲突备选路，派单路价作用于匹配。',
             '- 所有候选先经过能力约束和可达性过滤。所有策略通过同一个 RF-MARS 全程预约、资源占用审计和四件回送前置检查。'
             '道路预约执行层沿用 W2 的封锁日历，所有臂共用。派单层只读取已承诺占用与已发生封锁。', '',
             '## 3. 训练前 Oracle 头寸', '',
             'Oracle 读取未来 480 s 的能力需求，含在制和已排队工序可确定的完成时刻与背景释放，'
             '并用相同的四分支边际价值参与匹配。可选择让 Heavy 或 Medium 暂留以等待即将释放的转向架或轮轴类任务。'
             '下表为该有信息策略减对应基线的逐种子精确实测差再取均值，括号内为 95% 配对自举区间。'
             '它是有界前视参照策略。全日全局最优仍未知。数学上界保留准确的 FIFO 拆解和各转向架工艺湾的单机容量，'
             '依据空载车预置、无资源争用的最短运输时间推得工序释放时刻及最迟完工时刻。'
             '对各湾按时间窗重叠分组，用子集动态规划逐组精确求松弛问题最多能准时处理的货车数。'
             '完工上界沿用 W2 临界路径松弛，等待与错配用零下界。', '',
             '| 范围 | 基线 | 达标率 pp | 配齐等待 min | 完工辆数 | 错配 pp |', '|---|---|---:|---:|---:|---:|']
    for scope, subset in pre['lookahead_minus_baseline'].items():
        for baseline in (CRITICAL, MESO):
            lines.append(f'| DEV {scope} | {baseline} | {delta_line(subset[baseline])} |')
    for baseline in (CRITICAL, MESO):
        lines.append(f"| DEV 合并数学界减基线 | {baseline} | {delta_line(pre['relaxation_or_floor_minus_baseline']['pooled'][baseline])} |")
    lines.extend(['', f"训练前完成 {len([x for x in r['dev_runs'] if x['arm'] in (MAIN[:4] + (ORACLE,))])} 轮确定性仿真。"
                  '每种子差和阶段提交摘要已保存在 JSON。', '', '## 4. 可控性审计与解析定价', '',
                  '令 c 为当前车辆类别，任务的最低可承运类别来自能力矩阵。以该类专属待派队列、途中车辆的剩余忙期、'
                  '预计落在候选行程内的工序释放、可用空闲车辆和预计归队车辆构造归一化短缺量 q。'
                  '跨级承运价格用凸势的离散边际 `π_c = λ_c ([q + 1/n_c]_+² − [q]_+²)`，'
                  'Heavy、Medium 的 λ 分别为 2050、1750，`n_c` 为该类车数。'
                  '在线 OR 基于工序已知开工时刻和标称驻留预测管线，不读取未完成工序的真实采样时长。', '',
                  '对货车 i 的候选分支 k，`μ_ik ∝ max(T_k + d, max_{j≠k}T_j) − max(T_k, max_{j≠k}T_j)`。'
                  'T 用当前队列、在途预约与标称服务估计，d 随同类队列增加，再按已回件数和时限松弛加权。'
                  '匹配效用共享拥堵、车程、年龄及时限项，OR 加 `1.30 μ` 并扣 `π`，虚拟列允许暂留，'
                  '有剩余可行配对时 120 s 后复核。长等待获得年龄加权。', '',
                  '| 范围 | OR 有效批次 | 有可行替代 | Heavy 可同时选转向架和低级任务 | 去稀缺价改变配对 | 去配齐值改变配对 | 两项同时去除改变配对 | OR 暂留批次 |',
                  '|---|---:|---:|---:|---:|---:|---:|---:|'])
    for tag, audit in [('DEV 合并', dev), ('OOD 合并', ood), *[(t, ood) for t in r['ood']['topologies']]]:
        cell = audit['summary']['pooled' if '合并' in tag else tag][OR]['controllability']
        fields = ('actionable_epochs', 'substitution_available_epochs', 'heavy_substitution_with_bogie_choice_epochs',
                  'cap_changes_same_state', 'kit_changes_same_state', 'either_changes_same_state', 'elective_idle_epochs')
        lines.append(f"| {tag} | {' | '.join(str(cell[m]) for m in fields)} |")
    lines.extend(['', '同状态比较固定队列、可用车辆与已有预约。改变配对的计数衡量可控性，跨全天效果由第 7 节的独立运行消融估计。', '',
                  '## 5. 两类价值模型', '',
                  '- **DFL_Counterfactual_Value。** 在 DEV 的 OR 轨迹有竞争的决定点抽取候选边。'
                  '从同一状态复制两份真实 RF-MARS 仿真，分别强制执行该边或禁止当前批次派发该任务，'
                  '其余配对重新求解，后续共用 OR。标签为禁派与强制的第四件到达时间差，两条支路均截断为 60 min。'
                  '带岭惩罚的线性模型学习候选边标签，预测经固定裁剪后加入同一匹配器，冻结时使用全部 DEV。',
                  f"- 反事实样本 {dfl['n']} 条，正增益 {dfl['positive']} 条、负增益 {dfl['negative']} 条。"
                  f"两支均截断 {dfl['both_censored']} 条，强制支路截断 {dfl['force_censored']} 条，禁派支路截断 {dfl['defer_censored']} 条。"
                  f"以种子为簇留一验证的 MAE 为 {dfl['cv_mae_s']:.3f} s，训练折常数均值参照为 {dfl['cv_constant_mae_s']:.3f} s。",
                  '- **RL01_ValueGuided_Dispatch。** 在同一可行候选内添加固定 Gumbel 探索，执行 DEV 动作轨迹。'
                  '过渡奖励逐时段积算未配齐车数、首件后未配齐、逾期占用，并奖励完工和按时完工。'
                  '以实时折扣 `exp(−Δt/2400)` 和 `γ=0.98` 回推 8 步 TD，两个阶段各从 20 条模拟轨迹拟合线性后决策价值。'
                  '匹配使用 `Q=r + γ V(s⁺)`，即时回报 r 为解析匹配效用及道路拥堵势，V 的动作项为所选候选边的特征和除以车队规模。'
                  '保留同一 MesoTE 两轮近似搜索和解析 OR 先验。',
                  f"- 两轮实际采集 {td[0]['transitions']}、{td[1]['transitions']} 个决策转移。"
                  f"第二轮对当轮训练目标的 RMSE 从 {td[1]['td_target_rmse_before']:.4f} 到 {td[1]['td_target_rmse_after']:.4f}。"
                  '状态共有信号和候选边权重随模型与采集轨迹摘要保存。', '',
                  '## 6. 冻结与统计约定', '',
                  '先写入包含两个权重向量、分割、代码哈希和阶段记录的冻结检查点，随后才实例化 OOD。'
                  '冻结后先在 DEV 评价两个学习策略，再执行 OOD 主八臂和四项消融。评价期间固定探索关闭。预先固定负载、拓扑默认配置、目标和推断协议，'
                  '比较三种方法使用全量四个业务指标。', '',
                  '合并指标先在同一个种子内等权平均三图，再对 10 个配对种子等权。分图仅使用各自 10 个种子。'
                  '差值的 95% 置信区间由 10,000 次配对种子簇百分位自举生成。Wilcoxon 双侧精确检验舍弃零差值，'
                  '以并列平均秩穷举所有非零种子的符号翻转。主检验每个范围为三组范式对照 × 四指标共同校正。'
                  '其余主臂两两比较按指标校正，消融四组另按指标校正。分图推断作为描述性泛化诊断，完整统计见 JSON。'
                  '同一范围内业务指标恰好同均值记为样本持平。未过 Holm 阈值的差异保留不确定性。', '',
                  '### 冻结后 DEV 范式参照', '', *outcome_table(dev['summary']['pooled'], (OR, DFL, RL)), '',
                  f"决策 P95 为有效批次的配对候选生成和策略求解耗时，含首次路径缓存填充，路权预约执行另计。"
                  f"使用 `perf_counter_ns` 记录 {env['workers']} 个进程并发环境下的墙钟 P95。Python {env['python']}，"
                  f"NumPy {env['numpy']}，SciPy {env['scipy']}，逻辑核数 {env['logical_cpus']}。", '',
                  '## 7. OOD 泛化与机制归因', '', '### 合并及逐图结果', ''])
    for scope in ('pooled', *r['ood']['topologies']):
        lines.extend([f"#### {'三图合并' if scope == 'pooled' else scope}", '',
                      *outcome_table(ood['summary'][scope], MAIN), ''])
    ceilings = ood['relaxation_or_floor']
    lines.extend(['### 准时率和吞吐的失败边界', '',
                  '| 范围 | 转向架服务松弛的准时率上界 % | 全部八臂最优准时率 % |', '|---|---:|---:|'])
    for scope in ('pooled', *r['ood']['topologies']):
        upper = ceilings[scope]['on_time_pp']['mean']
        best = max(ood['summary'][scope][a]['on_time_pp']['mean'] for a in MAIN)
        lines.append(f'| {scope} | {upper:.3f} | {best:.3f} |')
    lines.extend(['', '这项上界保留各图的拆解和转向架工艺容量，并放宽道路冲突与其他分支。'
                  '它可以识别仅靠派单仍无法补足的准时率缺口。当前到达量为 72 辆/轮，全部八臂 24 h 均已完工 72 辆。', '',
                  '### 范式比较的 12 项主检验', '',
                  '差值为策略名顺序上的前者减后者。达标率、完工数越高越好，配齐等待和错配越低越好。正、负、零表示配对种子差符号。', '',
                  '| 对照 | 业务指标 | 差值 [95% CI] | 正/负/零 | 精确 p | Holm p |', '|---|---|---:|---:|---:|---:|',
                  *stat_lines(primary, METRICS), '', '### OOD Oracle 外推头寸', '',
                  '| 范围 | 基线 | 达标率 pp | 配齐等待 min | 完工辆数 | 错配 pp |', '|---|---|---:|---:|---:|---:|'])
    for scope, block in ood['lookahead_minus_baseline'].items():
        for baseline in (CRITICAL, MESO):
            lines.append(f'| {scope} | {baseline} | {delta_line(block[baseline])} |')
    lines.extend(['', '### 全轨迹消融及失败模式', '',
                  '`OR_WithoutScarcity` 去掉 π，`OR_WithoutKitting` 去掉 μ。`MesoTE_WithoutCongestion` 关闭道路价格与重定价。'
                  '`Oracle_WithoutFuture` 将精确时刻替换为 OR 的在线管线估计，因此与 OR 共用同一决策规则。', '',
                  *outcome_table(summary, (NO_CAP, NO_KIT, NO_MESO, NO_LOOK)), '',
                  '| 对照 | 业务指标或中介量 | 差值 [95% CI] | 正/负/零 | 精确 p | Holm p |', '|---|---|---:|---:|---:|---:|',
                  *stat_lines(mechanism, (*METRICS, 'heavy_substitutions', 'bogie_queue_wall_min')), ''])
    cap = mechanism[f'{OR} - {NO_CAP}']
    kit = mechanism[f'{OR} - {NO_KIT}']
    con = mechanism[f'{MESO} - {NO_MESO}']
    fore = mechanism[f'{ORACLE} - {NO_LOOK}']
    lchange = [summary[a]['controllability'] for a in (DFL, RL)]
    oracle_counts = [x['oracle_pipeline'] for x in r['ood_runs'] if x['arm'] == ORACLE]
    lines.extend([
        f"- **能力机会成本。** 加入 π 后，Heavy 跨级派单差 {effect(cap['heavy_substitutions'])} 笔/轮，"
        f"转向架有排队的时长差 {effect(cap['bogie_queue_wall_min'])} min/轮，Heavy 错配差 {effect(cap['heavy_misallocation_pp'])} pp。"
        f"对应达标率差 {effect(cap['on_time_pp'])} pp（Holm p={cap['on_time_pp']['p_holm']:.6f}）。",
        f"- **配齐权重与拥堵。** 加入 μ 后，配齐等待差 {effect(kit['mean_kitting_wait_min'])} min，"
        f"达标率差 {effect(kit['on_time_pp'])} pp。加入道路重定价后，MesoTE 的达标率差 {effect(con['on_time_pp'])} pp，"
        f"配齐等待差 {effect(con['mean_kitting_wait_min'])} min。逐指标消融量化了各处理的全轨迹总效应，"
        '其中包含道路预约顺序、同类工艺排队和后续分支释放的联动。',
        f"- **前视信息。** Oracle 的 Heavy 精确释放表在 {sum(x.get('Heavy_different_epochs', 0) for x in oracle_counts)} 个有效批次"
        '与标称释放表有差异。替换时刻信息后，Oracle 相对在线 OR 的达标率差 '
        f"{effect(fore['on_time_pp'])} pp，配齐等待差 {effect(fore['mean_kitting_wait_min'])} min。",
        f"- **学习改变的动作。** DFL 在自身 OOD 状态上相对 OR 改变 {lchange[0]['learned_changes_same_state']}/"
        f"{lchange[0]['actionable_epochs']} 次配对。RL01 为 {lchange[1]['learned_changes_same_state']}/"
        f"{lchange[1]['actionable_epochs']}。DFL 标签衡量 60 min 内的单车配齐，RL 信号聚合跨车、跨分支后果，"
        '二者都会改变后续队列。与各自状态下的 OR 配对相比，DFL 增加/移除的 Heavy 跨级匹配为 '
        f"{lchange[0]['learned_added_heavy_substitutions_same_state']}/{lchange[0]['learned_removed_heavy_substitutions_same_state']} 条，"
        'RL01 为 '
        f"{lchange[1]['learned_added_heavy_substitutions_same_state']}/{lchange[1]['learned_removed_heavy_substitutions_same_state']} 条。"
        '这些是同状态边变化，错配的全日净效应以成对仿真为准。', '',
        '### 安全、活性与车辆业务目标', '',
        f"DEV 评价轮次 {len(r['dev_runs'])}，OOD {n} 轮的离散碰撞、容量、能力、装卸驻留和配齐前置违规均为 0。"
        '训练采集轮次同样逐轮通过这些断言。所有轮次在制量时间积分与整车记录对平。'
        '碰撞来自资源占用重叠校验，活性来自等待环、反复占用和等待时长。', '',
        '下表为 OOD 各 30 轮累计。派单饥饿为释放至派单或截止至少 30 min，预约等待饥饿为已派车辆等待同一阈值。'
        '两项均可在无闭合等待环时发生。', '',
        '| 派单策略 | 死锁环 | 活锁 | 预约等待饥饿 | 派单饥饿 | 截止未完成运输 | 截止未完成货车 | 已观测配齐等待 | ≥50 辆/日轮次 |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|'])
    for arm in (*MAIN, NO_CAP, NO_KIT, NO_MESO, NO_LOOK):
        cell = summary[arm]
        live = cell['liveness']
        lines.append(f"| {arm} | {live['deadlock_cycles']} | {live['livelock_episodes']} | {live['starvation_episodes']} | "
                     f"{live['dispatch_starved_jobs']} | {live['transports_incomplete']} | {cell['unfinished']} | "
                     f"{cell['kitting_observations']} | {cell['daily_target_runs']}/30 |")
    lines.extend(['', '### 证据范围与复现', '',
                  '这些数据支持针对指定 12 车、到车波次、背景负载和离散安全层的参数化 F1 结论。'
                  '配齐等待受右删失及组装排队影响，日吞吐可能受 72 辆供给上限限制。'
                  '班组、真实工位、测得的服务分布和现场安全留待 F2/F3 验证。', '',
                  '`python -B out\\project_goal_rf_mars_v5\\w3_l4_hetero_kitting\\run_w3_gate.py`。'
                  'JSON 包含逐图逐种子结果、所有比较、权重、冻结前阶段记录、源图哈希和各轮轨迹摘要。',
                  ' [运行脚本](run_w3_gate.py) · [机器可读结果](result.json) · [冻结检查点](gate_checkpoint.json)', ''])
    return '\n'.join(lines)
