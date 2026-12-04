"""Render the P05 v9 report directly from the double-verified payload."""
from itertools import product


ARM_CODES = ('A', 'F', 'C', 'L', 'B')


def render(output):
    r, v = output['result'], output['verification']
    t, checks = r['theorem'], r['verification_checks']
    old, stream = r['preserved_summaries'], r['stream_summaries']
    lines = ['# P05 v9 headway separation', '',
             f"Pristine paired seeds {r['seed_ids'][0]}–{r['seed_ids'][-1]}. Two clean C++17 builds each ran "
             f"{len(r['episodes']) + len(r['stream_episodes']):,} episodes in {v['total_s']:.2f} s combined. "
             f"Untimed SHA-256 `{output['canonical_sha256']}` matched byte for byte. "
             f"The {checks['preserved_starts']} preserved starts, {checks['corner_witnesses']} corner witnesses "
             f"and {checks['recurring_starts']} Scene 6 starts passed with zero adjustments. The preserved ORCA "
             f"proposal audit compared {checks['shared_proposal_ticks']:,} common-state ticks "
             f"in {checks['shared_nominal_proposal_pairs']} pairs.", '',
             '## Frozen Holm family', '',
             '| Test | Adaptive | Comparator | Difference [paired 95% CI] | Exact p | Holm p | Adaptive audits / contract violations | Decision |',
             '|---|---:|---:|---:|---:|---:|---:|---|']
    descriptions = ('H1 audit vs L', 'H2 completion vs C', 'H3 band completion vs F', 'H4 band restricted mean vs F')
    for p, description in zip(r['primary'], descriptions, strict=True):
        unit = ' s' if p['label'] == 'H4' else ' pp'
        scale = 1 if unit == ' s' else 100
        arm_unit = ' s' if scale == 1 else '%'
        a, b = (scale * p[k] for k in ('adaptive_mean', 'comparator_mean'))
        lo, hi = (scale * value for value in p['ci95'])
        delta = p['delta'] * scale
        gate = f"{p['adaptive_audit_failures']} / {p['adaptive_protocol_violations']}"
        decision = 'Supported' if p['supported'] else 'Unsupported'
        lines.append(f"| {description} | {a:.2f}{arm_unit} | {b:.2f}{arm_unit} | "
                     f"{delta:+.2f}{unit} [{lo:+.2f}, {hi:+.2f}] | {p['p_exact']:.6g} | {p['p_holm']:.6g} | {gate} | {decision} |")
    lines += ['', 'One equally weighted contrast per seed. Exact signed-rank enumeration conditions on nonzero absolute midranks, with contrasts rounded to 12 decimals before tie handling. Intervals use 10,000 paired seed bootstrap draws. H4 charges unfinished requests through 120 s and includes waiting and traversal. H3 and H4 share requests and should be interpreted jointly.', '',
              '## Scene 6 recurring traffic', '',
              f"Theorem 2 gives open launch-window lengths `max(0, h − lag − T_cross)` with effective `T_cross = {t['effective_crossing_s']:.8f} s`. "
              f"The fresh and fixed thresholds are {t['fresh_threshold_s']:.8f} s and {t['fixed_threshold_s']:.8f} s. "
              f"The requested upper value {t['requested_upper_s']:.8f} s lies inside the exact band because the fixed screen includes 0.50 s nominal latency. "
              'Raw envelopes can be disjoint while blocked launch intervals overlap. The claimed starvation is exact for the exclusive block, bounded-speed reach family and identical crossing stroke. Outside the band, open windows establish feasibility with sufficient grid slack. They do not require equal finite-horizon service or waits.', '',
              '| h (s) | Adaptive fresh window (s) | Fixed fresh window (s) |', '|---:|---:|---:|']
    for w in t['widths']:
        lines.append(f"| {w['h_s']} | {w['fresh_s']:.4f} | {w['fixed_s']:.4f} |")
    lines += ['', 'Each entry is completed/180 requests · contact / unresolved episodes · restricted mean seconds. Each cell has 30 episodes per arm. A is adaptive, F is fixed, C is BranchOpt, L is legacy and B is bare ORCA.', '',
              '| h (s) | Duty (%) | A | F | C | L | B |', '|---:|---:|---:|---:|---:|---:|---:|']
    for h, d in product(t['tested_headway_s'], t['duty_pct']):
        cells = []
        for a in range(5):
            z = stream[f'{h}/{d}/{a}']
            cells.append(f"{z['completed']}/180 · {z['contacts']}/{z['unresolved']} · {z['restricted_mean_s']:.2f}")
        lines.append(f"| {h} | {d} | " + ' | '.join(cells) + ' |')
    lines += ['', '| Arm | Full grid completed | Contact / unresolved episodes | Min swept lower (mm) | Mean audited duration (s) | Loss / freeze ticks | Reservation / retention violations |',
              '|---|---:|---:|---:|---:|---:|---:|']
    for a, name in enumerate(r['methods']):
        z = stream[f'all/{a}']
        lines.append(f"| {name} | {z['completed']}/{z['tasks']} | {z['contacts']}/{z['unresolved']} | "
                     f"{z['min_swept_mm']:.2f} | {z['mean_audited_s']:.2f} | {z['missing_packets']}/{z['repeated_frames']} | "
                     f"{z['reservations']}/{z['retention_fail']} |")
    gate = stream['all/0']
    band = stream['band/0']
    lines += ['', f"Inside the registered band, adaptive issued {band['stale_launches']} crossings on stale captures "
              f"and executed {band['stale_reserved_holds']} reserved holds while captures were missing or frozen. "
              f"Across the grid, fixed issued {stream['all/1']['reservations'] - stream['all/1']['completed']} "
              'reservations that were still in flight at the closing grid point.']
    if gate['zero_event_upper_95'] is not None:
        lines += ['', f"The one-sided 95% upper bound for a seed with any adaptive Scene 6 audit failure is {100*gate['zero_event_upper_95']:.2f}% over {len(r['seed_ids'])} independent seed clusters."]
    lines += ['', 'Scene 6 isolates reservation loss in A vs F. C, L and B use native rolling commands. Their descriptive baseline outcomes include the effect of that decision interface. Every arm uses the shared swept-curve auditor primitives with the same geometry and resolution. Auditing terminates at first contact or unresolved interval. A nonpositive reported lower bound can coexist with a positive observed gap, so the endpoint uses the witness and unresolved flags.', '',
              '## Preserved nominal scenes and dropout anchor', '',
              '| Scene | A completion · audit | F | C | L | B |', '|---|---:|---:|---:|---:|---:|']
    for j, name in enumerate(r['scenes'][:5], 1):
        zz = [old[f'nominal/OOD/{j}/{a}'] for a in range(5)]
        lines.append(f'| {j}. {name} | ' + ' | '.join(f"{z['completed']}/{z['tasks']} · {z['audit_failures']}" for z in zz) + ' |')
    comparable = {(z['panel'], z['seed'], z['scene'], z['latency_s'], z['outage_s'], z['fault']): z
                  for z in r['episodes'] if z['method'] == 0 and z['panel'] in ('nominal', 'envelope')}
    fixed = [z for z in r['episodes'] if z['method'] == 1 and z['panel'] in ('nominal', 'envelope')]
    keys = ('panel', 'seed', 'scene', 'latency_s', 'outage_s', 'fault')
    ties = sum(z['completed'] == comparable[tuple(z[k] for k in keys)]['completed'] for z in fixed)
    lines += ['', f'Adaptive and fixed tie on completion in {ties:,}/{len(fixed):,} matched nominal and envelope episodes.']
    historical = r['historical_anchor']
    lines += ['', f"Archived v2.0.0 yielded {historical['adaptive_completed']}/{historical['per_encoding_tasks']} "
              f"adaptive and {historical['legacy_completed']}/{historical['per_encoding_tasks']} legacy completions per detectable encoding.", '',
              '| Pristine encoding | A completion · contact / unresolved | L completion · contact / unresolved |', '|---|---:|---:|']
    for f, label in ((2, 'Packet loss'), (3, 'Frozen capture')):
        zz = [old[f'h1_anchor/2/{f}/{a}'] for a in (0, 3)]
        lines.append(f'| {label} | ' + ' | '.join(f"{z['completed']}/{z['tasks']} · {z['contacts']}/{z['unresolved']}" for z in zz) + ' |')
    lines += ['', '### Preserved latency–outage envelope', '',
              'Each cell reports completed/requested tasks and episodes with an audit failure, equally including loss and freeze for nonzero durations. Per-encoding records are in the result.', '',
              '| Scene | Latency (s) | Outage (s) | A | F | C | L |', '|---:|---:|---:|---:|---:|---:|---:|']
    for j, delay, outage in product((2, 5), (.1, .25, .4), (0, 1, 2, 4, 8)):
        zz = [old[f'envelope/{j}/{delay}/{outage}/{a}/pooled'] for a in range(4)]
        lines.append(f'| {j} | {delay} | {outage} | ' + ' | '.join(
            f"{z['completed']}/{z['tasks']} · {z['audit_failures']}" for z in zz) + ' |')
    lines += ['', '### Formal falsifiers', '',
              '| Scene | Stress | Arm | Seeds outside support | Contact / unresolved episodes | Completed |',
              '|---:|---|---|---:|---:|---:|']
    for j, f, a in product((2, 5), (1, 5), range(5)):
        z = old[f'falsifiers/{j}/{f}/{a}']
        stress = '+30% overspeed' if f == 1 else 'Synthetic forged sequence and timestamp on stale payload'
        lines.append(f"| {j} | {stress} | {ARM_CODES[a]} | {z['seeds_with_belief_miss']} | "
                     f"{z['contacts']}/{z['unresolved']} | {z['completed']}/{z['tasks']} |")
    lines += ['', 'A support-containment failure falsifies a premise even in a contact-free episode. The synthetic forged-freshness stress is a data-integrity assumption test. The proof assumes a complete trusted feed with capture semantics, exact centralized committed fleet replay, known ramps and reliable actuator execution. The proofs and simulations are F1/F2 evidence.', '',
              '[Protocol](protocol.md) · [Protocol lock](protocol.sha256) · [Theorem 2](THEORY_HEADWAY_SEPARATION.md) · [Verified result](result.json)', '']
    return '\n'.join(lines)
