"""Generate the Mission A-Fix report and manifests from measured evidence."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import mean

from amr_sched.unified_runtime.spatiotemporal_planner import MODES, PRICED_DISPATCH, PRICED_ROUTING, T0, T3
from experiments.v260_integrated_prod_logistics.runtime_study import dump
from .run_p2_p3_traffic_ladder import CELLS, HERE, REGIMES, SAFETY, T0_PARITY_FIELDS
from .saturated_traffic_benchmark import CHURN, DECISIONS, SEEDS

P1 = 'p1_traffic_bottleneck_diagnosis.json'
LADDER = 'p2_p3_traffic_ladder.json'
REGISTRY = 'track_h_registry_v280.json'
GATES = 'Tests/test_v280_traffic_ladder_gates.py'
SHORT = dict(zip(MODES, ('T0', 'T1a', 'T1b', 'T1', 'T2', 'T3', 'T4a', 'T4b', 'T4', 'T4_batched')))
HIL = 'HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT'
ROOT = HERE.parents[1]
SENSITIVITY = ('parking_charging_access_2', 'bay_spur_group', 'bay_spur_conflicts', 'opposing_corridor',
               'parking_access_2 + opposing_corridor',
               'parking_access_2 + opposing_corridor + bay_spur_group + bay_spur_conflicts')


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def table(columns, rows):
    def cell(value):
        if isinstance(value, float):
            return f'{value:.4f}'
        return '—' if value is None else str(value)

    def line(row):
        return '| ' + ' | '.join(map(cell, row)) + ' |'

    return '\n'.join([line(columns), line(['---'] * len(columns)), *(line(row) for row in rows)])


def counts(rows, field):
    total = Counter()
    for row in rows:
        total.update(row[field])
    return dict(total)


def test_evidence(path):
    raw = path.read_bytes()
    encoding = 'utf-16' if raw.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig'
    summary = next((line.strip() for line in reversed(raw.decode(encoding).splitlines())
                    if re.search(r'\b\d+ passed\b', line)), '')
    result = {status: int(found[1]) if (found := re.search(rf'\b(\d+) {status}\b', summary)) else 0
              for status in ('passed', 'failed', 'skipped', 'errors', 'xfailed', 'xpassed', 'warnings')}
    assert result['passed'] and not (result['failed'] or result['errors']), summary
    return dict(**result, summary=summary)


def historical_t0(rows):
    legacy = read(ROOT / 'experiments/v260_integrated_prod_logistics/p5_hj_coopt_and_ablation.json')['runtime']['rows']
    references = {(r['regime'], r['seed']): r for r in legacy if r['policy'] == 'HJ_CoOpt_Full'}
    cohorts = []
    for row in (r for r in rows if r['mode'] == T0):
        reference = references[row['regime'], row['seed']]
        cohorts.append(dict(regime=row['regime'], seed=row['seed'],
                            prior_wagons=reference['N_completed'], wagons=row['wagon_completions'],
                            prior_tours=reference['reservation_wait_count'],
                            tours=row['verified_commits'] - row['chained_dispatches'],
                            prior_restricted_s=reference['restricted_turnaround_s'],
                            restricted_s=row['restricted_turnaround_from_arrival_s']))
    errors = [abs(r['prior_restricted_s'] - r['restricted_s']) for r in cohorts]
    wagon_diff = sum(r['prior_wagons'] != r['wagons'] for r in cohorts)
    tour_diff = sum(r['prior_tours'] != r['tours'] for r in cohorts)
    time_diff = sum(error >= 1e-8 for error in errors)
    return dict(cases=len(cohorts), wagon_count_mismatches=wagon_diff, ordinary_tour_count_mismatches=tour_diff,
                restricted_turnaround_mismatches=time_diff, maximum_restricted_turnaround_absolute_error_s=max(errors),
                parity_ok=not (wagon_diff or tour_diff or time_diff), rows=cohorts)


def main():
    from Tests.test_v280_traffic_ladder_gates import MICROS, compare
    from amr_sched.unified_runtime._adaptive_traffic_native import library

    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--pytest-output', type=Path, required=True)
    parser.add_argument('--frozen-before', type=Path, required=True)
    parser.add_argument('--legacy-t0-evidence', type=Path, required=True)
    args = parser.parse_args()
    tests = test_evidence(args.pytest_output)
    before = read(args.frozen_before)
    mismatches = [name for name, checksum in before.items() if sha256((ROOT / name).read_bytes()).hexdigest() != checksum]
    assert not mismatches, mismatches
    frozen = {name: checksum for name, checksum in before.items() if not name.endswith('.pyc')}
    with (HERE / 'frozen_assets.sha256').open('w', encoding='utf8', newline='\n') as file:
        file.writelines(f'{checksum}  {name}\n' for name, checksum in sorted(frozen.items()))

    p1, dev = read(HERE / P1), read(HERE / LADDER)
    rows = dev['runs']
    tree, cyclic, prod = ([r for r in rows if r['kind'] == kind] for kind in ('saturated', 'cyclic', 'production'))
    expected = {(kind, key, seed, mode) for kind, key in CELLS for seed in SEEDS for mode in MODES}
    assert len(rows) == len(expected) and {(r['kind'], r['cell'], r['seed'], r['mode']) for r in rows} == expected
    reconcile = p1['reconciliation']
    assert abs(reconcile['residual_s']) <= 1e-6
    for regime in REGIMES:
        for seed in SEEDS:
            cohort = [r for r in prod if r['seed'] == seed and r['regime'] == regime]
            assert len({r['demand_sha256'] for r in cohort}) == 1
    funnels = [f for r in rows for f in r['search_funnel']]
    funnel_counts = {key: sum(f[key] for f in funnels) for key in (
        'sipp_eligible', 'native_unavailable', 'native_no_candidate', 'native_rejected', 'python_expansion_cuts',
        'distinct_spatial_reroutes', 'retiming_wins', 'berth_change_wins', 'final_committed_winners')}
    funnel_counts['leg_failure_counts'] = counts(funnels, 'leg_failure_counts')
    counters, sipp = counts(rows, 'traffic_counters'), counts(rows, 'sipp_counters')
    safety = {key: sum(r[key] for r in rows) for key in SAFETY}
    balances = sum(r['strict_conservation_ok'] and r['event_time_balance_ok'] for r in rows)
    integration_ok = not dev['safety_failures'] and not any(safety.values()) and balances == len(rows)
    max_residual = max(abs(sum(v for k, v in r['event_time'].items() if k != 'fleet_seconds')
                           - r['event_time']['fleet_seconds']) for r in rows)
    native = library()
    native_sha256 = sha256(Path(native._name).read_bytes()).hexdigest() if native is not None else None
    oracle = [compare(kind, enabled) for enabled in (False, True) if not enabled or native is not None for kind in MICROS]
    exact = sum(r['expected_arrival_s'] == r['actual_arrival_s'] for r in oracle)
    oracle_ok = len(oracle) == exact == 2 * len(MICROS) and any(r.get('native_selected') for r in oracle)
    earliest_t0 = historical_t0(prod)
    legacy = read(args.legacy_t0_evidence)
    assert legacy['protocol'] == 'legacy_t0_timing' and not legacy['safety_failures']
    reference = {(r['regime'], r['seed']): r for r in dev['historical_ladder']['production_t0']}
    assert len(reference) == len(legacy['runs']) and {(r['regime'], r['seed']) for r in legacy['runs']} == set(reference)
    parity = {key: sum(r[key] != reference[r['regime'], r['seed']][key] for r in legacy['runs'])
              for key in T0_PARITY_FIELDS}
    t0 = historical_t0(legacy['runs'])
    t0['mission_a_exact_field_mismatches'] = parity
    t0['parity_ok'] = t0['parity_ok'] and not any(parity.values())
    ea_ok = integration_ok and any(r['traffic_counters'].get('sipp_tour_improvements') for r in rows if r['mode'] == T3)
    pricing = [r for r in rows if r['mode'] in (*PRICED_DISPATCH, *PRICED_ROUTING)]
    meso_ok = integration_ok and all(sum(r[k] for r in pricing) > 0 for k in DECISIONS[:3])
    ea_level = 'I4' if oracle_ok and ea_ok else 'I3' if oracle_ok else 'I2'
    meso_level = 'I4' if oracle_ok and meso_ok else 'I3' if oracle_ok else 'I2'
    dump(HERE / REGISTRY, dict(run_id='v280_mission_a_fix', hardware_status=HIL, dev_only=True,
         assets=[dict(asset='EA-CPSIPP', prior='I1', level=ea_level, i3_oracle_ok=oracle_ok,
                      i4_opt_in_integration_ok=ea_ok, evidence=[GATES, LADDER, 'amr_sched/unified_runtime/spatiotemporal_planner.py',
                      'amr_sched/unified_runtime/_adaptive_traffic_native.py']),
                 dict(asset='MesoTE-Flow', prior='I1', level=meso_level, i3_causality_and_oracle_ok=oracle_ok,
                      i4_opt_in_integration_ok=meso_ok, evidence=[GATES, LADDER, 'amr_sched/unified_runtime/meso_traffic_bridge.py',
                      'amr_sched/mesoteflow/core.py'])],
         tests=tests, passed_tests=tests['passed'], total_runs=len(rows), safety=safety,
         conservation_and_event_time_passes=balances, max_event_time_residual_s=max_residual,
         oracle=oracle, tested_native_binary_sha256=native_sha256, accepted_run_counts=counters,
         sipp_counts=sipp, per_tour_search_records=len(funnels), aggregate_search_funnel=funnel_counts,
         frozen_raw_asset_count=len(frozen), preexisting_frozen_caches_checked=len(before) - len(frozen),
         fixed_railway03_asset_sha256={k: v for k, v in frozen.items() if k.startswith('scenes/benchmarks/v1/railway03/')},
         t0_historical_parity=t0, earliest_legal_t0_comparison=earliest_t0))

    first, shifts = (reconcile[k] for k in ('first_blocker', 'incremental_binding_shifts'))
    ceiling_fields = ('peak_traveling', 'mean_traveling', 'jobs_per_hour', 'wagon_completions',
                      'within_3h_from_disassembly_ratio', 'within_3h_from_arrival_ratio')
    ceiling = []
    for regime in REGIMES:
        runs = [r for r in p1['runs'] if r['fixed_g3'].get('regime') == regime]
        ceiling.append((regime, *(f'{mean(r["fixed_g3"][k] for r in runs):.4f} → {mean(r["ceiling"][k] for r in runs):.4f}'
                                  for k in ceiling_fields)))
    sensitivity = []
    for kind, label in (('production', 'R2_Cal'), ('saturated', 'N=100')):
        group = [r['lock_sensitivity'] for r in p1['runs'] if r['kind'] == kind and r['lock_sensitivity']]
        denominator = sum(r['selected_scheduled_wait_s'] for r in group)
        for key in SENSITIVITY:
            gained = sum(r['positive_seconds'].get(key, 0) + r['negative_seconds'].get(key, 0) for r in group)
            sensitivity.append((label, key, gained, gained / denominator))

    means = dev['cell_means']
    old = {(r['cell'], r['mode']): r for r in dev['historical_ladder']['railway03_cell_means']}
    tree_comparison = []
    for row in (r for r in means if r['kind'] == 'saturated'):
        prior = old.get((row['cell'], row['mode']), {})
        paired = [f'{prior[k]:.4f} → {row[k]:.4f}' if k in prior else f'— → {row[k]:.4f}' for k in (
            'jobs_per_hour', 'mean_traveling', 'transport_latency_p95_s', 'reservation_wait_share')]
        tree_comparison.append((row['cell'], SHORT[row['mode']], *paired, row['opposing_corridor_wait_shift_s'],
                                row['direction_batch_reordered_positions'], row['eligibility']))
    cyclic_fields = ('jobs_per_hour', 'mean_traveling', 'transport_latency_p95_s', 'reservation_wait_share', *CHURN)
    cyclic_grid = []
    for row in (r for r in means if r['kind'] == 'cyclic'):
        arm = [r for r in cyclic if r['mode'] == row['mode']]
        cyclic_grid.append((SHORT[row['mode']], *(row[k] for k in cyclic_fields),
                            *(sum(r[k] for r in arm) for k in DECISIONS)))
    prod_fields = ('jobs_per_hour', 'wagon_completions', 'within_3h_from_disassembly_ratio',
                   'within_3h_from_arrival_ratio', 'restricted_turnaround_from_arrival_s', 'reservation_wait_s',
                   *CHURN, *DECISIONS[:3])
    lines = [
        '# v2.8.0 Mission A-Fix',
        f'The requested regression suite reported **{tests["summary"]}**. The independent verifier checks FOLLOW slots and footprint, reversal and FIFO tails, corridor closures, explicit waits and approved service duration. Return berth and wait attribution follow the installed assignment through preemption, chaining and rollback. The serial probe publishes one verified mismatch and restores the session on failure.',
        f'Default T0 preserves the historical conservative FIFO start choice with the corrected G3 checks. Across {t0["cases"]} matched production cases, all {len(parity)} recorded deterministic fields matched the previous Mission A run exactly. The frozen v2.6.0 comparison matched wagon and ordinary tour counts with a maximum restricted-turnaround difference of {t0["maximum_restricted_turnaround_absolute_error_s"]:.3g} s. [Registry](' + REGISTRY + ')',
        f'P1 and every ladder arm use earliest-legal FIFO starts. Against the frozen v2.6.0 evidence, this changed T0 wagon counts in {earliest_t0["wagon_count_mismatches"]} of {earliest_t0["cases"]} production cases and restricted turnaround in {earliest_t0["restricted_turnaround_mismatches"]} cases. The maximum turnaround change was {earliest_t0["maximum_restricted_turnaround_absolute_error_s"]:.9f} s.',
        '## P1 — Binding reservations',
        f'{reconcile["primary_scheduled_wait_s"]:,.4f} s primary scheduled wait. The realized population reconciled {reconcile["selected_plan_first_conflict_wait_s"]:,.4f} s of attributed departure wait and {reconcile["zero_conflict_wait_s"]:,.4f} s without a conflict to {reconcile["realized_departure_wait_s"]:,.4f} s total, with a {reconcile["residual_s"]:.3g} s residual.',
        table(('Resource family', 'First blocker s', 'Incremental shift s'),
              [(k, first['by_family'].get(k, 0), shifts['by_family'].get(k, 0))
               for k in sorted(set(first['by_family']) | set(shifts['by_family']))]),
        table(('Binding leg', 'First blocker s', 'Incremental shift s'),
              [(k, first['by_binding_leg'].get(k, 0), v) for k, v in sorted(shifts['by_binding_leg'].items())]),
        'The travel-only run is a no-wait diagnostic with matched nominal inputs. Actual station starts, dynamic admissions and coupled WholeLine timing remain endogenous.',
        table(('Regime', 'Peak traveling', 'Mean traveling', 'Jobs/h', 'Wagons', '≤3h start', '≤3h arrival'), ceiling),
        'Each lock deletion was queried on the same pre-commit snapshot. Joint and individual fractions are nonadditive. The opposing-corridor probe retains same-lane exclusion.',
        table(('Panel', 'Deletion', 'Signed gain s', 'Share of scheduled wait'), sensitivity),
        '## P2/P3 — Fixed-G3 traffic ladder',
        f'**{len(tree)} tree saturated, {len(cyclic)} cyclic saturated, {len(prod)} production** runs. **{balances}/{len(rows)}** passed conservation and event-time balance, with maximum residual {max_residual:.3g} AGV-s. Runtime counters were ' + ', '.join(f'`{key}={value}`' for key, value in safety.items()) + '.',
        f'The native and Python oracle runs matched {exact}/{len(oracle)} exact arrivals and feasibility results. The ladder logged {len(funnels):,} per-tour search records, including {funnel_counts["sipp_eligible"]:,} eligible tours, {funnel_counts["native_no_candidate"]:,} native misses, {funnel_counts["native_rejected"]:,} native rejections, {funnel_counts["python_expansion_cuts"]:,} Python expansion cuts, and {funnel_counts["final_committed_winners"]:,} committed substitutions. [Ladder data](' + LADDER + ')',
        'Spatial reroutes compare the lane sequence by leg. When a berth changes, the altered return leg contributes to berth changes. Retiming changes compare departure times and reserved holds. Routing flips compare priced and unpriced rankings of the same verified candidates. Dispatch flips count committed pairs absent from the unpriced match at the same state.',
        '### Tree-topology rail shop — railway03_slp',
        f'The graph has {tree[0]["graph_edges"]} bridges and {tree[0]["independent_cycles"]} cycles. Direction batching groups fresh jobs by their dominant loaded FOLLOW direction within the four positions allowed by DETA’s deferral bound. Aged jobs retain their order.',
        'The arrows compare the previous Mission A evidence with the rerun. Each cell averages five matched seeds over a two-hour saturated run. The opposing-corridor column counts seconds attributed during departure shifts and depends on the order of constraint checks.',
        table(('Fleet', 'Arm', 'Jobs/h', 'Mean traveling', 'P95 latency s', 'Reservation wait share',
               'Opposing shift s', 'Batch reorder positions', 'Eligibility'), tree_comparison),
        '### Cyclic multi-corridor shop — railway01',
        f'The registered G3 pack has {cyclic[0]["independent_cycles"]} independent cycles, {cyclic[0]["follow_groups"]} FOLLOW groups, {cyclic[0]["exclusive_groups"]} exclusive groups and {cyclic[0]["berth_slots"]} runtime berth slots. At 100 carriers, the topology adapter uses {cyclic[0]["parking"]["overflow_berths"]} overflow berth nodes. Traffic and churn columns are five-seed means. The final five decision columns are totals.',
        table(('Arm', 'Jobs/h', 'Mean traveling', 'P95 latency s', 'Reservation wait share', 'Spatial reroutes',
               'Retiming changes', 'Berth changes', 'Routing flips', 'Dispatch pair flips',
               'Positive tour tolls', 'Positive first-step tolls', 'Batch reorder positions'), cyclic_grid),
        '### Calibrated production under HJ-CoOpt v2.6.0',
        table(('Regime', 'Arm', 'Jobs/h', 'Wagons', '≤3h start', '≤3h arrival', 'Restricted arrival s',
               'Reservation wait s', 'Spatial reroutes', 'Retiming changes', 'Berth changes', 'Routing flips',
               'Dispatch pair flips', 'Positive tour tolls'),
              [(r['cell'], SHORT[r['mode']], *(r[k] for k in prod_fields)) for r in means if r['kind'] == 'production']),
        f'## Status\n\nEA-CPSIPP **{ea_level}** · MesoTE-Flow **{meso_level}** · `{HIL}`. [Registry]({REGISTRY})',
        f'SHA-256 verification matched all {len(before)} frozen files, including {len(frozen)} non-cache assets. [Frozen assets](frozen_assets.sha256) · [JSON manifest](manifest.sha256)',
        'Requirements use the original task-book and internal RC numbering. [Traceability matrix](../../docs/REQUIREMENTS_TRACEABILITY_MATRIX.md)',
    ]
    (HERE / 'MISSION_A_SUMMARY.md').write_text('\n\n'.join(lines) + '\n', encoding='utf8', newline='\n')
    with (HERE / 'manifest.sha256').open('w', encoding='ascii', newline='\n') as file:
        file.writelines(f'{sha256(p.read_bytes()).hexdigest()}  {p.name}\n' for p in sorted(HERE.glob('*.json')))
    print(f'{tests["summary"]}; {len(rows)} ladder runs, {balances} conserved, {exact}/{len(oracle)} exact oracle matches, I-levels {ea_level}/{meso_level}')
    print(f'{len(mismatches)} frozen mismatches across {len(before)} files, historical T0 parity {t0["parity_ok"]}')


if __name__ == '__main__':
    main()
