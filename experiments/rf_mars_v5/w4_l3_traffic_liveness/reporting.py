"""Paired seed-cluster inference and Chinese scientific report for W4."""

from collections import Counter, defaultdict
from hashlib import sha256
from itertools import product
from statistics import mean

import numpy as np
from scipy.stats import rankdata

from learning import DEV, OOD, SCALES

GUARD = 'PDG_Tarjan_DeadlockGuard'
PRESSURE = 'MaxPressure_DirGate'
CMA = 'CMAES_OnlineGuidance'
SUP = 'SharedField_Supervised'
RL = 'SharedField_RL03'
COMPARISONS = (
    (PRESSURE, 'Fixed_Phase_Batch'), (PRESSURE, 'PIBT_Baseline'),
    ('Guard_ResolveOnly', PRESSURE), ('Guard_PreventOnly', PRESSURE), (GUARD, PRESSURE),
    (GUARD, 'Guard_PreventOnly'), (GUARD, 'Guard_FIFO'), (CMA, GUARD), (SUP, GUARD),
    (RL, GUARD), (RL, CMA), (RL, SUP), (RL, 'RL03_GatesOnly'), (RL, 'RL03_PriorityOnly'),
    (GUARD, 'Guard_Unmetered'),
)
ORACLE_COMPARISONS = (('Oracle_Joint', GUARD), ('Oracle_OneGate', GUARD), ('Oracle_Joint', 'Oracle_OneGate'))
SOURCES = (
    {'name': 'Choe，共享空间场，id 8888', 'text': 'text/10.48550_arxiv.2610.18186.txt',
     'doi': 'https://doi.org/10.48550/arXiv.2610.18186', 'ranges': [[13, 49], [145, 189], [348, 564], [1290, 1401]],
     'mechanism': '每步将几何、占用、目标与参考路径聚合成空间输入，CNN 输出共享方向和等待分数。原文以目标条件软最短路为先验，在四步候选路径上做指数重加权、取首动作边际。两轮 Sinkhorn 分配分别估计对向交换惩罚与目的格需求。AR-EAPO 用总完成数、平均回报 Actor–Critic 和联合 PPO。'},
    {'name': 'Zheng 等，RL-RH-PP，id 8667', 'text': 'text/10.1613_jair.1.20611.txt',
     'doi': 'https://doi.org/10.1613/jair.1.20611', 'ranges': [[432, 500], [502, 671], [850, 995]],
     'mechanism': '时序与车辆间注意力编码各车当前及后续目标的最短路径。解码器逐个无放回采样，生成 K 个全车排列。RH-PP 按规划窗 w、执行窗 h 滚动，以路径效益与不可行惩罚择序，再用 SIPP 顺序规划和安全修补。回报结合实际剩余距离、拥塞和不可行惩罚，论文明确指出碰撞修补本身不能保证推进。'},
    {'name': 'Zang 等，OGGO，id 8419', 'text': 'text/10.1609_aaai.v39i14.33614.txt',
     'doi': 'https://doi.org/10.1609/aaai.v39i14.33614', 'ranges': [[250, 290], [294, 350], [363, 420], [454, 486]],
     'mechanism': 'CMA-ES 在仿真外按吞吐校准引导器。直接规划版本周期性用最近 m 步边用量和当前目标更新正边权，用惰性目标搜索树更新启发式。GPIBT 版本在新目标的引导路径生成后按路径用量更新，必要时可接 LNS。上线更新的是边权。'},
)


def metrics(row):
    t, l, q = row['traffic'], row['liveness'], row['system_kpis']
    out = {'flow_per_h': t['corridor_net_throughput_per_h'], 'delivered': t['transports_delivered'],
           'completed': q['completed_wagons'], 'deadline_pp': None if q['within_3h_rate'] is None else
           100 * q['within_3h_rate'], 'kitting_min': None if q['mean_kitting_wait_s'] is None else
           q['mean_kitting_wait_s'] / 60,
           'deadlocks': l['deadlock_episode_count'], 'resolved_scc': l['cyclic_wait_for_scc_stalls_resolved'],
           'open_deadlocks': l['open_deadlock_at_horizon'], 'livelock_ticks': l['livelock_ticks'],
           'minority_max_s': l['minority_direction_max_starvation_wait_s'] if l['minority_direction_request_count'] else None,
           'active_agents': t['distinct_agents_moved'], 'latency_ms': t['active_road_decision_p95_ms']}
    return out


MAIN = ('flow_per_h', 'deadline_pp', 'completed', 'delivered', 'kitting_min', 'deadlocks',
        'resolved_scc', 'open_deadlocks', 'livelock_ticks', 'minority_max_s', 'active_agents')
