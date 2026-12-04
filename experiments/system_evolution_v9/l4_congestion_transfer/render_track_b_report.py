"""Render the Track B report from the verified experiment payload."""


def effect(row):
    lo, hi = row['ci95']
    return f"{row['mean']:+.2f} [{lo:+.2f}, {hi:+.2f}]"


def render(r, path):
    table = r['arms']
    h = r['hypotheses']
    bg = r['background_floor']
    ver = r['verification']
    supported = [key for key, row in h.items() if row['supported']]
    confirm = h['H1']['supported'] and h['H2']['supported'] and bg['supported']
    bg_text = 'cleared' if bg['supported'] else 'did not clear'
    transfer = 'met' if confirm else 'did not meet'
    lines = ['# P03 Track B · Congestion-aware dispatch in RF-MARS', '',
             f"**The full CA policy {transfer} the registered workshop-transfer criterion.** "
             f"Supported hypotheses were {', '.join(supported) or 'none'} ({len(supported)}/4). "
             f"The total background floor {bg_text} the registered zero-task margin, "
             f"with a paired difference of **{effect(bg)} tasks/day**.", '',
             '## Operating regime and controls', '',
             'Each day offers 112 wagons in eight waves and 780 background moves. The fleet has six Heavy, '
             '16 Medium and 12 Light AGVs. The two bays per stage have 1.5× nominal service rate. All arms share '
             'the Workshop-E routes, four-branch DAG, DETA, delay marks, closures, and day boundary. The original '
             'v8 workshop adapter is the zero-shot comparator. The historical v8 panel reported a loss of 0.64 '
             'wagons/day under zero-shot transfer, in a workload where the DETA analytical arm could finish 96/96. '
             'Here the baseline leaves room for a dispatch gain.', '',
             '## Blind confirmation, 8101–8130', '',
             '| Test | Comparator | Endpoint | Mean difference [95% CI] | Nonzero days | Exact p | Holm p | Supported |',
             '|---|---|---|---:|---:|---:|---:|---|']
    for key, row in h.items():
        lines.append(f"| {key} | {row['against']} | {row['metric']} | {effect(row)} | {row['n_nonzero']}/30 | "
                     f"{row['p_exact']:.5g} | {row['p_holm']:.5g} | {'Yes' if row['supported'] else 'No'} |")
    lines += ['', 'Five-fit means enter the paired differences within each seed. The 10,000-resample paired '
              'intervals are pointwise. Compliance includes releases with 3 h of available observation time. '
              'H4 masks the shadow term in both scoring passes and the feature vector with the checkpoints held fixed.', '',
              '| Policy | Wagons/day | Demand % | ≤3 h % | Background/day | Heavy background/day | Heavy misallocation % | Kitting min | P95 h |',
              '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    kpi = ('wagons', 'completion_pp', 'compliance_pp', 'background', 'heavy_background',
           'heavy_misallocation_pp', 'kitting_min', 'p95_h')
    for arm, row in table.items():
        lines.append('| ' + ' | '.join([arm, *(f"{row[k]['mean']:.2f}" for k in kpi)]) + ' |')
    lines += ['', 'Heavy misallocation counts non-Heavy starts on Heavy robots when revealed or announced Heavy '
              'work exists. Kitting wait is from first return to assembly start among observed assembly starts. '
              'P95 uses finished wagons only. The finite-day WIP accounting below includes unfinished wagons.', '',
              '| Policy | Heavy occupied % | Assembly busy % | WIP (wagons) | Boundary WIP term | Reverse wait min | Pending background/day |',
              '|---|---:|---:|---:|---:|---:|---:|']
    for arm, row in table.items():
        more = ('heavy_occupied_pp','assembly_busy_pp','wip','boundary_wip','reverse_queue_min','background_pending')
        lines.append('| ' + ' | '.join([arm, *(f"{row[k]['mean']:.2f}" for k in more)]) + ' |')
    lines += ['', '## Paired monitors and initialization sensitivity', '',
              '| Full CA minus comparator | Background/day | Heavy background/day | Heavy misallocation pp | Kitting min | P95 h | Wagons/day | Compliance pp |',
              '|---|---:|---:|---:|---:|---:|---:|---:|']
    for arm, row in r['paired_monitors'].items():
        cols = ('background','heavy_background','heavy_misallocation_pp','kitting_min','p95_h','wagons','compliance_pp')
        lines.append('| ' + ' | '.join([arm, *(effect(row[k]) for k in cols)]) + ' |')
    lines += ['', 'The coupled analytical control uses the new search and analytical costs with zero learned '
              'continuation. Its paired contrasts are descriptive and show the incremental effect of the fitted term. '
              'The Heavy background row is a separate diagnostic with no registered margin.', '',
              '| Policy | Wagons/day SD | Compliance pp SD | Background/day SD | Heavy background/day SD | Kitting min SD | P95 h SD |',
              '|---|---:|---:|---:|---:|---:|---:|']
    for arm in ('CA_SG_LADP_Meso','CA_SG_LADP_NoMeso'):
        cols = ('wagons','compliance_pp','background','heavy_background','kitting_min','p95_h')
        lines.append('| ' + ' | '.join([arm, *(f"{table[arm][k]['fit_mean_sd']:.3f}" for k in cols)]) + ' |')
    dev = r['dev']
    lines += ['', '## DEV floor, audits and replay', '',
              f"DEV Analytical OR averaged {dev['analytical_OR'][0]:.2f} wagons/day, "
              f"{dev['analytical_OR'][1]:.2f}% compliance and {dev['analytical_OR'][2]:.2f} background tasks/day. "
              f"The training multiplier was {dev['training_floor']:g}. The deployment multiplier selected by the "
              f"four-task DEV reserve was **{dev['lambda_bg']:g}**.", '',
              '| Candidate multiplier | Wagon/day | Compliance % | Background Δ/day vs OR | Heavy background/day |',
              '|---|---:|---:|---:|---:|']
    for row in dev['floor_grid']:
        lines.append(f"| {row['dual']:g} | {row['kpis'][0]:.2f} | {row['kpis'][1]:.2f} | "
                     f"{row['bg_delta']:+.2f} | {row['kpis'][3]:.2f} |")
    totals = {key: sum(row[key] for row in r['audits'].values()) for key in next(iter(r['audits'].values()))}
    lines += ['', 'Audited totals were ' + ', '.join(f'{v} {k.replace("_", " ")}' for k, v in totals.items()) +
              f". The route adapter passed {r['schema_contract_checks']:,} receipt and schema checks per build. "
              'Every day reconciled the discrete WIP integral with observed completed and censored residence times.', '',
              f"Two clean builds reproduced the DEV checkpoint and {len(r['rows'])} OOD day-arm-fit runs per pass "
              f"in {ver['total_s']:.2f} s total. Untimed SHA-256 `{ver['untimed_sha256']}`. "
              f"Protocol SHA-256 `{r['registration']['protocol_sha256']}`. "
              f"Checkpoint SHA-256 `{r['registration']['checkpoint_sha256']}`.", '',
              'The toll is the gradient of a convex booking potential over two offset grids. It prices committed '
              'reservations via route footprints under a shared snapshot. Temporal admission rechecks each commit. '
              'A local congestion price can change who enters a corridor without reducing end-to-end kitting delay. '
              'The reported audits and performance apply to modeled F1/F2 execution.', '',
              '[Frozen protocol](protocol.md) · [Registration](registration.json) · [Verified results](result.json) · '
              '[DEV checkpoints](ca_sg_ladp_dev_weights.json)', '']
    path.write_text('\n'.join(lines), encoding='utf-8')
