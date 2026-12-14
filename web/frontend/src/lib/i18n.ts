import type { AuthorityLevel, ChainingMode, CustomMapTier, ScenarioTier, CodesignAnalysis, HilAudit, HilDrill, HilWorkerMode, Lang, LayoutVariant } from './types';


interface OnboardingDictionary {
  onboarding: string;
  trackA: string;
  trackB: string;
  headline: string;
  intro: string;
  authority: string;
  maturity: string;
  slots: string;
  safetyHint: string;
  noSession: string;
  fleetProbe: string;
  b1: string;
  b2: string;
  b5: string;
  importTitle: string;
  importHint: string;
  tier: string;
  json: string;
  upload: string;
  navTemplate: string;
  fleetTemplate: string;
  register: string;
  registered: string;
  emptyRegistry: string;
  useMap: string;
  deleteMap: string;
  confirmDelete: string;
  missingSafety: string;
  missingProduction: string;
  od: string;
  none: string;
  accepted: string;
  rejected: string;
  capacity: string;
  capHint: string;
  fleet: string;
  hours: string;
  jobsPerWagon: string;
  autoQ: string;
  policy: string;
  compute: string;
  u1: string;
  u2: string;
  jph: string;
  choke: string;
  daily: string;
  missingQ: string;
  contract: string;
  contractNote: string;
  parkingLimit: string;
  infeasible: string;
  abTitle: string;
  abHint: string;
  start: string;
  goal: string;
  pickA: string;
  pickB: string;
  compare: string;
  distance: string;
  travel: string;
  wait: string;
  locks: string;
  detour: string;
  routes: string;
  noRoute: string;
  notFeasible: string;
  loading: string;
  loadingGeometry: string;
  simOnly: string;
  nextLevel: string;
  selected: string;
  unknown: string;
  authorityNames: Record<AuthorityLevel, string>;
  scenarioTiers: Record<ScenarioTier, string>;
  customTiers: Record<CustomMapTier, string>;
  policies: Record<ChainingMode, string>;
}

const ONBOARDING: Record<Lang, OnboardingDictionary> = {
  zh: {
    onboarding: "地图接入",
    trackA: "轨道 A · 固定布局",
    trackB: "轨道 B · A2",
    headline: "地图接入与路径工作台",
    intro: "验证地图、计算吞吐上界并比较路径，不改变设施布局。",
    authority: "优化权限",
    maturity: "地图成熟度",
    slots: "已定义停车位",
    safetyHint: "固定布局控制需要 MV3 车队元数据与冻结的 L0 地图。",
    noSession: "仅支持导航预览，请使用 A → B 工作台。",
    fleetProbe: "车队验证：仅执行显式运输指令，不生成生产工单。",
    b1: "B1 智能串单与安全驻留",
    b2: "B2 严格 A0 编队",
    b5: "B5 A1 交通组织",
    importTitle: "自定义地图导入",
    importHint: "从导航几何到车队安全元数据，再到生产证据。缺失的安全数据不会被推断。",
    tier: "目标层级",
    json: "地图 JSON",
    upload: "上传 .json 文件",
    navTemplate: "加载导航模板（MV2）",
    fleetTemplate: "加载车队模板（MV3）",
    register: "验证并注册",
    registered: "已注册地图",
    emptyRegistry: "尚未注册自定义地图。",
    useMap: "选用",
    deleteMap: "删除",
    confirmDelete: "删除这张已注册地图？",
    missingSafety: "缺失的安全元数据",
    missingProduction: "生产证据缺口",
    od: "不可达 OD 对",
    none: "未发现",
    accepted: "已注册",
    rejected: "未通过目标层级验证",
    capacity: "固定布局容量",
    capHint: "解析上界，不代表可达调度结果或现场验收。",
    fleet: "车队规模",
    hours: "班次小时数",
    jobsPerWagon: "每辆货车运输任务数（q）",
    autoQ: "使用已定义 BOM",
    policy: "策略",
    compute: "计算 U1 / U2",
    u1: "结构割上界",
    u2: "强化数学上界",
    jph: "任务/小时",
    choke: "约束瓶颈",
    daily: "日处理量上界",
    missingQ: "缺少 BOM 时请填写 q。",
    contract: "适用性约定",
    contractNote: "设施 · 交通规则 · 需求 · 车队 · 策略",
    parkingLimit: "请求车队规模超过已定义停车容量；上界不能作为部署认证。",
    infeasible: "在此策略下不可行",
    abTitle: "A → B 多规划器比较",
    abHint: "依次点击两个节点或使用下拉框。所有规划器共享同一仿真预约日历。",
    start: "起点 A",
    goal: "终点 B",
    pickA: "下次点击设置 A",
    pickB: "下次点击设置 B",
    compare: "比较 T0 / T3 / T6",
    distance: "距离（米）",
    travel: "行驶（秒）",
    wait: "等待（秒）",
    locks: "锁区穿越次数",
    detour: "绕行比",
    routes: "路径节点",
    noRoute: "所选起终点之间无合规路径。",
    notFeasible: "无可行轨迹",
    loading: "处理中…",
    loadingGeometry: "正在加载地图几何…",
    simOnly: "仅仿真 · 禁止执行",
    nextLevel: "认证缺口",
    selected: "当前选用地图",
    unknown: "未评级",
    authorityNames: {
      A0_FIXED_STRICT: "A0 严格固定布局",
      A1_FIXED_TRAFFIC_ORG: "A1 固定布局交通组织",
      A2_LAYOUT_CODESIGN: "A2 布局协同设计",
    },
    scenarioTiers: {
      formal_railway: "正式铁路场景",
      historical_workshop: "历史车间",
      wheelset_process: "轮对工艺",
      micro_benchmark: "微型基准",
      custom_maps: "自定义地图",
    },
    customTiers: {
      NAVIGATION_MAP: "导航地图 · MV2",
      FLEET_MAP: "车队地图 · MV3",
      PRODUCTION_MAP: "生产地图 · MV5",
    },
    policies: {
      return_to_parking: "返回停车位",
      continuous_chaining: "连续串单",
    },
  },
  en: {
    onboarding: "Map Onboarding",
    trackA: "TRACK A · FIXED LAYOUT",
    trackB: "Track B · A2",
    headline: "Map onboarding & route workbench",
    intro: "Certify a map, bound throughput, and compare routes without changing the facility.",
    authority: "Authority",
    maturity: "Map maturity",
    slots: "authored parking slots",
    safetyHint: "Fixed-layout controls require MV3 fleet metadata and a frozen L0 map.",
    noSession: "Navigation preview only. Use the A → B workbench.",
    fleetProbe: "Fleet probe: use explicit transport orders; no production workload.",
    b1: "B1 Smart Chaining & Safe Dwell",
    b2: "B2 Strict-A0 Convoy",
    b5: "B5 A1 Traffic Organization",
    importTitle: "Custom map import",
    importHint: "Geometry · safe fleet metadata · production evidence. No missing safety data is inferred.",
    tier: "Target tier",
    json: "Map JSON",
    upload: "Upload .json file",
    navTemplate: "Load Navigation Template (MV2)",
    fleetTemplate: "Load Fleet Template (MV3)",
    register: "Validate & Register",
    registered: "Registered maps",
    emptyRegistry: "No custom maps registered.",
    useMap: "Select",
    deleteMap: "Delete",
    confirmDelete: "Delete this registered map?",
    missingSafety: "Missing safety metadata",
    missingProduction: "Production gaps",
    od: "Unreachable OD pairs",
    none: "None reported",
    accepted: "Registered",
    rejected: "Tier not accepted",
    capacity: "Fixed-layout capacity",
    capHint: "Analytical ceilings, not achievable schedules or onsite commissioning.",
    fleet: "Fleet size",
    hours: "Shift hours",
    jobsPerWagon: "Jobs per wagon (q)",
    autoQ: "Use authored BOM",
    policy: "Policy",
    compute: "Compute U1 / U2",
    u1: "Structural cut",
    u2: "Strengthened upper bound",
    jph: "jobs/h",
    choke: "Binding choke",
    daily: "Daily upper bound",
    missingQ: "Set q when no BOM is available.",
    contract: "Applicability contract",
    contractNote: "Facility · Traffic Rules · Demand · Fleet · Policy",
    parkingLimit: "Requested fleet exceeds authored parking capacity; bounds do not certify deployment.",
    infeasible: "Infeasible under this policy",
    abTitle: "A → B multi-planner comparison",
    abHint: "Click two nodes in sequence or use the selectors. All planners share one simulated reservation calendar.",
    start: "Start A",
    goal: "Goal B",
    pickA: "Next click: A",
    pickB: "Next click: B",
    compare: "Compare T0 / T3 / T6",
    distance: "Distance (m)",
    travel: "Travel (s)",
    wait: "Wait (s)",
    locks: "Lock crossings",
    detour: "Detour ratio",
    routes: "Route nodes",
    noRoute: "No eligible route for the selected endpoints.",
    notFeasible: "No feasible trajectory",
    loading: "Working…",
    loadingGeometry: "Loading map geometry…",
    simOnly: "Simulation only · Actuation disabled",
    nextLevel: "Certification gaps",
    selected: "Selected map",
    unknown: "Not rated",
    authorityNames: {
      A0_FIXED_STRICT: "A0 Fixed Strict",
      A1_FIXED_TRAFFIC_ORG: "A1 Fixed Traffic Org",
      A2_LAYOUT_CODESIGN: "A2 Layout Co-Design",
    },
    scenarioTiers: {
      formal_railway: "Formal Railway",
      historical_workshop: "Historical Workshops",
      wheelset_process: "Wheelset Process",
      micro_benchmark: "Micro Benchmarks",
      custom_maps: "Custom Maps",
    },
    customTiers: {
      NAVIGATION_MAP: "Navigation · MV2",
      FLEET_MAP: "Fleet · MV3",
      PRODUCTION_MAP: "Production · MV5",
    },
    policies: {
      return_to_parking: "Return to parking",
      continuous_chaining: "Continuous chaining",
    },
  },
};

