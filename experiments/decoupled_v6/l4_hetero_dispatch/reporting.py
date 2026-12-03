"""Generate the standalone P03 report directly from the frozen experiment record."""
from collections import Counter

from l4_core import METHODS, REGIMES

METRICS=('throughput','on_time_pp','tardiness_s','kitting_wait_s','heavy_misallocation_pp')
SHORT=dict(zip(METHODS,('Nearest','EDF','OR','DFL','LVFA','NNVFA','LPFA','NNPFA','Rollout','Hindsight')))
AB={'OR_NoScarcity':'No scarcity','OR_NoJoin':'No join value','ModelBased_FixedWeight':'Fixed weight','ModelBased_NoFuture':'No future'}


def f(x,d=2):
    return '—' if x is None else f'{x:.{d}f}'


def tbl(lines,header,rows):
    lines.extend(['','| '+' | '.join(header)+' |','|'+'---|'*len(header)])
    lines.extend('| '+' | '.join(map(str,r))+' |' for r in rows)
    lines.append('')


def effect_table(lines,tests):
    tbl(lines,('Scope','Policy − reference','Metric','Δ mean','paired 95% CI','n','Exact p','Holm p'),[
        (s['scope'],' − '.join(SHORT.get(n,AB.get(n,n)) for n in s['contrast']),s['metric'],f(s['delta'],3),
         '—' if s['ci'] is None else '['+', '.join(f(x,3) for x in s['ci'])+']',s['n'],f(s['p'],4),f(s.get('holm_p'),4)) for s in tests])


