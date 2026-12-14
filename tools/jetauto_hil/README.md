# ROS 2 TCP Hardware-in-the-Loop (HIL) Bridge

Generic ROS 2 TCP Hardware-in-the-Loop (HIL) bridge connecting **AMR-Scheduler**'s native Rust CBF safety shield (`adaptive_traffic_core`), `AdaptiveServoDock`, and `PhysicalRobotBridge` (`DurableWalJournal`) to a ROS 2 mobile robot endpoint (`/scan`, `/odom`, `/controller/cmd_vel`).

## Safety Invariants (Non-Negotiable)

- **Fail-closed actuation**: `amr_hil_daemon.py` defaults to `allow_actuation=False` and requires BOTH `--allow-actuation` at process start AND `actuation_enabled=True` per velocity packet plus constant-time token verification (`hmac.compare_digest`).
- **Hard kinematic clamps**: `|vx| <= 0.08 m/s`, `|vy| <= 0.06 m/s`, `|wz| <= 0.35 rad/s` on `/controller/cmd_vel`.
- **Onboard dead-man watchdog**: `250 ms` timeout automatically publishes `5x` zero `Twist` on disconnect, stale `/odom` (`> 0.5 s`), low battery (`< 10.5 V`), or close obstacle (`< 0.25 m`).
- **Single-owner hardware boundary**: does not bypass vendor motor controllers or start duplicate ROS 2 bringup processes.

## Usage

```bash
# Stage 1 (zero wheel motion dry-run)
python -B tools/jetauto_hil/run_jetauto_amr_hil.py \
  --host <ROBOT_IP> --port 9350 --token <SESSION_TOKEN> \
  --mode dry-run --samples 15 --out-json out/stage1.json

# Stage 2 (closed-loop A -> B -> A, requires explicit --allow-actuation on daemon)
python -B tools/jetauto_hil/run_jetauto_amr_hil.py \
  --host <ROBOT_IP> --port 9350 --token <SESSION_TOKEN> \
  --mode closed-loop --allow-actuation --out-json out/stage2.json
```

All motion tests require an independent hardware E-stop, safety spotter, and site-specific validation.