export interface Dictionary {
  maps: OnboardingDictionary;
  overview: string;
  workbench: string;
  codesignStudio: string;
  whatIfLayout: string;
  whatIfHint: string;
  whatIfRailwayHint: string;
  defaultLayout: string;
  optInResearchControls: string;
  onlineCrcLns: string;
  dynamicRecovery: string;
  activeRunSettings: string;
  recordedRunSettings: string;
  enabled: string;
  disabled: string;
  replans: string;
  maxReplanMs: string;
  selectiveDeferrals: string;
  healthyBypasses: string;
  reworkActivations: string;
  analyticalBounds: string;
  analyticalFleetNote: string;
  codesignLoadFailed: string;
  codesignLoading: string;
  cycleRank: string;
  bridgeCount: string;
  safeWaitNodes: string;
  sixGraphErrors: string;
  cutCapacity: string;
  topChokes: string;
  resourceLabel: string;
  applyWhatIf: string;
  w1Evidence: string;
  w1Unavailable: string;
  w1Saturated: string;
  w1SeedCount: string;
  w1Production: string;
  throughputJobs: string;
  travelingAgvs: string;
  arrival3h: string;
  disassembly3h: string;
  capexFrontier: string;
  capexScenarioCost: string;
  capexInvestment: string;
  capexJobsDelta: string;
  capexTravelDelta: string;
  capexWaitDelta: string;
  hilTitle: string;
  hilScope: string;
  hilDrill: string;
  hilWorker: string;
  hilRun: string;
  hilRunning: string;
  hilLoadError: string;
  hilRunError: string;
  hilLatest: string;
  hilNoRun: string;
  hilBaseline: string;
  hilPass: string;
  hilFail: string;
  hilPoses: string;
  hilVdaStates: string;
  hilNavFeedback: string;
  hilResidual: string;
  hilPickupError: string;
  hilDropoffError: string;
  hilCustody: string;
  hilReceipts: string;
  hilMovements: string;
  hilFaultLatches: string;
  hilLeaseStatus: string;
  hilHeldLeases: string;
  hilPreserved: string;
  hilNotPreserved: string;
  hilNoFaults: string;
  hilNotApplicable: string;
  hilNotMeasured: string;
  layoutNames: Record<LayoutVariant, string>;
  capexPackages: Record<Exclude<NonNullable<CodesignAnalysis['capex']>['options'][number]['investment'], LayoutVariant>, string>;
  hilDrills: Record<HilDrill, string>;
  hilWorkers: Record<HilWorkerMode, string>;
  hilCustodyStates: Record<NonNullable<HilAudit['wms_custody_status']>, string>;
  hilFaults: Record<HilAudit['fault_latches'][number], string>;
  appTitle: string;
  appSubtitle: string;
  noSession: string;
  dataSource: string;
  simTime: string;
  activeFleet: string;
  queuedNodes: string;
  // Lifecycle & connection
  ready: string;
  connecting: string;
  socketConnected: string;
  socketStale: string;
  reconnect: string;
  wsAuthError: string;
  wsReconnectExhausted: string;
  apiTokenLabel: string;
  apiTokenPlaceholder: string;
  apiTokenSave: string;
  apiTokenClear: string;
  apiTokenSaved: string;
  apiTokenHint: string;
  exportFailed: string;
  actuationDisabled: string;
  staleInput: string;
  replayCursor: string;
  framePrefix: string;
  revisionPrefix: string;
  // Tabs & sections
  tabControls: string;
  tabAlgorithms: string;
  tabShiftTakt: string;
  tabCapex: string;
  runControlsTitle: string;
  algorithmsTitle: string;
  algorithmsSub: string;
  fleetMapTitle: string;
  ganttTitle: string;
  shiftTaktTitle: string;
  bottleneckTitle: string;
  custodyTitle: string;
  // Form labels
  layoutLabel: string;
  simulatorLabel: string;
  simUnified: string;
  simLegacy: string;
  agvsLabel: string;
  wagonsTasksLabel: string;
  shiftPresetLabel: string;
  kittingLabel: string;
  speedLabel: string;
  horizonLabel: string;
  // Transport buttons
  start: string;
  pause: string;
  resume: string;
  stop: string;
  setSpeed: string;
  replayRecording: string;
  f3Telemetry: string;
  returnToSim: string;
  downloadCsv: string;
  // Bridge & legacy orders
  bridgeTitle: string;
  bridgeHost: string;
  bridgePort: string;
  attachBridge: string;
  detachBridge: string;
  bridgeAttachedMsg: string;
  bridgeDetachedMsg: string;
  transportOrders: string;
  selectNodeHint: string;
  selectedNodePrefix: string;
  orderAtSelected: string;
  pickup: string;
  dropoff: string;
  insertUrgent: string;
  trafficPlanner: string;
  trafficFeedback: string;
  trafficPeaks: string;
  trafficWait: string;
  researchControls: string;
  releaseProfile: string;
  releaseSingleWave: string;
  shiftDays: string;
  repairMix: string;
  stationPriority: string;
  matchedWork: string;
  commitmentPreemption: string;
  kpiDisassembly: string;
  kpiArrival: string;
  kpiConcurrency: string;
  kpiTransport: string;
  kpiPreemption: string;
  urgentOptions: string;
  urgentComponent: string;
  urgentJob: string;
  urgentWagon: string;
  urgentPreempt: string;
  researchDefault: string;
  researchAllow: string;
  researchDisallow: string;
  legacyCapError: string;
  // Algorithms
  algL2Headway: string;
  algL2Docking: string;
  algL3Dispatch: string;
  algL4Rolling: string;
  algL5Bottleneck: string;
  nextRunTag: string;
  activeTag: string;
  noCommittedProvider: string;
  fallbackNa: string;
  reservationsPrefix: string;
  // Map controls
  fit: string;
  detailZoom: string;
  panLeft: string;
  panUp: string;
  panDown: string;
  panRight: string;
  inspectNode: string;
  chooseNode: string;
  selectNodePrompt: string;
  legendIdle: string;
  legendAssigned: string;
  legendQueue: string;
  legendObstacle: string;
  legendExclusion: string;
  nodesUnit: string;
  vehiclesUnit: string;
  agvsAtNode: string;
  queuedUnit: string;
  // Gantt
  clearSelection: string;
  ganttIdleMsg: string;
  ganttWaitingMsg: string;
  simTimeAxis: string;
  rfMarsLinesGroup: string;
  wholeLineStagesGroup: string;
  agvTransportGroup: string;
  rfMarsAgvsLane: string;
  wholeLineAgvsLane: string;
  // Shift & takt
  activeShiftSuffix: string;
  metricWorkingHours: string;
  metricCompletions: string;
  metricThroughput: string;
  metricUtilization: string;
  metricTakt: string;
  metricCriticalPath: string;
  negativeQueueSlack: string;
  minimumQueueSlack: string;
  queueSlackNa: string;
  wagonPrefix: string;
  // Bottleneck & CAPEX
  addedBays: string;
  addedAgvs: string;
  costPerBay: string;
  costPerAgv: string;
  compareAtRevision: string;
  comparing: string;
  readOnlyHint: string;
  equivalentWagonsNote: string;
  estimateUnavailable: string;
  colCase: string;
  colCapacity: string;
  colChange: string;
  colConstraint: string;
  colCost: string;
  caseBaseline: string;
  caseBayOption: string;
  caseFleetOption: string;
  bayOptionStage: string;
  saturatedBaysSuffix: string;
  forecastTitle: string;
  forecastLiveBadge: string;
  forecastPinnedBadge: string;
  forecastUnavailable: string;
  forecastActive: string;
  forecastShifting: string;
  forecastLead: string;
  forecastLeadUnit: string;
  forecastConfidence: string;
  forecastHorizon15: string;
  forecastHorizon30: string;
  forecastApm: string;
  forecastLegendProductive: string;
  forecastLegendBlocked: string;
  forecastLegendStarved: string;
  forecastLegendInactive: string;
  forecastKindStation: string;
  forecastKindCorridor: string;
  forecastNoValue: string;
  riskCritical: string;
  riskHigh: string;
  riskElevated: string;
  riskLow: string;
  // Custody Drawer
  close: string;
  loadingCustody: string;
  kittingDependencies: string;
  workpieceCustody: string;
  noCustodyMsg: string;
  assignedSerial: string;
  actualSerial: string;
  serialMismatchPrefix: string;
  eligiblePool: string;
  familyLabel: string;
  lotLabel: string;
  anyLabel: string;
  holderLabel: string;
  holderHistoryLabel: string;
  transferReceipts: string;
  noReceiptsMsg: string;
  parentReceiptPrefix: string;
  carrierPrefix: string;
  bayPrefix: string;
  // Workspace collapse
  toggleLeft: string;
  toggleRight: string;
  toggleBottom: string;
  // v2.2.1 Credibility & Operator Controls
  mapAuditBtn: string;
  mapAuditTitle: string;
  uploadBundleBtn: string;
  assetOriginLabel: string;
  clearanceTableTitle: string;
  parkingAuditTitle: string;
  headwayCorridor: string;
  exclusiveLocks: string;
  faultInjectionTitle: string;
  faultLaneBtn: string;
  faultBayBtn: string;
  faultSerialBtn: string;
  faultDurationLabel: string;
  exportAuditBundle: string;
  theoremApplicable: string;
  theoremScopedOut: string;
  // v2.4.0 MES/WMS & Four-Subline ASRS
  highTaktOptionsTitle: string;
  g4ParallelBaysOpt: string;
  nonNestedFleetOpt: string;
  dispatchChainingOpt: string;
  escrowGatedOpt: string;
  physicalFeedbackOpt: string;
  realisticG4Opt: string;
  modelPresetLabel: string;
  modelPresetCustom: string;
  mesWmsTitle: string;
  agvCrossLineRatio: string;
  coverageRatioLabel: string;
  asrsCoverageLabel: string;
  wmsConservationLabel: string;
  stockoutReplenishLabel: string;
  asrsTxLabel: string;
  reworkCountLabel: string;
  mesWorkordersLabel: string;
  wmsInventoryLabel: string;
  expediteBtn: string;
  replenishBtn: string;
  noMesWmsMsg: string;
  // v2.9.0 SGM-MEMIR & Congestion Heatmap
  congestionHeatmap: string;
  heatmapMaxWait: string;
  sgmMemirTitle: string;
  sgmBerthChoices: string;
  sgmTollAdjustments: string;
  sgmMaxCorridorWait: string;
  sgmFlowPrior: string;
  sgmActiveOrigins: string;
  sgmDeadheadGuard: string;
  // v2.15.0 Structured Run Config & 60fps Digital-Twin Canvas
  stepAction: string;
  resetAction: string;
  executionStrategyLabel: string;
  executionStrategies: Record<import('./types').ExecutionStrategy, string>;
  tuningDrawerLabel: string;
  secCoreSetup: string;
  secTrafficAuthority: string;
  secAdvancedPhysics: string;
  secLiveOperations: string;
  seedLabel: string;
  wipCapLabel: string;
  disturbanceLabel: string;
  disturbanceNominal: string;
  disturbancePerturbed: string;
  processTopologyLabel: string;
  topoFlat: string;
  topoNested: string;
  wmsModeLabel: string;
  wmsLegacy: string;
  wmsStrict: string;
  asrsDispatchOpt: string;
  conflictLockLabel: string;
  lockBoundary: string;
  lockLegacyUnion: string;
  pdgLivenessOpt: string;
  coreSchedVariantLabel: string;
  reservationBackendLabel: string;
  backendAuto: string;
  backendNative: string;
  backendPython: string;
  legacyPlannerLabel: string;
  legacyAllocatorLabel: string;
  legacyPolicyLabel: string;
  legacyAisleCapLabel: string;
  legacyUrgentRatioLabel: string;
  speedQuickLabel: string;
  speedMax: string;
  resetDefaultsBtn: string;
  activeCountBadge: string;
  presetManagedTag: string;
  berthCapWarn: string;
  coreSchedGuardHint: string;
  m2ExtMv5Hint: string;
  nativeFallbackHint: string;
  layerRoutes: string;
  layerZones: string;
  layerTrails: string;
  v400Toggle: string;
  canvasPlayPause: string;
  canvasMoving: string;
  canvasCarrying: string;
  canvasActiveBays: string;
  canvasProcessingHint: string;
  canvasNextDispatch: string;
  legendCarrying: string;
  legendDocking: string;
  legendBusyBay: string;
  agvInspectorTitle: string;
  agvFollow: string;
  agvFollowing: string;
  agvClear: string;
  agvPhaseLabels: Record<string, string>;
  agvComponentLabels: Record<string, string>;
  agvClickHint: string;
}

