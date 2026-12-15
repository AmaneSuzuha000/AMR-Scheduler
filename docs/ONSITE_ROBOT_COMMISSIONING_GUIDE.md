# Onsite Robot, ROS 2 Nav2, OPC UA PLC, and VDA 5050 v3.0.1 Commissioning

The current validation tier for heavy rail-depot deployment is `HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT` (and `PROTOCOL_VERIFIED_PENDING_SITE_PLC` for the read-only OPC UA safety PLC adapter). Both the `railway03_slp` twin and `wheelset_workshop_v2` twin run over localhost TCP with `actuation_enabled=False`. Simulation and loopback protocol drills **do not** substitute for onsite vehicle calibration or physical safety PLC sign-off. The MQTT (`Vda5050MqttAdapter`), OPC UA (`OpcUaReadOnlyAdapter`), MES/WMS REST outbox (`MesWmsRestOutbox`), and ROS 2 adapters observe live interfaces and serialize test messages while hard-blocking motion actuation (`ActuationDisabledError` whenever `actuation_enabled=False`). Use the robot vendor's approved commissioning controls for supervised motion. Site acceptance requires the signed evidence below.

## 1. Map and SE(2) landmark calibration

1. Record the site, robot serial, firmware, ROS distribution, Nav2 configuration revision, and the surveyed map revision. Use the Railway03 graph as the reference for directed edges, dock IDs, obstacles, and corridor resources. Inspect the actual travel paths, stopping areas, pedestrian boundaries, and loaded turning clearances onsite. [Railway03 navigation graph](../scenes/benchmarks/v1/railway03/ros2_vda5050_nav_graph.json)
2. Fix a common coordinate convention. Record the units in metres, axes, yaw sign, and the relationships among the graph, Nav2 `map`, `odom`, and `base_link`, and the surveyed facility frame. Keep `mapId` and ROS `frame_id` mappings under configuration control. Transform a pose before relabeling its frame.
3. Survey at least three well-separated, non-collinear landmarks, including landmarks near pickup and dropoff. Record each graph and facility `(x, y)` pair, then fit `CalibratedSE2Transform`. Record yaw, translation, and the maximum point residual. Accept calibration only when the maximum residual is **≤ 0.05 m**. Independently check a landmark excluded from the fit and repeat the survey if a landmark misses the limit.
4. Verify both dock headings and the stopped pose in the calibrated frame, with the approved empty and loaded configurations. The HIL bridge uses **≤ 0.15 m** position error and **≤ 0.15 rad** heading error for handoff. Apply any stricter site or fixture tolerance. Freeze the calibration while an order is active or held, a corridor is leased or occupied, or a dispatch remains unresolved.

## 2. Transport configuration

Choose one site-approved motion command path for each robot. Document which controller owns navigation and which interfaces provide authoritative feedback. Prevent the MQTT and ROS paths from concurrently commanding the same robot.

