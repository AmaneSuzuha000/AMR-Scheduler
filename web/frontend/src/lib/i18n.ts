import type { Lang } from './types';

export interface Dictionary {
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
}

export const DICT: Record<Lang, Dictionary> = {
  zh: {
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
  },
  en: {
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
