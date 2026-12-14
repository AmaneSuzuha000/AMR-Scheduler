#!/usr/bin/env python3
"""Run the Railway03 TCP HIL twin and optionally save its JSON audit.

Readiness gate: the overall ``passed`` flag is ``all`` drills passed *and* no drill
reported ``actuation_enabled``. Detecting a violation uses ``any`` on purpose, but the
gate itself is never satisfied by a single passing drill -- multi-drill runs must all
pass before the tool exits 0.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from amr_sched.unified_runtime.hil_transport import (  # noqa: E402
    DRILLS,
    KinematicRobotWorker,
    run_closed_loop_hil_twin_demo,
)

# Audit traces never default into the repository tree; they land in the OS temp dir
# unless an explicit --json-out / --out path is given.
DEFAULT_AUDIT_PATH = Path(tempfile.gettempdir()) / 'amr_hil_closed_loop_audit.json'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--drill', choices=(*DRILLS, 'all'), default='nominal')
    workers = parser.add_mutually_exclusive_group()
    workers.add_argument('--worker-mode', choices=('thread', 'subprocess'), default='thread')
    workers.add_argument('--subprocess-worker', dest='worker_mode', action='store_const', const='subprocess',
                         help='Run the twin in a separate OS process.')
    parser.add_argument('--json-out', '--out', dest='json_out', type=Path,
                        help='Write the audit trace to this path (default: OS temp dir, never the repo tree).')
    parser.add_argument('--worker-port', type=int, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.worker_port is not None:
        if (args.worker_mode != 'thread' or args.json_out is not None or args.drill == 'all'
                or not 0 < args.worker_port < 65536):
            parser.error('invalid internal worker arguments')
        KinematicRobotWorker(('127.0.0.1', args.worker_port), drill=args.drill).run()
        return 0
    mode = args.worker_mode
    results = []
    for drill in DRILLS if args.drill == 'all' else (args.drill,):
        result = run_closed_loop_hil_twin_demo(drill=drill, subprocess_worker=mode == 'subprocess')
        result.update(worker_mode=mode, status='PASS' if result['passed'] else 'FAIL')
        results.append(result)
        _print_result(result)
    # A violation is detected with any(); readiness requires every drill to pass and
    # no drill to have enabled actuation.
    actuation_enabled = any(result['actuation_enabled'] for result in results)
    passed = all(result['passed'] for result in results) and not actuation_enabled
    out_path = DEFAULT_AUDIT_PATH if args.json_out is None else args.json_out
    if args.drill != 'all':
        payload = {**results[0], 'actuation_enabled': actuation_enabled, 'passed': passed}
    else:
        payload = dict(
            validation_tier=results[0]['validation_tier'], transport=results[0]['transport'], worker_mode=mode,
            actuation_enabled=actuation_enabled, passed=passed, drills=results,
        )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    print(f'audit written to {out_path} | actuation_enabled={actuation_enabled} | passed={passed}')
    return 0 if passed else 1


def _print_result(result):
    wms = ', '.join(row['wms_status'] for row in result['wms_transactions']) or 'none'
    print(f'{result["status"]} {result["drill"]} | {result["transport"]} '
          f'{result["worker_mode"]} worker PID {result["worker_pid"]} | bridge PID {result["bridge_pid"]}')
    print(f'{result["pose_samples"]} pose samples at {result["telemetry_hz"]:g} Hz simulated '
          f'| SE(2) residual {result["se2_residual_m"]:.4f} m | WMS {wms} '
          f'| hold {result["hold_reason"] or "none"}')
    print(f'{result["validation_tier"]} | actuation_enabled={result["actuation_enabled"]}')


if __name__ == '__main__':
    raise SystemExit(main())