| Interface | Commissioning check |
| --- | --- |
| VDA 5050 v3.0.1 over MQTT *(primary; v2.0.0 legacy interop supported)* | Configure the broker endpoint, server CA, credentials, and per-robot ACL. Confirm `uagv/v3/{manufacturer}/{serialNumber}/{order\|state\|connection\|factsheet\|instantActions}` (or `uagv/v2/...` for legacy vehicles) under the agreed interface prefix. Reject any retained order or action publication (`retain=True` denied per CWE-294), enforce `actuation_enabled=False` until site commissioning sign-off, match topic identity to the payload header, and verify RFC 3339 timestamps, `zoneSet`, `releaseLossBehavior`, `RETRIABLE` action status, base/horizon continuity, and monotonic `orderUpdateId`. Check the vehicle's declared QoS, connection state, and factsheet against its vendor profile (`amr_sched/integration/vda5050_mqtt_adapter.py`). |
| OPC UA Safety PLC *(read-only interlock)* | Configure the site safety PLC endpoint with read-only credentials (`OpcUaReadOnlyAdapter`, `amr_sched/integration/opcua_adapter.py`; write methods are forbidden). Verify live polling of `estop_active`, `zone_interlock_ok`, and monotonic PLC heartbeat timestamps. Confirm fail-closed latch behavior: stale telemetry triggers `PLC_STALE_INTERLOCK`, active hardware E-stop triggers `PLC_ESTOP_ACTIVE`, and transport errors trigger `PLC_READ_FAULT` (status `PROTOCOL_VERIFIED_PENDING_SITE_PLC`). |
| MES/WMS REST Outbox *(idempotent WAL)* | Configure loopback-default `MesWmsRestOutbox` (`amr_sched/integration/mes_wms_rest_outbox.py`) on a local SQLite volume (`journal_mode=WAL`, `synchronous=FULL`). Confirm non-loopback endpoints are denied unless explicitly permitted with TLS. SQLite WAL guarantees local outbox durability and at-least-once retry across local crashes; end-to-end duplicate-free remote delivery across the acceptance-to-acknowledgment crash window additionally requires receiver-side deduplication on `workorder_id`/`idempotency_key`. |
| ROS 2 Nav2 | Source the site's supported ROS distribution and set the deployed namespace, ROS domain, and DDS configuration. Verify `/navigate_through_poses` exposes `nav2_msgs/action/NavigateThroughPoses`, `/amcl_pose` provides `geometry_msgs/msg/PoseWithCovarianceStamped`, and only the approved velocity arbiter drives the robot. Check compatible QoS and the approved controller's `/cmd_vel` message type and timeout. |
| HIL TCP | Run the drill suite with an isolated SQLite journal. The loopback broker binds an OS-assigned port, and the worker and bridge exchange VDA and Nav2 JSON-Lines frames. The HIL pose stamps share a monotonic simulation clock at 5 Hz. For site messages, check ROS-clock stamp validity and use bridge-host monotonic arrival times for freshness. Keep UTC message timestamps for correlation. |

Install `paho-mqtt` in the MQTT observation environment and use a sourced ROS 2 environment with `rclpy`, `nav2_msgs`, and `geometry_msgs` for ROS inspection. Confirm passive subscriptions and action discovery before any supervised motion test. The repository validators enforce the HIL order/state profile and topic identity. For onsite acceptance, validate the vehicle's complete messages, optional fields, and factsheet against the agreed VDA schema and vendor profile. An MQTT publish acknowledgment confirms broker delivery. The durable outbox requires evidence that the receiver accepted the same dispatch `message_id` or equivalent authoritative reconciliation.

## 3. Watchdog, E-stop, and corridor latches

Commission in a controlled area under the site's safety procedure, with the responsible safety lead, a spotter, an accessible E-stop, and the approved payload restraints. Record robot state, transport logs, stop observations, and retained leases for each check.

- [ ] With the vehicle stationary, exercise every physical E-stop, protective laser field, and read-only OPC UA PLC interlock (`PLC_ESTOP_ACTIVE` / `PLC_STALE_INTERLOCK`). Verify the safety chain, stopping state, and reset procedure at the vehicle. Confirm the approved controller requires deliberate restart after reset. A software watchdog is an additional control alongside the independent safety chain.
- [ ] Verify loaded braking distance and lateral rollover (ZMP) envelopes against `CHeavyDynamicsParamsV2` (`crates/adaptive_traffic_core/src/phys_shield.rs`) on dry concrete ($\mu \ge 0.50$) and oil-contaminated workshop floors ($\mu = 0.15$). The `2.7 t` (`1,800 kg` chassis + `900 kg` payload) example at `1.0 m/s` with `0.55 s` brake-actuation lag on oily flooring, including the required dynamic stopping margin (`≥ 1.06 m` total / `1.0599 m`, `0.89 m` pure friction), is the wheelset/sub-assembly heavy-dynamics V2 test envelope, not a full-bogie rating. DZ2/DZ5-class freight-car bogies (`5.2–5.4 t`) are assigned in `RAILWAY_CHASSIS_PROFILES` to `bogie_heavy` (`12,000 kg` chassis / `10,000 kg` rated payload); `wheelset_heavy` carries `2,700 kg` chassis / `6,000 kg` rated payload. Verify actual onsite vehicle payload, CG envelope, fixture interface, and braking under **ISO 3691-4:2023** site hazard assessment and commissioning sign-off.
- [ ] Verify stopped/aligned evidence at pickup, hold the pickup handoff, and confirm the loaded horizon stays unreleased until the handoff commits. Verify that update `1` releases the previously planned horizon and that custody changes to the robot before departure.
- [ ] Interrupt loaded-leg telemetry. Verify the independent drive watchdog inhibits motion within the site-approved time, the bridge latches `COMMS_TIMEOUT`, corridor reservations and robot custody persist, and arrival fails with stale evidence. Restore the link and verify the hold persists until the site's authorized reconciliation procedure runs.
- [ ] Exercise out-of-tolerance localization in an isolated test configuration. Check `EXECUTION_DRIFT`, reject dropoff, and retain the active corridor leases and custody. Check occupied-resource conflict handling with the site's approved test setup.
- [ ] Confirm dock position, dock heading, and the receiver's stopped indication before releasing material. At delivery, confirm the exit corridor stays latched while the vehicle projects onto it and clears only after a fresh pose proves exit. Check that held or stale evidence prevents contradictory dispatches and recalibration.