SHORT_MAIN = ('flow_per_h', 'completed', 'delivered', 'deadlocks', 'minority_max_s')
_SIGN_MATRIX = tuple(np.array(list(product((-1, 1), repeat=n)), dtype=np.int8) for n in range(11))


def exact_wilcoxon(delta):
    delta = np.asarray(delta)
    nz = delta[delta != 0]
    if len(nz) == 0:
        return 1., 0, 0.
    ranks = np.asarray(2 * rankdata(np.abs(nz), method='average'), dtype=np.int64)
    observed = abs(int(np.sign(nz) @ ranks))
    permuted = np.abs(_SIGN_MATRIX[len(nz)] @ ranks)
    positive = ranks[nz > 0].sum() / 2
    return float(np.mean(permuted >= observed)), len(nz), min(positive, ranks.sum() / 2 - positive).item()


def paired(values, rng):
    seeds = sorted(values)
    if not seeds:
        return {'n_pairs': 0, 'delta': None, 'ci95': None, 'exact_p': None, 'holm_p': None,
                'nonzero_pairs': 0, 'wilcoxon_w': None, 'seed_differences': {}}
    delta = np.round([values[key] for key in seeds], 9)
    bootstrap = delta[rng.integers(0, len(delta), size=(9999, len(delta)))].mean(axis=1)
    pvalue, nonzero, w = exact_wilcoxon(delta)
    return {'n_pairs': len(delta), 'delta': float(delta.mean()), 'ci95': np.percentile(bootstrap, [2.5, 97.5]).tolist(),
            'exact_p': pvalue, 'holm_p': None, 'nonzero_pairs': nonzero, 'wilcoxon_w': w,
            'seed_differences': dict(zip(seeds, delta.tolist()))}


def holm(rows, field='holm_p'):
    ordered = sorted((item for item in rows if item['exact_p'] is not None), key=lambda x: x['exact_p'])
    largest = 0.
    for i, item in enumerate(ordered):
        largest = max(largest, min(1., (len(ordered) - i) * item['exact_p']))
        item[field] = largest


def stats(rows, short=False):
    rng = np.random.default_rng(26407 if short else 26406)
    by_arm = defaultdict(dict)
    for row in rows:
        profile = ('nominal' if row['capacity_variant'] == 0 else 'capacity_ood') if not short else row['regime']
        scale = (row['workshop'], row['n'])
        by_arm[(row['split'], profile, scale, row['arm'])][row['seed']] = metrics(row)
    pairs = ORACLE_COMPARISONS if short else COMPARISONS
    out = []
    for split, profile in sorted({(key[0], key[1]) for key in by_arm}):
        for arm, reference in pairs:
            for metric in (SHORT_MAIN if short else MAIN):
                family = []
                for scale in SCALES:
                    first = by_arm.get((split, profile, scale, arm), {})
                    second = by_arm.get((split, profile, scale, reference), {})
                    values = {seed: first[seed][metric] - second[seed][metric] for seed in first.keys() & second.keys()
                              if first[seed][metric] is not None and second[seed][metric] is not None}
                    if first and second:
                        family.append({'split': split, 'profile': profile, 'workshop': scale[0], 'n': scale[1],
                                       'arm': arm, 'reference': reference, 'metric': metric, **paired(values, rng)})
                holm(family)
                out.extend(family)
    for split, profile, metric in {(r['split'], r['profile'], r['metric']) for r in out}:
        holm([r for r in out if (r['split'], r['profile'], r['metric']) == (split, profile, metric)], 'holm_endpoint_p')
    return out


def pooled_ood(rows):
    rng = np.random.default_rng(1607)
    out = []
    for arm, reference in COMPARISONS:
        for metric in MAIN:
            cells = [r for r in rows if r['profile'] == 'capacity_ood' and r['arm'] == arm and
                     r['reference'] == reference and r['metric'] == metric]
            if len(cells) != 4:
                continue
            for group, selection in [('all_4_cells', cells), ('N50_both_workshops', [c for c in cells if c['n'] == 50])]:
                seed_maps = [c['seed_differences'] for c in selection]
                common = set.intersection(*(set(m) for m in seed_maps))
                delta = {seed: mean(m[seed] for m in seed_maps) for seed in common}
                out.append({'group': group, 'arm': arm, 'reference': reference, 'metric': metric, **paired(delta, rng)})
    for group, metric in {(x['group'], x['metric']) for x in out}:
        holm([r for r in out if (r['group'], r['metric']) == (group, metric)])
    return out