export const DICT: Record<Lang, Dictionary> = {
  zh: {
    maps: ONBOARDING.zh,
    overview: '总览',
    workbench: '控制台工作台',
    codesignStudio: '布局协同设计工作台',
    whatIfLayout: '布局协同设计（假设情景）',
    whatIfHint: '基于 Railway03 进行参数化仿真。L0 为冻结基线。',
    whatIfRailwayHint: '选择 Railway03 后即可使用 L1–L3 布局。',
    defaultLayout: '默认 · 冻结基线',
    optInResearchControls: '可选研究功能',
    onlineCrcLns: '在线滚动 CRC-LNS',
    dynamicRecovery: '选择性动态恢复',
    activeRunSettings: '当前运行配置',
    recordedRunSettings: '录制时的运行配置',
    enabled: '开启',
    disabled: '关闭',
    replans: '重规划次数',
    maxReplanMs: '最长重规划耗时（毫秒）',
    selectiveDeferrals: '选择性延后次数',
    healthyBypasses: '正常任务绕行次数',
    reworkActivations: '返修激活次数',
    analyticalBounds: '解析结构上界',
    analyticalFleetNote: '六图校验车队规模',
    codesignLoadFailed: '无法加载布局协同设计分析。',
    codesignLoading: '正在分析 Railway03 布局…',
    cycleRank: '环路秩',
    bridgeCount: '桥边数',
    safeWaitNodes: '安全等待节点数',
    sixGraphErrors: '六图校验错误数',
    cutCapacity: '割容量上界（任务/小时）',
    topChokes: '主要结构瓶颈',
    resourceLabel: '资源',
    applyWhatIf: '应用到假设情景运行',
    w1Evidence: '已验证的 W1 实测结果',
    w1Unavailable: '暂无法获取 W1 实验摘要。',
    w1Saturated: '饱和车队规模',
    w1SeedCount: '随机种子数',
    w1Production: '生产工况',
    throughputJobs: '饱和吞吐量（任务/小时）',
    travelingAgvs: '行驶中 AGV 数量，均值 / 峰值',
    arrival3h: '到达后 3 小时内完成',
    disassembly3h: '拆解后 3 小时内完成',
    capexFrontier: '资本开支帕累托前沿',
    capexScenarioCost: '示例成本单位',
    capexInvestment: '投资方案',
    capexJobsDelta: '每小时任务量变化',
    capexTravelDelta: '平均行驶 AGV 数量变化',
    capexWaitDelta: '等待占比变化（百分点）',
    hilTitle: 'HIL 闭环',
    hilScope: '本机 TCP 回环数字孪生。现场实体机器人验收尚未完成。',
    hilDrill: 'HIL 演练',
    hilWorker: '孪生运行模式',
    hilRun: '运行 HIL 闭环演练',
    hilRunning: '正在运行 HIL 演练…',
    hilLoadError: '无法加载 HIL 状态。',
    hilRunError: 'HIL 演练未能完成。',
    hilLatest: '最近一次实时演练',
    hilNoRun: '运行演练以采集实时遥测数据。',
    hilBaseline: 'W4 参考记录',
    hilPass: '通过',
    hilFail: '未通过',
    hilPoses: '位姿样本',
    hilVdaStates: 'VDA 5050 状态帧',
    hilNavFeedback: 'Nav2 反馈帧',
    hilResidual: 'SE(2) 残差（米）',
    hilPickupError: '取货对接误差（米）',
    hilDropoffError: '卸货对接误差（米）',
    hilCustody: 'WMS 保管状态',
    hilReceipts: 'WMS 交接记录',
    hilMovements: '库存变动记录',
    hilFaultLatches: '当前锁存故障',
    hilLeaseStatus: '走廊通行租约保留状态',
    hilHeldLeases: '当前保留的走廊租约数',
    hilPreserved: '已保留',
    hilNotPreserved: '未保留',
    hilNoFaults: '无',
    hilNotApplicable: '不适用',
    hilNotMeasured: '未测量',
    layoutNames: {
      L0_frozen: '冻结基线',
      L1_dock_decoupled: '独立作业站',
      L2_dual_staging: '双缓冲区',
      L3_twin_arterial: '双主干道',
    },
    capexPackages: {
      fleet_plus_20: '增加 20 台 AGV',
      bogie_bay_plus_1: '增加 1 个转向架工位',
      wheelset_bay_plus_1: '增加 1 个轮对工位',
    },
    hilDrills: {
      nominal: '正常运行',
      comms_timeout: '通信超时',
      pose_drift: '位姿漂移',
      bridge_crash_restart: '进程内重开桥接并核对 WAL',
    },
    hilWorkers: {
      thread: '线程',
      subprocess: '子进程',
    },
    hilCustodyStates: {
      IN_TRANSIT: '运输中',
      RECEIVED: '已入库',
    },
    hilFaults: {
      COMMS_TIMEOUT: '通信超时',
      EXECUTION_DRIFT: '执行轨迹偏差',
    },
    appTitle: 'RF-MARS 集群指令台',
    appSubtitle: '铁路货车检修数字孪生调度中心',
    noSession: '未启动会话',
    dataSource: '数据源',
    simTime: '仿真时钟',
    activeFleet: '活跃车队',
    queuedNodes: '排队工位',
    ready: '就绪',
    connecting: '连接中',
    socketConnected: 'WS 已连接',
    socketStale: 'WS 已断开',
    reconnect: '重连',
    wsAuthError: '鉴权失败：会话被拒绝（WS 1008），请填写有效 API Token 后重连。',
    wsReconnectExhausted: '实时连接多次重试仍失败，已停止自动重连。',
    apiTokenLabel: 'API Token',
    apiTokenPlaceholder: '仅保存在当前标签页会话',
    apiTokenSave: '保存',
    apiTokenClear: '清除',
    apiTokenSaved: '已保存到 sessionStorage',
    apiTokenHint: '用于受保护的导出与 WebSocket 鉴权；保存后请重连。',
    exportFailed: '导出失败',
    actuationDisabled: '已禁发实体控制',
    staleInput: '遥测已过期',
    replayCursor: '回放游标',
    framePrefix: '帧',
    revisionPrefix: '修订',
    tabControls: '运行控制',
    tabAlgorithms: '算法栈 L2–L5',
    tabShiftTakt: '班制与节拍',
    tabCapex: '瓶颈与扩产',
    runControlsTitle: '运行配置',
    algorithmsTitle: '多层算法栈',
    algorithmsSub: '下次运行选择 / 当前生效后端',
    fleetMapTitle: '车间数字孪生视图',
    ganttTitle: '主副线生产与 AGV 转运甘特图',
    shiftTaktTitle: '班制与节拍 KPI',
    bottleneckTitle: '瓶颈诊断与 CAPEX 对比',
    custodyTitle: '齐套依赖与工件托管追溯',
    layoutLabel: '车间场景',
    simulatorLabel: '仿真引擎',
    simUnified: '统一 RF-MARS 引擎',
    simLegacy: '传统单层传输模式',
    agvsLabel: 'AGV 数量',
    wagonsTasksLabel: '检修车辆 / 任务数',
    shiftPresetLabel: '班制预设',
    kittingLabel: '齐套托管策略',
    speedLabel: '倍速 (sim s/s)',
    horizonLabel: '仿真时域 (s)',
    start: '启动仿真',
    pause: '暂停',
    resume: '恢复',
    stop: '停止',
    setSpeed: '应用倍速',
    replayRecording: '录像回放',
    f3Telemetry: 'F3 实体遥测',
    returnToSim: '返回仿真',
    downloadCsv: '导出任务 CSV',
    bridgeTitle: 'F3 遥测桥接 (只读)',
    bridgeHost: '桥接主机',
    bridgePort: '桥接端口',
    attachBridge: '挂载遥测桥',
    detachBridge: '卸载',
    bridgeAttachedMsg: '遥测桥已挂载（仅只读观测）。',
    bridgeDetachedMsg: '遥测桥已卸载。',
    transportOrders: '传统工位点单与加急插单',
    selectNodeHint: '在地图上点击节点以向该工位派单。',
    selectedNodePrefix: '已选节点',
    orderAtSelected: '向所选工位下单',
    pickup: '取货点',
    dropoff: '送货点',
    insertUrgent: '插入加急任务',
    trafficPlanner: '时空交通规划模式',
    trafficFeedback: '交通-生产闭环反馈',
    trafficPeaks: '峰值行驶 / 峰值占用',
    trafficWait: '预约等待 / 占比',
    researchControls: '研究选项与指标',
    releaseProfile: '订单释放策略',
    releaseSingleWave: '默认单批',
    shiftDays: '班次天数',
    repairMix: '修程构成',
    stationPriority: '工位优先级',
    matchedWork: '匹配设备工时',
    commitmentPreemption: '启用发车前抢占',
    kpiDisassembly: '拆解起算：≤3 小时 / 均值',
    kpiArrival: '到达起算：≤3 小时 / 截尾均值',
    kpiConcurrency: '行驶车辆：当前 / 峰值',
    kpiTransport: '车队行驶时间占比',
    kpiPreemption: '抢占成功 / 尝试次数',
    urgentOptions: '紧急运输选项',
    urgentComponent: '部件',
    urgentJob: '现有任务 ID',
    urgentWagon: '车辆工单 ID',
    urgentPreempt: '允许发车前抢占',
    researchDefault: '默认',
    researchAllow: '允许',
    researchDisallow: '不允许',
    legacyCapError: '传统单层模式最多支持 12 辆 AGV；大规模车队请选择「统一 RF-MARS 引擎」。',
    algL2Headway: 'L2 车头时距安全过滤',
    algL2Docking: 'L2 自适应伺服对接',
    algL3Dispatch: 'L3 交通协调调度',
    algL4Rolling: 'L4 滚动时域编排',
    algL5Bottleneck: 'L5 瓶颈与扩产分析',
    nextRunTag: '下次运行',
    activeTag: '当前生效',
    noCommittedProvider: '尚未提交算法实例',
    fallbackNa: '回退原因: N/A',
    reservationsPrefix: '受护预约引擎',
    fit: '适应全图',
    detailZoom: '细节放大',
    panLeft: '左移视野',
    panUp: '上移视野',
    panDown: '下移视野',
    panRight: '右移视野',
    inspectNode: '定位节点',
    chooseNode: '选择节点定位...',
    selectNodePrompt: '点击地图上的工位/节点，或从下拉框检索详情。',
    legendIdle: '空闲',
    legendAssigned: '执行中',
    legendQueue: '排队',
    legendObstacle: '障碍区',
    legendExclusion: '禁行区',
    nodesUnit: '节点',
    vehiclesUnit: '车',
    agvsAtNode: '台 AGV 在位',
    queuedUnit: '排队中',
    clearSelection: '清除联动高亮',
    ganttIdleMsg: '启动统一仿真会话后，将在此同步展示四线工艺与 18 工序甘特图。',
    ganttWaitingMsg: '等待首帧统一状态提交...',
    simTimeAxis: '仿真时间轴',
    rfMarsLinesGroup: 'RF-MARS 四大检修主副线',
    wholeLineStagesGroup: 'WholeLine 轮对线 18 工序',
    agvTransportGroup: 'AGV 协同转运',
    rfMarsAgvsLane: 'RF-MARS 车队转运',
    wholeLineAgvsLane: '轮对线载体转运',
    activeShiftSuffix: 'h 当前班制',
    metricWorkingHours: '有效工时 (h)',
    metricCompletions: '班内完工',
    metricThroughput: '小时吞吐 (辆/h)',
    metricUtilization: '工位利用率',
    metricTakt: '单车节拍 (s/辆)',
    metricCriticalPath: '关键路径下界 (s)',
    negativeQueueSlack: '负余量预警',
    minimumQueueSlack: '最小排队余量',
    queueSlackNa: '排队余量 · N/A',
    wagonPrefix: '车辆',
    addedBays: '新增工位',
    addedAgvs: '新增 AGV',
    costPerBay: '单工位成本',
    costPerAgv: '单车成本',
    compareAtRevision: '按当前修订号对比',
    comparing: '正在按钉扎帧计算对比…',
    readOnlyHint: '只读分析 · 不改动当前运行态与车队配置',
    equivalentWagonsNote: '观测区间等效整车产能',
    estimateUnavailable: '当前观测样本不足，暂无法估算',
    colCase: '方案',
    colCapacity: '等效产能',
    colChange: '增益',
    colConstraint: '主导瓶颈',
    colCost: '投入成本',
    caseBaseline: '基线 Baseline',
    caseBayOption: '增工位方案',
    caseFleetOption: '增车队方案',
    bayOptionStage: '扩容目标工序',
    saturatedBaysSuffix: '个饱和工位',
    forecastTitle: '实时因果瓶颈预测',
    forecastLiveBadge: '实时帧',
    forecastPinnedBadge: '定版投影',
    forecastUnavailable: '预测暂不可用（需要至少一个已提交的观测前沿）',
    forecastActive: '当前瓶颈',
    forecastShifting: '转移候选',
    forecastLead: '预计提前量',
    forecastLeadUnit: '秒',
    forecastConfidence: '置信度',
    forecastHorizon15: '15 分钟风险',
    forecastHorizon30: '30 分钟风险',
    forecastApm: 'APM 工位状态',
    forecastLegendProductive: '生产中',
    forecastLegendBlocked: '阻塞',
    forecastLegendStarved: '待料',
    forecastLegendInactive: '空闲',
    forecastKindStation: '工位',
    forecastKindCorridor: '通道',
    forecastNoValue: '暂无',
    riskCritical: '危急',
    riskHigh: '高',
    riskElevated: '偏高',
    riskLow: '低',
    close: '关闭',
    loadingCustody: '正在加载托管与收货账本…',
    kittingDependencies: '齐套工艺依赖 (Kitting DAG)',
    workpieceCustody: '工件序列号托管记录',
    noCustodyMsg: '当前修订号下该作业暂无托管记录。',
    assignedSerial: '指派序列号',
    actualSerial: '实测序列号',
    serialMismatchPrefix: '序列号不匹配 · 拒收观测',
    eligiblePool: '合格互换池',
    familyLabel: '族系',
    lotLabel: '批次',
    anyLabel: '不限',
    holderLabel: '当前持有者',
    holderHistoryLabel: '流转轨迹',
    transferReceipts: '七阶段交接收货链 (7-Stage Receipts)',
    noReceiptsMsg: '当前修订号下该作业暂无收货回执。',
    parentReceiptPrefix: '上级回执',
    carrierPrefix: '载具',
    bayPrefix: '工位',
    toggleLeft: '折叠/展开左侧控制栏',
    toggleRight: '折叠/展开右侧分析栏',
    toggleBottom: '折叠/展开底部甘特图',
    mapAuditBtn: 'G1–G6 校验',
    mapAuditTitle: '六图几何合规与准入校验 (G1–G6)',
    uploadBundleBtn: '上传自定义六图 JSON 校验',
    assetOriginLabel: '资产来源',
    clearanceTableTitle: '异构车型通道净空准入',
    parkingAuditTitle: '泊位容量与坐标唯一性',
    headwayCorridor: '同向跟驰走廊',
    exclusiveLocks: '会车互斥锁',
    faultInjectionTitle: '在线扰动与错料故障注入',
    faultLaneBtn: '通道封闭',
    faultBayBtn: '工位停机',
    faultSerialBtn: '错料序列号探测',
    faultDurationLabel: '时长 (s)',
    exportAuditBundle: '导出审计证据包 JSON',
    theoremApplicable: '定理适用',
    theoremScopedOut: '条件外 / 工程代理',
    highTaktOptionsTitle: 'v2.4.0 高节拍调度参数',
    g4ParallelBaysOpt: 'G4 并行副线工位',
    nonNestedFleetOpt: '5 类非嵌套异构车队',
    dispatchChainingOpt: '就地链式连续派工',
    escrowGatedOpt: 'DETA 托管准入控制',
    physicalFeedbackOpt: '物理伺服与安全盾反馈',
    realisticG4Opt: 'WholeLine 真实 G4 节拍',
    modelPresetLabel: '工业运营模型预设',
    modelPresetCustom: '自定义开关',
    mesWmsTitle: '四副线 · ASRS & MES/WMS',
    agvCrossLineRatio: '跨线 AGV 转运率',
    coverageRatioLabel: '完工交接覆盖率',
    asrsCoverageLabel: 'ASRS 物理覆盖率',
    wmsConservationLabel: '物料守恒',
    stockoutReplenishLabel: '阻塞 / 补库',
    asrsTxLabel: '立体库事务',
    reworkCountLabel: '探伤返工',
    mesWorkordersLabel: 'MES 工单与加急',
    wmsInventoryLabel: 'WMS ASRS 库位库存',
    expediteBtn: '加急',
    replenishBtn: '+10 补库',
    noMesWmsMsg: '启动统一仿真运行后实时展示四副线与 MES/WMS 账本',
    congestionHeatmap: '拥堵热力图',
    heatmapMaxWait: '节点/通道峰值锁等待',
    sgmMemirTitle: 'SGM-MEMIR 实时遥测',
    sgmBerthChoices: 'MEMIR 泊位检索',
    sgmTollAdjustments: 'SGM 方向拥堵费',
    sgmMaxCorridorWait: '节点/通道峰值等待',
    sgmFlowPrior: '流先验节点',
    sgmActiveOrigins: '活跃起点',
    sgmDeadheadGuard: '空驶拦截',
    stepAction: '步进',
    resetAction: '重置',
    executionStrategyLabel: '执行策略配置',
    executionStrategies: { standard: '标准执行', a0_core_sched: 'A0 · 联合核心调度', a0_convoy: 'A0 · 编队协同', a1_traffic_org: 'A1 · 交通组织', a2_codesign: 'A2 · 布局协同设计' },
    tuningDrawerLabel: '运行微调 · 4 项',
    secCoreSetup: '场景与核心参数',
    secTrafficAuthority: '交通规划与权限控制',
    secAdvancedPhysics: '进阶建模与研究参数',
    secLiveOperations: '实时演练与数据流',
    seedLabel: '随机种子',
    wipCapLabel: 'WIP 上限',
    disturbanceLabel: 'F2 扰动工况',
    disturbanceNominal: '标称工况 (nominal)',
    disturbancePerturbed: '扰动压测 (perturbed)',
    processTopologyLabel: '工序拓扑',
    topoFlat: '扁平四副线 (flat_4branch)',
    topoNested: '嵌套转向架-轮轴 (nested_blocks)',
    wmsModeLabel: 'WMS 库存模式',
    wmsLegacy: '轻量核算 (legacy)',
    wmsStrict: '严格因果扣账 (strict_causal)',
    asrsDispatchOpt: 'AS/RS 立体库物理派工',
    conflictLockLabel: '通道锁模式',
    lockBoundary: '边界锁 (boundary)',
    lockLegacyUnion: '传统并集 (legacy_union)',
    pdgLivenessOpt: 'PDG 死锁活性守卫',
    coreSchedVariantLabel: 'CoRe-Sched 变体',
    reservationBackendLabel: '预约引擎后端',
    backendAuto: '自动 (Rust 优先)',
    backendNative: '强制 Rust 原生',
    backendPython: 'Python 回退',
    legacyPlannerLabel: '路径规划器',
    legacyAllocatorLabel: '任务分配器',
    legacyPolicyLabel: '重排策略',
    legacyAisleCapLabel: '通道容量',
    legacyUrgentRatioLabel: '急单比例',
    speedQuickLabel: '快捷倍速',
    speedMax: '极速',
    resetDefaultsBtn: '重置默认',
    activeCountBadge: '项已启用',
    presetManagedTag: '预设托管',
    berthCapWarn: '当前 AGV 数超出该地图已标定泊位',
    coreSchedGuardHint: 'CoRe-Sched 联合调控需在 MV3+ 地图的 A0 严格固定布局 (L0) 下启用。',
    m2ExtMv5Hint: 'M2-Ext 嵌套模型仅支持 MV5 地图（如 railway03_slp）且车队不超泊位。',
    nativeFallbackHint: '当前演示预设请求 Rust 原生内核，如未编译请将预约引擎切至“自动”。',
    layerRoutes: '路径',
    layerZones: '区标',
    layerTrails: '尾迹',
    v400Toggle: 'v400 投影',
    canvasPlayPause: '画布暂停或继续',
    canvasMoving: '在途',
    canvasCarrying: '满载',
    canvasActiveBays: '作业工位',
    canvasProcessingHint: '拆解/检修作业进行中',
    canvasNextDispatch: '预计派车',
    legendCarrying: '满载转运',
    legendDocking: '装卸对接',
    legendBusyBay: '作业工位',
    agvInspectorTitle: 'AGV 实时遥测',
    agvFollow: '跟随',
    agvFollowing: '跟随中',
    agvClear: '关闭',
    agvPhaseLabels: {
      IDLE: '停泊待命',
      TO_PICKUP: '空载赴取',
      LOADING: '装货对接',
      CARRYING: '满载转运',
      UNLOADING: '卸货对接',
      RETURNING: '空载返泊',
      OBSERVED: '外部观测',
    },
    agvComponentLabels: {
      bogie: '转向架',
      wheelset: '轮对',
      coupler: '车钩',
      brake_valve: '制动阀',
    },
    agvClickHint: '点击地图上的车辆可高亮预约路径',
  },
  en: {
    maps: ONBOARDING.en,
    overview: 'Overview',
    workbench: 'Console workbench',
    codesignStudio: 'Co-Design Studio',
    whatIfLayout: 'Layout Co-Design (What-If)',
    whatIfHint: 'Parametric simulation on Railway03. The frozen baseline is L0.',
    whatIfRailwayHint: 'Select Railway03 to use an L1–L3 layout.',
    defaultLayout: 'Default · Frozen baseline',
    optInResearchControls: 'Opt-In Research Controls',
    onlineCrcLns: 'Online Rolling CRC-LNS',
    dynamicRecovery: 'Selective Dynamic Recovery',
    activeRunSettings: 'Active run settings',
    recordedRunSettings: 'Recorded run settings',
    enabled: 'On',
    disabled: 'Off',
    replans: 'Replans',
    maxReplanMs: 'Max replan (ms)',
    selectiveDeferrals: 'Selective deferrals',
    healthyBypasses: 'Healthy bypasses',
    reworkActivations: 'Rework activations',
    analyticalBounds: 'Analytical structural bounds',
    analyticalFleetNote: 'Fleet size for six-graph validation',
    codesignLoadFailed: 'Co-design analysis could not be loaded.',
    codesignLoading: 'Analyzing Railway03 layouts…',
    cycleRank: 'Cycle rank',
    bridgeCount: 'Bridges',
    safeWaitNodes: 'Safe wait nodes',
    sixGraphErrors: 'Six-graph errors',
    cutCapacity: 'Cut ceiling (jobs/h)',
    topChokes: 'Top structural chokes',
    resourceLabel: 'Resource',
    applyWhatIf: 'Apply in What-If Run',
    w1Evidence: 'Verified W1 empirical results',
    w1Unavailable: 'The W1 experiment summary is unavailable.',
    w1Saturated: 'Saturated fleet',
    w1SeedCount: 'Seeds',
    w1Production: 'Production regime',
    throughputJobs: 'Saturated jobs/h',
    travelingAgvs: 'Traveling AGVs, mean / peak',
    arrival3h: 'Within 3h of arrival',
    disassembly3h: 'Within 3h of disassembly',
    capexFrontier: 'CAPEX Pareto frontier',
    capexScenarioCost: 'Illustrative cost units',
    capexInvestment: 'Investment',
    capexJobsDelta: 'Change in jobs/h',
    capexTravelDelta: 'Change in mean traveling AGVs',
    capexWaitDelta: 'Wait share change (pp)',
    hilTitle: 'Closed-Loop HIL',
    hilScope: 'Local TCP loopback twin. Onsite physical robot acceptance is pending.',
    hilDrill: 'HIL drill',
    hilWorker: 'Twin worker',
    hilRun: 'Run Closed-Loop HIL Drill',
    hilRunning: 'Running HIL drill…',
    hilLoadError: 'HIL status could not be loaded.',
    hilRunError: 'The HIL drill could not be completed.',
    hilLatest: 'Latest live drill',
    hilNoRun: 'Run a drill to collect live telemetry.',
    hilBaseline: 'Recorded W4 reference',
    hilPass: 'Passed',
    hilFail: 'Failed',
    hilPoses: 'Pose samples',
    hilVdaStates: 'VDA 5050 states',
    hilNavFeedback: 'Nav2 feedback frames',
    hilResidual: 'SE(2) residual (m)',
    hilPickupError: 'Pickup alignment (m)',
    hilDropoffError: 'Drop-off alignment (m)',
    hilCustody: 'WMS custody',
    hilReceipts: 'WMS receipts',
    hilMovements: 'Inventory movements',
    hilFaultLatches: 'Active fault latches',
    hilLeaseStatus: 'Corridor lease preservation',
    hilHeldLeases: 'Held corridor leases',
    hilPreserved: 'Preserved',
    hilNotPreserved: 'Not preserved',
    hilNoFaults: 'None',
    hilNotApplicable: 'Not applicable',
    hilNotMeasured: 'Not measured',
    layoutNames: {
      L0_frozen: 'Frozen baseline',
      L1_dock_decoupled: 'Decoupled docks',
      L2_dual_staging: 'Dual staging',
      L3_twin_arterial: 'Twin arterials',
    },
    capexPackages: {
      fleet_plus_20: '20 additional AGVs',
      bogie_bay_plus_1: 'Additional bogie bay',
      wheelset_bay_plus_1: 'Additional wheelset bay',
    },
    hilDrills: {
      nominal: 'Nominal operation',
      comms_timeout: 'Communications timeout',
      pose_drift: 'Pose drift',
      bridge_crash_restart: 'Bridge reopen and WAL reconciliation',
    },
    hilWorkers: {
      thread: 'Thread',
      subprocess: 'Subprocess',
    },
    hilCustodyStates: {
      IN_TRANSIT: 'In transit',
      RECEIVED: 'Received',
    },
    hilFaults: {
      COMMS_TIMEOUT: 'Communications timeout',
      EXECUTION_DRIFT: 'Execution drift',
    },
    appTitle: 'RF-MARS Fleet Console',
    appSubtitle: 'Railway Freight Overhaul Digital-Twin Command',
    noSession: 'No session',
    dataSource: 'Data Source',
    simTime: 'Sim Clock',
    activeFleet: 'Active Fleet',
    queuedNodes: 'Queued Bays',
    ready: 'Ready',
    connecting: 'Connecting',
    socketConnected: 'Socket connected',
    socketStale: 'Socket stale',
    reconnect: 'Reconnect',
    wsAuthError: 'Authentication failed: the session was refused (WS 1008). Provide a valid API token and reconnect.',
    wsReconnectExhausted: 'Live connection retries exhausted; automatic reconnect stopped.',
    apiTokenLabel: 'API Token',
    apiTokenPlaceholder: 'Session-only, never persisted',
    apiTokenSave: 'Save',
    apiTokenClear: 'Clear',
    apiTokenSaved: 'Saved to sessionStorage',
    apiTokenHint: 'Used for protected exports and WebSocket auth; reconnect after saving.',
    exportFailed: 'Export failed',
    actuationDisabled: 'Actuation disabled',
    staleInput: 'stale input',
    replayCursor: 'Replay cursor',
    framePrefix: 'Frame',
    revisionPrefix: 'Revision',
    tabControls: 'Run Controls',
    tabAlgorithms: 'Algorithms L2–L5',
    tabShiftTakt: 'Shift & Takt',
    tabCapex: 'Bottleneck / CAPEX',
    runControlsTitle: 'Run controls',
    algorithmsTitle: 'Algorithms',
    algorithmsSub: 'Next run / Active backend',
    fleetMapTitle: 'Fleet & layout',
    ganttTitle: 'Production & transport',
    shiftTaktTitle: 'Shift & takt',
    bottleneckTitle: 'Bottleneck / CAPEX',
    custodyTitle: 'Kitting & custody',
    layoutLabel: 'Layout',
    simulatorLabel: 'Simulator',
    simUnified: 'Unified RF-MARS',
    simLegacy: 'Legacy transport',
    agvsLabel: 'AGVs',
    wagonsTasksLabel: 'Wagons / tasks',
    shiftPresetLabel: 'Shift preset',
    kittingLabel: 'Kitting',
    speedLabel: 'Speed (sim s/s)',
    horizonLabel: 'Horizon (s)',
    start: 'Start',
    pause: 'Pause',
    resume: 'Resume',
    stop: 'Stop',
    setSpeed: 'Set speed',
    replayRecording: 'Replay recording',
    f3Telemetry: 'F3 telemetry',
    returnToSim: 'Return to simulation',
    downloadCsv: 'Download tasks CSV',
    bridgeTitle: 'F3 Telemetry Bridge (Read-only)',
    bridgeHost: 'Bridge host',
    bridgePort: 'Bridge port',
    attachBridge: 'Attach telemetry bridge',
    detachBridge: 'Detach',
    bridgeAttachedMsg: 'Telemetry bridge attached.',
    bridgeDetachedMsg: 'Telemetry bridge detached.',
    transportOrders: 'Transport orders',
    selectNodeHint: 'Select a map node to place a station order.',
    selectedNodePrefix: 'Selected node',
    orderAtSelected: 'Order at selected node',
    pickup: 'Pickup',
    dropoff: 'Drop-off',
    insertUrgent: 'Insert urgent transport',
    trafficPlanner: 'Traffic planner (new run)',
    trafficFeedback: 'Traffic-to-production feedback',
    trafficPeaks: 'Traveling / busy peaks',
    trafficWait: 'Reservation wait / share',
    researchControls: 'Research options and KPIs',
    releaseProfile: 'Release profile',
    releaseSingleWave: 'Default single wave',
    shiftDays: 'Shift days',
    repairMix: 'Repair class mix',
    stationPriority: 'Station priority',
    matchedWork: 'Match machine work budget',
    commitmentPreemption: 'Enable pre-departure preemption',
    kpiDisassembly: 'From disassembly: ≤3 h / mean',
    kpiArrival: 'From arrival: ≤3 h / restricted mean',
    kpiConcurrency: 'Traveling AGVs: current / peak',
    kpiTransport: 'Fleet time spent traveling',
    kpiPreemption: 'Preemptions accepted / attempted',
    urgentOptions: 'Urgent transport options',
    urgentComponent: 'Component',
    urgentJob: 'Existing job ID',
    urgentWagon: 'Wagon ID',
    urgentPreempt: 'Allow pre-departure preemption',
    researchDefault: 'Default',
    researchAllow: 'Allow',
    researchDisallow: 'Do not allow',
    legacyCapError: 'Legacy transport supports up to 12 AGVs. Select Unified RF-MARS for larger fleets.',
    algL2Headway: 'L2 Headway',
    algL2Docking: 'L2 Docking',
    algL3Dispatch: 'L3 Dispatch',
    algL4Rolling: 'L4 Rolling horizon',
    algL5Bottleneck: 'L5 Bottleneck / CAPEX',
    nextRunTag: 'Next run',
    activeTag: 'Active',
    noCommittedProvider: 'No committed provider',
    fallbackNa: 'Fallback reason: N/A',
    reservationsPrefix: 'Reservations',
    fit: 'Fit',
    detailZoom: 'Detail zoom',
    panLeft: 'Pan left',
    panUp: 'Pan up',
    panDown: 'Pan down',
    panRight: 'Pan right',
    inspectNode: 'Inspect node',
    chooseNode: 'Choose a node',
    selectNodePrompt: 'Select a node on the map or from the list.',
    legendIdle: 'Idle',
    legendAssigned: 'Assigned',
    legendQueue: 'Queue',
    legendObstacle: 'Obstacle',
    legendExclusion: 'Exclusion',
    nodesUnit: 'nodes',
    vehiclesUnit: 'vehicles',
    agvsAtNode: 'AGVs at node',
    queuedUnit: 'queued',
    clearSelection: 'Clear selection',
    ganttIdleMsg: 'Start a unified simulation to see its timeline.',
    ganttWaitingMsg: 'Timeline unavailable until a unified frame is committed.',
    simTimeAxis: 'Simulation time',
    rfMarsLinesGroup: 'RF-MARS lines',
    wholeLineStagesGroup: 'WholeLine stages',
    agvTransportGroup: 'AGV transport',
    rfMarsAgvsLane: 'RF-MARS AGVs',
    wholeLineAgvsLane: 'WholeLine AGVs',
    activeShiftSuffix: 'h active shift',
    metricWorkingHours: 'Working hours',
    metricCompletions: 'Completions',
    metricThroughput: 'Throughput (wagons/h)',
    metricUtilization: 'Bay utilization',
    metricTakt: 'Takt (s/wagon)',
    metricCriticalPath: 'Critical-path bound (s)',
    negativeQueueSlack: 'Negative queue slack',
    minimumQueueSlack: 'Minimum queue slack',
    queueSlackNa: 'Queue slack · N/A',
    wagonPrefix: 'Wagon',
    addedBays: 'Added bays',
    addedAgvs: 'Added AGVs',
    costPerBay: 'Cost per bay',
    costPerAgv: 'Cost per AGV',
    compareAtRevision: 'Compare at current revision',
    comparing: 'Comparing…',
    readOnlyHint: 'Read-only analysis · zero runtime mutation',
    equivalentWagonsNote: 'Equivalent wagons per observed interval',
    estimateUnavailable: 'Estimate unavailable',
    colCase: 'Case',
    colCapacity: 'Capacity',
    colChange: 'Change',
    colConstraint: 'Constraint',
    colCost: 'Cost',
    caseBaseline: 'Baseline',
    caseBayOption: 'Bay option',
    caseFleetOption: 'Fleet option',
    bayOptionStage: 'Bay option stage',
    saturatedBaysSuffix: 'saturated bays',
    forecastTitle: 'Live causal bottleneck forecast',
    forecastLiveBadge: 'live frame',
    forecastPinnedBadge: 'pinned projection',
    forecastUnavailable: 'Forecast unavailable until the engine commits its first observation frontier.',
    forecastActive: 'Active',
    forecastShifting: 'Shifting',
    forecastLead: 'Lead',
    forecastLeadUnit: 's',
    forecastConfidence: 'confidence',
    forecastHorizon15: '15 min risk',
    forecastHorizon30: '30 min risk',
    forecastApm: 'APM station state',
    forecastLegendProductive: 'Productive',
    forecastLegendBlocked: 'Blocked',
    forecastLegendStarved: 'Starved',
    forecastLegendInactive: 'Inactive',
    forecastKindStation: 'Station',
    forecastKindCorridor: 'Corridor',
    forecastNoValue: 'n/a',
    riskCritical: 'critical',
    riskHigh: 'high',
    riskElevated: 'elevated',
    riskLow: 'low',
    close: 'Close',
    loadingCustody: 'Loading custody…',
    kittingDependencies: 'Kitting dependencies',
    workpieceCustody: 'Workpiece custody',
    noCustodyMsg: 'No custody records for this job at the selected revision.',
    assignedSerial: 'Assigned serial',
    actualSerial: 'Actual serial',
    serialMismatchPrefix: 'Serial mismatch · Rejected observation',
    eligiblePool: 'Eligible pool',
    familyLabel: 'Family',
    lotLabel: 'Lot',
    anyLabel: 'Any',
    holderLabel: 'Holder',
    holderHistoryLabel: 'Holder history',
    transferReceipts: 'Transfer receipts',
    noReceiptsMsg: 'No transfer receipts for this job at the selected revision.',
    parentReceiptPrefix: 'Parent receipt',
    carrierPrefix: 'Carrier',
    bayPrefix: 'Bay',
    toggleLeft: 'Toggle left controls rail',
    toggleRight: 'Toggle right telemetry rail',
    toggleBottom: 'Toggle bottom Gantt dock',
    mapAuditBtn: 'Map Audit',
    mapAuditTitle: 'Six-Graph G1–G6 Compliance Audit',
    uploadBundleBtn: 'Validate Custom Six-Graph JSON',
    assetOriginLabel: 'Asset origin',
    clearanceTableTitle: 'Heterogeneous Class Clearance',
    parkingAuditTitle: 'Parking Capacity & Uniqueness',
    headwayCorridor: 'Follow Corridors',
    exclusiveLocks: 'Exclusive Locks',
    faultInjectionTitle: 'Live Fault & Mismatch Injection',
    faultLaneBtn: 'Lane Closure',
    faultBayBtn: 'Bay Outage',
    faultSerialBtn: 'Wrong-Serial Probe',
    faultDurationLabel: 'Duration (s)',
    exportAuditBundle: 'Download Audit Bundle',
    theoremApplicable: 'Theorem applies',
    theoremScopedOut: 'Scoped out',
    highTaktOptionsTitle: 'v2.4.0 High-Takt Options',
    g4ParallelBaysOpt: 'G4 Parallel Subline Bays',
    nonNestedFleetOpt: '5-Class Non-Nested Fleet',
    dispatchChainingOpt: 'In-Place Dispatch Chaining',
    escrowGatedOpt: 'DETA Escrow Admission',
    physicalFeedbackOpt: 'Servo + MetricShield Feedback',
    realisticG4Opt: 'WholeLine Realistic G4 Timing',
    modelPresetLabel: 'Model Operational Preset',
    modelPresetCustom: 'Custom switches',
    mesWmsTitle: '4-Subline · ASRS & MES/WMS',
    agvCrossLineRatio: 'Cross-Line AGV Ratio',
    coverageRatioLabel: 'Custody Coverage',
    asrsCoverageLabel: 'ASRS Physical Cov',
    wmsConservationLabel: 'Conservation',
    stockoutReplenishLabel: 'Holds / Replen',
    asrsTxLabel: 'ASRS Tx',
    reworkCountLabel: 'NDT Rework',
    mesWorkordersLabel: 'MES Workorders',
    wmsInventoryLabel: 'WMS ASRS Stock',
    expediteBtn: 'Expedite',
    replenishBtn: '+10 Replenish',
    noMesWmsMsg: 'Start a unified run to stream 4-subline & MES/WMS state',
    congestionHeatmap: 'Congestion Heatmap',
    heatmapMaxWait: 'Peak resource wait',
    sgmMemirTitle: 'SGM-MEMIR Live Telemetry',
    sgmBerthChoices: 'MEMIR Queries',
    sgmTollAdjustments: 'SGM Dir. Tolls',
    sgmMaxCorridorWait: 'Peak Resource Wait',
    sgmFlowPrior: 'Prior Nodes',
    sgmActiveOrigins: 'Origins',
    sgmDeadheadGuard: 'Empty Guard',
    stepAction: 'Step',
    resetAction: 'Reset',
    executionStrategyLabel: 'Execution Strategy Profile',
    executionStrategies: { standard: 'Standard', a0_core_sched: 'A0 · CoRe-Sched', a0_convoy: 'A0 · Convoy', a1_traffic_org: 'A1 · Traffic Organization', a2_codesign: 'A2 · Layout Co-Design' },
    tuningDrawerLabel: 'Run Tuning · 4 Items',
    secCoreSetup: 'Scenario & Core Setup',
    secTrafficAuthority: 'Traffic & Authority',
    secAdvancedPhysics: 'Advanced Physics & Research',
    secLiveOperations: 'Live Ops & Telemetry',
    seedLabel: 'Seed',
    wipCapLabel: 'WIP cap',
    disturbanceLabel: 'F2 disturbance',
    disturbanceNominal: 'Nominal',
    disturbancePerturbed: 'Perturbed stress',
    processTopologyLabel: 'Process topology',
    topoFlat: 'Flat 4-branch',
    topoNested: 'Nested bogie-wheelset',
    wmsModeLabel: 'WMS inventory',
    wmsLegacy: 'Legacy accounting',
    wmsStrict: 'Strict causal',
    asrsDispatchOpt: 'AS/RS Physical AGV Dispatch',
    conflictLockLabel: 'Conflict lock',
    lockBoundary: 'Boundary lock',
    lockLegacyUnion: 'Legacy union',
    pdgLivenessOpt: 'PDG Liveness Guard',
    coreSchedVariantLabel: 'CoRe-Sched variant',
    reservationBackendLabel: 'Reservation kernel',
    backendAuto: 'Auto (Rust preferred)',
    backendNative: 'Force Rust native',
    backendPython: 'Python fallback',
    legacyPlannerLabel: 'Planner',
    legacyAllocatorLabel: 'Allocator',
    legacyPolicyLabel: 'Reschedule policy',
    legacyAisleCapLabel: 'Aisle capacity',
    legacyUrgentRatioLabel: 'Urgent ratio',
    speedQuickLabel: 'Speed presets',
    speedMax: 'MAX',
    resetDefaultsBtn: 'Reset',
    activeCountBadge: 'active',
    presetManagedTag: 'Preset',
    berthCapWarn: 'AGVs exceed authored parking slots on this map',
    coreSchedGuardHint: 'CoRe-Sched joint optimization requires an MV3+ map with A0 strict fixed layout (L0).',
    m2ExtMv5Hint: 'M2-Ext requires an MV5 map (e.g. railway03_slp) within authored parking capacity.',
    nativeFallbackHint: 'This demo requests the native Rust kernel; switch Reservation kernel to Auto if not compiled.',
    layerRoutes: 'Routes',
    layerZones: 'Zones',
    layerTrails: 'Trails',
    v400Toggle: 'v400 projection',
    canvasPlayPause: 'Canvas play or pause',
    canvasMoving: 'Moving',
    canvasCarrying: 'Loaded',
    canvasActiveBays: 'Active bays',
    canvasProcessingHint: 'Stations processing wagons',
    canvasNextDispatch: 'Next dispatch',
    legendCarrying: 'Loaded AGV',
    legendDocking: 'Docking',
    legendBusyBay: 'Busy bay',
    agvInspectorTitle: 'AGV Live Telemetry',
    agvFollow: 'Follow',
    agvFollowing: 'Following',
    agvClear: 'Close',
    agvPhaseLabels: {
      IDLE: 'Idle parked',
      TO_PICKUP: 'To pickup',
      LOADING: 'Loading',
      CARRYING: 'Loaded transit',
      UNLOADING: 'Unloading',
      RETURNING: 'Returning',
      OBSERVED: 'Observed',
    },
    agvComponentLabels: {
      bogie: 'Bogie',
      wheelset: 'Wheelset',
      coupler: 'Coupler',
      brake_valve: 'Brake valve',
    },
    agvClickHint: 'Click any AGV on the map to highlight its reserved path',
  },
};

