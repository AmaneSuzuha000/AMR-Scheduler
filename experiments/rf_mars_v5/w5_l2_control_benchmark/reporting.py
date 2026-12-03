"""Aggregate the registered W5 comparisons and write the reproducible deliverables."""
from __future__ import annotations

from collections import Counter
from itertools import product
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ARMS = ['AdaptiveTrafficShield_Ref', 'ORCA_Hetero', 'BVC_Hetero', 'CBF_QP_Formal', 'ShortHorizon_MPC',
        'CBF_Rule', 'CBF_Supervised', 'CBF_Residual_RL']
ABLATIONS = ['RL_no_preyield', 'RL_no_lateral', 'RL_FIFO', 'RL_no_precision']
SCENARIOS = ('corridor', 'junction', 'docking')
CN = {'corridor': '对向走廊', 'junction': '遮挡四向路口', 'docking': '停靠交接湾', 'all': '三工况合并'}


def unsafe(r):
    return bool(r['collision_contacts'] or r['unresolved_intervals'])


def mean(values):
    values = list(values)
    return float(np.mean(values)) if values else None


def min_value(rows, field):
    values = [r[field] for r in rows if r[field] is not None]
    return min(values) if values else None


def summary(rows, timings=()):
    def total(key):
        return sum(r[key] for r in rows)
    contacts = [r for r in rows if r['collision_contacts']]
    sample = [v for r in timings for v in r.get('timing_samples_ms', [])]
    return dict(
        n=len(rows), unsafe_runs=sum(map(unsafe, rows)), contacts=total('collision_contacts'),
        pair_contacts=total('pair_contacts'), wall_contacts=total('wall_contacts'), unresolved=total('unresolved_intervals'),
        worst_swept_pair_m=min_value(rows,'swept_pair_m'), worst_swept_wall_m=min_value(rows,'swept_wall_m'),
        worst_pair_lower_m=min_value(rows,'continuous_pair_lower_m'), worst_wall_lower_m=min_value(rows,'continuous_wall_lower_m'),
        first_contact_external_runs=sum(r['first_contact_external']==1 for r in contacts),
        first_contact_fully_unobserved_pair_runs=sum(r['first_contact_visible_directions']==0 for r in contacts),
        first_contact_infeasible_runs=sum(r['first_contact_infeasible_commands']>0 for r in contacts),
        contexts=[{key:r[key] for key in ('scenario','seed','first_contact_interval_start_s','first_contact_agent_idx',
                    'first_contact_other_idx','first_contact_visible_directions','first_contact_infeasible_commands',
                    'first_contact_external')} for r in contacts],
        fleet=total('fleet'), complete=total('completed'), macro_completion=mean(r['completion_fraction'] for r in rows),
        micro_completion=total('completed')/total('fleet'), reward=mean(r['reward'] for r in rows),
        stall_s=mean(r['stall_vehicle_s'] for r in rows), mutual_stall_s=mean(r['mutual_stall_s'] for r in rows),
        mutual_stall_runs=sum(r['mutual_stall_s']>0 for r in rows),
        moving_no_progress_s=mean(r['moving_no_progress_vehicle_s'] for r in rows),
        finished_episode_mean_time_s=mean(r['time_s'] for r in rows if r['completed']==r['fleet']),
        queue_s=mean(r['queue_vehicle_s'] for r in rows), max_queue_s=max(r['max_bay_wait_s'] for r in rows),
        over_18s=total('queue_over_18s'), dock_success=total('dock_success'), dock_attempts=total('dock_attempts'),
        dock_failed=total('dock_failed'), dock_recovered=total('dock_recovered'), dock_aborted=total('dock_aborted'),
        retry_recovered_mean_s=total('retry_recovered_s')/max(1,total('dock_recovered')) if total('dock_recovered') else None,
        retry_censored_s=total('retry_censored_s'),
        dock_mean_time_s=total('dock_until_success_s')/total('dock_success') if total('dock_success') else None,
        linear_rms=float(np.sqrt(total('linear_acceleration_sq_sum')/max(1,total('controller_calls')))),
        yaw_rms=float(np.sqrt(total('yaw_rate_change_sq_sum')/max(1,total('controller_calls')))),
        isolated_p95_ms=float(np.quantile(sample,.95)) if sample else None, isolated_ticks=len(sample),
        infeasible=total('infeasible_commands'), controller_calls=total('controller_calls'),
        residual_proposals=total('residual_proposals'), residual_filtered=total('residual_filtered'),
        realized_command_delta=total('executed_command_delta_norm_sum'),
        residual_v_sum=total('abs_residual_v_sum'), residual_yaw_sum=total('abs_residual_yaw_sum'),
        action_counts=dict(Counter(str(int(e[2])) for r in rows for e in r['decisions'])))


