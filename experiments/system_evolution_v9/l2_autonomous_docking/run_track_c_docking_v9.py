"""Run Track C from two clean native builds and publish the verified untimed exports."""
import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
import ctypes
from hashlib import sha256
from html import escape
from itertools import product
import json
from math import ceil
import os
from pathlib import Path
import random
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

sys.dont_write_bytecode = True
import numpy as np
from contract_adapter import (
    ROOT, SAMPLE_FIELDS, adjudicate, check_actuated_cell, docking_bundle, motion_grant,
    motion_receipt, receipt_fields, receiver_falsifiers, require,
)

STAGE = Path(__file__).resolve().parent
SEEDS = tuple(range(7101, 7131))
VEHICLES = ('Heavy', 'Medium', 'Light')
POLICIES = ('OpenLoop_NoRetry', 'FixedRetry_Dock', 'AdaptiveServo_Dock')
RETRY_LIMITS = (1, 2, 3, 5)
REGIMES = ('nominal', 'noisy/dropout')
CELLS = tuple(product(range(3), range(3), range(2), range(2)))
REASONS = ('verified', 'pose_miss', 'alignment_timeout', 'handling_fault',
           'rejected_receipt', 'clock_limit', 'unsafe_sweep', 'failed_refuge')
GRANT_COLUMNS = ('generation', 'admitted_tick', 'nominal_tick', 'margin_s', 'refuge_clear_tick', 'receipts')
ROW_COLUMNS = ('seed', 'policy', 'vehicle_class', 'sigma_xy_m', 'sigma_theta_rad', 'slip', 'dropout',
               'R_max', 'move', 'operation', 'first_terminal_tick', 'accepted_tick', 'end_tick',
               'attempts', 'retries', 'redispatches', 'faults', 'reseats', 'receiver_rejections',
               'contacts', 'unresolved', 'swept_intervals', 'min_clearance_m', 'dropout_ticks',
               'watchdog_braking_ticks', 'stage_mask', 'reason', 'grants', 'handling_evidence_sha256',
               'wall_guard_ticks', 'released_s')
SOURCE_PATHS = (STAGE/'docking_loop_v9.cpp', STAGE/'contract_adapter.py', Path(__file__).resolve(),
                ROOT/'tools/wheelset_scene/navigation_dock.py', ROOT/'tools/wheelset_scene/navigation_handling.py',
                ROOT/'tools/wheelset_scene/actuated_cell.py', ROOT/'tools/wheelset_scene/verify_contact_conveyor.py',
                ROOT/'experiments/dual_track_v8/system_3layer_integration/contracts.py',
                ROOT/'results/dual_track_v8/RF_MARS_3LAYER_CONTRACTS_SPEC.md',
                ROOT/'experiments/dual_track_v8/l2_dropout_filtering/control_kernel_v8.cpp',
                ROOT/'amr_sched/rf_mars/hetero_fleet.py')


def canonical(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      separators=(',', ':')).encode('utf-8')+b'\n'


def digest(data):
    return sha256(data).hexdigest()


def locked_protocol():
    expected = (STAGE/'protocol.sha256').read_text(encoding='ascii').strip()
    actual = digest((STAGE/'protocol.md').read_bytes().replace(b'\r\n', b'\n'))
    require(actual==expected, 'frozen protocol SHA-256 mismatch')
    return actual


@contextmanager
def native_kernel():
    with TemporaryDirectory(prefix='track_c_build_', dir=STAGE) as temp:
        library = 'docking.dll' if os.name=='nt' else 'docking.so'
        require(os.name=='nt', 'this native build targets MinGW on Windows')
        env = dict(os.environ, TEMP='.', TMP='.', TMPDIR='.')
        subprocess.run(['g++', '-O3', '-std=c++17', '-Wall', '-Wextra', '-Werror', '-pipe',
                        '-c', '../docking_loop_v9.cpp', '-o', 'docking.o'], cwd=temp, env=env, check=True)
        subprocess.run(['g++', '-shared', '-static', 'docking.o', '-o', library], cwd=temp, env=env, check=True)
        dll = ctypes.CDLL(str(Path(temp)/library))
        try:
            dll.start_episode.argtypes = [ctypes.c_int]*10
            dll.start_episode.restype = None
            dll.advance_episode.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_double)]
            dll.advance_episode.restype = ctypes.c_int
            yield dll
        finally:
            import _ctypes
            _ctypes.FreeLibrary(dll._handle)


