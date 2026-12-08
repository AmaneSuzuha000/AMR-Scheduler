"""Render the railway01/02 MV5 gap specification from the loaded authored maps."""
from collections import Counter
from pathlib import Path

from amr_sched.rf_mars.schema import BRANCHES, STAGES
from amr_sched.unified_runtime.map_maturity import (
    HIL_BOUNDARY, _formal_stage_docks, _tooling_blockers, authored_wait_nodes, business_routes,
    certify_map_maturity, directed_adjacency, dock_ids, edge_eligible,
)
from amr_sched.unified_runtime.six_graph_validator import _reachable
from experiments.v2110_fixed_layout_cross_topo.run_p2_p3_fleet_sizing_and_ablation import fleet_cap, scenario
from .wp4_blind_protocol import ROOT

DOC = ROOT / 'docs/RAILWAY01_02_MV5_GAP_SPEC.md'
MAPS = ('railway01', 'railway02', 'railway03_slp')
ROUTE_CLASSES = dict(zip(BRANCHES, ('Heavy_Bogie_AGV', 'Heavy_Wheelset_AGV', 'Medium_Coupler_AGV',
                                   'Light_Valve_Consumable_AGV'), strict=True))
LOAD_FIELDS = ('load_states', 'empty_compatible_classes', 'loaded_compatible_classes')
REQUIRED_ZONES = {*(f'{s}_sub_line' for s in BRANCHES), 'asrs_warehouse'}


def _codes(values):
    return ', '.join(f'`{value}`' for value in values) or 'None'


def _cycles(spec):
    docks = _formal_stage_docks(spec)
    if any(docks[stage] is None for stage in STAGES):
        return []
    classes = {profile['id']: profile for profile in spec.runtime_bundle['G2']['vehicle_classes']}
    routes = business_routes(spec)
    rows = []
    for stage, cid in ROUTE_CLASSES.items():
        nested = stage == 'wheelset' and any(r['source'] == docks['bogie'] and r['target'] == docks[stage] for r in routes)
        source = docks['bogie' if nested else 'disassembly']
        target = source if nested else docks['assembly']
        dock = docks[stage]
        loaded = directed_adjacency(spec, lambda edge: edge_eligible(edge, {'id': cid}, 'loaded'))
        measured = {state: directed_adjacency(spec, lambda edge: edge_eligible(
            edge, classes[cid], state, side_clearance=spec.runtime_bundle['G1']['clearance_each_side_m']))
                    for state in ('loaded', 'empty')}
        reach = lambda adj, a, b: 'yes' if b in _reachable(adj, a) else 'no'
        rows.append(f'| `{spec.scenario_id}` | `{cid}` | `{source}` → `{dock}` → `{target}` | '
                    f'{reach(loaded, source, dock)} / {reach(loaded, dock, target)} | '
                    f'{reach(measured["loaded"], source, dock)} / {reach(measured["loaded"], dock, target)} | '
                    f'{reach(measured["empty"], target, source)} |')
    return rows


