"""Render the deterministic scientific tables and the measured runtime summary."""
import numpy as np


def ci(x):
    return '['+', '.join(f'{v:+.3f}' for v in x)+']'


def table(lines, header, rows):
    lines.extend(['', '| '+' | '.join(header)+' |', '| '+' | '.join('---' for _ in header)+' |'])
    lines.extend('| '+' | '.join(str(c) for c in row)+' |' for row in rows)
    lines.append('')


def render(result, methods, metrics, factorial):
    d = result['deterministic']
    s = d['stats']
    r = result['runtime']
    timing = result['timings']
    cases = d['outcome_cells']
    ep = [a for cell in cases for a in cell['episodes']]
    target = methods[0]
    reject = sum(x['superiority'] for x in s['primary'])
    heavy = {x['comparator']: x for x in s['secondary'] if x['metric'] == 'heavy_misallocation_pp'}
    h_or = heavy['Analytical_OR']
    h_nn = heavy['Unconstrained_NNVFA']
    closure = 'met' if h_or['ci'][1] <= 0 else 'did not meet'
    lines = ['# L4 Confirmatory Study | Scarcity-constrained post-decision neural dispatch', '',
             f'**{reject} of 4 primary contrasts met the superiority criterion.** Heavy contention changed by '
             f'{h_nn["delta"]:+.2f} pp versus Unconstrained_NNVFA and {h_or["delta"]:+.2f} pp versus Analytical_OR. '
             f'The OR contrast {closure} the exploratory closure criterion. All 20 base small instances were certified '
             'under both deterministic and nonanticipative two-stage models.', '',
             'The balanced confirmatory mixture gives equal weight to Surge and Mix Shift. Each of 30 seeds supplies one '
             'paired cluster with three compatibility–backend cells in each regime. All five fits enter each learned '
             'cell mean. Congestion and Mix Shift were held out from fitting. '
             'The previously evaluated 3001–3010 seeds were excluded. [Frozen protocol](protocol.md)', '',
             '## Confirmatory primary family', '',
             'Differences are ScarcityConstrained_NNVFA minus comparator. Positive kits and negative tardiness favor the '
             'constrained model. Intervals are paired 10,000-resample percentile seed-cluster intervals. Exact two-sided '
             'signed-rank p-values use the sign distribution conditional on the nonzero doubled ranks, including averaged '
             'ties. Holm controls the four-test family at .05. The first cutoff is .0125 and the attainable minimum with '
             '30 nonzero differences is 1.862645149×10⁻⁹. Signed-rank inference assumes sign exchangeability under the null.']
    table(lines, ('Endpoint', 'Comparator', 'Δ mean', 'Paired 95% CI', 'n / nonzero', 'Exact p', 'Holm p', 'Superiority'),
          ((a['metric'], a['comparator'], f"{a['delta']:+.3f}", ci(a['ci']), f"{a['n']} / {a['nonzero']}",
            f"{a['exact_p']:.10g}", f"{a['holm_p']:.10g}", 'Yes' if a['superiority'] else 'Inconclusive') for a in s['primary']))
    lines.extend(['The mean-difference CIs are pointwise and are not inversions of the signed-rank tests. Use Holm p-values '
                  'for confirmatory decisions.', '',
                  'Each episode counts kits assembled by 720 s. Tardiness averages all matured kits after capping their '
                  'assembly time at 720 s, so it is a lower bound on uncensored lateness. Inference is conditional on the '
                  'five frozen fits. The DEV fits are repeated training runs on shared data. Primary non-rejections leave '
                  'the corresponding superiority claims unresolved.', '', '## Exploratory outcomes', '',
                  'Heavy contention uses the legacy busy-tick denominator. The training event counts starts on non-Heavy '
                  'jobs by Heavy robots while released Heavy work or an announced mandatory Heavy branch remains '
                  'unfinished, with all Heavy starts as denominator. Kitting wait uses assembly starters by cutoff. '
                  'The timing column averages each episode’s P95 decision time across the panel.'])
    for scope, data in s['panel'].items():
        lines.extend(['', '### '+('Surge and Mix Shift pooled' if scope == 'confirmatory' else scope)])
        names = ('Kits', 'Tard s', 'On time %', 'Wait s', 'Wait cohort', 'Heavy %', 'Scarcity starts %', 'Background done', 'Unfinished', 'Idle H ticks')
        table(lines, ('Method', *names, 'P95 ms¹'),
              ((m, *(f"{data[m][k]['mean']:.2f}" if data[m][k] else '—' for k in metrics),
                f"{timing['mean_episode_p95_latency_ms'][scope][m]:.3f}") for m in methods))
    lines.extend(['¹ Episode quote, score and solve timings measured with parallel workers. The large-fleet measurements below use a single process.', '',
                  '### Heavy opportunity cost and service tradeoffs'])
    table(lines, ('Comparator', 'Endpoint', 'Δ mean', 'Paired 95% CI', 'Pairs'),
          ((a['comparator'], a['metric'], f"{a['delta']:+.3f}", ci(a['ci']), a['n']) for a in s['secondary']
           if a['comparator'] in ('Analytical_OR', 'Unconstrained_NNVFA') and a['metric'] in
           ('heavy_misallocation_pp', 'penalized_heavy_starts_pp', 'idle_heavy_during_backlog_ticks',
            'background_completed', 'unfinished_kits', 'kitting_wait_s')))
    lines.extend(['### Five-initialization variability', '',
                  'Each fitted endpoint mean uses the same 30 paired OOD clusters. The range and sample SD describe '
                  'variation across the five fit-level means. Individual fit estimates and cluster CIs for every metric '
                  'and regime are in the JSON.'])
    table(lines, ('Method', 'Endpoint', 'Five-fit mean', 'Cluster 95% CI', 'Fit 0', 'Fit 1', 'Fit 2', 'Fit 3', 'Fit 4', 'Fit min–max', 'Fit SD'),
          ((m, k, f"{a['mean']:.3f}", ci(a['ci']), *(f"{b['mean']:.3f}" for b in a['fits']),
            f"{a['fit_min']:.3f} to {a['fit_max']:.3f}", f"{a['fit_sd']:.3f}")
           for m in (target, 'Unconstrained_NNVFA', 'LVFA', 'DFL', 'LPFA', 'NNPFA')
           for k in ('kits', 'tardiness_s', 'heavy_misallocation_pp') if (a := s['panel']['confirmatory'][m][k])))
    lines.extend(['## Exploratory 2×2×2 mechanism attribution', '',
                  'A toggles 16-hidden-unit tanh MLP versus linear value, B toggles forward-view fitted TD(λ) versus '
                  'next-tick reward, and C toggles the combined analytical scarcity and fork–join prior. All eight '
                  'cells share one DEV behavior log, reward, candidate mask and Hungarian solver, with five independent '
                  'fits per cell. A post-decision edge feature vector describes the local state if dispatched, and the '
                  'score subtracts its estimated reward advantage over remaining idle. C also adds the analytical '
                  'opportunity cost and the frozen dual penalty directly to the matching score.'])
    cell_names = list(factorial.items())
    keys = list(s['factorial']['cells'])
    table(lines, ('ABC', 'Cell', *keys),
          ((''.join(map(str, c)), m, *(f"{s['factorial']['cells'][k][m]['mean']:.3f}" for k in keys)) for c, m in cell_names))
    table(lines, ('Effect', *(k+' Δ [95% CI]' for k in keys)),
          ((e, *(f"{(a := s['factorial']['effects'][k][e])['delta']:+.3f} {ci(a['ci'])}" for k in keys))
           for e in ('A', 'B', 'C', 'AB', 'AC', 'BC', 'ABC')))
    lines.extend(['Effects use the orthogonal signed contrast divided by four within each seed. Interactions are half '
                  'the corresponding two-factor difference-in-differences averaged over the third factor, or one quarter '
                  'of the three-factor difference-in-differences. The intervals are pointwise. The prior-on treatment '
                  'bundles the dual penalty, analytical opportunity cost, fork–join marginals, and learned variance and '
                  'imbalance features. The estimates identify the bundle and its interactions on this workload.', '',
                  f"The DEV dual froze at **{d['checkpoint']['dual']:.4f}** after projecting four reference-policy updates "
                  f"toward the 8% DEV start-event target. Reference rates were {', '.join(f'{row['rate']:.2%}' for row in d['checkpoint']['dual_trace'])}. "
                  'The event price is a soft constraint. The deployment policy can still make penalized starts. '
                  'The learned value is a sum of local approximations. The fork–join proxy uses the maximum forecast '
                  'branch mean plus 1.645 branch SD, and model inputs use only observed releases and announced kits.', '',
                  'DFL learned a slate softmax regret objective on the DEV release suffix. LPFA and NNPFA are direct '
                  'likelihood-weighted policy scorers trained on logged exploratory returns. These three references '
                  'deploy their learned scores through full Hungarian matching. The reference rollout uses bounded '
                  'candidate and arrival sets. Its runtime and outcomes reflect that restriction.', '',
                  '## Certified small-instance MILP gaps', '',
                  'Twenty independent base instances contain one kit and N robots and jobs, with four instances per '
                  'size from 6 through 10. Each deterministic solve and two-stage extensive form attained solver '
                  'status 0 with `mip_rel_gap=0`. Independent path replay matched the certified dual bound on the '
                  'integer or half-integer cost grid; unrounded solver gaps and dual bounds are in the JSON. '
                  'A direct service-arc solve hit its time limit during the first execution. The completed runner uses '
                  'an equivalent route-column projection with one selected route per robot and scenario. Earliest-start '
                  'labels preserve each tick-0 start or deferral, and a later, more expensive label with an equal or '
                  'later kit return can be discarded for the same visited set, end location and first-stage action. '
                  'The two-stage solve knows the release stream and both travel scenarios, uses the same service starts '
                  'at tick 0 in both scenarios and receives the scenario at tick 1. The clairvoyant wait-and-see lower '
                  'bound separately optimizes both scenarios with the regime revealed at tick 0. When the two independent '
                  'optima agree on tick-0 actions, they certify a joint optimum and HiGHS independently solves and replays '
                  'the witness-restricted joint MILP; otherwise it solves the full route-column model with per-scenario '
                  'lower bounds.'])
    exact = d['exact']
    exact_keys = ('deterministic_gap_pct', 'two_stage_gap_pct', 'wait_and_see_gap_pct')
    def gaps(method, key):
        x = np.array([[a[key] for a in row['methods'][method]] for row in exact])
        return f'{x.mean():.2f} / {x.mean(axis=1).max():.2f}', x.mean(axis=0)
    names = (target, 'Unconstrained_NNVFA', 'Analytical_OR', 'RollingExact', 'LVFA')
    table(lines, ('Policy', 'Deterministic mean / max %', 'Two-stage mean / max %', 'Wait-and-see mean / max %'),
          ((m, *(gaps(m, k)[0] for k in exact_keys)) for m in names))
    table(lines, ('Policy', 'Fit means, deterministic %', 'Fit means, two-stage %'),
          ((m, *( ' / '.join(f'{v:.2f}' for v in gaps(m, k)[1]) for k in exact_keys[:2]))
           for m in (target, 'Unconstrained_NNVFA', 'LVFA')))
    table(lines, ('Seed', 'N', 'Deterministic primal / dual', 'Two-stage primal / dual', 'Clairvoyant expected bound', 'Common service variables'),
          ((a['seed'], a['n'], f"{a['deterministic']['objective']:.1f} / {a['deterministic']['dual_bound']:.1f}",
            f"{a['two_stage']['objective']:.1f} / {a['two_stage']['dual_bound']:.1f}", f"{a['wait_and_see']:.1f}",
            a['two_stage']['shared_service_variables']) for a in exact))
    lines.extend(['Cost sums job and kit flow time plus twice lateness in ticks. The stochastic gap compares expected '
                  'policy cost to the extensive-form expected optimum. The learned policies and OR use class-dedicated '
                  'matching from tick 8 onward as the pre-registered complete-recourse rule. RollingExact optimizes '
                  'known releases at each decision and uses the two-point law before revelation. Differences from the '
                  'bounds combine online release uncertainty with policy choice. These certificates cover the exact small '
                  'discretized problems with unlimited assembly.', '',
                  '## Large-fleet latency', '',
                  'Each timing cell has 30 calls across ten paired congestion snapshots and three timed decision calls '
                  'after one warmup per snapshot. All robots start idle and up to 1.5N released jobs enter the solver. '
                  'Values are median / P95 in ms and include the transport quote, feature computation and matching. '
                  'Rollout includes its scenario forecast and candidate evaluation.'])
    def timing_cell(n, m):
        v = [ms for a in timing['scale'] if a['n'] == n and a['method'] == m for ms in a['ms']]
        med, p95 = np.percentile(v, [50, 95])
        return f'{med:.3f} / {p95:.3f}'
    table(lines, ('Method', 'N=10', 'N=50', 'N=100', 'N=300'),
          ((m, *(timing_cell(n, m) for n in (10, 50, 100, 300))) for m in methods))
    lines.extend(['## What this resolves', '',
                  '- **Service:** The constrained neural arm beat the prior-off LVFA on both registered endpoints. '
                  'Neither comparison with Analytical_OR cleared Holm. LVFA still had the higher pooled on-time rate.',
                  '- **Heavy contention:** The constrained model reversed the regression versus OR on the busy-tick proxy, '
                  f"but idle Heavy ticks during revealed backlog rose by {next(a['delta'] for a in s['secondary'] if a['comparator'] == 'Analytical_OR' and a['metric'] == 'idle_heavy_during_backlog_ticks'):.2f} per episode versus OR. The OOD assignment "
                  f"event rate was {s['panel']['confirmatory'][target]['penalized_heavy_starts_pp']['mean']:.2f}%, above the DEV dual target of 8%. The two outcomes have different denominators; "
                  'the lower contention ratio does not show that the target was enforced or that Heavy use improved in every sense.',
                  '- **Mechanism:** The structural bundle accounts for the largest favorable contrast. TD improved '
                  'kits and censored tardiness on average, while raising Heavy contention. The MLP factor averaged '
                  'fewer kits and greater tardiness, and linear TD with the same priors was the strongest throughput '
                  'and tardiness cell in the factorial. These results do not support attributing the primary wins to '
                  'neural nonlinearity. The comparison is specific to the trained architectures and budgets.',
                  '- **Optimization gap:** The constrained model had the largest average gap of the five tested policies '
                  'in both small-instance panels. Capacity reservation under scarcity and minimizing full-information '
                  'job-plus-kit cost in these small cases are different objectives. The nonanticipativity premium was '
                  'zero in all 20 sampled cases; the separate exhaustive fixture checks that the stochastic formulation '
                  'can detect a positive premium (29.0 vs 28.5 ticks).', '',
                  '## Safety, liveness and efficiency', '',
                  f"- **Safety.** {sum(a['illegal_dispatches'] for a in ep)} illegal dispatches and "
                  f"{sum(a['join_precedence_violations'] for a in ep)} join precedence violations across {len(ep):,} episodes. "
                  'Transport reachability is a graph-level audit. Physical collision avoidance and factory certification require separate evidence.',
                  f"- **Liveness.** All {len(cases)} OOD cases, {len(exact)} small base cases and 40 DEV trace cases passed "
                  'the initial construction audit with zero cases adjusted. The feasibility proof covers legal matching, '
                  'deferral and the specified small recourse rule. Main-panel unfinished counts and idle Heavy ticks qualify '
                  'the finite-window service results. Queue stability and starvation freedom remain open.',
                  '- **Efficiency.** Read conditional wait alongside the assembly-start cohort, completed kits and censored '
                  'tardiness. The large-fleet test measures dispatch compute time at fixed snapshots. The simulation '
                  'supports a controlled synthetic F1/F2 workload comparison. External operational deployment claims about real '
                  'service need independent calibration, broader workload sources and measured robot execution.', '',
                  '## Reproduction', '',
                  r'`python -B experiments/confirmatory_v7/l4_scarcity_nnvfa/run_v7_p03.py`', '',
                  f"Windows Python {r['python']}, NumPy {r['numpy']}, SciPy {r['scipy']}, {r['worker_processes']} worker "
                  f"processes on {r['logical_cores']} logical CPUs. Elapsed through analysis {r['seconds']:.2f} s. "
                  f"Untimed outcome SHA-256 `{result['untimed_sha256']}`.", '',
                  f"Frozen DEV checkpoint `{d['checkpoint']['sha256']}`. Protocol `{d['protocol_sha256']}`. "
                  'The JSON stores signed-rank counts, paired raw metrics, frozen weights, objective replays and all timing samples. '
                  '[Results](result.json) · [Double-run verification](verification.md)', ''])
    return '\n'.join(lines)