export function trafficPlannerOptionInfo(
  mode: string,
  lang: Lang,
): { label: string; tooltip: string } {
  const table: Record<string, { zh: { label: string; tooltip: string }; en: { label: string; tooltip: string } }> = {
    T0_contiguous: {
      zh: {
        label: 'T0 · 连续预约基线',
        tooltip: '固定路径连续占用预约基线（无泊位重选或绕行）',
      },
      en: {
        label: 'T0 · Contiguous Baseline',
        tooltip: 'Fixed-path contiguous reservation baseline',
      },
    },
    T1_path_berth: {
      zh: {
        label: 'T1 · 多路径与泊位优选',
        tooltip: 'G3 约束下的候选多路径与停泊位排序',
      },
      en: {
        label: 'T1 · Path & Berth Selection',
        tooltip: 'Candidate multi-path and staging berth ranking under G3',
      },
    },
    T2_segmented_buffer: {
      zh: {
        label: 'T2 · 分段安全缓冲',
        tooltip: '跨工段安全避让节点分段等待',
      },
      en: {
        label: 'T2 · Segmented Buffer',
        tooltip: 'Safe-haven segmented waits between legs',
      },
    },
    T3_ea_cpsipp: {
      zh: {
        label: 'T3 · EA-CPSIPP 安全区间',
        tooltip: '精确时间扩展安全区间路径规划',
      },
      en: {
        label: 'T3 · EA-CPSIPP',
        tooltip: 'Exact time-expanded safe interval path planning',
      },
    },
    T4_meso_cpsipp: {
      zh: {
        label: 'T4 · 中观拥堵定价规划',
        tooltip: '中观拥堵收费路由与派工协同',
      },
      en: {
        label: 'T4 · Meso-Priced CPSIPP',
        tooltip: 'Mesoscopic congestion-priced routing and dispatch',
      },
    },
    T5_closed_loop: {
      zh: {
        label: 'T5 · 交通-生产闭环协同',
        tooltip: '交通阻塞与生产节拍闭环联合优化',
      },
      en: {
        label: 'T5 · Closed-Loop Co-Opt',
        tooltip: 'Closed-loop traffic-production co-optimization',
      },
    },
    T6_sgm_memir: {
      zh: {
        label: 'T6 · SGM-MEMIR 因果流控',
        tooltip: 'SGM 有向拥堵收费（空驶不绕行保护）+ MEMIR 双时间尺度驻留记忆泊位优选',
      },
      en: {
        label: 'T6 · SGM-MEMIR (v2.9)',
        tooltip: 'Causal directional-flow tolls (SGM) + dual-timescale dwell-memory berth selection (MEMIR) with empty-deadhead guard',
      },
    },
  };
  const entry = table[mode];
  if (!entry) return { label: mode, tooltip: mode };
  return entry[lang];
}