class Margin:
    def __init__(self):
        self.padding = 0
        self.clean = 0

    def observe(self, message, final):
        if message.status=='overrun':
            self.padding = min(20, max(self.padding, message.ack_s-message.grant.nominal_handoff_s))
            self.clean = 0
        elif final and message.status=='clear':
            self.clean += 1
            if self.clean==8:
                self.padding = max(0, self.padding-1)
                self.clean = 0
        elif final:
            self.clean = 0


class LeaseCalendar:
    """Exclusive source and pre-reserved target, with physical-release escrow."""
    def __init__(self, audit):
        self.owners = {}
        self.last_clear_tick = -1
        self.audit = audit

    def acquire(self, grant):
        resources = (grant.source.resource, grant.target.resource)
        require(not any(resource in self.owners for resource in resources) and
                grant.issued_s*20>self.last_clear_tick, 'exclusive calendar overlap at admission')
        for resource in resources:
            self.owners[resource] = grant.generation
        self.audit['exclusive_acquisitions'] += 1

    def reconcile(self, receipt):
        grant = receipt.grant
        require(all(self.owners.get(r)==grant.generation for r in (grant.source.resource, grant.target.resource)),
                'stale generation attempted to reconcile ownership')

    def release(self, grant, clear_tick):
        require(all(self.owners.get(r)==grant.generation for r in (grant.source.resource, grant.target.resource)) and
                clear_tick>=grant.issued_s*20 and clear_tick>self.last_clear_tick, 'invalid stopped refuge clearance')
        del self.owners[grant.source.resource], self.owners[grant.target.resource]
        self.last_clear_tick = clear_tick
        self.audit['exclusive_releases'] += 1


