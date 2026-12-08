"""WP4 algorithm custody and preregistered blind comparison inputs."""

from dataclasses import asdict
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
from platform import python_version

from amr_sched.unified_runtime.topology_policy_selector import (
    B4_FAIR, FALSIFICATION_TABLE, WP2_STAGE_2A_WINNER, selector_fingerprint,
)
from . import scoring_contract

ROOT = Path(__file__).resolve().parents[2]
MAX_OFFER_PAIRS_PER_OD = 4
MIN_OFFER_DEPTH = 2
NATIVE_SUFFIXES = frozenset({'.dll', '.so', '.dylib', '.pyd'})
NATIVE_OVERRIDES = ('AMR_RESERVATION_CORE_PATH', 'AMR_SPACETIME_PLANNER_PATH')
BLIND_SEEDS = tuple(range(12401, 12415))
SHOCK_SEEDS = BLIND_SEEDS[:2]
BLIND_SHOCKS = ('rush_order_insertion', 'corridor_blockage_vehicle_delay')
BLIND_ARMS = ('Always_B0', 'B4_v211', 'Ungated_A1_v1', 'Ungated_A1_v2', 'A0_B4_Fair', 'Frozen_Selector')


def blind_protocol_registration():
    return dict(seeds=BLIND_SEEDS, shock_seeds=SHOCK_SEEDS, shock_names=BLIND_SHOCKS,
                shock_builtins=('Workshop-E', 'railway03_slp'), shock_unseen='first scenario ID in sort order',
                primary_horizon_s=scoring_contract.PRIMARY_HORIZON_S, shock_horizon_s=scoring_contract.COMPATIBILITY_HORIZON_S,
                arms=BLIND_ARMS, shock_arms=('Always_B0', 'Frozen_Selector'), minimum_unseen_maps=3,
                unseen_od_input='Unique authored dock-to-dock od_pairs with optional positive integer weight',
                alpha=.05, test='exact two-sided Wilcoxon signed-rank with midranks and zero omission',
                primary_family='Steady 4 h Frozen_Selector vs Always_B0 for kit rate on each fleet map',
                global_family='All registered pairwise endpoints including primary and falsification contrasts')


def closed_loop_workload_specification():
    return dict(
        scope='Saturated fixed-layout transport with a paired initial offer queue',
        od_input='Declared weighted OD recipe and vehicle class permissions',
        endpoint_selection=dict(exclude_same_node=True, ordering=('squared_euclidean_distance', 'component_and_node_ids'),
                                maximum_pairs_per_od=MAX_OFFER_PAIRS_PER_OD),
        initial_queue=dict(pair_order='Sort component/source/target, then shuffle using Random(paired_seed)',
                           per_pair_depth=f'max({MIN_OFFER_DEPTH}, ceil(fleet_size / number_of_endpoint_pairs))',
                           release_s=0),
        replenishment=dict(trigger='successful guarded assignment', quantity=1,
                           next_offer='same component and endpoint pair', release_clock='assignment time',
                           workload_feedback='assignment timing changes subsequent offer times'),
        observation=dict(primary_horizon_s=scoring_contract.PRIMARY_HORIZON_S,
                         compatibility_horizon_s=scoring_contract.COMPATIBILITY_HORIZON_S,
                         inclusive_cut=True),
        pairing=('declared recipe', 'starting queue', 'fleet placement', 'seed', 'exogenous disturbance recipe'),
    )


def wp2_to_wp4_dispatch_decision():
    """Record the explicit promotion of the Stage 2A single-switch arm to WP4."""
    return dict(
        decision_id='v2120_wp2_stage_2a_to_wp4', disposition='PROMOTED_FOR_BLIND_EVALUATION',
        selected_stage='2A', stage_2a_winner=WP2_STAGE_2A_WINNER, wp4_arm_id=B4_FAIR,
        base_arm='B4_v211', single_override={'hj_coopt.enable_chain_agv_dispatch': False},
        retained=dict(smart_chaining=True, convoy=True, traffic_feedback=True, DynamicRecovery=True),
        basis=('WP2 Stage 2A replicated the Workshop-E steady kitting gain and raw-delivery loss under the single switch. '
               'Paired production outcomes were identical. WP2 Stage 2B/2C separately returned B0 under their promotion gate.'),
        evidence='experiments/v2120_scientific_breakthroughs/wp2_kitting_balance_ablation.json',
        raw_delivery_tradeoffs_4h=dict(
            comparison='B4_Fair vs B4_v211', raw_delivery_ni_margin=scoring_contract.RAW_DELIVERY_NI_MARGIN,
            railway03_slp=dict(evidence='WP2 paired Stage 2A development contrasts',
                               relative_delta_by_shock={'steady': -3 / 216, 'rush_order_insertion': -18 / 222,
                                                        'corridor_blockage_vehicle_delay': -5 / 216}),
            railway01=dict(evidence='WP3 paired steady development contrasts',
                           seeds=(10021, 10022, 10023), b4_fair_raw_deliveries=(70, 70, 70),
                           b4_v211_raw_deliveries=(72, 72, 72), relative_delta=210 / 216 - 1,
                           b0_raw_deliveries=(97, 97, 97), relative_delta_vs_b0=210 / 291 - 1),
        ),
    )