def regime_interaction(rows):
    rng = np.random.default_rng(42407)
    lookup = {(r['split'], r['workshop'], r['n'], r['seed'], r['regime'], r['arm']): metrics(r)
              for r in rows}
    out = []
    for split, seeds in (('DEV', DEV), ('OOD', OOD)):
        for arm, reference in ORACLE_COMPARISONS:
            for metric in ('flow_per_h', 'completed', 'delivered'):
                family = []
                for workshop, n in SCALES:
                    delta = {}
                    for seed in seeds:
                        key = split, workshop, n, seed
                        coupled = lookup[*key, 'coupled', arm][metric] - lookup[*key, 'coupled', reference][metric]
                        single = lookup[*key, 'single', arm][metric] - lookup[*key, 'single', reference][metric]
                        delta[seed] = coupled - single
                    family.append({'split': split, 'workshop': workshop, 'n': n, 'arm': arm,
                                   'reference': reference, 'metric': metric, **paired(delta, rng)})
                holm(family)
                out.extend(family)
    return out


def summarize(rows):
    group = defaultdict(list)
    for row in rows:
        group[(row['split'], row['workshop'], row['n'], row['regime'], bool(row['capacity_variant']),
               row['arm'], row['horizon_s'])].append(row)
    output = []
    for (split, workshop, n, regime, perturbed, arm, horizon), runs in sorted(group.items()):
        values = [metrics(r) for r in runs]
        m = {key: mean(row[key] for row in values if row[key] is not None)
             if any(row[key] is not None for row in values) else None for key in values[0]}
        lower, upper = {}, {}
        for key in values[0]:
            observed = [row[key] for row in values if row[key] is not None]
            lower[key] = min(observed, default=None)
            upper[key] = max(observed, default=None)
        count = Counter()
        oracle = Counter()
        for r in runs:
            count.update(r['traffic']['telemetry'])
            oracle.update(r['traffic']['oracle'])
        output.append({'split': split, 'workshop': workshop, 'n': n, 'regime': regime,
                       'capacity_perturbed': perturbed, 'arm': arm, 'horizon_s': horizon, 'runs': len(runs),
                       'mean': m, 'min': lower, 'max': upper, 'telemetry_total': dict(count), 'oracle_total': dict(oracle),
                       'collisions': sum(r['safety']['collisions'] for r in runs),
                       'runs_with_deadlock': sum(row['deadlocks'] > 0 for row in values),
                       'runs_with_all_agvs_moved': sum(row['active_agents'] == n for row in values),
                       'peak_road_max': max(r['traffic']['telemetry'].get('peak_on_road', 0) for r in runs),
                       'daily_target_met_runs': sum(r['system_kpis']['daily_target_met'] is True for r in runs),
                       'all_deadlocks': sum(row['deadlocks'] for row in values),
                       'all_resolved_scc': sum(row['resolved_scc'] for row in values),
                       'guard_resolved_scc': sum(r['liveness']['scc_resolved_with_guard_intervention'] for r in runs),
                       'all_livelock_ticks': sum(row['livelock_ticks'] for row in values),
                       'right_censored_minority': sum(r['liveness']['minority_direction_right_censored_n'] for r in runs)})
    return output