def report(data):
    meta=data['meta']; eps=data['episodes']; summary=data['summary']; stats=data['stats']
    main=[r for r in eps if r['method'] in METHODS]
    violations=sum(r['feasibility_violations'] for r in eps)
    headline=[]
    for r,record in summary['regimes'].items():
        win=record['best_online_means']
        headline.append((r,*('/'.join(SHORT[m] for m in win[k]) or '—' for k in METRICS)))
    lines=['# P03 | Scarcity-aware and learning-augmented online dispatch with four-branch kitting','',
           f"Windows runner: {len(eps):,} OOD episode records ({len(main):,} main + {len(eps)-len(main):,} ablation), "
           f"{len(data['small'])} full-information MILPs, {len(data['scaling'])} scaling rows. "
           f"Elapsed through analysis: **{meta['elapsed_through_analysis_s']:.2f} s**. "
           f"Python {meta['python']}, NumPy {meta['numpy']}, SciPy {meta['scipy']}; {meta['workers']} workers / {meta['cores']} logical CPUs. "
           f"DEV checkpoint `{meta['freeze_sha256']}`. See [the originality addendum](originality_addendum.md).",'',
           f"Untimed outcome SHA-256: `{meta['untimed_sha256']}`. "
           + ('Matched a second independent execution with the same code hashes.' if meta.get('repeat_verified') else 'No same-code rerun recorded yet.'), '',
           '## Result in one table','',
           '**Best observed mean among online methods**, not a significance claim. Higher throughput and on-time rate are better; the other three columns are minimized. Metrics can favor different policies.']
    header=('Regime','Kit throughput','On time','Censored tardiness','Kitting wait','Heavy misallocation')
    tbl(lines,header,headline)
    for scope, record in [('Pooled',summary['pooled']),*summary['regimes'].items()]:
        lines += [f'### {scope} marginal means']
        tbl(lines,('Policy','Kits','On time %','Tardiness s','Kitting wait s','Heavy %','Unfinished kits','Background moved','Idle H·ticks when H queued'),[
            (SHORT[m],*(f(s[k]) for k in (*METRICS,'unfinished_kits','background_completed','idle_heavy_during_backlog_ticks')))
            for m,s in record['means'].items()])
    lines += ['## Is scarcity actually binding?','',
              'Below, the spread is the max minus min across the nine online policy means in a regime. A nonzero spread refutes complete KPI saturation but does not establish statistical separation or distinguish every pair. The zero-spread count is computed over the 18 factorial cells per regime. Heavy contention is undefined for the homogeneous control.']
    spread=[]
    for r,d in summary['regimes'].items():
        for key in METRICS:
            vals=[d['means'][p][key] for p in METHODS[:-1] if d['means'][p][key] is not None]
            ties=0; cells=0
            for c in summary['cells']:
                if c['cell'][0]!=r or not c['best_online_means'][key]: continue
                cells+=1; ties+=len(c['best_online_means'][key])==9
            spread.append((r,key,f(max(vals)-min(vals),3),f'{ties}/{cells}'))
    tbl(lines,('Regime','Metric','Mean spread','All-online ties / applicable cells'),spread)
    lines += ['## Paired inference and ablations','',
              'Primary family: eight contrasts against EDF and six against OR across five KPIs. Regime contrasts are a separately corrected exploratory family. Mechanism comparisons are a separate exploratory family (heterogeneous / nested / stochastic, all regimes). Pair rows by seed; average common applicable cells within each seed before inference. Bootstrap 10,000 paired seed-cluster resamples; intervals are unadjusted percentile intervals. Exact signed-rank uses average ties and exhaustively flips nonzero paired ranks; tests use Holm–Bonferroni. If either method has no observed waiting cohort in a cell, that paired cell is omitted for waiting only. Algorithmic winners are not used to select tests. Full seed-differences and tests are in `result.json`.']
    for family,tt in stats.items():
        valid=[s for s in tt if s['p'] is not None]; rejected=[s for s in valid if s['holm_p']<.05]
        pmin=2**(1-len(meta['ood']))
        lines += [f"- **{family}**: {len(rejected)} / {len(valid)} Holm rejections. With ten seeds the smallest possible two-sided exact p is {pmin:.6f}; first Holm threshold is {(.05/len(valid)):.6f}."]
    lines += ['', 'Non-rejection with ten seed clusters is not evidence of equivalence. A method can rank first on wait by finishing fewer challenging kits; compare its throughput, the wait cohort size and the right-censored tardiness before interpreting the rank.', '',
              '### Pooled contrasts against analytical OR']
    effect_table(lines,[x for x in stats['primary'] if x['contrast'][1]==METHODS[2]])
    lines += ['### Mechanism contrasts (full minus ablated)']
    effect_table(lines,stats['ablation_exploratory'])
    p=summary['pooled']['means']; surge=summary['regimes']['Surge']['means']
    dfl,dor,lv,nn,roll,hind=(p[METHODS[j]] for j in (3,2,4,5,8,9))
    tests={tuple(x['contrast'])+(x['metric'],):x for x in stats['primary']}
    nt=tests[(METHODS[5],METHODS[2],'throughput')]
    ntard=tests[(METHODS[5],METHODS[2],'tardiness_s')]
    scarcity=next(x for x in stats['ablation_exploratory'] if x['contrast'][1]=='OR_NoScarcity' and x['metric']=='heavy_misallocation_pp')
    lines += ['### What failed, and where','',
              f"- **DFL:** DEV surrogate regret fell, yet pooled OOD it completed {f(dfl['throughput'])} kits against OR’s {f(dor['throughput'])}, with {f(dfl['on_time_pp'])}% versus {f(dor['on_time_pp'])}% on time. It moved {f(dfl['background_completed'])} background jobs versus {f(dor['background_completed'])}. The objective and slate-to-Hungarian deployment shift are plausible explanations for the service mix, not isolated causal results.",
              f"- **Value methods:** NNVFA − OR throughput was {f(nt['delta'],3)} kits (unadjusted paired 95% CI [{f(nt['ci'][0],3)}, {f(nt['ci'][1],3)}]), and tardiness changed by {f(ntard['delta'],2)} s. The tradeoff was Heavy contention: {f(dor['heavy_misallocation_pp'])}% for OR, {f(nn['heavy_misallocation_pp'])}% for NNVFA and {f(lv['heavy_misallocation_pp'])}% for LVFA. Neither value arm wins all metrics.",
              f"- **Policy methods:** Surge LPFA and NNPFA left {f(surge[METHODS[6]]['unfinished_kits'])} and {f(surge[METHODS[7]]['unfinished_kits'])} kits unfinished, versus {f(surge[METHODS[2]]['unfinished_kits'])} for OR. Their Heavy contention was {f(surge[METHODS[6]]['heavy_misallocation_pp'])}% and {f(surge[METHODS[7]]['heavy_misallocation_pp'])}%, versus {f(surge[METHODS[2]]['heavy_misallocation_pp'])}% for OR. They also accumulated more Heavy robot-idle ticks with Heavy jobs in the queue. The learned scoring/hold balance did not translate into service gains under this surge.",
              f"- **Lookahead:** Rollout completed {f(roll['throughput'])} kits pooled and the realized-release lookahead completed {f(hind['throughput'])}, against OR’s {f(dor['throughput'])}. True release information did not turn the restricted slate and approximate rollout into a reliable performance bound. Turning off forecasts or confidence adaptation produced no Holm-resolved effect in their tested slice. Forecast quality alone therefore should not be blamed for the full shortfall.",
              f"- **Scarcity/joins:** In the nested stochastic slice, keeping the scarcity term reduced Heavy contention by {f(-scarcity['delta'])} percentage points (Holm p={f(scarcity['holm_p'],4)}), without a resolved throughput or deadline gain. The fork–join edge-local marginal can be inaccurate when several siblings dispatch together; the join-term ablation did not clear Holm correction.", '',
              '## Factor robustness and descriptive winners','',
              'All 54 cells contain all ten seeds and all ten main arms. In the homogeneous control all robots have identical speed and capabilities; its three matrix labels are duplicate controls by construction. This gives equal total weight to the two fleet settings and avoids pretending the three matrix labels are different in the homogeneous fleet. Heavy metrics use the heterogeneous cells only. Compare sample means; 54-cell ranks carry no significance claim.']
    tbl(lines,('Regime','Fleet','Compatibility','Transport','Throughput','On time','Tardiness','Wait','Heavy'),[
        (*d['cell'],*('/'.join(SHORT[m] for m in d['best_online_means'][k]) or '—' for k in METRICS)) for d in summary['cells']])
    lines += ['## Fork–join queue and Jensen gap','',
              'Let Tᵢₖ be return time relative to kit i release. Let Jᵢ = maxₖ Tᵢₖ and Sᵢ be its assembly start. The join occupies no assembler before Jᵢ. FIFO allocates the first free assembler, breaking simultaneous joins by kit ID; service is 20 s. The observed wait identity is `S − min(T) = [max(T) − min(T)] + [S − max(T)]`, i.e. sibling synchronization plus assembly queueing. Over identical finite cohorts, `E[J] = max(E[Tₖ]) + Jensen gap`. The mean-only sibling spread is `max(E[Tₖ]) − min(E[Tₖ])`; synchronization additionally includes the upper and lower extremum gaps. These are arithmetic identities, not real-factory predictions.', '',
              'The marginal-only reconstructions hold each observed branch histogram fixed. Independently permuting kit labels (24 replicates) removes pairing in expectation; sorting all four branches together gives comonotone coupling. Because `P(max T ≤ x)=P(all Tₖ≤x)≤minₖ Fₖ(x)`, the comonotone maximum is stochastically smallest for fixed finite marginals; it also minimizes the observed range in expectation because it maximizes the minimum. The equal-means sensitivity translates each branch to the largest mean while preserving centered observations: this is distinct from changing variance or correlation. None of these is a causal intervention on queues or a rerun of the dispatch policy. Branch mix, common shocks, and queueing jointly affect observed correlation.', '',
              'Table shows analytical OR by regime and transport (heterogeneous nested control). Pooled per-episode Jensen mean and conditional moments are not a global Jensen gap. Branch covariance/correlation matrices, individual variances, paired/unpaired diagnostics, and episode cohort sizes are saved for every arm.']
    tbl(lines,('Regime','Transport','Cohort n','E max s','max E s','Jensen s','Mean ρ','Independent gap s','Comonotone gap s','Equal means gap s','Sync s','Assembly queue s'),[
        (c['cell'][0],c['cell'][3],*(f(c['means'][METHODS[2]][k]) for k in ('n','join_s','max_branch_mean_s','jensen_gap_s',
        'mean_offdiag_corr','independent_jensen_s','comonotone_jensen_s','equalized_branch_means_jensen_s','synchronization_s','assembly_queue_s')))
        for c in summary['cells'] if c['cell'][1:3]==('Heterogeneous','Strict Nested')])
    tbl(lines,('Regime','Transport','Branch variances (s²)','Mean-only spread s','Lower gap s','Independent sync s','Comonotone sync s','Half-dispersion gap s'),[
        (c['cell'][0],c['cell'][3],', '.join(f(x,0) for x in c['means'][METHODS[2]]['avg_branch_variances_s2']),
         *(f(c['means'][METHODS[2]][k]) for k in ('mean_only_spread_s','lower_extremum_gap_s',
              'independent_sync_s','comonotone_sync_s','half_dispersion_jensen_s')))
        for c in summary['cells'] if c['cell'][1:3]==('Heterogeneous','Strict Nested')])
    g=next(c['means'][METHODS[2]] for c in summary['cells'] if c['cell']==('Surge','Heterogeneous','Strict Nested','Congestion'))
    lines += [f"In the congested nested surge cell, synchronization averaged **{f(g['synchronization_s'])} s** and assembly queueing **{f(g['assembly_queue_s'])} s**. The observed Jensen gap was **{f(g['jensen_gap_s'])} s**, versus **{f(g['independent_jensen_s'])} s** under independent pairing and **{f(g['half_dispersion_jensen_s'])} s** after halving each branch’s centered deviations (quartering variances while keeping means and correlations fixed). This separates a dependence diagnostic from a dispersion diagnostic on the same selected cohort. It does not identify causal mediation or extrapolate to the unobserved returns of unfinished kits.", '']
    lines += ['## Certified small-instance gap','',
              'The small reference uses 6–10 robots **and** 6–10 dynamically released jobs, including one kit, under deterministic travel and unlimited assembly. Every policy finishes all jobs in this panel. An independent two-robot, five-job exhaustive enumeration agrees with the MILP fixture. A time-expanded path network has a node per reachable robot/tick/location; charged binary service arcs perform a compatible pickup and delivery, and waiting/termination arcs carry residual flow. One unit of flow originates per robot and each job is covered once. Positive durations and flow conservation prevent overlapping services. Each kit end is constrained above every branch return plus assembly time. The minimized objective is the sum over jobs and kits of `completion − release + 2 max(0, completion − due)` in tick units. HiGHS (SciPy MILP) status, relative gap, dual bound, and evaluated path replay are saved. The rolling reference reoptimizes only then-known pending jobs and their revealed/committed kit siblings, executes starts at the current tick, and is re-solved after new information; it is not the optimal stochastic online policy. The hindsight rollout is not the MILP and may lose to online arms.', '',
              'Gap % is `100 × (policy cost / certified full-information cost − 1)`. This is exact for this discretization and instance class, not full-information optimality for congestion, stochastic travel, larger arrivals, or single-server assembly.']
    tbl(lines,('Policy','Mean gap %','Maximum gap %'),[(SHORT.get(m,m),f(s['mean_gap_pct']),f(s['max_gap_pct'])) for m,s in data['small_summary'].items()])
    tbl(lines,('Robots = jobs','Seed','Exact objective','Exact dual','Rolling gap %','Rolling exact solves'),[
        (r['robots'],r['seed'],f(r['full_information']['optimum']),f(r['full_information']['dual_bound']),
         f(r['gap_pct']['Rolling_Exact_Known']),r['rolling_calls']) for r in data['small']])
    lines += ['## Scaling: standalone latency stress snapshots','',
              'Eight-robot OOD episodes are the outcome benchmark. Scaling is a separate single-process latency microbenchmark, not an operating guarantee or a full episode at 300 robots. At n=10/50/100/300, all robots are idle at a fixed surge snapshot with up to 1.5n pending tasks and congestion enabled. Ten paired seeds, randomized method order, one warmup and three timed solves per seed. P95 across the 30 calls includes transport quoting, information updates, matching, and lookahead where applicable. It excludes simulator execution. Rollouts cap the known tail at 14 jobs and forecast at 14 (hindsight: 16), so fixed lookahead does not scale with the full future workload.']
    tbl(lines,('Policy',*map(str,data['scaling_p95_ms'])),[(SHORT[m],*(f(d[m],3) for d in data['scaling_p95_ms'].values())) for m in METHODS])
    lines += ['## Model, policies and training contract','',
              '- **Standalone boundary.** The only required backend method is `T(agent, origin, dest, t) → (eta_s, cost, feasible)` for a one-leg query at departure in seconds. The conformance suite checks scalar-only substitution end-to-end. Batch quotes and optional execution/state hooks are backend-owned; L4 does not inspect paths or corridors. The deterministic backend requires only a weighted directed graph. The stochastic backend adds mean-preserving lognormal noise to transit plus a separate positive dwell draw; shocks are keyed to task and leg across policies, with a common kit component. The congestion backend uses per-corridor instantaneous committed load, periodic pressure and quadratic delay/toll on fixed shortest paths. It is a mesoscopic abstraction, not a route reservation or collision model. Each match quotes deadheading and loaded legs; transport execution blocks the robot until dropoff.',
              '- **Workload.** Tick = 10 s, 720 s scoring horizon, 530 s nominal arrival window and the same absolute cutoff across policies. Kits form at outside release; four separately dispatched return-ready jobs represent completed upstream processes, with branch-specific lags and additional process delays in Mix Shift. The underlying staging/production line is abstracted, not simulated. Arrival intensities are per-tick Poisson, with more kits and background under the pulse t=16–39. Mix Shift changes H/M/L proportions from `(0.62,0.23,0.15)` to `(0.08,0.18,0.74)` at t=29 in the pulse; the other background mix is `(0.16,0.29,0.55)`. At n=8, H/M/L fleet counts are 2/3/3. Synthetic deadline and stress scales are not calibrated. The steady condition has stationary arrivals before the stop, not statistical stationarity of the finite queue.',
              '- **Common matching.** Every online policy and bounded hindsight use rectangular Hungarian matching with the same compatibility and reachability mask, idle columns, pending jobs and dispatch clock. Nearest ranks on deadhead with an age tie-break; EDF uses due slack plus dispatch duration/age. All actuate only released jobs. Only the exact small reference uses a different solver. The hindsight rollout reads only a capped fragment of the future release list; it does not reveal stochastic travel realizations.',
              '- **Analytical OR.** Adds a finite difference of the convex sum of squared normalized capability shortages, approximating one edge’s use of future valuable compatible capacity. It penalizes using a robot on a lower-class job when it can serve fewer-substitute higher-class demand. It subtracts an estimate of the change in the maximum completion forecast if this branch is deferred by 30 s, amplified when siblings are complete or the deadline is near. The finite difference is exact for the surrogate potential perturbation, not an exact dual price for this matching or a guarantee for joint decisions. The ablations remove only one term at a time.',
              '- **Counterfactual DFL.** On DEV OR states, hold the revealed state fixed, vary the joint matching, then resolve through the same deterministic forecast model with the recorded six-tick DEV release suffix. Each outcome is scored by task and kit completion cost. Fit a linear matching scorer by minimizing slate softmax expected decision regret (DAL-style finite candidate surrogate, not SPO+ and not regression on raw travel cost). At evaluation the edge scores are minimized by Hungarian assignment over all feasible pairs; this change from the training slate is an approximation.',
              '- **LVFA and NNVFA.** Exploratory simulated interaction produces discounted Monte Carlo continuation targets after each decision. Fit linear or 16-unit tanh postdecision value functions, with row-local features, shared return and additive assignment gains relative to idle. This is a separable approximation, not an exact fleet-level Bellman representation. Rollout tail reward charges backlog, expired work and incomplete joins; it is not the MILP objective. Inference uses the frozen value plus immediate base costs.',
              '- **LPFA and NNPFA.** Directly learn linear or 16-unit tanh action scores from sampled slate policies with likelihood-ratio policy gradients, repeated clipped-ratio updates and a time-bin reward baseline; no value critic is fitted. Evaluation translates the frozen edge logits into Hungarian scores with the same base cost. The training slate constraint, fixed basis, score clipping, single learning seed and frozen evaluation can all cause extrapolation failures.',
              '- **Model-based rollout.** Generate three marked scenarios (Heavy surge, Light surge, process delay) from an independent keyed sampler. Rank up to five distinct feasible heuristic matchings plus wait using a six-tick arrivals horizon and append/resolve with approximate available times, locations and completion times. Include active-kit finish loss and a bounded known backlog tail penalty. Discount only hypothetical request costs via closed-window nominal count overprediction; unresolved transport load and assembly are approximated. The delay scenario shifts releases and inflates hypothetical durations. Hindsight swaps in realized future-release rows, not future service draws. Neither arm reassigns committed started work, and neither reproduces the source hospital stack.',
              '- **Split.** DFL and all four RL models trained only on DEV 2001–2010, with no fit or model selection on OOD. DEV excludes the congestion backend and Mix Shift; its load levels, matrices and fleet types are varied. Parameter arrays are made read-only and the checkpoint is written before creating OOD instances. No sealed seed sets are used.',
              '- **Metrics.** Throughput is count of kits assembled by cutoff. On-time rate and cutoff-censored tardiness use all matured kits (here all arrivals); an unfinished kit contributes `max(0,cutoff−due)` as a lower bound. Wait is first return to assembly start among starters by cutoff, with its cohort count. Heavy misallocation is H-robot busy ticks spent on M/L while at least one revealed H job remains pending, divided by total H busy ticks. This is a contention proxy, not proof the individual assignment was avoidable; H backlog, idleness during backlog, and background completions are saved. It is intentionally undefined for homogeneous fleets.', '',
              '### Training diagnostics (in-sample, not policy-effectiveness tests)']
    tr=data['training']; d=tr[METHODS[3]]
    lines += [f"- DFL: {d['states']} states, {d['counterfactual_matchings']} candidate matchings; soft expected regret {f(d['pre_expected_regret'],4)} → {f(d['post_expected_regret'],4)}. This is not validation loss."]
    for m in METHODS[4:8]:
        r=tr[m]
        lines += [f"- {SHORT[m]}: {r['transitions']} decision transitions; exploratory dense mean reward in first/last train rounds {f(r['trace'][0]['exploratory_mean_reward'],4)} / {f(r['trace'][-1]['exploratory_mean_reward'],4)}. Train rounds are different workloads, so the two means are not a learning-curve estimate."]
    lines += ['', '## Failure modes, scope and submission decision','',
              f'- **Safety:** {violations} logical assignment violations in the OOD records, and asserted all-four precedence for assembly. No physical safety model. Transport `feasible` means reachable by the oracle at query time, not collision-free movement.',
              '- **Liveness:** finite windows expose unfinished jobs and undesirable queue delay. They do not prove queue stability, starvation freedom or eventual service in a persistent overload. Idle-during-backlog and unfinished counts qualify low Heavy contention and low conditional wait.',
              '- **Efficiency:** examine the on-time, censored tardiness, workload, wait-cohort and latency columns jointly. Mean-only efficiencies can reverse under stress, shifted mix or different backends. Do not credit small gap averages to a large stochastic fleet.',
              '- **Originality:** sampled adaptive rollout and scarcity-aware kitting overlap with checked prior work. Decoupled joint matching with a join-queue comparison and controlled OOD stress is a distinct benchmark design against the audited source, not proof of a new general method.',
              '- **Theoretical depth:** max/mean and FIFO decompositions, conditional coupling diagnostics, and certified small deterministic optima are useful but do not provide new stability bounds, a joint scarcity optimality theorem, or online competitive guarantees.',
              '- **Empirical effectiveness:** this is a synthetic F1 comparison. Seeds cluster correlated cells; one fit per learned arm and a single process/release generator limit inference. No F3 hospital/factory claim.',
              '- **Scope boundary:** synthetic F1 comparative benchmark; real-factory calibration and independent multi-fit replication remain open.', '',
              'Reproduce from the workspace with `python -B out\\plan_v6_papers\\p03_l4_hetero_dispatch\\run_p03_l4_study.py`. The script has no external workspace imports or online requirements. `result.json` contains all raw episode metrics, tables, fit diagnostics, exact solver certificates and paired statistics.']
    return '\n'.join(lines)+'\n'