class Trial:
    def __init__(self, dll):
        self.dll = dll
        self.raw = (ctypes.c_double*SAMPLE_FIELDS)()
        self.audit = Counter()
        self.receiver_decisions = Counter()
        self.evidence = {}

    def run(self, seed, policy, vehicle, rmax, cell, slot, margin, move, calendar, release):
        xy, theta, slip, dropout = cell
        wait = (seed+vehicle*3+xy*7+theta*11+slip*5+dropout*13)%3
        operation = 'LOAD' if (slot+seed+vehicle)%2 else 'UNLOAD'
        grants = []
        generation = 2*move

        def admit(tick):
            nonlocal grant, generation
            require(tick%20==0, 'grant issued between contract seconds')
            generation += 1
            grant = motion_grant(move, vehicle, release, release+tick//20, margin.padding, generation)
            calendar.acquire(grant)
            grants.append([generation, tick, 20*(grant.nominal_handoff_s-release), margin.padding, None, []])
            self.audit['grants'] += 1

        def feedback(tick, age, final=False, certified=False):
            message = motion_receipt(grant, release*20+tick, age, certified)
            calendar.reconcile(message)
            excess = max(0, tick-grants[-1][2])/20 if certified else None
            grants[-1][-1].append(receipt_fields(message) | dict(
                event_tick=tick, terminal=final, delta_t_realized_s=excess))
            self.audit['MotionReceipt_'+message.status] += 1
            margin.observe(message, final)
            return message.status

        grant = None
        admit(20*wait)
        self.dll.start_episode(seed, vehicle, xy, theta, slip, dropout, policy, rmax, 20*wait, margin.padding)
        decision = 0
        accepted_digest = None
        for _ in range(40):
            event = self.dll.advance_episode(decision, margin.padding, self.raw)
            decision = 0
            tick, first, accepted, cleared = map(int, self.raw[:4])
            last_capture = int(self.raw[21])
            age = (tick-last_capture)/20
            if event==1:
                bundle = docking_bundle(self.raw, grant, operation)
                exact, status, evidence_hash = adjudicate(bundle)
                self.receiver_decisions[status] += 1
                self.audit['localized_dock_valid_calls'] += 1
                self.audit['localized_dock_valid_passes'] += exact
                decision = int(status=='accepted')
                if decision:
                    self.audit['accepted_receipts'] += 1
                    self.audit['uncertified_receipts'] += not exact or evidence_hash is None
                    require(first<=tick<=min(first+1200,1500), 'receipt outside handoff clocks')
                    accepted_digest = evidence_hash
                    feedback(tick, age, final=True, certified=True)
                key = (VEHICLES[vehicle], REGIMES[int(any(cell))], status)
                if key not in self.evidence:
                    self.evidence[key] = dict(seed=seed, policy=POLICIES[policy], R_max=rmax,
                                              exact=exact, evidence_hash=evidence_hash, bundle=bundle)
            elif event in (3, 4):
                status = feedback(tick, age)
                require(status==('hold' if event==3 else 'overrun'), 'native and contract clocks disagree')
            elif event==2:
                require(cleared>=0 and accepted<0, 'redispatch before unsuccessful refuge clearance')
                grants[-1][4] = cleared
                feedback(cleared, max(0., (cleared-last_capture)/20), final=True)
                calendar.release(grant, release*20+cleared)
                admit(tick)
            elif event==0:
                if cleared>=0:
                    grants[-1][4] = cleared
                if accepted<0:
                    feedback(tick, age, final=True)
                if cleared>=0:
                    calendar.release(grant, release*20+cleared)
                break
            else:
                raise RuntimeError(f'unknown native event {event}')
        else:
            raise RuntimeError('native event bound exceeded')

        retries, dispatches, attempts, contacts, unresolved, swept = map(int, self.raw[4:10])
        min_gap = self.raw[10]
        faults, reseats, rejected, missing, braking, stages, reason, count, escapes, offered = map(int, self.raw[11:21])
        require(count==len(grants) and dispatches==count-1 and escapes==sum(g[4] is not None for g in grants),
                'native grant/refuge accounting mismatch')
        require(retries<=rmax*count and attempts<=count+retries and dispatches<=int(policy!=0)
                and (policy!=0 or retries==0), 'bounded retry/dispatch violated')
        require((accepted>=0)==(accepted_digest is not None) and offered==rejected+int(accepted>=0),
                'native and receiving adjudication diverged')
        require(accepted<0 or stages==127, 'accepted transfer omitted a stage')
        if cleared<0:
            self.audit['quarantined_tasks'] += 1
        self.audit['measured_refuge_releases'] += escapes
        self.audit['contacts'] += contacts
        self.audit['unresolved_sweep_intervals'] += unresolved
        self.audit['swept_intervals'] += swept
        return (seed, POLICIES[policy], VEHICLES[vehicle], (.02,.05,.08)[xy], (.01,.03,.06)[theta],
                ('low','high')[slip], bool(dropout), rmax, move, operation,
                first if first>=0 else None, accepted if accepted>=0 else None, tick,
                attempts, retries, dispatches, faults, reseats, rejected, contacts, unresolved, swept,
                min_gap, missing, braking, stages, REASONS[reason], grants, accepted_digest, int(self.raw[62]), release)


def experiments(dll, seeds):
    trial = Trial(dll)
    rows = []
    for seed, vehicle in product(seeds, range(3)):
        cells = list(CELLS)
        random.Random(120017+seed*31+vehicle).shuffle(cells)
        for limit, policy in product(RETRY_LIMITS, range(3)):
            margin = Margin()
            calendar = LeaseCalendar(trial.audit)
            release = 0
            for slot, cell in enumerate(cells):
                # IDs agree across arms. Physical initial conditions are independently indexed by the full cell.
                move = (seed*3+vehicle)*len(CELLS)+CELLS.index(cell)
                row = trial.run(seed, policy, vehicle, limit, cell, slot, margin, move, calendar, release)
                rows.append(row)
                if calendar.owners:
                    raise RuntimeError(f'exclusive resource remained quarantined after move {move}: {row!r}')
                release += row[12]//20+1
    return trial, rows


def nearest(sorted_values, probability):
    return sorted_values[ceil(len(sorted_values)*probability)-1] if sorted_values else None


def wilcoxon_exact(values):
    ordered = sorted((abs(int(value)), value>0) for value in values if value)
    ranks = []
    start = 0
    while start<len(ordered):
        end = start+1
        while end<len(ordered) and ordered[end][0]==ordered[start][0]:
            end += 1
        ranks.extend((start+1+end, sign) for _, sign in ordered[start:end])
        start = end
    total = sum(rank for rank, _ in ranks)
    observed = abs(2*sum(rank for rank, sign in ranks if sign)-total)
    counts = [1]+[0]*total
    running = 0
    for rank, _ in ranks:
        for previous in range(running, -1, -1):
            counts[previous+rank] += counts[previous]
        running += rank
    return sum(n for pos, n in enumerate(counts) if abs(2*pos-total)>=observed)/2**len(ranks)


def summary(rows, seeds):
    per_seed = defaultdict(list)
    by_arm = defaultdict(list)
    for row in rows:
        per_seed[(row[1], row[0])].append(row)
        by_arm[row[1]].append(row)
    seed_rows, arms, vectors = [], {}, {}
    for arm in POLICIES:
        for seed in seeds:
            panel = per_seed[arm, seed]
            require(len(panel)==432 and len({(r[2:8]) for r in panel})==432, 'incomplete factorial cluster')
            durations = sorted(r[11]-r[10] for r in panel if r[11] is not None)
            primary = nearest(durations+[1200]*(len(panel)-len(durations)), .95)
            conditional = nearest(durations, .95)
            vectors[arm, seed] = (len(durations), primary)
            seed_rows.append(dict(policy=arm, seed=seed, total=len(panel), verified=len(durations),
                                  p95_charged_ticks=primary, p95_verified_ticks=conditional))
        panel = by_arm[arm]
        verified = sorted(r[11]-r[10] for r in panel if r[11] is not None)
        clean = sum(any(m['status']=='clear' for m in r[27][-1][-1]) for r in panel)
        overrun = sum(any(m['status']=='overrun' for grant in r[27] for m in grant[-1]) for r in panel)
        arms[arm] = dict(total=len(panel), verified=len(verified), completion_rate=len(verified)/len(panel),
                         primary_mean_seed_p95_s=float(np.mean([vectors[arm,s][1] for s in seeds]))/20,
                         pooled_verified_p95_s=None if not verified else nearest(verified,.95)/20,
                         clean_in_window=clean, tasks_with_overrun=overrun, retries=sum(r[14] for r in panel),
                         redispatches=sum(r[15] for r in panel), faults=sum(r[16] for r in panel),
                         reseats=sum(r[17] for r in panel), receiver_rejections=sum(r[18] for r in panel),
                         clearance_lower_bound_m=min(r[22] for r in panel), wall_bay_contacts=sum(r[19] for r in panel),
                         unresolved_sweeps=sum(r[20] for r in panel), watchdog_braking_ticks=sum(r[24] for r in panel),
                         wall_guard_ticks=sum(r[29] for r in panel),
                         final_reasons=dict(Counter(r[26] for r in panel)))
    tested = []
    indices = np.random.default_rng(97130).integers(0, len(seeds), (10000, len(seeds)))
    for baseline, metric in product(POLICIES[:2], range(2)):
        differences = np.array([vectors[POLICIES[2], s][metric]-vectors[baseline, s][metric] for s in seeds])
        scale = 100/432 if metric==0 else 1/20
        mean = float(differences.mean()*scale)
        tested.append(dict(baseline=baseline, endpoint=('completion_pp','p95_handoff_s')[metric],
                           paired_mean=mean, ci95=(np.percentile(differences[indices].mean(axis=1),[2.5,97.5])*scale).tolist(),
                           p_exact=wilcoxon_exact(differences), nonzero_pairs=int(np.count_nonzero(differences)),
                           expected_sign=mean>0 if metric==0 else mean<0))
    holm = 0.
    for rank, test in enumerate(sorted(tested, key=lambda item:item['p_exact'])):
        holm = max(holm, min(1., (4-rank)*test['p_exact']))
        test['p_holm'] = holm
        test['supported'] = holm<=.05 and test['expected_sign']
    return arms, seed_rows, tested


CDF_COLUMNS = ('seed','move','sigma_xy_m','sigma_theta_rad','slip','dropout','operation',
               'release_s','terminal_entry_s','receipt_s','nominal_handoff_s',
               'handoff_duration_s','delta_t_realized_s','retries','redispatches','verified','terminal_reason')


def empirical(values):
    values = sorted(values)
    quantiles = {f'p{int(q*100)}': nearest(values, q) for q in (.05,.25,.50,.75,.90,.95,.99)}
    counts = Counter(values)
    cumulative = 0
    points = []
    for value, count in counts.items():
        cumulative += count
        points.append([value, cumulative])
    return dict(quantiles_s=quantiles, ecdf_value_s_and_cumulative_count=points)


def export_cdf(rows, protocol):
    strata = defaultdict(list)
    for row in rows:
        if row[1]!=POLICIES[2] or row[7]!=3:
            continue
        seed, _, vehicle, xy, theta, slip, dropout, _, move, operation, first, accepted = row[:12]
        regime = 'nominal' if (xy, theta, slip, dropout)==(.02,.01,'low',False) else 'noisy/dropout'
        nominal = row[27][-1][2]
        strata[vehicle,regime].append((seed,move,xy,theta,slip,dropout,operation,0.,
            first/20 if first is not None else None, accepted/20 if accepted is not None else None, nominal/20,
            (accepted-first)/20 if accepted is not None else None,
            max(0,accepted-nominal)/20 if accepted is not None else None, row[14],row[15],
            accepted is not None,row[26]))
    groups = []
    n_seeds = len({row[0] for row in rows})
    for vehicle, regime in product(VEHICLES, REGIMES):
        all_rows = sorted(strata[vehicle,regime], key=lambda r:(r[0],r[1]))
        require(len(all_rows)==n_seeds*(1 if regime=='nominal' else 35) and
                len({(row[0],row[1]) for row in all_rows})==len(all_rows), 'invalid CDF sample stratum')
        verified = [r for r in all_rows if r[15]]
        groups.append(dict(vehicle_class=vehicle, regime=regime, n=len(all_rows), n_verified=len(verified),
                           failure_mass=1-len(verified)/len(all_rows),
                           handoff_duration=empirical(r[11] for r in verified),
                           delta_t_realized=empirical(r[12] for r in verified), samples=all_rows))
    return dict(schema='track_c.handoff_retry_cdf.v1', protocol_sha256=protocol, units='s', tick_s=.05,
                policy=POLICIES[2], R_max=3, sample_columns=CDF_COLUMNS, strata=groups,
                ecdf='For each field divide cumulative_count by n_verified. Points are right-continuous.',
                sampling='Choose a stratum and sample one raw row uniformly with replacement. A failed row has null duration and excess. For successful excess replay, condition on verified=true and sample delta_t_realized_s directly. For a service total use handoff_duration_s. Do not add both.',
                clock='Local release epoch. Handoff duration includes physical retries, handling and any redispatch. Excess uses the grant associated with acceptance, or is null on failure. Nominal handoff timestamp belongs to the final grant.',
                design='Nominal is sigma_xy=.02, sigma_theta=.01, low slip and dropout off. Noisy/dropout gives equal weight to the 35 remaining factorial cells. Neither mixture is a factory prevalence estimate.')


def svg_figure(cdf):
    colors = ('#6446a9','#117a70','#b44821')
    width, height = 1120, 588
    plot_w, plot_h, y0 = 460, 282, 398
    all_groups = cdf['strata']
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img">',
             '<title>Continuous docking and handoff latency in Track C</title>',
             '<rect width="100%" height="100%" fill="white"/>',
             '<style>text{font-family:Arial,sans-serif;fill:#172935}.head{font-size:24px;font-weight:bold}.label{font-size:16px;font-weight:bold}.tick{font-size:12px}.note{font-size:13px}</style>']

    def text(x, y, value, css='tick', anchor='start'):
        parts.append(f'<text x="{x}" y="{y}" class="{css}" text-anchor="{anchor}">{escape(value)}</text>')

    text(42, 34, 'Continuous docking and handoff latency', 'head')
    text(42, 55, 'AdaptiveServo_Dock · Rₘₐₓ = 3 · F2 simulated handoffs', 'note')
    for panel, (field, title) in enumerate((('handoff_duration','Terminal entry to verified receipt'),
                                            ('delta_t_realized','Realized excess over booked nominal handoff'))):
        x0 = 72+panel*548
        xmax = max((point[0] for group in all_groups
                    for point in group[field]['ecdf_value_s_and_cumulative_count']), default=0.)
        xmax = max(10, ceil(xmax/10)*10)
        text(x0, 86, title, 'label')
        for i in range(6):
            y = y0-plot_h*i/5
            parts.append(f'<path d="M{x0} {y:g}h{plot_w}" stroke="#dce4e8"/>')
            text(x0-10, y+4, f'{i/5:.1f}', anchor='end')
        for value in range(0, xmax+1, 10):
            x = x0+plot_w*value/xmax
            parts.append(f'<path d="M{x:g} {y0}v5" stroke="#536773"/>')
            text(x, y0+21, str(value), anchor='middle')
        parts.append(f'<path d="M{x0} {y0-plot_h}v{plot_h}h{plot_w}" fill="none" stroke="#536773"/>')
        text(x0+plot_w/2, y0+44, 'Seconds', 'note', 'middle')
        for i, group in enumerate(all_groups):
            if not group['n_verified']:
                continue
            path = [f'M{x0} {y0}']
            for value, count in group[field]['ecdf_value_s_and_cumulative_count']:
                path.append(f'H{x0+plot_w*value/xmax:.3f}V{y0-plot_h*count/group["n_verified"]:.3f}')
            path.append(f'H{x0+plot_w}')
            dash = ' stroke-dasharray="6 4"' if i%2 else ''
            parts.append(f'<path d="{"".join(path)}" fill="none" stroke="{colors[i//2]}" stroke-width="2"{dash}/>')
    text(42, 468, 'Conditional empirical cumulative probability', 'label')
    for i, group in enumerate(all_groups):
        x = 42+(i//2)*355
        y = 495+(i%2)*26
        dash = ' stroke-dasharray="6 4"' if i%2 else ''
        parts.append(f'<path d="M{x} {y-4}h30" stroke="{colors[i//2]}" stroke-width="2"{dash}/>')
        text(x+40, y, f'{group["vehicle_class"]} · {group["regime"]} · verified {group["n_verified"]}/{group["n"]}', 'note')
    text(42, 559, 'Vertical steps show observed probability mass. Coverage counts include all tasks in each stratum.', 'note')
    return ('\n'.join(parts)+ '\n</svg>\n').encode('utf-8')


def run_pass(seeds, protocol):
    times = {}
    start = perf_counter()
    with native_kernel() as dll:
        times['compile_s'] = perf_counter()-start
        start_sim = perf_counter()
        falsifiers = receiver_falsifiers()
        cell_check = check_actuated_cell()
        trial, rows = experiments(dll, seeds)
        times['closed_loop_s'] = perf_counter()-start_sim
    start_export = perf_counter()
    arms, seed_rows, tests = summary(rows, seeds)
    cdf = export_cdf(rows, protocol)
    figure = svg_figure(cdf)
    cdf_bytes = canonical(cdf)
    audit = dict(uncertified_receipts=0, ownership_violations=0, quarantined_tasks=0) | dict(trial.audit)
    require(audit['localized_dock_valid_calls']==sum(trial.receiver_decisions.values()) and
            audit['accepted_receipts']==sum(a['verified'] for a in arms.values()) and
            audit['grants']==audit['exclusive_acquisitions']==audit['exclusive_releases'], 'incomplete receipt or ownership audit')
    result = dict(schema='track_c.result.v1', protocol_sha256=protocol, seeds=seeds, scope='F2 simulation',
                  row_clock='Tick columns are relative to released_s; MotionReceipt ack_s uses the stream epoch.',
                  task_target_xy_m=[0.,0.], task_deadline_from_release_s=75,
                  stage_order=['TaskRelease','DETA_Admission','DropoutSafe_Approach','Adaptive_Docking_And_Pose_Alignment',
                               'Load_Unload_Interlock','Independent_Dock_Receipt','Exception_Feedback_To_L3'],
                  source_sha256={p.relative_to(ROOT).as_posix():digest(p.read_bytes().replace(b'\r\n', b'\n')) for p in SOURCE_PATHS},
                  episodes=len(rows), tick_s=.05, row_columns=ROW_COLUMNS, grant_columns=GRANT_COLUMNS,
                  raw_rows=rows, arms=arms, per_seed=seed_rows, holm_family=tests, audits=audit,
                  receiver_decisions=dict(trial.receiver_decisions), receiver_falsifiers=falsifiers,
                  actuated_cell_falsifier=cell_check,
                  sampled_receiving_bundles=[dict(vehicle_class=k[0], regime=k[1], decision=k[2]) | item
                                             for k,item in sorted(trial.evidence.items())],
                  cdf_sha256=digest(cdf_bytes), svg_sha256=digest(figure))
    result_bytes = canonical(result)
    times['untimed_export_s'] = perf_counter()-start_export
    return result, cdf, (result_bytes, cdf_bytes, figure), times


def seconds(value):
    return '—' if value is None else f'{value:.2f}'


def report(result, cdf, verification):
    a = result['audits']
    comparisons = result['holm_family']
    out = ['# Track C autonomous material transfer', '',
           f'{sum(test["supported"] for test in comparisons)} of 4 registered comparisons met the Holm and direction criteria. '
           f'Both runs evaluated {result["episodes"]:,} matched transfers per pass in {verification["elapsed_s"]:.2f} s combined. '
           f'The untimed result, CDF and SVG matched byte for byte. F2 simulation and contract-compatible verification under the frozen assumptions. '
           'Gazebo ODE, ROS transport, and F3 factory certification are outside the evaluation.', '',
           '[Frozen protocol](protocol.md) · [SHA-256 lock](protocol.sha256) · [Result and evidence](result.json) · [CDF](handoff_retry_cdf.json) · [Vector figure](docking_handoff_cdf.svg)', '',
           '## Verified completion and handoff duration', '',
           '| Policy | Verified / released | Completion | Mean seed P95 with failures (s) | Pooled verified-only P95 (s) | In-window clear | Tasks with overrun |',
           '|---|---:|---:|---:|---:|---:|---:|']
    for name, row in result['arms'].items():
        out.append(f'| {name} | {row["verified"]:,} / {row["total"]:,} | {row["completion_rate"]:.2%} | '
                   f'{row["primary_mean_seed_p95_s"]:.2f} | {seconds(row["pooled_verified_p95_s"])} | '
                   f'{row["clean_in_window"]:,} | {row["tasks_with_overrun"]:,} |')
    out.extend(['', 'The primary tail assigns 60 s to unverified tasks. The verified-only tail conditions on receipt acceptance. '
                'An independently verified late transfer contributes to physical completion without counting as a clear in-window receipt.', '',
                '| Adaptive minus baseline | Endpoint | Mean paired effect | Bootstrap 95% CI | Exact p | Holm p | Supported |',
                '|---|---|---:|---:|---:|---:|---|'])
    for test in comparisons:
        low, high = test['ci95']
        out.append(f'| {test["baseline"]} | {test["endpoint"]} | {test["paired_mean"]:+.2f} | '
                   f'[{low:+.2f}, {high:+.2f}] | {test["p_exact"]:.5g} | {test["p_holm"]:.5g} | '
                   f'{"Yes" if test["supported"] else "No"} |')
    out.extend(['', '## Recovery, clearance and receiving evidence', '',
                '| Policy | Retries | Redispatches | Faults / re-seats | Receiver rejects | Wall/bay contacts | Unresolved swept intervals | Min. clearance bound (m) |',
                '|---|---:|---:|---:|---:|---:|---:|---:|'])
    for name, row in result['arms'].items():
        out.append(f'| {name} | {row["retries"]:,} | {row["redispatches"]:,} | {row["faults"]:,} / {row["reseats"]:,} | '
                   f'{row["receiver_rejections"]:,} | {row["wall_bay_contacts"]:,} | {row["unresolved_sweeps"]:,} | '
                   f'{row["clearance_lower_bound_m"]:.4f} |')
    out.extend(['', '| Policy | Wall stop relay ticks | Dropout watchdog braking ticks | Clock-limit failures |',
                '|---|---:|---:|---:|'])
    for name, row in result['arms'].items():
        out.append(f'| {name} | {row["wall_guard_ticks"]:,} | {row["watchdog_braking_ticks"]:,} | '
                   f'{row["final_reasons"].get("clock_limit",0):,} |')
    out.extend(['', f'The receiving path made **{a["localized_dock_valid_calls"]:,}** calls to the original wheelset validator. '
                f'Every one of the **{a["accepted_receipts"]:,}** accepted receipts passed that validator, measured pose and stop limits, '
                f'and the original stable-support observer. The adversarial suite rejected **{len(result["receiver_falsifiers"])}** injected receipts. '
                f'The run audited **{a["swept_intervals"]:,}** continuous intervals and recorded '
                f'**{a["uncertified_receipts"]}** uncertified receipts, **{a["ownership_violations"]}** exclusive-claim violations '
                f'and **{a["quarantined_tasks"]}** quarantined tasks. The separate InspectionCycle checks exercised measured advancement and fault latch.', '',
                'Terminal reason counts are included per arm in the result. A successful transfer retains exclusive resources until measured stopped refuge clearance. '
                'An overrun or abort emits no clear acknowledgement. Stage 7 records continuous `delta_t_realized_s` alongside each '
                'accepted transfer’s v8 receipt. L3 updates future padding on the contract’s integer clock and preserves each committed margin.',
                'The common wall stop relay was added on a disjoint DEV smoke and frozen before the blind matrix.', '',
                '## Track D latency export', '',
                '| Vehicle | Regime | Verified / tasks | Failure mass | Duration P50 / P95 (s) | Excess P50 / P95 (s) |',
                '|---|---|---:|---:|---:|---:|'])
    for group in cdf['strata']:
        dur, ex = (group[k]['quantiles_s'] for k in ('handoff_duration','delta_t_realized'))
        out.append(f'| {group["vehicle_class"]} | {group["regime"]} | {group["n_verified"]} / {group["n"]} | '
                   f'{group["failure_mass"]:.2%} | {seconds(dur["p50"])} / {seconds(dur["p95"])} | '
                   f'{seconds(ex["p50"])} / {seconds(ex["p95"])} |')
    out.extend(['', 'The raw table includes failed transfers with null latency, so uniform sampling within a stratum preserves the '
                'joint completion, retry and latency distribution. For a successful-handoff replay, sample `delta_t_realized_s` directly '
                'from verified rows. Excess uses the nominal handoff of the grant that received the acceptance. '
                'The duration clock starts at first terminal entry and includes elapsed time through a redispatch. '
                'Regime weights come from the factorial design. The cell geometry, slip and handling constants are uncalibrated. '
                'The single-bay adapter provides no multi-vehicle traffic or factory throughput result.', '',
                '## Reproduction', '',
                f'Untimed bundle SHA-256 `{verification["untimed_sha256"]}`. '
                f'Both builds cleaned their temporary directories. Runner verification passed within the {verification["runtime_target_s"]} s budget.', ''])
    return '\n'.join(out).encode('utf-8')


def main():
    start = perf_counter()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dev-smoke', action='store_true', help='run a disjoint DEV cluster without publishing')
    args = parser.parse_args()
    protocol = locked_protocol()
    if args.dev_smoke:
        r, _, _, timing = run_pass((2051,), protocol)
        print(json.dumps(dict(arms=r['arms'], audits=r['audits'], timing=timing), indent=2))
        return
    original, cdf, data, times1 = run_pass(SEEDS, protocol)
    _, _, replay, times2 = run_pass(SEEDS, protocol)
    require(data==replay, 'untimed result, CDF or SVG differed across builds')
    require(len(original['raw_rows'])==38880, 'blind panel size mismatch')
    audit = original['audits']
    require(all(audit.get(key,0)==0 for key in ('contacts','unresolved_sweep_intervals','uncertified_receipts',
                                               'ownership_violations','quarantined_tasks')), 'blind safety audit failed')
    require(not list(STAGE.glob('track_c_build_*')), 'temporary native build remains')
    elapsed = perf_counter()-start
    require(elapsed<=45, f'double run exceeded runtime target ({elapsed:.2f} s)')
    verification = dict(bit_exact=True, untimed_result_sha256=digest(data[0]),
                        untimed_sha256=digest(b''.join(data)), elapsed_s=elapsed, runtime_target_s=45,
                        passes=[times1,times2], temporary_build_artifacts=0)
    original['verification'] = verification
    for name, payload in zip(('result.json','handoff_retry_cdf.json','docking_handoff_cdf.svg','report.md'),
                             (canonical(original),data[1],data[2],report(original,cdf,verification))):
        (STAGE/name).write_bytes(payload)
    print(f'Track C verified {len(original["raw_rows"]):,} transfers per pass in {elapsed:.2f} s. '
          f'Untimed SHA-256 {verification["untimed_sha256"]}')


if __name__=='__main__':
    main()
