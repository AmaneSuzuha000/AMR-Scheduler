# Onsite SCOUT, ROS 2 Nav2, and VDA 5050 commissioning

The current validation tier is `HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT`. The Railway03 twin runs over localhost TCP with `actuation_enabled=False`. The optional MQTT and ROS 2 adapters can observe live interfaces and serialize test messages. Their order and goal dispatch methods are disabled, and the ROS velocity gate returns zero without publishing. Use the robot vendor's approved commissioning controls for supervised motion. Site acceptance requires the signed evidence below.

## 1. Map and SE(2) landmark calibration

1. Record the site, robot serial, firmware, ROS distribution, Nav2 configuration revision, and the surveyed map revision. Use the Railway03 graph as the reference for directed edges, dock IDs, obstacles, and corridor resources. Inspect the actual travel paths, stopping areas, pedestrian boundaries, and loaded turning clearances onsite. [Railway03 navigation graph](../scenes/benchmarks/v1/railway03/ros2_vda5050_nav_graph.json)
2. Fix a common coordinate convention. Record the units in metres, axes, yaw sign, and the relationships among the graph, Nav2 `map`, `odom`, and `base_link`, and the surveyed facility frame. Keep `mapId` and ROS `frame_id` mappings under configuration control. Transform a pose before relabeling its frame.
3. Survey at least three well-separated, non-collinear landmarks, including landmarks near pickup and dropoff. Record each graph and facility `(x, y)` pair, then fit `CalibratedSE2Transform`. Record yaw, translation, and the maximum point residual. Accept calibration only when the maximum residual is **≤ 0.05 m**. Independently check a landmark excluded from the fit and repeat the survey if a landmark misses the limit.
4. Verify both dock headings and the stopped pose in the calibrated frame, with the approved empty and loaded configurations. The HIL bridge uses **≤ 0.15 m** position error and **≤ 0.15 rad** heading error for handoff. Apply any stricter site or fixture tolerance. Freeze the calibration while an order is active or held, a corridor is leased or occupied, or a dispatch remains unresolved.

## 2. Transport configuration

Choose one site-approved motion command path for each robot. Document which controller owns navigation and which interfaces provide authoritative feedback. Prevent the MQTT and ROS paths from concurrently commanding the same robot.

| Interface | Commissioning check |
| --- | --- |
| VDA 5050 v2.0.0 over MQTT | Configure the broker endpoint, server CA, credentials, and per-robot ACL. Confirm `uagv/v2/{manufacturer}/{serialNumber}/{order\|state\|connection\|factsheet}` under the agreed interface prefix. Match topic identity to the payload header and verify RFC 3339 timestamps, base/horizon continuity, and the order update sequence. Check the vehicle's declared QoS, connection state, and factsheet against its vendor profile. |
| ROS 2 Nav2 | Source the site's supported ROS distribution and set the deployed namespace, ROS domain, and DDS configuration. Verify `/navigate_through_poses` exposes `nav2_msgs/action/NavigateThroughPoses`, `/amcl_pose` provides `geometry_msgs/msg/PoseWithCovarianceStamped`, and only the approved velocity arbiter drives the SCOUT. Check compatible QoS and the approved controller's `/cmd_vel` message type and timeout. |
| HIL TCP | Run the drill suite with an isolated SQLite journal. The loopback broker binds an OS-assigned port, and the worker and bridge exchange VDA and Nav2 JSON-Lines frames. The HIL pose stamps share a monotonic simulation clock at 5 Hz. For site messages, check ROS-clock stamp validity and use bridge-host monotonic arrival times for freshness. Keep UTC message timestamps for correlation. |

Install `paho-mqtt` in the MQTT observation environment and use a sourced ROS 2 environment with `rclpy`, `nav2_msgs`, and `geometry_msgs` for ROS inspection. Confirm passive subscriptions and action discovery before any supervised motion test. The repository validators enforce the HIL order/state profile and topic identity. For onsite acceptance, validate the vehicle's complete messages, optional fields, and factsheet against the agreed VDA schema and vendor profile. An MQTT publish acknowledgment confirms broker delivery. The durable outbox requires evidence that the receiver accepted the same dispatch `message_id` or equivalent authoritative reconciliation.

## 3. Watchdog, E-stop, and corridor latches

Commission in a controlled area under the site's safety procedure, with the responsible safety lead, a spotter, an accessible E-stop, and the approved payload restraints. Record robot state, transport logs, stop observations, and retained leases for each check.

- [ ] With the vehicle stationary, exercise every physical E-stop and protective field. Verify the safety chain, stopping state, and reset procedure at the vehicle. Confirm the approved controller requires deliberate restart after reset. A software watchdog is an additional control alongside the independent safety chain.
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
