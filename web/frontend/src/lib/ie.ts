import type { Lang, MapMaturity } from './types';

export type Workbench = 'overview' | 'workshop' | 'engineering' | 'production' | 'fleet' | 'analytics';
export type DemoId = keyof typeof COPY.en.demos;
export interface Demo {
  id: DemoId;
  workbench: Workbench;
  scenario_id: string;
  preset: Record<string, unknown>;
  hardware_boundary: string;
  actuation_enabled: false;
}

export interface IETargets {
  scenario_id: string;
  target_wagons_per_day: number;
  target_turnaround_min: number;
  shift_hours: number;
  fleet_candidates?: number[];
}

export interface IECapacity {
  u1_jph: number;
  u2_jph: number;
  u_tight_jph: number | null;
  q_max_wagons_per_shift: number | null;
  target_feasible_upper_bound: boolean;
  jobs_per_wagon: number | null;
  binding_choke_resource: string | null;
  choke_class: string;
  unreachable_od_pairs: [string, string][];
}

type Bottleneck = keyof typeof COPY.en.bottlenecks;
type IEEvidenceStatus = 'timed_simulation_verified' | 'screening_only';

interface IEConfiguration extends IECapacity {
  evidence_status?: IEEvidenceStatus;
  rank: number;
  fleet_size: number;
  class_mix: Record<string, number>;
  policy: { authority_level: string; a1_mode: string | null; arm_id: string; rule_id: string; enable_core_sched_joint: boolean };
}

interface TimedParetoMeans {
  seed_count: number;
  mean_completed_wagons: number;
  mean_within_3h_rate: number;
  mean_turnaround_min: number;
  mean_wait_share: number;
}

export interface VerifiedParetoRow extends TimedParetoMeans {
  fleet_size: number;
  arm: 'G5_CoRe_v2';
  paired_arm_means: Partial<Record<'G2_StrongB0' | 'G4_M1_v213', TimedParetoMeans>>;
  full_completion_seeds: number;
  clopper_pearson_95_lb: number;
  class_mix: Record<string, number>;
  vehicle_count_delta_vs_n19_pct: number;
  parameterized_cost_index: number;
  parameterized_cost_delta_vs_n19_pct: number;
  evidence_status: 'timed_simulation_verified';
  source_artifact: string;
  source_sha256: string;
}

export interface IEDecision {
  schema: 'amr.v2130.ie_decision_report.v1';
  scenario_id: string;
  content_sha256: string;
  hardware_boundary: string;
  actuation_enabled: false;
  maturity: { level: MapMaturity | null; authored_parking_slots: number; authored_fleet_cap: number;
    production_ready: boolean; blockers_for_next_level: string[] };
  capacity: IECapacity;
  primary_bottleneck: Bottleneck;
  secondary_bottleneck: Bottleneck;
  bottlenecks: { id: Bottleneck; score: number; recommendation: string }[];
  ranked_configurations: IEConfiguration[];
  recommended_configuration: IEConfiguration | null;
  recommendation_scope?: string;
  screening_disclaimer?: string;
  verified_pareto_envelope?: VerifiedParetoRow[];
  verified_cost_model_note?: string;
  recommendations: { code: string; message: string }[];
}