def group(rows, timing=()):
    return {scope: {a: summary(x, [r for r in timing if r['arm']==a and (scope=='all' or r['scenario']==scope)])
                    for a in sorted({r['arm'] for r in rows})
                    if (x:=[r for r in rows if r['arm']==a and (scope=='all' or r['scenario']==scope)])}
            for scope in ('all', *SCENARIOS)}


def choose_oracle(rows):
    by_case = {}
    for r in rows:
        key = r['arm'],r['seed'],r['scenario']
        score = not unsafe(r),r['reward'],-r['candidate_action']
        if key not in by_case or score>by_case[key][0]:
            by_case[key] = score,r
    return {(arm, seed, sc):r for (arm,seed,sc),(_,r) in by_case.items()}


def compare(a,b,metric,scope='all'):
    allowed = sorted(set(a) & set(b))
    if scope!='all':
        allowed = [key for key in allowed if key[1]==scope]
    by_seed = {}
    scale = 100 if metric=='completion_fraction' else 1
    for seed,sc in allowed:
        by_seed.setdefault(seed,[]).append((a[seed,sc][metric]-b[seed,sc][metric])*scale)
    d = np.array([mean(v) for v in by_seed.values()])
    bootstrap = np.random.default_rng(9067).choice(d, size=(20000,len(d))).mean(axis=1)
    diff = float(d.mean())
    signs = np.asarray(list(product((-1,1), repeat=len(d))))
    exact_p = float(np.mean(np.abs(signs @ d/len(d))>=abs(diff)-1e-10))
    return {'mean': diff,'ci95':np.quantile(bootstrap,[.025,.975]).tolist(), 'exact_p':exact_p,
            'seed_pairs':len(d),'positive':int((d>1e-10).sum()), 'negative':int((d<-1e-10).sum()),
            'diff_by_seed':{str(seed):float(value) for seed,value in zip(by_seed,d)}}


def lookup(rows,arm):
    return {(r['seed'],r['scenario']):r for r in rows if r['arm']==arm}


def holm(rows):
    running = 0.
    for k,r in enumerate(sorted(rows,key=lambda r:r['exact_p'])):
        running = max(running,min(1.,(len(rows)-k)*r['exact_p']))
        r['holm_p'] = running


def pair_main(rows,strongest):
    comparisons = [('CBF_QP_Formal', ARMS[0]), ('ShortHorizon_MPC', ARMS[0]), ('ORCA_Hetero', ARMS[0]),
                   ('CBF_Residual_RL','CBF_QP_Formal'), ('CBF_Residual_RL', 'CBF_Rule'),
                   ('CBF_Residual_RL','CBF_Supervised'), ('CBF_Residual_RL',strongest)]
    out = {}
    for a,b in dict.fromkeys(comparisons):
        out[f'{a} - {b}']={metric:compare(lookup(rows,a),lookup(rows,b),metric)
                            for metric in ('completion_fraction','reward')}
    holm([r['completion_fraction'] for r in out.values()])
    holm([r['reward'] for r in out.values()])
    return out


