"""Run matched-seed F1 capacity/liveness experiments and write the Chinese report and JSON."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import json
import os
from pathlib import Path
import random
from statistics import mean

from .hetero_fleet import CLASSES, PAYLOAD_UNITS
from .kitting_dag import BackgroundMove, DAY_S, make_workload
from .schema import BRANCHES, EVIDENCE_LEVEL, FROZEN_MAP01, FROZEN_MAP02
from .simulator import RunConfig, relaxed_wagon_oracle, simulate
from .topologies import build_topology

SIZES = (12, 25, 50, 100)
DEV_SEEDS = (2001, 2002, 2003, 2004, 2005)
OOD_SEEDS = (3101, 3102, 3103)
ARMS = ("MAP01_v1/local", "MAP01_v1_staging/local", "MAP01_v1_staging/guarded",
        "MAP01_v2/local", "MAP01_v2/guarded", "Workshop-F/local", "Workshop-F/guarded")


@dataclass(frozen=True)
class Case:
    split: str
    topology: str
    policy: str
    size: int
    seed: int
    lanes: int | None = None
    bays: int | None = None

    @property
    def arm(self):
        modifiers = f" [{self.lanes or '默认'}道/{self.bays or '默认'}湾]" if self.lanes or self.bays else ""
        return self.topology + "/" + self.policy + modifiers


def stress_workload(seed):
    workload = make_workload(seed)
    rng = random.Random(f"RF-MARS background {seed}")
    moves = []
    for pulse in (0, 32_400, 64_800):
        for i in range(120):
            j = len(moves)
            component = BRANCHES[i % 4]
            moves.append(BackgroundMove(j, pulse + rng.randint(0, 20), component,
                                        bool(rng.randrange(2)), rng.randrange(12)))
    return replace(workload, background=tuple(moves))


def _simulate_case(case):
    topology = build_topology(case.topology, corridor_lanes=case.lanes, parallel_bays=case.bays)
    workload = stress_workload(case.seed)
    config = RunConfig(fleet_size=case.size, policy=case.policy, seed=case.seed)
    result = simulate(topology, workload, config)
    oracle = relaxed_wagon_oracle(topology, workload, config)
    result["oracle"] = oracle
    result["all_wagons_bogie_service_work_s"] = sum(wagon.service_s[0] for wagon in workload.wagons)
    result["case"] = {**asdict(case), "arm": case.arm}
    assert all(value == 0 for value in result["safety"].values()), case
    assert result["system_kpis"]["little_law"]["exact_residual"] == "0", case
    assert result["system_kpis"]["within_3h_wagons"] <= oracle["within_3h_upper_bound"], case
    assert result["system_kpis"]["completed_wagons"] <= oracle["completion_upper_bound"], case
    return result


def _workload_digest(seed):
    return sha256(json.dumps(asdict(stress_workload(seed)), sort_keys=True).encode()).hexdigest()


def _capacity_audit(name, lanes=None, bays=None):
    topo = build_topology(name, corridor_lanes=lanes, parallel_bays=bays)
    node_slots = Counter()
    for node in topo.nodes.values():
        node_slots[node.kind] += node.capacity.slots
    lane_groups = defaultdict(list)
    for arc in topo.arcs:
        lane_groups[arc.resource].append(arc)
    return {
        "nodes": len(topo.nodes), "directed_arcs": len(topo.arcs),
        "lane_resources": len(lane_groups),
        "bidirectional_exclusive_resources": sum(len(arcs) > 1 for arcs in lane_groups.values()),
        "corridor_lane_slots": sum(arcs[0].capacity.slots for arcs in lane_groups.values()),
        "node_slots": sum(node_slots.values()), "node_slots_by_kind": dict(sorted(node_slots.items())),
        "staging_buffers": len(topo.staging), "staging_slots": sum(topo.nodes[n].capacity.slots for n in topo.staging),
        "staging_units": sum(topo.nodes[n].capacity.units for n in topo.staging),
        "bays_by_stage": {stage: len(docks) for stage, docks in topo.facilities.items()},
        "zones": [zone.id for zone in topo.zones],
        "functional_zone_count": len(topo.zones),
        "source_sha256": topo.source_sha256,
    }


def _cell(rows):
    outcomes = [r["system_kpis"] for r in rows]
    liveness = [r["liveness"] for r in rows]
    traffic = [r["traffic"] for r in rows]
    waits = [x["mean_kitting_wait_s"] for x in outcomes if x["mean_kitting_wait_s"] is not None]
    completions = [x["daily_wagon_throughput"] for x in outcomes]
    return {
        "runs": len(rows), "seeds_with_closed_cycle": sum(x["deadlock_cycles"] > 0 for x in liveness),
        "closed_cycles": sum(x["deadlock_cycles"] for x in liveness),
        "closed_cycles_at_horizon": sum(x["deadlock_cycles_at_horizon"] for x in liveness),
        "livelock_episodes": sum(x["livelock_episodes"] for x in liveness),
        "starvation_episodes": sum(x["starvation_episodes"] for x in liveness),
        "max_starvation_wait_s": max(x["max_starvation_wait_s"] for x in liveness),
        "max_dispatch_queue_wait_s": max(x["max_queue_wait_s"] for x in traffic),
        "within_3h_rate": mean(x["within_3h_rate"] for x in outcomes),
        "throughput_mean": mean(completions), "throughput_range": [min(completions), max(completions)],
        "seeds_at_daily_target": sum(x["daily_target_met"] for x in outcomes),
        "mean_seed_kitting_wait_s": mean(waits) if waits else None, "kitting_observed_seeds": len(waits),
        "mean_kitting_observations": mean(x["kitting_wait_observations"] for x in outcomes),
        "mean_wip": mean(x["little_law"]["average_wip"] for x in outcomes),
        "oracle_within_3h_rate": mean(r["oracle"]["within_3h_upper_bound"] / r["oracle"]["deadline_eligible"] for r in rows),
        "oracle_throughput_mean": mean(r["oracle"]["completion_upper_bound"] for r in rows),
        "mean_distinct_moved": mean(x["distinct_agents_moved"] for x in traffic),
        "min_distinct_moved": min(x["distinct_agents_moved"] for x in traffic),
        "max_peak_committed": max(x["peak_committed_agents"] for x in traffic),
        "max_peak_corridors": max(x["peak_on_corridors"] for x in traffic),
        "mean_transports_delivered": mean(x["transports_delivered"] for x in traffic),
        "mean_background_delivered": mean(x["delivered_by_phase"].get("background", 0) for x in traffic),
        "mean_reservation_delays": mean(x["reservation_delays"] for x in traffic),
        "mean_reservation_alternates": mean(x["reservation_alternates"] for x in traffic),
        "mean_closure_deferrals": mean(x["closure_deferrals"] for x in traffic),
        "mean_reservation_closure_conflicts": mean(x["reservation_closure_conflicts"] for x in traffic),
        "mean_obstacle_crossings_admitted": mean(x["obstacle_crossings_admitted"] for x in traffic),
        "mean_all_wagons_bogie_service_work_s": mean(r["all_wagons_bogie_service_work_s"] for r in rows),
    }


def _verdict(cells):
    anchor = lambda arm: cells[("scale", arm, 100)]
    legacy, v2, f = (anchor(arm) for arm in ("MAP01_v1/local", "MAP01_v2/guarded", "Workshop-F/guarded"))
    return {"legacy_cycle_observed_per_seed": legacy["seeds_with_closed_cycle"],
            "legacy_cycle_persisted_at_cutoff_per_seed": legacy["closed_cycles_at_horizon"],
            "v2_guarded_N100": v2, "workshop_f_guarded_N100": f}


def _summary_rows(cells, split):
    for (tag, arm, size), row in cells.items():
        if tag != split:
            continue
        wait = row["mean_seed_kitting_wait_s"]
        kitting = "—" if wait is None else f"{wait / 60:.1f}"
        throughput = row["throughput_mean"]
        lo, hi = row["throughput_range"]
        yield (f"| {arm} | {size} | {row['seeds_with_closed_cycle']}/{row['runs']} | "
               f"{row['closed_cycles_at_horizon']} | {row['max_starvation_wait_s']} | "
               f"{100 * row['within_3h_rate']:.1f}% | {throughput:.1f} [{lo}, {hi}] | "
               f"{kitting} | {row['mean_distinct_moved']:.1f} / {row['max_peak_corridors']} |")


def _report(data, cells):
    verdict = data["verdict"]
    f, v2 = verdict["workshop_f_guarded_N100"], verdict["v2_guarded_N100"]
    legacy = cells[("scale", "MAP01_v1/local", 100)]
    staged = cells[("scale", "MAP01_v1_staging/local", 100)]
    staged_guarded = cells[("scale", "MAP01_v1_staging/guarded", 100)]
    f_local = cells[("scale", "Workshop-F/local", 100)]
    v2_local = cells[("scale", "MAP01_v2/local", 100)]
    example = next((row for row in data["runs"] if row["case"]["split"] == "scale"
                    and row["case"]["arm"] == "MAP01_v1/local" and row["case"]["size"] == 100
                    and row["liveness"]["deadlock_episodes"]), None)
    lines = [
        "# RF-MARS 参数化 F1 基准与百车活性压力试验", "",
        f"**100 车主结果。** 冻结 MAP-01 v1 的名义节点位合计 100。采用局部准入时，"
        f"发生闭合等待环的轮次为 {legacy['seeds_with_closed_cycle']}/{legacy['runs']}，"
        f"平均完工 {legacy['throughput_mean']:.1f} 辆/24 h。Workshop-F 采用全程预约时，"
        f"平均完工 {f['throughput_mean']:.1f} 辆/24 h，三小时达标率 {100 * f['within_3h_rate']:.1f}%，"
        f"{f['runs']} 次试验中实际驶入过通道的车辆至少 {f['min_distinct_moved']} 辆，通道占用峰值 {f['max_peak_corridors']} 辆。"
        f"MAP01_v2 同策略平均完工 {v2['throughput_mean']:.1f} 辆/24 h，三小时达标率 {100 * v2['within_3h_rate']:.1f}%。"
        "这些结果限于未做现场标定的参数化 F1 模型。", "",
        "## 1. 科学问题、控制变量和评价口径", "",
        "检验车位总数能否表征持续服务能力，并识别离线停车、协调、车道和并行工位对活性与整车业务指标的作用。"
        "每个 DEV 种子在各地图和车队规模复用相同的外生负载。24 h 内释放 6 批、每批 12 辆货车，批间隔 3 h，"
        "同批到达抖动 0–180 s。另在 0、9、18 h 各加入 120 笔压力运输，0–20 s 抖动，四种部件各占四分之一，"
        "随机取送方向和工位索引。背景任务参与同一交通与能力约束，其完工量单列。车队规模 12、25、50、100，"
        "按 Heavy、Medium、Light、Medium 重复分配。车数变化时保持外部需求固定。逐轮留存负载与事件结果哈希。", "",
        "每个货车经拆解并行释放四笔送修，支线服务完成后各自回送，四件到达后排队组装。每个湾有一个工艺服务位和一个独立 AGV 交接位。"
        "工艺驻留独立三角分布（最小、众数、最大，秒），拆解 (420,540,720)、转向架 (1300,1600,2200)、"
        "轮轴 (1000,1350,1900)、钩缓 (800,1050,1450)、制动阀 (500,750,1050)、组装 (540,720,960)。"
        "离线物料缓冲采用无限容量。车位、载荷单位和足迹单位分别计量。装货和卸货各完整占用一次对应车型的停靠时长，"
        "行程按边限速与起停加速度取整到秒，过渡节点停留 1 s。每辆空车完工后返回指定泊位。", "",
        "| 车型 | 速度 m/s | 加速度 m/s² | 载荷单位 | 足迹单位 | 装或卸 s | 可承运部件 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
        "| Heavy 重载 | 0.6 | 0.3 | 10 | 3 | 60 | 转向架、轮轴、钩缓、制动阀 |",
        "| Medium 中载 | 1.0 | 0.5 | 5 | 2 | 30 | 轮轴、钩缓、制动阀 |",
        "| Light 轻载 | 1.5 | 0.8 | 1 | 1 | 15 | 制动阀 |", "",
        "安全指标是离散资源碰撞及容量、能力违规。活性指标为 Tarjan 循环依赖和闭合环、循环走行事件、最长连续准入等待及超过 1,800 s 的等待段数。"
        "闭合环要求各成员的当前占用阻塞者均在环内，外部定时事件及离线闲置车单独体现为其他阻塞。已分派车的泊位预约等待计入活性，"
        "尚未分派订单的排队时间单列。固定有限路径缺乏持续循环走行的控制自由度，零活锁观察只适用于这两条策略。"
        "业务指标为整车三小时达标率（已到截止线的到达车辆为分母，逾期未完工计失败）、24 h 完工量（目标 50），"
        "以及已开工组装车的配齐等待（组装开工减最早部件到达）。配齐等待跨种子等权，观察数另记。", "",
        "用事件在制量积分与逐车区间裁剪两套算法核对在制量。每轮窗口 WIP 等于完整队列的流率×平均周转加边界暴露，"
        "且等于窗口暴露队列流率×平均暴露时长。对 50 辆/24 h 和 3 h 的稳态参考，流率为 2.0833 辆/h，在制量为 6.25 辆。"
        "批量释放模型的均值和删失数据仍需按窗口计算。", "",
        "## 2. 确定性基线、松弛上界与可控性", "",
        "两策略共用可达性与能力掩码、最大基数最小成本的二分匹配、相同装卸时钟和权威占用门。"
        "匹配成本含空驶、重载、归位的静态时间估计、任务排序项及更重车型的替代代价。`local` 使用固定最短路和一步占用门，"
        "允许持有边等待下游。较强确定性基线 `guarded` 先对泊位→取→送→归位完整预约通道与节点时窗。"
        "冲突时延后出发，也尝试避开首个冲突通道的候选路。专用泊位和半开时间区间使命令执行期间无需临时让位。"
        "在图、时钟及已公告封锁均按约执行的设定下，已预约行程可在有限时间内返回固定泊位。队列时延仍取决于负荷。", "",
        "逐车最短关键路径松弛提前预定位，去除所有车辆与工位排队、封锁和共享容量竞争，保留能力、装卸、最短可行路、"
        "服务驻留及四分支汇合。据此计算三小时和完工上界。它衡量总余量，包含物理容量和工艺并行度的差额。"
        f"100 车 MAP01_v2/Workshop-F 的达标率上界分别为 {100 * v2['oracle_within_3h_rate']:.1f}% / {100 * f['oracle_within_3h_rate']:.1f}%，"
        f"相对预约基线余量为 {100 * (v2['oracle_within_3h_rate'] - v2['within_3h_rate']):.1f} / "
        f"{100 * (f['oracle_within_3h_rate'] - f['within_3h_rate']):.1f} 个百分点。"
        "W2 完成问题、确定性基线、上界、可控变量、跨拓扑压力与析因工作。OR、DFL/监督和 RL 的同接口比较留在 W3–W5，"
        "当前证据仅覆盖已运行的确定性策略。", "",
        "## 3. 容量和规模扫描", "",
        "冻结源图列有 14 个 `zones` 条目，含南北主通道。MAP01_v2 保留全部分区和节点。"
        "主路交叉口之间支持参数化车道，双车道默认两方向各一条。每个涉及 kitting 的工位可扩并行湾。"
        "Workshop-A 有一条主走廊和四条分支，B 有窄双向单道，C 采用多入口环路，D 增加主线及并行支线。"
        "E 在 C 上施加外生封锁。F 有四横走廊、18 条跨走廊连接、八组离线暂存及并行交接湾。", "",
        "| 地图 | 节点总槽 | 路段车道槽 | 独占双向资源 | 离线暂存槽／足迹单位 | 单阶段湾数 |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name in ("MAP01_v1", "MAP01_v1_staging", "MAP01_v2", "Workshop-F"):
        a = data["topologies"][name]
        lines.append(f"| {name} | {a['node_slots']} | {a['corridor_lane_slots']} | {a['bidirectional_exclusive_resources']} | "
                     f"{a['staging_slots']} / {a['staging_units']} | {a['bays_by_stage']['assembly']} |")
    heading = ["| 场景／策略 | 车数 | 有闭环种子 | 终点闭环数 | 最长等待 s | ≤3 h | 24 h 产量均值 [范围] | 配齐等待 min | 驶动车数均值／通道峰值 |",
               "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    lines.extend(["", f"规模组 DEV 种子 {', '.join(map(str, data['dev_seeds']))}，原始数据含每个活性事件。"
                  "‘终点闭环数’为跨轮次总数，单轮可含多个闭环。", "", *heading, *_summary_rows(cells, "scale"), ""])
    lines.extend([
        f"全部 {len(data['runs'])} 轮的离散碰撞、能力违例、停靠时长违例和配齐前置违例均为 0。"
        f"100 车 Workshop-F 预约组的闭合环、活锁、超阈值等待分别为 {f['closed_cycles']}、{f['livelock_episodes']}、"
        f"{f['starvation_episodes']} 次，最长未分派等候 {f['max_dispatch_queue_wait_s']} s。"
        f"每轮平均运完 {f['mean_background_delivered']:.1f}/360 笔背景运输，"
        f"最多 {f['max_peak_committed']} 辆车同时已获分派。峰值通道占用包含占边等待，分派数包含泊位候发。", "",
        "## 4. 单车道机制与配对干预", "",
        f"原图 100 节点槽包括路口、候车、装卸和工艺位。100 辆同时放入即填满节点槽，"
        f"可以驶入空通道，但进入下游时仍需等待节点释放，也可能等待相反方向所共享的通道。"
        f"只增加离线泊位后，局部策略有闭环轮次从 {legacy['seeds_with_closed_cycle']}/{legacy['runs']} 变为 "
        f"{staged['seeds_with_closed_cycle']}/{staged['runs']}，平均完工从 {legacy['throughput_mean']:.1f} 变为 {staged['throughput_mean']:.1f}。"
        f"在同一离线泊位图切换预约后，闭环轮次为 {staged_guarded['seeds_with_closed_cycle']}/{staged_guarded['runs']}，"
        f"三小时达标率为 {100 * staged_guarded['within_3h_rate']:.1f}%，产量 {staged_guarded['throughput_mean']:.1f} 辆/24 h。"
        f"仅切换协调，MAP01_v2 的 100 车平均产量变化 {v2['throughput_mean'] - v2_local['throughput_mean']:+.1f}，"
        f"Workshop-F 变化 {f['throughput_mean'] - f_local['throughput_mean']:+.1f}。", "",
    ])
    if example:
        event = example["liveness"]["deadlock_episodes"][0]
        trace = event["witness"]
        end = "至 24 h 截止仍在" if event["end_s"] is None else f"在 {event['end_s']} s 消解"
        lines.extend([
            f"原图 100 车的首个可复查闭环来自种子 {example['case']['seed']}，于 {event['start_s']} s 出现，{end}。"
            "表中每行的请求资源被环内车辆持有。", "",
            "| 车辆 | 已占用 | 请求 | 当前阻塞车 |", "| ---: | --- | --- | --- |",
            *[f"| {row['agent']} | `{row['holds']}` | `{row['requests']}` | {', '.join(map(str, row['blockers']))} |"
              for row in trace], "",
        ])
    lines.extend(["100 车下保留 v2 其余配置，分别把主通道改回单车道或把阶段工位改回单湾。工位改成单湾同时收紧工艺和装卸容量。"
                  "表中的变化识别各干预在预约策略下的总效应。", "", *heading, *_summary_rows(cells, "ablation"), ""])
    narrow = cells[("ablation", "MAP01_v2/guarded [1道/默认湾]", 100)]
    single = cells[("ablation", "MAP01_v2/guarded [默认道/1湾]", 100)]
    lines.extend([
        f"只把主通道改回单车道，三小时达标率下降 {100 * (v2['within_3h_rate'] - narrow['within_3h_rate']):.1f} 个百分点，"
        f"产量仍为 {narrow['throughput_mean']:.1f}。改回单湾后，产量下降 {v2['throughput_mean'] - single['throughput_mean']:.1f} 辆。"
        f"单湾仅 24 h 服务预算，72 辆货车的转向架驻留本身平均需要 {single['mean_all_wagons_bogie_service_work_s'] / 3600:.1f} 湾·h，"
        "给出了工艺瓶颈的独立容量解释。各规模均复用高峰负载，原图局部准入在 12 车组已出现闭环。"
        "这些结果支持该机制可在高密度发生，也提供了较低密度反例，尚未识别密度临界点。", "",
        "## 5. 分布外检验与证据边界", "",
        f"使用固定调度规则和种子 {', '.join(map(str, data['ood_seeds']))} 检查 D 的多主线与 E 的随机封锁，以同图 C 为封锁对照。"
        "E 每轮生成 12 个方向车道封锁和 6 个移动障碍穿越路口的请求。二者在公告时窗禁止 AGV 新进入。"
        "进入时窗前已获准的 AGV 可以离开，移动障碍等待路口排空后占用到窗口结束。全程预约可查公告表，"
        "局部准入在封锁生效时等待，策略比较包含这项信息差。", "", *heading, *_summary_rows(cells, "ood"), ""])
    e = cells[("ood", "Workshop-E/guarded", 100)]
    c = cells[("ood", "Workshop-C/guarded", 100)]
    lines.extend([
        f"E 的 100 车预约计算每轮平均遇到 {e['mean_reservation_closure_conflicts']:.1f} 次公告窗候选冲突，含同一轮预约的重试，"
        f"每轮实际放行移动障碍 {e['mean_obstacle_crossings_admitted']:.1f} 次。相对同图 C，"
        f"三小时达标率变化 {100 * (e['within_3h_rate'] - c['within_3h_rate']):+.1f} 个百分点，"
        f"日完工变化 {e['throughput_mean'] - c['throughput_mean']:+.1f} 辆。"
        "跨地图比较合并设施布局、可用路线和驻留并行度的变化。五个 DEV 和三个 OOD 种子报告描述统计，识别范围限于本试验负载、"
        "初始化、协调策略和封锁模型。物理车体包络、制动距离、时钟延迟、人车混行、库存上限和故障恢复需要更高保真试验与现场标定。", "",
        "## 复现", "", "```cmd", "python -B -m amr_sched.rf_mars.stress_100agv --workers 8",
        "python -B -m pytest -q -p no:cacheprovider --assert=plain Tests/test_rf_mars.py", "```", "",
        "从工作区根目录导入，可在同一工作负载上替换地图、车道数、并行湾数和协调策略。", "",
        "```python", "from amr_sched.rf_mars import RunConfig, build_topology, make_workload, simulate",
        'topology = build_topology("MAP01_v2", corridor_lanes=2, parallel_bays=4)',
        'run = simulate(topology, make_workload(2001), RunConfig(fleet_size=25, record_trace=True))',
        'print(run["system_kpis"], run["liveness"])', "```", "",
        "[逐轮数据与配置](stress_result.json) · [W1 机制诊断](../w1_workshop_diagnostic/report.md)", "",
    ])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    cases = [Case("scale", *arm.split("/"), size, seed)
             for arm in ARMS for size in SIZES for seed in DEV_SEEDS]
    cases.extend(Case("ablation", "MAP01_v2", "guarded", 100, seed, lanes, bays)
                 for lanes, bays in ((1, None), (None, 1)) for seed in DEV_SEEDS)
    cases.extend(Case("ood", topology, policy, size, seed)
                 for topology in ("Workshop-C", "Workshop-D", "Workshop-E") for policy in ("local", "guarded")
                 for size in (25, 100) for seed in OOD_SEEDS)
    if args.workers == 1:
        runs = list(map(_simulate_case, cases))
    else:
        # One BLAS thread per isolated process keeps Windows worker concurrency bounded.
        os.environ["OPENBLAS_NUM_THREADS"] = "1"
        os.environ["OMP_NUM_THREADS"] = "1"
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            runs = list(pool.map(_simulate_case, cases, chunksize=1))
    grouped = defaultdict(list)
    for row in runs:
        case = row["case"]
        grouped[case["split"], case["arm"], case["size"]].append(row)
    cells = {key: _cell(rows) for key, rows in grouped.items()}
    topologies = {name: _capacity_audit(name) for name in ("MAP01_v1", "MAP01_v1_staging", "MAP01_v2",
                                                           *(f"Workshop-{letter}" for letter in "ABCDEF"))}
    topologies.update({case.arm: _capacity_audit(case.topology, case.lanes, case.bays)
                       for case in cases if case.split == "ablation"})
    data = {"schema_version": 1, "evidence_level": EVIDENCE_LEVEL, "dev_seeds": DEV_SEEDS,
            "ood_seeds": OOD_SEEDS, "horizon_s": DAY_S, "fleet_sizes": SIZES,
            "source_sha256": {path.name: sha256(path.read_bytes()).hexdigest() for path in (FROZEN_MAP01, FROZEN_MAP02)},
            "workload_sha256": {seed: _workload_digest(seed) for seed in (*DEV_SEEDS, *OOD_SEEDS)},
            "vehicle_classes": [{**asdict(c), "compatible": sorted(c.compatible)} for c in CLASSES],
            "payload_units": dict(PAYLOAD_UNITS), "topologies": topologies,
            "summary": [{"split": group, "arm": arm, "fleet_size": size, **row}
                        for (group, arm, size), row in cells.items()],
            "verdict": _verdict(cells), "runs": runs}
    output = Path(__file__).resolve().parent
    (output / "stress_result.json").write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                                                 encoding="utf-8")
    (output / "stress_report.md").write_text(_report(data, cells), encoding="utf-8")
    print(f"RF-MARS: {len(runs)} completed runs, exact WIP reconciliation, zero safety violations")


if __name__ == "__main__":
    main()