## 4. SQLite WAL recovery and MES/WMS receipts

1. Create a journal on a local durable volume with appropriate permissions and free space. Verify `journal_mode=WAL` and `synchronous=FULL` on application connections. Use an SQLite-consistent backup and preserve the journal and any WAL sidecar through a restart. Record the workorder, robot, order, dispatch IDs, and both receipt IDs in the drill evidence.
2. Create the MES workorder, collect pickup alignment evidence, and verify the WMS `IN_TRANSIT` receipt creates one inventory `PICK`. For a recovery drill during the loaded leg, stop additional dispatches and reopen the bridge against the same database. Use fresh poses for every known robot and the receiver's authoritative active dispatch ID for each robot. Verify projected corridor occupancy, leases, residual occupancy locks, and custody reconcile before admitting any traffic. Resolve a missing dispatch identity or conflicting occupancy while the affected traffic remains held.
3. Exercise interrupted commits and ambiguous sends in the staging system. Check the durable sequence `PENDING_SEND` → `SENT` → `ACKED` → `ARRIVED_COMMITTED`. Replay an uncertain send only with receiver deduplication of the same ID and payload or after authoritative reconciliation. Simulate interruption after the pickup receipt and after the delivery receipt as separate cases.
4. At dropoff, verify `DELIVERY_RECEIPT` and WMS `RECEIVED` create one `PUTAWAY`, exactly one component reaches bay custody, and the inventory conservation audit passes. Replay the same receipt IDs after restarting. Compare the receipts, inventory movements, and custody before and after replay. Confirm the receiver's occupied dock corridor latch persists across a second restart until exit is observed.

Run these repository drills before collecting onsite evidence. PowerShell example

```powershell
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:MKL_NUM_THREADS='1'
$env:PYTHONUTF8='1'
foreach ($drill in 'nominal', 'comms_timeout', 'pose_drift', 'bridge_crash_restart') {
    python -B tools/run_hil_closed_loop_demo.py --subprocess-worker --drill $drill --json-out (Join-Path ([System.IO.Path]::GetTempPath()) "hil-$drill.json")
    if ($LASTEXITCODE -ne 0) { throw "HIL drill failed ($drill)" }
}
```

The `bridge_crash_restart` CLI drill records `recovery_scope` as `in_process_bridge_reopen_and_wal_reconciliation`. The bridge object is destroyed and reopened from the SQLite WAL journal within the same process. The TCP broker and kinematic worker stay alive throughout reconciliation, including when the kinematic worker runs as a subprocess.

## 5. Site acceptance and sign-off

Keep `HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT` until the site checklist is signed. Attach the surveyed map and residuals, measured dock errors, transport and watchdog evidence, physical E-stop and protective-field results, occupancy reconciliation logs, and MES/WMS inventory and receipt replays. Record any deviations, corrective action, and retest results against the approved site limits.

| Approval | Name and signature | Date and evidence reference |
| --- | --- | --- |
| Robot and Nav2 integration lead | | |
| Site safety lead | | |
| MES/WMS owner | | |
| Operations owner | | |

This SOP records site qualification. A separate, approved deployment change is required for any physical command path and validation-tier change.

## SCOUT Mini Physical A→B Commissioning Workflow

The kit prepares evidence for a supervised site trial. **Neither mode commands a physical robot.** Both report `actuation_enabled=False` and `HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT`. The safety sign-off flag is not an arming switch: this package has no authorized live command adapter and refuses the flag even if site configuration exists. A separate deployment on the approved site controller is required.