export function scenarioDisplayName(scenarioId: string, lang: Lang): string {
  const zhMap: Record<string, string> = {
    workshop: 'workshop · MAP-01 整车检修车间',
    wheelset_workshop_v2: 'wheelset_workshop_v2 · MAP-02 v2 轮对副线',
    MAP01_v2: 'MAP01_v2 · 扩容参数化整车车间',
    'Workshop-F': 'Workshop-F · 拥堵异构基准车间',
    railway01: 'railway01 · B7 铁路检修基准 01',
    railway02: 'railway02 · B7 轮对副线基准 02',
    railway03_slp: 'railway03_slp · B7 SLP 参考工厂 03',
    ring: 'ring · 环状拓扑基准',
    grid: 'grid · 网格拓扑基准',
    hub: 'hub · 枢纽拓扑基准',
  };
  if (lang === 'zh') return zhMap[scenarioId] ?? scenarioId;
  if (scenarioId === 'wheelset_workshop_v2') return 'wheelset_workshop_v2 · MAP-02 v2';
  return scenarioId;
}

export function kittingDisplayName(mode: string, lang: Lang): string {
  if (lang === 'en') return mode;
  if (mode === 'SERIAL_MATCHED') return 'SERIAL_MATCHED · 序列号';
  if (mode === 'HYBRID_KITTING') return 'HYBRID_KITTING · 混合配对';
  if (mode === 'INTERCHANGEABLE_POOL') return 'INTERCHANGEABLE_POOL · 互换池';
  return mode;
}

export function initialLang(): Lang {
  try {
    const queryLang = new URLSearchParams(window.location.search).get('lang');
    if (queryLang === 'en' || queryLang === 'zh') return queryLang;
    const saved = window.localStorage.getItem('rf_mars_lang');
    if (saved === 'en' || saved === 'zh') return saved;
  } catch {
    // ignore storage restriction
  }
  return 'zh';
}
