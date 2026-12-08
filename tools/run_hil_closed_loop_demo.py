#!/usr/bin/env python3
"""Run the Railway03 TCP HIL twin and optionally save its JSON audit."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from amr_sched.unified_runtime.hil_transport import (  # noqa: E402
    DRILLS, KinematicRobotWorker, run_closed_loop_hil_twin_demo,
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--drill', choices=(*DRILLS, 'all'), default='nominal')
    workers = parser.add_mutually_exclusive_group()
    workers.add_argument('--worker-mode', choices=('thread', 'subprocess'), default='thread')
    workers.add_argument('--subprocess-worker', dest='worker_mode', action='store_const', const='subprocess',
                         help='Run the twin in a separate OS process.')
    parser.add_argument('--json-out', type=Path, help='Write the audit trace to this path.')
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
    passed = all(result['passed'] for result in results)
    if args.json_out is not None:
        payload = results[0] if args.drill != 'all' else dict(
            validation_tier=results[0]['validation_tier'], transport=results[0]['transport'], worker_mode=mode,
            actuation_enabled=any(result['actuation_enabled'] for result in results), passed=passed, drills=results,
        )
        args.json_out.write_text(json.dumps(payload, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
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