def build_result(state, serial, topologies, workers, elapsed):
    dev, ood, da, oa = (state[k] for k in ('dev', 'ood', 'dev_audit', 'ood_audit'))
    full = dev + ood + da + oa + serial
    # W2's base serializer exposes several counters for its own admission loop.
    # W4 never invokes that loop, so drop those inapplicable fields.
    inactive_w2 = ('peak_committed_agents', 'reservation_delays', 'reservation_alternates',
                   'resource_wait_episodes', 'distinct_agent_resource_footprint_blocks',
                   'reservation_closure_conflicts', 'closure_deferrals')
    for row in full:
        for key in inactive_w2:
            row['traffic'].pop(key, None)
    for runs, seeds in ((dev + da, DEV), (ood + oa + serial, OOD)):
        assert {r['seed'] for r in runs} == set(seeds)
    assert len(dev) == 280 and len(ood) == 980 and len(da) == len(oa) == 240
    assert not any(any(r['safety'].values()) for r in full)
    assert all(r['system_kpis']['little_law']['exact_residual'] == '0' for r in full)
    assert all(r['liveness']['cyclic_wait_for_scc_stalls'] == r['liveness']['cyclic_wait_for_scc_stalls_resolved'] +
               r['liveness']['open_scc_at_horizon'] for r in full)
    assert all(sha256(w.tobytes()).hexdigest() == state['weight_hash'][a] for a, w in state['weights'].items())
    tested = stats(dev + ood)
    from liveness_stress import stress_cases

    stress = stress_cases(state['weights'])
    assert not any(any(r['safety'].values()) for r in stress)
    return {'stage': 'W4_L3_MULTIBOTTLENECK_TRAFFIC_AND_LIVENESS_GATE', 'domains': [6, 7],
            'evidence': 'F1_uncalibrated_parametric', 'sources': SOURCES,
            'seed_partition': {'dev': DEV, 'ood': OOD, 'ood_capacity_assignment': '1 + seed % 2'},
            'timing': {'workers': workers, 'wall_s_this_invocation': elapsed, 'isolated_seed': OOD[0]},
            'checks': {'all_safety_zero': True, 'exact_wip_and_scc_accounting': True, 'frozen_map_hashes_verified': True,
                       'frozen_weight_hashes_verified': True, 'logged_count_daily_dev': len(dev),
                       'logged_count_daily_ood': len(ood), 'logged_count_audit': len(da) + len(oa),
                       'logged_count_isolated_latency': len(serial), 'logged_count_dense_100': len(stress)},
            'source_hashes': state['frozen'], 'dense_100_ood': stress,
            'topologies': topologies, 'training': state['training'], 'weights_sha256': state['weight_hash'],
            'weights': {arm: w.tolist() for arm, w in state['weights'].items()},
            'statistics_contract': {'estimator': 'paired seed mean, two-sided exact conditional Wilcoxon sign enumeration',
                                    'zero_method': 'drop zeros; ties use midranks; round differences at 1e-9',
                                    'ci': '95% percentile bootstrap, 9999 resamples of paired seed clusters',
                                    'holm_p': 'four workshop/size cells per contrast, endpoint, split and capacity/regime',
                                    'holm_endpoint_p': 'all contrasts and four cells for each endpoint and split/profile',
                                    'pooled_holm': 'all contrasts within each endpoint and pooled group'},
            'summaries_daily': summarize(dev + ood), 'summaries_oracle': summarize(da + oa),
            'paired_daily': tested, 'paired_ood_pooled': pooled_ood([r for r in tested if r['split'] == 'OOD']),
            'paired_oracle': stats(da + oa, short=True), 'oracle_regime_interaction': regime_interaction(da + oa),
            'daily_dev': dev, 'daily_ood': ood,
            'oracle_dev': da, 'oracle_ood': oa, 'isolated_latency': serial}


def number(value, digits=2):
    return '—' if value is None else f'{value:.{digits}f}'


def line(stat):
    if stat['delta'] is None:
        return '—'
    lo, hi = stat['ci95']
    return f"{stat['delta']:+.2f} [{lo:+.2f}, {hi:+.2f}] · {stat['holm_p']:.4f}"


