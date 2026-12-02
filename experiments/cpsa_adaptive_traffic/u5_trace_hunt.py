"""Focused original-code U5 outlier trace hunter & deterministic closure replay."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.cpsa_adaptive_traffic import ADAPTIVE_OUT_DIR


def _run_phs(phs: int) -> dict:
    code = (
        "import json; "
        "from experiments.care_unified_cpsa.unseen_statistical_confirmation import _UncUnifiedPartialCone, build_step6_scenario; "
        "from experiments.carl_decision_value.uncertainty_suite import UncertaintySpec; "
        "sp = UncertaintySpec('U5_Coupled', 'U5', heterogeneous=True, info_delay_s=0.8, cmd_delay_s=0.4, service_mean_s=2.8, service_cv=0.6); "
        "mp, nr, nt, hz, ekw = build_step6_scenario('Unseen_AisleGrid_36x32'); "
        "sim = _UncUnifiedPartialCone(mp, 'S0_Rust_SIPP', 'pdg_adaptive', True, sp, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=6301, robust_safety=True, **ekw); "
        "res = sim.run_episode(sim.build_controller(), controller_name='HuntU5'); "
        "mc = min(sim._min_clear_samples) if sim._min_clear_samples else res.mean_min_clear_m; "
        "print(json.dumps({'zero_col': bool(res.zero_collisions), 'w': int(res.wall_collisions), 'p': int(res.peer_collisions), 'i': int(res.intruder_collisions), 'min_clear_m': round(float(mc), 5), 'comp_rate': round(res.completed_tasks / max(1, res.n_tasks), 4), 'srv_sample': [round(tk.service_s, 2) for tk in (list(sim.pending) + list(sim.ready))[:8]]}))"
    )
    env = dict(os.environ, PYTHONHASHSEED=str(phs))
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, check=True)
    d = json.loads(p.stdout.strip().splitlines()[-1])
    d["phs"] = phs
    return d


def _replay_with_hardened(phs: int) -> dict:
    code = (
        "import json; "
        "from experiments.care_unified_cpsa.unseen_statistical_confirmation import _UncUnifiedPartialCone, build_step6_scenario; "
        "from experiments.carl_decision_value.uncertainty_suite import UncertaintySpec; "
        "from experiments.cpsa_adaptive_traffic.reproducibility_and_safety import AdaptiveTrafficShieldProxy; "
        "from experiments.care_unified_cpsa.unified_safety import UnifiedSweptSafeShieldProxy; "
        "sp = UncertaintySpec('U5_Coupled', 'U5', heterogeneous=True, info_delay_s=0.8, cmd_delay_s=0.4, service_mean_s=2.8, service_cv=0.6); "
        "mp, nr, nt, hz, ekw = build_step6_scenario('Unseen_AisleGrid_36x32'); "
        "sim = _UncUnifiedPartialCone(mp, 'S0_Rust_SIPP', 'pdg_adaptive', True, sp, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=6301, robust_safety=True, **ekw); "
        "inner = sim.shield._inner if isinstance(sim.shield, UnifiedSweptSafeShieldProxy) else sim.shield; "
        "sim.shield = AdaptiveTrafficShieldProxy(inner, sim, info_delay_s=sp.info_delay_s); "
        "res = sim.run_episode(sim.build_controller(), controller_name='HardReplay'); "
        "mc = min(sim._min_clear_samples) if sim._min_clear_samples else res.mean_min_clear_m; "
        "print(json.dumps({'zero_col': bool(res.zero_collisions), 'w': int(res.wall_collisions), 'p': int(res.peer_collisions), 'i': int(res.intruder_collisions), 'min_clear_m': round(float(mc), 5), 'comp_rate': round(res.completed_tasks / max(1, res.n_tasks), 4)}))"
    )
    env = dict(os.environ, PYTHONHASHSEED=str(phs))
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, check=True)
    return json.loads(p.stdout.strip().splitlines()[-1])


def main() -> None:
    ADAPTIVE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    bad = []
    tight = []
    rows = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(_run_phs, phs) for phs in range(25, 115)]
        for f in as_completed(futs):
            r = f.result()
            rows.append(r)
            if not r["zero_col"]:
                bad.append(r)
                print(f"  [FOUND U5 COLLISION! PHS={r['phs']}] w={r['w']} p={r['p']} i={r['i']} minCl={r['min_clear_m']}", flush=True)
            elif r["min_clear_m"] < 0.025:
                tight.append(r)
                print(f"  [TIGHT U5 PHS={r['phs']}] minCl={r['min_clear_m']}", flush=True)

    rows.sort(key=lambda x: x["min_clear_m"])
    worst_cases = bad[:4] if bad else rows[:3]
    replays = []
    for wc in worst_cases:
        hr = _replay_with_hardened(wc["phs"])
        replays.append({"old": wc, "hardened_same_phs_exact_trace": hr})
        print(f"  [REPLAY PHS={wc['phs']}] old=({wc['w']}/{wc['p']}/{wc['i']}, {wc['min_clear_m']}m) -> hardened=({hr['w']}/{hr['p']}/{hr['i']}, {hr['min_clear_m']}m, ZeroCol={hr['zero_col']})", flush=True)

    out = {"n_swept": len(rows), "n_collisions_old_shield": len(bad), "worst_5": rows[:5], "exact_same_trace_replays": replays}
    (ADAPTIVE_OUT_DIR / "u5_hashseed_sweep.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