def stage1_selector_registration():
    decision = wp2_to_wp4_dispatch_decision()
    return dict(
        selector_sha256=selector_fingerprint(),
        dispatch_candidate=dict(arm_id=B4_FAIR, wp2_stage=decision['selected_stage'],
                                wp2_arm_id=decision['stage_2a_winner'], base_arm=decision['base_arm'],
                                single_override=decision['single_override']),
        wp2_to_wp4_decision=decision,
        ungated_comparators={
            'Ungated_A1_v1': dict(a1_mode='v1', dispatch='matched_to_selector'),
            'Ungated_A1_v2': dict(a1_mode='v2', enforce_a1_v2_gates=False, dispatch='matched_to_selector'),
        },
        falsification_table=[asdict(criterion) for criterion in FALSIFICATION_TABLE],
        excluded_from_blind_evidence=('unseen_u_depot', 'unseen_comb_yard'),
        primary_horizon_s=scoring_contract.PRIMARY_HORIZON_S,
    )


def _file_record(path):
    data = path.read_bytes()
    if path.suffix.lower() not in NATIVE_SUFFIXES:
        try:
            text = data.decode('utf-8')
        except UnicodeDecodeError:
            pass
        else:
            if '\0' not in text:
                canonical = text.replace('\r\n', '\n').replace('\r', '\n').encode('utf-8')
                return dict(encoding='lf_canonical_utf8', sha256=sha256(canonical).hexdigest())
    return dict(encoding='raw_bytes', sha256=sha256(data).hexdigest())


def _manifest_sha256(payload):
    return sha256(json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                             allow_nan=False).encode('utf-8')).hexdigest()


def algorithm_manifest(root=ROOT):
    """Seal executable files, native bytes, versions, workload and the blind protocol."""
    root = Path(root)
    experiments = root / 'experiments'
    files = {root / name for name in ('pyproject.toml', 'results/MANIFEST.json')}
    ignored = {'__pycache__', 'target', '.pytest_cache'}
    for directory in ('amr_sched', 'scenes', 'crates'):
        base = root / directory
        for current, subdirs, names in os.walk(base):
            subdirs[:] = [name for name in subdirs if name not in ignored]
            files.update(Path(current) / name for name in names if not name.endswith(('.pyc', '.pyo')))
    files.update((experiments / 'v2120_scientific_breakthroughs').glob('*.py'))
    # These historical modules implement the inherited workloads and live baselines.
    for name in ('v2110_fixed_layout_cross_topo', 'v260_integrated_prod_logistics', 'v280_high_concurrency_traffic'):
        files.update((experiments / name).glob('*.py'))
    for current, subdirs, names in os.walk(root):
        subdirs[:] = [name for name in subdirs if name not in {
            '.git', '__pycache__', '.pytest_cache', '.venv', 'node_modules',
            'build', 'deps', 'incremental', 'examples', '.fingerprint', 'dist',
        }]
        files.update(Path(current) / name for name in names if Path(name).suffix.lower() in NATIVE_SUFFIXES)
    records = {path.relative_to(root).as_posix(): _file_record(path) for path in sorted(files)}
    overrides = {key: _file_record(Path(value)) for key in NATIVE_OVERRIDES
                 if (value := os.environ.get(key)) and Path(value).is_file()}
    scoring_key = 'experiments/v2120_scientific_breakthroughs/scoring_contract.py'
    workload = closed_loop_workload_specification()
    registration = stage1_selector_registration()
    payload = dict(schema='amr.v2120.wp4.algorithm_manifest.v1', files=records, native_overrides=overrides,
                   versions={'python': python_version(), **{name: version(name) for name in ('ortools', 'scipy', 'numpy')}},
                   selector_sha256=registration['selector_sha256'], scoring_contract_sha256=records[scoring_key]['sha256'],
                   workload=workload, workload_sha256=_manifest_sha256(workload), selector_registration=registration,
                   wp4_blind_protocol=blind_protocol_registration())
    return {**payload, 'algorithm_sha256': _manifest_sha256(payload)}