def render():
    lines = ['# Railway01 and Railway02 MV5 gap specification', '',
             f'`{HIL_BOUNDARY}`. `actuation_enabled=False`.', '',
             'The inventory uses `load_scenario`, `certify_map_maturity` and the strict-layout `fleet_cap` calculation. '
             'The asset digests bind the loaded benchmark bundles. Fleet bounds in a bundle describe the model envelope. '
             'Resident capacity comes from authored positions and their capacity rules.', '',
             '## Authored inventory', '',
             '| Map | Maturity | Fleet cap | Nodes / directed edge records | Parking slots / wait nodes | Docks | G4 stations / operations | G2 required routes | G3 exclusive / following / conflict pairs | G1 obstacles / side clearance |',
             '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    specs = [scenario(sid) for sid in MAPS]
    for spec in specs:
        report = certify_map_maturity(spec)
        g1, g2, g3, g4 = (spec.runtime_bundle[k] for k in ('G1', 'G2', 'G3', 'G4'))
        lines.append(f'| `{spec.scenario_id}` | `{report.level.name}` | {fleet_cap(spec)} | '
                     f'{len(spec.nodes)} / {len(spec.edges)} | {report.authored_parking_slots} / {len(authored_wait_nodes(spec))} | '
                     f'{len(dock_ids(spec))} | {len(spec.stations)} / {len(g4["operations"])} | {len(g2["required_routes"])} | '
                     f'{len(g3["exclusive_lock"])} / {len(g3["headway_following"])} / {len(g3["conflict_pairs"])} | '
                     f'{len(g1["obstacles"])} / {g1["clearance_each_side_m"]} m |')
    for spec in specs:
        sid = spec.scenario_id
        g1, g2, g3 = (spec.runtime_bundle[key] for key in ('G1', 'G2', 'G3'))
        report = certify_map_maturity(spec)
        dock_bindings = _formal_stage_docks(spec)
        parks = [b['id'] for b in spec.bays if 'bounds' in b and any(
            t in b['id'].lower() for t in ('park', 'charg', 'standby', 'staging_buffer'))]
        permits = {row['id']: sum(row['id'] in e['compatible_classes'] for e in spec.edges) for row in g2['vehicle_classes']}
        fields = Counter(key for edge in spec.edges for key in edge)
        zones_absent = sorted(REQUIRED_ZONES - {z['id'] for z in g1['zones']})
        lines.extend(('', f'### {sid}', '', f'- Asset SHA-256 `{spec.asset_sha256}`.',
                      f'- Connected components {report.connected_components}. Unreachable registered navigational OD pairs '
                      f'{len(report.unreachable_od_pairs)}. Physical-feedback maturity evidence `{report.physical_feedback}`.',
                      f'- Resident bay IDs from `G1.bays` with bounds and parking, standby, charging or staging-buffer IDs. {_codes(parks)}. '
                      f'Wait-node IDs recognized from `G2.nodes`. {_codes(n["id"] for n in authored_wait_nodes(spec))}.',
                      f'- G6 and navigation dock IDs. {_codes(dock_ids(spec))}. Formal stage dock resolution. ' +
                      ', '.join(f'`{stage}` = `{node}`' if node else f'`{stage}` = missing' for stage, node in dock_bindings.items()) + '.',
                      '- Directed edge records granting each declared class via `G2.edges[*].compatible_classes`. ' +
                      ', '.join(f'`{cid}` {n}' for cid, n in permits.items()) + '. Edge records with explicit state fields. ' +
                      ', '.join(f'`{f}` {fields[f]}' for f in LOAD_FIELDS) + '.',
                      '- Required route endpoints and class from `G2.required_routes`. ' + '; '.join(
                          f'`{r["source"]}` → `{r["target"]}` (`{r["vehicle_class_id"]}`)' for r in g2['required_routes']).replace('; ', ', ') + '.',
                      f'- G4 station IDs. {_codes(s["id"] for s in spec.stations)}.',
                      f'- G4 stations with explicit node or bay bindings '
                      f'{sum(bool(s.get("node_id") or s.get("bay_ids")) for s in spec.stations)}. '
                      f'G6 points with authored node IDs {sum(bool(p.get("node_id")) for p in spec.runtime_bundle["G6"]["points"])}. '
                      f'Missing canonical subline or ASRS G1 zone IDs. {_codes(zones_absent)}.',
                      f'- G3 resource records {len(g3["resources"])}. Explicit reservation records {len(g3["reservations"])}.',
                      '- Certification blockers. ' + ' / '.join(report.blockers_for_next_level) + '.'))
        if sid == 'railway02':
            lines.append('- Tooling check after the fleet gate would report ' + ' / '.join(_tooling_blockers(spec, True)) + '.')
    lines.extend(('', '## Directed class-cycle checks', '',
                  'The loaded class gate follows the certifier’s class and state lookup, including its defaults for absent '
                  'state fields. The envelope columns apply the declared vehicle width and `G1.clearance_each_side_m` for '
                  'the same endpoints. An empty return check covers assembly back to disassembly or the equivalent shared dock. '
                  'State defaults are runtime behavior. Site engineering must supply explicit permission evidence.', '',
                  '| Map | Class | Outbound and inbound waypoints | Loaded class reachability | Loaded with side clearance | Empty reset with side clearance |',
                  '|---|---|---|---|---|---|'))
    for spec in specs:
        lines.extend(_cycles(spec))
    lines.extend(('', '## Site engineering inputs', '',
                  '- **railway01 access.** Survey the complete loaded cycles in the table. Provide surveyed centerlines, '
                  'swept envelopes at docks and turns, measured usable widths, direction restrictions, speed and acceleration '
                  'limits, and sign-off by class and load state. Bind the accepted routes in `G2.required_routes` and `material_routes` '
                  'to G2 edge IDs and actual disassembly, assembly and subline handoffs. The surveyed wheelset link must match '
                  'the chosen direct or bogie-fed process. Two class-qualified trunk records alone do not prove dock access.',
                  '- **railway01 process and staging.** Supply coordinates and envelopes for four subline station, dock and '
                  'staging interfaces and the ASRS zone. Provide the G4 operation/station to G6 dock and equipment bindings, '
                  'G5 BOM custody and pickup/dropoff transfers, and G1 bounded staging/parking positions with G2 spurs or safe-wait tags. '
                  'Retain the two current bounded parking bays in the inventory until a surveyed revision establishes capacity.',
                  '- **railway02 resident operation.** Survey off-route parking, charging and safe-wait space with bounded positions, '
                  'slot and footprint limits, access spurs, swept entry/exit geometry, and site-approved lock and headway rules. '
                  'Add G1 bay polygons and G2 attachments and synchronize G3 path IDs and conflict pairs. The twelve G6 docks '
                  'serve the wheelset line. Their existence grants no resident parking slots.',
                  '- **railway02 production scope.** Supply physical obstacles and clearance survey, mainline disassembly and assembly, '
                  'bogie, wheelset, coupler, brake-valve and ASRS handoffs, and surveyed four-subline and ASRS zones. '
                  'Bind those assets to G4 stations, precedence and calendars, G5 BOM/material flows and G6 custody points. '
                  'Supply approved class envelopes, including attachment and load-state restrictions, and G2 directed cycles. '
                  'Legacy wheelset transfers do not establish the other three sublines or a full wagon process.',
                  '- **Both maps.** Supply a versioned G1–G6 bundle, clearance and lock evidence, and the target fleet roster. Stage '
                  'changes through asset review with measured berth capacity. Record explicit empty and loaded permissions for the '
                  'approved envelope, including dock entry and reset, and verify operation with native planar CBF before hardware commissioning.',
                  '', '## Automated acceptance gates', '',
                  '1. `certify_map_maturity(spec, fleet_size=N)` must return `MV5`, `physical_feedback=True`, one connected component, '
                  'zero unreachable registered OD pairs and `authored_parking_slots >= N`. Use the intended positive resident fleet `N`.',
                  '2. `validate_scenario` must accept the six-graph asset. Node IDs are unique, edges have valid endpoints and no '
                  'self-loops, and the projected node IDs and directed edge pairs match formal G2. Edge lengths and speeds are '
                  'positive and finite. Positive-length navigation must be strongly connected and declared business and dock OD pairs reachable.',
                  '3. G3 must supply `exclusive_lock` and/or `headway_following` resource records with valid `lock_mode`. '
                  'G2 must supply vehicle classes and each edge an authored width and class list. The fleet gate checks the '
                  'authored parking/wait inventory and the requested slot count.',
                  '4. All six production stages must resolve to authored docks. Class-qualified business routes must cover those '
                  'docks. Loaded cycles must reach each branch and its return destination for the required Heavy Bogie, Heavy '
                  'Wheelset, Medium Coupler and Light Valve classes. The wheelset cycle is bogie-fed when that declared route exists.',
                  '5. Formal G1–G6 sections, G1 obstacles and positive side clearance, the exact four `<branch>_sub_line` zones '
                  'and `asrs_warehouse`, and an authored ASRS dock must be present. G2 needs nonempty required routes and the '
                  'bundle must permit the M2-Ext physical-feedback preset.',
                  '6. Check `fleet_cap(spec) >= N` and run the strict-A0 M2-Ext production acceptance on the surveyed asset. '
                  'Check surveyed class/load-state envelope legality, conservation, all six safety counters and actual native CBF '
                  'coverage. These are operational checks in addition to the MV5 classification. MV6 requires independent blind evidence.', ''))
    return '\n'.join(lines)


if __name__ == '__main__':
    DOC.write_text(render(), encoding='utf-8', newline='\n')