def oracle_comparison(rows,candidates):
    choices = choose_oracle(candidates)
    out = {}
    for arm in ('CBF_QP_Formal','ShortHorizon_MPC'):
        out[arm] = {}
        base = lookup(rows,arm)
        best = {(seed,sc):r for (a,seed,sc),r in choices.items() if a==arm}
        for sc in SCENARIOS:
            keys = [k for k in best if k[1]==sc]
            assert all(not (unsafe(best[k]) and not unsafe(base[k])) for k in keys)
            out[arm][sc] = {
                'reward':compare(best,base,'reward',sc), 'completion':compare(best,base,'completion_fraction',sc),
                'queue':compare(best,base,'queue_vehicle_s',sc), 'stall':compare(best,base,'stall_vehicle_s',sc),
                'safe_candidates_won':sum(not unsafe(best[k]) and best[k]['reward']>base[k]['reward']+1e-10 for k in keys),
                'selected':{str(k[0]):best[k]['candidate_action'] for k in keys},
                'best_summary':summary([best[k] for k in keys])}
    return out


def ablate(rows):
    full = lookup(rows,'CBF_Residual_RL')
    targets={'RL_no_preyield':'corridor','RL_no_lateral':'corridor','RL_FIFO':'docking','RL_no_precision':'docking'}
    return {a: {key:compare(full,lookup(rows,a),key,sc) for key in (
        'completion_fraction','reward','stall_vehicle_s','queue_vehicle_s','dock_failed','retry_recovered_s')}
        for a,sc in targets.items()}


def fmt(x, places=3):
    return f'{x:.{places}f}' if x is not None else '—'


def effect(m, with_p=False):
    text=f"{m['mean']:+.3f} [{m['ci95'][0]:+.3f}, {m['ci95'][1]:+.3f}]"
    return text+f" · {m.get('holm_p',m['exact_p']):.4f}" if with_p else text


