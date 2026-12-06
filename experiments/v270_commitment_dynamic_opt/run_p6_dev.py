"""Development-only ablation on 10021..10025 (no blind seed access)."""
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path
from statistics import mean

from experiments.v260_integrated_prod_logistics.regimes import CALIBRATED_REGIME_SPECS
from experiments.v260_integrated_prod_logistics.runtime_study import dump
from .runtime_study import AGV_MODES, safety_summary, worker

HERE = Path(__file__).parent
SEEDS = range(10021, 10026)
POLICIES = ('HJ_CoOpt_v260', 'V270_KitOnly', 'V270_PreventiveOnly', 'V270_Full')
ENDPOINTS = ('within_3h_from_disassembly_ratio', 'within_3h_from_arrival_ratio', 'completion_ratio',
             'restricted_turnaround_s', 'weighted_tardiness_s', 'peak_traveling_agvs', 'peak_busy_agvs',
             'effective_transport_ratio', 'recurrent_cross_domain_stalls')


def main():
    assert (HERE / 'p3_cvcr_shadow_parity.json').is_file(), 'Qualify the shadow engine first'
    with ProcessPoolExecutor(max_workers=16) as pool:
        rows = list(pool.map(worker, product(SEEDS, CALIBRATED_REGIME_SPECS, POLICIES)))
    summaries = {}
    for regime in CALIBRATED_REGIME_SPECS:
        out = summaries[regime.id] = {}
        for policy in POLICIES:
            group = [r for r in rows if r['regime'] == regime.id and r['policy'] == policy]
            out[policy] = {k: mean(r[k] for r in group) for k in ENDPOINTS}
            out[policy]['event_seconds_mean'] = {k: mean(r['event_time_accounting'][k] for r in group)
                                                  for k in (*AGV_MODES, 'ready_unassigned_queue_time_s')}
    base, full = POLICIES[0], POLICIES[-1]
    regressions = [dict(regime=rid, endpoint=key, change=rs[full][key]-rs[base][key])
        for rid, rs in summaries.items() for key, sign in ((*((k, 1) for k in ENDPOINTS[:3]),
                                                           *((k, -1) for k in ENDPOINTS[3:5])))
        if sign*(rs[full][key]-rs[base][key]) < -1e-10]
    safety = safety_summary(rows)
    result = dict(run_id='v270_mission_b', seeds=list(SEEDS), regimes=list(summaries), policies=POLICIES,
                  safety=safety, accounting_reconciled_runs=len(rows), summaries=summaries,
                  observed_dev_regressions=regressions, runs=rows)
    dump(HERE / 'p6_dev_ablation_and_event_accounting.json', result)
    print(f'P6: {safety["n_safe"]}/{len(rows)} safe; {len(regressions)} adverse raw regime means', flush=True)
    assert safety['n_safe'] == len(rows)


if __name__ == '__main__':
    main()