def l_table(rows):
    result = ['| 策略 | 通行/小时 | ≤3 h | 辆/日 | 日目标 | 配齐等待 min | 死锁次数/有死锁轮数 | SCC 解除/干预解除 | 活锁刻 | 少数向最长 s |',
              '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for row in rows:
        m = row['mean']
        result.append(f"| `{row['arm']}` | {number(m['flow_per_h'])} | {number(m['deadline_pp'])}% | "
                      f"{number(m['completed'])} | {row['daily_target_met_runs']}/{row['runs']} | "
                      f"{number(m['kitting_min'])} | {row['all_deadlocks']}/{row['runs_with_deadlock']} | "
                      f"{row['all_resolved_scc']}/{row['guard_resolved_scc']} | {row['all_livelock_ticks']} | "
                      f"{number(row['max']['minority_max_s'], 0)} |")
    return '\n'.join(result)


def report(d):
    daily = d['summaries_daily']
    od = [x for x in daily if x['split'] == 'OOD']
    perturbed = [x for x in od if x['capacity_perturbed']]
    selected = [x for x in perturbed if x['arm'] == GUARD]
    f100 = [x for x in perturbed if x['n'] == 100 and x['arm'] in (GUARD, CMA, RL, 'Guard_Unmetered')]
    pool = {(x['arm'], x['reference'], x['metric']): x for x in d['paired_ood_pooled'] if x['group'] == 'all_4_cells'}
    rl_delta = pool[RL, GUARD, 'flow_per_h']
    cma_delta = pool[CMA, GUARD, 'flow_per_h']
    guard_delta = pool[GUARD, PRESSURE, 'flow_per_h']
    joint = [r for r in d['summaries_oracle'] if r['split'] == 'DEV' and r['arm'] == 'Oracle_Joint']
    oracle_dev = {regime: sum(r['oracle_total'].get('joint_extra_decisions', 0) for r in joint if r['regime'] == regime)
                  for regime in ('single', 'coupled')}
    total_guard_runs = sum(x['runs'] for x in selected)
    failed = sum(x['runs_with_deadlock'] for x in selected)
    rl_failure = sum(x['runs_with_deadlock'] for x in perturbed if x['arm'] == RL)
    uptake = {arm: sum(x['telemetry_total'].get('gate_overrides', 0) for x in perturbed if x['arm'] == arm)
              for arm in (CMA, SUP, RL)}
    flow_control = pool[GUARD, 'Guard_FIFO', 'flow_per_h']
    stop_claim = ('RL03 在主通行指标上优于同防护 MaxPressure。' if rl_delta['holm_p'] < 0.05 and rl_delta['delta'] > 0
                  else 'RL03 在主通行指标上低于同防护 MaxPressure。' if rl_delta['holm_p'] < 0.05 and rl_delta['delta'] < 0
                  else '本次配对试验未检出 RL03 相对同防护 MaxPressure 的主通行优势。')
    text = [
        '# RF-MARS W4 · 多瓶颈主动交通控制与 100 车活性研究门',
        '',
        f"在容量 OOD 的四个配对尺度上，完整防护相对 MaxPressure 的主通道有效通行差为 **{line(guard_delta)}** 次/小时。"
        f"同防护下，CMA-ES 的增量为 **{line(cma_delta)}**，RL03 的增量为 **{line(rl_delta)}**。"
        '方括号为配对均值差的 95% CI，末项为 Holm 校正的 p 值。',
        '', stop_claim + f" 在同防护下，方向 MaxPressure 相对撤掉门控的道路对照为 **{line(flow_control)}** 次/小时。"
        f"容量 OOD 中，CMA-ES、监督共享场、RL03 直接改变可行方向的记录分别为 {uptake[CMA]}、{uptake[SUP]}、{uptake[RL]} 次。", 
        '',
        f"正式记录覆盖 {d['checks']['logged_count_daily_dev']} 轮全天 DEV、{d['checks']['logged_count_daily_ood']} 轮全天 OOD、"
        f"{d['checks']['logged_count_audit']} 轮三小时前视审计、{d['checks']['logged_count_isolated_latency']} 轮隔离测速与 "
        f"{d['checks']['logged_count_dense_100']} 轮 100 车并发补充试验。"
        f"全部记录的碰撞、能力、装卸时长和配齐前置违规均为 **0**。容量 OOD 中完整防护有 **{failed}/{total_guard_runs}** 轮出现持续闭合 SCC，RL03 有 **{rl_failure}/{total_guard_runs}** 轮。"
        '证据范围为未做现场标定的 F1 参数化仿真，现场 F3 验收仍待现场数据。',
        '', '## 1 · 问题、全文证据与基准', '',
    ]
    for s in d['sources']:
        ranges = '、'.join(f'{lo}–{hi}' for lo, hi in s['ranges'])
        text.append(f"- **{s['name']}**。{s['mechanism']} 本地全文行 {ranges}。[论文]({s['doi']})")
    text += ['',
             '复用 RF-MARS W2 的资源图、车型参数、最短路、兼容派单、工序事件、四分支配齐 DAG 和货车 KPI。所有策略共用同一派单逻辑，采用固定的未动车辆优先微调（估计成本减 30 秒），运输全过程计入出库、装货、交付和归位。每轮六个 12 辆波次、504 笔背景任务，采用交替方向偏载。Workshop-F 背景任务大部分跨排。全部任务、工艺时长和初始车队在同种子内配对。', '',
             'Workshop-B 为单排链式拓扑，25、50 车。每端离线暂存增加到 28 槽，主干交叉节点设双槽，构成 W4 参数化变体。Workshop-F 为四排互联，50、100 车，名义耦合变体沿第一排与两条纵连将七段主干配成单车道双向共享，其余主干双独立方向车道。全部对照均配实体离线应急避让位。单瓶颈对照只保留一条共享主干，有向支路和工位仍可能拥塞。', '',
             'DEV 2001–2010 只用名义容量。OOD 3001–3010 逐种子重跑名义容量与预设受扰容量，后者按种子奇偶选择两型，部分共享通道允许同向双车，Workshop-F 另收紧交叉节点并增加两条共享瓶颈，Workshop-B 收紧一个主干节点的占用单位。几何、容量及对应策略的逐轮记录可在 JSON 查询。受扰处理综合了扩容和减容，效应依赖具体容量组合。', '',
             '## 2 · 确定性基线与防护', '',
             '- `PIBT_Baseline` 在异步资源图上做局部优先继承、递归让行、可行链回溯，无全局门控。每次最多 20 个递归节点、深度上限 6。基线采用车道占用和可用退出位置，使用相同的底层物理安全检查。',
             '- `Fixed_Phase_Batch` 每 90 秒换向，相邻门相位交替。`MaxPressure_DirGate` 对两个可行方向比较待发车辆数、车辆占用单位、等待年龄及下游负载。达到 180 秒后优先处理最老的可行方向。',
             '- `PDG_Tarjan_DeadlockGuard` 在每次道路事件后显式构建请求资源与占有者的等待图。入口为共享窄道的出端保留车辆槽与占用单位。离线车队使用在途配额，B 两尺度均为 10，F 为 `min(N, 60)`。闭环遇到下一次机会优先从最低优先级成员安排安全侧退，并保留该车原有任务与工序。必要时，独占路段可预约源端位置并退回。',
             '- `Guard_ResolveOnly` 单开 Tarjan 反应式修复，`Guard_PreventOnly` 单开出口预留及在途配额，`Guard_FIFO` 开启全套防护并撤掉方向门控，保留基础优先级。`Guard_Unmetered` 保留出口预留与修复，F/100 的配额提高到 100。', '',
             '碰撞以节点、车道槽数和足迹单位越界及共享车道对向重叠定义。所有移动有物理容量复核。闭合 SCC 连续 60 秒计死锁，一次 SCC 成员集合消失计一次图上解除，另留干预标识。可用动作存在但为门控拒绝的等待单独进入方向和超龄计数。活锁刻以 30 秒采样，定义为同一任务段重访资源后，仍在行进的车辆出现于两刻观察窗内。', '',
             '少数方向在请求登记时按该门过去 600 秒中已登记请求数判定，平票不列为少数。等待到准入、临时绕行或 24 小时结束。绕行和期末未获准的样本为右删失，表中最长值含可见的等待下界。180 秒优先级上限只覆盖可行门控竞争，无法约束出口物理阻塞和入路等待。', '',
             '## 3 · 训练前反事实头寸', '',
             '同一个仿真状态上回放基准动作、优先排序和一门/两门方向动作。每 60 秒可刷新一次，审计触发至少间隔 300 秒。有双向请求的门进入候选，按排队量取前两门。动作执行 60 秒，累计 180 秒回报，回放可见真实后续外生释放和工艺种子。并列优先保留较小动作索引。每轮窗口为前三小时，分别记录候选最优回报与执行首段动作后的闭环结果。', '',
             '回报为 `0.16×去重主干完成穿越 + 交付 + 0.5×完工 − 0.0015×道路就绪等待车秒 − 0.5×成功避让`。候选受相同安全与活性防护覆盖，回放是有界的有限候选审计，其结果对该动作集有效。', '',
             '| 阶段 | 制式 | N/拓扑 | 触发 | 双门同时请求 | 有效回报增量次数 | 两门额外增量次数 | 累计候选增量 | 两门额外累计 | 闭环相对防护 次/小时 |',
             '|---|---|---|---:|---:|---:|---:|---:|---:|---|']
    for r in d['summaries_oracle']:
        if r['arm'] != 'Oracle_Joint':
            continue
        a = r['oracle_total']
        st = next(x for x in d['paired_oracle'] if x['split'] == r['split'] and x['profile'] == r['regime']
                  and x['workshop'] == r['workshop'] and x['n'] == r['n'] and x['arm'] == 'Oracle_Joint'
                  and x['reference'] == GUARD and x['metric'] == 'flow_per_h')
        text.append(f"| {r['split']} | {r['regime']} | {r['n']}/{r['workshop']} | {a.get('decisions', 0)} | "
                    f"{a.get('two_contested_gates', 0)} | {a.get('effective_reward_gain_decisions', 0)} | "
                    f"{a.get('joint_extra_decisions', 0)} | {a.get('gain_reward', 0):.2f} | "
                    f"{a.get('joint_extra_reward', 0):.2f} | {line(st)} |")
    text += ['', f"训练前的 DEV 回放中，两门联合动作相对单门和排序候选带来的严格额外改善为单瓶颈 {oracle_dev['single']} 次、耦合 {oracle_dev['coupled']} 次。"
             '闭环差包含策略改变后续状态的影响，有限窗回报优势与日级吞吐分别报告。主对照为同防护 MaxPressure。无防护 MaxPressure 的全天数据用于量化防护和流控的影响。', '',
             '| DEV 闭环交互 | 双门相对单门的耦合增量 · 次/小时 |', '|---|---|']
    for r in d['oracle_regime_interaction']:
        if r['split'] == 'DEV' and r['reference'] == 'Oracle_OneGate' and r['metric'] == 'flow_per_h':
            text.append(f"| {r['workshop']}/{r['n']} | {line(r)} |")
    text += ['',
             '## 4 · 可控性与范式比较', '',
             '共享场把占用、占用单位、发起请求、下游请求、请求年龄、货车任务请求和近期流量归集到节点。拼接固定邻域均值，以一个固定宽度线性映射每 60 秒计算一次三通道全图场。出入口端点读出门控偏好，目标邻接端点场差与货物状态读出车辆优先分数，进而重新排序。图处理复杂度为 O(|V|+|E|)，两张图最大节点度有常数界，因此场计算为 O(|V|)。从就绪车辆聚合输入需 O(N)，候选排序与资源检查另计。三通道共享场与原论文的卷积、软路径和 Sinkhorn 分层属于不同实现。', '',
             '学习策略可改变可行竞争的方向、短暂保留优选方向和可移动 AGV 的优先序。等待较老方向、占用越界、出口预留与 Tarjan 规则由执行器决定。门控短暂保留仅限对向亦有请求且立即可行动一方的最大等待小于 18 秒。所有学习臂和 Oracle 使用与确定性防护相同的执行器。', '',
             'CMA-ES 使用七维参数和完整协方差更新。每分钟基于近期定向流量、入路请求、年龄和下游占用重算方向代价，线上仅更新代价。共享场监督臂以 DEV Oracle 被选动作拟合同一架构。RL03 在独立采样的三小时 DEV 轨迹上以 γ=0.94 优化多步折扣回报，使用交叉拟合的状态价值基线、熵项和 Adam。最后一轮参数直接冻结，OOD 用确定性 argmax。学习比较使用一个训练初始化，推断区间表示需求种子变化。', '',
             '| DEV 校准臂 | 仿真轮/标签 | 训练范围 |', '|---|---:|---|',
             f"| `{CMA}` | {d['training'][CMA]['episodes']} 轮 | 6 代 × 9 候选，每候选 10 个配对种子 |",
             f"| `{SUP}` | {d['training'][SUP]['examples']} 标签 | DEV 单瓶颈和耦合回放 |",
             f"| `{RL}` | {d['training'][RL]['episodes']} 轮 | 9 次更新，每次 20 条采样轨迹 |", '',
             '## 5 · 全天 OOD · 安全、活性与业务效率', '',
             '有效主通道流量为正常计划在同一装卸或返回任务段内首次实现的同一有向主干段穿越数，剔除修复移动和同向重复穿越。额外记录双向代数差、背景交付和装载流量。≤3 h 以观测到完整考核窗的到达货车为分母，未完成者计失败。配齐等待取进入组装的货车，起点为最早的返件。', '',
             '下表流量、准时率、日完工与配齐等待为逐种子均值，少数向为跨种子最大可见等待。死锁、SCC、活锁刻均为种子合计。日目标为日完工至少 50 辆的轮数。每一组 10 轮。']
    for condition, label in ((False, '名义容量'), (True, '受扰容量')):
        for workshop, n in SCALES:
            rows = [r for r in od if r['capacity_perturbed'] == condition and (r['workshop'], r['n']) == (workshop, n)]
            text += ['', f'### {label} · {workshop} · N={n}', '', l_table(rows)]
    text += ['', '## 6 · 统计与机制归因', '',
             '差值定义为左臂减右臂，需求种子为配对簇。每格重采样 9,999 次形成双侧百分位 95% CI。Wilcoxon 精确枚举非零差值符号，平秩取平均秩。主表用容量 OOD 四场景逐种子平均，随后在每指标内对全部策略对比做 Holm–Bonferroni。JSON 提供各个规模及 N=50 合并估计，并同时给出四尺度家族和跨策略端点家族的校正值。配齐与饥饿不可观测的种子单元保留为空并记录实际配对数。', '',
             '| 左臂 − 右臂 | 有效通行差 次/h | ≤3 h 差 pp | 完工差 辆/日 | 死锁差 次/轮 | 少数向最大等待差 s |',
             '|---|---|---|---|---|---|']
    for r in d['paired_ood_pooled']:
        if r['group'] == 'all_4_cells' and r['metric'] == 'flow_per_h':
            arm, ref = r['arm'], r['reference']
            vals = ' | '.join(line(pool[arm, ref, m]) for m in ('flow_per_h', 'deadline_pp', 'completed',
                                                               'deadlocks', 'minority_max_s'))
            text.append(f'| `{arm}` − `{ref}` | {vals} |')
    text += ['', '### 同防护下的干预暴露', '',
             '| 拓扑/N | 策略 | 有效竞争判决 | 改向 | 短时保留 | 首优先车变化 | 少数向删失 |',
             '|---|---|---:|---:|---:|---:|---:|']
    for r in perturbed:
        if r['arm'] in (GUARD, CMA, SUP, RL, 'RL03_GatesOnly', 'RL03_PriorityOnly'):
            c = r['telemetry_total']
            text.append(f"| {r['workshop']}/{r['n']} | `{r['arm']}` | {c.get('contested_gate_arbitrations', 0)} | "
                        f"{c.get('gate_overrides', 0)} | {c.get('brief_directional_holds', 0)} | "
                        f"{c.get('changed_first_priority', 0)} | {r['right_censored_minority']} |")
    text += ['',
             '防护的处理效应由全套防护与无防护压力门控之间的配对差估计。`Guard_PreventOnly` 与 `Guard_ResolveOnly` 用于区分预留与配额的联合预防效应、以及事后恢复效应，两者可交互。`Guard_FIFO` 在保留全套防护后移除方向门控，直接检验 OR 流控增量。RL03 的两个消融使用同一冻结权重，只屏蔽一个读出，读出交互不要求可加。', '',
             '## 7 · 100 车活性、时延与证据边界', '',
             '| 容量 OOD 一百车策略 | 全车启动轮数 | 在途峰值 | 死锁轮数 | 活锁刻 | 期末开放死锁最大 |',
             '|---|---:|---:|---:|---:|---:|']
    for r in f100:
        text.append(f"| `{r['arm']}` | {r['runs_with_all_agvs_moved']}/{r['runs']} | {r['peak_road_max']} | "
                    f"{r['runs_with_deadlock']}/{r['runs']} | {r['all_livelock_ticks']} | {r['max']['open_deadlocks']:.0f} |")
    text += ['',
             '100 车并发补充试验在前三个容量 OOD 种子的前 120 秒额外释放 240 笔跨排偏载背景运输，保留同一货车流程与车型约束，考察三小时内的活性。 任务同时指派数含仍在离线泊位等待的车辆。', '',
             '| 策略 | 同时有任务峰值 | 同时在途峰值 | 全车启动轮数 | 死锁次数/开放次数 | 有效通行 次/h |',
             '|---|---:|---:|---:|---:|---:|']
    for arm in (GUARD, 'Guard_Unmetered', RL):
        records = [r for r in d['dense_100_ood'] if r['arm'] == arm]
        committed = max(r['peak_simultaneously_assigned'] for r in records)
        on_road = max(r['peak_simultaneously_on_road'] for r in records)
        all_moved = sum(r['distinct_agents_moved'] == 100 for r in records)
        deadlocked = sum(r['liveness']['deadlock_episode_count'] for r in records)
        remaining = sum(r['liveness']['open_deadlock_at_horizon'] for r in records)
        flow = mean(r['crossings_per_h'] for r in records)
        text.append(f'| `{arm}` | {committed} | {on_road} | {all_moved}/{len(records)} | '
                    f'{deadlocked}/{remaining} | {flow:.2f} |')
    text += ['',
             '同一台机器以单进程重跑首个 OOD 种子的前三小时。P95 来自活跃道路决策事件，含观测、方向择优、安全验算、Tarjan 与移动提交，Oracle 含候选回放。工序事件处理与兼容派单在计时区外。逐种子全天时延同样保留，受并行竞争影响。', '',
             '| N=100 隔离测速策略 | 名义 P95 ms | 受扰 P95 ms | 名义/受扰活跃决策数 |',
             '|---|---:|---:|---:|']
    serial = {r['arm']: [] for r in d['isolated_latency']}
    for r in d['isolated_latency']:
        serial[r['arm']].append(r['traffic'])
    for arm, (a, b) in serial.items():
        text.append(f"| `{arm}` | {number(a['active_road_decision_p95_ms'], 3)} | "
                    f"{number(b['active_road_decision_p95_ms'], 3)} | {a['n_active_road_decisions']}/{b['n_active_road_decisions']} |")
    text += ['',
             '等待图使用资源占用者的保守并集。SCC 可因成员交换而产生多次记录，撤销一个请求也可能让 SCC 解体。图解除计数、干预解除计数和死锁持续阈值各有独立含义。活锁刻只覆盖所定义的重访窗口。有限需求和有限仿真时域中的零持续闭环为实测活性证据。无死锁形式证明、任意初始条件的返航保证、连续空间车辆控制和现场人车混行均超出本次验证范围。', '',
             '最长少数向等待受策略改变请求人群影响，方向准入的 180 秒年龄上限不能作为端到端服务承诺。车队规模表示可调度车辆数量，表中的在途峰值用于核对同一时刻进入道路系统的数量。容量、到达波形、离线避让位与并发配额共同限定结论。', '',
             '逐种子货车 KPI、完整对比、候选回放统计、控制遥测、最长等待、代表性等待环证据和参数哈希见 [result.json](result.json)。复现入口为 [run_w4_gate.py](run_w4_gate.py)。', '']
    return '\n'.join(text)