def table_control(stats):
    head = ['| 控制器 | 接触轮/总轮 | 接触车/墙 | 净空下界车/墙 m | 完成 | 停滞车秒/轮 | 互停秒/轮 | 运动无推进车秒/轮 | 加速度/角速变化率 RMS | 单进程 P95 ms |',
            '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for a in ARMS:
        s = stats[a]
        head.append(f"| `{a}` | {s['unsafe_runs']}/{s['n']} | {s['pair_contacts']}/{s['wall_contacts']} | "
                    f"{fmt(s['worst_pair_lower_m'])}/{fmt(s['worst_wall_lower_m'])} | {s['complete']}/{s['fleet']} | "
                    f"{fmt(s['stall_s'],2)} | {fmt(s['mutual_stall_s'],2)} | {fmt(s['moving_no_progress_s'],2)} | "
                    f"{fmt(s['linear_rms'])}/{fmt(s['yaw_rms'])} | {fmt(s['isolated_p95_ms'],4)} |")
    return head


def write_report(result):
    d = result['dev_summary']
    s = result['ood_summary']
    w = result['recommendations']
    head = result['oracle_headroom']
    pairs = result['paired_ood']
    ab = result['ablation_ood']
    lines = [
        '# MAP-02 v3 · W5 连续控制与停靠交接研究门', '',
        f"**域 08/09 总裁决。** 连续实地部署 **{w['field_deployment']}**，局部确定性让行复验 **{w['structured_coordination']}**，"
        f"残差 RL 作为主线 **{w['residual_rl']}**，参数化停靠模型进入半实物准备 **{w['docking_f2']}**。"
        f"DEV 以接触轮数优先、然后按完成率和回报选出的局部控制基线为 `{w['strongest_deterministic_dev']}`，"
        f"两种待审控制器中的优先基线为 `{w['strongest_cbf_mpc_dev']}`。", '',
        f"本次记录 {len(result['dev_rollouts'])} 轮 DEV 基线及闭环策略、{len(result['oracle_dev_candidates'])} 轮 DEV 有限候选、"
        f"{len(result['ood_rollouts'])} 轮 OOD 主实验及消融、{len(result['oracle_ood_candidates'])} 轮 OOD 有限候选、"
        f"{len(result['mechanism_rollouts'])} 轮机制反事实、{len(result['timing_replays'])} 轮单进程复测和 {result['train_episodes']} 轮 DEV 强化学习探索。"
        f"一条同步命令用 {result['worker_processes']} 个子进程运行到写报告前耗时 {result['wall_clock_seconds_before_reporting']:.1f} s。"
        '证据范围为未现场标定的 F2 参数化局部仿真。整车周转 ≤3 h、24 h 完工 ≥50 辆与配齐等待由 W2–W4 的 F1 工艺试验计量。', '',
        '## 1 · 问题和工况', '',
        '- 域 08 检验 0.25 s 观测与 0.25 s 执行延迟下的异构对向通过和路口避碰。域 09 检验单湾让行顺序、末端姿态、失败恢复与等候。'
        '用 AST 只读提取 v2 走廊和支线坐标及 2.4 m 标称宽度。走廊以 `mid_corridor_central` 中点为原点，路口以 `mid_corridor_east_a` 起点为原点，交接以 `dock_press_in` 起点及支线增量构造。'
        '各局部墙线、出口和等待位为 v3 参数，完整绝对工厂几何留待现场测绘。 [冻结 MAP-02 v2](../../../tools/wheelset_scene/workshop_v2_layout.py#L121) · [逐种子几何与哈希](result.json)', '',
        '- 对向两车包含 Heavy–Heavy 和不同车型组合，路口四车分别沿双向通道行驶且有一个非互惠、恒速横穿对象，单停靠湾串行服务三车。'
        'DEV 2001–2010 采用名义几何及配对随机状态。OOD 3001–3010 对走廊施加宽度和分段中心线变化，对路口施加角部不对称与外来车时序/速度变化，对停靠湾施加入口、初态与误差变化。'
        '感知使用延迟视线遮挡及 5.8 m 距离门槛。可见车队车辆共享上一拍执行与已排队指令用于补偿，外来对象沿最近观察速度预测。理想共享命令通道是模型假设。', '',
        '- 采用连续时间圆形外包络单轮车，控制周期 0.25 s。角速度拍内恒定，线速度拍内线性变化，位移解析积分。Heavy/Medium/Light 半径为 0.46/0.38/0.30 m，前向上限 0.91/1.19/1.51 m/s，'
        '反向上限 0.43/0.48/0.52 m/s，角速上限 1.06/1.34/1.63 rad/s，加速上限 0.38/0.56/0.76 m/s²，制动上限 0.62/0.88/1.12 m/s²。'
        r'每拍分五段，对墙做运动弦与墙段的精确距离，车对做同一时刻相对运动弦与原点的精确距离。各车加速度范数上界 $A$ 给出弦偏差界 $A\Delta t^2/8$。'
        '接触边界递归细分，记录真实轨迹采样命中和未决，任一出现即终止该轮。表中报告含弦误差的净空下界，JSON 同时保留精确弦段扫掠值。位置到达出口后移出局部工况。', '',
        '- 湾口预对齐使用半角 0.22 rad 的接近锥，要求朝向误差 <0.22 rad 且距预对齐点 <0.19 m。末端限速，接合门槛为纵向误差 <0.115 m、横向误差 <0.09 m、航向误差 <0.14 rad 和绝对速度 <0.16 m/s。'
        r'基础独立定位噪声 $\sigma_{xy}=0.031$ m、$\sigma_\theta=0.058$ rad，按精停、重试和 OOD 噪声系数变化。带噪误差越阈提高 Bernoulli 失败概率。重试实体倒退至距停靠目标 0.77 m 的位置，经稳定等待后降速再入，最多三次尝试，然后退出释放湾位。'
        '所有策略共享按车辆和尝试编号刻入的噪声、失败均匀数、时长随机数和同一湾位状态机。 [本地全文 10408，行 18–24](https://doi.org/10.24425/bpasts.2026.2514)', '',
        '## 2 · 确定性控制基线', '',
        '| 控制器 | 优化和约束 | 保证所依赖的条件 |', '|---|---|---|',
        '| `AdaptiveTrafficShield_Ref` | 由高到低枚举速度缩放，用同一动态模型预测扫掠，检查延迟和停止距离包络 | 固定制动界和邻居外推，候选集可行时生效 |',
        '| `ORCA_Hetero` | 2.25 s 速度障碍、半径与车型制动能力确定异构互惠分担，外来对象由受控车承担全部责任，二维半平面多边形内选择最近速度 | ORCA 的平面速度经有界单轮车投影；投影后的速度需独立扫掠复核 |',
        '| `BVC_Hetero` | 沿邻车中心连线建立带外包络、时延距离和异构停止距离的缓冲半平面，投影单拍终点 | 过度膨胀可能使单步可达集与缓冲区域无交集 |',
        '| `CBF_QP_Formal` | 最小化 $\\|u-u_{ref}\\|^2$，以位移仿射下界落实 $h_{k+1}\\ge(1-0.31)h_k$。可见互惠车对各分担衰减额度的一半，墙使用到最近点的支持半平面 | 一拍末端衰减依赖同时可见、正确预测和双方可行。角速度信赖区内有二阶余项界，包络含 0.07 m 余量。中途扫掠独立审核 |',
        '| `ShortHorizon_MPC` | H=5，每步解析推进，20 组反馈基元联合搜索速度和角速度；约束五步预测扫掠和终端延迟制动包络 | 有限基元、1.25 s 预测和恒速外推，终端约束依赖邻居模型 |', '',
        r'以车对间隙 $h=\Vert p_i-p_j\Vert-r_i-r_j-0.07$ 为例，沿当前相对位置单位向量 $n$，两车约束分别为 $n\cdot\Delta p_i\ge-0.31h/2$ 与 $-n\cdot\Delta p_j\ge-0.31h/2$。相加后由范数的支持不等式得到下一拍的衰减保证。' +
        '墙段用最近点分离方向，非互惠对象用已观测速度外推且不分摊衰减额度。各臂共享参考航向、动力学、上限、延迟、观测、几何和失败随机数。空可行集进入有界制动并记录，审计器无控制权。'
        'ORCA 原始平面互惠及局部避碰的活性问题见本地全文 8712，行 95–125、149–170。CBF 输入约束与可行性问题见本地全文 14196，行 94–115。'
        'MPC 为有限控制基元求解，ORCA 为差速适配，CBF 为局部条件成立时的离散端点保证。 [ORCA/局部规划](https://doi.org/10.1109/case49439.2021.9551564) · [GCBF+](https://doi.org/10.1109/tro.2025.3530348)', '',
        '## 3 · 训练前 Oracle 头寸', '',
        '以每个种子同一初态、同一外生噪声完整回放候选。走廊 7 档覆盖无动作、两侧偏移和两种优先顺序/提前让行强度。停靠 48 档由三次顺序及速度档组合构成（6×4×2）。路口只回放原动作，残差菜单未覆盖路口。'
        '先选无接触且无未决方案，再最大化回报。回报每成功完成一车 +20，未完成每车每秒 −0.065，首个接触或未决额外 −65 并计剩余暴露惩罚。'
        '零号候选逐指标对齐原基线。Oracle 使用事后结果筛选，给出该有限菜单的可达头寸。', '',
        '| 分割 | 底层 | 工况 | 候选增益轮/10 | 完成率差 pp，95% CI | 回报差，95% CI | 等候车秒差，95% CI |',
        '|---|---|---|---:|---:|---:|---:|',
    ]
    for split in ('dev','ood'):
        for arm, details in head[split].items():
            for sc, r in details.items():
                lines.append(f"| {split.upper()} | `{arm}` | {CN[sc]} | {r['safe_candidates_won']} | {effect(r['completion'])} | "
                             f"{effect(r['reward'])} | {effect(r['queue'])} |")
    lines += ['', '## 4 · 可控性审计', '',
              '训练只在走廊起步和停靠湾释放时选择动作。走廊动作以对向相对纵距衰退，速度偏置最多 0.67 m/s，角速度偏置最多 0.89 rad/s，相对有界基础指令求和后进入原 CBF-QP，信赖区锚点保持一致。'
              '停靠动作调整可入湾排名和精停限速，低层运动也经同一 CBF-QP。安全层独立于策略，由 C++ 自检验证空残差投影一致性、动力学积分和扫掠穿越检测。', '',
              '## 5 · 范式比较', '',
              '确定性 `CBF_Rule` 选择固定通行侧与停靠最短预计接近时间加精停。`CBF_Supervised` 在 DEV 有限 Oracle 标签上做带掩码和正则的线性多项分类。'
              '`CBF_Residual_RL` 在同一个动作菜单中使用 ε-greedy 和 26 轮闭环蒙特卡洛回报回归，12 维特征、每动作一组线性系数。队列动作的回报包含后续释放决定。'
              '两者权重均在生成 OOD 工况前冻结。未将接触不可行误记为安全过滤成功。', '',
              '| DEV 控制器 | 接触或未决轮 | 完成/车辆 | 平均回报 | CBF/其他约束不可行拍车数 |', '|---|---:|---:|---:|---:|']
    for arm in ARMS:
        v=d['all'][arm]
        lines.append(f"| `{arm}` | {v['unsafe_runs']}/{v['n']} | {v['complete']}/{v['fleet']} | {v['reward']:.3f} | {v['infeasible']} |")
    lines += ['', '## 6 · 冻结 OOD', '',
        '安全列计首个受影响 0.05 s 基础区间内的接触对象，未决见 JSON。停滞为活动导航车速低于 0.075 m/s 持续 ≥2 s 后累计车秒。互停为距离 <2.55 m 的两台导航车均低速 ≥4 s 后的全局秒，作为实证死锁代理。'
        '运动无推进为仍在移动且 7 s 未将当前目标距离改善 0.11 m 的车秒，作为活锁代理。站内服务、计划等待与运动停滞分开。'
        '接触终止使停滞时长右删失。队列超龄为等待 >18 s 的车辆数。P95 从单进程复跑种子 3001–3003 的逐拍计时合并计算，包含状态预测、决策与求解，排除动力学推进与审计。', '']
    for sc in ('all', *SCENARIOS):
        lines += [f'### {CN[sc]}', '', *table_control(s[sc]), '']
    lines += ['### 停靠服务和恢复', '',
              '| 控制器 | 成功/请求 | 尝试 | 失败尝试 | 恢复/中止 | 恢复均时 s | 截尾重试 s | 首次接合至成功均时 s | 排队车秒/轮 | 最长等待/超龄次数 |',
              '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for arm in ARMS:
        v=s['docking'][arm]
        lines.append(f"| `{arm}` | {v['dock_success']}/{v['fleet']} | {v['dock_attempts']} | {v['dock_failed']} | "
                     f"{v['dock_recovered']}/{v['dock_aborted']} | {fmt(v['retry_recovered_mean_s'],2)} | {fmt(v['retry_censored_s'],2)} | "
                     f"{fmt(v['dock_mean_time_s'],2)} | {fmt(v['queue_s'],2)} | {fmt(v['max_queue_s'],2)}/{v['over_18s']} |")
    lines += ['', '### 配对净增量', '',
              '两个主指标分别在种子内对三工况等权取平均，随后以种子为单位复样（20,000 次，百分位 95% CI）。'
              '双侧符号翻转穷举 $2^{10}$ 种配对，两个指标分别进行 Holm 校正。表中的完成数另使用车辆数直接计数。', '',
              '| 策略差 | 完成率差 pp，95% CI · Holm p | 回报差，95% CI · Holm p |', '|---|---:|---:|']
    for arm, delta in pairs.items():
        lines.append(f"| `{arm}` | {effect(delta['completion_fraction'],True)} | {effect(delta['reward'],True)} |")
    lines += ['', '## 7 · 机制归因和门控裁决', '',
              '| 同一冻结策略减消融 | 工况 | 完成率差 pp | 回报差 | 停滞车秒差 | 排队车秒差 | 失败尝试差 |',
              '|---|---|---:|---:|---:|---:|---:|']
    for a,m in ab.items():
        lines.append(f"| `{a}` | {CN['corridor' if a in ABLATIONS[:2] else 'docking']} | {effect(m['completion_fraction'])} | "
                     f"{effect(m['reward'])} | {effect(m['stall_vehicle_s'])} | {effect(m['queue_vehicle_s'])} | {effect(m['dock_failed'])} |")
    rl = s['all']['CBF_Residual_RL']
    junction = s['junction']['CBF_QP_Formal']
    lines += ['', f"冻结 RL 的走廊残差提出 {rl['residual_proposals']} 次，其中 {rl['residual_filtered']} 次被 QP 改写，"
              f"相对基础控制的输出差范数累计 {rl['realized_command_delta']:.2f}。"
              f"CBF 路口首接触中，涉及外来对象的轮次为 {junction['first_contact_external_runs']}，"
              f"在拍内命令形成时接触车对双向均不可见的轮次为 {junction['first_contact_fully_unobserved_pair_runs']}，"
              f"至少一个参与车该拍执行不可行回退的轮次为 {junction['first_contact_infeasible_runs']}。"
              '首接触见证同时记录可见性和回退。以下反事实分别移除遮挡过滤和观测延迟，保持物理墙、检测距离、执行延迟、路径以及外来对象不变。', '',
              '| 路口控制器 | 原协议 | 移除遮挡 | 观测零延迟 | 两项同时 |', '|---|---:|---:|---:|---:|']
    causes=result['mechanism_summary']['junction']
    for a in ARMS[:5]:
        values = [s['junction'][a]]+[causes[f'{a}/{cue}'] for cue in (
            'full_line_of_sight','instant_observation','both')]
        lines.append(f"| `{a}` | " + ' | '.join(f"{v['unsafe_runs']}/10 接触或未决轮，{v['complete']}/40 完成" for v in values) + ' |')
    lines += ['', '停靠在相同确定性规则上分别撤销重排和精停。表中差值为完整规则减消融，便于识别冻结 RL 选择普通停靠时未触发的机制。', '',
              '| 停靠规则消融 | 成功能力差 台/轮 | 失败尝试差 次/轮 | 排队差 车秒/轮 |', '|---|---:|---:|---:|']
    for a,m in result['dock_rule_paired'].items():
        lines.append(f"| `{a}` | {effect(m['dock_success'])} | {effect(m['dock_failed'])} | {effect(m['queue_vehicle_s'])} |")
    lines += ['', f"- **CBF 与 MPC 对 Shield。** {w['formal_vs_ref_text']}",
              f"- **残差 RL。** {w['rl_text']} 晋级条件为 OOD 全工况零接触与零未决，并对固定规则、监督和最强纯确定性对照取得可检测的全局回报净增益。",
              f"- **停靠。** {w['docking_text']} 参数模型证据涵盖位置/朝向、故障恢复和队列，现场误差与载荷敏感性待标定。", '',
              '## 复现', '',
              '```cmd', 'python -B experiments/rf_mars_v5/w5_l2_control_benchmark/run_w5_gate.py', '```', '',
              '`g++` 编译同目录的原生积分与求解内核，NumPy 完成配对统计与轻量训练。种子、各车辆随机数生成口径、动作日志、隔离计时样本、权重及 SHA-256、接触见证和逐轮指标均可重算。'
              '源图以运行前后 SHA-256 核验。 [复现入口](run_w5_gate.py) · [可机读结果](result.json)']
    (HERE/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')


def record(metadata,dev,oracle_dev,ood,oracle_ood,timing,mechanism):
    d=group(dev)
    s=group(ood,timing)
    def rank(a):
        return -d['all'][a]['unsafe_runs'],d['all'][a]['macro_completion'],d['all'][a]['reward']
    strongest=max(ARMS[:5],key=rank)
    cbf_mpc=max(ARMS[3:5],key=rank)
    paired=pair_main(ood,strongest)
    strongest_sign=s['all'][strongest]
    rl=s['all']['CBF_Residual_RL']
    safe=rl['unsafe_runs']==0
    def better_than(a):
        p=paired[f'CBF_Residual_RL - {a}']['reward']
        return p['ci95'][0]>0 and p['holm_p']<.05
    go=safe and all(better_than(a) for a in {strongest,'CBF_Rule','CBF_Supervised'})
    verdicts=[]
    for name in ARMS[3:5]:
        a=s['all'][name]
        b=s['all'][ARMS[0]]
        delta=paired[f'{name} - {ARMS[0]}']['completion_fraction']
        if a['unsafe_runs']==0 and delta['ci95'][0]>0 and delta['holm_p']<.05:
            tag='达到零接触及完成率优势'
        elif a['unsafe_runs']<b['unsafe_runs']:
            tag='减少接触轮，未建立安全和完成率的联合优势'
        else:
            tag='未建立安全和完成率的联合优势'
        verdicts.append(f"`{name}` {tag}（{a['unsafe_runs']}/{b['unsafe_runs']} 接触或未决轮，"
                        f"{a['complete']}/{b['complete']} 完成车，分别为该控制器与 Shield）")
    rule=s['all']['CBF_Rule']
    sup=s['all']['CBF_Supervised']
    recommendations=dict(strongest_deterministic_dev=strongest,strongest_cbf_mpc_dev=cbf_mpc,
        field_deployment='NO-GO', structured_coordination='GO' if s['corridor']['CBF_Rule']['unsafe_runs']==0 else 'CONDITIONAL',
        residual_rl='GO' if go else 'NO-GO', docking_f2='CONDITIONAL',
        formal_vs_ref_text='。'.join(verdicts)+'。',
        rl_text=f"RL 完成 {rl['complete']}/{rl['fleet']}，接触或未决 {rl['unsafe_runs']}/{rl['n']} 轮。"
                f"固定规则、监督、最强五控制器对照分别完成 {rule['complete']}、{sup['complete']}、{strongest_sign['complete']} 台。"
                +('满足晋级条件。' if go else '未满足晋级条件。'),
        docking_text=f"基线 CBF 停靠成功 {s['docking']['CBF_QP_Formal']['dock_success']}/30，"
                     f"RL 停靠成功 {s['docking']['CBF_Residual_RL']['dock_success']}/30。"
                     f"次序和精停敏感性由停靠消融给出。")
    causes=group(mechanism)
    dock_causes={a:{metric:compare(lookup(ood,'CBF_Rule'),lookup(mechanism,a),metric,'docking') for metric in (
        'dock_success','dock_failed','queue_vehicle_s','reward')} for a in ('CBF_Rule_FIFO','CBF_Rule_no_precision')}
    published=metadata | dict(dev_rollouts=dev,ood_rollouts=ood,oracle_dev_candidates=oracle_dev,oracle_ood_candidates=oracle_ood,
        mechanism_rollouts=mechanism, mechanism_summary=causes, dock_rule_paired=dock_causes,
        timing_replays=timing,dev_summary=d,ood_summary=s,paired_ood=paired,
        oracle_headroom={'dev':oracle_comparison(dev,oracle_dev),'ood':oracle_comparison(ood,oracle_ood)},
        ablation_ood=ablate(ood),recommendations=recommendations)
    (HERE/'result.json').write_text(json.dumps(published,ensure_ascii=False,allow_nan=False,indent=2)+'\n',encoding='utf-8')
    write_report(published)