const COPY = {
  en: {
    workbenches: { overview: 'Overview', workshop: 'Workshop Studio', engineering: 'Engineering Studio',
      production: 'Production Scheduling', fleet: 'Fleet Management', analytics: 'Analytics & Benchmarking' },
    showcase: 'Guided Showcase',
    demos: { demo_onboarding_ab: 'Custom Map & A→B', demo_ie_sizing: 'IE Fleet Sizing',
      demo_railway03_core_sched: 'Full Shift · CoRe-Sched', demo_100agv_concurrency: '100-AGV Concurrency',
      demo_hil_recovery: 'Shock Recovery & HIL' },
    title: 'IE Decision Workbench', map: 'Scenario', wagons: 'Target Wagons/Day', turnaround: 'Target Turnaround (min)',
    shift: 'Shift hours', analyze: 'Analyze', analyzing: 'Analyzing…', exportJson: 'Download JSON', exportMd: 'Download Markdown',
    maturity: 'Map maturity', berths: 'Authored berths', cap: 'Strict A0 fleet cap', ready: 'Production-ready map',
    bounds: 'Certified capacity bounds', capacityNotice: 'U1 and U2 are upper bounds in jobs/hour. Q_max uses the authored transports per wagon.',
    within: 'Target within the upper bound', above: 'Target exceeds the upper bound',
    noWagonBound: 'Wagon capacity requires an authored bill of materials and compatible fleet.',
    turnaroundNotice: 'Confirm the turnaround target in timed production simulation.',
    choke: 'Binding resource', unreachable: 'Unreachable OD pairs', diagnostics: 'Diagnostic bottlenecks',
    primary: 'Primary', secondary: 'Secondary', fleetTable: 'Ranked fleet configurations',
    rank: 'Rank', size: 'Fleet N', mix: 'Class mix', policy: 'Topology policy', selected: 'Screened candidate fleet',
    screeningScope: 'Screening scope',
    evidence: 'Evidence', evidenceStatus: { timed_simulation_verified: 'Timed Verified', screening_only: 'Screening Only' },
    verifiedPareto: 'Verified Timed Pareto Envelope', paretoScope: 'Railway03 SLP · R1 · 24 h · G5_CoRe_v2',
    within3h: 'Mean ≤ 3 h', reliability: '95% Rel LB', turnaroundMin: 'Turnaround (min)', vehicleDelta: 'Vehicle Δ vs N=19',
    reliabilityNote: 'One-sided 95% lower bound for completing all 50 wagons.',
    siteParking: 'Author and validate on-site parking before sizing this fleet.', noFleet: 'No feasible fleet configuration.',
    failed: 'Request failed', mismatch: 'Inputs changed. Analyze the map again before downloading.',
    governor: 'G4 CoRe-Sched Joint Opt', governorHelp: 'Opt in to the M1 home-berth governor for the next simulated run.',
    deferrals: 'Home dispatch deferrals', wait: 'Rolling reservation wait share', fleetLive: 'Configured / active / peak vehicles',
    bottlenecks: {
      station_capacity: ['Station capacity', 'Check eligible bay calendars, process times, and staffing.'],
      trunk_lock_choke: ['Trunk lock choke', 'Inspect reservation lookahead and opposing-direction lock occupancy.'],
      fleet_class_scarcity: ['Fleet class scarcity', 'Check redundancy and routes for the least-covered load class.'],
      kitting_join_imbalance: ['Kitting join imbalance', 'Measure the slowest inbound component and stagger releases.'],
      fleet_oversaturation: ['Fleet oversaturation', 'Use the M1 governor to hold excess tours at authored berths.'],
    },
  },
  zh: {
    workbenches: { overview: '总览', workshop: '车间工作台', engineering: '工业工程工作台',
      production: '生产调度', fleet: '车队管理', analytics: '分析与基准测试' },
    showcase: '向导演示',
    demos: { demo_onboarding_ab: '自定义地图与 A→B', demo_ie_sizing: '工业工程车队选型',
      demo_railway03_core_sched: '全班次 · CoRe-Sched', demo_100agv_concurrency: '百车并发',
      demo_hil_recovery: '扰动恢复与 HIL' },
    title: '工业工程决策工作台', map: '场景', wagons: '目标日处理车辆数', turnaround: '目标周转时间（分钟）',
    shift: '班次小时数', analyze: '分析', analyzing: '正在分析…', exportJson: '下载 JSON', exportMd: '下载 Markdown',
    maturity: '地图成熟度', berths: '已配置泊位', cap: '严格 A0 车队上限', ready: '具备生产运行条件的地图',
    bounds: '已认证的产能上界', capacityNotice: 'U1 和 U2 的单位为任务/小时。Q_max 根据每辆车的已配置运输任务数计算。',
    within: '目标处于产能上界以内', above: '目标超过产能上界',
    noWagonBound: '计算车辆产能需要配置物料清单和兼容车队。',
    turnaroundNotice: '请通过计时生产仿真验证周转目标。',
    choke: '约束资源', unreachable: '不可达起讫点', diagnostics: '诊断瓶颈',
    primary: '主要', secondary: '次要', fleetTable: '车队方案排名',
    rank: '排名', size: '车队规模 N', mix: '车型组合', policy: '拓扑匹配策略', selected: '初筛候选车队',
    screeningScope: '初筛适用范围',
    evidence: '证据', evidenceStatus: { timed_simulation_verified: '时序仿真已验证', screening_only: '仅静态初筛' },
    verifiedPareto: '已验证时序仿真 Pareto 曲线', paretoScope: 'Railway03 SLP · R1 · 24 小时 · G5_CoRe_v2',
    within3h: '平均 3 小时内完成率', reliability: '95% 可靠性下界', turnaroundMin: '周转时间（分钟）', vehicleDelta: '车辆数变化（相对 N=19）',
    reliabilityNote: '完成全部 50 辆车的单侧 95% 可靠性下界。',
    siteParking: '请先配置并验证现场泊位，再进行车队选型。', noFleet: '没有可行的车队方案。',
    failed: '请求失败', mismatch: '输入已变更，请重新分析后再下载。',
    governor: 'G4 CoRe-Sched 联合优化', governorHelp: '启用下一次仿真的 M1 泊位发车调节。',
    deferrals: '泊位延迟发车次数', wait: '滚动预约等待占比', fleetLive: '配置 / 活跃 / 峰值车辆数',
    bottlenecks: {
      station_capacity: ['工位产能', '检查相关工位的日历、工序时间和人员配置。'],
      trunk_lock_choke: ['主干道互斥锁瓶颈', '检查预约前瞻时间和相向行驶锁的占用情况。'],
      fleet_class_scarcity: ['车型资源短缺', '检查覆盖最少的载荷类别和对应线路的备用车辆。'],
      kitting_join_imbalance: ['齐套汇合不均衡', '测量最慢的入站部件，并错开任务释放。'],
      fleet_oversaturation: ['车队过饱和', '使用 M1 调节器将多余车辆留在已配置泊位。'],
    },
  },
};

export function ieCopy(lang: Lang) {
  return COPY[lang];
}