### 1. Rehearse over loopback TCP

```powershell
python -B tools/scout_mini_ab_commissioning.py --mode twin_loopback
python -B tools/scout_mini_ab_commissioning.py --mode twin_loopback --drill pose_drift
python -B tools/scout_mini_ab_commissioning.py --mode twin_loopback --drill comms_timeout
```

The fixed Railway03 twin starts at the pad entry, pauses at A (`dock_mainline`), then sends the matched VDA 5050 order update and Nav2 goal for B (`dock_bogie_sub_line`). The audit records the two feedback streams, dock checks, and simulated delivery receipt. In a fault drill, `passed=true` means the expected hold latched and a false arrival was rejected; `arrival_verified` remains false. This does not test the SCOUT drive, its independent watchdog, or an onsite network. Use `--json-out <file>` to keep the audit.

### 2. Validate the site calibration and selected waypoints offline

Survey at least three non-collinear landmark pairs in the graph and controller frames, and survey an independent check landmark. Record the map revision and the units and yaw convention. Select A and B by site node ID and record their surveyed map poses, including the stopped heading at B. Before motion, verify that the approved route stays within the surveyed, cleared travel area; the manifest does not inspect the physical corridor.

Pass the site file with `python -B tools/scout_mini_ab_commissioning.py --mode dry_run_manifest --manifest <file>`. Example manifest for a ROS 2 command path (illustrative coordinates only):

```json
{
  "command_interface": "ros2",
  "calibration": {
    "map_frame": "site_graph", "world_frame": "map",
    "landmarks": [
      {"map_xy_m": [0, 0], "world_xy_m": [10, 20]},
      {"map_xy_m": [4, 0], "world_xy_m": [14, 20]},
      {"map_xy_m": [0, 4], "world_xy_m": [10, 24]}
    ],
    "check_landmark": {"map_xy_m": [4, 4], "world_xy_m": [14, 24]}
  },
  "waypoints": {
    "A": {"node_id": "start_bay", "map_xy_m": [1, 1], "map_yaw_rad": 0},
    "B": {"node_id": "arrival_bay", "map_xy_m": [3, 1], "map_yaw_rad": 0}
  },
  "ros2": {"namespace": "/scout_mini", "domain_id": 21, "frame_id": "map"}
}
```

For VDA 5050, select `"command_interface": "mqtt"` and supply an `mqtt` object with `host`, `port`, `tls: true`, `ca_file` (absolute or relative to the manifest), `map_id`, `manufacturer`, `serial_number`, `username_env`, and `password_env`. Do not put passwords in the file. If both interfaces are configured, identify exactly one command owner. The kit checks local configuration and reports the fitted transform and transformed waypoint poses; it does not probe broker reachability, try credentials, or publish. Require a fit and independent landmark residual of at most **0.05 m** before the site trial.

### 3. Run and verify the supervised site trial

- [ ] With the safety lead and spotter, clear the corridor, verify loaded stopping and turning clearance, test the physical E-stop and protective fields, and confirm the independent drive watchdog. Record sign-off before enabling any motion in the approved controller.
- [ ] Passively verify the live endpoint and robot identity. For Nav2, confirm the namespaced `NavigateThroughPoses` action, TF and fresh localization in the calibrated frame. For VDA 5050, require authenticated TLS, the per-robot topic ACL, an online vehicle, and the matching factsheet. If the endpoint is unreachable, authentication fails, or localization is stale, **do not dispatch**.
- [ ] Start stopped at A. Through the approved controller, send the surveyed goal or released VDA base to B using only the agreed command path. Record the action goal UUID or order ID and update ID, the controller acceptance, and the corresponding feedback. A broker acknowledgment alone is not vehicle acceptance.
- [ ] At B, match the live terminal action result or VDA `lastNodeId` and sequence to the original dispatch. Require a fresh, stopped pose within both the site position and heading limits (no looser than **0.15 m** and **0.15 rad** for this workflow). Record the measured error and a single arrival receipt. Mismatched, stale, or moving feedback cannot authorize arrival.
- [ ] In an isolated test, exercise drift and telemetry loss. Confirm the approved site controller safe-stops, prevents arrival and redispatch, and retains occupancy until reconciliation. Verify no automatic restart after restoring the connection. Save controller, robot, and spotter evidence separately from the twin audit.
