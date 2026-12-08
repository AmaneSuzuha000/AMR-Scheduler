{
  "schema": "amr.v2120.wp4.frozen_protocol.v1",
  "algo_freeze_sha256": "67b38fe4c7b4f5c9c91120692a1961993317cfc7807d33130e170884b35376dd",
  "hardware_boundary": "HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT",
  "actuation_enabled": false,
  "workers": 8,
  "seeds": [
    12401,
    12402,
    12403,
    12404,
    12405,
    12406,
    12407,
    12408,
    12409,
    12410,
    12411,
    12412,
    12413,
    12414
  ],
  "shock_seeds": [
    12401,
    12402
  ],
  "unseen_maps": [
    "unseen_asymmetric_spine",
    "unseen_cross_junction_yard",
    "unseen_twin_loop_depot"
  ],
  "map_registry": {
    "railway03_slp": {
      "fleet": 20,
      "authored_fleet_cap": 24,
      "source": null,
      "asset_sha256": "0e9103b169c20dbd90857ad7b38f1127b8586028299df7a639efbbd17249bedc",
      "od_demands": [
        {
          "source": [
            "dock_mainline"
          ],
          "target": [
            "dock_bogie_sub_line"
          ],
          "weight": 1.0,
          "component": "bogie",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_bogie_sub_line"
          ],
          "target": [
            "dock_mainline"
          ],
          "weight": 1.0,
          "component": "bogie",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_mainline"
          ],
          "target": [
            "dock_wheelset_sub_line"
          ],
          "weight": 1.0,
          "component": "wheelset",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_wheelset_sub_line"
          ],
          "target": [
            "dock_mainline"
          ],
          "weight": 1.0,
          "component": "wheelset",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_mainline"
          ],
          "target": [
            "dock_coupler_sub_line"
          ],
          "weight": 1.0,
          "component": "coupler",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_coupler_sub_line"
          ],
          "target": [
            "dock_mainline"
          ],
          "weight": 1.0,
          "component": "coupler",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_mainline"
          ],
          "target": [
            "dock_brake_valve_sub_line"
          ],
          "weight": 1.0,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_brake_valve_sub_line"
          ],
          "target": [
            "dock_mainline"
          ],
          "weight": 1.0,
          "component": "brake_valve",
          "vehicle_class_id": null
        }
      ],
      "recommendation": {
        "authority_level": "A0_FIXED_STRICT",
        "a1_mode": null,
        "arm_id": "B4_Fair",
        "rule_id": "R_FAIR_DISPATCH_A0",
        "rationale": {
          "planned_fleet_size": 20,
          "maturity_blockers": [
            "Independent blind confirmation has not been supplied"
          ],
          "selector_a1_rejection_reasons": [
            "cycle_rank_below_two",
            "excluded_binding_choke_class"
          ],
          "named_opposing_resources_relieved": [],
          "a1_v2_capacity_gate": {
            "a1_version": "A1_v2",
            "admitted": false,
            "connectivity_ok": true,
            "named_opposing_resources_relieved": [],
            "binding_choke_before": "conflict:bay_spur_mainline:intersection_arterial_x90",
            "choke_class": "junction_lock",
            "opposing_work_edges": [
              [
                "arterial_x118",
                "arterial_x123"
              ],
              [
                "arterial_x118",
                "main_arterial__tile_69"
              ],
              [
                "arterial_x123",
                "coupler_sub_line_apron__tile_76"
              ],
              [
                "arterial_x123",
                "main_arterial__tile_70"
              ],
              [
                "arterial_x156",
                "brake_valve_sub_line_apron__tile_77"
              ],
              [
                "arterial_x156",
                "main_arterial__tile_71"
              ],
              [
                "arterial_x57",
                "main_arterial__tile_66"
              ],
              [
                "arterial_x57",
                "wheelset_sub_line_apron__tile_75"
              ],
              [
                "arterial_x90",
                "bogie_sub_line_apron__tile_74"
              ],
              [
                "arterial_x90",
                "main_arterial__tile_67"
              ],
              [
                "arterial_x90",
                "main_arterial__tile_68"
              ],
              [
                "arterial_x90",
                "mainline_apron__tile_73"
              ],
              [
                "bogie_sub_line_apron__tile_74",
                "bogie_sub_line_junction_apron"
              ],
              [
                "bogie_sub_line_junction_apron",
                "bogie_sub_line_pad_entry"
              ],
              [
                "bogie_sub_line_pad_entry",
                "dock_bogie_sub_line"
              ],
              [
                "brake_valve_sub_line_apron__tile_77",
                "brake_valve_sub_line_junction_apron"
              ],
              [
                "brake_valve_sub_line_junction_apron",
                "brake_valve_sub_line_pad_entry"
              ],
              [
                "brake_valve_sub_line_pad_entry",
                "dock_brake_valve_sub_line"
              ],
              [
                "coupler_sub_line_apron__tile_76",
                "coupler_sub_line_junction_apron"
              ],
              [
                "coupler_sub_line_junction_apron",
                "coupler_sub_line_pad_entry"
              ],
              [
                "coupler_sub_line_pad_entry",
                "dock_coupler_sub_line"
              ],
              [
                "dock_mainline",
                "mainline_pad_entry"
              ],
              [
                "dock_wheelset_sub_line",
                "wheelset_sub_line_pad_entry"
              ],
              [
                "main_arterial__tile_66",
                "main_arterial__tile_67"
              ],
              [
                "main_arterial__tile_68",
                "main_arterial__tile_69"
              ],
              [
                "main_arterial__tile_70",
                "main_arterial__tile_71"
              ],
              [
                "mainline_apron__tile_73",
                "mainline_junction_apron"
              ],
              [
                "mainline_junction_apron",
                "mainline_pad_entry"
              ],
              [
                "wheelset_sub_line_apron__tile_75",
                "wheelset_sub_line_junction_apron"
              ],
              [
                "wheelset_sub_line_junction_apron",
                "wheelset_sub_line_pad_entry"
              ]
            ],
            "eligible_physical_cycle_count": 0,
            "vehicle_flow_before": {
              "loaded_travel_work_s": 750.0,
              "empty_travel_work_s": 0.0,
              "max_vehicle_imbalance": 0.0,
              "opposing_work_s": {
                "conflict:bay_spur_bogie_sub_line:intersection_arterial_x90": 59.12499999999998,
                "conflict:bay_spur_brake_valve_sub_line:intersection_arterial_x156": 31.374999999999993,
                "conflict:bay_spur_coupler_sub_line:intersection_arterial_x118__arterial_x123": 51.62499999999998,
                "conflict:bay_spur_mainline:intersection_arterial_x90": 116.62499999999997,
                "conflict:bay_spur_wheelset_sub_line:intersection_arterial_x57": 31.375,
                "conflict:intersection_arterial_x118__arterial_x123:parking_charging_access_lock": 29.12499999999998,
                "corridor:corridor_main_arterial": 121.50000000000004,
                "group:bay_spur_bogie_sub_line": 22.5,
                "group:bay_spur_brake_valve_sub_line": 22.5,
                "group:bay_spur_coupler_sub_line": 22.5,
                "group:bay_spur_mainline": 80.0,
                "group:bay_spur_wheelset_sub_line": 22.5,
                "group:intersection_arterial_x118__arterial_x123": 29.12499999999998,
                "group:intersection_arterial_x156": 8.874999999999993,
                "group:intersection_arterial_x57": 8.875000000000002,
                "group:intersection_arterial_x90": 36.62499999999998,
                "lane:bogie_sub_line_apron__023:arterial_x90:bogie_sub_line_apron__tile_74": 5.0,
                "lane:bogie_sub_line_apron__024:bogie_sub_line_apron__tile_74:bogie_sub_line_junction_apron": 2.5,
                "lane:bogie_sub_line_dock_pad__026:bogie_sub_line_pad_entry:dock_bogie_sub_line": 5.0,
                "lane:bogie_sub_line_spur__025:bogie_sub_line_junction_apron:bogie_sub_line_pad_entry": 15.0,
                "lane:brake_valve_sub_line_apron__038:arterial_x156:brake_valve_sub_line_apron__tile_77": 5.0,
                "lane:brake_valve_sub_line_apron__039:brake_valve_sub_line_apron__tile_77:brake_valve_sub_line_junction_apron": 2.5,
                "lane:brake_valve_sub_line_dock_pad__041:brake_valve_sub_line_pad_entry:dock_brake_valve_sub_line": 5.0,
                "lane:brake_valve_sub_line_spur__040:brake_valve_sub_line_junction_apron:brake_valve_sub_line_pad_entry": 15.0,
                "lane:coupler_sub_line_apron__033:arterial_x123:coupler_sub_line_apron__tile_76": 5.0,
                "lane:coupler_sub_line_apron__034:coupler_sub_line_apron__tile_76:coupler_sub_line_junction_apron": 2.5,
                "lane:coupler_sub_line_dock_pad__036:coupler_sub_line_pad_entry:dock_coupler_sub_line": 5.0,
                "lane:coupler_sub_line_spur__035:coupler_sub_line_junction_apron:coupler_sub_line_pad_entry": 15.0,
                "lane:main_arterial__006:arterial_x57:main_arterial__tile_66": 3.8750000000000018,
                "lane:main_arterial__007:main_arterial__tile_66:main_arterial__tile_67": 33.5,
                "lane:main_arterial__008:arterial_x90:main_arterial__tile_67": 3.874999999999993,
                "lane:main_arterial__009:arterial_x90:main_arterial__tile_68": 7.749999999999986,
                "lane:main_arterial__010:main_arterial__tile_68:main_arterial__tile_69": 54.50000000000003,
                "lane:main_arterial__011:arterial_x118:main_arterial__tile_69": 7.749999999999986,
                "lane:main_arterial__012:arterial_x118:arterial_x123": 12.5,
                "lane:main_arterial__013:arterial_x123:main_arterial__tile_70": 3.874999999999993,
                "lane:main_arterial__014:main_arterial__tile_70:main_arterial__tile_71": 33.500000000000014,
                "lane:main_arterial__015:arterial_x156:main_arterial__tile_71": 3.874999999999993,
                "lane:mainline_apron__018:arterial_x90:mainline_apron__tile_73": 20.0,
                "lane:mainline_apron__019:mainline_apron__tile_73:mainline_junction_apron": 10.0,
                "lane:mainline_dock_pad__021:dock_mainline:mainline_pad_entry": 20.0,
                "lane:mainline_spur__020:mainline_junction_apron:mainline_pad_entry": 50.0,
                "lane:wheelset_sub_line_apron__028:arterial_x57:wheelset_sub_line_apron__tile_75": 5.0,
                "lane:wheelset_sub_line_apron__029:wheelset_sub_line_apron__tile_75:wheelset_sub_line_junction_apron": 2.5,
                "lane:wheelset_sub_line_dock_pad__031:dock_wheelset_sub_line:wheelset_sub_line_pad_entry": 5.0,
                "lane:wheelset_sub_line_spur__030:wheelset_sub_line_junction_apron:wheelset_sub_line_pad_entry": 15.0
              },
              "total_opposing_work_s": 1069.25
            },
            "vehicle_flow_after": {
              "loaded_travel_work_s": 750.0,
              "empty_travel_work_s": 0.0,
              "max_vehicle_imbalance": 0.0,
              "opposing_work_s": {
                "conflict:bay_spur_bogie_sub_line:intersection_arterial_x90": 59.12499999999998,
                "conflict:bay_spur_brake_valve_sub_line:intersection_arterial_x156": 31.374999999999993,
                "conflict:bay_spur_coupler_sub_line:intersection_arterial_x118__arterial_x123": 51.62499999999998,
                "conflict:bay_spur_mainline:intersection_arterial_x90": 116.62499999999997,
                "conflict:bay_spur_wheelset_sub_line:intersection_arterial_x57": 31.375,
                "conflict:intersection_arterial_x118__arterial_x123:parking_charging_access_lock": 29.12499999999998,
                "corridor:corridor_main_arterial": 121.50000000000004,
                "group:bay_spur_bogie_sub_line": 22.5,
                "group:bay_spur_brake_valve_sub_line": 22.5,
                "group:bay_spur_coupler_sub_line": 22.5,
                "group:bay_spur_mainline": 80.0,
                "group:bay_spur_wheelset_sub_line": 22.5,
                "group:intersection_arterial_x118__arterial_x123": 29.12499999999998,
                "group:intersection_arterial_x156": 8.874999999999993,
                "group:intersection_arterial_x57": 8.875000000000002,
                "group:intersection_arterial_x90": 36.62499999999998,
                "lane:bogie_sub_line_apron__023:arterial_x90:bogie_sub_line_apron__tile_74": 5.0,
                "lane:bogie_sub_line_apron__024:bogie_sub_line_apron__tile_74:bogie_sub_line_junction_apron": 2.5,
                "lane:bogie_sub_line_dock_pad__026:bogie_sub_line_pad_entry:dock_bogie_sub_line": 5.0,
                "lane:bogie_sub_line_spur__025:bogie_sub_line_junction_apron:bogie_sub_line_pad_entry": 15.0,
                "lane:brake_valve_sub_line_apron__038:arterial_x156:brake_valve_sub_line_apron__tile_77": 5.0,
                "lane:brake_valve_sub_line_apron__039:brake_valve_sub_line_apron__tile_77:brake_valve_sub_line_junction_apron": 2.5,
                "lane:brake_valve_sub_line_dock_pad__041:brake_valve_sub_line_pad_entry:dock_brake_valve_sub_line": 5.0,
                "lane:brake_valve_sub_line_spur__040:brake_valve_sub_line_junction_apron:brake_valve_sub_line_pad_entry": 15.0,
                "lane:coupler_sub_line_apron__033:arterial_x123:coupler_sub_line_apron__tile_76": 5.0,
                "lane:coupler_sub_line_apron__034:coupler_sub_line_apron__tile_76:coupler_sub_line_junction_apron": 2.5,
                "lane:coupler_sub_line_dock_pad__036:coupler_sub_line_pad_entry:dock_coupler_sub_line": 5.0,
                "lane:coupler_sub_line_spur__035:coupler_sub_line_junction_apron:coupler_sub_line_pad_entry": 15.0,
                "lane:main_arterial__006:arterial_x57:main_arterial__tile_66": 3.8750000000000018,
                "lane:main_arterial__007:main_arterial__tile_66:main_arterial__tile_67": 33.5,
                "lane:main_arterial__008:arterial_x90:main_arterial__tile_67": 3.874999999999993,
                "lane:main_arterial__009:arterial_x90:main_arterial__tile_68": 7.749999999999986,
                "lane:main_arterial__010:main_arterial__tile_68:main_arterial__tile_69": 54.50000000000003,
                "lane:main_arterial__011:arterial_x118:main_arterial__tile_69": 7.749999999999986,
                "lane:main_arterial__012:arterial_x118:arterial_x123": 12.5,
                "lane:main_arterial__013:arterial_x123:main_arterial__tile_70": 3.874999999999993,
                "lane:main_arterial__014:main_arterial__tile_70:main_arterial__tile_71": 33.500000000000014,
                "lane:main_arterial__015:arterial_x156:main_arterial__tile_71": 3.874999999999993,
                "lane:mainline_apron__018:arterial_x90:mainline_apron__tile_73": 20.0,
                "lane:mainline_apron__019:mainline_apron__tile_73:mainline_junction_apron": 10.0,
                "lane:mainline_dock_pad__021:dock_mainline:mainline_pad_entry": 20.0,
                "lane:mainline_spur__020:mainline_junction_apron:mainline_pad_entry": 50.0,
                "lane:wheelset_sub_line_apron__028:arterial_x57:wheelset_sub_line_apron__tile_75": 5.0,
                "lane:wheelset_sub_line_apron__029:wheelset_sub_line_apron__tile_75:wheelset_sub_line_junction_apron": 2.5,
                "lane:wheelset_sub_line_dock_pad__031:dock_wheelset_sub_line:wheelset_sub_line_pad_entry": 5.0,
                "lane:wheelset_sub_line_spur__030:wheelset_sub_line_junction_apron:wheelset_sub_line_pad_entry": 15.0
              },
              "total_opposing_work_s": 1069.25
            },
            "relocated_opposing_resources": [],
            "od_count": 8,
            "od_trip_time_cv": 0.3111269837220809,
            "loaded_mean_stretch": 1.0,
            "loaded_max_stretch": 1.0,
            "empty_mean_stretch": 1.0,
            "empty_max_stretch": 1.0,
            "demand_mean_stretch": 1.0,
            "max_critical_od_stretch": 1.0,
            "max_mean_demand_stretch_limit": 1.08,
            "max_critical_od_stretch_limit": 1.35,
            "chaining_mode": "continuous_chaining",
            "enforce_choke_and_stretch_gates": true,
            "u_tight_before": 123.47266881028939,
            "u_tight_after": 123.47266881028939,
            "rejection_reasons": [
              "no_eligible_physical_path_cycles"
            ],
            "rejected_candidates": []
          }
        },
        "features": {
          "scenario_id": "railway03_slp",
          "maturity_level": "MV5",
          "authored_fleet_cap": 24,
          "node_count": 88,
          "edge_count": 174,
          "cycle_rank": 0,
          "bridge_count": 87,
          "bridge_ratio": 1.0,
          "choke_resource": "conflict:bay_spur_mainline:intersection_arterial_x90",
          "choke_class": "junction_lock",
          "demand_opposing_edges": 30,
          "od_count": 8,
          "od_trip_time_cv": 0.3111269837220809,
          "a1_v2_admitted": false,
          "a1_v2_disabled_arcs": [],
          "a1_v2_demand_mean_stretch": 1.0,
          "a1_v2_max_od_stretch": 1.0,
          "u2_tight_jph": 123.47266881028939
        },
        "falsification_rule_ids": [
          "F2_JUNCTION_OR_TREE_NO_A1",
          "F3_MULTI_OD_FAIR_DISPATCH"
        ]
      },
      "physical_feedback": true
    },
    "MAP01_v2": {
      "fleet": 20,
      "authored_fleet_cap": 130,
      "source": null,
      "asset_sha256": "ff4e6748b66481b714abbad246f3ff0dc5e0a302e834b4f5c8ba52cdbae37164",
      "od_demands": [
        {
          "source": [
            "D_DISASSEMBLY",
            "D_DISASSEMBLY_bay_1",
            "D_DISASSEMBLY_bay_2",
            "D_DISASSEMBLY_bay_3"
          ],
          "target": [
            "D_BOGIE",
            "D_BOGIE_bay_1",
            "D_BOGIE_bay_2",
            "D_BOGIE_bay_3"
          ],
          "weight": 1.0,
          "component": "bogie",
          "vehicle_class_id": null
        },
        {
          "source": [
            "D_BOGIE",
            "D_BOGIE_bay_1",
            "D_BOGIE_bay_2",
            "D_BOGIE_bay_3"
          ],
          "target": [
            "D_ASSEMBLY",
            "D_ASSEMBLY_bay_1",
            "D_ASSEMBLY_bay_2",
            "D_ASSEMBLY_bay_3"
          ],
          "weight": 1.0,
          "component": "bogie",
          "vehicle_class_id": null
        },
        {
          "source": [
            "D_DISASSEMBLY",
            "D_DISASSEMBLY_bay_1",
            "D_DISASSEMBLY_bay_2",
            "D_DISASSEMBLY_bay_3"
          ],
          "target": [
            "D_WHEELSET",
            "D_WHEELSET_bay_1",
            "D_WHEELSET_bay_2",
            "D_WHEELSET_bay_3"
          ],
          "weight": 1.0,
          "component": "wheelset",
          "vehicle_class_id": null
        },
        {
          "source": [
            "D_WHEELSET",
            "D_WHEELSET_bay_1",
            "D_WHEELSET_bay_2",
            "D_WHEELSET_bay_3"
          ],
          "target": [
            "D_ASSEMBLY",
            "D_ASSEMBLY_bay_1",
            "D_ASSEMBLY_bay_2",
            "D_ASSEMBLY_bay_3"
          ],
          "weight": 1.0,
          "component": "wheelset",
          "vehicle_class_id": null
        },
        {
          "source": [
            "D_DISASSEMBLY",
            "D_DISASSEMBLY_bay_1",
            "D_DISASSEMBLY_bay_2",
            "D_DISASSEMBLY_bay_3"
          ],
          "target": [
            "D_COUPLER",
            "D_COUPLER_bay_1",
            "D_COUPLER_bay_2",
            "D_COUPLER_bay_3"
          ],
          "weight": 1.0,
          "component": "coupler",
          "vehicle_class_id": null
        },
        {
          "source": [
            "D_COUPLER",
            "D_COUPLER_bay_1",
            "D_COUPLER_bay_2",
            "D_COUPLER_bay_3"
          ],
          "target": [
            "D_ASSEMBLY",
            "D_ASSEMBLY_bay_1",
            "D_ASSEMBLY_bay_2",
            "D_ASSEMBLY_bay_3"
          ],
          "weight": 1.0,
          "component": "coupler",
          "vehicle_class_id": null
        },
        {
          "source": [
            "D_DISASSEMBLY",
            "D_DISASSEMBLY_bay_1",
            "D_DISASSEMBLY_bay_2",
            "D_DISASSEMBLY_bay_3"
          ],
          "target": [
            "D_BRAKE",
            "D_BRAKE_bay_1",
            "D_BRAKE_bay_2",
            "D_BRAKE_bay_3"
          ],
          "weight": 1.0,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": [
            "D_BRAKE",
            "D_BRAKE_bay_1",
            "D_BRAKE_bay_2",
            "D_BRAKE_bay_3"
          ],
          "target": [
            "D_ASSEMBLY",
            "D_ASSEMBLY_bay_1",
            "D_ASSEMBLY_bay_2",
            "D_ASSEMBLY_bay_3"
          ],
          "weight": 1.0,
          "component": "brake_valve",
          "vehicle_class_id": null
        }
      ],
      "recommendation": {
        "authority_level": "A0_FIXED_STRICT",
        "a1_mode": null,
        "arm_id": "B4_Fair",
        "rule_id": "R_FAIR_DISPATCH_A0",
        "rationale": {
          "planned_fleet_size": 20,
          "maturity_blockers": [
            "Missing authored formal six-graph runtime bundle"
          ],
          "selector_a1_rejection_reasons": [],
          "named_opposing_resources_relieved": [],
          "a1_v2_capacity_gate": {
            "a1_version": "A1_v2",
            "admitted": false,
            "connectivity_ok": true,
            "named_opposing_resources_relieved": [],
            "binding_choke_before": "lane:CH_S_0:forward",
            "choke_class": "opposing_corridor",
            "opposing_work_edges": [
              [
                "D_ASSEMBLY",
                "Q_ASSEMBLY"
              ],
              [
                "D_ASSEMBLY_bay_1",
                "R_ASSEMBLY"
              ],
              [
                "D_BOGIE",
                "Q_BOGIE"
              ],
              [
                "D_BRAKE_bay_1",
                "R_BRAKE"
              ],
              [
                "D_COUPLER_bay_1",
                "R_COUPLER"
              ],
              [
                "D_DISASSEMBLY",
                "Q_DISASSEMBLY"
              ],
              [
                "D_DISASSEMBLY_bay_1",
                "R_DISASSEMBLY"
              ],
              [
                "D_WHEELSET_bay_1",
                "R_WHEELSET"
              ],
              [
                "J_N_105",
                "R_COUPLER"
              ],
              [
                "J_N_45",
                "R_BOGIE"
              ],
              [
                "J_N_65",
                "R_WHEELSET"
              ],
              [
                "J_N_85",
                "R_BRAKE"
              ],
              [
                "J_S_105",
                "J_S_85"
              ],
              [
                "J_S_125",
                "J_S_136"
              ],
              [
                "J_S_136",
                "R_ASSEMBLY"
              ],
              [
                "J_S_25",
                "J_S_45"
              ],
              [
                "J_S_25",
                "J_S_8"
              ],
              [
                "J_S_45",
                "J_S_65"
              ],
              [
                "J_S_65",
                "J_S_85"
              ],
              [
                "J_S_8",
                "R_DISASSEMBLY"
              ],
              [
                "Q_ASSEMBLY",
                "R_ASSEMBLY"
              ],
              [
                "Q_BOGIE",
                "R_BOGIE"
              ],
              [
                "Q_DISASSEMBLY",
                "R_DISASSEMBLY"
              ]
            ],
            "eligible_physical_cycle_count": 0,
            "vehicle_flow_before": {
              "loaded_travel_work_s": 1015.482458416528,
              "empty_travel_work_s": 652.241229208264,
              "max_vehicle_imbalance": 0.0,
              "opposing_work_s": {
                "lane:CH_ASSEMBLY_0": 12.75,
                "lane:CH_ASSEMBLY_1": 6.25,
                "lane:CH_ASSEMBLY_2": 7.5,
                "lane:CH_BOGIE_0": 3.75,
                "lane:CH_BOGIE_1": 6.25,
                "lane:CH_BOGIE_2": 7.5,
                "lane:CH_BRAKE_0": 3.0,
                "lane:CH_COUPLER_0": 3.0,
                "lane:CH_DISASSEMBLY_0": 12.75,
                "lane:CH_DISASSEMBLY_1": 6.25,
                "lane:CH_DISASSEMBLY_2": 7.5,
                "lane:CH_WHEELSET_0": 3.0,
                "opposing:D_ASSEMBLY_bay_1:R_ASSEMBLY": 27.620614604132022,
                "opposing:D_BRAKE_bay_1:R_BRAKE": 7.803133273813084,
                "opposing:D_COUPLER_bay_1:R_COUPLER": 8.670148082014537,
                "opposing:D_DISASSEMBLY_bay_1:R_DISASSEMBLY": 27.620614604132022,
                "opposing:D_WHEELSET_bay_1:R_WHEELSET": 11.147333248304404,
                "opposing:J_S_105:J_S_85": 20.0,
                "opposing:J_S_125:J_S_136": 46.75,
                "opposing:J_S_25:J_S_45": 85.0,
                "opposing:J_S_25:J_S_8": 72.25,
                "opposing:J_S_45:J_S_65": 60.0,
                "opposing:J_S_65:J_S_85": 40.0
              },
              "total_opposing_work_s": 486.36184381239605
            },
            "vehicle_flow_after": {
              "loaded_travel_work_s": 1015.482458416528,
              "empty_travel_work_s": 652.241229208264,
              "max_vehicle_imbalance": 0.0,
              "opposing_work_s": {
                "lane:CH_ASSEMBLY_0": 12.75,
                "lane:CH_ASSEMBLY_1": 6.25,
                "lane:CH_ASSEMBLY_2": 7.5,
                "lane:CH_BOGIE_0": 3.75,
                "lane:CH_BOGIE_1": 6.25,
                "lane:CH_BOGIE_2": 7.5,
                "lane:CH_BRAKE_0": 3.0,
                "lane:CH_COUPLER_0": 3.0,
                "lane:CH_DISASSEMBLY_0": 12.75,
                "lane:CH_DISASSEMBLY_1": 6.25,
                "lane:CH_DISASSEMBLY_2": 7.5,
                "lane:CH_WHEELSET_0": 3.0,
                "opposing:D_ASSEMBLY_bay_1:R_ASSEMBLY": 27.620614604132022,
                "opposing:D_BRAKE_bay_1:R_BRAKE": 7.803133273813084,
                "opposing:D_COUPLER_bay_1:R_COUPLER": 8.670148082014537,
                "opposing:D_DISASSEMBLY_bay_1:R_DISASSEMBLY": 27.620614604132022,
                "opposing:D_WHEELSET_bay_1:R_WHEELSET": 11.147333248304404,
                "opposing:J_S_105:J_S_85": 20.0,
                "opposing:J_S_125:J_S_136": 46.75,
                "opposing:J_S_25:J_S_45": 85.0,
                "opposing:J_S_25:J_S_8": 72.25,
                "opposing:J_S_45:J_S_65": 60.0,
                "opposing:J_S_65:J_S_85": 40.0
              },
              "total_opposing_work_s": 486.36184381239605
            },
            "relocated_opposing_resources": [],
            "od_count": 8,
            "od_trip_time_cv": 0.2276996640861638,
            "loaded_mean_stretch": 1.0,
            "loaded_max_stretch": 1.0,
            "empty_mean_stretch": 1.0,
            "empty_max_stretch": 1.0,
            "demand_mean_stretch": 1.0,
            "max_critical_od_stretch": 1.0,
            "max_mean_demand_stretch_limit": 1.08,
            "max_critical_od_stretch_limit": 1.35,
            "chaining_mode": "continuous_chaining",
            "enforce_choke_and_stretch_gates": true,
            "u_tight_before": 398.6159169550173,
            "u_tight_after": 398.6159169550173,
            "rejection_reasons": [
              "no_eligible_physical_path_cycles"
            ],
            "rejected_candidates": []
          }
        },
        "features": {
          "scenario_id": "MAP01_v2",
          "maturity_level": "MV4",
          "authored_fleet_cap": 145,
          "node_count": 86,
          "edge_count": 192,
          "cycle_rank": 17,
          "bridge_count": 38,
          "bridge_ratio": 0.37254901960784315,
          "choke_resource": "lane:CH_S_0:forward",
          "choke_class": "opposing_corridor",
          "demand_opposing_edges": 23,
          "od_count": 8,
          "od_trip_time_cv": 0.2276996640861638,
          "a1_v2_admitted": false,
          "a1_v2_disabled_arcs": [],
          "a1_v2_demand_mean_stretch": 1.0,
          "a1_v2_max_od_stretch": 1.0,
          "u2_tight_jph": 398.6159169550173
        },
        "falsification_rule_ids": [
          "F3_MULTI_OD_FAIR_DISPATCH"
        ]
      },
      "physical_feedback": false
    },
    "Workshop-B": {
      "fleet": 20,
      "authored_fleet_cap": 43,
      "source": null,
      "asset_sha256": null,
      "od_demands": [
        {
          "source": [
            "dock_0_disassembly_0",
            "dock_0_disassembly_1"
          ],
          "target": [
            "dock_0_bogie_0",
            "dock_0_bogie_1"
          ],
          "weight": 1.0,
          "component": "bogie",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_0_bogie_0",
            "dock_0_bogie_1"
          ],
          "target": [
            "dock_0_assembly_0",
            "dock_0_assembly_1"
          ],
          "weight": 1.0,
          "component": "bogie",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_0_disassembly_0",
            "dock_0_disassembly_1"
          ],
          "target": [
            "dock_0_wheelset_0",
            "dock_0_wheelset_1"
          ],
          "weight": 1.0,
          "component": "wheelset",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_0_wheelset_0",
            "dock_0_wheelset_1"
          ],
          "target": [
            "dock_0_assembly_0",
            "dock_0_assembly_1"
          ],
          "weight": 1.0,
          "component": "wheelset",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_0_disassembly_0",
            "dock_0_disassembly_1"
          ],
          "target": [
            "dock_0_coupler_0",
            "dock_0_coupler_1"
          ],
          "weight": 1.0,
          "component": "coupler",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_0_coupler_0",
            "dock_0_coupler_1"
          ],
          "target": [
            "dock_0_assembly_0",
            "dock_0_assembly_1"
          ],
          "weight": 1.0,
          "component": "coupler",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_0_disassembly_0",
            "dock_0_disassembly_1"
          ],
          "target": [
            "dock_0_brake_valve_0",
            "dock_0_brake_valve_1"
          ],
          "weight": 1.0,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_0_brake_valve_0",
            "dock_0_brake_valve_1"
          ],
          "target": [
            "dock_0_assembly_0",
            "dock_0_assembly_1"
          ],
          "weight": 1.0,
          "component": "brake_valve",
          "vehicle_class_id": null
        }
      ],
      "recommendation": {
        "authority_level": "A0_FIXED_STRICT",
        "a1_mode": null,
        "arm_id": "B4_Fair",
        "rule_id": "R_FAIR_DISPATCH_A0",
        "rationale": {
          "planned_fleet_size": 20,
          "maturity_blockers": [
            "Missing authored formal six-graph runtime bundle"
          ],
          "selector_a1_rejection_reasons": [
            "cycle_rank_below_two"
          ],
          "named_opposing_resources_relieved": [],
          "a1_v2_capacity_gate": {
            "a1_version": "A1_v2",
            "admitted": false,
            "connectivity_ok": true,
            "named_opposing_resources_relieved": [],
            "binding_choke_before": "lane:aisle_0_1--aisle_0_2",
            "choke_class": "opposing_corridor",
            "opposing_work_edges": [
              [
                "aisle_0_0",
                "aisle_0_1"
              ],
              [
                "aisle_0_0",
                "lead_0_disassembly"
              ],
              [
                "aisle_0_1",
                "aisle_0_2"
              ],
              [
                "aisle_0_1",
                "lead_0_bogie"
              ],
              [
                "aisle_0_2",
                "aisle_0_3"
              ],
              [
                "aisle_0_2",
                "lead_0_wheelset"
              ],
              [
                "aisle_0_3",
                "aisle_0_4"
              ],
              [
                "aisle_0_3",
                "lead_0_coupler"
              ],
              [
                "aisle_0_4",
                "aisle_0_5"
              ],
              [
                "aisle_0_4",
                "lead_0_brake_valve"
              ],
              [
                "aisle_0_5",
                "lead_0_assembly"
              ],
              [
                "dock_0_assembly_0",
                "lead_0_assembly"
              ],
              [
                "dock_0_bogie_0",
                "lead_0_bogie"
              ],
              [
                "dock_0_brake_valve_0",
                "lead_0_brake_valve"
              ],
              [
                "dock_0_coupler_0",
                "lead_0_coupler"
              ],
              [
                "dock_0_disassembly_0",
                "lead_0_disassembly"
              ],
              [
                "dock_0_wheelset_0",
                "lead_0_wheelset"
              ]
            ],
            "eligible_physical_cycle_count": 0,
            "vehicle_flow_before": {
              "loaded_travel_work_s": 701.1978909794008,
              "empty_travel_work_s": 585.2351888759435,
              "max_vehicle_imbalance": 0.0,
              "opposing_work_s": {
                "lane:aisle_0_0--aisle_0_1": 93.85449735449734,
                "lane:aisle_0_0--lead_0_disassembly": 28.87830687830688,
                "lane:aisle_0_1--aisle_0_2": 93.85449735449734,
                "lane:aisle_0_1--lead_0_bogie": 10.0,
                "lane:aisle_0_2--aisle_0_3": 93.85449735449734,
                "lane:aisle_0_2--lead_0_wheelset": 7.619047619047619,
                "lane:aisle_0_3--aisle_0_4": 93.85449735449734,
                "lane:aisle_0_3--lead_0_coupler": 5.925925925925926,
                "lane:aisle_0_4--aisle_0_5": 93.85449735449734,
                "lane:aisle_0_4--lead_0_brake_valve": 5.333333333333333,
                "lane:aisle_0_5--lead_0_assembly": 28.87830687830688,
                "lane:lead_0_assembly--dock_0_assembly_0": 29.103044173421615,
                "lane:lead_0_bogie--dock_0_bogie_0": 10.077822185373186,
                "lane:lead_0_brake_valve--dock_0_brake_valve_0": 5.374838498865699,
                "lane:lead_0_coupler--dock_0_coupler_0": 5.972042776517443,
                "lane:lead_0_disassembly--dock_0_disassembly_0": 29.103044173421615,
                "lane:lead_0_wheelset--dock_0_wheelset_0": 7.6783407126652845
              },
              "total_opposing_work_s": 643.2165399276722
            },
            "vehicle_flow_after": {
              "loaded_travel_work_s": 701.1978909794008,
              "empty_travel_work_s": 585.2351888759435,
              "max_vehicle_imbalance": 0.0,
              "opposing_work_s": {
                "lane:aisle_0_0--aisle_0_1": 93.85449735449734,
                "lane:aisle_0_0--lead_0_disassembly": 28.87830687830688,
                "lane:aisle_0_1--aisle_0_2": 93.85449735449734,
                "lane:aisle_0_1--lead_0_bogie": 10.0,
                "lane:aisle_0_2--aisle_0_3": 93.85449735449734,
                "lane:aisle_0_2--lead_0_wheelset": 7.619047619047619,
                "lane:aisle_0_3--aisle_0_4": 93.85449735449734,
                "lane:aisle_0_3--lead_0_coupler": 5.925925925925926,
                "lane:aisle_0_4--aisle_0_5": 93.85449735449734,
                "lane:aisle_0_4--lead_0_brake_valve": 5.333333333333333,
                "lane:aisle_0_5--lead_0_assembly": 28.87830687830688,
                "lane:lead_0_assembly--dock_0_assembly_0": 29.103044173421615,
                "lane:lead_0_bogie--dock_0_bogie_0": 10.077822185373186,
                "lane:lead_0_brake_valve--dock_0_brake_valve_0": 5.374838498865699,
                "lane:lead_0_coupler--dock_0_coupler_0": 5.972042776517443,
                "lane:lead_0_disassembly--dock_0_disassembly_0": 29.103044173421615,
                "lane:lead_0_wheelset--dock_0_wheelset_0": 7.6783407126652845
              },
              "total_opposing_work_s": 643.2165399276722
            },
            "relocated_opposing_resources": [],
            "od_count": 8,
            "od_trip_time_cv": 0.41264816265062404,
            "loaded_mean_stretch": 1.0,
            "loaded_max_stretch": 1.0,
            "empty_mean_stretch": 1.0,
            "empty_max_stretch": 1.0,
            "demand_mean_stretch": 1.0,
            "max_critical_od_stretch": 1.0,
            "max_mean_demand_stretch_limit": 1.08,
            "max_critical_od_stretch_limit": 1.35,
            "chaining_mode": "continuous_chaining",
            "enforce_choke_and_stretch_gates": true,
            "u_tight_before": 306.85796431490826,
            "u_tight_after": 306.85796431490826,
            "rejection_reasons": [
              "no_eligible_physical_path_cycles"
            ],
            "rejected_candidates": []
          }
        },
        "features": {
          "scenario_id": "Workshop-B",
          "maturity_level": "MV4",
          "authored_fleet_cap": 48,
          "node_count": 26,
          "edge_count": 50,
          "cycle_rank": 0,
          "bridge_count": 25,
          "bridge_ratio": 1.0,
          "choke_resource": "lane:aisle_0_1--aisle_0_2",
          "choke_class": "opposing_corridor",
          "demand_opposing_edges": 17,
          "od_count": 8,
          "od_trip_time_cv": 0.41264816265062404,
          "a1_v2_admitted": false,
          "a1_v2_disabled_arcs": [],
          "a1_v2_demand_mean_stretch": 1.0,
          "a1_v2_max_od_stretch": 1.0,
          "u2_tight_jph": 306.85796431490826
        },
        "falsification_rule_ids": [
          "F3_MULTI_OD_FAIR_DISPATCH"
        ]
      },
      "physical_feedback": false
    },
    "Workshop-E": {
      "fleet": 20,
      "authored_fleet_cap": 109,
      "source": null,
      "asset_sha256": null,
      "od_demands": [
        {
          "source": [
            "dock_0_disassembly_0",
            "dock_0_disassembly_1"
          ],
          "target": [
            "dock_0_bogie_0",
            "dock_0_bogie_1"
          ],
          "weight": 1.0,
          "component": "bogie",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_0_bogie_0",
            "dock_0_bogie_1"
          ],
          "target": [
            "dock_0_assembly_0",
            "dock_0_assembly_1"
          ],
          "weight": 1.0,
          "component": "bogie",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_0_disassembly_0",
            "dock_0_disassembly_1"
          ],
          "target": [
            "dock_0_wheelset_0",
            "dock_0_wheelset_1"
          ],
          "weight": 1.0,
          "component": "wheelset",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_0_wheelset_0",
            "dock_0_wheelset_1"
          ],
          "target": [
            "dock_0_assembly_0",
            "dock_0_assembly_1"
          ],
          "weight": 1.0,
          "component": "wheelset",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_0_disassembly_0",
            "dock_0_disassembly_1"
          ],
          "target": [
            "dock_0_coupler_0",
            "dock_0_coupler_1"
          ],
          "weight": 1.0,
          "component": "coupler",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_0_coupler_0",
            "dock_0_coupler_1"
          ],
          "target": [
            "dock_0_assembly_0",
            "dock_0_assembly_1"
          ],
          "weight": 1.0,
          "component": "coupler",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_0_disassembly_0",
            "dock_0_disassembly_1"
          ],
          "target": [
            "dock_0_brake_valve_0",
            "dock_0_brake_valve_1"
          ],
          "weight": 1.0,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_0_brake_valve_0",
            "dock_0_brake_valve_1"
          ],
          "target": [
            "dock_0_assembly_0",
            "dock_0_assembly_1"
          ],
          "weight": 1.0,
          "component": "brake_valve",
          "vehicle_class_id": null
        }
      ],
      "recommendation": {
        "authority_level": "A0_FIXED_STRICT",
        "a1_mode": null,
        "arm_id": "B4_Fair",
        "rule_id": "R_FAIR_DISPATCH_A0",
        "rationale": {
          "planned_fleet_size": 20,
          "maturity_blockers": [
            "Missing authored formal six-graph runtime bundle"
          ],
          "selector_a1_rejection_reasons": [],
          "named_opposing_resources_relieved": [],
          "a1_v2_capacity_gate": {
            "a1_version": "A1_v2",
            "admitted": false,
            "connectivity_ok": true,
            "named_opposing_resources_relieved": [],
            "binding_choke_before": "lane:aisle_0_4--aisle_0_5:forward",
            "choke_class": "opposing_corridor",
            "opposing_work_edges": [
              [
                "aisle_0_0",
                "aisle_0_1"
              ],
              [
                "aisle_0_0",
                "lead_0_disassembly"
              ],
              [
                "aisle_0_1",
                "aisle_0_2"
              ],
              [
                "aisle_0_1",
                "lead_0_bogie"
              ],
              [
                "aisle_0_2",
                "aisle_0_3"
              ],
              [
                "aisle_0_2",
                "lead_0_wheelset"
              ],
              [
                "aisle_0_3",
                "aisle_0_4"
              ],
              [
                "aisle_0_3",
                "lead_0_coupler"
              ],
              [
                "aisle_0_4",
                "aisle_0_5"
              ],
              [
                "aisle_0_4",
                "lead_0_brake_valve"
              ],
              [
                "aisle_0_5",
                "lead_0_assembly"
              ],
              [
                "dock_0_assembly_0",
                "lead_0_assembly"
              ],
              [
                "dock_0_bogie_0",
                "lead_0_bogie"
              ],
              [
                "dock_0_brake_valve_0",
                "lead_0_brake_valve"
              ],
              [
                "dock_0_coupler_0",
                "lead_0_coupler"
              ],
              [
                "dock_0_disassembly_0",
                "lead_0_disassembly"
              ],
              [
                "dock_0_wheelset_0",
                "lead_0_wheelset"
              ]
            ],
            "eligible_physical_cycle_count": 0,
            "vehicle_flow_before": {
              "loaded_travel_work_s": 701.1978909794008,
              "empty_travel_work_s": 585.2351888759435,
              "max_vehicle_imbalance": 0.0,
              "opposing_work_s": {
                "opposing:aisle_0_0:aisle_0_1": 93.85449735449734,
                "opposing:aisle_0_0:lead_0_disassembly": 28.87830687830688,
                "opposing:aisle_0_1:aisle_0_2": 93.85449735449734,
                "opposing:aisle_0_1:lead_0_bogie": 10.0,
                "opposing:aisle_0_2:aisle_0_3": 93.85449735449734,
                "opposing:aisle_0_2:lead_0_wheelset": 7.619047619047619,
                "opposing:aisle_0_3:aisle_0_4": 93.85449735449734,
                "opposing:aisle_0_3:lead_0_coupler": 5.925925925925926,
                "opposing:aisle_0_4:aisle_0_5": 93.85449735449734,
                "opposing:aisle_0_4:lead_0_brake_valve": 5.333333333333333,
                "opposing:aisle_0_5:lead_0_assembly": 28.87830687830688,
                "opposing:dock_0_assembly_0:lead_0_assembly": 29.103044173421615,
                "opposing:dock_0_bogie_0:lead_0_bogie": 10.077822185373186,
                "opposing:dock_0_brake_valve_0:lead_0_brake_valve": 5.374838498865699,
                "opposing:dock_0_coupler_0:lead_0_coupler": 5.972042776517443,
                "opposing:dock_0_disassembly_0:lead_0_disassembly": 29.103044173421615,
                "opposing:dock_0_wheelset_0:lead_0_wheelset": 7.6783407126652845
              },
              "total_opposing_work_s": 643.2165399276722
            },
            "vehicle_flow_after": {
              "loaded_travel_work_s": 701.1978909794008,
              "empty_travel_work_s": 585.2351888759435,
              "max_vehicle_imbalance": 0.0,
              "opposing_work_s": {
                "opposing:aisle_0_0:aisle_0_1": 93.85449735449734,
                "opposing:aisle_0_0:lead_0_disassembly": 28.87830687830688,
                "opposing:aisle_0_1:aisle_0_2": 93.85449735449734,
                "opposing:aisle_0_1:lead_0_bogie": 10.0,
                "opposing:aisle_0_2:aisle_0_3": 93.85449735449734,
                "opposing:aisle_0_2:lead_0_wheelset": 7.619047619047619,
                "opposing:aisle_0_3:aisle_0_4": 93.85449735449734,
                "opposing:aisle_0_3:lead_0_coupler": 5.925925925925926,
                "opposing:aisle_0_4:aisle_0_5": 93.85449735449734,
                "opposing:aisle_0_4:lead_0_brake_valve": 5.333333333333333,
                "opposing:aisle_0_5:lead_0_assembly": 28.87830687830688,
                "opposing:dock_0_assembly_0:lead_0_assembly": 29.103044173421615,
                "opposing:dock_0_bogie_0:lead_0_bogie": 10.077822185373186,
                "opposing:dock_0_brake_valve_0:lead_0_brake_valve": 5.374838498865699,
                "opposing:dock_0_coupler_0:lead_0_coupler": 5.972042776517443,
                "opposing:dock_0_disassembly_0:lead_0_disassembly": 29.103044173421615,
                "opposing:dock_0_wheelset_0:lead_0_wheelset": 7.6783407126652845
              },
              "total_opposing_work_s": 643.2165399276722
            },
            "relocated_opposing_resources": [],
            "od_count": 8,
            "od_trip_time_cv": 0.41264816265062404,
            "loaded_mean_stretch": 1.0,
            "loaded_max_stretch": 1.0,
            "empty_mean_stretch": 1.0,
            "empty_max_stretch": 1.0,
            "demand_mean_stretch": 1.0,
            "max_critical_od_stretch": 1.0,
            "max_mean_demand_stretch_limit": 1.08,
            "max_critical_od_stretch_limit": 1.35,
            "chaining_mode": "continuous_chaining",
            "enforce_choke_and_stretch_gates": true,
            "u_tight_before": 516.8134135833018,
            "u_tight_after": 516.8134135833018,
            "rejection_reasons": [
              "no_eligible_physical_path_cycles"
            ],
            "rejected_candidates": []
          }
        },
        "features": {
          "scenario_id": "Workshop-E",
          "maturity_level": "MV4",
          "authored_fleet_cap": 120,
          "node_count": 36,
          "edge_count": 74,
          "cycle_rank": 2,
          "bridge_count": 24,
          "bridge_ratio": 0.6486486486486487,
          "choke_resource": "lane:aisle_0_4--aisle_0_5:forward",
          "choke_class": "opposing_corridor",
          "demand_opposing_edges": 17,
          "od_count": 8,
          "od_trip_time_cv": 0.41264816265062404,
          "a1_v2_admitted": false,
          "a1_v2_disabled_arcs": [],
          "a1_v2_demand_mean_stretch": 1.0,
          "a1_v2_max_od_stretch": 1.0,
          "u2_tight_jph": 516.8134135833018
        },
        "falsification_rule_ids": [
          "F3_MULTI_OD_FAIR_DISPATCH"
        ]
      },
      "physical_feedback": false
    },
    "Workshop-F": {
      "fleet": 20,
      "authored_fleet_cap": 116,
      "source": null,
      "asset_sha256": null,
      "od_demands": [
        {
          "source": [
            "dock_0_disassembly_0",
            "dock_0_disassembly_1",
            "dock_0_disassembly_2",
            "dock_1_disassembly_0",
            "dock_1_disassembly_1",
            "dock_1_disassembly_2",
            "dock_2_disassembly_0",
            "dock_2_disassembly_1",
            "dock_2_disassembly_2",
            "dock_3_disassembly_0",
            "dock_3_disassembly_1",
            "dock_3_disassembly_2"
          ],
          "target": [
            "dock_0_bogie_0",
            "dock_0_bogie_1",
            "dock_0_bogie_2",
            "dock_1_bogie_0",
            "dock_1_bogie_1",
            "dock_1_bogie_2",
            "dock_2_bogie_0",
            "dock_2_bogie_1",
            "dock_2_bogie_2",
            "dock_3_bogie_0",
            "dock_3_bogie_1",
            "dock_3_bogie_2"
          ],
          "weight": 1.0,
          "component": "bogie",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_0_bogie_0",
            "dock_0_bogie_1",
            "dock_0_bogie_2",
            "dock_1_bogie_0",
            "dock_1_bogie_1",
            "dock_1_bogie_2",
            "dock_2_bogie_0",
            "dock_2_bogie_1",
            "dock_2_bogie_2",
            "dock_3_bogie_0",
            "dock_3_bogie_1",
            "dock_3_bogie_2"
          ],
          "target": [
            "dock_0_assembly_0",
            "dock_0_assembly_1",
            "dock_0_assembly_2",
            "dock_1_assembly_0",
            "dock_1_assembly_1",
            "dock_1_assembly_2",
            "dock_2_assembly_0",
            "dock_2_assembly_1",
            "dock_2_assembly_2",
            "dock_3_assembly_0",
            "dock_3_assembly_1",
            "dock_3_assembly_2"
          ],
          "weight": 1.0,
          "component": "bogie",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_0_disassembly_0",
            "dock_0_disassembly_1",
            "dock_0_disassembly_2",
            "dock_1_disassembly_0",
            "dock_1_disassembly_1",
            "dock_1_disassembly_2",
            "dock_2_disassembly_0",
            "dock_2_disassembly_1",
            "dock_2_disassembly_2",
            "dock_3_disassembly_0",
            "dock_3_disassembly_1",
            "dock_3_disassembly_2"
          ],
          "target": [
            "dock_0_wheelset_0",
            "dock_0_wheelset_1",
            "dock_0_wheelset_2",
            "dock_1_wheelset_0",
            "dock_1_wheelset_1",
            "dock_1_wheelset_2",
            "dock_2_wheelset_0",
            "dock_2_wheelset_1",
            "dock_2_wheelset_2",
            "dock_3_wheelset_0",
            "dock_3_wheelset_1",
            "dock_3_wheelset_2"
          ],
          "weight": 1.0,
          "component": "wheelset",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_0_wheelset_0",
            "dock_0_wheelset_1",
            "dock_0_wheelset_2",
            "dock_1_wheelset_0",
            "dock_1_wheelset_1",
            "dock_1_wheelset_2",
            "dock_2_wheelset_0",
            "dock_2_wheelset_1",
            "dock_2_wheelset_2",
            "dock_3_wheelset_0",
            "dock_3_wheelset_1",
            "dock_3_wheelset_2"
          ],
          "target": [
            "dock_0_assembly_0",
            "dock_0_assembly_1",
            "dock_0_assembly_2",
            "dock_1_assembly_0",
            "dock_1_assembly_1",
            "dock_1_assembly_2",
            "dock_2_assembly_0",
            "dock_2_assembly_1",
            "dock_2_assembly_2",
            "dock_3_assembly_0",
            "dock_3_assembly_1",
            "dock_3_assembly_2"
          ],
          "weight": 1.0,
          "component": "wheelset",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_0_disassembly_0",
            "dock_0_disassembly_1",
            "dock_0_disassembly_2",
            "dock_1_disassembly_0",
            "dock_1_disassembly_1",
            "dock_1_disassembly_2",
            "dock_2_disassembly_0",
            "dock_2_disassembly_1",
            "dock_2_disassembly_2",
            "dock_3_disassembly_0",
            "dock_3_disassembly_1",
            "dock_3_disassembly_2"
          ],
          "target": [
            "dock_0_coupler_0",
            "dock_0_coupler_1",
            "dock_0_coupler_2",
            "dock_1_coupler_0",
            "dock_1_coupler_1",
            "dock_1_coupler_2",
            "dock_2_coupler_0",
            "dock_2_coupler_1",
            "dock_2_coupler_2",
            "dock_3_coupler_0",
            "dock_3_coupler_1",
            "dock_3_coupler_2"
          ],
          "weight": 1.0,
          "component": "coupler",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_0_coupler_0",
            "dock_0_coupler_1",
            "dock_0_coupler_2",
            "dock_1_coupler_0",
            "dock_1_coupler_1",
            "dock_1_coupler_2",
            "dock_2_coupler_0",
            "dock_2_coupler_1",
            "dock_2_coupler_2",
            "dock_3_coupler_0",
            "dock_3_coupler_1",
            "dock_3_coupler_2"
          ],
          "target": [
            "dock_0_assembly_0",
            "dock_0_assembly_1",
            "dock_0_assembly_2",
            "dock_1_assembly_0",
            "dock_1_assembly_1",
            "dock_1_assembly_2",
            "dock_2_assembly_0",
            "dock_2_assembly_1",
            "dock_2_assembly_2",
            "dock_3_assembly_0",
            "dock_3_assembly_1",
            "dock_3_assembly_2"
          ],
          "weight": 1.0,
          "component": "coupler",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_0_disassembly_0",
            "dock_0_disassembly_1",
            "dock_0_disassembly_2",
            "dock_1_disassembly_0",
            "dock_1_disassembly_1",
            "dock_1_disassembly_2",
            "dock_2_disassembly_0",
            "dock_2_disassembly_1",
            "dock_2_disassembly_2",
            "dock_3_disassembly_0",
            "dock_3_disassembly_1",
            "dock_3_disassembly_2"
          ],
          "target": [
            "dock_0_brake_valve_0",
            "dock_0_brake_valve_1",
            "dock_0_brake_valve_2",
            "dock_1_brake_valve_0",
            "dock_1_brake_valve_1",
            "dock_1_brake_valve_2",
            "dock_2_brake_valve_0",
            "dock_2_brake_valve_1",
            "dock_2_brake_valve_2",
            "dock_3_brake_valve_0",
            "dock_3_brake_valve_1",
            "dock_3_brake_valve_2"
          ],
          "weight": 1.0,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": [
            "dock_0_brake_valve_0",
            "dock_0_brake_valve_1",
            "dock_0_brake_valve_2",
            "dock_1_brake_valve_0",
            "dock_1_brake_valve_1",
            "dock_1_brake_valve_2",
            "dock_2_brake_valve_0",
            "dock_2_brake_valve_1",
            "dock_2_brake_valve_2",
            "dock_3_brake_valve_0",
            "dock_3_brake_valve_1",
            "dock_3_brake_valve_2"
          ],
          "target": [
            "dock_0_assembly_0",
            "dock_0_assembly_1",
            "dock_0_assembly_2",
            "dock_1_assembly_0",
            "dock_1_assembly_1",
            "dock_1_assembly_2",
            "dock_2_assembly_0",
            "dock_2_assembly_1",
            "dock_2_assembly_2",
            "dock_3_assembly_0",
            "dock_3_assembly_1",
            "dock_3_assembly_2"
          ],
          "weight": 1.0,
          "component": "brake_valve",
          "vehicle_class_id": null
        }
      ],
      "recommendation": {
        "authority_level": "A0_FIXED_STRICT",
        "a1_mode": null,
        "arm_id": "B4_Fair",
        "rule_id": "R_FAIR_DISPATCH_A0",
        "rationale": {
          "planned_fleet_size": 20,
          "maturity_blockers": [
            "Missing authored formal six-graph runtime bundle"
          ],
          "selector_a1_rejection_reasons": [],
          "named_opposing_resources_relieved": [],
          "a1_v2_capacity_gate": {
            "a1_version": "A1_v2",
            "admitted": false,
            "connectivity_ok": true,
            "named_opposing_resources_relieved": [],
            "binding_choke_before": "fleet:little_law",
            "choke_class": "fleet_little",
            "opposing_work_edges": [
              [
                "aisle_0_0",
                "aisle_0_1"
              ],
              [
                "aisle_0_0",
                "lead_0_disassembly"
              ],
              [
                "aisle_0_1",
                "aisle_0_2"
              ],
              [
                "aisle_0_2",
                "aisle_0_3"
              ],
              [
                "aisle_0_2",
                "lead_0_wheelset"
              ],
              [
                "aisle_0_3",
                "aisle_0_4"
              ],
              [
                "aisle_0_4",
                "aisle_0_5"
              ],
              [
                "aisle_0_5",
                "lead_0_assembly"
              ],
              [
                "aisle_1_0",
                "aisle_1_1"
              ],
              [
                "aisle_1_0",
                "lead_1_disassembly"
              ],
              [
                "aisle_1_1",
                "aisle_1_2"
              ],
              [
                "aisle_1_1",
                "lead_1_bogie"
              ],
              [
                "aisle_1_2",
                "aisle_1_3"
              ],
              [
                "aisle_1_3",
                "aisle_1_4"
              ],
              [
                "aisle_1_4",
                "aisle_1_5"
              ],
              [
                "aisle_1_5",
                "lead_1_assembly"
              ],
              [
                "aisle_2_0",
                "aisle_2_1"
              ],
              [
                "aisle_2_0",
                "lead_2_disassembly"
              ],
              [
                "aisle_2_1",
                "aisle_2_2"
              ],
              [
                "aisle_2_2",
                "aisle_2_3"
              ],
              [
                "aisle_2_3",
                "aisle_2_4"
              ],
              [
                "aisle_2_3",
                "lead_2_coupler"
              ],
              [
                "aisle_2_4",
                "aisle_2_5"
              ],
              [
                "aisle_2_4",
                "lead_2_brake_valve"
              ],
              [
                "aisle_2_5",
                "lead_2_assembly"
              ],
              [
                "dock_0_assembly_0",
                "lead_0_assembly"
              ],
              [
                "dock_0_disassembly_0",
                "lead_0_disassembly"
              ],
              [
                "dock_0_wheelset_0",
                "lead_0_wheelset"
              ],
              [
                "dock_1_assembly_0",
                "lead_1_assembly"
              ],
              [
                "dock_1_bogie_0",
                "lead_1_bogie"
              ],
              [
                "dock_1_disassembly_0",
                "lead_1_disassembly"
              ],
              [
                "dock_2_assembly_0",
                "lead_2_assembly"
              ],
              [
                "dock_2_brake_valve_0",
                "lead_2_brake_valve"
              ],
              [
                "dock_2_coupler_0",
                "lead_2_coupler"
              ],
              [
                "dock_2_disassembly_0",
                "lead_2_disassembly"
              ]
            ],
            "eligible_physical_cycle_count": 0,
            "vehicle_flow_before": {
              "loaded_travel_work_s": 701.1978909794009,
              "empty_travel_work_s": 585.2351888759438,
              "max_vehicle_imbalance": 0.0,
              "opposing_work_s": {
                "opposing:aisle_0_0:aisle_0_1": 24.76190476190476,
                "opposing:aisle_0_0:lead_0_disassembly": 7.619047619047619,
                "opposing:aisle_0_1:aisle_0_2": 24.76190476190476,
                "opposing:aisle_0_2:aisle_0_3": 24.76190476190476,
                "opposing:aisle_0_2:lead_0_wheelset": 7.619047619047619,
                "opposing:aisle_0_3:aisle_0_4": 24.76190476190476,
                "opposing:aisle_0_4:aisle_0_5": 24.76190476190476,
                "opposing:aisle_0_5:lead_0_assembly": 7.619047619047619,
                "opposing:aisle_1_0:aisle_1_1": 32.5,
                "opposing:aisle_1_0:lead_1_disassembly": 10.0,
                "opposing:aisle_1_1:aisle_1_2": 32.5,
                "opposing:aisle_1_1:lead_1_bogie": 10.0,
                "opposing:aisle_1_2:aisle_1_3": 32.5,
                "opposing:aisle_1_3:aisle_1_4": 32.5,
                "opposing:aisle_1_4:aisle_1_5": 32.5,
                "opposing:aisle_1_5:lead_1_assembly": 10.0,
                "opposing:aisle_2_0:aisle_2_1": 36.592592592592595,
                "opposing:aisle_2_0:lead_2_disassembly": 11.25925925925926,
                "opposing:aisle_2_1:aisle_2_2": 36.592592592592595,
                "opposing:aisle_2_2:aisle_2_3": 36.592592592592595,
                "opposing:aisle_2_3:aisle_2_4": 36.592592592592595,
                "opposing:aisle_2_3:lead_2_coupler": 5.925925925925926,
                "opposing:aisle_2_4:aisle_2_5": 36.592592592592595,
                "opposing:aisle_2_4:lead_2_brake_valve": 5.333333333333333,
                "opposing:aisle_2_5:lead_2_assembly": 11.25925925925926,
                "opposing:dock_0_assembly_0:lead_0_assembly": 7.6783407126652845,
                "opposing:dock_0_disassembly_0:lead_0_disassembly": 7.6783407126652845,
                "opposing:dock_0_wheelset_0:lead_0_wheelset": 7.6783407126652845,
                "opposing:dock_1_assembly_0:lead_1_assembly": 10.077822185373186,
                "opposing:dock_1_bogie_0:lead_1_bogie": 10.077822185373186,
                "opposing:dock_1_disassembly_0:lead_1_disassembly": 10.077822185373186,
                "opposing:dock_2_assembly_0:lead_2_assembly": 11.346881275383144,
                "opposing:dock_2_brake_valve_0:lead_2_brake_valve": 5.374838498865699,
                "opposing:dock_2_coupler_0:lead_2_coupler": 5.972042776517443,
                "opposing:dock_2_disassembly_0:lead_2_disassembly": 11.346881275383144
              },
              "total_opposing_work_s": 643.2165399276722
            },
            "vehicle_flow_after": {
              "loaded_travel_work_s": 701.1978909794009,
              "empty_travel_work_s": 585.2351888759438,
              "max_vehicle_imbalance": 0.0,
              "opposing_work_s": {
                "opposing:aisle_0_0:aisle_0_1": 24.76190476190476,
                "opposing:aisle_0_0:lead_0_disassembly": 7.619047619047619,
                "opposing:aisle_0_1:aisle_0_2": 24.76190476190476,
                "opposing:aisle_0_2:aisle_0_3": 24.76190476190476,
                "opposing:aisle_0_2:lead_0_wheelset": 7.619047619047619,
                "opposing:aisle_0_3:aisle_0_4": 24.76190476190476,
                "opposing:aisle_0_4:aisle_0_5": 24.76190476190476,
                "opposing:aisle_0_5:lead_0_assembly": 7.619047619047619,
                "opposing:aisle_1_0:aisle_1_1": 32.5,
                "opposing:aisle_1_0:lead_1_disassembly": 10.0,
                "opposing:aisle_1_1:aisle_1_2": 32.5,
                "opposing:aisle_1_1:lead_1_bogie": 10.0,
                "opposing:aisle_1_2:aisle_1_3": 32.5,
                "opposing:aisle_1_3:aisle_1_4": 32.5,
                "opposing:aisle_1_4:aisle_1_5": 32.5,
                "opposing:aisle_1_5:lead_1_assembly": 10.0,
                "opposing:aisle_2_0:aisle_2_1": 36.592592592592595,
                "opposing:aisle_2_0:lead_2_disassembly": 11.25925925925926,
                "opposing:aisle_2_1:aisle_2_2": 36.592592592592595,
                "opposing:aisle_2_2:aisle_2_3": 36.592592592592595,
                "opposing:aisle_2_3:aisle_2_4": 36.592592592592595,
                "opposing:aisle_2_3:lead_2_coupler": 5.925925925925926,
                "opposing:aisle_2_4:aisle_2_5": 36.592592592592595,
                "opposing:aisle_2_4:lead_2_brake_valve": 5.333333333333333,
                "opposing:aisle_2_5:lead_2_assembly": 11.25925925925926,
                "opposing:dock_0_assembly_0:lead_0_assembly": 7.6783407126652845,
                "opposing:dock_0_disassembly_0:lead_0_disassembly": 7.6783407126652845,
                "opposing:dock_0_wheelset_0:lead_0_wheelset": 7.6783407126652845,
                "opposing:dock_1_assembly_0:lead_1_assembly": 10.077822185373186,
                "opposing:dock_1_bogie_0:lead_1_bogie": 10.077822185373186,
                "opposing:dock_1_disassembly_0:lead_1_disassembly": 10.077822185373186,
                "opposing:dock_2_assembly_0:lead_2_assembly": 11.346881275383144,
                "opposing:dock_2_brake_valve_0:lead_2_brake_valve": 5.374838498865699,
                "opposing:dock_2_coupler_0:lead_2_coupler": 5.972042776517443,
                "opposing:dock_2_disassembly_0:lead_2_disassembly": 11.346881275383144
              },
              "total_opposing_work_s": 643.2165399276722
            },
            "relocated_opposing_resources": [],
            "od_count": 8,
            "od_trip_time_cv": 0.41264816265062404,
            "loaded_mean_stretch": 1.0,
            "loaded_max_stretch": 1.0,
            "empty_mean_stretch": 1.0,
            "empty_max_stretch": 1.0,
            "demand_mean_stretch": 1.0,
            "max_critical_od_stretch": 1.0,
            "max_mean_demand_stretch_limit": 1.08,
            "max_critical_od_stretch_limit": 1.35,
            "chaining_mode": "continuous_chaining",
            "enforce_choke_and_stretch_gates": true,
            "u_tight_before": 672.7426863090853,
            "u_tight_after": 672.7426863090853,
            "rejection_reasons": [
              "no_eligible_physical_path_cycles"
            ],
            "rejected_candidates": []
          }
        },
        "features": {
          "scenario_id": "Workshop-F",
          "maturity_level": "MV4",
          "authored_fleet_cap": 128,
          "node_count": 128,
          "edge_count": 284,
          "cycle_rank": 15,
          "bridge_count": 104,
          "bridge_ratio": 0.7323943661971831,
          "choke_resource": "fleet:little_law",
          "choke_class": "fleet_little",
          "demand_opposing_edges": 35,
          "od_count": 8,
          "od_trip_time_cv": 0.41264816265062404,
          "a1_v2_admitted": false,
          "a1_v2_disabled_arcs": [],
          "a1_v2_demand_mean_stretch": 1.0,
          "a1_v2_max_od_stretch": 1.0,
          "u2_tight_jph": 672.7426863090853
        },
        "falsification_rule_ids": [
          "F3_MULTI_OD_FAIR_DISPATCH"
        ]
      },
      "physical_feedback": false
    },
    "railway01": {
      "fleet": 2,
      "authored_fleet_cap": 2,
      "source": null,
      "asset_sha256": "62368187d0aa50befbb29cbb5288fd17ba525f8186d4154a1bfa7c700a566a8f",
      "od_demands": [
        {
          "source": "D_DISASSEMBLY",
          "target": "D_BRAKE",
          "weight": 1.0,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": "D_BRAKE",
          "target": "D_DISASSEMBLY",
          "weight": 1.0,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": "D_STORE",
          "target": "D_WHEELSET",
          "weight": 1.0,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": "D_WHEELSET",
          "target": "D_STORE",
          "weight": 1.0,
          "component": "brake_valve",
          "vehicle_class_id": null
        }
      ],
      "recommendation": {
        "authority_level": "A0_FIXED_STRICT",
        "a1_mode": null,
        "arm_id": "B4_Fair",
        "rule_id": "R_FAIR_DISPATCH_A0",
        "rationale": {
          "planned_fleet_size": 2,
          "maturity_blockers": [
            "Missing class-qualified business route evidence for assembly, coupler, disassembly",
            "bogie lacks a complete Heavy_Bogie_AGV work cycle between authored docks",
            "wheelset lacks a complete Heavy_Wheelset_AGV work cycle between authored docks",
            "coupler lacks a complete Medium_Coupler_AGV work cycle between authored docks"
          ],
          "selector_a1_rejection_reasons": [],
          "named_opposing_resources_relieved": [],
          "a1_v2_capacity_gate": {
            "a1_version": "A1_v2",
            "admitted": false,
            "connectivity_ok": false,
            "named_opposing_resources_relieved": [],
            "binding_choke_before": "fleet:little_law",
            "choke_class": "fleet_little",
            "opposing_work_edges": [
              [
                "CH_BRAKE_0__tile_134",
                "CH_BRAKE_0__tile_135"
              ],
              [
                "CH_BRAKE_0__tile_134",
                "J_N_85"
              ],
              [
                "CH_BRAKE_0__tile_135",
                "R_BRAKE"
              ],
              [
                "CH_BRAKE_1__tile_136",
                "Q_BRAKE"
              ],
              [
                "CH_BRAKE_1__tile_136",
                "R_BRAKE"
              ],
              [
                "CH_DISASSEMBLY_0__tile_146",
                "CH_DISASSEMBLY_0__tile_147"
              ],
              [
                "CH_DISASSEMBLY_0__tile_146",
                "J_S_8"
              ],
              [
                "CH_DISASSEMBLY_0__tile_147",
                "R_DISASSEMBLY"
              ],
              [
                "CH_DISASSEMBLY_1__tile_148",
                "Q_DISASSEMBLY"
              ],
              [
                "CH_DISASSEMBLY_1__tile_148",
                "R_DISASSEMBLY"
              ],
              [
                "CH_N_1__tile_103",
                "J_N_65"
              ],
              [
                "CH_N_2__tile_104",
                "J_N_65"
              ],
              [
                "CH_N_2__tile_105",
                "J_N_85"
              ],
              [
                "CH_STORE_0__tile_150",
                "CH_STORE_0__tile_151"
              ],
              [
                "CH_STORE_0__tile_150",
                "J_S_45"
              ],
              [
                "CH_STORE_0__tile_151",
                "R_STORE"
              ],
              [
                "CH_STORE_1__tile_152",
                "Q_STORE"
              ],
              [
                "CH_STORE_1__tile_152",
                "R_STORE"
              ],
              [
                "CH_S_0__tile_86",
                "CH_S_0__tile_87"
              ],
              [
                "CH_S_0__tile_86",
                "J_S_8"
              ],
              [
                "CH_S_0__tile_87",
                "J_S_25"
              ],
              [
                "CH_S_1__tile_88",
                "J_S_25"
              ],
              [
                "CH_S_1__tile_89",
                "J_S_45"
              ],
              [
                "CH_S_2__tile_90",
                "J_S_45"
              ],
              [
                "CH_WHEELSET_0__tile_130",
                "CH_WHEELSET_0__tile_131"
              ],
              [
                "CH_WHEELSET_0__tile_130",
                "J_N_65"
              ],
              [
                "CH_WHEELSET_0__tile_131",
                "R_WHEELSET"
              ],
              [
                "CH_WHEELSET_1__tile_132",
                "Q_WHEELSET"
              ],
              [
                "CH_WHEELSET_1__tile_132",
                "R_WHEELSET"
              ],
              [
                "CH_X_0__tile_110",
                "J_S_25"
              ],
              [
                "CH_X_1__tile_112",
                "J_S_45"
              ],
              [
                "CH_X_2__tile_115",
                "J_N_65"
              ],
              [
                "CH_X_3__tile_117",
                "J_N_85"
              ],
              [
                "D_BRAKE",
                "Q_BRAKE"
              ],
              [
                "D_DISASSEMBLY",
                "Q_DISASSEMBLY"
              ],
              [
                "D_STORE",
                "Q_STORE"
              ],
              [
                "D_WHEELSET",
                "Q_WHEELSET"
              ]
            ],
            "eligible_physical_cycle_count": 15,
            "vehicle_flow_before": {
              "loaded_travel_work_s": 448.00000000000006,
              "empty_travel_work_s": 0.0,
              "max_vehicle_imbalance": 0.0,
              "opposing_work_s": {
                "conflict:bay_spur_BRAKE:intersection_CH_BRAKE_RET_bend_1__W_BRAKE": 12.775000000000006,
                "conflict:bay_spur_BRAKE:intersection_CH_BRAKE_RET_bend_2__R_BRAKE": 15.25,
                "conflict:bay_spur_BRAKE:intersection_J_N_85": 15.375,
                "conflict:bay_spur_DISASSEMBLY:intersection_CH_DISASSEMBLY_RET_bend_1__W_DISASSEMBLY": 12.774999999999997,
                "conflict:bay_spur_DISASSEMBLY:intersection_CH_DISASSEMBLY_RET_bend_2__R_DISASSEMBLY": 15.25,
                "conflict:bay_spur_DISASSEMBLY:intersection_J_S_8": 15.374999999999996,
                "conflict:bay_spur_STORE:intersection_CH_STORE_RET_bend_1__W_STORE": 12.774999999999997,
                "conflict:bay_spur_STORE:intersection_CH_STORE_RET_bend_2__R_STORE": 15.25,
                "conflict:bay_spur_STORE:intersection_J_S_45": 15.774999999999997,
                "conflict:bay_spur_WHEELSET:intersection_CH_WHEELSET_RET_bend_1__W_WHEELSET": 12.775000000000006,
                "conflict:bay_spur_WHEELSET:intersection_CH_WHEELSET_RET_bend_2__R_WHEELSET": 15.25,
                "conflict:bay_spur_WHEELSET:intersection_J_N_65": 15.775000000000006,
                "corridor:corridor_CH_S_0": 14.799999999999999,
                "group:bay_spur_BRAKE": 12.775000000000006,
                "group:bay_spur_DISASSEMBLY": 12.774999999999997,
                "group:bay_spur_STORE": 12.774999999999997,
                "group:bay_spur_WHEELSET": 12.775000000000006,
                "group:intersection_CH_BRAKE_RET_bend_2__R_BRAKE": 2.4749999999999943,
                "group:intersection_CH_DISASSEMBLY_RET_bend_2__R_DISASSEMBLY": 2.475000000000003,
                "group:intersection_CH_STORE_RET_bend_2__R_STORE": 2.475000000000003,
                "group:intersection_CH_WHEELSET_RET_bend_2__R_WHEELSET": 2.4749999999999943,
                "group:intersection_J_N_65": 3.0,
                "group:intersection_J_N_85": 2.5999999999999943,
                "group:intersection_J_S_25": 2.200000000000003,
                "group:intersection_J_S_45": 3.0,
                "group:intersection_J_S_8": 2.5999999999999996,
                "lane:CH_BRAKE_0__078:CH_BRAKE_0__tile_134:J_N_85": 1.5,
                "lane:CH_BRAKE_0__079:CH_BRAKE_0__tile_134:CH_BRAKE_0__tile_135": 0.3999999999999986,
                "lane:CH_BRAKE_0__080:CH_BRAKE_0__tile_135:R_BRAKE": 1.1000000000000014,
                "lane:CH_BRAKE_1__081:CH_BRAKE_1__tile_136:R_BRAKE": 1.374999999999993,
                "lane:CH_BRAKE_1__082:CH_BRAKE_1__tile_136:Q_BRAKE": 4.875000000000007,
                "lane:CH_BRAKE_2__083:D_BRAKE:Q_BRAKE": 7.5,
                "lane:CH_DISASSEMBLY_0__102:CH_DISASSEMBLY_0__tile_146:J_S_8": 1.5,
                "lane:CH_DISASSEMBLY_0__103:CH_DISASSEMBLY_0__tile_146:CH_DISASSEMBLY_0__tile_147": 0.3999999999999986,
                "lane:CH_DISASSEMBLY_0__104:CH_DISASSEMBLY_0__tile_147:R_DISASSEMBLY": 1.1000000000000014,
                "lane:CH_DISASSEMBLY_1__105:CH_DISASSEMBLY_1__tile_148:R_DISASSEMBLY": 1.3750000000000018,
                "lane:CH_DISASSEMBLY_1__106:CH_DISASSEMBLY_1__tile_148:Q_DISASSEMBLY": 4.874999999999998,
                "lane:CH_DISASSEMBLY_2__107:D_DISASSEMBLY:Q_DISASSEMBLY": 7.5,
                "lane:CH_STORE_0__110:CH_STORE_0__tile_150:J_S_45": 1.5,
                "lane:CH_STORE_0__111:CH_STORE_0__tile_150:CH_STORE_0__tile_151": 0.3999999999999986,
                "lane:CH_STORE_0__112:CH_STORE_0__tile_151:R_STORE": 1.1000000000000014,
                "lane:CH_STORE_1__113:CH_STORE_1__tile_152:R_STORE": 1.3750000000000018,
                "lane:CH_STORE_1__114:CH_STORE_1__tile_152:Q_STORE": 4.874999999999998,
                "lane:CH_STORE_2__115:D_STORE:Q_STORE": 7.5,
                "lane:CH_S_0__000:CH_S_0__tile_86:J_S_8": 1.0999999999999996,
                "lane:CH_S_0__001:CH_S_0__tile_86:CH_S_0__tile_87": 14.799999999999999,
                "lane:CH_S_0__002:CH_S_0__tile_87:J_S_25": 1.1000000000000014,
                "lane:CH_WHEELSET_0__070:CH_WHEELSET_0__tile_130:J_N_65": 1.5,
                "lane:CH_WHEELSET_0__071:CH_WHEELSET_0__tile_130:CH_WHEELSET_0__tile_131": 0.3999999999999986,
                "lane:CH_WHEELSET_0__072:CH_WHEELSET_0__tile_131:R_WHEELSET": 1.1000000000000014,
                "lane:CH_WHEELSET_1__073:CH_WHEELSET_1__tile_132:R_WHEELSET": 1.374999999999993,
                "lane:CH_WHEELSET_1__074:CH_WHEELSET_1__tile_132:Q_WHEELSET": 4.875000000000007,
                "lane:CH_WHEELSET_2__075:D_WHEELSET:Q_WHEELSET": 7.5
              },
              "total_opposing_work_s": 332.8
            },
            "vehicle_flow_after": {
              "loaded_travel_work_s": 448.00000000000006,
              "empty_travel_work_s": 0.0,
              "max_vehicle_imbalance": 0.0,
              "opposing_work_s": {
                "conflict:bay_spur_BRAKE:intersection_CH_BRAKE_RET_bend_1__W_BRAKE": 12.775000000000006,
                "conflict:bay_spur_BRAKE:intersection_CH_BRAKE_RET_bend_2__R_BRAKE": 15.25,
                "conflict:bay_spur_BRAKE:intersection_J_N_85": 15.375,
                "conflict:bay_spur_DISASSEMBLY:intersection_CH_DISASSEMBLY_RET_bend_1__W_DISASSEMBLY": 12.774999999999997,
                "conflict:bay_spur_DISASSEMBLY:intersection_CH_DISASSEMBLY_RET_bend_2__R_DISASSEMBLY": 15.25,
                "conflict:bay_spur_DISASSEMBLY:intersection_J_S_8": 15.374999999999996,
                "conflict:bay_spur_STORE:intersection_CH_STORE_RET_bend_1__W_STORE": 12.774999999999997,
                "conflict:bay_spur_STORE:intersection_CH_STORE_RET_bend_2__R_STORE": 15.25,
                "conflict:bay_spur_STORE:intersection_J_S_45": 15.774999999999997,
                "conflict:bay_spur_WHEELSET:intersection_CH_WHEELSET_RET_bend_1__W_WHEELSET": 12.775000000000006,
                "conflict:bay_spur_WHEELSET:intersection_CH_WHEELSET_RET_bend_2__R_WHEELSET": 15.25,
                "conflict:bay_spur_WHEELSET:intersection_J_N_65": 15.775000000000006,
                "corridor:corridor_CH_S_0": 14.799999999999999,
                "group:bay_spur_BRAKE": 12.775000000000006,
                "group:bay_spur_DISASSEMBLY": 12.774999999999997,
                "group:bay_spur_STORE": 12.774999999999997,
                "group:bay_spur_WHEELSET": 12.775000000000006,
                "group:intersection_CH_BRAKE_RET_bend_2__R_BRAKE": 2.4749999999999943,
                "group:intersection_CH_DISASSEMBLY_RET_bend_2__R_DISASSEMBLY": 2.475000000000003,
                "group:intersection_CH_STORE_RET_bend_2__R_STORE": 2.475000000000003,
                "group:intersection_CH_WHEELSET_RET_bend_2__R_WHEELSET": 2.4749999999999943,
                "group:intersection_J_N_65": 3.0,
                "group:intersection_J_N_85": 2.5999999999999943,
                "group:intersection_J_S_25": 2.200000000000003,
                "group:intersection_J_S_45": 3.0,
                "group:intersection_J_S_8": 2.5999999999999996,
                "lane:CH_BRAKE_0__078:CH_BRAKE_0__tile_134:J_N_85": 1.5,
                "lane:CH_BRAKE_0__079:CH_BRAKE_0__tile_134:CH_BRAKE_0__tile_135": 0.3999999999999986,
                "lane:CH_BRAKE_0__080:CH_BRAKE_0__tile_135:R_BRAKE": 1.1000000000000014,
                "lane:CH_BRAKE_1__081:CH_BRAKE_1__tile_136:R_BRAKE": 1.374999999999993,
                "lane:CH_BRAKE_1__082:CH_BRAKE_1__tile_136:Q_BRAKE": 4.875000000000007,
                "lane:CH_BRAKE_2__083:D_BRAKE:Q_BRAKE": 7.5,
                "lane:CH_DISASSEMBLY_0__102:CH_DISASSEMBLY_0__tile_146:J_S_8": 1.5,
                "lane:CH_DISASSEMBLY_0__103:CH_DISASSEMBLY_0__tile_146:CH_DISASSEMBLY_0__tile_147": 0.3999999999999986,
                "lane:CH_DISASSEMBLY_0__104:CH_DISASSEMBLY_0__tile_147:R_DISASSEMBLY": 1.1000000000000014,
                "lane:CH_DISASSEMBLY_1__105:CH_DISASSEMBLY_1__tile_148:R_DISASSEMBLY": 1.3750000000000018,
                "lane:CH_DISASSEMBLY_1__106:CH_DISASSEMBLY_1__tile_148:Q_DISASSEMBLY": 4.874999999999998,
                "lane:CH_DISASSEMBLY_2__107:D_DISASSEMBLY:Q_DISASSEMBLY": 7.5,
                "lane:CH_STORE_0__110:CH_STORE_0__tile_150:J_S_45": 1.5,
                "lane:CH_STORE_0__111:CH_STORE_0__tile_150:CH_STORE_0__tile_151": 0.3999999999999986,
                "lane:CH_STORE_0__112:CH_STORE_0__tile_151:R_STORE": 1.1000000000000014,
                "lane:CH_STORE_1__113:CH_STORE_1__tile_152:R_STORE": 1.3750000000000018,
                "lane:CH_STORE_1__114:CH_STORE_1__tile_152:Q_STORE": 4.874999999999998,
                "lane:CH_STORE_2__115:D_STORE:Q_STORE": 7.5,
                "lane:CH_S_0__000:CH_S_0__tile_86:J_S_8": 1.0999999999999996,
                "lane:CH_S_0__001:CH_S_0__tile_86:CH_S_0__tile_87": 14.799999999999999,
                "lane:CH_S_0__002:CH_S_0__tile_87:J_S_25": 1.1000000000000014,
                "lane:CH_WHEELSET_0__070:CH_WHEELSET_0__tile_130:J_N_65": 1.5,
                "lane:CH_WHEELSET_0__071:CH_WHEELSET_0__tile_130:CH_WHEELSET_0__tile_131": 0.3999999999999986,
                "lane:CH_WHEELSET_0__072:CH_WHEELSET_0__tile_131:R_WHEELSET": 1.1000000000000014,
                "lane:CH_WHEELSET_1__073:CH_WHEELSET_1__tile_132:R_WHEELSET": 1.374999999999993,
                "lane:CH_WHEELSET_1__074:CH_WHEELSET_1__tile_132:Q_WHEELSET": 4.875000000000007,
                "lane:CH_WHEELSET_2__075:D_WHEELSET:Q_WHEELSET": 7.5
              },
              "total_opposing_work_s": 332.8
            },
            "relocated_opposing_resources": [],
            "od_count": 4,
            "od_trip_time_cv": 0.25446428571428564,
            "loaded_mean_stretch": 1.0,
            "loaded_max_stretch": 1.0,
            "empty_mean_stretch": 1.0,
            "empty_max_stretch": 1.0,
            "demand_mean_stretch": 1.0,
            "max_critical_od_stretch": 1.0,
            "max_mean_demand_stretch_limit": 1.08,
            "max_critical_od_stretch_limit": 1.35,
            "chaining_mode": "continuous_chaining",
            "enforce_choke_and_stretch_gates": true,
            "u_tight_before": 63.1578947368421,
            "u_tight_after": 63.1578947368421,
            "rejection_reasons": [
              "baseline_terminal_connectivity"
            ],
            "rejected_candidates": []
          }
        },
        "features": {
          "scenario_id": "railway01",
          "maturity_level": "MV3",
          "authored_fleet_cap": 2,
          "node_count": 194,
          "edge_count": 360,
          "cycle_rank": 17,
          "bridge_count": 42,
          "bridge_ratio": 0.2,
          "choke_resource": "fleet:little_law",
          "choke_class": "fleet_little",
          "demand_opposing_edges": 37,
          "od_count": 4,
          "od_trip_time_cv": 0.25446428571428564,
          "a1_v2_admitted": false,
          "a1_v2_disabled_arcs": [],
          "a1_v2_demand_mean_stretch": 1.0,
          "a1_v2_max_od_stretch": 1.0,
          "u2_tight_jph": 63.1578947368421
        },
        "falsification_rule_ids": [
          "F3_MULTI_OD_FAIR_DISPATCH"
        ]
      },
      "physical_feedback": false
    },
    "railway02": {
      "fleet": 0,
      "authored_fleet_cap": 0,
      "source": null,
      "asset_sha256": "69ae9884c60bdb489dc4e8323310620f0576a38bedd5a95be2aae4e4cf12fae0",
      "od_demands": [
        {
          "source": "D_TEARDOWN_1",
          "target": "D_PRESS_IN",
          "weight": 1.0,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": "D_PRESS_IN",
          "target": "D_TEARDOWN_1",
          "weight": 1.0,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": "D_INSPECTION_0",
          "target": "D_STORAGE",
          "weight": 1.0,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": "D_STORAGE",
          "target": "D_INSPECTION_0",
          "weight": 1.0,
          "component": "brake_valve",
          "vehicle_class_id": null
        }
      ],
      "recommendation": {
        "authority_level": "A0_FIXED_STRICT",
        "a1_mode": null,
        "arm_id": "B0",
        "rule_id": "R_NAV_ONLY",
        "rationale": {
          "planned_fleet_size": 0,
          "maturity_blockers": [
            "Missing authored parking, staging, or safe-wait nodes"
          ],
          "selector_a1_rejection_reasons": [],
          "named_opposing_resources_relieved": [],
          "a1_v2_capacity_gate": {
            "choke_class": "navigation_only",
            "demand_mean_stretch": 1.0,
            "max_critical_od_stretch": 1.0,
            "rejection_reasons": [
              "navigation_only"
            ]
          }
        },
        "features": {
          "scenario_id": "railway02",
          "maturity_level": "MV2",
          "authored_fleet_cap": 0,
          "node_count": 151,
          "edge_count": 320,
          "cycle_rank": 10,
          "bridge_count": 35,
          "bridge_ratio": 0.21875,
          "choke_resource": null,
          "choke_class": "navigation_only",
          "demand_opposing_edges": 0,
          "od_count": 4,
          "od_trip_time_cv": 0.0,
          "a1_v2_admitted": false,
          "a1_v2_disabled_arcs": [],
          "a1_v2_demand_mean_stretch": 1.0,
          "a1_v2_max_od_stretch": 1.0,
          "u2_tight_jph": null
        },
        "falsification_rule_ids": []
      },
      "physical_feedback": false
    },
    "unseen_asymmetric_spine": {
      "fleet": 16,
      "authored_fleet_cap": 16,
      "source": {
        "encoding": "lf_canonical_utf8",
        "sha256": "990b0fad909eee5f8a594e04420d47a8288d830beed27d2fdef0818aac75bd30"
      },
      "asset_sha256": "6531e847e622711b7c3007df6a9570b72c7efa899c27b16b9863b37470bb6c60",
      "od_demands": [
        {
          "source": "d_hub",
          "target": "d_near",
          "weight": 1,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": "d_near",
          "target": "d_hub",
          "weight": 1,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": "d_hub",
          "target": "d_mid",
          "weight": 1,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": "d_mid",
          "target": "d_hub",
          "weight": 1,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": "d_hub",
          "target": "d_far_n",
          "weight": 1,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": "d_far_n",
          "target": "d_hub",
          "weight": 1,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": "d_hub",
          "target": "d_far_s",
          "weight": 1,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": "d_far_s",
          "target": "d_hub",
          "weight": 1,
          "component": "brake_valve",
          "vehicle_class_id": null
        }
      ],
      "recommendation": {
        "authority_level": "A0_FIXED_STRICT",
        "a1_mode": null,
        "arm_id": "B4_Fair",
        "rule_id": "R_FAIR_DISPATCH_A0",
        "rationale": {
          "planned_fleet_size": 16,
          "maturity_blockers": [
            "Missing authored stage-to-dock bindings"
          ],
          "selector_a1_rejection_reasons": [
            "cycle_rank_below_two",
            "excluded_binding_choke_class"
          ],
          "named_opposing_resources_relieved": [],
          "a1_v2_capacity_gate": {
            "a1_version": "A1_v2",
            "admitted": false,
            "connectivity_ok": true,
            "named_opposing_resources_relieved": [],
            "binding_choke_before": "conflict:junction:lock_j0",
            "choke_class": "junction_lock",
            "opposing_work_edges": [
              [
                "d_far_n",
                "j_n"
              ],
              [
                "d_far_s",
                "j_s"
              ],
              [
                "d_hub",
                "j_0"
              ],
              [
                "d_mid",
                "j_1"
              ],
              [
                "d_near",
                "j_0"
              ],
              [
                "j_0",
                "j_1"
              ],
              [
                "j_1",
                "j_2"
              ],
              [
                "j_2",
                "j_n"
              ],
              [
                "j_2",
                "j_s"
              ]
            ],
            "eligible_physical_cycle_count": 0,
            "vehicle_flow_before": {
              "loaded_travel_work_s": 395.15078962248424,
              "empty_travel_work_s": 0.0,
              "max_vehicle_imbalance": 0.0,
              "opposing_work_s": {
                "conflict:junction:lock_j0": 89.33333333333334,
                "conflict:junction:lock_j2": 72.24206147790876,
                "lane:e_2n:j_2:j_n": 16.97056274847714,
                "lane:e_2s:j_2:j_s": 17.93816539609828,
                "lane:e_fn:d_far_n:j_n": 10.666666666666666,
                "lane:e_fs:d_far_s:j_s": 14.666666666666666,
                "lane:e_hub:d_hub:j_0": 32.0,
                "lane:e_mid:d_mid:j_1": 10.666666666666666,
                "lane:e_near:d_near:j_0": 9.333333333333334,
                "lane:e_s01:j_0:j_1": 48.0,
                "lane:e_s12:j_1:j_2": 37.333333333333336
              },
              "total_opposing_work_s": 359.1507896224842
            },
            "vehicle_flow_after": {
              "loaded_travel_work_s": 395.15078962248424,
              "empty_travel_work_s": 0.0,
              "max_vehicle_imbalance": 0.0,
              "opposing_work_s": {
                "conflict:junction:lock_j0": 89.33333333333334,
                "conflict:junction:lock_j2": 72.24206147790876,
                "lane:e_2n:j_2:j_n": 16.97056274847714,
                "lane:e_2s:j_2:j_s": 17.93816539609828,
                "lane:e_fn:d_far_n:j_n": 10.666666666666666,
                "lane:e_fs:d_far_s:j_s": 14.666666666666666,
                "lane:e_hub:d_hub:j_0": 32.0,
                "lane:e_mid:d_mid:j_1": 10.666666666666666,
                "lane:e_near:d_near:j_0": 9.333333333333334,
                "lane:e_s01:j_0:j_1": 48.0,
                "lane:e_s12:j_1:j_2": 37.333333333333336
              },
              "total_opposing_work_s": 359.1507896224842
            },
            "relocated_opposing_resources": [],
            "od_count": 8,
            "od_trip_time_cv": 0.4908891391331927,
            "loaded_mean_stretch": 1.0,
            "loaded_max_stretch": 1.0,
            "empty_mean_stretch": 1.0,
            "empty_max_stretch": 1.0,
            "demand_mean_stretch": 1.0,
            "max_critical_od_stretch": 1.0,
            "max_mean_demand_stretch_limit": 1.08,
            "max_critical_od_stretch_limit": 1.35,
            "chaining_mode": "continuous_chaining",
            "enforce_choke_and_stretch_gates": true,
            "u_tight_before": 161.19402985074626,
            "u_tight_after": 161.19402985074626,
            "rejection_reasons": [
              "no_eligible_physical_path_cycles"
            ],
            "rejected_candidates": []
          }
        },
        "features": {
          "scenario_id": "unseen_asymmetric_spine",
          "maturity_level": "MV3",
          "authored_fleet_cap": 16,
          "node_count": 12,
          "edge_count": 22,
          "cycle_rank": 0,
          "bridge_count": 11,
          "bridge_ratio": 1.0,
          "choke_resource": "conflict:junction:lock_j0",
          "choke_class": "junction_lock",
          "demand_opposing_edges": 9,
          "od_count": 8,
          "od_trip_time_cv": 0.4908891391331927,
          "a1_v2_admitted": false,
          "a1_v2_disabled_arcs": [],
          "a1_v2_demand_mean_stretch": 1.0,
          "a1_v2_max_od_stretch": 1.0,
          "u2_tight_jph": 161.19402985074626
        },
        "falsification_rule_ids": [
          "F2_JUNCTION_OR_TREE_NO_A1",
          "F3_MULTI_OD_FAIR_DISPATCH"
        ]
      },
      "physical_feedback": false
    },
    "unseen_cross_junction_yard": {
      "fleet": 16,
      "authored_fleet_cap": 16,
      "source": {
        "encoding": "lf_canonical_utf8",
        "sha256": "fa30ba96a597c1c4e57e072aed4c1c70d74cb8d09cb24cf70e4a2009b5d9652a"
      },
      "asset_sha256": "212ce640fb5324bc1f867f41940ac6f0fe58c63243560b13ee4a5f702217e4df",
      "od_demands": [
        {
          "source": "d_n",
          "target": "d_s",
          "weight": 1,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": "d_s",
          "target": "d_n",
          "weight": 1,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": "d_w",
          "target": "d_e",
          "weight": 1,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": "d_e",
          "target": "d_w",
          "weight": 1,
          "component": "brake_valve",
          "vehicle_class_id": null
        }
      ],
      "recommendation": {
        "authority_level": "A0_FIXED_STRICT",
        "a1_mode": null,
        "arm_id": "B4_Fair",
        "rule_id": "R_FAIR_DISPATCH_A0",
        "rationale": {
          "planned_fleet_size": 16,
          "maturity_blockers": [
            "Missing authored stage-to-dock bindings"
          ],
          "selector_a1_rejection_reasons": [
            "excluded_binding_choke_class"
          ],
          "named_opposing_resources_relieved": [],
          "a1_v2_capacity_gate": {
            "a1_version": "A1_v2",
            "admitted": false,
            "connectivity_ok": true,
            "named_opposing_resources_relieved": [],
            "binding_choke_before": "conflict:junction:lock_center_cross",
            "choke_class": "junction_lock",
            "opposing_work_edges": [
              [
                "d_e",
                "j_e"
              ],
              [
                "d_n",
                "j_n"
              ],
              [
                "d_s",
                "j_s"
              ],
              [
                "d_w",
                "j_w"
              ],
              [
                "j_e",
                "j_mid"
              ],
              [
                "j_mid",
                "j_n"
              ],
              [
                "j_mid",
                "j_s"
              ],
              [
                "j_mid",
                "j_w"
              ]
            ],
            "eligible_physical_cycle_count": 13,
            "vehicle_flow_before": {
              "loaded_travel_work_s": 224.0,
              "empty_travel_work_s": 0.0,
              "max_vehicle_imbalance": 0.0,
              "opposing_work_s": {
                "conflict:junction:lock_center_cross": 64.0,
                "lane:e_de:d_e:j_e": 12.0,
                "lane:e_dn:d_n:j_n": 12.0,
                "lane:e_ds:d_s:j_s": 12.0,
                "lane:e_dw:d_w:j_w": 12.0,
                "lane:e_me:j_e:j_mid": 16.0,
                "lane:e_mn:j_mid:j_n": 16.0,
                "lane:e_ms:j_mid:j_s": 16.0,
                "lane:e_mw:j_mid:j_w": 16.0
              },
              "total_opposing_work_s": 176.0
            },
            "vehicle_flow_after": {
              "loaded_travel_work_s": 224.0,
              "empty_travel_work_s": 0.0,
              "max_vehicle_imbalance": 0.0,
              "opposing_work_s": {
                "conflict:junction:lock_center_cross": 64.0,
                "lane:e_de:d_e:j_e": 12.0,
                "lane:e_dn:d_n:j_n": 12.0,
                "lane:e_ds:d_s:j_s": 12.0,
                "lane:e_dw:d_w:j_w": 12.0,
                "lane:e_me:j_e:j_mid": 16.0,
                "lane:e_mn:j_mid:j_n": 16.0,
                "lane:e_ms:j_mid:j_s": 16.0,
                "lane:e_mw:j_mid:j_w": 16.0
              },
              "total_opposing_work_s": 176.0
            },
            "relocated_opposing_resources": [],
            "od_count": 4,
            "od_trip_time_cv": 0.0,
            "loaded_mean_stretch": 1.0,
            "loaded_max_stretch": 1.0,
            "empty_mean_stretch": 1.0,
            "empty_max_stretch": 1.0,
            "demand_mean_stretch": 1.0,
            "max_critical_od_stretch": 1.0,
            "max_mean_demand_stretch_limit": 1.08,
            "max_critical_od_stretch_limit": 1.35,
            "chaining_mode": "continuous_chaining",
            "enforce_choke_and_stretch_gates": true,
            "u_tight_before": 397.10498941525657,
            "u_tight_after": 397.10498941525657,
            "rejection_reasons": [
              "binding_choke_not_relieved",
              "critical_od_stretch_exceeded",
              "demand_mean_stretch_exceeded"
            ],
            "rejected_candidates": [
              {
                "disabled_arcs": [
                  "e_e_ne_fwd",
                  "e_me_fwd",
                  "e_mn_rev",
                  "e_n_ne_rev"
                ],
                "rejection_reasons": [
                  "binding_choke_not_relieved",
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.4517539514526256,
                "loaded_max_stretch": 1.9035079029052513,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.4517539514526256,
                "max_critical_od_stretch": 1.9035079029052513,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 48.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 325.19288512538816,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 48.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_ms:j_mid:j_s": 16.0,
                    "lane:e_mw:j_mid:j_w": 16.0
                  },
                  "total_opposing_work_s": 128.0
                }
              },
              {
                "disabled_arcs": [
                  "e_e_ne_rev",
                  "e_me_rev",
                  "e_mn_fwd",
                  "e_n_ne_fwd"
                ],
                "rejection_reasons": [
                  "binding_choke_not_relieved",
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.4517539514526256,
                "loaded_max_stretch": 1.9035079029052513,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.4517539514526256,
                "max_critical_od_stretch": 1.9035079029052513,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 48.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 325.1928851253881,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 48.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_ms:j_mid:j_s": 16.0,
                    "lane:e_mw:j_mid:j_w": 16.0
                  },
                  "total_opposing_work_s": 128.0
                }
              },
              {
                "disabled_arcs": [
                  "e_e_se_fwd",
                  "e_me_fwd",
                  "e_ms_rev",
                  "e_s_se_rev"
                ],
                "rejection_reasons": [
                  "binding_choke_not_relieved",
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.4517539514526256,
                "loaded_max_stretch": 1.9035079029052513,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.4517539514526256,
                "max_critical_od_stretch": 1.9035079029052513,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 48.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 325.19288512538816,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 48.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_mn:j_mid:j_n": 16.0,
                    "lane:e_mw:j_mid:j_w": 16.0
                  },
                  "total_opposing_work_s": 128.0
                }
              },
              {
                "disabled_arcs": [
                  "e_e_se_rev",
                  "e_me_rev",
                  "e_ms_fwd",
                  "e_s_se_fwd"
                ],
                "rejection_reasons": [
                  "binding_choke_not_relieved",
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.4517539514526256,
                "loaded_max_stretch": 1.9035079029052513,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.4517539514526256,
                "max_critical_od_stretch": 1.9035079029052513,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 48.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 325.1928851253881,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 48.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_mn:j_mid:j_n": 16.0,
                    "lane:e_mw:j_mid:j_w": 16.0
                  },
                  "total_opposing_work_s": 128.0
                }
              },
              {
                "disabled_arcs": [
                  "e_mn_fwd",
                  "e_mw_rev",
                  "e_n_nw_fwd",
                  "e_w_nw_rev"
                ],
                "rejection_reasons": [
                  "binding_choke_not_relieved",
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.4517539514526256,
                "loaded_max_stretch": 1.9035079029052513,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.4517539514526256,
                "max_critical_od_stretch": 1.9035079029052513,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 32.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 325.1928851253881,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 64.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_me:j_e:j_mid": 16.0,
                    "lane:e_ms:j_mid:j_s": 16.0
                  },
                  "total_opposing_work_s": 144.0
                }
              },
              {
                "disabled_arcs": [
                  "e_mn_rev",
                  "e_mw_fwd",
                  "e_n_nw_rev",
                  "e_w_nw_fwd"
                ],
                "rejection_reasons": [
                  "binding_choke_not_relieved",
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.4517539514526256,
                "loaded_max_stretch": 1.9035079029052513,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.4517539514526256,
                "max_critical_od_stretch": 1.9035079029052513,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 32.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 325.1928851253881,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 64.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_me:j_e:j_mid": 16.0,
                    "lane:e_ms:j_mid:j_s": 16.0
                  },
                  "total_opposing_work_s": 144.0
                }
              },
              {
                "disabled_arcs": [
                  "e_ms_fwd",
                  "e_mw_rev",
                  "e_s_sw_fwd",
                  "e_w_sw_rev"
                ],
                "rejection_reasons": [
                  "binding_choke_not_relieved",
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.4517539514526256,
                "loaded_max_stretch": 1.9035079029052513,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.4517539514526256,
                "max_critical_od_stretch": 1.9035079029052513,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 32.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 325.19288512538816,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 64.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_me:j_e:j_mid": 16.0,
                    "lane:e_mn:j_mid:j_n": 16.0
                  },
                  "total_opposing_work_s": 144.0
                }
              },
              {
                "disabled_arcs": [
                  "e_ms_rev",
                  "e_mw_fwd",
                  "e_s_sw_rev",
                  "e_w_sw_fwd"
                ],
                "rejection_reasons": [
                  "binding_choke_not_relieved",
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.4517539514526256,
                "loaded_max_stretch": 1.9035079029052513,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.4517539514526256,
                "max_critical_od_stretch": 1.9035079029052513,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 32.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 325.19288512538816,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 64.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_me:j_e:j_mid": 16.0,
                    "lane:e_mn:j_mid:j_n": 16.0
                  },
                  "total_opposing_work_s": 144.0
                }
              },
              {
                "disabled_arcs": [
                  "e_e_ne_fwd",
                  "e_e_se_rev",
                  "e_mn_rev",
                  "e_ms_fwd",
                  "e_n_ne_rev",
                  "e_s_se_fwd"
                ],
                "rejection_reasons": [
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.3088968085954829,
                "loaded_max_stretch": 2.235587234381931,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.3088968085954829,
                "max_critical_od_stretch": 2.235587234381931,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 48.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 293.19288512538816,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 48.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_me:j_e:j_mid": 16.0,
                    "lane:e_mw:j_mid:j_w": 16.0
                  },
                  "total_opposing_work_s": 128.0
                }
              },
              {
                "disabled_arcs": [
                  "e_e_ne_rev",
                  "e_e_se_fwd",
                  "e_mn_fwd",
                  "e_ms_rev",
                  "e_n_ne_fwd",
                  "e_s_se_rev"
                ],
                "rejection_reasons": [
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.3088968085954829,
                "loaded_max_stretch": 2.235587234381931,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.3088968085954829,
                "max_critical_od_stretch": 2.235587234381931,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 48.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 293.1928851253881,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 48.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_me:j_e:j_mid": 16.0,
                    "lane:e_mw:j_mid:j_w": 16.0
                  },
                  "total_opposing_work_s": 128.0
                }
              },
              {
                "disabled_arcs": [
                  "e_e_ne_fwd",
                  "e_me_fwd",
                  "e_mw_rev",
                  "e_n_ne_rev",
                  "e_n_nw_fwd",
                  "e_w_nw_rev"
                ],
                "rejection_reasons": [
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.3088968085954829,
                "loaded_max_stretch": 2.235587234381931,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.3088968085954829,
                "max_critical_od_stretch": 2.235587234381931,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 64.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 293.1928851253881,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 32.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_mn:j_mid:j_n": 16.0,
                    "lane:e_ms:j_mid:j_s": 16.0
                  },
                  "total_opposing_work_s": 112.0
                }
              },
              {
                "disabled_arcs": [
                  "e_e_ne_rev",
                  "e_me_rev",
                  "e_mw_fwd",
                  "e_n_ne_fwd",
                  "e_n_nw_rev",
                  "e_w_nw_fwd"
                ],
                "rejection_reasons": [
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.3088968085954829,
                "loaded_max_stretch": 2.235587234381931,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.3088968085954829,
                "max_critical_od_stretch": 2.235587234381931,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 64.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 293.1928851253881,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 32.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_mn:j_mid:j_n": 16.0,
                    "lane:e_ms:j_mid:j_s": 16.0
                  },
                  "total_opposing_work_s": 112.0
                }
              },
              {
                "disabled_arcs": [
                  "e_e_se_fwd",
                  "e_me_fwd",
                  "e_mw_rev",
                  "e_s_se_rev",
                  "e_s_sw_fwd",
                  "e_w_sw_rev"
                ],
                "rejection_reasons": [
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.3088968085954829,
                "loaded_max_stretch": 2.235587234381931,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.3088968085954829,
                "max_critical_od_stretch": 2.235587234381931,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 64.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 293.1928851253881,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 32.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_mn:j_mid:j_n": 16.0,
                    "lane:e_ms:j_mid:j_s": 16.0
                  },
                  "total_opposing_work_s": 112.0
                }
              },
              {
                "disabled_arcs": [
                  "e_e_se_rev",
                  "e_me_rev",
                  "e_mw_fwd",
                  "e_s_se_fwd",
                  "e_s_sw_rev",
                  "e_w_sw_fwd"
                ],
                "rejection_reasons": [
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.3088968085954829,
                "loaded_max_stretch": 2.235587234381931,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.3088968085954829,
                "max_critical_od_stretch": 2.235587234381931,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 64.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 293.1928851253881,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 32.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_mn:j_mid:j_n": 16.0,
                    "lane:e_ms:j_mid:j_s": 16.0
                  },
                  "total_opposing_work_s": 112.0
                }
              },
              {
                "disabled_arcs": [
                  "e_mn_fwd",
                  "e_ms_rev",
                  "e_n_nw_fwd",
                  "e_s_sw_rev",
                  "e_w_nw_rev",
                  "e_w_sw_fwd"
                ],
                "rejection_reasons": [
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.3088968085954829,
                "loaded_max_stretch": 2.235587234381931,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.3088968085954829,
                "max_critical_od_stretch": 2.235587234381931,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 48.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 293.1928851253881,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 48.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_me:j_e:j_mid": 16.0,
                    "lane:e_mw:j_mid:j_w": 16.0
                  },
                  "total_opposing_work_s": 128.0
                }
              },
              {
                "disabled_arcs": [
                  "e_mn_rev",
                  "e_ms_fwd",
                  "e_n_nw_rev",
                  "e_s_sw_fwd",
                  "e_w_nw_fwd",
                  "e_w_sw_rev"
                ],
                "rejection_reasons": [
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.3088968085954829,
                "loaded_max_stretch": 2.235587234381931,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.3088968085954829,
                "max_critical_od_stretch": 2.235587234381931,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 48.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 293.19288512538816,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 48.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_me:j_e:j_mid": 16.0,
                    "lane:e_mw:j_mid:j_w": 16.0
                  },
                  "total_opposing_work_s": 128.0
                }
              },
              {
                "disabled_arcs": [
                  "e_e_ne_fwd",
                  "e_e_se_rev",
                  "e_mn_rev",
                  "e_mw_fwd",
                  "e_n_ne_rev",
                  "e_s_se_fwd",
                  "e_s_sw_rev",
                  "e_w_sw_fwd"
                ],
                "rejection_reasons": [
                  "binding_choke_not_relieved",
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.4517539514526256,
                "loaded_max_stretch": 1.9035079029052513,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.4517539514526256,
                "max_critical_od_stretch": 1.9035079029052513,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 32.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 325.1928851253881,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 64.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_me:j_e:j_mid": 16.0,
                    "lane:e_ms:j_mid:j_s": 16.0
                  },
                  "total_opposing_work_s": 144.0
                }
              },
              {
                "disabled_arcs": [
                  "e_e_ne_rev",
                  "e_e_se_fwd",
                  "e_mn_fwd",
                  "e_mw_rev",
                  "e_n_ne_fwd",
                  "e_s_se_rev",
                  "e_s_sw_fwd",
                  "e_w_sw_rev"
                ],
                "rejection_reasons": [
                  "binding_choke_not_relieved",
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.4517539514526256,
                "loaded_max_stretch": 1.9035079029052513,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.4517539514526256,
                "max_critical_od_stretch": 1.9035079029052513,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 32.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 325.1928851253881,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 64.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_me:j_e:j_mid": 16.0,
                    "lane:e_ms:j_mid:j_s": 16.0
                  },
                  "total_opposing_work_s": 144.0
                }
              },
              {
                "disabled_arcs": [
                  "e_e_ne_fwd",
                  "e_e_se_rev",
                  "e_ms_fwd",
                  "e_mw_rev",
                  "e_n_ne_rev",
                  "e_n_nw_fwd",
                  "e_s_se_fwd",
                  "e_w_nw_rev"
                ],
                "rejection_reasons": [
                  "binding_choke_not_relieved",
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.4517539514526256,
                "loaded_max_stretch": 1.9035079029052513,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.4517539514526256,
                "max_critical_od_stretch": 1.9035079029052513,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 32.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 325.19288512538816,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 64.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_me:j_e:j_mid": 16.0,
                    "lane:e_mn:j_mid:j_n": 16.0
                  },
                  "total_opposing_work_s": 144.0
                }
              },
              {
                "disabled_arcs": [
                  "e_e_ne_rev",
                  "e_e_se_fwd",
                  "e_ms_rev",
                  "e_mw_fwd",
                  "e_n_ne_fwd",
                  "e_n_nw_rev",
                  "e_s_se_rev",
                  "e_w_nw_fwd"
                ],
                "rejection_reasons": [
                  "binding_choke_not_relieved",
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.4517539514526256,
                "loaded_max_stretch": 1.9035079029052513,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.4517539514526256,
                "max_critical_od_stretch": 1.9035079029052513,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 32.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 325.19288512538816,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 64.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_me:j_e:j_mid": 16.0,
                    "lane:e_mn:j_mid:j_n": 16.0
                  },
                  "total_opposing_work_s": 144.0
                }
              },
              {
                "disabled_arcs": [
                  "e_e_ne_fwd",
                  "e_me_fwd",
                  "e_ms_rev",
                  "e_n_ne_rev",
                  "e_n_nw_fwd",
                  "e_s_sw_rev",
                  "e_w_nw_rev",
                  "e_w_sw_fwd"
                ],
                "rejection_reasons": [
                  "binding_choke_not_relieved",
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.4517539514526256,
                "loaded_max_stretch": 1.9035079029052513,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.4517539514526256,
                "max_critical_od_stretch": 1.9035079029052513,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 48.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 325.19288512538816,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 48.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_mn:j_mid:j_n": 16.0,
                    "lane:e_mw:j_mid:j_w": 16.0
                  },
                  "total_opposing_work_s": 128.0
                }
              },
              {
                "disabled_arcs": [
                  "e_e_ne_rev",
                  "e_me_rev",
                  "e_ms_fwd",
                  "e_n_ne_fwd",
                  "e_n_nw_rev",
                  "e_s_sw_fwd",
                  "e_w_nw_fwd",
                  "e_w_sw_rev"
                ],
                "rejection_reasons": [
                  "binding_choke_not_relieved",
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.4517539514526256,
                "loaded_max_stretch": 1.9035079029052513,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.4517539514526256,
                "max_critical_od_stretch": 1.9035079029052513,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 48.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 325.1928851253881,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 48.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_mn:j_mid:j_n": 16.0,
                    "lane:e_mw:j_mid:j_w": 16.0
                  },
                  "total_opposing_work_s": 128.0
                }
              },
              {
                "disabled_arcs": [
                  "e_e_se_rev",
                  "e_me_rev",
                  "e_mn_fwd",
                  "e_n_nw_fwd",
                  "e_s_se_fwd",
                  "e_s_sw_rev",
                  "e_w_nw_rev",
                  "e_w_sw_fwd"
                ],
                "rejection_reasons": [
                  "binding_choke_not_relieved",
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.4517539514526256,
                "loaded_max_stretch": 1.9035079029052513,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.4517539514526256,
                "max_critical_od_stretch": 1.9035079029052513,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 48.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 325.1928851253881,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 48.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_ms:j_mid:j_s": 16.0,
                    "lane:e_mw:j_mid:j_w": 16.0
                  },
                  "total_opposing_work_s": 128.0
                }
              },
              {
                "disabled_arcs": [
                  "e_e_se_fwd",
                  "e_me_fwd",
                  "e_mn_rev",
                  "e_n_nw_rev",
                  "e_s_se_rev",
                  "e_s_sw_fwd",
                  "e_w_nw_fwd",
                  "e_w_sw_rev"
                ],
                "rejection_reasons": [
                  "binding_choke_not_relieved",
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.4517539514526256,
                "loaded_max_stretch": 1.9035079029052513,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.4517539514526256,
                "max_critical_od_stretch": 1.9035079029052513,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 48.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 325.19288512538816,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "conflict:junction:lock_center_cross": 48.0,
                    "lane:e_de:d_e:j_e": 12.0,
                    "lane:e_dn:d_n:j_n": 12.0,
                    "lane:e_ds:d_s:j_s": 12.0,
                    "lane:e_dw:d_w:j_w": 12.0,
                    "lane:e_ms:j_mid:j_s": 16.0,
                    "lane:e_mw:j_mid:j_w": 16.0
                  },
                  "total_opposing_work_s": 128.0
                }
              }
            ]
          }
        },
        "features": {
          "scenario_id": "unseen_cross_junction_yard",
          "maturity_level": "MV3",
          "authored_fleet_cap": 16,
          "node_count": 15,
          "edge_count": 36,
          "cycle_rank": 4,
          "bridge_count": 6,
          "bridge_ratio": 0.3333333333333333,
          "choke_resource": "conflict:junction:lock_center_cross",
          "choke_class": "junction_lock",
          "demand_opposing_edges": 8,
          "od_count": 4,
          "od_trip_time_cv": 0.0,
          "a1_v2_admitted": false,
          "a1_v2_disabled_arcs": [],
          "a1_v2_demand_mean_stretch": 1.0,
          "a1_v2_max_od_stretch": 1.0,
          "u2_tight_jph": 397.10498941525657
        },
        "falsification_rule_ids": [
          "F2_JUNCTION_OR_TREE_NO_A1",
          "F3_MULTI_OD_FAIR_DISPATCH"
        ]
      },
      "physical_feedback": false
    },
    "unseen_twin_loop_depot": {
      "fleet": 16,
      "authored_fleet_cap": 16,
      "source": {
        "encoding": "lf_canonical_utf8",
        "sha256": "b7b547b0a0fe510c1cda8f5632a4a561de8a63c7d27508dbaee6620bfa39f701"
      },
      "asset_sha256": "368c7db9fcb9ad6361de753b9ad56be7650574e94a41de51d770319014396494",
      "od_demands": [
        {
          "source": "d_nw",
          "target": "d_ne",
          "weight": 1,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": "d_ne",
          "target": "d_nw",
          "weight": 1,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": "d_sw",
          "target": "d_se",
          "weight": 1,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": "d_se",
          "target": "d_sw",
          "weight": 1,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": "d_nw",
          "target": "d_se",
          "weight": 1,
          "component": "brake_valve",
          "vehicle_class_id": null
        },
        {
          "source": "d_se",
          "target": "d_nw",
          "weight": 1,
          "component": "brake_valve",
          "vehicle_class_id": null
        }
      ],
      "recommendation": {
        "authority_level": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "arm_id": "B4_Fair",
        "rule_id": "R_LOOP_OPPOSING_A1V2",
        "rationale": {
          "planned_fleet_size": 16,
          "maturity_blockers": [
            "Missing authored stage-to-dock bindings"
          ],
          "selector_a1_rejection_reasons": [],
          "named_opposing_resources_relieved": [
            "lane:e_dne_u:d_ne:nw_r",
            "lane:e_dnw_d:d_nw:nm_l",
            "lane:e_dnw_u:d_nw:nw_l",
            "lane:e_dse_d:d_se:sw_r",
            "lane:e_dse_u:d_se:sm_r",
            "lane:e_dsw_d:d_sw:sw_l",
            "lane:e_nw1:nw_l:nw_m",
            "lane:e_nw2:nw_m:nw_r",
            "lane:e_sw1:sw_l:sw_m",
            "lane:e_sw2:sw_m:sw_r"
          ],
          "a1_v2_capacity_gate": {
            "a1_version": "A1_v2",
            "admitted": true,
            "connectivity_ok": true,
            "named_opposing_resources_relieved": [
              "lane:e_dne_u:d_ne:nw_r",
              "lane:e_dnw_d:d_nw:nm_l",
              "lane:e_dnw_u:d_nw:nw_l",
              "lane:e_dse_d:d_se:sw_r",
              "lane:e_dse_u:d_se:sm_r",
              "lane:e_dsw_d:d_sw:sw_l",
              "lane:e_nw1:nw_l:nw_m",
              "lane:e_nw2:nw_m:nw_r",
              "lane:e_sw1:sw_l:sw_m",
              "lane:e_sw2:sw_m:sw_r"
            ],
            "binding_choke_before": "lane:e_nw1",
            "choke_class": "opposing_corridor",
            "opposing_work_edges": [
              [
                "d_ne",
                "nw_r"
              ],
              [
                "d_nw",
                "nm_l"
              ],
              [
                "d_nw",
                "nw_l"
              ],
              [
                "d_se",
                "sm_r"
              ],
              [
                "d_se",
                "sw_r"
              ],
              [
                "d_sw",
                "sw_l"
              ],
              [
                "nw_l",
                "nw_m"
              ],
              [
                "nw_m",
                "nw_r"
              ],
              [
                "sw_l",
                "sw_m"
              ],
              [
                "sw_m",
                "sw_r"
              ]
            ],
            "eligible_physical_cycle_count": 37,
            "vehicle_flow_before": {
              "loaded_travel_work_s": 387.9393800197652,
              "empty_travel_work_s": 0.0,
              "max_vehicle_imbalance": 0.0,
              "opposing_work_s": {
                "lane:e_dne_u:d_ne:nw_r": 10.994948334980428,
                "lane:e_dnw_d:d_nw:nm_l": 10.994948334980428,
                "lane:e_dnw_u:d_nw:nw_l": 10.994948334980428,
                "lane:e_dse_d:d_se:sw_r": 10.994948334980428,
                "lane:e_dse_u:d_se:sm_r": 10.994948334980428,
                "lane:e_dsw_d:d_sw:sw_l": 10.994948334980428,
                "lane:e_nw1:nw_l:nw_m": 18.666666666666668,
                "lane:e_nw2:nw_m:nw_r": 18.666666666666668,
                "lane:e_sw1:sw_l:sw_m": 18.666666666666668,
                "lane:e_sw2:sw_m:sw_r": 18.666666666666668
              },
              "total_opposing_work_s": 140.63635667654924
            },
            "vehicle_flow_after": {
              "loaded_travel_work_s": 409.2727133530985,
              "empty_travel_work_s": 0.0,
              "max_vehicle_imbalance": 0.0,
              "opposing_work_s": {},
              "total_opposing_work_s": 0.0
            },
            "relocated_opposing_resources": [],
            "od_count": 6,
            "od_trip_time_cv": 0.1166543958327544,
            "loaded_mean_stretch": 1.053569635172436,
            "loaded_max_stretch": 1.141611912635719,
            "empty_mean_stretch": 1.0,
            "empty_max_stretch": 1.0,
            "demand_mean_stretch": 1.053569635172436,
            "max_critical_od_stretch": 1.141611912635719,
            "max_mean_demand_stretch_limit": 1.08,
            "max_critical_od_stretch_limit": 1.35,
            "chaining_mode": "continuous_chaining",
            "enforce_choke_and_stretch_gates": true,
            "u_tight_before": 771.4285714293129,
            "u_tight_after": 771.4285714291593,
            "rejection_reasons": [
              "critical_od_stretch_exceeded",
              "demand_mean_stretch_exceeded",
              "no_net_opposing_work_relief"
            ],
            "rejected_candidates": [
              {
                "disabled_arcs": [
                  "e_dne_d_rev",
                  "e_dne_u_fwd",
                  "e_dnw_d_rev",
                  "e_dnw_u_fwd",
                  "e_nl_v_fwd",
                  "e_nr_v_fwd"
                ],
                "rejection_reasons": [
                  "no_net_opposing_work_relief"
                ],
                "loaded_mean_stretch": 1.0417686424527928,
                "loaded_max_stretch": 1.089902949199448,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.0417686424527928,
                "max_critical_od_stretch": 1.089902949199448,
                "relocated_opposing_resources": [
                  "lane:e_nw1:nw_l:nw_m",
                  "lane:e_nw2:nw_m:nw_r"
                ],
                "net_opposing_work_relief_s": -26.338384998352893,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 403.9393800197652,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "lane:e_dse_d:d_se:sw_r": 10.994948334980428,
                    "lane:e_dse_u:d_se:sm_r": 10.994948334980428,
                    "lane:e_dsw_d:d_sw:sw_l": 10.994948334980428,
                    "lane:e_nw1:nw_l:nw_m": 18.666666666666668,
                    "lane:e_nw2:nw_m:nw_r": 18.666666666666668,
                    "lane:e_sw1:sw_l:sw_m": 18.666666666666668,
                    "lane:e_sw2:sw_m:sw_r": 18.666666666666668
                  },
                  "total_opposing_work_s": 107.65151167160795
                }
              },
              {
                "disabled_arcs": [
                  "e_dne_d_rev",
                  "e_dne_u_fwd",
                  "e_dnw_d_fwd",
                  "e_dnw_u_rev",
                  "e_nl_v_rev",
                  "e_nr_v_fwd"
                ],
                "rejection_reasons": [
                  "no_net_opposing_work_relief"
                ],
                "loaded_mean_stretch": 1.0118009927196432,
                "loaded_max_stretch": 1.0708059563178596,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.0118009927196432,
                "max_critical_od_stretch": 1.0708059563178596,
                "relocated_opposing_resources": [
                  "lane:e_er_n:h_e:nm_r",
                  "lane:e_er_s:h_e:sm_r",
                  "lane:e_nm1:nm_l:nm_m",
                  "lane:e_nm2:nm_m:nm_r"
                ],
                "net_opposing_work_relief_s": -42.33838499835289,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 393.27271335309854,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "lane:e_dse_d:d_se:sw_r": 10.994948334980428,
                    "lane:e_dse_u:d_se:sm_r": 10.994948334980428,
                    "lane:e_dsw_d:d_sw:sw_l": 10.994948334980428,
                    "lane:e_er_n:h_e:nm_r": 8.0,
                    "lane:e_er_s:h_e:sm_r": 8.0,
                    "lane:e_nm1:nm_l:nm_m": 18.666666666666668,
                    "lane:e_nm2:nm_m:nm_r": 18.666666666666668,
                    "lane:e_sw1:sw_l:sw_m": 18.666666666666668,
                    "lane:e_sw2:sw_m:sw_r": 18.666666666666668
                  },
                  "total_opposing_work_s": 123.65151167160795
                }
              },
              {
                "disabled_arcs": [
                  "e_dne_d_rev",
                  "e_dne_u_fwd",
                  "e_dse_d_fwd",
                  "e_dse_u_rev",
                  "e_dsw_d_fwd",
                  "e_dsw_u_rev",
                  "e_nr_v_fwd",
                  "e_sl_v_rev",
                  "e_sr_v_rev"
                ],
                "rejection_reasons": [
                  "no_net_opposing_work_relief"
                ],
                "loaded_mean_stretch": 1.0417686424527928,
                "loaded_max_stretch": 1.089902949199448,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.0417686424527928,
                "max_critical_od_stretch": 1.089902949199448,
                "relocated_opposing_resources": [
                  "lane:e_sw1:sw_l:sw_m",
                  "lane:e_sw2:sw_m:sw_r"
                ],
                "net_opposing_work_relief_s": 0.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 403.9393800197652,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "lane:e_dnw_d:d_nw:nm_l": 10.994948334980428,
                    "lane:e_sw1:sw_l:sw_m": 18.666666666666668,
                    "lane:e_sw2:sw_m:sw_r": 18.666666666666668
                  },
                  "total_opposing_work_s": 48.328281668313764
                }
              },
              {
                "disabled_arcs": [
                  "e_dne_d_rev",
                  "e_dne_u_fwd",
                  "e_dse_d_fwd",
                  "e_dse_u_rev",
                  "e_dsw_d_rev",
                  "e_dsw_u_fwd",
                  "e_nr_v_fwd",
                  "e_sl_v_fwd",
                  "e_sr_v_rev"
                ],
                "rejection_reasons": [
                  "no_net_opposing_work_relief"
                ],
                "loaded_mean_stretch": 1.0118009927196432,
                "loaded_max_stretch": 1.0708059563178596,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.0118009927196432,
                "max_critical_od_stretch": 1.0708059563178596,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 0.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 393.27271335309854,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "lane:e_dnw_d:d_nw:nm_l": 10.994948334980428,
                    "lane:e_sm1:sm_l:sm_m": 18.666666666666668,
                    "lane:e_sm2:sm_m:sm_r": 18.666666666666668
                  },
                  "total_opposing_work_s": 48.328281668313764
                }
              },
              {
                "disabled_arcs": [
                  "e_dne_d_rev",
                  "e_dne_u_fwd",
                  "e_dse_d_fwd",
                  "e_dse_u_rev",
                  "e_nl_v_rev",
                  "e_nm1_rev",
                  "e_nm2_rev",
                  "e_nr_v_fwd",
                  "e_nw1_fwd",
                  "e_nw2_fwd",
                  "e_sr_v_rev"
                ],
                "rejection_reasons": [
                  "no_net_opposing_work_relief"
                ],
                "loaded_mean_stretch": 1.0417686424527928,
                "loaded_max_stretch": 1.089902949199448,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.0417686424527928,
                "max_critical_od_stretch": 1.089902949199448,
                "relocated_opposing_resources": [
                  "lane:e_wl_n:h_w:nm_l",
                  "lane:e_wl_s:h_w:sm_l"
                ],
                "net_opposing_work_relief_s": -16.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 403.9393800197651,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "lane:e_dnw_d:d_nw:nm_l": 10.994948334980428,
                    "lane:e_sm1:sm_l:sm_m": 18.666666666666668,
                    "lane:e_sm2:sm_m:sm_r": 18.666666666666668,
                    "lane:e_wl_n:h_w:nm_l": 8.0,
                    "lane:e_wl_s:h_w:sm_l": 8.0
                  },
                  "total_opposing_work_s": 64.32828166831376
                }
              },
              {
                "disabled_arcs": [
                  "e_dne_d_rev",
                  "e_dne_u_fwd",
                  "e_dse_d_fwd",
                  "e_dse_u_rev",
                  "e_nl_v_fwd",
                  "e_nm1_fwd",
                  "e_nm2_fwd",
                  "e_nr_v_fwd",
                  "e_nw1_rev",
                  "e_nw2_rev",
                  "e_sl_v_fwd",
                  "e_sm1_rev",
                  "e_sm2_rev",
                  "e_sr_v_rev",
                  "e_sw1_fwd",
                  "e_sw2_fwd"
                ],
                "rejection_reasons": [
                  "no_net_opposing_work_relief"
                ],
                "loaded_mean_stretch": 1.0417686424527928,
                "loaded_max_stretch": 1.089902949199448,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.0417686424527928,
                "max_critical_od_stretch": 1.089902949199448,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 0.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 403.93938001976517,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "lane:e_dnw_d:d_nw:nm_l": 10.994948334980428
                  },
                  "total_opposing_work_s": 10.994948334980428
                }
              },
              {
                "disabled_arcs": [
                  "e_dne_d_rev",
                  "e_dne_u_fwd",
                  "e_dnw_d_rev",
                  "e_dnw_u_fwd",
                  "e_dse_d_fwd",
                  "e_dse_u_rev",
                  "e_nm1_rev",
                  "e_nm2_rev",
                  "e_nr_v_fwd",
                  "e_nw1_fwd",
                  "e_nw2_fwd",
                  "e_sl_v_fwd",
                  "e_sm1_rev",
                  "e_sm2_rev",
                  "e_sr_v_rev",
                  "e_sw1_fwd",
                  "e_sw2_fwd"
                ],
                "rejection_reasons": [
                  "demand_mean_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.0835372849055853,
                "loaded_max_stretch": 1.089902949199448,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.0835372849055853,
                "max_critical_od_stretch": 1.089902949199448,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 10.994948334980428,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 419.93938001976517,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {},
                  "total_opposing_work_s": 0.0
                }
              },
              {
                "disabled_arcs": [
                  "e_dne_d_rev",
                  "e_dne_u_fwd",
                  "e_dse_d_fwd",
                  "e_dse_u_rev",
                  "e_dsw_d_fwd",
                  "e_dsw_u_rev",
                  "e_nr_v_fwd",
                  "e_sl_v_fwd",
                  "e_sm1_rev",
                  "e_sm2_rev",
                  "e_sr_v_rev",
                  "e_sw1_fwd",
                  "e_sw2_fwd"
                ],
                "rejection_reasons": [
                  "no_net_opposing_work_relief"
                ],
                "loaded_mean_stretch": 1.0417686424527928,
                "loaded_max_stretch": 1.089902949199448,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.0417686424527928,
                "max_critical_od_stretch": 1.089902949199448,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 0.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 403.93938001976517,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {
                    "lane:e_dnw_d:d_nw:nm_l": 10.994948334980428
                  },
                  "total_opposing_work_s": 10.994948334980428
                }
              },
              {
                "disabled_arcs": [
                  "e_dne_d_rev",
                  "e_dne_u_fwd",
                  "e_dnw_d_fwd",
                  "e_dnw_u_rev",
                  "e_dse_d_fwd",
                  "e_dse_u_rev",
                  "e_er_n_rev",
                  "e_er_s_rev",
                  "e_nl_v_fwd",
                  "e_nm1_fwd",
                  "e_nm2_fwd",
                  "e_nr_v_fwd",
                  "e_nw1_rev",
                  "e_nw2_rev",
                  "e_sl_v_fwd",
                  "e_sm1_rev",
                  "e_sm2_rev",
                  "e_sr_v_rev",
                  "e_sw1_fwd",
                  "e_sw2_fwd",
                  "e_wl_n_fwd",
                  "e_wl_s_fwd"
                ],
                "rejection_reasons": [
                  "no_net_opposing_work_relief",
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.1140273673623133,
                "loaded_max_stretch": 1.3627463931392645,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.1140273673623133,
                "max_critical_od_stretch": 1.3627463931392645,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 0.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 436.5959433563926,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {},
                  "total_opposing_work_s": 0.0
                }
              },
              {
                "disabled_arcs": [
                  "e_dne_d_rev",
                  "e_dne_u_fwd",
                  "e_dnw_d_fwd",
                  "e_dnw_u_rev",
                  "e_dse_d_fwd",
                  "e_dse_u_rev",
                  "e_er_n_rev",
                  "e_er_s_rev",
                  "e_nm1_fwd",
                  "e_nm2_fwd",
                  "e_nr_v_fwd",
                  "e_nw1_rev",
                  "e_nw2_rev",
                  "e_sl_v_fwd",
                  "e_sm1_rev",
                  "e_sm2_rev",
                  "e_sr_v_rev",
                  "e_sw1_fwd",
                  "e_sw2_fwd",
                  "e_wl_n_fwd",
                  "e_wl_s_fwd"
                ],
                "rejection_reasons": [
                  "no_net_opposing_work_relief",
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.1140273673623133,
                "loaded_max_stretch": 1.3627463931392645,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.1140273673623133,
                "max_critical_od_stretch": 1.3627463931392645,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 0.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 436.5959433563926,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {},
                  "total_opposing_work_s": 0.0
                }
              },
              {
                "disabled_arcs": [
                  "e_dne_d_rev",
                  "e_dne_u_fwd",
                  "e_dnw_d_fwd",
                  "e_dnw_u_rev",
                  "e_dse_d_fwd",
                  "e_dse_u_rev",
                  "e_dsw_d_fwd",
                  "e_dsw_u_rev",
                  "e_er_n_rev",
                  "e_er_s_rev",
                  "e_nl_v_fwd",
                  "e_nm1_fwd",
                  "e_nm2_fwd",
                  "e_nr_v_fwd",
                  "e_nw1_rev",
                  "e_nw2_rev",
                  "e_sl_v_fwd",
                  "e_sm1_rev",
                  "e_sm2_rev",
                  "e_sr_v_rev",
                  "e_sw1_fwd",
                  "e_sw2_fwd",
                  "e_wl_n_fwd",
                  "e_wl_s_fwd"
                ],
                "rejection_reasons": [
                  "no_net_opposing_work_relief",
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.1140273673623133,
                "loaded_max_stretch": 1.3627463931392645,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.1140273673623133,
                "max_critical_od_stretch": 1.3627463931392645,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 0.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 436.5959433563926,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {},
                  "total_opposing_work_s": 0.0
                }
              },
              {
                "disabled_arcs": [
                  "e_dne_d_rev",
                  "e_dne_u_fwd",
                  "e_dnw_d_fwd",
                  "e_dnw_u_rev",
                  "e_dse_d_fwd",
                  "e_dse_u_rev",
                  "e_dsw_d_fwd",
                  "e_dsw_u_rev",
                  "e_er_n_rev",
                  "e_er_s_rev",
                  "e_nm1_fwd",
                  "e_nm2_fwd",
                  "e_nr_v_fwd",
                  "e_nw1_rev",
                  "e_nw2_rev",
                  "e_sl_v_fwd",
                  "e_sm1_rev",
                  "e_sm2_rev",
                  "e_sr_v_rev",
                  "e_sw1_fwd",
                  "e_sw2_fwd",
                  "e_wl_n_fwd",
                  "e_wl_s_fwd"
                ],
                "rejection_reasons": [
                  "no_net_opposing_work_relief",
                  "demand_mean_stretch_exceeded",
                  "critical_od_stretch_exceeded"
                ],
                "loaded_mean_stretch": 1.1140273673623133,
                "loaded_max_stretch": 1.3627463931392645,
                "empty_mean_stretch": 1.0,
                "empty_max_stretch": 1.0,
                "demand_mean_stretch": 1.1140273673623133,
                "max_critical_od_stretch": 1.3627463931392645,
                "relocated_opposing_resources": [],
                "net_opposing_work_relief_s": 0.0,
                "vehicle_flow_after": {
                  "loaded_travel_work_s": 436.5959433563926,
                  "empty_travel_work_s": 0.0,
                  "max_vehicle_imbalance": 0.0,
                  "opposing_work_s": {},
                  "total_opposing_work_s": 0.0
                }
              }
            ]
          }
        },
        "features": {
          "scenario_id": "unseen_twin_loop_depot",
          "maturity_level": "MV3",
          "authored_fleet_cap": 16,
          "node_count": 20,
          "edge_count": 52,
          "cycle_rank": 7,
          "bridge_count": 2,
          "bridge_ratio": 0.07692307692307693,
          "choke_resource": "lane:e_nw1",
          "choke_class": "opposing_corridor",
          "demand_opposing_edges": 10,
          "od_count": 6,
          "od_trip_time_cv": 0.1166543958327544,
          "a1_v2_admitted": true,
          "a1_v2_disabled_arcs": [
            "e_dne_d_rev",
            "e_dne_u_fwd",
            "e_dnw_d_fwd",
            "e_dnw_u_rev",
            "e_dse_d_fwd",
            "e_dse_u_rev",
            "e_nm1_fwd",
            "e_nm2_fwd",
            "e_nr_v_fwd",
            "e_nw1_rev",
            "e_nw2_rev",
            "e_sl_v_fwd",
            "e_sm1_rev",
            "e_sm2_rev",
            "e_sr_v_rev",
            "e_sw1_fwd",
            "e_sw2_fwd"
          ],
          "a1_v2_demand_mean_stretch": 1.053569635172436,
          "a1_v2_max_od_stretch": 1.141611912635719,
          "u2_tight_jph": 771.4285714291593
        },
        "falsification_rule_ids": [
          "F1_MULTI_LOOP_OPPOSING",
          "F3_MULTI_OD_FAIR_DISPATCH"
        ]
      },
      "physical_feedback": false
    }
  },
  "stratum_policies": [
    {
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "policies": {
        "Always_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Ungated_A1_v1": {
          "authority": "A1_FIXED_TRAFFIC_ORG",
          "dispatch_arm": "B4_Fair",
          "a1_mode": "v1",
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Ungated_A1_v2": {
          "authority": "A1_FIXED_TRAFFIC_ORG",
          "dispatch_arm": "B4_Fair",
          "a1_mode": "v2",
          "expected_disabled": [],
          "enforce_a1_v2_gates": false
        },
        "A0_B4_Fair": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Frozen_Selector": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "B4_v211": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_v211",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "matched_authority_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        }
      }
    },
    {
      "scenario_id": "railway03_slp",
      "horizon_s": 3600,
      "shock": "rush_order_insertion",
      "policies": {
        "Always_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Frozen_Selector": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        }
      }
    },
    {
      "scenario_id": "railway03_slp",
      "horizon_s": 3600,
      "shock": "corridor_blockage_vehicle_delay",
      "policies": {
        "Always_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Frozen_Selector": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        }
      }
    },
    {
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "policies": {
        "Always_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Ungated_A1_v1": {
          "authority": "A1_FIXED_TRAFFIC_ORG",
          "dispatch_arm": "B4_Fair",
          "a1_mode": "v1",
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Ungated_A1_v2": {
          "authority": "A1_FIXED_TRAFFIC_ORG",
          "dispatch_arm": "B4_Fair",
          "a1_mode": "v2",
          "expected_disabled": [],
          "enforce_a1_v2_gates": false
        },
        "A0_B4_Fair": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Frozen_Selector": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "B4_v211": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_v211",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "matched_authority_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        }
      }
    },
    {
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "policies": {
        "Always_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Ungated_A1_v1": {
          "authority": "A1_FIXED_TRAFFIC_ORG",
          "dispatch_arm": "B4_Fair",
          "a1_mode": "v1",
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Ungated_A1_v2": {
          "authority": "A1_FIXED_TRAFFIC_ORG",
          "dispatch_arm": "B4_Fair",
          "a1_mode": "v2",
          "expected_disabled": [],
          "enforce_a1_v2_gates": false
        },
        "A0_B4_Fair": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Frozen_Selector": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "B4_v211": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_v211",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "matched_authority_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        }
      }
    },
    {
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "policies": {
        "Always_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Ungated_A1_v1": {
          "authority": "A1_FIXED_TRAFFIC_ORG",
          "dispatch_arm": "B4_Fair",
          "a1_mode": "v1",
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Ungated_A1_v2": {
          "authority": "A1_FIXED_TRAFFIC_ORG",
          "dispatch_arm": "B4_Fair",
          "a1_mode": "v2",
          "expected_disabled": [],
          "enforce_a1_v2_gates": false
        },
        "A0_B4_Fair": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Frozen_Selector": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "B4_v211": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_v211",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "matched_authority_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        }
      }
    },
    {
      "scenario_id": "Workshop-E",
      "horizon_s": 3600,
      "shock": "rush_order_insertion",
      "policies": {
        "Always_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Frozen_Selector": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        }
      }
    },
    {
      "scenario_id": "Workshop-E",
      "horizon_s": 3600,
      "shock": "corridor_blockage_vehicle_delay",
      "policies": {
        "Always_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Frozen_Selector": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        }
      }
    },
    {
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "policies": {
        "Always_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Ungated_A1_v1": {
          "authority": "A1_FIXED_TRAFFIC_ORG",
          "dispatch_arm": "B4_Fair",
          "a1_mode": "v1",
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Ungated_A1_v2": {
          "authority": "A1_FIXED_TRAFFIC_ORG",
          "dispatch_arm": "B4_Fair",
          "a1_mode": "v2",
          "expected_disabled": [],
          "enforce_a1_v2_gates": false
        },
        "A0_B4_Fair": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Frozen_Selector": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "B4_v211": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_v211",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "matched_authority_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        }
      }
    },
    {
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "policies": {
        "Always_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Ungated_A1_v1": {
          "authority": "A1_FIXED_TRAFFIC_ORG",
          "dispatch_arm": "B4_Fair",
          "a1_mode": "v1",
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Ungated_A1_v2": {
          "authority": "A1_FIXED_TRAFFIC_ORG",
          "dispatch_arm": "B4_Fair",
          "a1_mode": "v2",
          "expected_disabled": [],
          "enforce_a1_v2_gates": false
        },
        "A0_B4_Fair": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Frozen_Selector": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "B4_v211": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_v211",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "matched_authority_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        }
      }
    },
    {
      "scenario_id": "railway02",
      "horizon_s": 14400,
      "shock": "steady",
      "policies": {
        "Always_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Frozen_Selector": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        }
      }
    },
    {
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "policies": {
        "Always_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Ungated_A1_v1": {
          "authority": "A1_FIXED_TRAFFIC_ORG",
          "dispatch_arm": "B4_Fair",
          "a1_mode": "v1",
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Ungated_A1_v2": {
          "authority": "A1_FIXED_TRAFFIC_ORG",
          "dispatch_arm": "B4_Fair",
          "a1_mode": "v2",
          "expected_disabled": [],
          "enforce_a1_v2_gates": false
        },
        "A0_B4_Fair": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Frozen_Selector": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "B4_v211": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_v211",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "matched_authority_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        }
      }
    },
    {
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 3600,
      "shock": "rush_order_insertion",
      "policies": {
        "Always_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Frozen_Selector": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        }
      }
    },
    {
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 3600,
      "shock": "corridor_blockage_vehicle_delay",
      "policies": {
        "Always_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Frozen_Selector": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        }
      }
    },
    {
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "policies": {
        "Always_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Ungated_A1_v1": {
          "authority": "A1_FIXED_TRAFFIC_ORG",
          "dispatch_arm": "B4_Fair",
          "a1_mode": "v1",
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Ungated_A1_v2": {
          "authority": "A1_FIXED_TRAFFIC_ORG",
          "dispatch_arm": "B4_Fair",
          "a1_mode": "v2",
          "expected_disabled": [
            "e_e_ne_fwd",
            "e_e_se_fwd",
            "e_me_fwd",
            "e_mn_rev",
            "e_ms_rev",
            "e_mw_fwd",
            "e_n_ne_rev",
            "e_n_nw_rev",
            "e_s_se_rev",
            "e_s_sw_fwd",
            "e_w_nw_fwd",
            "e_w_sw_rev"
          ],
          "enforce_a1_v2_gates": false
        },
        "A0_B4_Fair": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Frozen_Selector": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "B4_v211": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_v211",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "matched_authority_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        }
      }
    },
    {
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "policies": {
        "Always_B0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B0",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Ungated_A1_v1": {
          "authority": "A1_FIXED_TRAFFIC_ORG",
          "dispatch_arm": "B4_Fair",
          "a1_mode": "v1",
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Ungated_A1_v2": {
          "authority": "A1_FIXED_TRAFFIC_ORG",
          "dispatch_arm": "B4_Fair",
          "a1_mode": "v2",
          "expected_disabled": [
            "e_dne_d_rev",
            "e_dne_u_fwd",
            "e_dnw_d_rev",
            "e_dnw_u_fwd",
            "e_dse_d_fwd",
            "e_dse_u_rev",
            "e_nm1_rev",
            "e_nm2_rev",
            "e_nr_v_fwd",
            "e_nw1_fwd",
            "e_nw2_fwd",
            "e_sl_v_fwd",
            "e_sm1_rev",
            "e_sm2_rev",
            "e_sr_v_rev",
            "e_sw1_fwd",
            "e_sw2_fwd"
          ],
          "enforce_a1_v2_gates": false
        },
        "A0_B4_Fair": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "Frozen_Selector": {
          "authority": "A1_FIXED_TRAFFIC_ORG",
          "dispatch_arm": "B4_Fair",
          "a1_mode": "v2",
          "expected_disabled": [
            "e_dne_d_rev",
            "e_dne_u_fwd",
            "e_dnw_d_fwd",
            "e_dnw_u_rev",
            "e_dse_d_fwd",
            "e_dse_u_rev",
            "e_nm1_fwd",
            "e_nm2_fwd",
            "e_nr_v_fwd",
            "e_nw1_rev",
            "e_nw2_rev",
            "e_sl_v_fwd",
            "e_sm1_rev",
            "e_sm2_rev",
            "e_sr_v_rev",
            "e_sw1_fwd",
            "e_sw2_fwd"
          ],
          "enforce_a1_v2_gates": true
        },
        "matched_dispatch_A0": {
          "authority": "A0_FIXED_STRICT",
          "dispatch_arm": "B4_Fair",
          "a1_mode": null,
          "expected_disabled": [],
          "enforce_a1_v2_gates": true
        },
        "B4_v211": {
          "authority": "A1_FIXED_TRAFFIC_ORG",
          "dispatch_arm": "B4_v211",
          "a1_mode": "v2",
          "expected_disabled": [
            "e_dne_d_rev",
            "e_dne_u_fwd",
            "e_dnw_d_fwd",
            "e_dnw_u_rev",
            "e_dse_d_fwd",
            "e_dse_u_rev",
            "e_nm1_fwd",
            "e_nm2_fwd",
            "e_nr_v_fwd",
            "e_nw1_rev",
            "e_nw2_rev",
            "e_sl_v_fwd",
            "e_sm1_rev",
            "e_sm2_rev",
            "e_sr_v_rev",
            "e_sw1_fwd",
            "e_sw2_fwd"
          ],
          "enforce_a1_v2_gates": true
        },
        "matched_authority_B0": {
          "authority": "A1_FIXED_TRAFFIC_ORG",
          "dispatch_arm": "B0",
          "a1_mode": "v2",
          "expected_disabled": [
            "e_dne_d_rev",
            "e_dne_u_fwd",
            "e_dnw_d_fwd",
            "e_dnw_u_rev",
            "e_dse_d_fwd",
            "e_dse_u_rev",
            "e_nm1_fwd",
            "e_nm2_fwd",
            "e_nr_v_fwd",
            "e_nw1_rev",
            "e_nw2_rev",
            "e_sl_v_fwd",
            "e_sm1_rev",
            "e_sm2_rev",
            "e_sr_v_rev",
            "e_sw1_fwd",
            "e_sw2_fwd"
          ],
          "enforce_a1_v2_gates": true
        }
      }
    }
  ],
  "paired_panels": [
    {
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12401,
      "assignments": {
        "Always_B0": "e2c3562fb76937f83a6022cccb250498f5de76d1a69360d5119c84ecdcb05ac2",
        "Ungated_A1_v1": "07d6eced0883946d61e9f4aa521e9ae0fb155b82d9a4eff6c1f2a324a4c1023d",
        "Ungated_A1_v2": "5b0c02aec977ededa5353dc2cac7f254105efda8dfec80ec7a7cc7e4c4b7b125",
        "A0_B4_Fair": "9a62c15f142ca7425c557daa5163e96d6c9073586d5ef3800ee204c9998dc752",
        "Frozen_Selector": "9a62c15f142ca7425c557daa5163e96d6c9073586d5ef3800ee204c9998dc752",
        "B4_v211": "9925dca1712bb6ada88e3bc5e02a93b0bb212f4cb239f6d8fc501b95662c7abb",
        "matched_authority_B0": "e2c3562fb76937f83a6022cccb250498f5de76d1a69360d5119c84ecdcb05ac2"
      }
    },
    {
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12402,
      "assignments": {
        "Always_B0": "50402d9322003c1405a76885e581d2781c5f6c0623151436ed9aa4ef17eee1f3",
        "Ungated_A1_v1": "e487df92eb023f0b16edfc9cc3cf367c84949c1649be7f28f3b5c9381dca3d82",
        "Ungated_A1_v2": "ba162ae405ab4a07353c7b268b617c7130fbeb16cccbe1229e55a220a68cd770",
        "A0_B4_Fair": "acaba154cd0e89c1b4c2da20deb504aae506ced77f079d4956e1aa72b9f25fd6",
        "Frozen_Selector": "acaba154cd0e89c1b4c2da20deb504aae506ced77f079d4956e1aa72b9f25fd6",
        "B4_v211": "8b4c59116cfa177c8a921fe8a220e0056336ef4ac35b911735bf69284fcb3dea",
        "matched_authority_B0": "50402d9322003c1405a76885e581d2781c5f6c0623151436ed9aa4ef17eee1f3"
      }
    },
    {
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12403,
      "assignments": {
        "Always_B0": "ab2bba81fe08ce8dfc616e581b7a5f7c822704cf9157c8f566148198607a3590",
        "Ungated_A1_v1": "84d7088d1945b67e9707a6e9727c88e9a7947e1070a86a2072fe3ce6ada1cb5d",
        "Ungated_A1_v2": "3a7edf781dd80f919546cdc627dc99cc51b1694dc4afe9e78210f80775ac9ba6",
        "A0_B4_Fair": "0058f52c861db20c699fbbcea2d630be66b5ad97014dc55936a0fca03ebf7d57",
        "Frozen_Selector": "0058f52c861db20c699fbbcea2d630be66b5ad97014dc55936a0fca03ebf7d57",
        "B4_v211": "4b2d93c1596c18a3dd32bdacda948d4bb71305c2716fa81fdf41da578584b5e0",
        "matched_authority_B0": "ab2bba81fe08ce8dfc616e581b7a5f7c822704cf9157c8f566148198607a3590"
      }
    },
    {
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12404,
      "assignments": {
        "Always_B0": "4c2e622ee460b0ae3cb74fdff5dcd3aa03296e1ec5186ead2501ca1e87b06432",
        "Ungated_A1_v1": "13218e53df177f4a18706c62a91995efd1f98e9711c40a5d8776a7f0ec851451",
        "Ungated_A1_v2": "491afd70e44f5a2289e69dc4d17f42c77c6cf9ea36536826e6695473c10d1bd4",
        "A0_B4_Fair": "3956cf8b877b83b3d2f6415e5d5de9a17cb4c20df18307cb6bf0dcb6f00acd1e",
        "Frozen_Selector": "3956cf8b877b83b3d2f6415e5d5de9a17cb4c20df18307cb6bf0dcb6f00acd1e",
        "B4_v211": "a47ddb2c2c83a59490bb4fb1a1707f8f85b42698a3cc76b60b51d65970239169",
        "matched_authority_B0": "4c2e622ee460b0ae3cb74fdff5dcd3aa03296e1ec5186ead2501ca1e87b06432"
      }
    },
    {
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12405,
      "assignments": {
        "Always_B0": "c544694cf519e11afd2519d4cd53453195c31c9cbeac765c0f1f78b9b1887efb",
        "Ungated_A1_v1": "c0df1e978e80362f5ed9375f0c4cbd6c175d522165ee60e0fa80ffdc38b7aded",
        "Ungated_A1_v2": "8da067732130a3477e66569c639b39dd6accbf713b22d8d2053460be084719e8",
        "A0_B4_Fair": "9be54d6afcd0d2f17b73d60593791f2166a4f8ed7a9b571f2e5d7afed4025e4f",
        "Frozen_Selector": "9be54d6afcd0d2f17b73d60593791f2166a4f8ed7a9b571f2e5d7afed4025e4f",
        "B4_v211": "c3583cd0ae6e4bd6cee0edb5f3a6a82a4bffb1411e186aca7b9db09810a91bf3",
        "matched_authority_B0": "c544694cf519e11afd2519d4cd53453195c31c9cbeac765c0f1f78b9b1887efb"
      }
    },
    {
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12406,
      "assignments": {
        "Always_B0": "12a87292d29cbe5bee23c2920a43c04567767ce917bb49d0b8013aff192a8a0d",
        "Ungated_A1_v1": "9b54bec50fb377f65d8f7d5367730403599b902f20ce0026d9c769af78928d6e",
        "Ungated_A1_v2": "638bf3d8101cc7fac0c8d3f7af399d78a8f83530f6389841c9cc76524ad51969",
        "A0_B4_Fair": "46fa625c099f3b5a732354320a3d02ebe2829550c424781ce6bda0d81d562995",
        "Frozen_Selector": "46fa625c099f3b5a732354320a3d02ebe2829550c424781ce6bda0d81d562995",
        "B4_v211": "58de2f79b3dbd8ea1a9778237cb36ac5639662bb36641f2aaa31f9751591b4d4",
        "matched_authority_B0": "12a87292d29cbe5bee23c2920a43c04567767ce917bb49d0b8013aff192a8a0d"
      }
    },
    {
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12407,
      "assignments": {
        "Always_B0": "2150eae5106170ebf79fefdcb159263bac91d7b40652bc94a61dd59b60a06821",
        "Ungated_A1_v1": "45063e6f373aaf21cde0594df05ebc4abd060f582d0cbea29d285bcf0365daef",
        "Ungated_A1_v2": "acdcf639cb9350b6862d00ee25e9a3967b2e9b903431d6848cae9865d5878ac9",
        "A0_B4_Fair": "c74b5e0b1e193db23c891c77abbf2321583a4e7c296c480e3fd9a7d1d830286d",
        "Frozen_Selector": "c74b5e0b1e193db23c891c77abbf2321583a4e7c296c480e3fd9a7d1d830286d",
        "B4_v211": "8ed6995778e0b15de4fef72e57e0537e140e9e8940d5b47dab5d22a18c9eb987",
        "matched_authority_B0": "2150eae5106170ebf79fefdcb159263bac91d7b40652bc94a61dd59b60a06821"
      }
    },
    {
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12408,
      "assignments": {
        "Always_B0": "de8275bbf7e21aacc75017667913c0c58ff06fb240756aae8cfe374b3a9473c1",
        "Ungated_A1_v1": "6bbdb2f801cce198967c0d10bf228d50a24b349d2c620a883c1e56f00b7b3fb2",
        "Ungated_A1_v2": "14336af4bc8e958c01db26ee96750d5e3a20d509d8a6767c6feb3aed6068d56b",
        "A0_B4_Fair": "f89cdd5dbece764548597ac19d8d053c1ec75aaf73bae8de96647574ad9d0290",
        "Frozen_Selector": "f89cdd5dbece764548597ac19d8d053c1ec75aaf73bae8de96647574ad9d0290",
        "B4_v211": "8a1b0cb41a782741cf2d52a78214565ccfa70b79070af7856dd0c7617bf270b3",
        "matched_authority_B0": "de8275bbf7e21aacc75017667913c0c58ff06fb240756aae8cfe374b3a9473c1"
      }
    },
    {
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12409,
      "assignments": {
        "Always_B0": "480848576e18a4d487a168c0626cc2a9d880db430584b1feaf3f08551c3d72ee",
        "Ungated_A1_v1": "a2b065314243e52ee77f67ddbacc1109edb69e2e535a152b51ea1f713a8eb831",
        "Ungated_A1_v2": "9abfc003633a2d04824ea63b5dd7c4323552b9494585fdf79f4c2c4c63ae6195",
        "A0_B4_Fair": "84f5180d69205330b7f651739f8db1f85607e51b16a152c62d2dc022889fd489",
        "Frozen_Selector": "84f5180d69205330b7f651739f8db1f85607e51b16a152c62d2dc022889fd489",
        "B4_v211": "fb411a09089914c2b4710bc13ba6230802f61e5e2e1d10f5bf48e6d450af34ed",
        "matched_authority_B0": "480848576e18a4d487a168c0626cc2a9d880db430584b1feaf3f08551c3d72ee"
      }
    },
    {
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12410,
      "assignments": {
        "Always_B0": "027e3c7c25cf546468cf02c2d26da57a4a6d709816b4ebd23de744fb3577e6f4",
        "Ungated_A1_v1": "43b1a24eff28c7f34ef044ea9a4558ee3a15a23085ba1e0366a20369f016cc38",
        "Ungated_A1_v2": "9e9f1914ad1e77f232582a48c0b6f9b4bdc304d49cc5770115e6f8ecf9097ece",
        "A0_B4_Fair": "a40273b9b5334ae78c22444d859d3b2fefc5d6048c7c560656eff25f33d894b7",
        "Frozen_Selector": "a40273b9b5334ae78c22444d859d3b2fefc5d6048c7c560656eff25f33d894b7",
        "B4_v211": "23c3cd06d11da4420158643384fd172093ee11fee2c930a6078abe4be4b18e5c",
        "matched_authority_B0": "027e3c7c25cf546468cf02c2d26da57a4a6d709816b4ebd23de744fb3577e6f4"
      }
    },
    {
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12411,
      "assignments": {
        "Always_B0": "b112d920ab1f22c4bf68b5b29df2d2452269977273d577177cb460fdff1b2e2c",
        "Ungated_A1_v1": "cb13bc4534d7fd819afe018c82a79ef0522b4ff6ba3fdaa2fd3749482750e153",
        "Ungated_A1_v2": "664c6b1911d06aa64bcbfc519cc3168ebb9dd245b4f8f79439f7e1e912ec152b",
        "A0_B4_Fair": "07d6e5d24c66a00c97f0d760cb6d7b4ce6e1a6d515d4c92d58442139e188483c",
        "Frozen_Selector": "07d6e5d24c66a00c97f0d760cb6d7b4ce6e1a6d515d4c92d58442139e188483c",
        "B4_v211": "af43a5002c2adb5279681f0c799768fbfcdf378b1026c1c23db0536c1b11384d",
        "matched_authority_B0": "b112d920ab1f22c4bf68b5b29df2d2452269977273d577177cb460fdff1b2e2c"
      }
    },
    {
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12412,
      "assignments": {
        "Always_B0": "3f29e55e9855611feafe741ad15e3c0ca9c61bcf98694a94c10c466b2209bf05",
        "Ungated_A1_v1": "43c0c4771be292e594938ad53e6f9eae83d09cb482f03e07ea872733e62d3840",
        "Ungated_A1_v2": "d913cc249fc0f3844ca7d37cee65d9d1e15ce4f1a32b3068a79aa6397a07bf61",
        "A0_B4_Fair": "c4370e2d88992add6d4f20ca7d3e996757e5f67047dc1b3af92f04a5b74af0f6",
        "Frozen_Selector": "c4370e2d88992add6d4f20ca7d3e996757e5f67047dc1b3af92f04a5b74af0f6",
        "B4_v211": "53e41bb23a2d9601024be1e8b3d476fd9081e5ac7a6fc6d76a1ea60435681a11",
        "matched_authority_B0": "3f29e55e9855611feafe741ad15e3c0ca9c61bcf98694a94c10c466b2209bf05"
      }
    },
    {
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12413,
      "assignments": {
        "Always_B0": "5ee737f93a628b0b6a5962ca7753f687f506cefd808d76a29ddf64f4fb3b713d",
        "Ungated_A1_v1": "f52d011d1aa12249098517aa3c72605f943f5318794bef42c3784c86952333db",
        "Ungated_A1_v2": "b98b875063839ca41b0f0d6a44f93b8efab5e1ceaf8cc80ca264d8d9ac2d8078",
        "A0_B4_Fair": "4f62ed16f6c2ab5d261d1f7510ca9ecb55e93c60a7891fff16cdde85ebe6ead1",
        "Frozen_Selector": "4f62ed16f6c2ab5d261d1f7510ca9ecb55e93c60a7891fff16cdde85ebe6ead1",
        "B4_v211": "68128bee4bdc9a0b212cd2a4a1fcdeda5b3b5e4d70eb9b3fd2e9598632e80744",
        "matched_authority_B0": "5ee737f93a628b0b6a5962ca7753f687f506cefd808d76a29ddf64f4fb3b713d"
      }
    },
    {
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12414,
      "assignments": {
        "Always_B0": "896c1d9cbb130feb2b0c630ec7c0df467659bf4c6e1100df93c526ae6c5e250a",
        "Ungated_A1_v1": "b9fd2c59a04fc6c465fd8697c95fe0a8fc8b5a773eba84e74ed3c4d62985a77d",
        "Ungated_A1_v2": "dfebca0230ac9dbbda84e110f82e686c1c4295d45f57293d113567d9ca1cd9f6",
        "A0_B4_Fair": "1511bdf1aaa7b6e4b178b15aeeba6a0440d0cf738ebc5df36a1297afffc57ac6",
        "Frozen_Selector": "1511bdf1aaa7b6e4b178b15aeeba6a0440d0cf738ebc5df36a1297afffc57ac6",
        "B4_v211": "19a82b45a2b05af91223ef153d0f790895c4301056d5a353f35897de53766dbe",
        "matched_authority_B0": "896c1d9cbb130feb2b0c630ec7c0df467659bf4c6e1100df93c526ae6c5e250a"
      }
    },
    {
      "scenario_id": "railway03_slp",
      "horizon_s": 3600,
      "shock": "rush_order_insertion",
      "seed": 12401,
      "assignments": {
        "Always_B0": "d58bc37b5a69a397d99dd2e18b80d908bce022ad7c2f834e49f6fe1436247a6f",
        "Frozen_Selector": "b12eec7f9c264a4c61e1c778b24bccd68e88dbe867769b9904bbea7353d99f21"
      }
    },
    {
      "scenario_id": "railway03_slp",
      "horizon_s": 3600,
      "shock": "rush_order_insertion",
      "seed": 12402,
      "assignments": {
        "Always_B0": "f1a1a68b4e574745f8aa3e54fa8b4c55d6af354b52ac6c086b8779ca15be20eb",
        "Frozen_Selector": "3fb9c188f82999fe813e834c4ee0583e5900a058aa30c3c0ddaefe370731ab62"
      }
    },
    {
      "scenario_id": "railway03_slp",
      "horizon_s": 3600,
      "shock": "corridor_blockage_vehicle_delay",
      "seed": 12401,
      "assignments": {
        "Always_B0": "d78c655cbc5eab303d1b4370768d8fe1c2a6e7c1862604964afa591cb43b5dec",
        "Frozen_Selector": "753088a048866190e9a77a2c960684a930e81b607d80a684ee992cfb682ebc03"
      }
    },
    {
      "scenario_id": "railway03_slp",
      "horizon_s": 3600,
      "shock": "corridor_blockage_vehicle_delay",
      "seed": 12402,
      "assignments": {
        "Always_B0": "f239de4c832caee1f7a06740664d12f9d5d2a4ae71c59bc2cc1686c012627607",
        "Frozen_Selector": "f21715c5f73bae4fef73a692ac0e16aacccc50774841898382b1974c8e933bff"
      }
    },
    {
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12401,
      "assignments": {
        "Always_B0": "0b91c79a1befebd61da1e60981c551a013f1fa54ad9e2780d5b7b518a470483c",
        "Ungated_A1_v1": "695f7d48deaa1435c4375177ba774d64503065cfa91e7f639844883ed00499a6",
        "Ungated_A1_v2": "61fa7cbdd7a20cf9eb3b2bf7343a8f1b230cc93bf4bced08594429366e0d2056",
        "A0_B4_Fair": "1677338a75f0225a0184d864dd58eec90e67c08cc5764f77965786b98abdcb6b",
        "Frozen_Selector": "1677338a75f0225a0184d864dd58eec90e67c08cc5764f77965786b98abdcb6b",
        "B4_v211": "7b9fea5852e53ab67f8c8d819ffd8ea13640c4300c64a206d4b7175d8e152e44",
        "matched_authority_B0": "0b91c79a1befebd61da1e60981c551a013f1fa54ad9e2780d5b7b518a470483c"
      }
    },
    {
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12402,
      "assignments": {
        "Always_B0": "6c168fda095b8ad4e97ed57e52b5fd6ff68be010f6c893d58690ecd281fd0308",
        "Ungated_A1_v1": "1357726c22938bf88e88bb18f3a72f19ba41c392029223d362404c6adcbf8eba",
        "Ungated_A1_v2": "3cbe66e299c47efb03b58b62bfd5dec99b57170f284a3801cec20c53caa48447",
        "A0_B4_Fair": "11790d0637ba782249584b2b228a7a7b8ce95e195bd5d14e00a4bb4c6ebe5e61",
        "Frozen_Selector": "11790d0637ba782249584b2b228a7a7b8ce95e195bd5d14e00a4bb4c6ebe5e61",
        "B4_v211": "96ca5e826c9fec185e8bb8a9c4e55cfa9e40f9139af5c1064b19058964ba05ef",
        "matched_authority_B0": "6c168fda095b8ad4e97ed57e52b5fd6ff68be010f6c893d58690ecd281fd0308"
      }
    },
    {
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12403,
      "assignments": {
        "Always_B0": "82bed376ff1feb035e91252ad2106a2286d4843f33b14dd32c7aed007f9912e6",
        "Ungated_A1_v1": "5b7dbc30bd64fa7b86001ce08cc72d8256061eb2e518747d3b6f7c4582d76d0a",
        "Ungated_A1_v2": "aae51b68b68d90b348dd7b9cdc972ec239a5ee27f510dc26630a86f352e46e83",
        "A0_B4_Fair": "5b64c972df1861030cd8ff52d296dfbfdce2e615b4f99c8143c05f33ba651dac",
        "Frozen_Selector": "5b64c972df1861030cd8ff52d296dfbfdce2e615b4f99c8143c05f33ba651dac",
        "B4_v211": "9588fb24abe8eda3fce3e7baadb561ee0a0ece13ac557e772cced859918a28ec",
        "matched_authority_B0": "82bed376ff1feb035e91252ad2106a2286d4843f33b14dd32c7aed007f9912e6"
      }
    },
    {
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12404,
      "assignments": {
        "Always_B0": "c740453dad5e8399cd7d87f882f72284a360b9880fc35674e81fb5f4bd9a4ac4",
        "Ungated_A1_v1": "fe65f853c4f333db9f6c8c02731a72081902d373d10f4d418b8c4c894714beeb",
        "Ungated_A1_v2": "7acb706d79a252b037558bcdac2e43e43aa1caef073102815e6e3f78c281ddcd",
        "A0_B4_Fair": "ca7169989439739d19952a597d1facb8a4e5a86cbfa369b994a2fb447bb56451",
        "Frozen_Selector": "ca7169989439739d19952a597d1facb8a4e5a86cbfa369b994a2fb447bb56451",
        "B4_v211": "ca54749a6aff9871b7b9e79971435ddd7d07b2f9889ad8c936d55eb31b252ebb",
        "matched_authority_B0": "c740453dad5e8399cd7d87f882f72284a360b9880fc35674e81fb5f4bd9a4ac4"
      }
    },
    {
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12405,
      "assignments": {
        "Always_B0": "1805ed98688b6c18d795c8282c0ebfa6b79cad79158d343688ad585ebf333330",
        "Ungated_A1_v1": "aaea80c0901539ba751bcf5dd874d6989cd5db956440e844b9f9dbe5ab426079",
        "Ungated_A1_v2": "95053d1190c8dc03d78e2624d10cb2afa9218fe1cda5df5c57b9944fb4b68b05",
        "A0_B4_Fair": "0c4631f99202309025c68cbebbcf69167052491c59f05e352ab4f7b1692b0250",
        "Frozen_Selector": "0c4631f99202309025c68cbebbcf69167052491c59f05e352ab4f7b1692b0250",
        "B4_v211": "ecac2bf550b2949884d17561c4bc9d92955a4775290dc4af9ac41fadf170b9d0",
        "matched_authority_B0": "1805ed98688b6c18d795c8282c0ebfa6b79cad79158d343688ad585ebf333330"
      }
    },
    {
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12406,
      "assignments": {
        "Always_B0": "1388020249aafe9d422c6fcd554df7435953adcfac0bc701a7da20ec98dd0248",
        "Ungated_A1_v1": "2868d52e2730d145bb9de76e03703b262e390a2b283856b4d62fb8c6d3821d8f",
        "Ungated_A1_v2": "95e1960a6d4f92162a2561ea3b08744c79b548fee6b1214b2e5c5589dacac682",
        "A0_B4_Fair": "781adaaa15292b653f0625f916ba5044b969c91157e95e07c70fe1138a489180",
        "Frozen_Selector": "781adaaa15292b653f0625f916ba5044b969c91157e95e07c70fe1138a489180",
        "B4_v211": "86f915125f022cfaa71db621127b4b7c7ccbd4733473fae5a5977850ff9fd259",
        "matched_authority_B0": "1388020249aafe9d422c6fcd554df7435953adcfac0bc701a7da20ec98dd0248"
      }
    },
    {
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12407,
      "assignments": {
        "Always_B0": "a84b49303dfc1fbd4064e05dbdbdc2dd297fde961c4da655b3c3207e320c5ac0",
        "Ungated_A1_v1": "67fd91971df83164ef8405cabee954e88c5bd8f29e64d842248a82b2121fe986",
        "Ungated_A1_v2": "9dea28528c195b8abc96a334798a16d7784a4ec4b9a032b1d3f8017e0192296d",
        "A0_B4_Fair": "3af8202daadd80485f72f82632eb7c2fc4cbac01ff2db314e8756af6fc506a5c",
        "Frozen_Selector": "3af8202daadd80485f72f82632eb7c2fc4cbac01ff2db314e8756af6fc506a5c",
        "B4_v211": "392167754d275d489d0d453e2028f4f294ca7e018e6bb9b40fcd4eb5d3425908",
        "matched_authority_B0": "a84b49303dfc1fbd4064e05dbdbdc2dd297fde961c4da655b3c3207e320c5ac0"
      }
    },
    {
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12408,
      "assignments": {
        "Always_B0": "7f17f1d2c6fea76db1d5e4684c79908acd91010c6dacbb4a00445c8e020926f8",
        "Ungated_A1_v1": "87ac1178beff4ff87db056b1169d274ce357d6b12e9318ee481928556226ef93",
        "Ungated_A1_v2": "23d54e350f36d70809e765b737f078717d2d5f241c2a18c1a7be5dee73aaf76b",
        "A0_B4_Fair": "561ef81f729a108dbca8bf9d4475bc2abb00447045954993d03ad16a0c6df3e4",
        "Frozen_Selector": "561ef81f729a108dbca8bf9d4475bc2abb00447045954993d03ad16a0c6df3e4",
        "B4_v211": "97be297507913166f0de08d47ba51a325bd509b03cc76dad432139fc43351f15",
        "matched_authority_B0": "7f17f1d2c6fea76db1d5e4684c79908acd91010c6dacbb4a00445c8e020926f8"
      }
    },
    {
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12409,
      "assignments": {
        "Always_B0": "2ee987260cc81b5f34845bd8d9e9921118e1b0ebcb610dcbdc0902b555c647dc",
        "Ungated_A1_v1": "2433bec27d13c7a7402d29f0409d545463ef6494dc447357436ff6bda96170c5",
        "Ungated_A1_v2": "51336a1c3c6f34ea83e959f5c0ac6fe15146a1f9edc1ae8de4b078a038e3b9b2",
        "A0_B4_Fair": "d206c1156a17664ce4374e73e1fd1519a16ce759bb31792896ae3a0dc4dc5476",
        "Frozen_Selector": "d206c1156a17664ce4374e73e1fd1519a16ce759bb31792896ae3a0dc4dc5476",
        "B4_v211": "ed5bcd01ff035342021d262a50a47125bfbb98853a9dd1255972e00e0a42364b",
        "matched_authority_B0": "2ee987260cc81b5f34845bd8d9e9921118e1b0ebcb610dcbdc0902b555c647dc"
      }
    },
    {
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12410,
      "assignments": {
        "Always_B0": "002838fa52a3f6385872c5104de70d5e7414b169e97f413dcb221358ad5d00c6",
        "Ungated_A1_v1": "fc447702f17b66e5c7ddfcf6c0eebffe1e54c4885c146e97a7b21200a32b2c1c",
        "Ungated_A1_v2": "9540cf73cf55b60d2fd4b12218e348a11bd271aa7c2d234642475b81126401af",
        "A0_B4_Fair": "7296ad98cadb5db9ba887a7cc57a527b497068dd726982239771c1208c83d568",
        "Frozen_Selector": "7296ad98cadb5db9ba887a7cc57a527b497068dd726982239771c1208c83d568",
        "B4_v211": "ac05b4d3c2791883ed526adb2745a42dee0a06fbb3a60c1f8b38a2402323451d",
        "matched_authority_B0": "002838fa52a3f6385872c5104de70d5e7414b169e97f413dcb221358ad5d00c6"
      }
    },
    {
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12411,
      "assignments": {
        "Always_B0": "39978f639ca63837152c81ae090ced60068cced5cb7df81d98527e32dea302c5",
        "Ungated_A1_v1": "2a66045af0cdaa6377a745b2f8f0dec07233ece832571d9ad95f3180ba6e3314",
        "Ungated_A1_v2": "e4e0aaf5608318eddd8b6eeedcd9704a1a3e1e4613944901dcdf00d2fb1ffaee",
        "A0_B4_Fair": "ceb038f16a5a69b9a582c21c0a1c75207baef0607f47f3565230a4b89e6d1b66",
        "Frozen_Selector": "ceb038f16a5a69b9a582c21c0a1c75207baef0607f47f3565230a4b89e6d1b66",
        "B4_v211": "dc796a8c653a31ea442959968fba55f79cfd4c14ac21bdd6ee01fdf3f745e43a",
        "matched_authority_B0": "39978f639ca63837152c81ae090ced60068cced5cb7df81d98527e32dea302c5"
      }
    },
    {
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12412,
      "assignments": {
        "Always_B0": "da8bf9c27d9a82e9072d17e99c2b97ac9872bd8a22f500b2692519a38905bd6e",
        "Ungated_A1_v1": "d1a020fa9488add4e2b3635a880669074498e42775b69cd8df016ee6c95629db",
        "Ungated_A1_v2": "6af0a60d301abc33ccb23b99e3f6a80378010b48a8cd988f6766235af7432c47",
        "A0_B4_Fair": "4ebc8c0a63ae8a41aab92f92aa18fee4671a98789c82115b47d66bd39f6b9534",
        "Frozen_Selector": "4ebc8c0a63ae8a41aab92f92aa18fee4671a98789c82115b47d66bd39f6b9534",
        "B4_v211": "0be18ec99c2d21fe2832b889e7fdb45ad73003c48eafec2cced3c67c18a516f5",
        "matched_authority_B0": "da8bf9c27d9a82e9072d17e99c2b97ac9872bd8a22f500b2692519a38905bd6e"
      }
    },
    {
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12413,
      "assignments": {
        "Always_B0": "98e65aa442e85bfb7022f1aee61dbd485387d7574d881304e8939cdd0710e8d0",
        "Ungated_A1_v1": "02b20b275f58e66ccd9568dd30dea4623aba7cbb1de2e48c9f7bf75aa5fe85fd",
        "Ungated_A1_v2": "91826864d28f79afcf2f7c9b3f1672bc7f10fd61e34beae4e17738b7a445b268",
        "A0_B4_Fair": "5d0fc3a7eaf1f8fc7b4c737b3b05f759ccdf2cc24dec6a86787be1097ca12db1",
        "Frozen_Selector": "5d0fc3a7eaf1f8fc7b4c737b3b05f759ccdf2cc24dec6a86787be1097ca12db1",
        "B4_v211": "0c19fd06a84f7e11a3222e4544bfc5266c60ad9ac7e27755a28ebf984febf56d",
        "matched_authority_B0": "98e65aa442e85bfb7022f1aee61dbd485387d7574d881304e8939cdd0710e8d0"
      }
    },
    {
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12414,
      "assignments": {
        "Always_B0": "ef67b8b042821847abf1c5b903726942c7d2ef474c01c90d23ba1d304d183d1f",
        "Ungated_A1_v1": "1217715da3a1e49c2a99a3a9a7b7e3b674bcb32e56705d2af884c6855bba574c",
        "Ungated_A1_v2": "b6f3d85f55ce36bf3d184b1e9526c59fecdf87c0047fbf20d10d51b6726a13af",
        "A0_B4_Fair": "bcc730e57a4c1d78a2b913a7dc50f818a530d6e8bcd268d97e53934ac1d9cd95",
        "Frozen_Selector": "bcc730e57a4c1d78a2b913a7dc50f818a530d6e8bcd268d97e53934ac1d9cd95",
        "B4_v211": "73ead801172866b182442cce8433c139b5b6e5c271ffcdb2d0d0949c8e16bb89",
        "matched_authority_B0": "ef67b8b042821847abf1c5b903726942c7d2ef474c01c90d23ba1d304d183d1f"
      }
    },
    {
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12401,
      "assignments": {
        "Always_B0": "dafbc41c7b65f6d662536767cfba8a433364f4eee6a895fa73caaf647a34ff44",
        "Ungated_A1_v1": "9befbe2d6349fc47073a0c80858f2b6fe5e7e4b761703f8d32996f178694015d",
        "Ungated_A1_v2": "2d15822c0085534f9cfdff74738c4631afc9dcb4c3ba2fb6cb1a8ea966c413bc",
        "A0_B4_Fair": "e0701c9b449d5acac00cd55e4b4eef9bbd71603fe906220915d273b5954c3a5a",
        "Frozen_Selector": "e0701c9b449d5acac00cd55e4b4eef9bbd71603fe906220915d273b5954c3a5a",
        "B4_v211": "4e782e85bc583e9f85668bb161ba97a89dc09d8dc9e549a10bc62c9c1c74f8a3",
        "matched_authority_B0": "dafbc41c7b65f6d662536767cfba8a433364f4eee6a895fa73caaf647a34ff44"
      }
    },
    {
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12402,
      "assignments": {
        "Always_B0": "3b5e530b2a5b4906a020db35a907e0607efcf740b31a91eccbbcd3d50b477857",
        "Ungated_A1_v1": "4b56d49ddca7709cc21dfde3b4bbccb92aa0b7e88880e462b9a6851e11ec7965",
        "Ungated_A1_v2": "4fd6bec3955fe02514f4df4d5bb2394d1c4d4d540f0dc085cd65ef7fff4a2d09",
        "A0_B4_Fair": "13ed2ea0cfd479fed95c2140f62976d8e5806582b942ffe080b4597870eab8d4",
        "Frozen_Selector": "13ed2ea0cfd479fed95c2140f62976d8e5806582b942ffe080b4597870eab8d4",
        "B4_v211": "209d11c0d8ca87f38d6e5402c92231ea2badf61a2e3f56cb63fabee6775de992",
        "matched_authority_B0": "3b5e530b2a5b4906a020db35a907e0607efcf740b31a91eccbbcd3d50b477857"
      }
    },
    {
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12403,
      "assignments": {
        "Always_B0": "0356947334c85338351c1391a4783ac5cea1893a6b3530fb9de04a7b25746759",
        "Ungated_A1_v1": "561942f8a57325f05649b246a56bc6844dfc64a0aad28e2300c7cbc1270538f0",
        "Ungated_A1_v2": "f136968a0c87f96dbeb1142b42e8186a0d9c70ad7e8683ccd82d7ce015eb499c",
        "A0_B4_Fair": "42829597af203c0f58f119795677bf5381487bf11f44025b6ca563b99814807d",
        "Frozen_Selector": "42829597af203c0f58f119795677bf5381487bf11f44025b6ca563b99814807d",
        "B4_v211": "315028d2804412a2a4c69215beb898f9d336ba42a37c932d3874e7563563e923",
        "matched_authority_B0": "0356947334c85338351c1391a4783ac5cea1893a6b3530fb9de04a7b25746759"
      }
    },
    {
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12404,
      "assignments": {
        "Always_B0": "4af9ca7ad117fffd2cb13082c0fd61870bb5dfdb383c3e5d592a6ebc5812040a",
        "Ungated_A1_v1": "724a85e6e63ac1fbffc01019d136d1eba8093bf3c3f7f5a4b42e116513e0f8b8",
        "Ungated_A1_v2": "7951e2360971ce761cec8a73630d7819214bc68c62bb14187c145ec0b0eb0007",
        "A0_B4_Fair": "fd00fed6cebb2147b048dadfde40f21b87e59bd2976a06245ab62f189f3bef4e",
        "Frozen_Selector": "fd00fed6cebb2147b048dadfde40f21b87e59bd2976a06245ab62f189f3bef4e",
        "B4_v211": "7bbf4bbfc28fb6f8b8bf7001f42ef9b2dbf7a4409fc8c8e3a91fc62a08775782",
        "matched_authority_B0": "4af9ca7ad117fffd2cb13082c0fd61870bb5dfdb383c3e5d592a6ebc5812040a"
      }
    },
    {
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12405,
      "assignments": {
        "Always_B0": "f523c50db37d4553b6611d2d4a2ede0b2d0f5ef922b344ad6e6ff36961721237",
        "Ungated_A1_v1": "6f27864537c7b51e49e8a3b4365eb3ea9829411a45cca648e241d3c7092d1c33",
        "Ungated_A1_v2": "708e0a0a4606d30df112918caaafa42899014b8c51a8ee4c23ed0dab543dd7d4",
        "A0_B4_Fair": "64e992ff1a2c8b14578e40edf78fb5c26467a4ca8eed770348486dc703eebdf7",
        "Frozen_Selector": "64e992ff1a2c8b14578e40edf78fb5c26467a4ca8eed770348486dc703eebdf7",
        "B4_v211": "d5600ba16fab789c30b536eb2e3d4ddb352aec90ec6ebc45f6c70b45f1b0a68a",
        "matched_authority_B0": "f523c50db37d4553b6611d2d4a2ede0b2d0f5ef922b344ad6e6ff36961721237"
      }
    },
    {
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12406,
      "assignments": {
        "Always_B0": "b61de76817b6db1a4acd28ead506b3249e1f14cac44cd1cd3bab06c73a8a67ab",
        "Ungated_A1_v1": "b3a83a6b285c531141db79b97db8e066268ae4c87d26eb7ecf8a3d53fae2c645",
        "Ungated_A1_v2": "f14689d42aef6151f6826435360d1b9e942a23b999ce308eb69625ba052d74b2",
        "A0_B4_Fair": "6effea6f583060401342b7300ce110c7f0306b5441f2e3de17315fdaabf6b621",
        "Frozen_Selector": "6effea6f583060401342b7300ce110c7f0306b5441f2e3de17315fdaabf6b621",
        "B4_v211": "5be05c929acb803e6a7c05d92e43c7a58434ce0b2fb7cf6276e5c5ffdcf87efb",
        "matched_authority_B0": "b61de76817b6db1a4acd28ead506b3249e1f14cac44cd1cd3bab06c73a8a67ab"
      }
    },
    {
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12407,
      "assignments": {
        "Always_B0": "4a0be438504ebbdad90864d0c94b323b448b20aff1d035c0bb2af392def5689d",
        "Ungated_A1_v1": "c6c7f9508cfe5f600f0234172bd372ad28f7bcd630a492e6c2fb9cce783be448",
        "Ungated_A1_v2": "f63d42bf5b25c5978f9c0886fa571927c59e754404cc1e0d5ca146784f536dde",
        "A0_B4_Fair": "e457d87dc1244905ca0e42e4b8025f9e2fc1fbd305c13cc52a999545ede073d7",
        "Frozen_Selector": "e457d87dc1244905ca0e42e4b8025f9e2fc1fbd305c13cc52a999545ede073d7",
        "B4_v211": "556bb3e5ba8d9669f6c25101572faa0ef158a853f1e68949dc8a323de6c990cc",
        "matched_authority_B0": "4a0be438504ebbdad90864d0c94b323b448b20aff1d035c0bb2af392def5689d"
      }
    },
    {
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12408,
      "assignments": {
        "Always_B0": "f99242ab5a1c9ec561078cccf3f3218695e7c08c8dc7aed5dfb970d57e2fa6c6",
        "Ungated_A1_v1": "ddc712cdc523280b09da13d4c043f9162988ed42f5a00655bf426db1f0f7f237",
        "Ungated_A1_v2": "e9ff23911d49215bbb571b55ed37a4c12a6cd1b3d374df461c130b343baa654a",
        "A0_B4_Fair": "6fb4bad4d61a70e11573c92291ab8d99b536510f1a05926df7c2ad328eadd480",
        "Frozen_Selector": "6fb4bad4d61a70e11573c92291ab8d99b536510f1a05926df7c2ad328eadd480",
        "B4_v211": "913120047029785190e01ac13ce462e2d20cd66b31a48725e96d814f294ed3a9",
        "matched_authority_B0": "f99242ab5a1c9ec561078cccf3f3218695e7c08c8dc7aed5dfb970d57e2fa6c6"
      }
    },
    {
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12409,
      "assignments": {
        "Always_B0": "1829b311f4a56027be9fc95c032392b6f10132430770974cfee2c76d59eafcd4",
        "Ungated_A1_v1": "eaacdb09c6a4ae2e056bfe21bd8c5167c794ca1f261cb4f9e76284056a4b9aea",
        "Ungated_A1_v2": "d0b070495566103ff9405612183f961ffe5fbcd30bd7addc2f453afb410e9f29",
        "A0_B4_Fair": "082d376732a2f37b42e8f94bfca8ee7df35bcb9970e81a657d2498b93a9dd067",
        "Frozen_Selector": "082d376732a2f37b42e8f94bfca8ee7df35bcb9970e81a657d2498b93a9dd067",
        "B4_v211": "351e63dbddfd2f2f2fc2112228f6eba106a9056b476c544db90e993769679559",
        "matched_authority_B0": "1829b311f4a56027be9fc95c032392b6f10132430770974cfee2c76d59eafcd4"
      }
    },
    {
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12410,
      "assignments": {
        "Always_B0": "4da4033f94f5209dce84edc6448e52f519828f6417b1a7f509b6e7691a546d38",
        "Ungated_A1_v1": "63986503c95adc101e3be8a05ceecc96b3a0ef0d4cd758815ceca78f1a409b1b",
        "Ungated_A1_v2": "24a3fb188f80af77b6c3921ec3eea305e4ec63fac330450da1dba2818dda6196",
        "A0_B4_Fair": "d7e5f39f4088944fe8fb258ad6edef298fd4395b06c7979be873722babb5c5fe",
        "Frozen_Selector": "d7e5f39f4088944fe8fb258ad6edef298fd4395b06c7979be873722babb5c5fe",
        "B4_v211": "f4945f3901f28f89d9c36d72029e70fdbeb276494f17fe1fec901d8acbf5aa72",
        "matched_authority_B0": "4da4033f94f5209dce84edc6448e52f519828f6417b1a7f509b6e7691a546d38"
      }
    },
    {
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12411,
      "assignments": {
        "Always_B0": "59732d5f529272376b1511ec3e42a170a9c66a576c06e72420d50dc77127a390",
        "Ungated_A1_v1": "41dcde14bb21deb4b98bd93b2737669f59019f590c7f34a03e10b4d2913d8c9f",
        "Ungated_A1_v2": "9c39d07a58db564912c48079113dc4c38bbd21fbd9f7dbeb1d1fe611edf0892d",
        "A0_B4_Fair": "2308a95d33d2ff059393a91b1352cd5d4c19b90a8877086b2f0d19d87cc3cf2d",
        "Frozen_Selector": "2308a95d33d2ff059393a91b1352cd5d4c19b90a8877086b2f0d19d87cc3cf2d",
        "B4_v211": "7f17899b1f64c9f651d8a9c04c0fa6d5a4890a761fb8680afb86aee51aef03df",
        "matched_authority_B0": "59732d5f529272376b1511ec3e42a170a9c66a576c06e72420d50dc77127a390"
      }
    },
    {
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12412,
      "assignments": {
        "Always_B0": "06c0d00ac707aef92eb86143992830d75a0f58b0485febe39d7a31a21216f922",
        "Ungated_A1_v1": "02544b31d8b4f00748cc9ea6e3a2e449abe4fd37e5cd1664e41a16a8b72bd9cc",
        "Ungated_A1_v2": "5dafd95a818f0a1f74c926a5a0c5dd9e5c25f81e408b1e937aff7a830ef00d00",
        "A0_B4_Fair": "a969300edc4c3e85744af8dc31d5ec6864908e8d88f4fba9d15b145a729675fe",
        "Frozen_Selector": "a969300edc4c3e85744af8dc31d5ec6864908e8d88f4fba9d15b145a729675fe",
        "B4_v211": "0c75c7a27d65cbfecca5ab3c85a5bd56f76f9a711539fcddb15052271853b2e5",
        "matched_authority_B0": "06c0d00ac707aef92eb86143992830d75a0f58b0485febe39d7a31a21216f922"
      }
    },
    {
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12413,
      "assignments": {
        "Always_B0": "4fc7b37ee9a34056be3a03a04c1a4ec543da85c89f5482c8ea871b3262a44b42",
        "Ungated_A1_v1": "6964d274131efa59dbcec7d96dc90105a18d9836833b1ee9a46ed03159d8c2f6",
        "Ungated_A1_v2": "23425cae9f73102921ee50b4631d6b74538d9dc2070c9ff67a856b919e0c1693",
        "A0_B4_Fair": "70f2df367d57d2862ca453f16b472b7ed8918a562c7cb491da451be337c98930",
        "Frozen_Selector": "70f2df367d57d2862ca453f16b472b7ed8918a562c7cb491da451be337c98930",
        "B4_v211": "6fccbd2956a3ba7d36869715270715ac6751a4f3cdd76ff0ae43d365f3e5ac02",
        "matched_authority_B0": "4fc7b37ee9a34056be3a03a04c1a4ec543da85c89f5482c8ea871b3262a44b42"
      }
    },
    {
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12414,
      "assignments": {
        "Always_B0": "3a2505a77b99e5593af19a82d2909b0537e4e794b1566a20dfd4ced26b98a0bb",
        "Ungated_A1_v1": "46d969c4dab906b3f65556d1ceafc698813b5215b3acafb1c969d936afecbcd3",
        "Ungated_A1_v2": "3beed5c72ae2645fd3af19eaaa295bad639b30a158e4011ecf2f342b2c73429d",
        "A0_B4_Fair": "40b04f9345a72bd355231b0aec6027b2adf0306937bdf7127fa70e55559738d7",
        "Frozen_Selector": "40b04f9345a72bd355231b0aec6027b2adf0306937bdf7127fa70e55559738d7",
        "B4_v211": "08e5746fbc1ce462d9d6d0ed4825fa5032235fae59c78eb481af77fa8e542b8c",
        "matched_authority_B0": "3a2505a77b99e5593af19a82d2909b0537e4e794b1566a20dfd4ced26b98a0bb"
      }
    },
    {
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12401,
      "assignments": {
        "Always_B0": "fe9416a8887e940a155ae74cd1dae95ff51e9576ce4a4ff60c65b239fb04c5d2",
        "Ungated_A1_v1": "aacc7986b9d8019f414665fedbd01c0f36c5ad7e2d7dc837e43272ab0edd7d50",
        "Ungated_A1_v2": "7b5147833558e9a3907f037d2bdc375a44e8404e5a0fda822172bf953b5db9c1",
        "A0_B4_Fair": "f01a143a69346b5513fe587dafaabc08b19280582ddd0379e8146cd61c0b7c1b",
        "Frozen_Selector": "f01a143a69346b5513fe587dafaabc08b19280582ddd0379e8146cd61c0b7c1b",
        "B4_v211": "dc507c4e51ca0463aa93b4288ae04e35bab656d093a917f452d8da2f0ee4f15b",
        "matched_authority_B0": "fe9416a8887e940a155ae74cd1dae95ff51e9576ce4a4ff60c65b239fb04c5d2"
      }
    },
    {
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12402,
      "assignments": {
        "Always_B0": "d710f0db85515692b4dd7e41cb4d93a53425e0e5d1927a3b26039feda2b5924c",
        "Ungated_A1_v1": "a2fb0c07adf07859da0fc9b8bd356329093ed025ed98b5f42bba91c916a8124f",
        "Ungated_A1_v2": "ab220848f7ee78a7470b460d90da12967472e2d956795512759aaeb0ad60164f",
        "A0_B4_Fair": "f2bc005131331c8e15aba6c50e8c4ac2487f04337957a422eda5cb8482806f2c",
        "Frozen_Selector": "f2bc005131331c8e15aba6c50e8c4ac2487f04337957a422eda5cb8482806f2c",
        "B4_v211": "bc4eeba103c6034894cce15f57739bfa4021912be4156471faf847c7f898576d",
        "matched_authority_B0": "d710f0db85515692b4dd7e41cb4d93a53425e0e5d1927a3b26039feda2b5924c"
      }
    },
    {
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12403,
      "assignments": {
        "Always_B0": "ccbb1a2b8a6ccaaeefd71780dc4c566f5001d75cc750c684151f1aaf8850019f",
        "Ungated_A1_v1": "3e98dfaeb43891324b4fec0f5124e1b2cc962910d898fbae82f2497e1a7206e9",
        "Ungated_A1_v2": "67b10cb13d461bcc0a1589f5ca99a22bda66b2055664899166a2f51ae2b3a87d",
        "A0_B4_Fair": "8bdebdc6b7c9bcaa439962b3d376f18d8d97cd87169f402f32358cb58ab54761",
        "Frozen_Selector": "8bdebdc6b7c9bcaa439962b3d376f18d8d97cd87169f402f32358cb58ab54761",
        "B4_v211": "277b7f6d3ebc35403afe8280017f842db422911fcc22a254ab386fb486bca736",
        "matched_authority_B0": "ccbb1a2b8a6ccaaeefd71780dc4c566f5001d75cc750c684151f1aaf8850019f"
      }
    },
    {
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12404,
      "assignments": {
        "Always_B0": "233af2421e20ae9b36dca72bddeddff29f0b584c70d3529b1b749ac7010619b3",
        "Ungated_A1_v1": "18eab0f037583d5e61a529a38bbcee8180744759d0961aeb183f9e67f4bfca5e",
        "Ungated_A1_v2": "e9c2e08725104876cc6279db5fcb223547af92d82a22c84fc921a704721b4b80",
        "A0_B4_Fair": "3d0c3c971a63b617577ee41a76744fd1a01d012161ac67572d4052e74176b1e3",
        "Frozen_Selector": "3d0c3c971a63b617577ee41a76744fd1a01d012161ac67572d4052e74176b1e3",
        "B4_v211": "7270763946aac805779c96ce42af2901859d89f5fe40b6ad49cf178766cc84d2",
        "matched_authority_B0": "233af2421e20ae9b36dca72bddeddff29f0b584c70d3529b1b749ac7010619b3"
      }
    },
    {
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12405,
      "assignments": {
        "Always_B0": "8233639899006e31f8defecd09113e5695f5f641438cbd9dc63ac9ec2ec67fbb",
        "Ungated_A1_v1": "8a59950691282e0aeaf67dbec7fb8124423647f2385f65c9ff293b46bee141a3",
        "Ungated_A1_v2": "e3e9a9712c899b44e7e44757dc080ffa2839380e6a5f16553538be9c73fb7abf",
        "A0_B4_Fair": "4357608edb2ee3aed2fbef6494b439a5b252dd8d6e2b82191e5f50fc6dbd631f",
        "Frozen_Selector": "4357608edb2ee3aed2fbef6494b439a5b252dd8d6e2b82191e5f50fc6dbd631f",
        "B4_v211": "0c041fd4f3f31a0049c2d61598396ccce5110c212012cedc874be9c928b28ddf",
        "matched_authority_B0": "8233639899006e31f8defecd09113e5695f5f641438cbd9dc63ac9ec2ec67fbb"
      }
    },
    {
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12406,
      "assignments": {
        "Always_B0": "93d9563bbc9d0a83d04014edac77d2e51db858b4a2def0dfaec8e37e1b41f233",
        "Ungated_A1_v1": "b286fe6dea79ef9f9465a3328222f2f7b37842d146673ee4c08a92e712709290",
        "Ungated_A1_v2": "8af739c5d82fb949047cf8167bc7a9d1dae6c7f3d686f992421b9a5fdcf683cd",
        "A0_B4_Fair": "790be768987f0f1cc16045593bea195c08dba528de078a448c7a498d5eb06363",
        "Frozen_Selector": "790be768987f0f1cc16045593bea195c08dba528de078a448c7a498d5eb06363",
        "B4_v211": "03641a69e0c0030caeed8d0fb3f6d44881d72f1814bd0cb064e33b42a6d73639",
        "matched_authority_B0": "93d9563bbc9d0a83d04014edac77d2e51db858b4a2def0dfaec8e37e1b41f233"
      }
    },
    {
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12407,
      "assignments": {
        "Always_B0": "d311bfc5443241c9ba02c1ed091dbd91e1eff0b7998df83c3a8818a7835e3157",
        "Ungated_A1_v1": "4c95c23b1abf3d0b6da9a457d03f1daf084af1cf500d161bf10b3bc73bd49378",
        "Ungated_A1_v2": "e25c6c3c243bcaf20057c0ed6e8850ded45f8732a2b6f6ee16c7ac47e226d7b7",
        "A0_B4_Fair": "c2713d3ce542b3a85b8b208f8a9b6853b36a9ed8213618c29ff4c5c427b3c694",
        "Frozen_Selector": "c2713d3ce542b3a85b8b208f8a9b6853b36a9ed8213618c29ff4c5c427b3c694",
        "B4_v211": "2fa7dd5a42960ed30e11e91175f5cac2fd4c6ab5743b2795626f9102f65091da",
        "matched_authority_B0": "d311bfc5443241c9ba02c1ed091dbd91e1eff0b7998df83c3a8818a7835e3157"
      }
    },
    {
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12408,
      "assignments": {
        "Always_B0": "4dfc4927c650901eba5f970ede4123a2cf100e1bcae23c5414f70adb6da08491",
        "Ungated_A1_v1": "38a8780ec7efd2a99e29b4a69fef91713b8036072047751950aa9c2984b02fe7",
        "Ungated_A1_v2": "2b4b045410396138f9c48fbf09a0f306ed5ae944806e09af826240b27d2f43ab",
        "A0_B4_Fair": "2ebc86d07673cb492578a5b921b8cec2c35b02ffe7667dc6d5c76e81e5bbeaed",
        "Frozen_Selector": "2ebc86d07673cb492578a5b921b8cec2c35b02ffe7667dc6d5c76e81e5bbeaed",
        "B4_v211": "916c63a88b7a8978f1a30994176f8b84c1618c345ba847c59bc74a7136f48931",
        "matched_authority_B0": "4dfc4927c650901eba5f970ede4123a2cf100e1bcae23c5414f70adb6da08491"
      }
    },
    {
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12409,
      "assignments": {
        "Always_B0": "07a71800bc610ac104b2d66a04baaf24ec586c5ce8d9dff8c45990d89ca82834",
        "Ungated_A1_v1": "6c90d508e1c7dfac8c311ce2a2b7508afa9eca3a82237fe4866d62c346e4b3b1",
        "Ungated_A1_v2": "1a99bb92a890f7598e3084fe485f92ed8d6a9b63f264caafefa2d80b8b159a5f",
        "A0_B4_Fair": "3280bc8aea269f0ec890e4e0f1ae5b03c83b87e21ae3864e6cb5d69a265fe7b9",
        "Frozen_Selector": "3280bc8aea269f0ec890e4e0f1ae5b03c83b87e21ae3864e6cb5d69a265fe7b9",
        "B4_v211": "645c9ba8ef53a0a3835495b6aa993c091b0b78875d10d8d45be2707a6e378e1d",
        "matched_authority_B0": "07a71800bc610ac104b2d66a04baaf24ec586c5ce8d9dff8c45990d89ca82834"
      }
    },
    {
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12410,
      "assignments": {
        "Always_B0": "dc832e361b60a422b5b1108652cad4b6f2951a9e16db7fa54d12736d4e369800",
        "Ungated_A1_v1": "578c85721f7fc9ded8d05b29871a988deb03a5fff873218692e66b4ae9f1505f",
        "Ungated_A1_v2": "ab825289923a0383df003f43f4f6b1631ff3c8475f626c70fd6ae490554d22e6",
        "A0_B4_Fair": "749336eb3a86e3b837a50f441dfc28008b58e4390433b785794cfbe49348a121",
        "Frozen_Selector": "749336eb3a86e3b837a50f441dfc28008b58e4390433b785794cfbe49348a121",
        "B4_v211": "a1d323426a8a9fa41dd2e4ab6276b3acb8c1b5bc4f25d01c1e28e13be9c60510",
        "matched_authority_B0": "dc832e361b60a422b5b1108652cad4b6f2951a9e16db7fa54d12736d4e369800"
      }
    },
    {
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12411,
      "assignments": {
        "Always_B0": "784ce1cf2eced95a4eac5561b10601b47114470f831dadb25f4ae5a48bf8973f",
        "Ungated_A1_v1": "982f8d7bea2f177bef223c30a2ad2d816e97d3e03ab54ca2b9bdc5039a863ae5",
        "Ungated_A1_v2": "e663acc8d442f5041e83945f645d0c5149884351b8cde21b9a48875dd71b5293",
        "A0_B4_Fair": "1863941ab369c89c97f0d41e1397b079220b09c0107157ef6581ad48a3393ccb",
        "Frozen_Selector": "1863941ab369c89c97f0d41e1397b079220b09c0107157ef6581ad48a3393ccb",
        "B4_v211": "9ba16df4263af1cd2807d31c450c14692a4e68bda851246a905cf409da6cdab4",
        "matched_authority_B0": "784ce1cf2eced95a4eac5561b10601b47114470f831dadb25f4ae5a48bf8973f"
      }
    },
    {
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12412,
      "assignments": {
        "Always_B0": "d7f54b99b5a1540f396c1b2abb6eb97eb9f4a897a90585118b125867092d53b2",
        "Ungated_A1_v1": "6dc342f7d8f54f9f23f79d0a77a6622534fc41ff6a9cddf633a62414b0b257e1",
        "Ungated_A1_v2": "93affe7783356e4290d8f349d6c6c3ee6cc816159dc719721807601be3867cee",
        "A0_B4_Fair": "69f42d2c3ba916f9b20e9b951474f661eff95488db7c96c1d071b4683d355e4a",
        "Frozen_Selector": "69f42d2c3ba916f9b20e9b951474f661eff95488db7c96c1d071b4683d355e4a",
        "B4_v211": "41b4b09c1883ff9e8da9401c816818e928ee0aa20399d6eaa6bd6e75992c8840",
        "matched_authority_B0": "d7f54b99b5a1540f396c1b2abb6eb97eb9f4a897a90585118b125867092d53b2"
      }
    },
    {
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12413,
      "assignments": {
        "Always_B0": "92ea365b040696215a11348dcd9148f97b5c22a99956583f80a8272bef05aec8",
        "Ungated_A1_v1": "ebcf38dc4feb35284736dae99bbb9621dcc73c6513082bdf701075500fdb13f9",
        "Ungated_A1_v2": "426e4b2b53bdea1f0897a0daf22ebe865d6f8df20ddf180e7e32c22d5e5d4c4d",
        "A0_B4_Fair": "4a1599e375fec00c4f0a6490ea48ed0f3cf6c182caa22cffad5198c83a3e066d",
        "Frozen_Selector": "4a1599e375fec00c4f0a6490ea48ed0f3cf6c182caa22cffad5198c83a3e066d",
        "B4_v211": "e04f3b4054b638d5d109e6a8e3c2bb4e573c493746842786fd209b83eeb66f72",
        "matched_authority_B0": "92ea365b040696215a11348dcd9148f97b5c22a99956583f80a8272bef05aec8"
      }
    },
    {
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12414,
      "assignments": {
        "Always_B0": "a37913907a51722f1cede4ff71c4020ba67f9a697e7869aa15eb3178cc1b6d42",
        "Ungated_A1_v1": "146fb980e5dc7d3dcb498207115edf9c0b937df4ab26d5d70d7e96d126fc47d4",
        "Ungated_A1_v2": "ad8fdcac72b0e760fb2456a4a80ac0a513633e1843f224121864cbcbe280ff3b",
        "A0_B4_Fair": "0aa28854185541ab06c53689e4bd7ebb9ba5f058150119c477fa8db1ccc03c69",
        "Frozen_Selector": "0aa28854185541ab06c53689e4bd7ebb9ba5f058150119c477fa8db1ccc03c69",
        "B4_v211": "6dd25cb52ee25b607af635b252353c6c0af90a79c2b799f012f5f692bc1f1d93",
        "matched_authority_B0": "a37913907a51722f1cede4ff71c4020ba67f9a697e7869aa15eb3178cc1b6d42"
      }
    },
    {
      "scenario_id": "Workshop-E",
      "horizon_s": 3600,
      "shock": "rush_order_insertion",
      "seed": 12401,
      "assignments": {
        "Always_B0": "46559228acf8360a4fae908394d50abf17f694b8ea9c016860b01c7681857cb6",
        "Frozen_Selector": "f1560a21fb95881612409f2b7aac9c0b4595518f0185212e68c5c9c48f7aec02"
      }
    },
    {
      "scenario_id": "Workshop-E",
      "horizon_s": 3600,
      "shock": "rush_order_insertion",
      "seed": 12402,
      "assignments": {
        "Always_B0": "fb41d5ca2a803a8f76be8a3c015cc7c88bbcb21df1f2164c1cee3ca112b2d9a9",
        "Frozen_Selector": "15a9cdeb334da7fb70c455fbb3b3f43d90c23b27b4f4e7ed1b66b334ed8f86d4"
      }
    },
    {
      "scenario_id": "Workshop-E",
      "horizon_s": 3600,
      "shock": "corridor_blockage_vehicle_delay",
      "seed": 12401,
      "assignments": {
        "Always_B0": "d34d066ceaf667aac5e45077287a23528d900e5c30e818e3a6580fad992e3deb",
        "Frozen_Selector": "e022215501b14b813bc7dd3a84b23ecf2eb260c90fbf89fe61b730d7efefdddd"
      }
    },
    {
      "scenario_id": "Workshop-E",
      "horizon_s": 3600,
      "shock": "corridor_blockage_vehicle_delay",
      "seed": 12402,
      "assignments": {
        "Always_B0": "790983330e56bff3c9b14e77dfcae909d096dc1c26a8d4d443f0bebca5662bc5",
        "Frozen_Selector": "bc69aa350554ed200ddb11e54aabdb00c8b148cc0d8d18d5c4974743cefce051"
      }
    },
    {
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12401,
      "assignments": {
        "Always_B0": "366cbff55e0f36fab5f3537461b3ca3ffa8f16f6bcbf4beb443ab3a1f80a0468",
        "Ungated_A1_v1": "068c29409c8629d9e6e5dca897c08e92999133ff8d2394d6600ab22f6d5251a6",
        "Ungated_A1_v2": "5931b41542b01cc1954fd48aac6598a8329fc9042e60514ee278c5ed67a881b1",
        "A0_B4_Fair": "531f4d1560f4dee1cf3e2e1bdb49854bf7bfc95ca939958eba1daad95230ffaf",
        "Frozen_Selector": "531f4d1560f4dee1cf3e2e1bdb49854bf7bfc95ca939958eba1daad95230ffaf",
        "B4_v211": "e1051f85f03b2c1503422bfa6db7c3399030da05f734e0cc09472cd880450dc6",
        "matched_authority_B0": "366cbff55e0f36fab5f3537461b3ca3ffa8f16f6bcbf4beb443ab3a1f80a0468"
      }
    },
    {
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12402,
      "assignments": {
        "Always_B0": "d79f29dae7c79d20c95874b182dccf4b112ea53fd072c489a41f26d80441d7df",
        "Ungated_A1_v1": "c7f76defb0bdc850831508042be6341daa0b4d33ca3cb5bfe64697f88c068266",
        "Ungated_A1_v2": "739c6742885aada7f3b795ec2f9eabb4f75b155bdeb4a232d222fe12f96ac993",
        "A0_B4_Fair": "95d7895149dccda96dce39cab3ec1e219a6d75eb395d4527f11992e452a5df52",
        "Frozen_Selector": "95d7895149dccda96dce39cab3ec1e219a6d75eb395d4527f11992e452a5df52",
        "B4_v211": "e3336af0aae352cb5d705578f30400076ebd6d080ab06682349a5ee3d2b3f837",
        "matched_authority_B0": "d79f29dae7c79d20c95874b182dccf4b112ea53fd072c489a41f26d80441d7df"
      }
    },
    {
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12403,
      "assignments": {
        "Always_B0": "2546accc2a1c03ddfeeb47123355f41a3a9bf798271763853da4bca974aca096",
        "Ungated_A1_v1": "2d423497c52d7f80ad01d9526ea3d0ceda7e350e9f2b62b89685487c3c0f4989",
        "Ungated_A1_v2": "0513b4730041cd3c2a857b77c2db6a1237f66977563b07e5d5e96cf4dd16d416",
        "A0_B4_Fair": "1fb7c646a31d685121d9db568c5cef477588a94fc136ccbffd1897579869b966",
        "Frozen_Selector": "1fb7c646a31d685121d9db568c5cef477588a94fc136ccbffd1897579869b966",
        "B4_v211": "8e30b408e1509e338779c32fa6f669b61380e061ddfdb12730989b4571af0a47",
        "matched_authority_B0": "2546accc2a1c03ddfeeb47123355f41a3a9bf798271763853da4bca974aca096"
      }
    },
    {
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12404,
      "assignments": {
        "Always_B0": "defa05bdbea4a75f3fe8d11bae7c16b6a16866d314480e70f94ef2c2175adfb5",
        "Ungated_A1_v1": "f5ad61910b1e884e892aaec33bcabb8150eceef08a5b4b26948364b4fdee2c0d",
        "Ungated_A1_v2": "d165a0d92bb89bc264ccd8ab26f2f9d554886698a304c8bfad871ab39006fd6e",
        "A0_B4_Fair": "c86a0c158b9c3ce9c09510552fa5cf17ab2ac2ab38eb17cd32cafafa93f730bd",
        "Frozen_Selector": "c86a0c158b9c3ce9c09510552fa5cf17ab2ac2ab38eb17cd32cafafa93f730bd",
        "B4_v211": "fa44b76b8ff2228beae84e94294862d39eca6cfc91cbf206b0e451d7ba15ecdd",
        "matched_authority_B0": "defa05bdbea4a75f3fe8d11bae7c16b6a16866d314480e70f94ef2c2175adfb5"
      }
    },
    {
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12405,
      "assignments": {
        "Always_B0": "12e8c2a2464b061cfb526bee7fb98e025b38d8875e4825359fa0c898544510e2",
        "Ungated_A1_v1": "70d8e5beccd8ee82c3a9e7fa94172c5d4f02c3f5c0b734eda5023e7782e0d928",
        "Ungated_A1_v2": "172dbcc780e6cc861e9f5354731e90a19eab49690600e305f08c6dd0760d5c86",
        "A0_B4_Fair": "a39fac9ee39d913dbf62eafb21deedac74cd15f8e9709c4bbdadbd4632afb77c",
        "Frozen_Selector": "a39fac9ee39d913dbf62eafb21deedac74cd15f8e9709c4bbdadbd4632afb77c",
        "B4_v211": "9a4172cec7fbbff57df3129eeec1041cdb2d72f084d3e5f25da340d8af4cf480",
        "matched_authority_B0": "12e8c2a2464b061cfb526bee7fb98e025b38d8875e4825359fa0c898544510e2"
      }
    },
    {
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12406,
      "assignments": {
        "Always_B0": "9f7f4081ff270c85ab77b68b55c96c87f5028cf39bae5abec770d7bf35264435",
        "Ungated_A1_v1": "8ef2bbf1ffd444b888834733ce2448eeb99b24d5cfaa08aca8dfbf6edd57303e",
        "Ungated_A1_v2": "2a7652074900376825322bbf8fe0ae505160039c934e197a730dd4d242dcacdf",
        "A0_B4_Fair": "7791e65ad745aac8a03be92530e4356926ba0755ac58aa87c4af3736774f232c",
        "Frozen_Selector": "7791e65ad745aac8a03be92530e4356926ba0755ac58aa87c4af3736774f232c",
        "B4_v211": "f6fb8aa5cd6bce5a6dfefbf7f0118e1fb651d9fd2b24c31df1f7b8449d42e346",
        "matched_authority_B0": "9f7f4081ff270c85ab77b68b55c96c87f5028cf39bae5abec770d7bf35264435"
      }
    },
    {
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12407,
      "assignments": {
        "Always_B0": "9e06fefd6596d4c2a7824672c27bc47b023654415e0a292f64f3728e0fd107a0",
        "Ungated_A1_v1": "e5cfbbcefb8261aa2507d85212a070e73e7fb82c9dd7331d85e5c0236d5b5379",
        "Ungated_A1_v2": "022fe9d16acae67df99451046f031c6ff144c8cbb9ee0e58625689a2295c960b",
        "A0_B4_Fair": "1f242eaf07dfaf123264fa3dcdb40c5ecc291a28484d061742e130a691568e2a",
        "Frozen_Selector": "1f242eaf07dfaf123264fa3dcdb40c5ecc291a28484d061742e130a691568e2a",
        "B4_v211": "a7f8cd2c0b3bf001cd344d10412faa6d63e57405b6692bec381610e4e3d52291",
        "matched_authority_B0": "9e06fefd6596d4c2a7824672c27bc47b023654415e0a292f64f3728e0fd107a0"
      }
    },
    {
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12408,
      "assignments": {
        "Always_B0": "14b4935a5e1c89ee2fe4c2021b85fe5219de38789a58c7a530abe292c75c0f5c",
        "Ungated_A1_v1": "6f818bda902eb54815af31e192afe5a4c76321fb5e5741829f064a2d67afbc5f",
        "Ungated_A1_v2": "a9f9564b004c515dacd0ba1a51fa6fad4f92729dc92be52cd58b79134276b24f",
        "A0_B4_Fair": "13d3bcbb6fe6f74367ba39a1c53d6cde4f5157409d11e76d2a82c315ae70f7ec",
        "Frozen_Selector": "13d3bcbb6fe6f74367ba39a1c53d6cde4f5157409d11e76d2a82c315ae70f7ec",
        "B4_v211": "221dc7c498efcd059ca7dc562f5fcb44d81ad604e786a5f8ef94034e1d0ab816",
        "matched_authority_B0": "14b4935a5e1c89ee2fe4c2021b85fe5219de38789a58c7a530abe292c75c0f5c"
      }
    },
    {
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12409,
      "assignments": {
        "Always_B0": "58675269e2daf8b0a98368bbe84e86c45419a0e4da505d713a06495e5381b9a9",
        "Ungated_A1_v1": "e3467b561d6b3908a6ba32a66b8efd2b53be69773172cf4be7e19b9e67921359",
        "Ungated_A1_v2": "325a92b976f42b9392e07a5c82a890c17124607f0ba2ce80221e30b9cbc9b3ca",
        "A0_B4_Fair": "5a3f678371b1094954d45d7a3036dce816ccf7956cbbef277bbf0711335f2e25",
        "Frozen_Selector": "5a3f678371b1094954d45d7a3036dce816ccf7956cbbef277bbf0711335f2e25",
        "B4_v211": "f0427f48af8edc44b0064d19881e347e6cda4d7389554e010e31d2de2a22adbd",
        "matched_authority_B0": "58675269e2daf8b0a98368bbe84e86c45419a0e4da505d713a06495e5381b9a9"
      }
    },
    {
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12410,
      "assignments": {
        "Always_B0": "6707597442352fab27d4f73ebf06e85510164969b8d83848fee11c08210e9c17",
        "Ungated_A1_v1": "18867d263817115812a3540f07364ee87b839c37d8db29baf395ffdfb2a123e4",
        "Ungated_A1_v2": "676edcc30078be202a527115f982e2425a18ba2dbd8d91133787164be5024eaa",
        "A0_B4_Fair": "ee794b0358b4ed826479ee19d89ff813903230ff9058aa960afe872d5884230b",
        "Frozen_Selector": "ee794b0358b4ed826479ee19d89ff813903230ff9058aa960afe872d5884230b",
        "B4_v211": "b568378f54996f36cacd631ca3bd8ebd353f3a7ad004eedcc1037132d57fda63",
        "matched_authority_B0": "6707597442352fab27d4f73ebf06e85510164969b8d83848fee11c08210e9c17"
      }
    },
    {
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12411,
      "assignments": {
        "Always_B0": "4f973f17f622971401ffd1fd38a24ff72d626968138349ddfc1d53fc719c245b",
        "Ungated_A1_v1": "fabec39005bd9d154a27edb22921cb5b97714bf810c4ca524982a88252839374",
        "Ungated_A1_v2": "71467c9c1e5865d6f8c51430261e64f05228705a764adbda4f206f86c3cb6879",
        "A0_B4_Fair": "81ca3c2c789300f2db31336b0943ed1faa906a313cf22b28de6339b12461a719",
        "Frozen_Selector": "81ca3c2c789300f2db31336b0943ed1faa906a313cf22b28de6339b12461a719",
        "B4_v211": "352f5cb535a726705a8acc4583197640494fbdeddde276887ac9a41be3f1a2c0",
        "matched_authority_B0": "4f973f17f622971401ffd1fd38a24ff72d626968138349ddfc1d53fc719c245b"
      }
    },
    {
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12412,
      "assignments": {
        "Always_B0": "1b1b78bcf22b7be0c904ef1c43d89e979f5d5ad261f9f7dcd0bf879ab921982e",
        "Ungated_A1_v1": "a927a7d5fd3bff7b0f4fdf8ab59a6278c30a5bc9523807cb06a003ba678f0fb5",
        "Ungated_A1_v2": "be957bb5c673532e188d70b855df91a5e01cbf6bea8f2f1a2012745b38351f75",
        "A0_B4_Fair": "7c88ca5534627bf89f0c0b5d5598c59c9cad85f4b006bdef26af8fdd7d9dae98",
        "Frozen_Selector": "7c88ca5534627bf89f0c0b5d5598c59c9cad85f4b006bdef26af8fdd7d9dae98",
        "B4_v211": "89d371e61475d1261aacf79ed5309a230982e3d124d5feb7b70c82944166cf5b",
        "matched_authority_B0": "1b1b78bcf22b7be0c904ef1c43d89e979f5d5ad261f9f7dcd0bf879ab921982e"
      }
    },
    {
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12413,
      "assignments": {
        "Always_B0": "d549af1e7b70ea15325355f5d2ac279564a2b3dd737d2048b1d283ea757b3584",
        "Ungated_A1_v1": "6be6b927984f0975e38b8027109af04996173c76ea1f2e58d60fb35b50988d33",
        "Ungated_A1_v2": "836716f331a4fdbfe6b805abe6766d96be63e3da0bccb1b36b8cbe2da1003143",
        "A0_B4_Fair": "4311312c1b0cbfce39ce5e8f76ccd4992f0d1e6490ca4244652d934e0aabb065",
        "Frozen_Selector": "4311312c1b0cbfce39ce5e8f76ccd4992f0d1e6490ca4244652d934e0aabb065",
        "B4_v211": "0cb592e1ef1d5285afa06e9880ccdcce345d0f13f3fec0ec3a0b1f34c3ae6853",
        "matched_authority_B0": "d549af1e7b70ea15325355f5d2ac279564a2b3dd737d2048b1d283ea757b3584"
      }
    },
    {
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12414,
      "assignments": {
        "Always_B0": "4d798157729bfdbad58c5073a5c6130e59cc4aea02c57e990c024e071945c1f8",
        "Ungated_A1_v1": "fbc71db5d504f3dc43b4e0391708a104e1635bbfa5af55b83bfed7aa706567ff",
        "Ungated_A1_v2": "fcf70292c5c5caba6f77fb2522717363cb106a7c2e2879ed63fd053fb16e4fca",
        "A0_B4_Fair": "6665d0c23b6090bc2beee761579d3ac0ad7b85a7ff581e015b3210823be22703",
        "Frozen_Selector": "6665d0c23b6090bc2beee761579d3ac0ad7b85a7ff581e015b3210823be22703",
        "B4_v211": "1b9cc4dca2a2c64c53a105f2de917e4db7106cc66ee4694b86158ab22b2f1bae",
        "matched_authority_B0": "4d798157729bfdbad58c5073a5c6130e59cc4aea02c57e990c024e071945c1f8"
      }
    },
    {
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12401,
      "assignments": {
        "Always_B0": "dd1a843c4fe0f167160929caf4a7c05c717a01ff79adcc45ff64a0a4c5021ba7",
        "Ungated_A1_v1": "88b1876e9a2b689dfa9e4c93cdbe59f7a581f4d4b77402fb76a36f3602d840df",
        "Ungated_A1_v2": "94112e797a52538063eaf8774acdc23c9a3a38ca4eb274784910a520295294e4",
        "A0_B4_Fair": "fecf01993e720040397474fc476654447ace093ba2bfba07468a4ee00c66e4f4",
        "Frozen_Selector": "fecf01993e720040397474fc476654447ace093ba2bfba07468a4ee00c66e4f4",
        "B4_v211": "8b25e70d7b903c25d5a764a0951b184387969aa28b7e2cbe47aa47cffba4f99f",
        "matched_authority_B0": "dd1a843c4fe0f167160929caf4a7c05c717a01ff79adcc45ff64a0a4c5021ba7"
      }
    },
    {
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12402,
      "assignments": {
        "Always_B0": "cfe9d0b702d0a6e5d769d5b614fbbc717c41c89377e1eafbee66e8604623c4fb",
        "Ungated_A1_v1": "cca48131574dea0c6ab2b5bf189ed2270b25ef66a9175e23126fc95407a79196",
        "Ungated_A1_v2": "f6c9b8ea735354f4646903658ff3b958eabfe65205f08990fa546803164e5d02",
        "A0_B4_Fair": "34dfeec43a57f3922383556b064aad3ea961b21bfc5fb5d4322e631a42e696fd",
        "Frozen_Selector": "34dfeec43a57f3922383556b064aad3ea961b21bfc5fb5d4322e631a42e696fd",
        "B4_v211": "e0c80533ab476176b6a2cc22d633934a55562294a1bfb666bf740d08b42236f7",
        "matched_authority_B0": "cfe9d0b702d0a6e5d769d5b614fbbc717c41c89377e1eafbee66e8604623c4fb"
      }
    },
    {
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12403,
      "assignments": {
        "Always_B0": "fa08da37f2517feeaa733d2e21361380266af8ecebb655d4862004a9a0ee0824",
        "Ungated_A1_v1": "1257f21b5297beff3cb92008448b2fdf8c7e68a69c67f9e0600e98629f386462",
        "Ungated_A1_v2": "9feba910ae99902064aaa4fa9fb2defcb4745871dd64d67244ec4ee53d316113",
        "A0_B4_Fair": "5158e64fbebee3b3a02606490752ce96454ed82fa07ed1aa2ba7d859231d5497",
        "Frozen_Selector": "5158e64fbebee3b3a02606490752ce96454ed82fa07ed1aa2ba7d859231d5497",
        "B4_v211": "20cb11169ba0ee22942d1390f87a9011681005de605c156b339d7418683b15ca",
        "matched_authority_B0": "fa08da37f2517feeaa733d2e21361380266af8ecebb655d4862004a9a0ee0824"
      }
    },
    {
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12404,
      "assignments": {
        "Always_B0": "312f61fc65be79ed415d94acdb97e5f03eb8eff1c1ee920c981b63b0afc576b7",
        "Ungated_A1_v1": "88de2fa4fb5cce7c0981c08a599a53a74c9133320ee203738f0b1a9e2041112d",
        "Ungated_A1_v2": "1809fb14cc790073d6d799bfd86d1327cc27e778255944d8b4e1a556191f4301",
        "A0_B4_Fair": "00080fdce795545f8f53aee37fb4cc0d8155477a7182bfbe134e7492e7c718d6",
        "Frozen_Selector": "00080fdce795545f8f53aee37fb4cc0d8155477a7182bfbe134e7492e7c718d6",
        "B4_v211": "3b684266b7e0a76bfd3d67c64994f003248a3b7bf307adf285081b1bd13fda35",
        "matched_authority_B0": "312f61fc65be79ed415d94acdb97e5f03eb8eff1c1ee920c981b63b0afc576b7"
      }
    },
    {
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12405,
      "assignments": {
        "Always_B0": "3630328e4ae309a61df6d716fd61d5fb4b9e7bd0314e4be99826209e4178400a",
        "Ungated_A1_v1": "e58eccbc047f713a16b32031c69b88ed6eebad5ac88d2c65fe866fb80ee62f6b",
        "Ungated_A1_v2": "2a7d5a5f57bef39145b7309a47213773de990c70e849c2c1a61e78b2b36ec96c",
        "A0_B4_Fair": "cebc08eb19ec2378ad660c7dce1a0f65c038ff8278f523524304a55ea34396a5",
        "Frozen_Selector": "cebc08eb19ec2378ad660c7dce1a0f65c038ff8278f523524304a55ea34396a5",
        "B4_v211": "43a41da570279fa9c527ab48a004d92031cf2b3e953c5afc66b6c794ece88586",
        "matched_authority_B0": "3630328e4ae309a61df6d716fd61d5fb4b9e7bd0314e4be99826209e4178400a"
      }
    },
    {
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12406,
      "assignments": {
        "Always_B0": "db4f34671a821108c47a11096975ca721fe7267dc5b42682e78d43e22cd9cb84",
        "Ungated_A1_v1": "f830c8bb10cc5461ee7f47d999c723e68956395a1180df3b3144190e9d10ef6e",
        "Ungated_A1_v2": "f70358cd7da54b9918e5956f21ab381763e2a3ea3c5da1f81888ae1c83945394",
        "A0_B4_Fair": "c97105c4282e7e7ee1731f1c5b9ff32c4cd8d77a11330fe07ac4db0ca5aaeb00",
        "Frozen_Selector": "c97105c4282e7e7ee1731f1c5b9ff32c4cd8d77a11330fe07ac4db0ca5aaeb00",
        "B4_v211": "1763ee8911cce0ecd1d14f9f087a44591f93910c9818271e74f74ac5b28d7e3b",
        "matched_authority_B0": "db4f34671a821108c47a11096975ca721fe7267dc5b42682e78d43e22cd9cb84"
      }
    },
    {
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12407,
      "assignments": {
        "Always_B0": "4b17e21ebce986206c4197b299aeeae787441478936fcae845eda83cf4d3058e",
        "Ungated_A1_v1": "ca6967e403e6de1f59c50dfe4ada3e658029455fbf15eeb13b9451bb60fcf4bf",
        "Ungated_A1_v2": "cebcf7305ceb9c00c4904f6a093f337c188bb0b1b9e69d6c56b68a3b42d91736",
        "A0_B4_Fair": "cc9263ab6bd498dbac8330838c8ac23819060a8e5fa3cbb28e3ccfb5b1681208",
        "Frozen_Selector": "cc9263ab6bd498dbac8330838c8ac23819060a8e5fa3cbb28e3ccfb5b1681208",
        "B4_v211": "18f2c6a2d95fd6fa0508d8d5504a9bd4a59f1fe4fa6e0daf7896beb3043d4ba9",
        "matched_authority_B0": "4b17e21ebce986206c4197b299aeeae787441478936fcae845eda83cf4d3058e"
      }
    },
    {
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12408,
      "assignments": {
        "Always_B0": "5def56fcdf3fd669fd5b1f6f4cb19ad17f9abaeb8ef219f9ba514309611ac678",
        "Ungated_A1_v1": "08a393e22d198a2058b5302ea8c1e2dd43de4ddd80a48e0bbe886e7b515ea2a0",
        "Ungated_A1_v2": "39e04624b8596287933388b743bb6ee3423919510c353fe58ae1f6abc0600daf",
        "A0_B4_Fair": "9633358ec066d15a68a67829c936ae4506c2b448748e2b30a7282967ec780030",
        "Frozen_Selector": "9633358ec066d15a68a67829c936ae4506c2b448748e2b30a7282967ec780030",
        "B4_v211": "4be8aca5572a924499bc4784478e2bfc6781800177b167b872f4cab2f63bc4d0",
        "matched_authority_B0": "5def56fcdf3fd669fd5b1f6f4cb19ad17f9abaeb8ef219f9ba514309611ac678"
      }
    },
    {
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12409,
      "assignments": {
        "Always_B0": "b3005d8d719714038fabcee0cac666e56927b43a57513a867ca17fe20ce3e7d8",
        "Ungated_A1_v1": "ccb866d73ed2ff1015bdf0e1a58dfd63587e113eb08040016d4d1c0c3ebdbac9",
        "Ungated_A1_v2": "61bfa80b28983b3e2fd2a4943ea458074a291ed4246d5130283a21f8f02c9545",
        "A0_B4_Fair": "55e7407248f560d1ec28abcd4412941ab306a51353d7d74bf5e6fc55c9a2d0cc",
        "Frozen_Selector": "55e7407248f560d1ec28abcd4412941ab306a51353d7d74bf5e6fc55c9a2d0cc",
        "B4_v211": "cc5a6ad5af5d6bdcbebf6f9318889579a11c4d6d7f32ad71b3e3f1f07c3bc2c3",
        "matched_authority_B0": "b3005d8d719714038fabcee0cac666e56927b43a57513a867ca17fe20ce3e7d8"
      }
    },
    {
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12410,
      "assignments": {
        "Always_B0": "a7973f7393ee488c29c50d16f56f9e70b60eacef7e8d60fb4fcffb7a6bf9a2ec",
        "Ungated_A1_v1": "8801457534efad4841e9e7d82dd15455f19027ef57e89a964d3df405532f150d",
        "Ungated_A1_v2": "712c61ff98b6cc749ee72520e380908e0829224e35e1d5292fa5a8728d032edc",
        "A0_B4_Fair": "033e90aaef13784feab242e6769255777c6d1a145f62ff879de2cd08c20456e5",
        "Frozen_Selector": "033e90aaef13784feab242e6769255777c6d1a145f62ff879de2cd08c20456e5",
        "B4_v211": "e6c341cf4ec01917bbf2aec8f49aec8296cd125180c20d7cab9bc62b9a7ff260",
        "matched_authority_B0": "a7973f7393ee488c29c50d16f56f9e70b60eacef7e8d60fb4fcffb7a6bf9a2ec"
      }
    },
    {
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12411,
      "assignments": {
        "Always_B0": "e416d1326a7d50851190a49014cc8130b97798ad3319e3284e486bf28dc7d11f",
        "Ungated_A1_v1": "5bb26b51cb9cadbd501d11efd8459b80eb0a3b412d3ab9db85daa269e4aa68d6",
        "Ungated_A1_v2": "02e522e5d3386457faa37aa4bbbdf98ad818bffade665bc188701075ad6711bc",
        "A0_B4_Fair": "aa6fdcdefbc5fd2af7980423385261f55a3422d35ff3ddcea7d01d561e06e189",
        "Frozen_Selector": "aa6fdcdefbc5fd2af7980423385261f55a3422d35ff3ddcea7d01d561e06e189",
        "B4_v211": "d6c2831558c80e3e8234b42fc73e56834c11a257605e9f2314d1dbbc78a46a24",
        "matched_authority_B0": "e416d1326a7d50851190a49014cc8130b97798ad3319e3284e486bf28dc7d11f"
      }
    },
    {
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12412,
      "assignments": {
        "Always_B0": "70cb0be822771af7732cbb1a833896507e356756f24c4aed0f49475a4bb14479",
        "Ungated_A1_v1": "1eabf22204c1f0cd6762b39aa46a6cc8f7fc3b0172581793727ec27cab03393d",
        "Ungated_A1_v2": "883f19ad9f9dc1431cc0827c02437fd57433a038c9fed32ddd9da1e645a7e8da",
        "A0_B4_Fair": "3b161aec3c3fbbc5bb45fefa9958681c68fb21bae13e13bee3e8dec40a5a22b6",
        "Frozen_Selector": "3b161aec3c3fbbc5bb45fefa9958681c68fb21bae13e13bee3e8dec40a5a22b6",
        "B4_v211": "2bce032d8b09958cb8c5978c1ac45c46e6c6f006af734f8b4c3bcb8cf7b8aac9",
        "matched_authority_B0": "70cb0be822771af7732cbb1a833896507e356756f24c4aed0f49475a4bb14479"
      }
    },
    {
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12413,
      "assignments": {
        "Always_B0": "d85acb70bac446dc80b6a8748554ab87977b93e64fa4ed425a2e1e30abfb32cb",
        "Ungated_A1_v1": "8ae90f575d239526e9feca490dea9664f15c961a18a622c1c0841393d121ce94",
        "Ungated_A1_v2": "64af8d870281327e9eabe08887de6dad0910b5c05f6474de60a586553de3d879",
        "A0_B4_Fair": "9917a068bc0467fe1d38b1f149eae91fed015cdd86ae4344579ac67acddd3490",
        "Frozen_Selector": "9917a068bc0467fe1d38b1f149eae91fed015cdd86ae4344579ac67acddd3490",
        "B4_v211": "94058e6cb52f2a42f4466b3c39bf329359a32f6d9530ad2430aa0c923d454e80",
        "matched_authority_B0": "d85acb70bac446dc80b6a8748554ab87977b93e64fa4ed425a2e1e30abfb32cb"
      }
    },
    {
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12414,
      "assignments": {
        "Always_B0": "601e385deff82476045a1d33010c26b5166ffea69bae84c7bcbc829b0d8727b9",
        "Ungated_A1_v1": "833191b8838e0e9ef930766fad088a321106b717e0adb43f368a02e69a316bc8",
        "Ungated_A1_v2": "a552dc0407163816b75386b532db9bab9e07be2a29a7395f0ed51999d0bdde5b",
        "A0_B4_Fair": "da22b44b55d92447341b5781344abb0d3f7df52ebb95cd61d6aa19f2693f081e",
        "Frozen_Selector": "da22b44b55d92447341b5781344abb0d3f7df52ebb95cd61d6aa19f2693f081e",
        "B4_v211": "1551bb785e7f2a3d05af9836d832da4a3a565971f693c0c255493f4c534d6c88",
        "matched_authority_B0": "601e385deff82476045a1d33010c26b5166ffea69bae84c7bcbc829b0d8727b9"
      }
    },
    {
      "scenario_id": "railway02",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12401,
      "assignments": {
        "Always_B0": "e66f9d2c601ea8df0783c0fb8ad1137f4ee7c2f0e8054a39ebf76992c135505b",
        "Frozen_Selector": "e66f9d2c601ea8df0783c0fb8ad1137f4ee7c2f0e8054a39ebf76992c135505b"
      }
    },
    {
      "scenario_id": "railway02",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12402,
      "assignments": {
        "Always_B0": "363f104ea048df3265b5586f2a4a5da199102415bed2916361014064a23f9a65",
        "Frozen_Selector": "363f104ea048df3265b5586f2a4a5da199102415bed2916361014064a23f9a65"
      }
    },
    {
      "scenario_id": "railway02",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12403,
      "assignments": {
        "Always_B0": "f8d6be9395361336eb7393acf9e7b2956d47c9e1045c7236de44488427558ff4",
        "Frozen_Selector": "f8d6be9395361336eb7393acf9e7b2956d47c9e1045c7236de44488427558ff4"
      }
    },
    {
      "scenario_id": "railway02",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12404,
      "assignments": {
        "Always_B0": "2eddc29e6f500e76efbc22c0a90bc2ca35e31af0277a1bb6630e2b795f33542d",
        "Frozen_Selector": "2eddc29e6f500e76efbc22c0a90bc2ca35e31af0277a1bb6630e2b795f33542d"
      }
    },
    {
      "scenario_id": "railway02",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12405,
      "assignments": {
        "Always_B0": "7ecc64be1478349a9cfc2fe98e09673738abab0433083ed2518683cb67f5c53b",
        "Frozen_Selector": "7ecc64be1478349a9cfc2fe98e09673738abab0433083ed2518683cb67f5c53b"
      }
    },
    {
      "scenario_id": "railway02",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12406,
      "assignments": {
        "Always_B0": "1b723b12ecaf07ba37825f45b21da56786c8adf92258539cfb5e1bff990c5fba",
        "Frozen_Selector": "1b723b12ecaf07ba37825f45b21da56786c8adf92258539cfb5e1bff990c5fba"
      }
    },
    {
      "scenario_id": "railway02",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12407,
      "assignments": {
        "Always_B0": "4892306d3ad7b1a69f896a834b468380aaa7248095270dc8c08c31629b31ba6f",
        "Frozen_Selector": "4892306d3ad7b1a69f896a834b468380aaa7248095270dc8c08c31629b31ba6f"
      }
    },
    {
      "scenario_id": "railway02",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12408,
      "assignments": {
        "Always_B0": "2b8886f3a5dbf7b6f3f5d328a94f32b87cc898121b6fc8f221391fa4cb135f61",
        "Frozen_Selector": "2b8886f3a5dbf7b6f3f5d328a94f32b87cc898121b6fc8f221391fa4cb135f61"
      }
    },
    {
      "scenario_id": "railway02",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12409,
      "assignments": {
        "Always_B0": "1d0e9c1c37aa8a7475edbc1056828e4562fcce95790c37f1fbed43e0d2330ab2",
        "Frozen_Selector": "1d0e9c1c37aa8a7475edbc1056828e4562fcce95790c37f1fbed43e0d2330ab2"
      }
    },
    {
      "scenario_id": "railway02",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12410,
      "assignments": {
        "Always_B0": "a85112292062390b2191e722858d9a0b44636d1096b2fda7a29199cec2d9584b",
        "Frozen_Selector": "a85112292062390b2191e722858d9a0b44636d1096b2fda7a29199cec2d9584b"
      }
    },
    {
      "scenario_id": "railway02",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12411,
      "assignments": {
        "Always_B0": "d6a66b009339963f66ca505c2b5cade1b24f4b9a38f83ccf14a785af05c742b7",
        "Frozen_Selector": "d6a66b009339963f66ca505c2b5cade1b24f4b9a38f83ccf14a785af05c742b7"
      }
    },
    {
      "scenario_id": "railway02",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12412,
      "assignments": {
        "Always_B0": "6989665e3cb59cf53cfc140cc52b524d98e76571582783282411ce6f745421b0",
        "Frozen_Selector": "6989665e3cb59cf53cfc140cc52b524d98e76571582783282411ce6f745421b0"
      }
    },
    {
      "scenario_id": "railway02",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12413,
      "assignments": {
        "Always_B0": "015a736e1c3aebce359c1f67af2621b3b38b0112a264e91bd0b9660ee939429b",
        "Frozen_Selector": "015a736e1c3aebce359c1f67af2621b3b38b0112a264e91bd0b9660ee939429b"
      }
    },
    {
      "scenario_id": "railway02",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12414,
      "assignments": {
        "Always_B0": "069887e9f739d1bf3e01ff721be7d22637a338f958b4399fce300efb0e5e9507",
        "Frozen_Selector": "069887e9f739d1bf3e01ff721be7d22637a338f958b4399fce300efb0e5e9507"
      }
    },
    {
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12401,
      "assignments": {
        "Always_B0": "7a2a2530a0a82b115076a257d24d2f6bd5a1dc334ed420c338a96f075c5eec6e",
        "Ungated_A1_v1": "f0ca16c9ddd60f3086b609d8f87f4b499ab169e6415cb1ef36e277c856737464",
        "Ungated_A1_v2": "5e720c4f65ca3b206099f4b339262526ea7215719bcfbb83d62cc403265cd813",
        "A0_B4_Fair": "9b7074b7c1df4c6d9bfa16b87b6a2113a9f5476922845cea4909a5e327f9fe4a",
        "Frozen_Selector": "9b7074b7c1df4c6d9bfa16b87b6a2113a9f5476922845cea4909a5e327f9fe4a",
        "B4_v211": "5cf1e7fc5315a207669d2f43b3ab7cbcef8cd0ef9a3d1d961e3b0cb3630ab040",
        "matched_authority_B0": "7a2a2530a0a82b115076a257d24d2f6bd5a1dc334ed420c338a96f075c5eec6e"
      }
    },
    {
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12402,
      "assignments": {
        "Always_B0": "f43630c9c40e2fd13d7dc5a448857bdd27b64d619e20c966590784b6e6031b3d",
        "Ungated_A1_v1": "bbb302cf7af2efbc877561473d3b85e41088f5f2d17c6ea9e743ca99e59df9e4",
        "Ungated_A1_v2": "38baf4ca3c01205fdccd44a09136e124efb4b7960e03edcd3116922313a710cd",
        "A0_B4_Fair": "ed3671f06635c6f9f8130ffe01b601ef70419ae123fbfd66a8a715a0790779d7",
        "Frozen_Selector": "ed3671f06635c6f9f8130ffe01b601ef70419ae123fbfd66a8a715a0790779d7",
        "B4_v211": "da7b0748100f659bfb5bc1a67d749f1b872f7761f978ec54a60bbdd67b96a1e1",
        "matched_authority_B0": "f43630c9c40e2fd13d7dc5a448857bdd27b64d619e20c966590784b6e6031b3d"
      }
    },
    {
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12403,
      "assignments": {
        "Always_B0": "fe27f06097b40e42f115f95df28cf23c5459153e3cf568503b2118942ce373d6",
        "Ungated_A1_v1": "55fe978bef7b1ee49ae2c2f3f77ef91b7deb84a083d5a9248af5d9c2f78afa19",
        "Ungated_A1_v2": "214bb575a10ab7a4faec1ef0dfdce59fbfb4a28f9aab0ef1bea63b23bab573d7",
        "A0_B4_Fair": "74055ead6f925d6abb076b799f1d4a368ca9b8d7ec0af109d634e9159075d5d1",
        "Frozen_Selector": "74055ead6f925d6abb076b799f1d4a368ca9b8d7ec0af109d634e9159075d5d1",
        "B4_v211": "09c17e3b326fa05d7f8675092f8a48c526393ced1f18c4f883ac6aa48c1e78ce",
        "matched_authority_B0": "fe27f06097b40e42f115f95df28cf23c5459153e3cf568503b2118942ce373d6"
      }
    },
    {
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12404,
      "assignments": {
        "Always_B0": "cfa3c414883b684fc593d82da415e8aa96c9df5bc1800f993acaf9f6f18baa7a",
        "Ungated_A1_v1": "91cb6f40a38e6a452b70145376f007b17c5912b2e7e6dabac6d8d81c18a46b53",
        "Ungated_A1_v2": "802f185a3e9939d5ae91e828197e1fbedee38a718121eff7e59dcc133176f20c",
        "A0_B4_Fair": "695dd7c8c3bcc15c66279698f81b4198137d359d82725739e17bb63a30548df6",
        "Frozen_Selector": "695dd7c8c3bcc15c66279698f81b4198137d359d82725739e17bb63a30548df6",
        "B4_v211": "e55c8a10bf621e50d497ea76e8d23693901a9ea9bdbcdb35ace6cf8e08fa0d11",
        "matched_authority_B0": "cfa3c414883b684fc593d82da415e8aa96c9df5bc1800f993acaf9f6f18baa7a"
      }
    },
    {
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12405,
      "assignments": {
        "Always_B0": "461569277290329cb64a20773a3fcc57708f6b7b12a9ffba610268f81b7e045c",
        "Ungated_A1_v1": "663fcb52bbdc424d2ecf2e1db7fad7ee12cf8e8e23ae150c13f8436149135c49",
        "Ungated_A1_v2": "269771f4ff6a2b57ca16c5f1ef4080e789d30ee2c91593fc8c4c7c7d8d1dea21",
        "A0_B4_Fair": "08242cb0406e913450ad9e90d768129c98e0186ea521973228a002ccd4566e2f",
        "Frozen_Selector": "08242cb0406e913450ad9e90d768129c98e0186ea521973228a002ccd4566e2f",
        "B4_v211": "af7925c92899412f1da766ddc51feebca285e425200f3287a7c0c8ffc74e770a",
        "matched_authority_B0": "461569277290329cb64a20773a3fcc57708f6b7b12a9ffba610268f81b7e045c"
      }
    },
    {
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12406,
      "assignments": {
        "Always_B0": "3266bb194f8fee090efd31f1dff0de8918da4ac8506da9246bf829637323b0fc",
        "Ungated_A1_v1": "1d16b552ca28618a1e969904087b389cc4444ab552c0a2b4bb5a3cfeb3634851",
        "Ungated_A1_v2": "9d98753325ca1a7ef6603a0a90a721e565063650021a74285f8f8e518b025657",
        "A0_B4_Fair": "d8382986801a9e89f340d19ade6c39198577479060ef02c2bf6a1a79986fc692",
        "Frozen_Selector": "d8382986801a9e89f340d19ade6c39198577479060ef02c2bf6a1a79986fc692",
        "B4_v211": "ef806b92bef6322a3eee2d68f692e5fade557bf9970612b1a2fa79daa0fa5689",
        "matched_authority_B0": "3266bb194f8fee090efd31f1dff0de8918da4ac8506da9246bf829637323b0fc"
      }
    },
    {
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12407,
      "assignments": {
        "Always_B0": "0ccc17d8899acd7f490cecaa3e103bb15d0548be4c61873d38bf55452f3c2eb4",
        "Ungated_A1_v1": "42116490c46a3682da19feb75f88a14342c2c225ad009de2031de618f774a2d0",
        "Ungated_A1_v2": "9a78b9dd3b89ca9284254bf9865528468cff624a6f3382583cabb97ac7e3deb8",
        "A0_B4_Fair": "b2f60b6ab570094923e88a9c9865322d398c0a1660529766b4683f6a6d8c260a",
        "Frozen_Selector": "b2f60b6ab570094923e88a9c9865322d398c0a1660529766b4683f6a6d8c260a",
        "B4_v211": "e9874f523f09110a15b2d9fe5b269fe4c36c8f54da084647fd2e28a976cedb03",
        "matched_authority_B0": "0ccc17d8899acd7f490cecaa3e103bb15d0548be4c61873d38bf55452f3c2eb4"
      }
    },
    {
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12408,
      "assignments": {
        "Always_B0": "576daa2e85935aab07c20c6834408c977f97d0a52064358a7d1fcc75dc215f90",
        "Ungated_A1_v1": "973c4d43bcce3cedcf7de939fcd047001a7969c1b356427b73388319da72df04",
        "Ungated_A1_v2": "5d6c4bcd61199f1ae130329d10073c994ab6f414cafa38cccd85f782f2583654",
        "A0_B4_Fair": "9ad1c1a59dae7a68ecb0b28d4da9dbe26ea8cd4393e8f5f21781a5ccf81ccce6",
        "Frozen_Selector": "9ad1c1a59dae7a68ecb0b28d4da9dbe26ea8cd4393e8f5f21781a5ccf81ccce6",
        "B4_v211": "b77c7fd5064b8754bb35bc39a85f25c6e917b6aaaa25d3ce2546626cc2ecd433",
        "matched_authority_B0": "576daa2e85935aab07c20c6834408c977f97d0a52064358a7d1fcc75dc215f90"
      }
    },
    {
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12409,
      "assignments": {
        "Always_B0": "3177340c7610f88737ef701db297024dab0bfef2c909f1239ece090a947ef1eb",
        "Ungated_A1_v1": "df371aff9d54b3d5f0e206841a2b6753b027efe59604bad2b86427471ecd65b6",
        "Ungated_A1_v2": "6cbb1c57eb23b2a8ed7a7ad196e9e86179950b7a27779f7a289faf99bffe50a9",
        "A0_B4_Fair": "4a6a8e96c289486bd05a616eefd61b7a999cb7e1b4a9f39461cba3df0ca541b0",
        "Frozen_Selector": "4a6a8e96c289486bd05a616eefd61b7a999cb7e1b4a9f39461cba3df0ca541b0",
        "B4_v211": "1efec46f34cd7fc6dd3bade1eaa696076d3987abe03827e13be1205681e26996",
        "matched_authority_B0": "3177340c7610f88737ef701db297024dab0bfef2c909f1239ece090a947ef1eb"
      }
    },
    {
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12410,
      "assignments": {
        "Always_B0": "f26b04ea5685712565b6879b5f9d2a6e699bd20dc08cdc165183e20ca94d70fb",
        "Ungated_A1_v1": "0fdea2ea893774169ebe81f90a16ec970fc29bb5d30a2c034488798aac27a81a",
        "Ungated_A1_v2": "b248d4d31a51511640c8ff12252bfd883109ab13bfda605cc0a918376efa844a",
        "A0_B4_Fair": "d649442041612a2382d78bf94aee880e31704a1e84c10daaaf5297c4dbc715e9",
        "Frozen_Selector": "d649442041612a2382d78bf94aee880e31704a1e84c10daaaf5297c4dbc715e9",
        "B4_v211": "a6e6f8aac9886b876e146920fd937a28f3fef3b0a74f050e90a480d6e57439ce",
        "matched_authority_B0": "f26b04ea5685712565b6879b5f9d2a6e699bd20dc08cdc165183e20ca94d70fb"
      }
    },
    {
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12411,
      "assignments": {
        "Always_B0": "63a62314d9af4ea99931c6bd1e954bfb74b5aa76b90a73b4b3bf88c1403cc2dd",
        "Ungated_A1_v1": "8546bdec51f5c9c9ba3572d32e8892e88192cdd75af740dee6350842afa26bdd",
        "Ungated_A1_v2": "a10af1e4dc6fe76e170ac1bd22877dd79df092f9c3d11078ec8d5c57ea095701",
        "A0_B4_Fair": "4c5d508c9adb91e38e79b470e8743978f4456c8408203c82b1639b78711537be",
        "Frozen_Selector": "4c5d508c9adb91e38e79b470e8743978f4456c8408203c82b1639b78711537be",
        "B4_v211": "74c320954da7219cfd9d6179a3f275ef6f4e480f644a70b3b237edb9a8a191d0",
        "matched_authority_B0": "63a62314d9af4ea99931c6bd1e954bfb74b5aa76b90a73b4b3bf88c1403cc2dd"
      }
    },
    {
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12412,
      "assignments": {
        "Always_B0": "39a2a754dc0e8fa265ea74f4cf8a71533a07c821c87f1d75d7e20d121dda62c1",
        "Ungated_A1_v1": "819841b7eb5708e7f6e0fe26f34d87ca3a542f7b53181a36bd4427c49730a273",
        "Ungated_A1_v2": "78b738e0ad6b4b1f27449ff52047cb403e6a8e3456e840fed6f36dc40e3c3560",
        "A0_B4_Fair": "e93a64c34795aa711182e9282072af1f4f98c3a8558c4010b8d3188d0481d6b2",
        "Frozen_Selector": "e93a64c34795aa711182e9282072af1f4f98c3a8558c4010b8d3188d0481d6b2",
        "B4_v211": "6544857dfeb93dfa4c13dbb0a4ba3ae1ee9ddd6f2986f9f2233298548ee78f8c",
        "matched_authority_B0": "39a2a754dc0e8fa265ea74f4cf8a71533a07c821c87f1d75d7e20d121dda62c1"
      }
    },
    {
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12413,
      "assignments": {
        "Always_B0": "5afd10356dccf2382372c259734e32890aed3dde73f34a686e28f86043a9a577",
        "Ungated_A1_v1": "57ecccc700fd101efcd571ba18e680b57f1518e1992176d7182416e61a590556",
        "Ungated_A1_v2": "dffc568e0c3c7ba8072853f09f0f99a4bc49b9566bfc823b56ee63414f98ba81",
        "A0_B4_Fair": "bea9e601b28bcb8baffd1509797733430380656c46d2d462a0d23fa960f108ac",
        "Frozen_Selector": "bea9e601b28bcb8baffd1509797733430380656c46d2d462a0d23fa960f108ac",
        "B4_v211": "432c735faf02337d85eab26104b093864ab0932489670c0f706e496a2aa74568",
        "matched_authority_B0": "5afd10356dccf2382372c259734e32890aed3dde73f34a686e28f86043a9a577"
      }
    },
    {
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12414,
      "assignments": {
        "Always_B0": "4d242cc5cbaf4700227fd5c444cf5d6506b59f3f1991228601fc8b287b70963b",
        "Ungated_A1_v1": "78f23fe06724de1e91fd828a488953975f017d62e30c81780b90cb2c8f112b16",
        "Ungated_A1_v2": "eceae1c81f41db34b1eff87b478e8d31ff49da7af386f7b5ad0fd31c2494ce1e",
        "A0_B4_Fair": "c71a6768d8acef70affdb07f9bd54fbc9384ee48e51ed015cbc1f5725e0e2951",
        "Frozen_Selector": "c71a6768d8acef70affdb07f9bd54fbc9384ee48e51ed015cbc1f5725e0e2951",
        "B4_v211": "efbee417698dc832240e6d70aca07b3e29f3d2dc909dbb609be05a43ad8eb593",
        "matched_authority_B0": "4d242cc5cbaf4700227fd5c444cf5d6506b59f3f1991228601fc8b287b70963b"
      }
    },
    {
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 3600,
      "shock": "rush_order_insertion",
      "seed": 12401,
      "assignments": {
        "Always_B0": "2c08821bd6aa5981ef7a8b5c8dd495ef6d0bd0375ef5126bdf92c944bca3cc60",
        "Frozen_Selector": "9dfc4de49800d9c07b17a5ed73524d2da0503016f72bf2ea5ea9d3834d548cfe"
      }
    },
    {
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 3600,
      "shock": "rush_order_insertion",
      "seed": 12402,
      "assignments": {
        "Always_B0": "e7c0fff898ee3626df7afb01393cf74dd63d1eb53c6fd3a79d1c18b5233b02a9",
        "Frozen_Selector": "1672a6a0391506f2a1991628fe0e26fbf7b2940093ef910cf253e32c5d34723c"
      }
    },
    {
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 3600,
      "shock": "corridor_blockage_vehicle_delay",
      "seed": 12401,
      "assignments": {
        "Always_B0": "7443e2d6686c2fa6b4e36babfb80451b2b4adaeeda98a6a812400a311f1d2c65",
        "Frozen_Selector": "26eb6c5c71208f84d5e0026f3bf845e8e77f7565a9e832fada6bfddbcdc75f15"
      }
    },
    {
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 3600,
      "shock": "corridor_blockage_vehicle_delay",
      "seed": 12402,
      "assignments": {
        "Always_B0": "2e9f17a7623624715951278f1dfee9001e97fe8c3e356bca7a19b64651db04bd",
        "Frozen_Selector": "d809f2ce0193ee7e7148a6dc8ab91e1bd86ae16be12ec22b0a238b056756f8c3"
      }
    },
    {
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12401,
      "assignments": {
        "Always_B0": "4efe39d9730fbf74560bac05519ae8189259d6b7e11ed2a1a142e45f2b226b18",
        "Ungated_A1_v1": "20288680705a12b6238cdf54b63ad01b667d0458ef83f790466e0bfab1581378",
        "Ungated_A1_v2": "1bfdad13ee4018e44bbf7bd1a26e3331e2d116ee0b38087cd10d38a7572e8574",
        "A0_B4_Fair": "3bd4385b1782eaa094649f705ce7fdf7b45244bd7ca03d25260f94c3b7416d1c",
        "Frozen_Selector": "3bd4385b1782eaa094649f705ce7fdf7b45244bd7ca03d25260f94c3b7416d1c",
        "B4_v211": "dda11fdfadfb2ac72058de6b595d2ad752f10fa44efa1ce18cc741802c4f3584",
        "matched_authority_B0": "4efe39d9730fbf74560bac05519ae8189259d6b7e11ed2a1a142e45f2b226b18"
      }
    },
    {
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12402,
      "assignments": {
        "Always_B0": "3a36759a8375a186aa560128f18c9e73ca1b5bd8468deca1f05acbd42b6529d0",
        "Ungated_A1_v1": "99b6b3ecedf4e1f011da462ec004763e642a7ddb981abee7519e32b61a825630",
        "Ungated_A1_v2": "fcfe62363895244006cf343bcc448ef0ca955e05f7a8fab12546dbe1a4b35ac7",
        "A0_B4_Fair": "069dfd0e9cbaac6299bcd9cec99aa700c085b9fec0b0b3b8336be818fed38ff2",
        "Frozen_Selector": "069dfd0e9cbaac6299bcd9cec99aa700c085b9fec0b0b3b8336be818fed38ff2",
        "B4_v211": "8af302d0c7455cfcbcc0d57b9c97ed72744969c2ec084f0afcfafa46cd919743",
        "matched_authority_B0": "3a36759a8375a186aa560128f18c9e73ca1b5bd8468deca1f05acbd42b6529d0"
      }
    },
    {
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12403,
      "assignments": {
        "Always_B0": "40afacfce4e4eaea6a28c94c8d82a5c6a512a7f37a5f81f036f7bd9437378e4f",
        "Ungated_A1_v1": "a0446620603a04ec733aeaaca59e6da7d601cdbaa5d29cd4450ee077ee87015c",
        "Ungated_A1_v2": "598bc7c1ef46a1579fad53650a027cbd7f4415c3823427354dab99dffb9103e5",
        "A0_B4_Fair": "93dd416b8e0e1aea75876d1c9b9154cd6c3f4aaa4ee40dc88c875b7d389fb0d9",
        "Frozen_Selector": "93dd416b8e0e1aea75876d1c9b9154cd6c3f4aaa4ee40dc88c875b7d389fb0d9",
        "B4_v211": "161900a2019e10c7034a2e263aa722b110bfb1f865d02cb117585c958d4cd9c8",
        "matched_authority_B0": "40afacfce4e4eaea6a28c94c8d82a5c6a512a7f37a5f81f036f7bd9437378e4f"
      }
    },
    {
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12404,
      "assignments": {
        "Always_B0": "21764e568203350c71ed791c943214106182b195cac4fdccd2e81e029d4847ff",
        "Ungated_A1_v1": "0e3d5685d62f93aace3d9eac453911d7c4bcd87187ee33cc5fa56a3c4443fb82",
        "Ungated_A1_v2": "627c460026b632f15a128565d6160ce0fc61271dc462b539f7c2503d8a441d19",
        "A0_B4_Fair": "cc30f411b623c1307dee4a2837f9e2369b4fe76a07cde887cb064f425075daf4",
        "Frozen_Selector": "cc30f411b623c1307dee4a2837f9e2369b4fe76a07cde887cb064f425075daf4",
        "B4_v211": "d09ae05e4ff75227649a346e31e15b667236234c9ebea47371de411055ae8ef0",
        "matched_authority_B0": "21764e568203350c71ed791c943214106182b195cac4fdccd2e81e029d4847ff"
      }
    },
    {
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12405,
      "assignments": {
        "Always_B0": "0c8c5db359889b86b8af8d6763fc9fea0aef021e2a4cf431749da4ee51d03ef0",
        "Ungated_A1_v1": "aa160b6e07f1ed76d6402ae212cbb8b95b2175ebbcaad7291e54916d835d3d4f",
        "Ungated_A1_v2": "302d6a69c5a9371c140b26316b37958e879c2c47d4d5cb9ea47a2cc26bca8d0f",
        "A0_B4_Fair": "16116e3b973474c9f40bcc03341664104b63fb561f3e789ce93fed4c647249a1",
        "Frozen_Selector": "16116e3b973474c9f40bcc03341664104b63fb561f3e789ce93fed4c647249a1",
        "B4_v211": "52e3fb07e993afcf13c476b95c081df835dd273788d67d099b59ea164f8ec8d9",
        "matched_authority_B0": "0c8c5db359889b86b8af8d6763fc9fea0aef021e2a4cf431749da4ee51d03ef0"
      }
    },
    {
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12406,
      "assignments": {
        "Always_B0": "38c2c4acce36d66dd785e55938db424de5d73f994b0e5c0734f9367ce7df8cf5",
        "Ungated_A1_v1": "138a7835f83f6c642881a8ce5554c4c8dd3540dc6855f8269fabd3a38ad6679a",
        "Ungated_A1_v2": "d906c11c4f2d4b95f0890bc9efbf4a374b3b0d2485547a091f37b835177ff58d",
        "A0_B4_Fair": "f2d1f85e6ce162203da8bd5c6a771e52e1d28faf258c3cd2cd4f11f8f5e2ce5a",
        "Frozen_Selector": "f2d1f85e6ce162203da8bd5c6a771e52e1d28faf258c3cd2cd4f11f8f5e2ce5a",
        "B4_v211": "cd6803787585ccb316817dadd7fbba6a27a039a9437ea934ae20f92024b99129",
        "matched_authority_B0": "38c2c4acce36d66dd785e55938db424de5d73f994b0e5c0734f9367ce7df8cf5"
      }
    },
    {
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12407,
      "assignments": {
        "Always_B0": "b2149bc17dab23bda8dd92d2cd6689f03954d78914f8f3d9c8dc8ba4ef35d4eb",
        "Ungated_A1_v1": "44ba915f61b1f9a7d81da8551ef99b7d3de3b09b0d1ecffdf78b279bd9ecebb1",
        "Ungated_A1_v2": "8447c065b42e6f96ec4c063e2576e260b5f7671bbe0ab375e10c25d4d6795699",
        "A0_B4_Fair": "8057288edffc7846e055e450ed1bd72fec6eb57c1f2f0ef87151e6c41e406e0c",
        "Frozen_Selector": "8057288edffc7846e055e450ed1bd72fec6eb57c1f2f0ef87151e6c41e406e0c",
        "B4_v211": "79a3f82fab240a5550ccd4262d2ab3d37e03e84f78058611b352b4b518f09b4e",
        "matched_authority_B0": "b2149bc17dab23bda8dd92d2cd6689f03954d78914f8f3d9c8dc8ba4ef35d4eb"
      }
    },
    {
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12408,
      "assignments": {
        "Always_B0": "c96bd8c86e555db2b854a054aa7d5af1898f8d21da9222efb3fb90c1ccfffc9b",
        "Ungated_A1_v1": "4cb81d9e82619bd0e09c25da45dd14b897f3289833d62d87ea2503dcfcdfa8e1",
        "Ungated_A1_v2": "2c8a4c16c1c5a33d96bf4630ec40d65688be19442d2e1456b523e2d52ea46dc3",
        "A0_B4_Fair": "8eaded2adba2f4b61a47987b3de1e4f33011d70df1475f5f1523a3a290151746",
        "Frozen_Selector": "8eaded2adba2f4b61a47987b3de1e4f33011d70df1475f5f1523a3a290151746",
        "B4_v211": "dbeac1e73684daae36ed69fa63b4c7a8c90711f0710f57f76f94a6434de7ba0f",
        "matched_authority_B0": "c96bd8c86e555db2b854a054aa7d5af1898f8d21da9222efb3fb90c1ccfffc9b"
      }
    },
    {
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12409,
      "assignments": {
        "Always_B0": "46b37d907b9f2a71f8481b88d1ffb83397bc2b072d801cb08918319837dfad61",
        "Ungated_A1_v1": "4e387d51127356aaac259c55be065a2cc7f091260a694b0bb3ce87a498b1f1d2",
        "Ungated_A1_v2": "3193556bd17a5e09e93b9bddaf95d4da434bb0642c76ce1d78cf95c71111f435",
        "A0_B4_Fair": "985275b110691bb7be20930eb5fb9defee1b35c0774739b479a6ba73dee39480",
        "Frozen_Selector": "985275b110691bb7be20930eb5fb9defee1b35c0774739b479a6ba73dee39480",
        "B4_v211": "4bfaac9525e74324f95e7f41650f2bdec03687a51542cb5728c2e3bd0c507e96",
        "matched_authority_B0": "46b37d907b9f2a71f8481b88d1ffb83397bc2b072d801cb08918319837dfad61"
      }
    },
    {
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12410,
      "assignments": {
        "Always_B0": "cfdce371210bf6ec2af6fe4d306271cccbc800b295b5544678cba6d020245846",
        "Ungated_A1_v1": "4190c5f5d79f24729f253a4bb0f93ffaf65a5f6cbca1020b7a09e9fe1c8ae216",
        "Ungated_A1_v2": "a99f1ce041783aec4fe7e7f4d8a1932794f451a8186fb0ba64442eb463b754a3",
        "A0_B4_Fair": "effa78915239c439d26add50d5d887ad30b2c1de1ec508946f876dac39772277",
        "Frozen_Selector": "effa78915239c439d26add50d5d887ad30b2c1de1ec508946f876dac39772277",
        "B4_v211": "82311ee76494c7577cf5951453cc3149b76df31dd6a6b4eeae4c0100b95a67f8",
        "matched_authority_B0": "cfdce371210bf6ec2af6fe4d306271cccbc800b295b5544678cba6d020245846"
      }
    },
    {
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12411,
      "assignments": {
        "Always_B0": "f3e24cbe3527e425a61fdc0d36986bee6db2b70e7d4ea6e293266c40f67f7b04",
        "Ungated_A1_v1": "84edfac156d33b882fca9a34c4f87d198080814fe3429057825e0e35278be2d1",
        "Ungated_A1_v2": "82a2066c002ba2cf1a906758166e40dd26c604061858f688b4ee6060dd463a80",
        "A0_B4_Fair": "5ff7c514a30573450400d93ce6e0cf3ef2f756803aac429fd4e6d0965d311219",
        "Frozen_Selector": "5ff7c514a30573450400d93ce6e0cf3ef2f756803aac429fd4e6d0965d311219",
        "B4_v211": "10cda2124f6de304ca5d050514a5b1659bb5816b55b9a2a2d18cae790d65583b",
        "matched_authority_B0": "f3e24cbe3527e425a61fdc0d36986bee6db2b70e7d4ea6e293266c40f67f7b04"
      }
    },
    {
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12412,
      "assignments": {
        "Always_B0": "3c9daf3590574c0e5cda4eff1d020694cd36e659b359c4adc253702142b1bdbf",
        "Ungated_A1_v1": "1516d99df5f68def0381fb79efd33a8cfc9386830dac95f9596493a9278c5006",
        "Ungated_A1_v2": "1915801cb1983067c2cf706108d754f83c1d6c1948265e395d218611827578ac",
        "A0_B4_Fair": "e5cfd74e7370edbcc65ca3077c1648819e1c1d693947e891a5d38a911fe7a5d7",
        "Frozen_Selector": "e5cfd74e7370edbcc65ca3077c1648819e1c1d693947e891a5d38a911fe7a5d7",
        "B4_v211": "a6a9809eafaac394fb701b3bff97decbc9fb697ba08cc533fd2715183448f081",
        "matched_authority_B0": "3c9daf3590574c0e5cda4eff1d020694cd36e659b359c4adc253702142b1bdbf"
      }
    },
    {
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12413,
      "assignments": {
        "Always_B0": "7dba99d116cf3e055d59abfb2aebed4ebe41db5aac087798a0765365bddb2c03",
        "Ungated_A1_v1": "502a7bb208a4a624cf210e4bfd75a3807904808be32c7b4945bee31db8a12289",
        "Ungated_A1_v2": "9a2569c8db6f9b041cdeccf27090e27003df175913967fbefa89d65b6443137a",
        "A0_B4_Fair": "a0e744d39d3cb2f0b788646abc001bcc77012ab0044263feeb4284fa101077bc",
        "Frozen_Selector": "a0e744d39d3cb2f0b788646abc001bcc77012ab0044263feeb4284fa101077bc",
        "B4_v211": "587fa3b3167dda82b5e4885ab00e904289bf0f6cfbf4fa0f57fa57f5aafc9a82",
        "matched_authority_B0": "7dba99d116cf3e055d59abfb2aebed4ebe41db5aac087798a0765365bddb2c03"
      }
    },
    {
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12414,
      "assignments": {
        "Always_B0": "c321cdb56e454ceedaafd9f5a869fdbbe1e100076f9485e41bad15eca4ba2a8b",
        "Ungated_A1_v1": "1ebfa7307b530f3602e88aae03173712f19653cac82c8b9444b31558e4922c20",
        "Ungated_A1_v2": "a9353e0c77a4d32aa730de8b6f7bf529f87d4f30270e45b0a2e612f19a1a8d47",
        "A0_B4_Fair": "7aae6ea9e07ff24964b4ace807ca6588fd0b0cec0aabf83830106fd7831ee066",
        "Frozen_Selector": "7aae6ea9e07ff24964b4ace807ca6588fd0b0cec0aabf83830106fd7831ee066",
        "B4_v211": "d04bee31ead303451f955b26f380a1d55ee2b5a64c6ffe82192cd5badf62b686",
        "matched_authority_B0": "c321cdb56e454ceedaafd9f5a869fdbbe1e100076f9485e41bad15eca4ba2a8b"
      }
    },
    {
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12401,
      "assignments": {
        "Always_B0": "3ce4ebbce7f9e79634ad40804e5e4c7ac4fe43d2fd4433e486c7b5ef5d589043",
        "Ungated_A1_v1": "cd0e5ef1bb2fef539bc7296d20b9926a551d5d7bbb6602424d03731342d8d10c",
        "Ungated_A1_v2": "98ce8a2f3ed9c4cb17c5bdb5d3e3541248cace4117304e452124b70d8cd3f85d",
        "A0_B4_Fair": "77cd339c21834a23e0e2df2bc9bd12f3864255d64d6e1f620b855f02eea99502",
        "Frozen_Selector": "1a9697b317a97e3c1a98c54eada46b2fb2dfdc2e379db6a7bd477617f04b5181",
        "matched_dispatch_A0": "77cd339c21834a23e0e2df2bc9bd12f3864255d64d6e1f620b855f02eea99502",
        "B4_v211": "6cb5e507e115438aa395914568a469054da797ac7b2a64eb3f1e212f4beff812",
        "matched_authority_B0": "bab9ab55ed4ab2afa4f81b2ea529a97ad7ac37609a965432e46d11647a21d03a"
      }
    },
    {
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12402,
      "assignments": {
        "Always_B0": "791899fda88ad4d6637f370a568b8cdd8a7993dc2f409b55f4b918739d02fd92",
        "Ungated_A1_v1": "5f40baf620cabbb18fe63c05ee9626984c02db39f84fd2a8ab49f031aa2897cb",
        "Ungated_A1_v2": "cfb4939b9e61ce99afb91e2f9b572270caf9a2abbb22c34f0f6be084771b24b8",
        "A0_B4_Fair": "df51c960ff2832b9d8759bea728ddd7334c3f3ab342d9afeb7eca70300ba8b2a",
        "Frozen_Selector": "48fd53c617e2145a0a73297b6dbfe3d567aa7efc19be2dc6f0c6ffbd575bef46",
        "matched_dispatch_A0": "df51c960ff2832b9d8759bea728ddd7334c3f3ab342d9afeb7eca70300ba8b2a",
        "B4_v211": "cf71b8440b109b4dd51b253cfa412e82b6f33599b3d2fd47527823ef7bd0a149",
        "matched_authority_B0": "40615c87dc18e313c846a79ef3345505e2849776882b91cabb26a3eb1d6c1bb1"
      }
    },
    {
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12403,
      "assignments": {
        "Always_B0": "b555429254be2a63f9303a7e4b62ea4e92dca3f993781dfc3d219d8b406ef0bf",
        "Ungated_A1_v1": "7ca1da1728675e6b92fd28baddd37a20a5e8c1d01aa34bb1c07c6f05f31702c4",
        "Ungated_A1_v2": "a6b81bd2ff3de3a988833b547c23fb61a90c3cf264f450d3434c25f72ea49ace",
        "A0_B4_Fair": "16611b689cc89b256706298ac1de6de7fb3817ef2bf62fb27b36cb1869770ab9",
        "Frozen_Selector": "4a1e4d3ecef58264b5b36be8bede109025f77175a2424c90e96327a45725f8f6",
        "matched_dispatch_A0": "16611b689cc89b256706298ac1de6de7fb3817ef2bf62fb27b36cb1869770ab9",
        "B4_v211": "623d92e93f3783594cf425879a8e4f3a4da50514381b904e45c75398abb41919",
        "matched_authority_B0": "c573b38b7e1658f05e4f0a7a095337266389b37219b4a2ad175b7802d53adc9d"
      }
    },
    {
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12404,
      "assignments": {
        "Always_B0": "bb71f3e7b9270c4d446f04926c94d570747585caa399445819a3e3433b559370",
        "Ungated_A1_v1": "f0958147f29470e22f85703328fc7ff1f65c64f29f27b64474c016b5a314f4c0",
        "Ungated_A1_v2": "92796240f8e114e1abba00e5d27d182643b4e21bf26e3b8dd0be5ae0efe4aeb3",
        "A0_B4_Fair": "679d6788ae9c812ec9257e36b2dc62a3189798190fb134c25db40516ae1395f5",
        "Frozen_Selector": "18a94d53c74be8fa869ef464974e25809d7d036193274c170f948d8e51bcd6fe",
        "matched_dispatch_A0": "679d6788ae9c812ec9257e36b2dc62a3189798190fb134c25db40516ae1395f5",
        "B4_v211": "cdaef3a01ffb4ac9d512101f8b3a545f303a546ebc03c39b694ddfe223c8f53b",
        "matched_authority_B0": "6b0d6cd29bf3e8f979f29a5f4987cdde6f9ee2e6d110d6aee2e3f9779708b00a"
      }
    },
    {
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12405,
      "assignments": {
        "Always_B0": "4ba2821ca585a8e0348c17bc97eab505c8302003778e05b8132e9ecc5babe44f",
        "Ungated_A1_v1": "be9dae6355fbbc7c68dd6ec728f8f21c0f7625a910a267e7307e7a3db94c610a",
        "Ungated_A1_v2": "fa8054cf05ea25233aaf23f7310b5dfb7ad862e715dc108d9ef1fa33aea8dea8",
        "A0_B4_Fair": "e832e85ca8f84f072c09a7c306b5d40744011a5c2d64965e0d5345c47ef4eba9",
        "Frozen_Selector": "8f246381c64d503a0e423299c661f1e02897d408ea8047ceba4a5604c41b2f71",
        "matched_dispatch_A0": "e832e85ca8f84f072c09a7c306b5d40744011a5c2d64965e0d5345c47ef4eba9",
        "B4_v211": "e282560fbfbd4851d9a6b6c33bd7c3c10b6388dfcd89b07bcc5a08b93a4289c3",
        "matched_authority_B0": "78e484dc32d402e242b3a6fe516a51f97e637f67bc6b8043881390e976a1c9c5"
      }
    },
    {
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12406,
      "assignments": {
        "Always_B0": "2adf31669ea0a95f27f55af136b17e23f36abf61170c695a5b1fb50fed877b9a",
        "Ungated_A1_v1": "ccbbf3a7ac7190a5439f7d41168d83dd466f2a1213f70c81b38629e121ae8a84",
        "Ungated_A1_v2": "e652387f9d3d1c3e89e9264fd1b822b8123b8ac26fcbb5dd338129e98cc0811c",
        "A0_B4_Fair": "9f4d0e8aff0751d41dc4223e88d3b61ef7983fcecc38063da18bd1a4d4fc9915",
        "Frozen_Selector": "cba4c936ccbe0eca4778e14ce13d023faa3e243729e7e2df6404a6e1a9a0155a",
        "matched_dispatch_A0": "9f4d0e8aff0751d41dc4223e88d3b61ef7983fcecc38063da18bd1a4d4fc9915",
        "B4_v211": "69872ac580f935fd94d56a328af78caaaccfabcbd0cce5ec935f9c6358f3bb4f",
        "matched_authority_B0": "c2e106e5294d62c38fbf70a54209968b8d7ea22d0b11eb9cadf29aa62d9dc827"
      }
    },
    {
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12407,
      "assignments": {
        "Always_B0": "8e21458315a8ad68534fb65bbc9976e70ae184c0c7c77a45dad9c889211c141f",
        "Ungated_A1_v1": "b33a2ceb1c0c7ad5eefdcd827af0d5424b7dfa128bd9f548139dbc148f0473b4",
        "Ungated_A1_v2": "512acba3e57981aefb0e64b092d75c013846a4adf94810739b3713c49de8b6cf",
        "A0_B4_Fair": "b5eba7ec642b9ab188dbf0173ab181a7c2bc887bea6176794e3526c5cdecd769",
        "Frozen_Selector": "e74feb7e0fc1decf1586430f8f8d26932dbaf97f5c44d0cea97cb0e5999f75ce",
        "matched_dispatch_A0": "b5eba7ec642b9ab188dbf0173ab181a7c2bc887bea6176794e3526c5cdecd769",
        "B4_v211": "e0bf081128c95a525a2bc7f95a8b63e32714c88153a68ccbf940efb1b3bb87a0",
        "matched_authority_B0": "b77f0073e4f3435f634ed2fcd27a6828320d9fc31545bdd7ccc2863a9143881f"
      }
    },
    {
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12408,
      "assignments": {
        "Always_B0": "ebafb6ba56de01edcb65cb24f8260b441527b6d8fb4ef9fb72e8ac2f05e9fcf8",
        "Ungated_A1_v1": "41a052090f02bf357a006fae7877b9cadec06458a22458cdf079fbbd49e6a2a5",
        "Ungated_A1_v2": "bc019c47e5659053c4a14509ccbca7c71c1a8290271801d69e077134befe1731",
        "A0_B4_Fair": "254a6720ac2ab31e9b08e41329bec2f977742f8a21700d364f30844c0add3f64",
        "Frozen_Selector": "034bd7c48fe57e7b1aa90e6ccc356d069e5da2ec8a28609e05fb48b55293eb16",
        "matched_dispatch_A0": "254a6720ac2ab31e9b08e41329bec2f977742f8a21700d364f30844c0add3f64",
        "B4_v211": "c9af5f273ba331a89aadd30af84a2ea58785f61de66149b1c51a5e6ad4e43d6f",
        "matched_authority_B0": "544494ec1a65c29aa7f47a0e7c03f9a5419cd7bb605b7392b9ba4dc7ecee7119"
      }
    },
    {
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12409,
      "assignments": {
        "Always_B0": "d26215a9492625957be455462fdac24d09861c1a797ba5a5f66a28db7d5a3cd6",
        "Ungated_A1_v1": "ac3878e4ca91bbefef1785ba6c33fbed5c815bf60943a227aea1b409f3671ebb",
        "Ungated_A1_v2": "b80d365f17c3165e47849e8923baa17ccb7198a9fadb24ef0f7cfb9c74acf4c0",
        "A0_B4_Fair": "b75118f82868fc655cb37146c2e061448faef70e49b2acb8ef221a265d91e129",
        "Frozen_Selector": "8730b8f233c088ea21048aa30e9fc3e3638bf1b8a9fc103b4be934f8d2841579",
        "matched_dispatch_A0": "b75118f82868fc655cb37146c2e061448faef70e49b2acb8ef221a265d91e129",
        "B4_v211": "08a11fe05eb1130829fa0e0c86c3f49a950191bd5a466a1fb11171ae465e8089",
        "matched_authority_B0": "20a78b739e31a68ee62494bfe4846bcad285b3758a56d2120fbab48e87d58c3e"
      }
    },
    {
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12410,
      "assignments": {
        "Always_B0": "a163459622bbdb39f4818a9145a9cde8a1780d222aa614681d9a7233988d4b65",
        "Ungated_A1_v1": "9174f00d007b9b4cb63849477bba18bbde0db08a1ba702c0c3ebbe30ce4a7a5e",
        "Ungated_A1_v2": "4fa59a3452ddc24e5b8d936e190d511f857fddebd14077d88a53a43093a2d345",
        "A0_B4_Fair": "881d6ea8b5e5aa749a5ccfee83623e389490f39e4b1e23fc27963976fcdee88e",
        "Frozen_Selector": "2b009dcf5be9604361c9b6f8a44f302c8af2064b9e3a260015458f9006f97429",
        "matched_dispatch_A0": "881d6ea8b5e5aa749a5ccfee83623e389490f39e4b1e23fc27963976fcdee88e",
        "B4_v211": "18dad244dddc155c506b7e3f19d91d8c4e2730786be9e71a62fe5b0c532e46c4",
        "matched_authority_B0": "31d58e24c1ce305f2a422ab5fee53a237343c2994c59fe11c53ff249ec3e92a2"
      }
    },
    {
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12411,
      "assignments": {
        "Always_B0": "c2876386c9a5b482b37a4801e30cd6386c83085afaa979f73b3074ea467d9191",
        "Ungated_A1_v1": "2aa45282fadba9c5589a25e78bc5d12ad167399e73de004174c9999ad215ebee",
        "Ungated_A1_v2": "7eab2cb5fc48322550c50f7dda720e58b47a733aaa133dbfc1ee9eac6f4bf817",
        "A0_B4_Fair": "e3b685c0e20c64fefc01785ceb267a5e8f8fecb1fab3576029051f237d11c9ea",
        "Frozen_Selector": "812c0b9f1e5647f968d16f953d7ddcde9fd68a9d18ba84526e909264e4a1bf9c",
        "matched_dispatch_A0": "e3b685c0e20c64fefc01785ceb267a5e8f8fecb1fab3576029051f237d11c9ea",
        "B4_v211": "ef3b5e86e98293bd34860899693cdb7c9841a5f6cee9a7d3db0bdb810e3d0601",
        "matched_authority_B0": "2ee52361055898ca39ee76bbd044aa1193e2506ab7cef55bedd64c9f331a1eae"
      }
    },
    {
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12412,
      "assignments": {
        "Always_B0": "ed89c4cd3457f91d3de7064db10b0eac9676eb499bd1b7bfaf819f738ec8fcf6",
        "Ungated_A1_v1": "a34bf1e3fb2f3762f62f3aec509423819a08d3625a1e10b12405b5f24666ff27",
        "Ungated_A1_v2": "d423b7c37b5126a10841217aad7012748901a9645a6a37c38add43dc354d77ad",
        "A0_B4_Fair": "fd46ed68657f3c8e9137e4eb65bfaf2be97a6934d7af793538d0be5d6efda77e",
        "Frozen_Selector": "6e41985cb12c0124fbc8826136916d3f512abf3abf4d8f14b06417bde6695028",
        "matched_dispatch_A0": "fd46ed68657f3c8e9137e4eb65bfaf2be97a6934d7af793538d0be5d6efda77e",
        "B4_v211": "294cd57b643d3bf3459784d6e4995207d71cfdde687204e70e07ab4c0c3658af",
        "matched_authority_B0": "cfcffb9ee0bd4cc89185dc0de81ed1a7a2b9ac7552daeb8ad249a75018c247bf"
      }
    },
    {
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12413,
      "assignments": {
        "Always_B0": "877e456a4cd663bbd011d7a629d160890f16053ef1f85e6fea5c8012d99f7aa3",
        "Ungated_A1_v1": "1dae19d7f1b11ccd51e097af4248edb2607c51f34b4a4b26a1fa3d12fcc366c1",
        "Ungated_A1_v2": "55755c7e856aa9acad0c6dd265922d79607fc813a7be4bab2440882f54f97882",
        "A0_B4_Fair": "7f2b923bbea8281df4a3445a6c04d17dab56390d07f4980cef0fe78669f59207",
        "Frozen_Selector": "6bc5a9dbb2e6def11abd60b7753b7070baaa8ff44fa814237d71de324682c438",
        "matched_dispatch_A0": "7f2b923bbea8281df4a3445a6c04d17dab56390d07f4980cef0fe78669f59207",
        "B4_v211": "0316ed3ae469fe4d7c07c44668940d2ad13bc4601339ce704c6ce860ee0b41c6",
        "matched_authority_B0": "f8d0924306b18d417fed459ec917532805eae818034674b1707abe7374723d23"
      }
    },
    {
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "seed": 12414,
      "assignments": {
        "Always_B0": "325df9378b88d6351120d6f2952b8b03ee2843a06168f409a31ed777c10d5833",
        "Ungated_A1_v1": "03c81a8efec92b1f98833e4b1865d0e084c916f11dc83973ed9909f23bdfc523",
        "Ungated_A1_v2": "9c3359ed85c62bd50ef04f1f094829e9e96ff82a7e8d4a40e4c65b0e8c342eb9",
        "A0_B4_Fair": "ac4d170d2e0985bb85903ca62774c183b0ff0e58873a6630e2aa0939b4d7e9aa",
        "Frozen_Selector": "1cb804aec1f6de4d33319d0dc6089830afa4e379e34743efb951ca2a82e9a1e3",
        "matched_dispatch_A0": "ac4d170d2e0985bb85903ca62774c183b0ff0e58873a6630e2aa0939b4d7e9aa",
        "B4_v211": "9befa9b46ffa3736ac62deaa98a85a29c12143869b4b71a2193a4df768431822",
        "matched_authority_B0": "f8e90fc111f14e0a048c4a7c2fd19b2174a07c535e9f5b9f06136a0f71dbb87b"
      }
    }
  ],
  "assignments": [
    {
      "id": "e2c3562fb76937f83a6022cccb250498f5de76d1a69360d5119c84ecdcb05ac2",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "07d6eced0883946d61e9f4aa521e9ae0fb155b82d9a4eff6c1f2a324a4c1023d",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "5b0c02aec977ededa5353dc2cac7f254105efda8dfec80ec7a7cc7e4c4b7b125",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9a62c15f142ca7425c557daa5163e96d6c9073586d5ef3800ee204c9998dc752",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9925dca1712bb6ada88e3bc5e02a93b0bb212f4cb239f6d8fc501b95662c7abb",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "50402d9322003c1405a76885e581d2781c5f6c0623151436ed9aa4ef17eee1f3",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e487df92eb023f0b16edfc9cc3cf367c84949c1649be7f28f3b5c9381dca3d82",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ba162ae405ab4a07353c7b268b617c7130fbeb16cccbe1229e55a220a68cd770",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "acaba154cd0e89c1b4c2da20deb504aae506ced77f079d4956e1aa72b9f25fd6",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "8b4c59116cfa177c8a921fe8a220e0056336ef4ac35b911735bf69284fcb3dea",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ab2bba81fe08ce8dfc616e581b7a5f7c822704cf9157c8f566148198607a3590",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "84d7088d1945b67e9707a6e9727c88e9a7947e1070a86a2072fe3ce6ada1cb5d",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "3a7edf781dd80f919546cdc627dc99cc51b1694dc4afe9e78210f80775ac9ba6",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "0058f52c861db20c699fbbcea2d630be66b5ad97014dc55936a0fca03ebf7d57",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4b2d93c1596c18a3dd32bdacda948d4bb71305c2716fa81fdf41da578584b5e0",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4c2e622ee460b0ae3cb74fdff5dcd3aa03296e1ec5186ead2501ca1e87b06432",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "13218e53df177f4a18706c62a91995efd1f98e9711c40a5d8776a7f0ec851451",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "491afd70e44f5a2289e69dc4d17f42c77c6cf9ea36536826e6695473c10d1bd4",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "3956cf8b877b83b3d2f6415e5d5de9a17cb4c20df18307cb6bf0dcb6f00acd1e",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a47ddb2c2c83a59490bb4fb1a1707f8f85b42698a3cc76b60b51d65970239169",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "c544694cf519e11afd2519d4cd53453195c31c9cbeac765c0f1f78b9b1887efb",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "c0df1e978e80362f5ed9375f0c4cbd6c175d522165ee60e0fa80ffdc38b7aded",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "8da067732130a3477e66569c639b39dd6accbf713b22d8d2053460be084719e8",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9be54d6afcd0d2f17b73d60593791f2166a4f8ed7a9b571f2e5d7afed4025e4f",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "c3583cd0ae6e4bd6cee0edb5f3a6a82a4bffb1411e186aca7b9db09810a91bf3",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "12a87292d29cbe5bee23c2920a43c04567767ce917bb49d0b8013aff192a8a0d",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9b54bec50fb377f65d8f7d5367730403599b902f20ce0026d9c769af78928d6e",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "638bf3d8101cc7fac0c8d3f7af399d78a8f83530f6389841c9cc76524ad51969",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "46fa625c099f3b5a732354320a3d02ebe2829550c424781ce6bda0d81d562995",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "58de2f79b3dbd8ea1a9778237cb36ac5639662bb36641f2aaa31f9751591b4d4",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2150eae5106170ebf79fefdcb159263bac91d7b40652bc94a61dd59b60a06821",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "45063e6f373aaf21cde0594df05ebc4abd060f582d0cbea29d285bcf0365daef",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "acdcf639cb9350b6862d00ee25e9a3967b2e9b903431d6848cae9865d5878ac9",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "c74b5e0b1e193db23c891c77abbf2321583a4e7c296c480e3fd9a7d1d830286d",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "8ed6995778e0b15de4fef72e57e0537e140e9e8940d5b47dab5d22a18c9eb987",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "de8275bbf7e21aacc75017667913c0c58ff06fb240756aae8cfe374b3a9473c1",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "6bbdb2f801cce198967c0d10bf228d50a24b349d2c620a883c1e56f00b7b3fb2",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "14336af4bc8e958c01db26ee96750d5e3a20d509d8a6767c6feb3aed6068d56b",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f89cdd5dbece764548597ac19d8d053c1ec75aaf73bae8de96647574ad9d0290",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "8a1b0cb41a782741cf2d52a78214565ccfa70b79070af7856dd0c7617bf270b3",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "480848576e18a4d487a168c0626cc2a9d880db430584b1feaf3f08551c3d72ee",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a2b065314243e52ee77f67ddbacc1109edb69e2e535a152b51ea1f713a8eb831",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9abfc003633a2d04824ea63b5dd7c4323552b9494585fdf79f4c2c4c63ae6195",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "84f5180d69205330b7f651739f8db1f85607e51b16a152c62d2dc022889fd489",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "fb411a09089914c2b4710bc13ba6230802f61e5e2e1d10f5bf48e6d450af34ed",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "027e3c7c25cf546468cf02c2d26da57a4a6d709816b4ebd23de744fb3577e6f4",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "43b1a24eff28c7f34ef044ea9a4558ee3a15a23085ba1e0366a20369f016cc38",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9e9f1914ad1e77f232582a48c0b6f9b4bdc304d49cc5770115e6f8ecf9097ece",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a40273b9b5334ae78c22444d859d3b2fefc5d6048c7c560656eff25f33d894b7",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "23c3cd06d11da4420158643384fd172093ee11fee2c930a6078abe4be4b18e5c",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "b112d920ab1f22c4bf68b5b29df2d2452269977273d577177cb460fdff1b2e2c",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "cb13bc4534d7fd819afe018c82a79ef0522b4ff6ba3fdaa2fd3749482750e153",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "664c6b1911d06aa64bcbfc519cc3168ebb9dd245b4f8f79439f7e1e912ec152b",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "07d6e5d24c66a00c97f0d760cb6d7b4ce6e1a6d515d4c92d58442139e188483c",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "af43a5002c2adb5279681f0c799768fbfcdf378b1026c1c23db0536c1b11384d",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "3f29e55e9855611feafe741ad15e3c0ca9c61bcf98694a94c10c466b2209bf05",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "43c0c4771be292e594938ad53e6f9eae83d09cb482f03e07ea872733e62d3840",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d913cc249fc0f3844ca7d37cee65d9d1e15ce4f1a32b3068a79aa6397a07bf61",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "c4370e2d88992add6d4f20ca7d3e996757e5f67047dc1b3af92f04a5b74af0f6",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "53e41bb23a2d9601024be1e8b3d476fd9081e5ac7a6fc6d76a1ea60435681a11",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "5ee737f93a628b0b6a5962ca7753f687f506cefd808d76a29ddf64f4fb3b713d",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f52d011d1aa12249098517aa3c72605f943f5318794bef42c3784c86952333db",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "b98b875063839ca41b0f0d6a44f93b8efab5e1ceaf8cc80ca264d8d9ac2d8078",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4f62ed16f6c2ab5d261d1f7510ca9ecb55e93c60a7891fff16cdde85ebe6ead1",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "68128bee4bdc9a0b212cd2a4a1fcdeda5b3b5e4d70eb9b3fd2e9598632e80744",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "896c1d9cbb130feb2b0c630ec7c0df467659bf4c6e1100df93c526ae6c5e250a",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "b9fd2c59a04fc6c465fd8697c95fe0a8fc8b5a773eba84e74ed3c4d62985a77d",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "dfebca0230ac9dbbda84e110f82e686c1c4295d45f57293d113567d9ca1cd9f6",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1511bdf1aaa7b6e4b178b15aeeba6a0440d0cf738ebc5df36a1297afffc57ac6",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "19a82b45a2b05af91223ef153d0f790895c4301056d5a353f35897de53766dbe",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d58bc37b5a69a397d99dd2e18b80d908bce022ad7c2f834e49f6fe1436247a6f",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 3600,
        "shock": "rush_order_insertion",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4acee5599a56b67b1c87af537062cb64c640263727ba9536689bd3b0fd98eada"
    },
    {
      "id": "b12eec7f9c264a4c61e1c778b24bccd68e88dbe867769b9904bbea7353d99f21",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 3600,
        "shock": "rush_order_insertion",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4acee5599a56b67b1c87af537062cb64c640263727ba9536689bd3b0fd98eada"
    },
    {
      "id": "f1a1a68b4e574745f8aa3e54fa8b4c55d6af354b52ac6c086b8779ca15be20eb",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 3600,
        "shock": "rush_order_insertion",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4acee5599a56b67b1c87af537062cb64c640263727ba9536689bd3b0fd98eada"
    },
    {
      "id": "3fb9c188f82999fe813e834c4ee0583e5900a058aa30c3c0ddaefe370731ab62",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 3600,
        "shock": "rush_order_insertion",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4acee5599a56b67b1c87af537062cb64c640263727ba9536689bd3b0fd98eada"
    },
    {
      "id": "d78c655cbc5eab303d1b4370768d8fe1c2a6e7c1862604964afa591cb43b5dec",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 3600,
        "shock": "corridor_blockage_vehicle_delay",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "8b8a39029164dfbe964f3f248ce47e707f37092d7a9c25fc06a02622156d2ac6"
    },
    {
      "id": "753088a048866190e9a77a2c960684a930e81b607d80a684ee992cfb682ebc03",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 3600,
        "shock": "corridor_blockage_vehicle_delay",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "8b8a39029164dfbe964f3f248ce47e707f37092d7a9c25fc06a02622156d2ac6"
    },
    {
      "id": "f239de4c832caee1f7a06740664d12f9d5d2a4ae71c59bc2cc1686c012627607",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 3600,
        "shock": "corridor_blockage_vehicle_delay",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "8b8a39029164dfbe964f3f248ce47e707f37092d7a9c25fc06a02622156d2ac6"
    },
    {
      "id": "f21715c5f73bae4fef73a692ac0e16aacccc50774841898382b1974c8e933bff",
      "case": {
        "scenario_id": "railway03_slp",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 3600,
        "shock": "corridor_blockage_vehicle_delay",
        "cell": "saturated",
        "physical_feedback": true,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "8b8a39029164dfbe964f3f248ce47e707f37092d7a9c25fc06a02622156d2ac6"
    },
    {
      "id": "0b91c79a1befebd61da1e60981c551a013f1fa54ad9e2780d5b7b518a470483c",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "695f7d48deaa1435c4375177ba774d64503065cfa91e7f639844883ed00499a6",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "61fa7cbdd7a20cf9eb3b2bf7343a8f1b230cc93bf4bced08594429366e0d2056",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1677338a75f0225a0184d864dd58eec90e67c08cc5764f77965786b98abdcb6b",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "7b9fea5852e53ab67f8c8d819ffd8ea13640c4300c64a206d4b7175d8e152e44",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "6c168fda095b8ad4e97ed57e52b5fd6ff68be010f6c893d58690ecd281fd0308",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1357726c22938bf88e88bb18f3a72f19ba41c392029223d362404c6adcbf8eba",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "3cbe66e299c47efb03b58b62bfd5dec99b57170f284a3801cec20c53caa48447",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "11790d0637ba782249584b2b228a7a7b8ce95e195bd5d14e00a4bb4c6ebe5e61",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "96ca5e826c9fec185e8bb8a9c4e55cfa9e40f9139af5c1064b19058964ba05ef",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "82bed376ff1feb035e91252ad2106a2286d4843f33b14dd32c7aed007f9912e6",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "5b7dbc30bd64fa7b86001ce08cc72d8256061eb2e518747d3b6f7c4582d76d0a",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "aae51b68b68d90b348dd7b9cdc972ec239a5ee27f510dc26630a86f352e46e83",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "5b64c972df1861030cd8ff52d296dfbfdce2e615b4f99c8143c05f33ba651dac",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9588fb24abe8eda3fce3e7baadb561ee0a0ece13ac557e772cced859918a28ec",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "c740453dad5e8399cd7d87f882f72284a360b9880fc35674e81fb5f4bd9a4ac4",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "fe65f853c4f333db9f6c8c02731a72081902d373d10f4d418b8c4c894714beeb",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "7acb706d79a252b037558bcdac2e43e43aa1caef073102815e6e3f78c281ddcd",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ca7169989439739d19952a597d1facb8a4e5a86cbfa369b994a2fb447bb56451",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ca54749a6aff9871b7b9e79971435ddd7d07b2f9889ad8c936d55eb31b252ebb",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1805ed98688b6c18d795c8282c0ebfa6b79cad79158d343688ad585ebf333330",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "aaea80c0901539ba751bcf5dd874d6989cd5db956440e844b9f9dbe5ab426079",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "95053d1190c8dc03d78e2624d10cb2afa9218fe1cda5df5c57b9944fb4b68b05",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "0c4631f99202309025c68cbebbcf69167052491c59f05e352ab4f7b1692b0250",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ecac2bf550b2949884d17561c4bc9d92955a4775290dc4af9ac41fadf170b9d0",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1388020249aafe9d422c6fcd554df7435953adcfac0bc701a7da20ec98dd0248",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2868d52e2730d145bb9de76e03703b262e390a2b283856b4d62fb8c6d3821d8f",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "95e1960a6d4f92162a2561ea3b08744c79b548fee6b1214b2e5c5589dacac682",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "781adaaa15292b653f0625f916ba5044b969c91157e95e07c70fe1138a489180",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "86f915125f022cfaa71db621127b4b7c7ccbd4733473fae5a5977850ff9fd259",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a84b49303dfc1fbd4064e05dbdbdc2dd297fde961c4da655b3c3207e320c5ac0",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "67fd91971df83164ef8405cabee954e88c5bd8f29e64d842248a82b2121fe986",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9dea28528c195b8abc96a334798a16d7784a4ec4b9a032b1d3f8017e0192296d",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "3af8202daadd80485f72f82632eb7c2fc4cbac01ff2db314e8756af6fc506a5c",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "392167754d275d489d0d453e2028f4f294ca7e018e6bb9b40fcd4eb5d3425908",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "7f17f1d2c6fea76db1d5e4684c79908acd91010c6dacbb4a00445c8e020926f8",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "87ac1178beff4ff87db056b1169d274ce357d6b12e9318ee481928556226ef93",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "23d54e350f36d70809e765b737f078717d2d5f241c2a18c1a7be5dee73aaf76b",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "561ef81f729a108dbca8bf9d4475bc2abb00447045954993d03ad16a0c6df3e4",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "97be297507913166f0de08d47ba51a325bd509b03cc76dad432139fc43351f15",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2ee987260cc81b5f34845bd8d9e9921118e1b0ebcb610dcbdc0902b555c647dc",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2433bec27d13c7a7402d29f0409d545463ef6494dc447357436ff6bda96170c5",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "51336a1c3c6f34ea83e959f5c0ac6fe15146a1f9edc1ae8de4b078a038e3b9b2",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d206c1156a17664ce4374e73e1fd1519a16ce759bb31792896ae3a0dc4dc5476",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ed5bcd01ff035342021d262a50a47125bfbb98853a9dd1255972e00e0a42364b",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "002838fa52a3f6385872c5104de70d5e7414b169e97f413dcb221358ad5d00c6",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "fc447702f17b66e5c7ddfcf6c0eebffe1e54c4885c146e97a7b21200a32b2c1c",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9540cf73cf55b60d2fd4b12218e348a11bd271aa7c2d234642475b81126401af",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "7296ad98cadb5db9ba887a7cc57a527b497068dd726982239771c1208c83d568",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ac05b4d3c2791883ed526adb2745a42dee0a06fbb3a60c1f8b38a2402323451d",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "39978f639ca63837152c81ae090ced60068cced5cb7df81d98527e32dea302c5",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2a66045af0cdaa6377a745b2f8f0dec07233ece832571d9ad95f3180ba6e3314",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e4e0aaf5608318eddd8b6eeedcd9704a1a3e1e4613944901dcdf00d2fb1ffaee",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ceb038f16a5a69b9a582c21c0a1c75207baef0607f47f3565230a4b89e6d1b66",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "dc796a8c653a31ea442959968fba55f79cfd4c14ac21bdd6ee01fdf3f745e43a",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "da8bf9c27d9a82e9072d17e99c2b97ac9872bd8a22f500b2692519a38905bd6e",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d1a020fa9488add4e2b3635a880669074498e42775b69cd8df016ee6c95629db",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "6af0a60d301abc33ccb23b99e3f6a80378010b48a8cd988f6766235af7432c47",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4ebc8c0a63ae8a41aab92f92aa18fee4671a98789c82115b47d66bd39f6b9534",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "0be18ec99c2d21fe2832b889e7fdb45ad73003c48eafec2cced3c67c18a516f5",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "98e65aa442e85bfb7022f1aee61dbd485387d7574d881304e8939cdd0710e8d0",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "02b20b275f58e66ccd9568dd30dea4623aba7cbb1de2e48c9f7bf75aa5fe85fd",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "91826864d28f79afcf2f7c9b3f1672bc7f10fd61e34beae4e17738b7a445b268",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "5d0fc3a7eaf1f8fc7b4c737b3b05f759ccdf2cc24dec6a86787be1097ca12db1",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "0c19fd06a84f7e11a3222e4544bfc5266c60ad9ac7e27755a28ebf984febf56d",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ef67b8b042821847abf1c5b903726942c7d2ef474c01c90d23ba1d304d183d1f",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1217715da3a1e49c2a99a3a9a7b7e3b674bcb32e56705d2af884c6855bba574c",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "b6f3d85f55ce36bf3d184b1e9526c59fecdf87c0047fbf20d10d51b6726a13af",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "bcc730e57a4c1d78a2b913a7dc50f818a530d6e8bcd268d97e53934ac1d9cd95",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "73ead801172866b182442cce8433c139b5b6e5c271ffcdb2d0d0949c8e16bb89",
      "case": {
        "scenario_id": "MAP01_v2",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "dafbc41c7b65f6d662536767cfba8a433364f4eee6a895fa73caaf647a34ff44",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9befbe2d6349fc47073a0c80858f2b6fe5e7e4b761703f8d32996f178694015d",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2d15822c0085534f9cfdff74738c4631afc9dcb4c3ba2fb6cb1a8ea966c413bc",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e0701c9b449d5acac00cd55e4b4eef9bbd71603fe906220915d273b5954c3a5a",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4e782e85bc583e9f85668bb161ba97a89dc09d8dc9e549a10bc62c9c1c74f8a3",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "3b5e530b2a5b4906a020db35a907e0607efcf740b31a91eccbbcd3d50b477857",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4b56d49ddca7709cc21dfde3b4bbccb92aa0b7e88880e462b9a6851e11ec7965",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4fd6bec3955fe02514f4df4d5bb2394d1c4d4d540f0dc085cd65ef7fff4a2d09",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "13ed2ea0cfd479fed95c2140f62976d8e5806582b942ffe080b4597870eab8d4",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "209d11c0d8ca87f38d6e5402c92231ea2badf61a2e3f56cb63fabee6775de992",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "0356947334c85338351c1391a4783ac5cea1893a6b3530fb9de04a7b25746759",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "561942f8a57325f05649b246a56bc6844dfc64a0aad28e2300c7cbc1270538f0",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f136968a0c87f96dbeb1142b42e8186a0d9c70ad7e8683ccd82d7ce015eb499c",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "42829597af203c0f58f119795677bf5381487bf11f44025b6ca563b99814807d",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "315028d2804412a2a4c69215beb898f9d336ba42a37c932d3874e7563563e923",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4af9ca7ad117fffd2cb13082c0fd61870bb5dfdb383c3e5d592a6ebc5812040a",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "724a85e6e63ac1fbffc01019d136d1eba8093bf3c3f7f5a4b42e116513e0f8b8",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "7951e2360971ce761cec8a73630d7819214bc68c62bb14187c145ec0b0eb0007",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "fd00fed6cebb2147b048dadfde40f21b87e59bd2976a06245ab62f189f3bef4e",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "7bbf4bbfc28fb6f8b8bf7001f42ef9b2dbf7a4409fc8c8e3a91fc62a08775782",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f523c50db37d4553b6611d2d4a2ede0b2d0f5ef922b344ad6e6ff36961721237",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "6f27864537c7b51e49e8a3b4365eb3ea9829411a45cca648e241d3c7092d1c33",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "708e0a0a4606d30df112918caaafa42899014b8c51a8ee4c23ed0dab543dd7d4",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "64e992ff1a2c8b14578e40edf78fb5c26467a4ca8eed770348486dc703eebdf7",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d5600ba16fab789c30b536eb2e3d4ddb352aec90ec6ebc45f6c70b45f1b0a68a",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "b61de76817b6db1a4acd28ead506b3249e1f14cac44cd1cd3bab06c73a8a67ab",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "b3a83a6b285c531141db79b97db8e066268ae4c87d26eb7ecf8a3d53fae2c645",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f14689d42aef6151f6826435360d1b9e942a23b999ce308eb69625ba052d74b2",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "6effea6f583060401342b7300ce110c7f0306b5441f2e3de17315fdaabf6b621",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "5be05c929acb803e6a7c05d92e43c7a58434ce0b2fb7cf6276e5c5ffdcf87efb",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4a0be438504ebbdad90864d0c94b323b448b20aff1d035c0bb2af392def5689d",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "c6c7f9508cfe5f600f0234172bd372ad28f7bcd630a492e6c2fb9cce783be448",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f63d42bf5b25c5978f9c0886fa571927c59e754404cc1e0d5ca146784f536dde",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e457d87dc1244905ca0e42e4b8025f9e2fc1fbd305c13cc52a999545ede073d7",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "556bb3e5ba8d9669f6c25101572faa0ef158a853f1e68949dc8a323de6c990cc",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f99242ab5a1c9ec561078cccf3f3218695e7c08c8dc7aed5dfb970d57e2fa6c6",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ddc712cdc523280b09da13d4c043f9162988ed42f5a00655bf426db1f0f7f237",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e9ff23911d49215bbb571b55ed37a4c12a6cd1b3d374df461c130b343baa654a",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "6fb4bad4d61a70e11573c92291ab8d99b536510f1a05926df7c2ad328eadd480",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "913120047029785190e01ac13ce462e2d20cd66b31a48725e96d814f294ed3a9",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1829b311f4a56027be9fc95c032392b6f10132430770974cfee2c76d59eafcd4",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "eaacdb09c6a4ae2e056bfe21bd8c5167c794ca1f261cb4f9e76284056a4b9aea",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d0b070495566103ff9405612183f961ffe5fbcd30bd7addc2f453afb410e9f29",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "082d376732a2f37b42e8f94bfca8ee7df35bcb9970e81a657d2498b93a9dd067",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "351e63dbddfd2f2f2fc2112228f6eba106a9056b476c544db90e993769679559",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4da4033f94f5209dce84edc6448e52f519828f6417b1a7f509b6e7691a546d38",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "63986503c95adc101e3be8a05ceecc96b3a0ef0d4cd758815ceca78f1a409b1b",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "24a3fb188f80af77b6c3921ec3eea305e4ec63fac330450da1dba2818dda6196",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d7e5f39f4088944fe8fb258ad6edef298fd4395b06c7979be873722babb5c5fe",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f4945f3901f28f89d9c36d72029e70fdbeb276494f17fe1fec901d8acbf5aa72",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "59732d5f529272376b1511ec3e42a170a9c66a576c06e72420d50dc77127a390",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "41dcde14bb21deb4b98bd93b2737669f59019f590c7f34a03e10b4d2913d8c9f",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9c39d07a58db564912c48079113dc4c38bbd21fbd9f7dbeb1d1fe611edf0892d",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2308a95d33d2ff059393a91b1352cd5d4c19b90a8877086b2f0d19d87cc3cf2d",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "7f17899b1f64c9f651d8a9c04c0fa6d5a4890a761fb8680afb86aee51aef03df",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "06c0d00ac707aef92eb86143992830d75a0f58b0485febe39d7a31a21216f922",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "02544b31d8b4f00748cc9ea6e3a2e449abe4fd37e5cd1664e41a16a8b72bd9cc",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "5dafd95a818f0a1f74c926a5a0c5dd9e5c25f81e408b1e937aff7a830ef00d00",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a969300edc4c3e85744af8dc31d5ec6864908e8d88f4fba9d15b145a729675fe",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "0c75c7a27d65cbfecca5ab3c85a5bd56f76f9a711539fcddb15052271853b2e5",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4fc7b37ee9a34056be3a03a04c1a4ec543da85c89f5482c8ea871b3262a44b42",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "6964d274131efa59dbcec7d96dc90105a18d9836833b1ee9a46ed03159d8c2f6",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "23425cae9f73102921ee50b4631d6b74538d9dc2070c9ff67a856b919e0c1693",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "70f2df367d57d2862ca453f16b472b7ed8918a562c7cb491da451be337c98930",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "6fccbd2956a3ba7d36869715270715ac6751a4f3cdd76ff0ae43d365f3e5ac02",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "3a2505a77b99e5593af19a82d2909b0537e4e794b1566a20dfd4ced26b98a0bb",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "46d969c4dab906b3f65556d1ceafc698813b5215b3acafb1c969d936afecbcd3",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "3beed5c72ae2645fd3af19eaaa295bad639b30a158e4011ecf2f342b2c73429d",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "40b04f9345a72bd355231b0aec6027b2adf0306937bdf7127fa70e55559738d7",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "08e5746fbc1ce462d9d6d0ed4825fa5032235fae59c78eb481af77fa8e542b8c",
      "case": {
        "scenario_id": "Workshop-B",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "fe9416a8887e940a155ae74cd1dae95ff51e9576ce4a4ff60c65b239fb04c5d2",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "aacc7986b9d8019f414665fedbd01c0f36c5ad7e2d7dc837e43272ab0edd7d50",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "7b5147833558e9a3907f037d2bdc375a44e8404e5a0fda822172bf953b5db9c1",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f01a143a69346b5513fe587dafaabc08b19280582ddd0379e8146cd61c0b7c1b",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "dc507c4e51ca0463aa93b4288ae04e35bab656d093a917f452d8da2f0ee4f15b",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d710f0db85515692b4dd7e41cb4d93a53425e0e5d1927a3b26039feda2b5924c",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a2fb0c07adf07859da0fc9b8bd356329093ed025ed98b5f42bba91c916a8124f",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ab220848f7ee78a7470b460d90da12967472e2d956795512759aaeb0ad60164f",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f2bc005131331c8e15aba6c50e8c4ac2487f04337957a422eda5cb8482806f2c",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "bc4eeba103c6034894cce15f57739bfa4021912be4156471faf847c7f898576d",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ccbb1a2b8a6ccaaeefd71780dc4c566f5001d75cc750c684151f1aaf8850019f",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "3e98dfaeb43891324b4fec0f5124e1b2cc962910d898fbae82f2497e1a7206e9",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "67b10cb13d461bcc0a1589f5ca99a22bda66b2055664899166a2f51ae2b3a87d",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "8bdebdc6b7c9bcaa439962b3d376f18d8d97cd87169f402f32358cb58ab54761",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "277b7f6d3ebc35403afe8280017f842db422911fcc22a254ab386fb486bca736",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "233af2421e20ae9b36dca72bddeddff29f0b584c70d3529b1b749ac7010619b3",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "18eab0f037583d5e61a529a38bbcee8180744759d0961aeb183f9e67f4bfca5e",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e9c2e08725104876cc6279db5fcb223547af92d82a22c84fc921a704721b4b80",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "3d0c3c971a63b617577ee41a76744fd1a01d012161ac67572d4052e74176b1e3",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "7270763946aac805779c96ce42af2901859d89f5fe40b6ad49cf178766cc84d2",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "8233639899006e31f8defecd09113e5695f5f641438cbd9dc63ac9ec2ec67fbb",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "8a59950691282e0aeaf67dbec7fb8124423647f2385f65c9ff293b46bee141a3",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e3e9a9712c899b44e7e44757dc080ffa2839380e6a5f16553538be9c73fb7abf",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4357608edb2ee3aed2fbef6494b439a5b252dd8d6e2b82191e5f50fc6dbd631f",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "0c041fd4f3f31a0049c2d61598396ccce5110c212012cedc874be9c928b28ddf",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "93d9563bbc9d0a83d04014edac77d2e51db858b4a2def0dfaec8e37e1b41f233",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "b286fe6dea79ef9f9465a3328222f2f7b37842d146673ee4c08a92e712709290",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "8af739c5d82fb949047cf8167bc7a9d1dae6c7f3d686f992421b9a5fdcf683cd",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "790be768987f0f1cc16045593bea195c08dba528de078a448c7a498d5eb06363",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "03641a69e0c0030caeed8d0fb3f6d44881d72f1814bd0cb064e33b42a6d73639",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d311bfc5443241c9ba02c1ed091dbd91e1eff0b7998df83c3a8818a7835e3157",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4c95c23b1abf3d0b6da9a457d03f1daf084af1cf500d161bf10b3bc73bd49378",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e25c6c3c243bcaf20057c0ed6e8850ded45f8732a2b6f6ee16c7ac47e226d7b7",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "c2713d3ce542b3a85b8b208f8a9b6853b36a9ed8213618c29ff4c5c427b3c694",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2fa7dd5a42960ed30e11e91175f5cac2fd4c6ab5743b2795626f9102f65091da",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4dfc4927c650901eba5f970ede4123a2cf100e1bcae23c5414f70adb6da08491",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "38a8780ec7efd2a99e29b4a69fef91713b8036072047751950aa9c2984b02fe7",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2b4b045410396138f9c48fbf09a0f306ed5ae944806e09af826240b27d2f43ab",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2ebc86d07673cb492578a5b921b8cec2c35b02ffe7667dc6d5c76e81e5bbeaed",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "916c63a88b7a8978f1a30994176f8b84c1618c345ba847c59bc74a7136f48931",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "07a71800bc610ac104b2d66a04baaf24ec586c5ce8d9dff8c45990d89ca82834",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "6c90d508e1c7dfac8c311ce2a2b7508afa9eca3a82237fe4866d62c346e4b3b1",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1a99bb92a890f7598e3084fe485f92ed8d6a9b63f264caafefa2d80b8b159a5f",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "3280bc8aea269f0ec890e4e0f1ae5b03c83b87e21ae3864e6cb5d69a265fe7b9",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "645c9ba8ef53a0a3835495b6aa993c091b0b78875d10d8d45be2707a6e378e1d",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "dc832e361b60a422b5b1108652cad4b6f2951a9e16db7fa54d12736d4e369800",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "578c85721f7fc9ded8d05b29871a988deb03a5fff873218692e66b4ae9f1505f",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ab825289923a0383df003f43f4f6b1631ff3c8475f626c70fd6ae490554d22e6",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "749336eb3a86e3b837a50f441dfc28008b58e4390433b785794cfbe49348a121",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a1d323426a8a9fa41dd2e4ab6276b3acb8c1b5bc4f25d01c1e28e13be9c60510",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "784ce1cf2eced95a4eac5561b10601b47114470f831dadb25f4ae5a48bf8973f",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "982f8d7bea2f177bef223c30a2ad2d816e97d3e03ab54ca2b9bdc5039a863ae5",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e663acc8d442f5041e83945f645d0c5149884351b8cde21b9a48875dd71b5293",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1863941ab369c89c97f0d41e1397b079220b09c0107157ef6581ad48a3393ccb",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9ba16df4263af1cd2807d31c450c14692a4e68bda851246a905cf409da6cdab4",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d7f54b99b5a1540f396c1b2abb6eb97eb9f4a897a90585118b125867092d53b2",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "6dc342f7d8f54f9f23f79d0a77a6622534fc41ff6a9cddf633a62414b0b257e1",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "93affe7783356e4290d8f349d6c6c3ee6cc816159dc719721807601be3867cee",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "69f42d2c3ba916f9b20e9b951474f661eff95488db7c96c1d071b4683d355e4a",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "41b4b09c1883ff9e8da9401c816818e928ee0aa20399d6eaa6bd6e75992c8840",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "92ea365b040696215a11348dcd9148f97b5c22a99956583f80a8272bef05aec8",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ebcf38dc4feb35284736dae99bbb9621dcc73c6513082bdf701075500fdb13f9",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "426e4b2b53bdea1f0897a0daf22ebe865d6f8df20ddf180e7e32c22d5e5d4c4d",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4a1599e375fec00c4f0a6490ea48ed0f3cf6c182caa22cffad5198c83a3e066d",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e04f3b4054b638d5d109e6a8e3c2bb4e573c493746842786fd209b83eeb66f72",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a37913907a51722f1cede4ff71c4020ba67f9a697e7869aa15eb3178cc1b6d42",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "146fb980e5dc7d3dcb498207115edf9c0b937df4ab26d5d70d7e96d126fc47d4",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ad8fdcac72b0e760fb2456a4a80ac0a513633e1843f224121864cbcbe280ff3b",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "0aa28854185541ab06c53689e4bd7ebb9ba5f058150119c477fa8db1ccc03c69",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "6dd25cb52ee25b607af635b252353c6c0af90a79c2b799f012f5f692bc1f1d93",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "46559228acf8360a4fae908394d50abf17f694b8ea9c016860b01c7681857cb6",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 3600,
        "shock": "rush_order_insertion",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4acee5599a56b67b1c87af537062cb64c640263727ba9536689bd3b0fd98eada"
    },
    {
      "id": "f1560a21fb95881612409f2b7aac9c0b4595518f0185212e68c5c9c48f7aec02",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 3600,
        "shock": "rush_order_insertion",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4acee5599a56b67b1c87af537062cb64c640263727ba9536689bd3b0fd98eada"
    },
    {
      "id": "fb41d5ca2a803a8f76be8a3c015cc7c88bbcb21df1f2164c1cee3ca112b2d9a9",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 3600,
        "shock": "rush_order_insertion",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4acee5599a56b67b1c87af537062cb64c640263727ba9536689bd3b0fd98eada"
    },
    {
      "id": "15a9cdeb334da7fb70c455fbb3b3f43d90c23b27b4f4e7ed1b66b334ed8f86d4",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 3600,
        "shock": "rush_order_insertion",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4acee5599a56b67b1c87af537062cb64c640263727ba9536689bd3b0fd98eada"
    },
    {
      "id": "d34d066ceaf667aac5e45077287a23528d900e5c30e818e3a6580fad992e3deb",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 3600,
        "shock": "corridor_blockage_vehicle_delay",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "8b8a39029164dfbe964f3f248ce47e707f37092d7a9c25fc06a02622156d2ac6"
    },
    {
      "id": "e022215501b14b813bc7dd3a84b23ecf2eb260c90fbf89fe61b730d7efefdddd",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 3600,
        "shock": "corridor_blockage_vehicle_delay",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "8b8a39029164dfbe964f3f248ce47e707f37092d7a9c25fc06a02622156d2ac6"
    },
    {
      "id": "790983330e56bff3c9b14e77dfcae909d096dc1c26a8d4d443f0bebca5662bc5",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 3600,
        "shock": "corridor_blockage_vehicle_delay",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "8b8a39029164dfbe964f3f248ce47e707f37092d7a9c25fc06a02622156d2ac6"
    },
    {
      "id": "bc69aa350554ed200ddb11e54aabdb00c8b148cc0d8d18d5c4974743cefce051",
      "case": {
        "scenario_id": "Workshop-E",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 3600,
        "shock": "corridor_blockage_vehicle_delay",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "8b8a39029164dfbe964f3f248ce47e707f37092d7a9c25fc06a02622156d2ac6"
    },
    {
      "id": "366cbff55e0f36fab5f3537461b3ca3ffa8f16f6bcbf4beb443ab3a1f80a0468",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "068c29409c8629d9e6e5dca897c08e92999133ff8d2394d6600ab22f6d5251a6",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "5931b41542b01cc1954fd48aac6598a8329fc9042e60514ee278c5ed67a881b1",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "531f4d1560f4dee1cf3e2e1bdb49854bf7bfc95ca939958eba1daad95230ffaf",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e1051f85f03b2c1503422bfa6db7c3399030da05f734e0cc09472cd880450dc6",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d79f29dae7c79d20c95874b182dccf4b112ea53fd072c489a41f26d80441d7df",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "c7f76defb0bdc850831508042be6341daa0b4d33ca3cb5bfe64697f88c068266",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "739c6742885aada7f3b795ec2f9eabb4f75b155bdeb4a232d222fe12f96ac993",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "95d7895149dccda96dce39cab3ec1e219a6d75eb395d4527f11992e452a5df52",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e3336af0aae352cb5d705578f30400076ebd6d080ab06682349a5ee3d2b3f837",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2546accc2a1c03ddfeeb47123355f41a3a9bf798271763853da4bca974aca096",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2d423497c52d7f80ad01d9526ea3d0ceda7e350e9f2b62b89685487c3c0f4989",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "0513b4730041cd3c2a857b77c2db6a1237f66977563b07e5d5e96cf4dd16d416",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1fb7c646a31d685121d9db568c5cef477588a94fc136ccbffd1897579869b966",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "8e30b408e1509e338779c32fa6f669b61380e061ddfdb12730989b4571af0a47",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "defa05bdbea4a75f3fe8d11bae7c16b6a16866d314480e70f94ef2c2175adfb5",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f5ad61910b1e884e892aaec33bcabb8150eceef08a5b4b26948364b4fdee2c0d",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d165a0d92bb89bc264ccd8ab26f2f9d554886698a304c8bfad871ab39006fd6e",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "c86a0c158b9c3ce9c09510552fa5cf17ab2ac2ab38eb17cd32cafafa93f730bd",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "fa44b76b8ff2228beae84e94294862d39eca6cfc91cbf206b0e451d7ba15ecdd",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "12e8c2a2464b061cfb526bee7fb98e025b38d8875e4825359fa0c898544510e2",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "70d8e5beccd8ee82c3a9e7fa94172c5d4f02c3f5c0b734eda5023e7782e0d928",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "172dbcc780e6cc861e9f5354731e90a19eab49690600e305f08c6dd0760d5c86",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a39fac9ee39d913dbf62eafb21deedac74cd15f8e9709c4bbdadbd4632afb77c",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9a4172cec7fbbff57df3129eeec1041cdb2d72f084d3e5f25da340d8af4cf480",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9f7f4081ff270c85ab77b68b55c96c87f5028cf39bae5abec770d7bf35264435",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "8ef2bbf1ffd444b888834733ce2448eeb99b24d5cfaa08aca8dfbf6edd57303e",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2a7652074900376825322bbf8fe0ae505160039c934e197a730dd4d242dcacdf",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "7791e65ad745aac8a03be92530e4356926ba0755ac58aa87c4af3736774f232c",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f6fb8aa5cd6bce5a6dfefbf7f0118e1fb651d9fd2b24c31df1f7b8449d42e346",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9e06fefd6596d4c2a7824672c27bc47b023654415e0a292f64f3728e0fd107a0",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e5cfbbcefb8261aa2507d85212a070e73e7fb82c9dd7331d85e5c0236d5b5379",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "022fe9d16acae67df99451046f031c6ff144c8cbb9ee0e58625689a2295c960b",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1f242eaf07dfaf123264fa3dcdb40c5ecc291a28484d061742e130a691568e2a",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a7f8cd2c0b3bf001cd344d10412faa6d63e57405b6692bec381610e4e3d52291",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "14b4935a5e1c89ee2fe4c2021b85fe5219de38789a58c7a530abe292c75c0f5c",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "6f818bda902eb54815af31e192afe5a4c76321fb5e5741829f064a2d67afbc5f",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a9f9564b004c515dacd0ba1a51fa6fad4f92729dc92be52cd58b79134276b24f",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "13d3bcbb6fe6f74367ba39a1c53d6cde4f5157409d11e76d2a82c315ae70f7ec",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "221dc7c498efcd059ca7dc562f5fcb44d81ad604e786a5f8ef94034e1d0ab816",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "58675269e2daf8b0a98368bbe84e86c45419a0e4da505d713a06495e5381b9a9",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e3467b561d6b3908a6ba32a66b8efd2b53be69773172cf4be7e19b9e67921359",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "325a92b976f42b9392e07a5c82a890c17124607f0ba2ce80221e30b9cbc9b3ca",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "5a3f678371b1094954d45d7a3036dce816ccf7956cbbef277bbf0711335f2e25",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f0427f48af8edc44b0064d19881e347e6cda4d7389554e010e31d2de2a22adbd",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "6707597442352fab27d4f73ebf06e85510164969b8d83848fee11c08210e9c17",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "18867d263817115812a3540f07364ee87b839c37d8db29baf395ffdfb2a123e4",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "676edcc30078be202a527115f982e2425a18ba2dbd8d91133787164be5024eaa",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ee794b0358b4ed826479ee19d89ff813903230ff9058aa960afe872d5884230b",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "b568378f54996f36cacd631ca3bd8ebd353f3a7ad004eedcc1037132d57fda63",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4f973f17f622971401ffd1fd38a24ff72d626968138349ddfc1d53fc719c245b",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "fabec39005bd9d154a27edb22921cb5b97714bf810c4ca524982a88252839374",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "71467c9c1e5865d6f8c51430261e64f05228705a764adbda4f206f86c3cb6879",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "81ca3c2c789300f2db31336b0943ed1faa906a313cf22b28de6339b12461a719",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "352f5cb535a726705a8acc4583197640494fbdeddde276887ac9a41be3f1a2c0",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1b1b78bcf22b7be0c904ef1c43d89e979f5d5ad261f9f7dcd0bf879ab921982e",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a927a7d5fd3bff7b0f4fdf8ab59a6278c30a5bc9523807cb06a003ba678f0fb5",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "be957bb5c673532e188d70b855df91a5e01cbf6bea8f2f1a2012745b38351f75",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "7c88ca5534627bf89f0c0b5d5598c59c9cad85f4b006bdef26af8fdd7d9dae98",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "89d371e61475d1261aacf79ed5309a230982e3d124d5feb7b70c82944166cf5b",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d549af1e7b70ea15325355f5d2ac279564a2b3dd737d2048b1d283ea757b3584",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "6be6b927984f0975e38b8027109af04996173c76ea1f2e58d60fb35b50988d33",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "836716f331a4fdbfe6b805abe6766d96be63e3da0bccb1b36b8cbe2da1003143",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4311312c1b0cbfce39ce5e8f76ccd4992f0d1e6490ca4244652d934e0aabb065",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "0cb592e1ef1d5285afa06e9880ccdcce345d0f13f3fec0ec3a0b1f34c3ae6853",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4d798157729bfdbad58c5073a5c6130e59cc4aea02c57e990c024e071945c1f8",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "fbc71db5d504f3dc43b4e0391708a104e1635bbfa5af55b83bfed7aa706567ff",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "fcf70292c5c5caba6f77fb2522717363cb106a7c2e2879ed63fd053fb16e4fca",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "6665d0c23b6090bc2beee761579d3ac0ad7b85a7ff581e015b3210823be22703",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1b9cc4dca2a2c64c53a105f2de917e4db7106cc66ee4694b86158ab22b2f1bae",
      "case": {
        "scenario_id": "Workshop-F",
        "fleet": 20,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "dd1a843c4fe0f167160929caf4a7c05c717a01ff79adcc45ff64a0a4c5021ba7",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "88b1876e9a2b689dfa9e4c93cdbe59f7a581f4d4b77402fb76a36f3602d840df",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "94112e797a52538063eaf8774acdc23c9a3a38ca4eb274784910a520295294e4",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "fecf01993e720040397474fc476654447ace093ba2bfba07468a4ee00c66e4f4",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "8b25e70d7b903c25d5a764a0951b184387969aa28b7e2cbe47aa47cffba4f99f",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "cfe9d0b702d0a6e5d769d5b614fbbc717c41c89377e1eafbee66e8604623c4fb",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "cca48131574dea0c6ab2b5bf189ed2270b25ef66a9175e23126fc95407a79196",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f6c9b8ea735354f4646903658ff3b958eabfe65205f08990fa546803164e5d02",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "34dfeec43a57f3922383556b064aad3ea961b21bfc5fb5d4322e631a42e696fd",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e0c80533ab476176b6a2cc22d633934a55562294a1bfb666bf740d08b42236f7",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "fa08da37f2517feeaa733d2e21361380266af8ecebb655d4862004a9a0ee0824",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1257f21b5297beff3cb92008448b2fdf8c7e68a69c67f9e0600e98629f386462",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9feba910ae99902064aaa4fa9fb2defcb4745871dd64d67244ec4ee53d316113",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "5158e64fbebee3b3a02606490752ce96454ed82fa07ed1aa2ba7d859231d5497",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "20cb11169ba0ee22942d1390f87a9011681005de605c156b339d7418683b15ca",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "312f61fc65be79ed415d94acdb97e5f03eb8eff1c1ee920c981b63b0afc576b7",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "88de2fa4fb5cce7c0981c08a599a53a74c9133320ee203738f0b1a9e2041112d",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1809fb14cc790073d6d799bfd86d1327cc27e778255944d8b4e1a556191f4301",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "00080fdce795545f8f53aee37fb4cc0d8155477a7182bfbe134e7492e7c718d6",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "3b684266b7e0a76bfd3d67c64994f003248a3b7bf307adf285081b1bd13fda35",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "3630328e4ae309a61df6d716fd61d5fb4b9e7bd0314e4be99826209e4178400a",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e58eccbc047f713a16b32031c69b88ed6eebad5ac88d2c65fe866fb80ee62f6b",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2a7d5a5f57bef39145b7309a47213773de990c70e849c2c1a61e78b2b36ec96c",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "cebc08eb19ec2378ad660c7dce1a0f65c038ff8278f523524304a55ea34396a5",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "43a41da570279fa9c527ab48a004d92031cf2b3e953c5afc66b6c794ece88586",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "db4f34671a821108c47a11096975ca721fe7267dc5b42682e78d43e22cd9cb84",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f830c8bb10cc5461ee7f47d999c723e68956395a1180df3b3144190e9d10ef6e",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f70358cd7da54b9918e5956f21ab381763e2a3ea3c5da1f81888ae1c83945394",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "c97105c4282e7e7ee1731f1c5b9ff32c4cd8d77a11330fe07ac4db0ca5aaeb00",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1763ee8911cce0ecd1d14f9f087a44591f93910c9818271e74f74ac5b28d7e3b",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4b17e21ebce986206c4197b299aeeae787441478936fcae845eda83cf4d3058e",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ca6967e403e6de1f59c50dfe4ada3e658029455fbf15eeb13b9451bb60fcf4bf",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "cebcf7305ceb9c00c4904f6a093f337c188bb0b1b9e69d6c56b68a3b42d91736",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "cc9263ab6bd498dbac8330838c8ac23819060a8e5fa3cbb28e3ccfb5b1681208",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "18f2c6a2d95fd6fa0508d8d5504a9bd4a59f1fe4fa6e0daf7896beb3043d4ba9",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "5def56fcdf3fd669fd5b1f6f4cb19ad17f9abaeb8ef219f9ba514309611ac678",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "08a393e22d198a2058b5302ea8c1e2dd43de4ddd80a48e0bbe886e7b515ea2a0",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "39e04624b8596287933388b743bb6ee3423919510c353fe58ae1f6abc0600daf",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9633358ec066d15a68a67829c936ae4506c2b448748e2b30a7282967ec780030",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4be8aca5572a924499bc4784478e2bfc6781800177b167b872f4cab2f63bc4d0",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "b3005d8d719714038fabcee0cac666e56927b43a57513a867ca17fe20ce3e7d8",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ccb866d73ed2ff1015bdf0e1a58dfd63587e113eb08040016d4d1c0c3ebdbac9",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "61bfa80b28983b3e2fd2a4943ea458074a291ed4246d5130283a21f8f02c9545",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "55e7407248f560d1ec28abcd4412941ab306a51353d7d74bf5e6fc55c9a2d0cc",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "cc5a6ad5af5d6bdcbebf6f9318889579a11c4d6d7f32ad71b3e3f1f07c3bc2c3",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a7973f7393ee488c29c50d16f56f9e70b60eacef7e8d60fb4fcffb7a6bf9a2ec",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "8801457534efad4841e9e7d82dd15455f19027ef57e89a964d3df405532f150d",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "712c61ff98b6cc749ee72520e380908e0829224e35e1d5292fa5a8728d032edc",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "033e90aaef13784feab242e6769255777c6d1a145f62ff879de2cd08c20456e5",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e6c341cf4ec01917bbf2aec8f49aec8296cd125180c20d7cab9bc62b9a7ff260",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e416d1326a7d50851190a49014cc8130b97798ad3319e3284e486bf28dc7d11f",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "5bb26b51cb9cadbd501d11efd8459b80eb0a3b412d3ab9db85daa269e4aa68d6",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "02e522e5d3386457faa37aa4bbbdf98ad818bffade665bc188701075ad6711bc",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "aa6fdcdefbc5fd2af7980423385261f55a3422d35ff3ddcea7d01d561e06e189",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d6c2831558c80e3e8234b42fc73e56834c11a257605e9f2314d1dbbc78a46a24",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "70cb0be822771af7732cbb1a833896507e356756f24c4aed0f49475a4bb14479",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1eabf22204c1f0cd6762b39aa46a6cc8f7fc3b0172581793727ec27cab03393d",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "883f19ad9f9dc1431cc0827c02437fd57433a038c9fed32ddd9da1e645a7e8da",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "3b161aec3c3fbbc5bb45fefa9958681c68fb21bae13e13bee3e8dec40a5a22b6",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2bce032d8b09958cb8c5978c1ac45c46e6c6f006af734f8b4c3bcb8cf7b8aac9",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d85acb70bac446dc80b6a8748554ab87977b93e64fa4ed425a2e1e30abfb32cb",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "8ae90f575d239526e9feca490dea9664f15c961a18a622c1c0841393d121ce94",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "64af8d870281327e9eabe08887de6dad0910b5c05f6474de60a586553de3d879",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9917a068bc0467fe1d38b1f149eae91fed015cdd86ae4344579ac67acddd3490",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "94058e6cb52f2a42f4466b3c39bf329359a32f6d9530ad2430aa0c923d454e80",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "601e385deff82476045a1d33010c26b5166ffea69bae84c7bcbc829b0d8727b9",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "833191b8838e0e9ef930766fad088a321106b717e0adb43f368a02e69a316bc8",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a552dc0407163816b75386b532db9bab9e07be2a29a7395f0ed51999d0bdde5b",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "da22b44b55d92447341b5781344abb0d3f7df52ebb95cd61d6aa19f2693f081e",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1551bb785e7f2a3d05af9836d832da4a3a565971f693c0c255493f4c534d6c88",
      "case": {
        "scenario_id": "railway01",
        "fleet": 2,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e66f9d2c601ea8df0783c0fb8ad1137f4ee7c2f0e8054a39ebf76992c135505b",
      "case": {
        "scenario_id": "railway02",
        "fleet": 0,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "navigation",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "363f104ea048df3265b5586f2a4a5da199102415bed2916361014064a23f9a65",
      "case": {
        "scenario_id": "railway02",
        "fleet": 0,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "navigation",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f8d6be9395361336eb7393acf9e7b2956d47c9e1045c7236de44488427558ff4",
      "case": {
        "scenario_id": "railway02",
        "fleet": 0,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "navigation",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2eddc29e6f500e76efbc22c0a90bc2ca35e31af0277a1bb6630e2b795f33542d",
      "case": {
        "scenario_id": "railway02",
        "fleet": 0,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "navigation",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "7ecc64be1478349a9cfc2fe98e09673738abab0433083ed2518683cb67f5c53b",
      "case": {
        "scenario_id": "railway02",
        "fleet": 0,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "navigation",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1b723b12ecaf07ba37825f45b21da56786c8adf92258539cfb5e1bff990c5fba",
      "case": {
        "scenario_id": "railway02",
        "fleet": 0,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "navigation",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4892306d3ad7b1a69f896a834b468380aaa7248095270dc8c08c31629b31ba6f",
      "case": {
        "scenario_id": "railway02",
        "fleet": 0,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "navigation",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2b8886f3a5dbf7b6f3f5d328a94f32b87cc898121b6fc8f221391fa4cb135f61",
      "case": {
        "scenario_id": "railway02",
        "fleet": 0,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "navigation",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1d0e9c1c37aa8a7475edbc1056828e4562fcce95790c37f1fbed43e0d2330ab2",
      "case": {
        "scenario_id": "railway02",
        "fleet": 0,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "navigation",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a85112292062390b2191e722858d9a0b44636d1096b2fda7a29199cec2d9584b",
      "case": {
        "scenario_id": "railway02",
        "fleet": 0,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "navigation",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d6a66b009339963f66ca505c2b5cade1b24f4b9a38f83ccf14a785af05c742b7",
      "case": {
        "scenario_id": "railway02",
        "fleet": 0,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "navigation",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "6989665e3cb59cf53cfc140cc52b524d98e76571582783282411ce6f745421b0",
      "case": {
        "scenario_id": "railway02",
        "fleet": 0,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "navigation",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "015a736e1c3aebce359c1f67af2621b3b38b0112a264e91bd0b9660ee939429b",
      "case": {
        "scenario_id": "railway02",
        "fleet": 0,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "navigation",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "069887e9f739d1bf3e01ff721be7d22637a338f958b4399fce300efb0e5e9507",
      "case": {
        "scenario_id": "railway02",
        "fleet": 0,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "navigation",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "7a2a2530a0a82b115076a257d24d2f6bd5a1dc334ed420c338a96f075c5eec6e",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f0ca16c9ddd60f3086b609d8f87f4b499ab169e6415cb1ef36e277c856737464",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "5e720c4f65ca3b206099f4b339262526ea7215719bcfbb83d62cc403265cd813",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9b7074b7c1df4c6d9bfa16b87b6a2113a9f5476922845cea4909a5e327f9fe4a",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "5cf1e7fc5315a207669d2f43b3ab7cbcef8cd0ef9a3d1d961e3b0cb3630ab040",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f43630c9c40e2fd13d7dc5a448857bdd27b64d619e20c966590784b6e6031b3d",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "bbb302cf7af2efbc877561473d3b85e41088f5f2d17c6ea9e743ca99e59df9e4",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "38baf4ca3c01205fdccd44a09136e124efb4b7960e03edcd3116922313a710cd",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ed3671f06635c6f9f8130ffe01b601ef70419ae123fbfd66a8a715a0790779d7",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "da7b0748100f659bfb5bc1a67d749f1b872f7761f978ec54a60bbdd67b96a1e1",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "fe27f06097b40e42f115f95df28cf23c5459153e3cf568503b2118942ce373d6",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "55fe978bef7b1ee49ae2c2f3f77ef91b7deb84a083d5a9248af5d9c2f78afa19",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "214bb575a10ab7a4faec1ef0dfdce59fbfb4a28f9aab0ef1bea63b23bab573d7",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "74055ead6f925d6abb076b799f1d4a368ca9b8d7ec0af109d634e9159075d5d1",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "09c17e3b326fa05d7f8675092f8a48c526393ced1f18c4f883ac6aa48c1e78ce",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "cfa3c414883b684fc593d82da415e8aa96c9df5bc1800f993acaf9f6f18baa7a",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "91cb6f40a38e6a452b70145376f007b17c5912b2e7e6dabac6d8d81c18a46b53",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "802f185a3e9939d5ae91e828197e1fbedee38a718121eff7e59dcc133176f20c",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "695dd7c8c3bcc15c66279698f81b4198137d359d82725739e17bb63a30548df6",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e55c8a10bf621e50d497ea76e8d23693901a9ea9bdbcdb35ace6cf8e08fa0d11",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "461569277290329cb64a20773a3fcc57708f6b7b12a9ffba610268f81b7e045c",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "663fcb52bbdc424d2ecf2e1db7fad7ee12cf8e8e23ae150c13f8436149135c49",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "269771f4ff6a2b57ca16c5f1ef4080e789d30ee2c91593fc8c4c7c7d8d1dea21",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "08242cb0406e913450ad9e90d768129c98e0186ea521973228a002ccd4566e2f",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "af7925c92899412f1da766ddc51feebca285e425200f3287a7c0c8ffc74e770a",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "3266bb194f8fee090efd31f1dff0de8918da4ac8506da9246bf829637323b0fc",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1d16b552ca28618a1e969904087b389cc4444ab552c0a2b4bb5a3cfeb3634851",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9d98753325ca1a7ef6603a0a90a721e565063650021a74285f8f8e518b025657",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d8382986801a9e89f340d19ade6c39198577479060ef02c2bf6a1a79986fc692",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ef806b92bef6322a3eee2d68f692e5fade557bf9970612b1a2fa79daa0fa5689",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "0ccc17d8899acd7f490cecaa3e103bb15d0548be4c61873d38bf55452f3c2eb4",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "42116490c46a3682da19feb75f88a14342c2c225ad009de2031de618f774a2d0",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9a78b9dd3b89ca9284254bf9865528468cff624a6f3382583cabb97ac7e3deb8",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "b2f60b6ab570094923e88a9c9865322d398c0a1660529766b4683f6a6d8c260a",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e9874f523f09110a15b2d9fe5b269fe4c36c8f54da084647fd2e28a976cedb03",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "576daa2e85935aab07c20c6834408c977f97d0a52064358a7d1fcc75dc215f90",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "973c4d43bcce3cedcf7de939fcd047001a7969c1b356427b73388319da72df04",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "5d6c4bcd61199f1ae130329d10073c994ab6f414cafa38cccd85f782f2583654",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9ad1c1a59dae7a68ecb0b28d4da9dbe26ea8cd4393e8f5f21781a5ccf81ccce6",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "b77c7fd5064b8754bb35bc39a85f25c6e917b6aaaa25d3ce2546626cc2ecd433",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "3177340c7610f88737ef701db297024dab0bfef2c909f1239ece090a947ef1eb",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "df371aff9d54b3d5f0e206841a2b6753b027efe59604bad2b86427471ecd65b6",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "6cbb1c57eb23b2a8ed7a7ad196e9e86179950b7a27779f7a289faf99bffe50a9",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4a6a8e96c289486bd05a616eefd61b7a999cb7e1b4a9f39461cba3df0ca541b0",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1efec46f34cd7fc6dd3bade1eaa696076d3987abe03827e13be1205681e26996",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f26b04ea5685712565b6879b5f9d2a6e699bd20dc08cdc165183e20ca94d70fb",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "0fdea2ea893774169ebe81f90a16ec970fc29bb5d30a2c034488798aac27a81a",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "b248d4d31a51511640c8ff12252bfd883109ab13bfda605cc0a918376efa844a",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d649442041612a2382d78bf94aee880e31704a1e84c10daaaf5297c4dbc715e9",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a6e6f8aac9886b876e146920fd937a28f3fef3b0a74f050e90a480d6e57439ce",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "63a62314d9af4ea99931c6bd1e954bfb74b5aa76b90a73b4b3bf88c1403cc2dd",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "8546bdec51f5c9c9ba3572d32e8892e88192cdd75af740dee6350842afa26bdd",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a10af1e4dc6fe76e170ac1bd22877dd79df092f9c3d11078ec8d5c57ea095701",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4c5d508c9adb91e38e79b470e8743978f4456c8408203c82b1639b78711537be",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "74c320954da7219cfd9d6179a3f275ef6f4e480f644a70b3b237edb9a8a191d0",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "39a2a754dc0e8fa265ea74f4cf8a71533a07c821c87f1d75d7e20d121dda62c1",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "819841b7eb5708e7f6e0fe26f34d87ca3a542f7b53181a36bd4427c49730a273",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "78b738e0ad6b4b1f27449ff52047cb403e6a8e3456e840fed6f36dc40e3c3560",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e93a64c34795aa711182e9282072af1f4f98c3a8558c4010b8d3188d0481d6b2",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "6544857dfeb93dfa4c13dbb0a4ba3ae1ee9ddd6f2986f9f2233298548ee78f8c",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "5afd10356dccf2382372c259734e32890aed3dde73f34a686e28f86043a9a577",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "57ecccc700fd101efcd571ba18e680b57f1518e1992176d7182416e61a590556",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "dffc568e0c3c7ba8072853f09f0f99a4bc49b9566bfc823b56ee63414f98ba81",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "bea9e601b28bcb8baffd1509797733430380656c46d2d462a0d23fa960f108ac",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "432c735faf02337d85eab26104b093864ab0932489670c0f706e496a2aa74568",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4d242cc5cbaf4700227fd5c444cf5d6506b59f3f1991228601fc8b287b70963b",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "78f23fe06724de1e91fd828a488953975f017d62e30c81780b90cb2c8f112b16",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "eceae1c81f41db34b1eff87b478e8d31ff49da7af386f7b5ad0fd31c2494ce1e",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "c71a6768d8acef70affdb07f9bd54fbc9384ee48e51ed015cbc1f5725e0e2951",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "efbee417698dc832240e6d70aca07b3e29f3d2dc909dbb609be05a43ad8eb593",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2c08821bd6aa5981ef7a8b5c8dd495ef6d0bd0375ef5126bdf92c944bca3cc60",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12401,
        "horizon_s": 3600,
        "shock": "rush_order_insertion",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4acee5599a56b67b1c87af537062cb64c640263727ba9536689bd3b0fd98eada"
    },
    {
      "id": "9dfc4de49800d9c07b17a5ed73524d2da0503016f72bf2ea5ea9d3834d548cfe",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12401,
        "horizon_s": 3600,
        "shock": "rush_order_insertion",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4acee5599a56b67b1c87af537062cb64c640263727ba9536689bd3b0fd98eada"
    },
    {
      "id": "e7c0fff898ee3626df7afb01393cf74dd63d1eb53c6fd3a79d1c18b5233b02a9",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12402,
        "horizon_s": 3600,
        "shock": "rush_order_insertion",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4acee5599a56b67b1c87af537062cb64c640263727ba9536689bd3b0fd98eada"
    },
    {
      "id": "1672a6a0391506f2a1991628fe0e26fbf7b2940093ef910cf253e32c5d34723c",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12402,
        "horizon_s": 3600,
        "shock": "rush_order_insertion",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4acee5599a56b67b1c87af537062cb64c640263727ba9536689bd3b0fd98eada"
    },
    {
      "id": "7443e2d6686c2fa6b4e36babfb80451b2b4adaeeda98a6a812400a311f1d2c65",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12401,
        "horizon_s": 3600,
        "shock": "corridor_blockage_vehicle_delay",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "8b8a39029164dfbe964f3f248ce47e707f37092d7a9c25fc06a02622156d2ac6"
    },
    {
      "id": "26eb6c5c71208f84d5e0026f3bf845e8e77f7565a9e832fada6bfddbcdc75f15",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12401,
        "horizon_s": 3600,
        "shock": "corridor_blockage_vehicle_delay",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "8b8a39029164dfbe964f3f248ce47e707f37092d7a9c25fc06a02622156d2ac6"
    },
    {
      "id": "2e9f17a7623624715951278f1dfee9001e97fe8c3e356bca7a19b64651db04bd",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12402,
        "horizon_s": 3600,
        "shock": "corridor_blockage_vehicle_delay",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "8b8a39029164dfbe964f3f248ce47e707f37092d7a9c25fc06a02622156d2ac6"
    },
    {
      "id": "d809f2ce0193ee7e7148a6dc8ab91e1bd86ae16be12ec22b0a238b056756f8c3",
      "case": {
        "scenario_id": "unseen_asymmetric_spine",
        "fleet": 16,
        "seed": 12402,
        "horizon_s": 3600,
        "shock": "corridor_blockage_vehicle_delay",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "8b8a39029164dfbe964f3f248ce47e707f37092d7a9c25fc06a02622156d2ac6"
    },
    {
      "id": "4efe39d9730fbf74560bac05519ae8189259d6b7e11ed2a1a142e45f2b226b18",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "20288680705a12b6238cdf54b63ad01b667d0458ef83f790466e0bfab1581378",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1bfdad13ee4018e44bbf7bd1a26e3331e2d116ee0b38087cd10d38a7572e8574",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_e_ne_fwd",
        "e_e_se_fwd",
        "e_me_fwd",
        "e_mn_rev",
        "e_ms_rev",
        "e_mw_fwd",
        "e_n_ne_rev",
        "e_n_nw_rev",
        "e_s_se_rev",
        "e_s_sw_fwd",
        "e_w_nw_fwd",
        "e_w_sw_rev"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "3bd4385b1782eaa094649f705ce7fdf7b45244bd7ca03d25260f94c3b7416d1c",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "dda11fdfadfb2ac72058de6b595d2ad752f10fa44efa1ce18cc741802c4f3584",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "3a36759a8375a186aa560128f18c9e73ca1b5bd8468deca1f05acbd42b6529d0",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "99b6b3ecedf4e1f011da462ec004763e642a7ddb981abee7519e32b61a825630",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "fcfe62363895244006cf343bcc448ef0ca955e05f7a8fab12546dbe1a4b35ac7",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_e_ne_fwd",
        "e_e_se_fwd",
        "e_me_fwd",
        "e_mn_rev",
        "e_ms_rev",
        "e_mw_fwd",
        "e_n_ne_rev",
        "e_n_nw_rev",
        "e_s_se_rev",
        "e_s_sw_fwd",
        "e_w_nw_fwd",
        "e_w_sw_rev"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "069dfd0e9cbaac6299bcd9cec99aa700c085b9fec0b0b3b8336be818fed38ff2",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "8af302d0c7455cfcbcc0d57b9c97ed72744969c2ec084f0afcfafa46cd919743",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "40afacfce4e4eaea6a28c94c8d82a5c6a512a7f37a5f81f036f7bd9437378e4f",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a0446620603a04ec733aeaaca59e6da7d601cdbaa5d29cd4450ee077ee87015c",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "598bc7c1ef46a1579fad53650a027cbd7f4415c3823427354dab99dffb9103e5",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_e_ne_fwd",
        "e_e_se_fwd",
        "e_me_fwd",
        "e_mn_rev",
        "e_ms_rev",
        "e_mw_fwd",
        "e_n_ne_rev",
        "e_n_nw_rev",
        "e_s_se_rev",
        "e_s_sw_fwd",
        "e_w_nw_fwd",
        "e_w_sw_rev"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "93dd416b8e0e1aea75876d1c9b9154cd6c3f4aaa4ee40dc88c875b7d389fb0d9",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "161900a2019e10c7034a2e263aa722b110bfb1f865d02cb117585c958d4cd9c8",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "21764e568203350c71ed791c943214106182b195cac4fdccd2e81e029d4847ff",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "0e3d5685d62f93aace3d9eac453911d7c4bcd87187ee33cc5fa56a3c4443fb82",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "627c460026b632f15a128565d6160ce0fc61271dc462b539f7c2503d8a441d19",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_e_ne_fwd",
        "e_e_se_fwd",
        "e_me_fwd",
        "e_mn_rev",
        "e_ms_rev",
        "e_mw_fwd",
        "e_n_ne_rev",
        "e_n_nw_rev",
        "e_s_se_rev",
        "e_s_sw_fwd",
        "e_w_nw_fwd",
        "e_w_sw_rev"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "cc30f411b623c1307dee4a2837f9e2369b4fe76a07cde887cb064f425075daf4",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d09ae05e4ff75227649a346e31e15b667236234c9ebea47371de411055ae8ef0",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "0c8c5db359889b86b8af8d6763fc9fea0aef021e2a4cf431749da4ee51d03ef0",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "aa160b6e07f1ed76d6402ae212cbb8b95b2175ebbcaad7291e54916d835d3d4f",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "302d6a69c5a9371c140b26316b37958e879c2c47d4d5cb9ea47a2cc26bca8d0f",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_e_ne_fwd",
        "e_e_se_fwd",
        "e_me_fwd",
        "e_mn_rev",
        "e_ms_rev",
        "e_mw_fwd",
        "e_n_ne_rev",
        "e_n_nw_rev",
        "e_s_se_rev",
        "e_s_sw_fwd",
        "e_w_nw_fwd",
        "e_w_sw_rev"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "16116e3b973474c9f40bcc03341664104b63fb561f3e789ce93fed4c647249a1",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "52e3fb07e993afcf13c476b95c081df835dd273788d67d099b59ea164f8ec8d9",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "38c2c4acce36d66dd785e55938db424de5d73f994b0e5c0734f9367ce7df8cf5",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "138a7835f83f6c642881a8ce5554c4c8dd3540dc6855f8269fabd3a38ad6679a",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d906c11c4f2d4b95f0890bc9efbf4a374b3b0d2485547a091f37b835177ff58d",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_e_ne_fwd",
        "e_e_se_fwd",
        "e_me_fwd",
        "e_mn_rev",
        "e_ms_rev",
        "e_mw_fwd",
        "e_n_ne_rev",
        "e_n_nw_rev",
        "e_s_se_rev",
        "e_s_sw_fwd",
        "e_w_nw_fwd",
        "e_w_sw_rev"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f2d1f85e6ce162203da8bd5c6a771e52e1d28faf258c3cd2cd4f11f8f5e2ce5a",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "cd6803787585ccb316817dadd7fbba6a27a039a9437ea934ae20f92024b99129",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "b2149bc17dab23bda8dd92d2cd6689f03954d78914f8f3d9c8dc8ba4ef35d4eb",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "44ba915f61b1f9a7d81da8551ef99b7d3de3b09b0d1ecffdf78b279bd9ecebb1",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "8447c065b42e6f96ec4c063e2576e260b5f7671bbe0ab375e10c25d4d6795699",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_e_ne_fwd",
        "e_e_se_fwd",
        "e_me_fwd",
        "e_mn_rev",
        "e_ms_rev",
        "e_mw_fwd",
        "e_n_ne_rev",
        "e_n_nw_rev",
        "e_s_se_rev",
        "e_s_sw_fwd",
        "e_w_nw_fwd",
        "e_w_sw_rev"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "8057288edffc7846e055e450ed1bd72fec6eb57c1f2f0ef87151e6c41e406e0c",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "79a3f82fab240a5550ccd4262d2ab3d37e03e84f78058611b352b4b518f09b4e",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "c96bd8c86e555db2b854a054aa7d5af1898f8d21da9222efb3fb90c1ccfffc9b",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4cb81d9e82619bd0e09c25da45dd14b897f3289833d62d87ea2503dcfcdfa8e1",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2c8a4c16c1c5a33d96bf4630ec40d65688be19442d2e1456b523e2d52ea46dc3",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_e_ne_fwd",
        "e_e_se_fwd",
        "e_me_fwd",
        "e_mn_rev",
        "e_ms_rev",
        "e_mw_fwd",
        "e_n_ne_rev",
        "e_n_nw_rev",
        "e_s_se_rev",
        "e_s_sw_fwd",
        "e_w_nw_fwd",
        "e_w_sw_rev"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "8eaded2adba2f4b61a47987b3de1e4f33011d70df1475f5f1523a3a290151746",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "dbeac1e73684daae36ed69fa63b4c7a8c90711f0710f57f76f94a6434de7ba0f",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "46b37d907b9f2a71f8481b88d1ffb83397bc2b072d801cb08918319837dfad61",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4e387d51127356aaac259c55be065a2cc7f091260a694b0bb3ce87a498b1f1d2",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "3193556bd17a5e09e93b9bddaf95d4da434bb0642c76ce1d78cf95c71111f435",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_e_ne_fwd",
        "e_e_se_fwd",
        "e_me_fwd",
        "e_mn_rev",
        "e_ms_rev",
        "e_mw_fwd",
        "e_n_ne_rev",
        "e_n_nw_rev",
        "e_s_se_rev",
        "e_s_sw_fwd",
        "e_w_nw_fwd",
        "e_w_sw_rev"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "985275b110691bb7be20930eb5fb9defee1b35c0774739b479a6ba73dee39480",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4bfaac9525e74324f95e7f41650f2bdec03687a51542cb5728c2e3bd0c507e96",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "cfdce371210bf6ec2af6fe4d306271cccbc800b295b5544678cba6d020245846",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4190c5f5d79f24729f253a4bb0f93ffaf65a5f6cbca1020b7a09e9fe1c8ae216",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a99f1ce041783aec4fe7e7f4d8a1932794f451a8186fb0ba64442eb463b754a3",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_e_ne_fwd",
        "e_e_se_fwd",
        "e_me_fwd",
        "e_mn_rev",
        "e_ms_rev",
        "e_mw_fwd",
        "e_n_ne_rev",
        "e_n_nw_rev",
        "e_s_se_rev",
        "e_s_sw_fwd",
        "e_w_nw_fwd",
        "e_w_sw_rev"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "effa78915239c439d26add50d5d887ad30b2c1de1ec508946f876dac39772277",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "82311ee76494c7577cf5951453cc3149b76df31dd6a6b4eeae4c0100b95a67f8",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f3e24cbe3527e425a61fdc0d36986bee6db2b70e7d4ea6e293266c40f67f7b04",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "84edfac156d33b882fca9a34c4f87d198080814fe3429057825e0e35278be2d1",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "82a2066c002ba2cf1a906758166e40dd26c604061858f688b4ee6060dd463a80",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_e_ne_fwd",
        "e_e_se_fwd",
        "e_me_fwd",
        "e_mn_rev",
        "e_ms_rev",
        "e_mw_fwd",
        "e_n_ne_rev",
        "e_n_nw_rev",
        "e_s_se_rev",
        "e_s_sw_fwd",
        "e_w_nw_fwd",
        "e_w_sw_rev"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "5ff7c514a30573450400d93ce6e0cf3ef2f756803aac429fd4e6d0965d311219",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "10cda2124f6de304ca5d050514a5b1659bb5816b55b9a2a2d18cae790d65583b",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "3c9daf3590574c0e5cda4eff1d020694cd36e659b359c4adc253702142b1bdbf",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1516d99df5f68def0381fb79efd33a8cfc9386830dac95f9596493a9278c5006",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1915801cb1983067c2cf706108d754f83c1d6c1948265e395d218611827578ac",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_e_ne_fwd",
        "e_e_se_fwd",
        "e_me_fwd",
        "e_mn_rev",
        "e_ms_rev",
        "e_mw_fwd",
        "e_n_ne_rev",
        "e_n_nw_rev",
        "e_s_se_rev",
        "e_s_sw_fwd",
        "e_w_nw_fwd",
        "e_w_sw_rev"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e5cfd74e7370edbcc65ca3077c1648819e1c1d693947e891a5d38a911fe7a5d7",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a6a9809eafaac394fb701b3bff97decbc9fb697ba08cc533fd2715183448f081",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "7dba99d116cf3e055d59abfb2aebed4ebe41db5aac087798a0765365bddb2c03",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "502a7bb208a4a624cf210e4bfd75a3807904808be32c7b4945bee31db8a12289",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9a2569c8db6f9b041cdeccf27090e27003df175913967fbefa89d65b6443137a",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_e_ne_fwd",
        "e_e_se_fwd",
        "e_me_fwd",
        "e_mn_rev",
        "e_ms_rev",
        "e_mw_fwd",
        "e_n_ne_rev",
        "e_n_nw_rev",
        "e_s_se_rev",
        "e_s_sw_fwd",
        "e_w_nw_fwd",
        "e_w_sw_rev"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a0e744d39d3cb2f0b788646abc001bcc77012ab0044263feeb4284fa101077bc",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "587fa3b3167dda82b5e4885ab00e904289bf0f6cfbf4fa0f57fa57f5aafc9a82",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "c321cdb56e454ceedaafd9f5a869fdbbe1e100076f9485e41bad15eca4ba2a8b",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1ebfa7307b530f3602e88aae03173712f19653cac82c8b9444b31558e4922c20",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a9353e0c77a4d32aa730de8b6f7bf529f87d4f30270e45b0a2e612f19a1a8d47",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_e_ne_fwd",
        "e_e_se_fwd",
        "e_me_fwd",
        "e_mn_rev",
        "e_ms_rev",
        "e_mw_fwd",
        "e_n_ne_rev",
        "e_n_nw_rev",
        "e_s_se_rev",
        "e_s_sw_fwd",
        "e_w_nw_fwd",
        "e_w_sw_rev"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "7aae6ea9e07ff24964b4ace807ca6588fd0b0cec0aabf83830106fd7831ee066",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d04bee31ead303451f955b26f380a1d55ee2b5a64c6ffe82192cd5badf62b686",
      "case": {
        "scenario_id": "unseen_cross_junction_yard",
        "fleet": 16,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "3ce4ebbce7f9e79634ad40804e5e4c7ac4fe43d2fd4433e486c7b5ef5d589043",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "cd0e5ef1bb2fef539bc7296d20b9926a551d5d7bbb6602424d03731342d8d10c",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "98ce8a2f3ed9c4cb17c5bdb5d3e3541248cace4117304e452124b70d8cd3f85d",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_rev",
        "e_dnw_u_fwd",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_rev",
        "e_nm2_rev",
        "e_nr_v_fwd",
        "e_nw1_fwd",
        "e_nw2_fwd",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "77cd339c21834a23e0e2df2bc9bd12f3864255d64d6e1f620b855f02eea99502",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1a9697b317a97e3c1a98c54eada46b2fb2dfdc2e379db6a7bd477617f04b5181",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "6cb5e507e115438aa395914568a469054da797ac7b2a64eb3f1e212f4beff812",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "bab9ab55ed4ab2afa4f81b2ea529a97ad7ac37609a965432e46d11647a21d03a",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12401,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "791899fda88ad4d6637f370a568b8cdd8a7993dc2f409b55f4b918739d02fd92",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "5f40baf620cabbb18fe63c05ee9626984c02db39f84fd2a8ab49f031aa2897cb",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "cfb4939b9e61ce99afb91e2f9b572270caf9a2abbb22c34f0f6be084771b24b8",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_rev",
        "e_dnw_u_fwd",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_rev",
        "e_nm2_rev",
        "e_nr_v_fwd",
        "e_nw1_fwd",
        "e_nw2_fwd",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "df51c960ff2832b9d8759bea728ddd7334c3f3ab342d9afeb7eca70300ba8b2a",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "48fd53c617e2145a0a73297b6dbfe3d567aa7efc19be2dc6f0c6ffbd575bef46",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "cf71b8440b109b4dd51b253cfa412e82b6f33599b3d2fd47527823ef7bd0a149",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "40615c87dc18e313c846a79ef3345505e2849776882b91cabb26a3eb1d6c1bb1",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12402,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "b555429254be2a63f9303a7e4b62ea4e92dca3f993781dfc3d219d8b406ef0bf",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "7ca1da1728675e6b92fd28baddd37a20a5e8c1d01aa34bb1c07c6f05f31702c4",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a6b81bd2ff3de3a988833b547c23fb61a90c3cf264f450d3434c25f72ea49ace",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_rev",
        "e_dnw_u_fwd",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_rev",
        "e_nm2_rev",
        "e_nr_v_fwd",
        "e_nw1_fwd",
        "e_nw2_fwd",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "16611b689cc89b256706298ac1de6de7fb3817ef2bf62fb27b36cb1869770ab9",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4a1e4d3ecef58264b5b36be8bede109025f77175a2424c90e96327a45725f8f6",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "623d92e93f3783594cf425879a8e4f3a4da50514381b904e45c75398abb41919",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "c573b38b7e1658f05e4f0a7a095337266389b37219b4a2ad175b7802d53adc9d",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12403,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "bb71f3e7b9270c4d446f04926c94d570747585caa399445819a3e3433b559370",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f0958147f29470e22f85703328fc7ff1f65c64f29f27b64474c016b5a314f4c0",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "92796240f8e114e1abba00e5d27d182643b4e21bf26e3b8dd0be5ae0efe4aeb3",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_rev",
        "e_dnw_u_fwd",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_rev",
        "e_nm2_rev",
        "e_nr_v_fwd",
        "e_nw1_fwd",
        "e_nw2_fwd",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "679d6788ae9c812ec9257e36b2dc62a3189798190fb134c25db40516ae1395f5",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "18a94d53c74be8fa869ef464974e25809d7d036193274c170f948d8e51bcd6fe",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "cdaef3a01ffb4ac9d512101f8b3a545f303a546ebc03c39b694ddfe223c8f53b",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "6b0d6cd29bf3e8f979f29a5f4987cdde6f9ee2e6d110d6aee2e3f9779708b00a",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12404,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4ba2821ca585a8e0348c17bc97eab505c8302003778e05b8132e9ecc5babe44f",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "be9dae6355fbbc7c68dd6ec728f8f21c0f7625a910a267e7307e7a3db94c610a",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "fa8054cf05ea25233aaf23f7310b5dfb7ad862e715dc108d9ef1fa33aea8dea8",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_rev",
        "e_dnw_u_fwd",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_rev",
        "e_nm2_rev",
        "e_nr_v_fwd",
        "e_nw1_fwd",
        "e_nw2_fwd",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e832e85ca8f84f072c09a7c306b5d40744011a5c2d64965e0d5345c47ef4eba9",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "8f246381c64d503a0e423299c661f1e02897d408ea8047ceba4a5604c41b2f71",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e282560fbfbd4851d9a6b6c33bd7c3c10b6388dfcd89b07bcc5a08b93a4289c3",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "78e484dc32d402e242b3a6fe516a51f97e637f67bc6b8043881390e976a1c9c5",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12405,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2adf31669ea0a95f27f55af136b17e23f36abf61170c695a5b1fb50fed877b9a",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ccbbf3a7ac7190a5439f7d41168d83dd466f2a1213f70c81b38629e121ae8a84",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e652387f9d3d1c3e89e9264fd1b822b8123b8ac26fcbb5dd338129e98cc0811c",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_rev",
        "e_dnw_u_fwd",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_rev",
        "e_nm2_rev",
        "e_nr_v_fwd",
        "e_nw1_fwd",
        "e_nw2_fwd",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9f4d0e8aff0751d41dc4223e88d3b61ef7983fcecc38063da18bd1a4d4fc9915",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "cba4c936ccbe0eca4778e14ce13d023faa3e243729e7e2df6404a6e1a9a0155a",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "69872ac580f935fd94d56a328af78caaaccfabcbd0cce5ec935f9c6358f3bb4f",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "c2e106e5294d62c38fbf70a54209968b8d7ea22d0b11eb9cadf29aa62d9dc827",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12406,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "8e21458315a8ad68534fb65bbc9976e70ae184c0c7c77a45dad9c889211c141f",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "b33a2ceb1c0c7ad5eefdcd827af0d5424b7dfa128bd9f548139dbc148f0473b4",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "512acba3e57981aefb0e64b092d75c013846a4adf94810739b3713c49de8b6cf",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_rev",
        "e_dnw_u_fwd",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_rev",
        "e_nm2_rev",
        "e_nr_v_fwd",
        "e_nw1_fwd",
        "e_nw2_fwd",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "b5eba7ec642b9ab188dbf0173ab181a7c2bc887bea6176794e3526c5cdecd769",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e74feb7e0fc1decf1586430f8f8d26932dbaf97f5c44d0cea97cb0e5999f75ce",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e0bf081128c95a525a2bc7f95a8b63e32714c88153a68ccbf940efb1b3bb87a0",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "b77f0073e4f3435f634ed2fcd27a6828320d9fc31545bdd7ccc2863a9143881f",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12407,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ebafb6ba56de01edcb65cb24f8260b441527b6d8fb4ef9fb72e8ac2f05e9fcf8",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "41a052090f02bf357a006fae7877b9cadec06458a22458cdf079fbbd49e6a2a5",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "bc019c47e5659053c4a14509ccbca7c71c1a8290271801d69e077134befe1731",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_rev",
        "e_dnw_u_fwd",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_rev",
        "e_nm2_rev",
        "e_nr_v_fwd",
        "e_nw1_fwd",
        "e_nw2_fwd",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "254a6720ac2ab31e9b08e41329bec2f977742f8a21700d364f30844c0add3f64",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "034bd7c48fe57e7b1aa90e6ccc356d069e5da2ec8a28609e05fb48b55293eb16",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "c9af5f273ba331a89aadd30af84a2ea58785f61de66149b1c51a5e6ad4e43d6f",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "544494ec1a65c29aa7f47a0e7c03f9a5419cd7bb605b7392b9ba4dc7ecee7119",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12408,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d26215a9492625957be455462fdac24d09861c1a797ba5a5f66a28db7d5a3cd6",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ac3878e4ca91bbefef1785ba6c33fbed5c815bf60943a227aea1b409f3671ebb",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "b80d365f17c3165e47849e8923baa17ccb7198a9fadb24ef0f7cfb9c74acf4c0",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_rev",
        "e_dnw_u_fwd",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_rev",
        "e_nm2_rev",
        "e_nr_v_fwd",
        "e_nw1_fwd",
        "e_nw2_fwd",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "b75118f82868fc655cb37146c2e061448faef70e49b2acb8ef221a265d91e129",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "8730b8f233c088ea21048aa30e9fc3e3638bf1b8a9fc103b4be934f8d2841579",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "08a11fe05eb1130829fa0e0c86c3f49a950191bd5a466a1fb11171ae465e8089",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "20a78b739e31a68ee62494bfe4846bcad285b3758a56d2120fbab48e87d58c3e",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12409,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a163459622bbdb39f4818a9145a9cde8a1780d222aa614681d9a7233988d4b65",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9174f00d007b9b4cb63849477bba18bbde0db08a1ba702c0c3ebbe30ce4a7a5e",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "4fa59a3452ddc24e5b8d936e190d511f857fddebd14077d88a53a43093a2d345",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_rev",
        "e_dnw_u_fwd",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_rev",
        "e_nm2_rev",
        "e_nr_v_fwd",
        "e_nw1_fwd",
        "e_nw2_fwd",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "881d6ea8b5e5aa749a5ccfee83623e389490f39e4b1e23fc27963976fcdee88e",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2b009dcf5be9604361c9b6f8a44f302c8af2064b9e3a260015458f9006f97429",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "18dad244dddc155c506b7e3f19d91d8c4e2730786be9e71a62fe5b0c532e46c4",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "31d58e24c1ce305f2a422ab5fee53a237343c2994c59fe11c53ff249ec3e92a2",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12410,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "c2876386c9a5b482b37a4801e30cd6386c83085afaa979f73b3074ea467d9191",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2aa45282fadba9c5589a25e78bc5d12ad167399e73de004174c9999ad215ebee",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "7eab2cb5fc48322550c50f7dda720e58b47a733aaa133dbfc1ee9eac6f4bf817",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_rev",
        "e_dnw_u_fwd",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_rev",
        "e_nm2_rev",
        "e_nr_v_fwd",
        "e_nw1_fwd",
        "e_nw2_fwd",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "e3b685c0e20c64fefc01785ceb267a5e8f8fecb1fab3576029051f237d11c9ea",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "812c0b9f1e5647f968d16f953d7ddcde9fd68a9d18ba84526e909264e4a1bf9c",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ef3b5e86e98293bd34860899693cdb7c9841a5f6cee9a7d3db0bdb810e3d0601",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "2ee52361055898ca39ee76bbd044aa1193e2506ab7cef55bedd64c9f331a1eae",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12411,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ed89c4cd3457f91d3de7064db10b0eac9676eb499bd1b7bfaf819f738ec8fcf6",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "a34bf1e3fb2f3762f62f3aec509423819a08d3625a1e10b12405b5f24666ff27",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "d423b7c37b5126a10841217aad7012748901a9645a6a37c38add43dc354d77ad",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_rev",
        "e_dnw_u_fwd",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_rev",
        "e_nm2_rev",
        "e_nr_v_fwd",
        "e_nw1_fwd",
        "e_nw2_fwd",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "fd46ed68657f3c8e9137e4eb65bfaf2be97a6934d7af793538d0be5d6efda77e",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "6e41985cb12c0124fbc8826136916d3f512abf3abf4d8f14b06417bde6695028",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "294cd57b643d3bf3459784d6e4995207d71cfdde687204e70e07ab4c0c3658af",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "cfcffb9ee0bd4cc89185dc0de81ed1a7a2b9ac7552daeb8ad249a75018c247bf",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12412,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "877e456a4cd663bbd011d7a629d160890f16053ef1f85e6fea5c8012d99f7aa3",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1dae19d7f1b11ccd51e097af4248edb2607c51f34b4a4b26a1fa3d12fcc366c1",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "55755c7e856aa9acad0c6dd265922d79607fc813a7be4bab2440882f54f97882",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_rev",
        "e_dnw_u_fwd",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_rev",
        "e_nm2_rev",
        "e_nr_v_fwd",
        "e_nw1_fwd",
        "e_nw2_fwd",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "7f2b923bbea8281df4a3445a6c04d17dab56390d07f4980cef0fe78669f59207",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "6bc5a9dbb2e6def11abd60b7753b7070baaa8ff44fa814237d71de324682c438",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "0316ed3ae469fe4d7c07c44668940d2ad13bc4601339ce704c6ce860ee0b41c6",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f8d0924306b18d417fed459ec917532805eae818034674b1707abe7374723d23",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12413,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "325df9378b88d6351120d6f2952b8b03ee2843a06168f409a31ed777c10d5833",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "03c81a8efec92b1f98833e4b1865d0e084c916f11dc83973ed9909f23bdfc523",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v1",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9c3359ed85c62bd50ef04f1f094829e9e96ff82a7e8d4a40e4c65b0e8c342eb9",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": false,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_rev",
        "e_dnw_u_fwd",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_rev",
        "e_nm2_rev",
        "e_nr_v_fwd",
        "e_nw1_fwd",
        "e_nw2_fwd",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "ac4d170d2e0985bb85903ca62774c183b0ff0e58873a6630e2aa0939b4d7e9aa",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A0_FIXED_STRICT",
        "a1_mode": null,
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "1cb804aec1f6de4d33319d0dc6089830afa4e379e34743efb951ca2a82e9a1e3",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_Fair",
        "enforce_a1_v2_gates": true,
        "arm": "B4_Fair"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "9befa9b46ffa3736ac62deaa98a85a29c12143869b4b71a2193a4df768431822",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B4_v211",
        "enforce_a1_v2_gates": true,
        "arm": "B4_v211"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    },
    {
      "id": "f8e90fc111f14e0a048c4a7c2fd19b2174a07c535e9f5b9f06136a0f71dbb87b",
      "case": {
        "scenario_id": "unseen_twin_loop_depot",
        "fleet": 16,
        "seed": 12414,
        "horizon_s": 14400,
        "shock": "steady",
        "cell": "saturated",
        "physical_feedback": false,
        "authority": "A1_FIXED_TRAFFIC_ORG",
        "a1_mode": "v2",
        "dispatch_arm": "B0",
        "enforce_a1_v2_gates": true,
        "arm": "B0"
      },
      "expected_disabled": [
        "e_dne_d_rev",
        "e_dne_u_fwd",
        "e_dnw_d_fwd",
        "e_dnw_u_rev",
        "e_dse_d_fwd",
        "e_dse_u_rev",
        "e_nm1_fwd",
        "e_nm2_fwd",
        "e_nr_v_fwd",
        "e_nw1_rev",
        "e_nw2_rev",
        "e_sl_v_fwd",
        "e_sm1_rev",
        "e_sm2_rev",
        "e_sr_v_rev",
        "e_sw1_fwd",
        "e_sw2_fwd"
      ],
      "disturbance_sha256": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    }
  ],
  "contrasts": [
    {
      "id": "48513c855d1f7a98f9adb4569f95b515dcd0990d24817ab79e879c6476ebef90",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "2d31f9ed9af80141c7a4a0997208759afc84a2ee7c2ecbf8c03ecba4a36cc8d2",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "78e8722c22faf37ab2a3a51e1ed6432be33b9d139be22b5b9bf1613e6bd2f561",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "681665e12f9a5bae24b404a12fcc6cf4bfda433581521137db6526257510c974",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "0a9e7bd1aebfc266b6a2d4924cbbed7b0f3f035c0d4a4415d5a6d1f267fba716",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "a5d1b71de5d26ecb077b2d95b317b497fb6dd9f6c95d7bd5fe896a7be11bdca6",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "2536c51e317d355a005611a7a6efddc1ba126ce414a7d06106976e00bd3bb778",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "b5cfa70de450d6e33c58d32a998f37cda2a1e208c12f348718b1746505238304",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "b6f5356d01c24dc86a8d64669beeba00500fdaad3bec27beca2fe36a7be48b68",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "3f22393ebd966c437c125f7af6db9e94cd0c3b72a612664d4e7afd09f5fff1fd",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "92e5fac9783aee2635e2cfde7a76617c77463c36a151fc4348c3b954105df82d",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "39e6049650a2cf4f083943a0d47501a03869dc8dfac54de6a26f8e35ac6543eb",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "0d6db594470c54e74fc7f4b033d8dbecfd6e7f0ba267008384343d9f21451c8b",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": true
    },
    {
      "id": "68fa9a20cc1a67cb628bdec7890bf8ad0eb87f091a10d9e914ab69c5d11bc255",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "30774c8353d4f42380a6d7014b9a4756841719e5e553989dba1ff4d9141f9bee",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "a67b7d81ab1ac490bce7353fb6fd511f3fb75edbc292c3beaf833fac9b65edd4",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "e48f0da3d9e1d0b81c13935e38cdee8e185a22141b5cc43e9a581bf04569e8a8",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "a06ea7283ebfec61ffaa20ddfcd576b7172702fb13cfca8ca4e8398d20395aa6",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "247b944ce5fa983a7cc790af9b9c2e473ca7603b9ddee482a4f7d608b5c75cc6",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "cefb3390492c5b087c0de07dab58c2d5f408e564f0272ab11064f03b81af4ec9",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "2e815aeb859ef92cd2698485bc203468db87ff00bcf6b0c076a6b5dd85fa5600",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "471d8661eb6b4363d8ebde77fc99d02c3c7f1aee5185e44282b2884fff5086b6",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "4af6aaedf6f934a33d1239673d73a530728f80ebceb63caca83b9af1a80e171e",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "39b081d6a5ea82ce3f891cd992aac7c7d0f17a05a2ff5d44edef07716f4e5b05",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "94600d298097bd477be6344c8727b7b887a2fa3b4a1f313adec7f0bfe88398ca",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "dfbfe2c694b2beb629cbfee29211ffd3f5b816632f58f347f6df37b5cc124989",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "bd0d1e0be971427b852bd686bfccd8ea142e8ca64ba2c1648840728f0df2ccb2",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "22722813cf102eb63dd237ca03a4e178dac958a6e419fb76e133032f5836eeff",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "0d089350414665862506f591aab330ae667ddb6728917868a7058d04b06e3a2d",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "2974cee48be8cf53f7b184d615e065c8cc28d2d76a0e33da2c168e7ae3f4f641",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "d6d3c5e361b36e030b4ee6b918cbab63e44c250c470c9877339c8da423996447",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "57463a34f7a02c288382ba13afcda97c4afe71363499f97ceb3b86d19674b645",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "c16139e68e6017b087b6d80fec4d74966e525ad992fb62ba6ad33b7c1b953c2d",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "869cc07e5d746ce2d3272ae0eb60b11e9ea34e5c72d9e67138101afcf57ae6ee",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "89800e7e225ebcd92237375714c0d218244c1206688bc79e05c03852a0f96863",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "e0216433a2b00fd8f687efe98e44dcfa3cfce5433a0b0824e2d653f5bdd50809",
      "scenario_id": "railway03_slp",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "380352e5abbec6182a90a831d3d3bbb1cec85774ad5fc8552522a6897f7e4797",
      "scenario_id": "railway03_slp",
      "horizon_s": 3600,
      "shock": "rush_order_insertion",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "7ec269eb012b4123bbbeef50312c86487793a79e18cc9f3789a8029ac671e7c7",
      "scenario_id": "railway03_slp",
      "horizon_s": 3600,
      "shock": "rush_order_insertion",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "3a78d1408fb8ae1390294820a72c8aa35309c9aa6b16c055c2989b851fd9b789",
      "scenario_id": "railway03_slp",
      "horizon_s": 3600,
      "shock": "rush_order_insertion",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "63227e14f751251610ac78364ab922452892068bd9dc0155a046f147a275872d",
      "scenario_id": "railway03_slp",
      "horizon_s": 3600,
      "shock": "rush_order_insertion",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "0a03ea3ee6835789c90e0c65ae53ef151faf2fa1fbf2b87c97ed296732cf1233",
      "scenario_id": "railway03_slp",
      "horizon_s": 3600,
      "shock": "corridor_blockage_vehicle_delay",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "8b1bb618aa5a41b6d816ad53ee38f25aacb8831154fdb8593a3f277cff5d2fa8",
      "scenario_id": "railway03_slp",
      "horizon_s": 3600,
      "shock": "corridor_blockage_vehicle_delay",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "d1ffa647be47a48c66200f8e1bec8f113fe874cfb912fcb3f46f6229a8ddc4b5",
      "scenario_id": "railway03_slp",
      "horizon_s": 3600,
      "shock": "corridor_blockage_vehicle_delay",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "31c625eea0a4f818a465a0232c5830c305fda502125198f5f1e530357950bb00",
      "scenario_id": "railway03_slp",
      "horizon_s": 3600,
      "shock": "corridor_blockage_vehicle_delay",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "5233dcb27015df532c13089416ff78b7aa71b0bba79719d04bd78a71c0e0cdd1",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "61dfcfaaed9319a70d6b221d8c930773f11b53bd0a7b5408c0934f37b7587068",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "8971fb41627844cbcddb4f70cd1a8ec3c76af09dfce54f15768c5a8b22238f59",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "166c6275846199d7443eab6695c689983bc01f6ae48c18781e2f90ef918cb24e",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "9e6deafb962a80e0314b96aeae4e82ff5591f51bf6d3524b56ae28b94cf285af",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "d41f40745c4569a196f7238c127ff0f94861119b5275bedfbc4c6adce0782b18",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "35ed6e332cc9a9344dc48693d14d4bbfe1d7dd88c42bd083cd22bd904036cf3a",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "8da2ba413ca8ebee5d5ca559cc3945a7676a74242e87ba28356303e46f5a1b0d",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "1ce6d5a6b4e5e82328990e919e3a8b06c6d9ac44c9ad018084b2ff3e14be43ee",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "f90c6a9a17df274a87f303de6ad19d861a4406143d193114b34dd13f9ce1067e",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "a0642fb2520d934d3bc2af0041d426c65fc8e4cb1bdb345c83fbc7bd624ef478",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "9e6c785b4e50e94e707d182b9e2d2597eb1d2fb2a552860656352fa4d9bc190e",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "83a65f816b1881a1aa9fee1052577078aba4bea6902e443354451d775ecb433e",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": true
    },
    {
      "id": "73659a00b4917fcba7055f3402d9f6138770e0d15cee8a6cca569cc6fb55c1f8",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "a1904001db006c5411dab1bcd5b4f148c05a5f5032ae9806eb588421125d1a6b",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "7502f62eccb79870fa1e26423218b4ad74b09ba755c65c8b36a4866dcef0f793",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "01c9d1742db03cb0a5555af4cce86982c4352476985e8f56703cb670e05c97a6",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "88202126e52d4d2f8a7193e9619bf8aa261eee3a1f6a72fba03658a231a26efc",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "27bae87f2628571eda3a8f1b991117b9b1f6c876172270bdfb2ee8970dcf695a",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "870378f824b423a62f07b3b0772aa23a0376872efdb8c9c63a9b95e5771357c3",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "f2370b92f7cc23126c489ba657ca35f6510ec361054ae7d742d8b8cb2ef96305",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "54a66650e78cf8480cea3793e169bbe39e79c15fb3e86d1d28d0e1bbabe84e47",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "02bae4e49070e76c181441166d2b2c267907def8c605e00d526e043fb37b7e58",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "8803c4c2e283b84fa8d6cacbc7cef23da6c171fc2d96624b41957c8cb75e1572",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "cf9351c055fffc34f0993e500efd3c9511373f434097e5996552c80a8f63e88c",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "71d939f7e71e957d57ab4dd5acf25166015d58f40da5ebd2f85fef0f767b9b75",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "5f0deb8877771f456a6e82890b8dee5399cea9f875c4c388173310125fc9afd8",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "b05e68f4811f22f71745c3a98375dbb8546f31d22b28ccfec7e94462e8c1f260",
      "scenario_id": "MAP01_v2",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "68de5eb58bb9d280fbe1097e598ca370fea0604751cdf3df187225414a679652",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "8130874d65ba5a2f59850449b95aa48fa47f4a17f425b7f2f51ed91652392c1b",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "b6401aeb2b9fd1467506f64d606feab34d3ae9815bee63b85b4bd7d6dc5734cc",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "d6d8ea630d387c1a2ed67ccc6321dd3187ac7e5fc8bfa1d30b9020676256d533",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "55fb7972b2d222adaa3d9cc33ef516e81b98d9af1951fa08b4b3e0808c321001",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "8bc87622e3d3e5f7936695b1cba5921b4bbb7a291a524d50da85e89b37e0d534",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "d8fe29d48b2b05f44f35f5d7978d8bfca68fb7448c3bb625f788ead0113f6c26",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "de62cfc0b3f0f96269d39968e646f0ff1c8dc1d426a5943a333c96d822836116",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "dd2642d8c8d5ae6a3144de72acadc886c7a659ce568f8880d635af84a8b53389",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "7e0ea988083061c91b6c1413e2c8a46000b7de1b2aeb4e2c85f6bcc1647ae0a8",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "47d0c087974abc1cfe49cdc03a85f64eede21b970952a512605408c82f7405d9",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "db734130f7ba33d0202d1eb63243366e95e8c3bcff34772d516b30d15d849b37",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "822d1c7c48db62f275d3aafaf4e511cd98b25d31a41979355f24a2bf3138c1de",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": true
    },
    {
      "id": "891bdd346ae1ac0e6d76c5abc359a48f21c4307858a98a7805b245b221e6c279",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "7686ba7e5abd699168d223c5c7955ab79cc2592765e4747dcb1dbe0af6b45e3c",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "2d18a8daf462d119f4b1a6e6606ce855b4bd89ece7bee2bebc756a73524ae3a8",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "beeb818b03b055580d623cf5976f470f05970e20453640514db0bfec5845d561",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "221088d15d50ca2bf6f60e6d8adb6c6426ffdefc65838a608e96d3e95a27ddfb",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "83f2c99b624052687c62b7b25cb99629fb19af60dbf70c49a4ad53aed516a381",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "ab1e13fec57b446c319905a363d8a8a10b928c491b5b5d51f9b700f968cc85e1",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "887a8f1f02c22a55f111a923a68c5ec202c8318474a39ddc0cc64a3d9222647f",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "7f74ae46b0ba5d730bf00dbb28cf4469a3e954c14d41ad56f53df00d170fddae",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "56634dcdb7f1aaa32a768d7e745a7e7bd75a79a83c039d181d9ca7f9289db4ca",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "55e010cd21c2df6b38499d12d0f4031a104abfe090e9601ef4f9cfe7e29934cc",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "c1803239345a2da038eb53b5428ec42ef918570e934b3a6c81c7ac42a3317f56",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "4bd33900448559a5d2b11f9a944158fb704cdfeaddfb6880c41694b4c7141fe2",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "b87678bfad6df96d5ed39283503c3ef1aa36dca04a42d5d02fd189a376cd4c09",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "a128c9d8681aaf7fde0591e4f4b6085907dcb53df3d43aa11c377c491ff3b689",
      "scenario_id": "Workshop-B",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "d111de6f4a8437a446b71b31264407247cccda39fd4a2153e37b377d665c0e05",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "89b31be8ee3d0a0ba8ca7c4642e0db937d0cf4d7054fcc9d49ded694cc47d45a",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "cb39b140558337f1382a3abe0c330204ccabb92fd393763b4250ed33e343c00b",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "505f92ba82b72682ecfb5359ceb6ca194da308fabf82412e0009bce6fb5c9a97",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "47b80e0c93e7e4e5d856d1525a420b3de14823deb3661d196a8648daa1042ad6",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "e2c82453cf0a5cf85e9c1c33616905aec83e906ed19537275431d6dc1cffeb09",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "320acb64988af40133db9f0125731f905cde916808957b55b2bc1c1402f926bb",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "31fc58e8a06cb49d967c47b766be395429809ca5b97de88f9a2a4e39e875abb9",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "f8c15c3b19ba7756a8c6d7d45450705bb8208a906381d57ba1baaf8a53c3dcb8",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "e8cfdd447dea7023414c4dcb1162aaf2edea46de0b00deb09d8a84673a3ff421",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "88a2e26ebcdd81a7e92b691e8ffc0932e780a098a5ff3188321523efc922ad98",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "f26f962cd71ca17af4717e64b6dbfc5d27b5b59b6aae756a6baad8a402b98f7c",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "9f7f046a4a5f9527cb22bc57df629a9df0bf1fd747fc95571953e36f9124600b",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": true
    },
    {
      "id": "fd7e12bdee037275a97151dde50afe6e0ad0e5a24f20760193e1bdb9ca11c1aa",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "9fed3c8cd11bccc180ddb32c315b356573bdb3b8e8281d05ba75a2e4b0959dbb",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "053cc3fcf22b900e122528647abe7abbd657a3d6869975b74e7bd7b15e30d939",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "2e04d96a3eebb4c06a6e90c83656e309902bfbdf3ab63123dd480324cd05e089",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "d56594e767c5002e15bd9d110b1a8b81d29672978c18e20c1948f43e72dc8e1c",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "a04af9c01239546dc29d5b6743f8f130633444e7b64e07471ab806e2a9309801",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "4543aace9b4eafa97e49e3ef7d7c107c34db4fa06d2a1eae756fd8e8fed7ba80",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "76fedeb71ef904b715e91ab048548c08c38da920994311607cb0a947d63c1bb9",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "c66d6196b95ff6f6f34010a42bf1c547adb9cc9412507c0b1618d627765a306a",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "31453f1cc04b68ac0e42eb3ddc1afdb9e75d6c43d1364047c82c883bbe93e1d5",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "6126a6c35fe9111c1c3e2c8a63b727d84d78a24bae6242d40c9522e6b16d8b0d",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "84da2a341079a346ee0e040341fc9746c1ef754f42ba958a6f34ed5f50dabf02",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "aa18a36a501d51c6f4ae1102182daed957b95d42f3e682cda2031bd3a7f19957",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "d35144542a607099037d8a7283e2171d97bcd8b458b506b6e90f3bb7052f3d43",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "017805989088b02f0620c6b4f0d4e1f828f291c6bf4bd234b2bf32fb94004738",
      "scenario_id": "Workshop-E",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "6ab66928d33a1abdd2e77217e3aef94c0a911b164bba50a57bd0db3efc61972a",
      "scenario_id": "Workshop-E",
      "horizon_s": 3600,
      "shock": "rush_order_insertion",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "a698784b3c022ec5ffb46df591116b6a3c333596762ead3fcd09c78f25fa4627",
      "scenario_id": "Workshop-E",
      "horizon_s": 3600,
      "shock": "rush_order_insertion",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "0729b785cc5a6129667f7ac9b768c149b6f18e18c53a1e10603612f43f67bb53",
      "scenario_id": "Workshop-E",
      "horizon_s": 3600,
      "shock": "rush_order_insertion",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "cc7af85001fec093e6e89b955e3061cd3f1ecd515b52b4536c0668ee50b297b9",
      "scenario_id": "Workshop-E",
      "horizon_s": 3600,
      "shock": "rush_order_insertion",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "724e3fcb45b69aa3a3811936dd44830adfa39aa326e3a8c3118c72ee0e76f8ba",
      "scenario_id": "Workshop-E",
      "horizon_s": 3600,
      "shock": "corridor_blockage_vehicle_delay",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "2e7d7ed8b4bd3576a508c268c3be425b76819116384ab82c8ed0a68a2d4b8806",
      "scenario_id": "Workshop-E",
      "horizon_s": 3600,
      "shock": "corridor_blockage_vehicle_delay",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "c2377d181d640b1d102f0e4ade540e987fc390e3a84f05dbac502164b497d26c",
      "scenario_id": "Workshop-E",
      "horizon_s": 3600,
      "shock": "corridor_blockage_vehicle_delay",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "31e4aaa4d0d659b756d40ae1f2cfa9ee16a3cb6537cb49c6c1118b1d821eafaa",
      "scenario_id": "Workshop-E",
      "horizon_s": 3600,
      "shock": "corridor_blockage_vehicle_delay",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "25906087d186ed15134075ad75d75bcb3b9cc4da2136c76f676a2c797740588f",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "be39058d581a55c5788f6ec8f94a8cf2f8561529897d648090cb65c36a664491",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "a35e14caefb4d11811de33858c5067a3f0dfdf8b695fa16626caf9c36d388c68",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "b4c04761a5ec501666387ce61bfce4ca6e64be98cc9a1bf1653b4788c4044265",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "60b5b94f27111f49f723a0280f7570fb08c9ace602b6ccb436fdaef173d7c178",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "c27cd08638d8acd142fde38f8f85d6cb8dfd82f0c022869609f3e02d9854153a",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "b62bc107c8d1e27268624413ff344280b8eca288eae99cea98353b7cd0ecff01",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "eaed9a8374e6c7e609947c22004d5e0577b988a28685e0a494f90c6c5a28f45c",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "a553420240f5e341dbcc6a6ead24ce5f61308744acb95f09c3bd101e010fb075",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "493b3b253c64de56262b5a18f3885a8db8c368476a7e2a53c7243354359974e9",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "19c57f6a5dd34c2b0c229fdb264fb1434d448c4822a0ebce921b9003b3402c74",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "013497784e4f30395f88a853b6730dee0124a36cde489ccfe0cdb2fae7ae3d63",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "91ce6ac5e156a9c6227be3cc3e8cbc73ed09948e3923d30e9f480390e26b93f1",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": true
    },
    {
      "id": "8b9e95fa81bdaff958a67a1ee5497ce0984fe40231f15980b354cd4e22c97aab",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "b31f3345a7fa3ad3d12cabf74d964f81a8930a19e65c800a69753f83f7ff1fb4",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "acc3db68b6c961e4926719d7edbcc21b1e0976ef3b3d9a69dfa27f73269c327e",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "9fa3452486177a39bd8df34205786947aa6024534e40ad4422da19c6c29408ab",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "49a244baea5c4516f5504caf4baeb5e3e9b1da0476942235cbb09423a89b63ea",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "a512478f45009e0b8cdc3348edc42815fda09b07c83005ad89ad5c9433fbc31a",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "290a5191dc9ded57f1b066d4a8b1d69f5539f159a6271c437b6ac8121b65908f",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "71db33b2ea98fbe4dcfbc67ab49164c2a8dffa8a3193e2ae58ca5cd4591f814d",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "4932ecd260113d219452343649779f46a676d83f6c140004ce2551d6d2438b6b",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "e5d4179937bbef9d2275f51a891e1c32bcfbe9f35e356fe26f225f749a59f16d",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "f189575875eb904223e2c6aecda9ff0de69dd45eb5b8d3a12344f2e1c1ef537c",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "97f05b7c90315c7194d513b58d2887c5b17f30874430b823c474e7db7c45cf51",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "3dc0d8883bc759fcbb37ccc773761e7287ab9b7f4128141da842cd58a4eba3bf",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "d6ddffeb5941ac6b8fcb4678347929212773077eadc3bef5562b1619a6176937",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "8f1178f0385f28227b31a90eae871e48e4b670f835ad53372e71ca126b84a370",
      "scenario_id": "Workshop-F",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "ad52d7de464ed2952b9f31d04c6fe234e8933639aa8927db99fd4750dbd68653",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "901bd298e19137feb19320a4d3804feff85c83428a6ac64e7a04865e3ec47060",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "60c14d6e5d0894bb63fd742bff3eb6e81a7225ccbab06248af8362619bcdfc54",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "b0b96091d45119ffd092394a43c4596f406df00ccb43c3da4ebc37b30d9005e4",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "3d6ad95803aec7ed314cb56bb2a778ef631cefa2fb14f1feef1a079a32606b85",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "a2c02b4d4c325e271a95ecc8042a440e509413cfcc2eae8c2794593d681f36b5",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "23827a352c0767899e0e13245ac71c62f53dbb4f4267464d8f99b5ac186b6ace",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "2a14bf949ecd326ef9d4b6ee4070d2cee6f87af2719678b1582c85ff6fd7e851",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "08954bec92761c9780cd3746e299a03d3203ab6c63387046d2bc2946cb014bb0",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "d4ea8deb25e89f01880a73cbba305d50d398a8778961dd6bc1b95cadaf8b0247",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "21a7d80a26eee53d7133fb57338746aa86ddfd1b54fdfd597e01cb7af41d6e4e",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "6daa4028092407f1ba7ac39fd0eba8503b71c3f558e15a9dbce08f8a8f56476a",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "4103a87b2cb6b2af9d2b38d465dacb94faaf7cae82d56acff07214e2cda1995d",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": true
    },
    {
      "id": "29fb87bdeee9bfe395a74498d4734138f402d35301074b0eed6873fc8791ef71",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "a451760e6a3cf13263bd9bdc3cde26518d86014c91c2b734a49d12ec280ab0a3",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "6f44975a7ec833a6a9ffd8c239201bad46bfbe4bf1e65a442a88180773db8884",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "eb69216de3a73a7a5bd61260b566cf7c28d2be673c94aea2246e31b844de7057",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "0c7ba66ff634b5afa8d95f54301800808c1096a339ebb93e956b91cfd8cc8d6d",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "f5459d01f67c14c2f75736515bc7d5358a33db413943e0b95b913e523391f3ee",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "a79d15a3cc1c17da3956c82f4d4a301d9b5c40769c68f9ae6c068933c30ddc2c",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "02470bdadac0122191b3c9b2552139eabedde51bd5e93bf05aa5b3154135a51d",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "dae40c2062e8a0687884f4f0c08148f4a829e9807c909b8e7238f82728a128b0",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "01cebe8e595d60ff6a55307a0d19ec4ff3cb1aff36be1855d1709c7d4929608d",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "82baa4a519eafcb9f67f5ecf3f84570a68969bfcf0008eb6c4a0060dfbd0ac6c",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "53fd7aa2afcda7347a0293055fb094a41fa3b593d60bfcc4624ddae49587bac0",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "3ebf0dc8371c4ac3d142110980bbd7ad60e84374ba7f4c85b2d5520350c9a3c7",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "8afc145acedde702a6e68541cf23a56f0ed269750ac44e72b006e8ce15f5d015",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "56489dcf656383a5020aafb5c0adb2af81c24f0e91ce3c8f80e3a6bf80c46fd5",
      "scenario_id": "railway01",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "d8a6c549119404d64e4f243931058e0c35fde1dfa8a1e81b9c4637c7e9b15469",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "bbd42f00b5eb0f65145723fb86010f3b53cdf94e412e216e23738d37c835ab6e",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "1601e72c4eb13d88b07a00530fed0fb389f34261f715139e3123ae5e0a4b39f2",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "5b74a2eeb435237ccf54e53c55d7ac697c960019ff598d8b161eaef40457f5b5",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "53c4d2246ab5d269a2f8e964c4a35581998f9961cf2419e3c0d6fbd65a306a69",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "df65731ac2e18959546d1f6e0ac2769d45a45549eb2cd14d1013c38893ae2581",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "ebdbb74ec442aa13f1993ffd2bc534c6e0656f6bc9b44341c5d66d007e630cde",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "9401a63155051379a07890e695ad8dd5cbcb9bb51538997ec03f01af354740ac",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "9cd696adfee524a55843ce82908e275c6c07c5c5983051de922f859c585d97e6",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "522dbc599eef7562a0b81cc030a52d05f3ef58a3ca7cf0e0aaa2eb0964194049",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "f3c908180d88d158c9ff15e97cd16f7af415f963ad056d0743a47fab8da23d9a",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "56cbdc08bf36f5906dff5cb268322c6bf557ecc6421c0affe601594777959293",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "f90240c94912748cf1cc55265c4c9d1a0381519f9d5c87d923cccc2e7d17302a",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": true
    },
    {
      "id": "baa2cc4f0a81886d207c91b10783a17dc637f2f7c8c52b3ac76af342c55d7cc1",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "75fb1c79b867eeaa81ef14105ebc3b9342347ab6d414277b9efe524774af10ab",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "34f3686ea2e31846499735513531ba0d12d93020debc4b49a274d60547346346",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "b58050d372578c04c18394208687fa6bbb5d505e88c7299c7d0748737b1244e2",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "c8d3e686c5c9cc85b10296190a3e834f25f6545dc601e73d9bf657fe54f67426",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "bb4b2b5280c0ad9f7d8fbcd4b76745f956d8688d884aaa4727dafe25ea564310",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "fbc68955d4128fbd71608770feb3ce5c9a5f6ac59ba82a6e91550625e189d40b",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "ed84aec5d0c50fec47e8fa0df693acd4504c2ef35c2e5e318215325a6752d194",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "fb7d49071b1a15101c45f136231c9cf196d220015a1cd21dd846d285e71e465f",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "44d6ceb1c5670189536dc5f3d78574f35cda4fe139b2799bb69970f47823c4bd",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "890681aea3aa7cd3389634f041815a1a010d285be10f4a04d8ad45740ebc1d77",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "ab9e6ece2ef17521f57608ae2b59b5dea483863f1d1ca388874130baafc2bd6f",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "9c64b6d78bec8c6c7d61fee2394771712357da0cfdaf8849b3c6d332fcef2c64",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "7ce46b11999b0e1a7b466412c14bc04c9e6577b6740e61c0435cb1916b6b0230",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "f68b30437591360d5df50106710ed2eb02ee131dcc1cc7f6b8959ede5e5fa0dc",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "26ccb0b6d88cd266b68de3bb88d7e3103b7ac372b9622ca1a89def4816aee62f",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "11e9c74e6ecbfe7e150bdd6952ec604cafe1cdec99be4a71169b8a00e4273f2e",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "22e974dbb7b5dca9b69e2826b12c222849f61fddadff5af760d49521784b8e44",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "2b5a2bd83e18a4a8d569d134f2cda8d6438e8b406db89f2dc45a6aba7df3d00a",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "7632b5c05daa056ab7a23cab4839f85fbfdddbd55790455613a6020de01b87c0",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "0baf92229fe6ba6481cac0cfd1149526f19ddb3a999807a6c5ce8043ad8ec2b2",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "2d3acb6cc511dc4ad46c9a11b79bcd258097656527062d4169925bf04e6e9965",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "6c2d59ea69b971908ea45a1fb42de001b35a5eb531ea3c46272c2843cc38ba00",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "2035940e87c324f54dbe838562a4b70ceab524db4c18a96d043a068fceca98aa",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 3600,
      "shock": "rush_order_insertion",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "91fb780e660760ca44baeeed17400ddc6a512f6777f845080f990bee384f9367",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 3600,
      "shock": "rush_order_insertion",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "54cd0d1f6a258d5ca1a4226301b36742a6abe9f1617430edbf398425d37361e2",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 3600,
      "shock": "rush_order_insertion",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "fbf44385a352dfd97d879b814f9aac4f3e9b1412eb7209054ea25f5f729782cc",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 3600,
      "shock": "rush_order_insertion",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "964e8a2182577b8255f5fe7e0d575032ae00205935bfda513e37d704142147e7",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 3600,
      "shock": "corridor_blockage_vehicle_delay",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "801a1d5e02ea05c72ced8706ea0efa47f187efba974ae2d9be28115e0d3335a6",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 3600,
      "shock": "corridor_blockage_vehicle_delay",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "cc9d2ed66a39690762b95b09733096eae8659f0a4411942e06ed0dded699a867",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 3600,
      "shock": "corridor_blockage_vehicle_delay",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "e7613abeeb9d781f588151fe06f444683e2dabaf079aae193069d1500f15eba5",
      "scenario_id": "unseen_asymmetric_spine",
      "horizon_s": 3600,
      "shock": "corridor_blockage_vehicle_delay",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402
      ],
      "primary": false
    },
    {
      "id": "dbd264f49130b453cc15b6842e0abc6150a62678d3fa380531b6d67963def210",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "0a849a505dd80ac675b59c5dccc249fbd01f64572141e650e5cc537216335c09",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "39b89364b6a16e2c2e69194e7f681b46d9c6543e5de8af63a529ba6cf39a2332",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "570c584b9b3613cae66a70059e507f818ea10a49cf41239d3b87a111954c5eeb",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "3803c236baf0260aaef015b991e19f7d4e4ef0eb321a939c19954733cd6fd8c7",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "98e0bd20e1a61477c296d47ab0e9db6ca15ed19e1e4481be1093372ac036516f",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "d23d73dbefdc37c25e04c2f04f5334301077af93cf3cd5dca0f7c14ebbf6c0d5",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "9e9ed74bf6b04395adf5981d3c9afd580a7233a9f0bbeecd3b892068db8841e6",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "87804e8796ce4b4396b99024bf43a6087cc895f677c70a16e4d3b2a96fd2158d",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "a5923bf9bc345804f616c637e5800d142f4c69a4057ffcc509e9c8f8ee92c820",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "61f320914a42a4d211279d11758c47f2ef8d1076344ec803b6677e474dc64a1f",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "e348416a51288dd2385e1680c45d81776be4fdd92031f4152fce991f860b1f56",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "660c6eaaece61ad5b599b943cfc71470856b60728c3c6876f8417c0bb961dac2",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": true
    },
    {
      "id": "f9844e7ee786eafdc987dc0fb264bf786e87f10ea15258fc8841cfd9084ac212",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "209333d3adb137709900866b2da188d291653cfb32f6a720e1f31adc16f83255",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "354c63338605cc9a3c7e84d15e69010aed65f41787c732166ce5248d28c115c8",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "1c08e7008192619785bfe8739becc26e43c432337d5c94e642a119eba2879d81",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "f220d61aa972439b13d33f3ff30e30ec3506627f35918ad9e5fbba7a25b719a3",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "045efcd2ec05d78f6e701bbd383e2fdf3a6190b0a3176d5e0532b32ff144edd0",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "ef9ff9761e753151703bd586386e68e7c9cc3553a4d8932cf70206c5ac53934e",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "33c91b243684146f78f451dfb236a354842a7dab32cde52fd7f05f5abfd6c2e8",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "6d472f1c2bca238c89f0a888bc6c59eabb70a29e58a5d94112ac33a49ceaf33b",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "611f58dccdb50f0780acd3cf2d805410a895da5b71de678cdec7e48e6994c236",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "ef1bf71883074239dcd5d1807c2776ea648e88470073c4359654f597a3724323",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "cf7276857c67350770a07c54f7cb34f6c1c5e08eb275f9e0cc5258b91a2ce840",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "4166910bd0fc769c5054cd8ba2f669f3d4301491bcc1d5ee71403a963cab636c",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "8c38baea8421f602927e7760dbaa39e41a7f87d160623e8c2616900a3520bcaa",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "af48b2787a2300fb731c0b61d84b628944eb7d128f28698d1a74d1f6d10d195f",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Frozen_Selector",
      "falsification_rule": "F2_JUNCTION_OR_TREE_NO_A1",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "a2c4f1f12d479ad8c26bd1fc9b79a68fa427fdb1c3ddefd3e0d9661e9970df2b",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "8ccb23dd8f7508bd106955af22214fbe7ed395528ba5187ad4266bd0ab4809b3",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "3d8c406b031c666d33c303666920a60ef04829e36dd8ff66567acb3690dcc725",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "f2ee5888cb88cad912e459a5b81c9c0a68100ac349a0b0beb78c84cf708b6bfd",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "5d326958830010735a071e419c0575835e3c32367afedec356bb04a9b549549f",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "4b062fd3ff73bf3f11374bf96c315d2e66660482d7cce20448917e104e9f29a0",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "a02bfa126e2368877d64105648acab54b9d39faab3dbd3ecdca28400adbe40b1",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "99601e1b017a7bad47952dd7e626257b08ee4292e88ee015737c5f1b7bef9872",
      "scenario_id": "unseen_cross_junction_yard",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "0616076210bb6b8c9783157a2560ae4589b295d537f65d282206f7bff302e18b",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "9cb8dacec8a64ee1b6a7ccc48a6787f322bf8010a8c4ebcc9f979c4edcc5cafa",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "ffedcf72929197a3e5af5bc59bb705b6009f59ecd3366d1676d54cd38124d7a5",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "b66e460929562223e8d19b377ca2f388815213c21ac193f65eca897793ff030c",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v1",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "c0281cc5c9f878caa5bae5ba5469eba3acfd872b98bf7d08614fcda7e3a32fe0",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "33847caf23361232d832bd25215d882fec60f9f89d0c0c9dce9eaca47b997949",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "a6787ea761e6307cda22b372d60fe1189c30c65be7ff66008a2409f8399889cb",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "25277343afcd8e8069a1ecb82262804085ef6674736b524e2ed92208b6db1aa4",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Ungated_A1_v2",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "1af5c48ff9dac0568a1a1b69872ac924741ce54330cab6a65e7055689c992b7c",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "7fbb6340c48be9b690ceb4c336d542d2efffe39f2bd82b6681db93e6d5fba3e3",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "61fe138145ed03d5ae42253a2e584cd305ff3bfcc7fa3853e023ea80e61af94d",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "aed8c092d7dea790f932d6cf7a862eef38ca19c3a31edc9c68d4f56804f95860",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "A0_B4_Fair",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "2a0a7c8d205b11ba91bb124ccdc372aff6ac33ea2d997258e262e6eb1632568e",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": true
    },
    {
      "id": "0fbf05f16e852f7f11ad813dc179a6b7402fe15b29fc124c0798bac9a45d9b42",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "dd7822b5eb0b28ce7c1f11da43dbe7d4a0c96b75e294c5adfe656f79620a345f",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "1c8b5a04e284da7c9e3357d452a5f202fec51ee7440bc2985bb5ff191de5c231",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "16b7c882f1f0d7d71ab4765901cdb38d7db9af873b1ab32cc7d0ca60221c851e",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "4ca147ee4984a3702f4ad404f32608036076ebeefdbce4ec0c2eee38d0646dfb",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "45cb367bba06e6ffeb369a9137c968c8ee14e7bd7c7addfca5dce6abb9a166f4",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "ba2c0ac7ffaf0519611d5b7c55dd9021d5ec7f01308dd88dd556e0638e31e39f",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "B4_v211",
      "reference": "Always_B0",
      "falsification_rule": null,
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "94e23cff818b9b638ebceed42566d93edf44dcbfa98c6af7070cbe826a1617e4",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_dispatch_A0",
      "falsification_rule": "F1_MULTI_LOOP_OPPOSING",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "f8ee03028a1544e34b13fa8f29ea1cbd084a2c9bb9f4397a69da21fc72494f76",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_dispatch_A0",
      "falsification_rule": "F1_MULTI_LOOP_OPPOSING",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "4a1a7a81ca27493f414d7b60f42952a2a5d15f8815aacc1547b421bafe19bc42",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_dispatch_A0",
      "falsification_rule": "F1_MULTI_LOOP_OPPOSING",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "bd8992412d23dd58fb27643018de6194d5f191b5f407d850a884189f5969e730",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_dispatch_A0",
      "falsification_rule": "F1_MULTI_LOOP_OPPOSING",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "4282df9b802bacc0605ab5c4214e096116578b9f41d4e25f064a0a73b1f61e24",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "38e2b8628bd18020ce3fdec3517c077c15d992250bc0080b6edeba28cb7f2a71",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "27d9007f388c2ea7cca7b1761a0d89a88de7b9e229d978ded71cdcc64714350a",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "4b9c4cdcccc4b0c35287ecb78d9aa42c84c62c40b9f3806b77a8dadf60a659ee",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "matched_authority_B0",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "1230775c43995e47332b2994a452670b0f959108cdd5d867afa5cc3bb3e7d540",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "l2_kit_jph",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "af4207f7869089b5071057404dea0e3afeadc47a8178ac5edda15e64c5717cb5",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "raw_deliveries",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "fe49bfd42e10336e337ae0aeb7b293b5b4b4fdfab2a929ca9d0933d9a2583644",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "reservation_wait_s",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    },
    {
      "id": "aae1b2e2b18358e0b9c2a5cbf70f5f38a8551433f1f2a9c965a505dd5b64682d",
      "scenario_id": "unseen_twin_loop_depot",
      "horizon_s": 14400,
      "shock": "steady",
      "arm": "Frozen_Selector",
      "reference": "B4_v211",
      "falsification_rule": "F3_MULTI_OD_FAIR_DISPATCH",
      "metric": "starvation_ratio",
      "seeds": [
        12401,
        12402,
        12403,
        12404,
        12405,
        12406,
        12407,
        12408,
        12409,
        12410,
        12411,
        12412,
        12413,
        12414
      ],
      "primary": false
    }
  ],
  "primary_holm_contrast_ids": [
    "0d6db594470c54e74fc7f4b033d8dbecfd6e7f0ba267008384343d9f21451c8b",
    "83a65f816b1881a1aa9fee1052577078aba4bea6902e443354451d775ecb433e",
    "822d1c7c48db62f275d3aafaf4e511cd98b25d31a41979355f24a2bf3138c1de",
    "9f7f046a4a5f9527cb22bc57df629a9df0bf1fd747fc95571953e36f9124600b",
    "91ce6ac5e156a9c6227be3cc3e8cbc73ed09948e3923d30e9f480390e26b93f1",
    "4103a87b2cb6b2af9d2b38d465dacb94faaf7cae82d56acff07214e2cda1995d",
    "f90240c94912748cf1cc55265c4c9d1a0381519f9d5c87d923cccc2e7d17302a",
    "660c6eaaece61ad5b599b943cfc71470856b60728c3c6876f8417c0bb961dac2",
    "2a0a7c8d205b11ba91bb124ccdc372aff6ac33ea2d997258e262e6eb1632568e"
  ],
  "global_holm_contrast_ids": [
    "48513c855d1f7a98f9adb4569f95b515dcd0990d24817ab79e879c6476ebef90",
    "2d31f9ed9af80141c7a4a0997208759afc84a2ee7c2ecbf8c03ecba4a36cc8d2",
    "78e8722c22faf37ab2a3a51e1ed6432be33b9d139be22b5b9bf1613e6bd2f561",
    "681665e12f9a5bae24b404a12fcc6cf4bfda433581521137db6526257510c974",
    "0a9e7bd1aebfc266b6a2d4924cbbed7b0f3f035c0d4a4415d5a6d1f267fba716",
    "a5d1b71de5d26ecb077b2d95b317b497fb6dd9f6c95d7bd5fe896a7be11bdca6",
    "2536c51e317d355a005611a7a6efddc1ba126ce414a7d06106976e00bd3bb778",
    "b5cfa70de450d6e33c58d32a998f37cda2a1e208c12f348718b1746505238304",
    "b6f5356d01c24dc86a8d64669beeba00500fdaad3bec27beca2fe36a7be48b68",
    "3f22393ebd966c437c125f7af6db9e94cd0c3b72a612664d4e7afd09f5fff1fd",
    "92e5fac9783aee2635e2cfde7a76617c77463c36a151fc4348c3b954105df82d",
    "39e6049650a2cf4f083943a0d47501a03869dc8dfac54de6a26f8e35ac6543eb",
    "0d6db594470c54e74fc7f4b033d8dbecfd6e7f0ba267008384343d9f21451c8b",
    "68fa9a20cc1a67cb628bdec7890bf8ad0eb87f091a10d9e914ab69c5d11bc255",
    "30774c8353d4f42380a6d7014b9a4756841719e5e553989dba1ff4d9141f9bee",
    "a67b7d81ab1ac490bce7353fb6fd511f3fb75edbc292c3beaf833fac9b65edd4",
    "e48f0da3d9e1d0b81c13935e38cdee8e185a22141b5cc43e9a581bf04569e8a8",
    "a06ea7283ebfec61ffaa20ddfcd576b7172702fb13cfca8ca4e8398d20395aa6",
    "247b944ce5fa983a7cc790af9b9c2e473ca7603b9ddee482a4f7d608b5c75cc6",
    "cefb3390492c5b087c0de07dab58c2d5f408e564f0272ab11064f03b81af4ec9",
    "2e815aeb859ef92cd2698485bc203468db87ff00bcf6b0c076a6b5dd85fa5600",
    "471d8661eb6b4363d8ebde77fc99d02c3c7f1aee5185e44282b2884fff5086b6",
    "4af6aaedf6f934a33d1239673d73a530728f80ebceb63caca83b9af1a80e171e",
    "39b081d6a5ea82ce3f891cd992aac7c7d0f17a05a2ff5d44edef07716f4e5b05",
    "94600d298097bd477be6344c8727b7b887a2fa3b4a1f313adec7f0bfe88398ca",
    "dfbfe2c694b2beb629cbfee29211ffd3f5b816632f58f347f6df37b5cc124989",
    "bd0d1e0be971427b852bd686bfccd8ea142e8ca64ba2c1648840728f0df2ccb2",
    "22722813cf102eb63dd237ca03a4e178dac958a6e419fb76e133032f5836eeff",
    "0d089350414665862506f591aab330ae667ddb6728917868a7058d04b06e3a2d",
    "2974cee48be8cf53f7b184d615e065c8cc28d2d76a0e33da2c168e7ae3f4f641",
    "d6d3c5e361b36e030b4ee6b918cbab63e44c250c470c9877339c8da423996447",
    "57463a34f7a02c288382ba13afcda97c4afe71363499f97ceb3b86d19674b645",
    "c16139e68e6017b087b6d80fec4d74966e525ad992fb62ba6ad33b7c1b953c2d",
    "869cc07e5d746ce2d3272ae0eb60b11e9ea34e5c72d9e67138101afcf57ae6ee",
    "89800e7e225ebcd92237375714c0d218244c1206688bc79e05c03852a0f96863",
    "e0216433a2b00fd8f687efe98e44dcfa3cfce5433a0b0824e2d653f5bdd50809",
    "380352e5abbec6182a90a831d3d3bbb1cec85774ad5fc8552522a6897f7e4797",
    "7ec269eb012b4123bbbeef50312c86487793a79e18cc9f3789a8029ac671e7c7",
    "3a78d1408fb8ae1390294820a72c8aa35309c9aa6b16c055c2989b851fd9b789",
    "63227e14f751251610ac78364ab922452892068bd9dc0155a046f147a275872d",
    "0a03ea3ee6835789c90e0c65ae53ef151faf2fa1fbf2b87c97ed296732cf1233",
    "8b1bb618aa5a41b6d816ad53ee38f25aacb8831154fdb8593a3f277cff5d2fa8",
    "d1ffa647be47a48c66200f8e1bec8f113fe874cfb912fcb3f46f6229a8ddc4b5",
    "31c625eea0a4f818a465a0232c5830c305fda502125198f5f1e530357950bb00",
    "5233dcb27015df532c13089416ff78b7aa71b0bba79719d04bd78a71c0e0cdd1",
    "61dfcfaaed9319a70d6b221d8c930773f11b53bd0a7b5408c0934f37b7587068",
    "8971fb41627844cbcddb4f70cd1a8ec3c76af09dfce54f15768c5a8b22238f59",
    "166c6275846199d7443eab6695c689983bc01f6ae48c18781e2f90ef918cb24e",
    "9e6deafb962a80e0314b96aeae4e82ff5591f51bf6d3524b56ae28b94cf285af",
    "d41f40745c4569a196f7238c127ff0f94861119b5275bedfbc4c6adce0782b18",
    "35ed6e332cc9a9344dc48693d14d4bbfe1d7dd88c42bd083cd22bd904036cf3a",
    "8da2ba413ca8ebee5d5ca559cc3945a7676a74242e87ba28356303e46f5a1b0d",
    "1ce6d5a6b4e5e82328990e919e3a8b06c6d9ac44c9ad018084b2ff3e14be43ee",
    "f90c6a9a17df274a87f303de6ad19d861a4406143d193114b34dd13f9ce1067e",
    "a0642fb2520d934d3bc2af0041d426c65fc8e4cb1bdb345c83fbc7bd624ef478",
    "9e6c785b4e50e94e707d182b9e2d2597eb1d2fb2a552860656352fa4d9bc190e",
    "83a65f816b1881a1aa9fee1052577078aba4bea6902e443354451d775ecb433e",
    "73659a00b4917fcba7055f3402d9f6138770e0d15cee8a6cca569cc6fb55c1f8",
    "a1904001db006c5411dab1bcd5b4f148c05a5f5032ae9806eb588421125d1a6b",
    "7502f62eccb79870fa1e26423218b4ad74b09ba755c65c8b36a4866dcef0f793",
    "01c9d1742db03cb0a5555af4cce86982c4352476985e8f56703cb670e05c97a6",
    "88202126e52d4d2f8a7193e9619bf8aa261eee3a1f6a72fba03658a231a26efc",
    "27bae87f2628571eda3a8f1b991117b9b1f6c876172270bdfb2ee8970dcf695a",
    "870378f824b423a62f07b3b0772aa23a0376872efdb8c9c63a9b95e5771357c3",
    "f2370b92f7cc23126c489ba657ca35f6510ec361054ae7d742d8b8cb2ef96305",
    "54a66650e78cf8480cea3793e169bbe39e79c15fb3e86d1d28d0e1bbabe84e47",
    "02bae4e49070e76c181441166d2b2c267907def8c605e00d526e043fb37b7e58",
    "8803c4c2e283b84fa8d6cacbc7cef23da6c171fc2d96624b41957c8cb75e1572",
    "cf9351c055fffc34f0993e500efd3c9511373f434097e5996552c80a8f63e88c",
    "71d939f7e71e957d57ab4dd5acf25166015d58f40da5ebd2f85fef0f767b9b75",
    "5f0deb8877771f456a6e82890b8dee5399cea9f875c4c388173310125fc9afd8",
    "b05e68f4811f22f71745c3a98375dbb8546f31d22b28ccfec7e94462e8c1f260",
    "68de5eb58bb9d280fbe1097e598ca370fea0604751cdf3df187225414a679652",
    "8130874d65ba5a2f59850449b95aa48fa47f4a17f425b7f2f51ed91652392c1b",
    "b6401aeb2b9fd1467506f64d606feab34d3ae9815bee63b85b4bd7d6dc5734cc",
    "d6d8ea630d387c1a2ed67ccc6321dd3187ac7e5fc8bfa1d30b9020676256d533",
    "55fb7972b2d222adaa3d9cc33ef516e81b98d9af1951fa08b4b3e0808c321001",
    "8bc87622e3d3e5f7936695b1cba5921b4bbb7a291a524d50da85e89b37e0d534",
    "d8fe29d48b2b05f44f35f5d7978d8bfca68fb7448c3bb625f788ead0113f6c26",
    "de62cfc0b3f0f96269d39968e646f0ff1c8dc1d426a5943a333c96d822836116",
    "dd2642d8c8d5ae6a3144de72acadc886c7a659ce568f8880d635af84a8b53389",
    "7e0ea988083061c91b6c1413e2c8a46000b7de1b2aeb4e2c85f6bcc1647ae0a8",
    "47d0c087974abc1cfe49cdc03a85f64eede21b970952a512605408c82f7405d9",
    "db734130f7ba33d0202d1eb63243366e95e8c3bcff34772d516b30d15d849b37",
    "822d1c7c48db62f275d3aafaf4e511cd98b25d31a41979355f24a2bf3138c1de",
    "891bdd346ae1ac0e6d76c5abc359a48f21c4307858a98a7805b245b221e6c279",
    "7686ba7e5abd699168d223c5c7955ab79cc2592765e4747dcb1dbe0af6b45e3c",
    "2d18a8daf462d119f4b1a6e6606ce855b4bd89ece7bee2bebc756a73524ae3a8",
    "beeb818b03b055580d623cf5976f470f05970e20453640514db0bfec5845d561",
    "221088d15d50ca2bf6f60e6d8adb6c6426ffdefc65838a608e96d3e95a27ddfb",
    "83f2c99b624052687c62b7b25cb99629fb19af60dbf70c49a4ad53aed516a381",
    "ab1e13fec57b446c319905a363d8a8a10b928c491b5b5d51f9b700f968cc85e1",
    "887a8f1f02c22a55f111a923a68c5ec202c8318474a39ddc0cc64a3d9222647f",
    "7f74ae46b0ba5d730bf00dbb28cf4469a3e954c14d41ad56f53df00d170fddae",
    "56634dcdb7f1aaa32a768d7e745a7e7bd75a79a83c039d181d9ca7f9289db4ca",
    "55e010cd21c2df6b38499d12d0f4031a104abfe090e9601ef4f9cfe7e29934cc",
    "c1803239345a2da038eb53b5428ec42ef918570e934b3a6c81c7ac42a3317f56",
    "4bd33900448559a5d2b11f9a944158fb704cdfeaddfb6880c41694b4c7141fe2",
    "b87678bfad6df96d5ed39283503c3ef1aa36dca04a42d5d02fd189a376cd4c09",
    "a128c9d8681aaf7fde0591e4f4b6085907dcb53df3d43aa11c377c491ff3b689",
    "d111de6f4a8437a446b71b31264407247cccda39fd4a2153e37b377d665c0e05",
    "89b31be8ee3d0a0ba8ca7c4642e0db937d0cf4d7054fcc9d49ded694cc47d45a",
    "cb39b140558337f1382a3abe0c330204ccabb92fd393763b4250ed33e343c00b",
    "505f92ba82b72682ecfb5359ceb6ca194da308fabf82412e0009bce6fb5c9a97",
    "47b80e0c93e7e4e5d856d1525a420b3de14823deb3661d196a8648daa1042ad6",
    "e2c82453cf0a5cf85e9c1c33616905aec83e906ed19537275431d6dc1cffeb09",
    "320acb64988af40133db9f0125731f905cde916808957b55b2bc1c1402f926bb",
    "31fc58e8a06cb49d967c47b766be395429809ca5b97de88f9a2a4e39e875abb9",
    "f8c15c3b19ba7756a8c6d7d45450705bb8208a906381d57ba1baaf8a53c3dcb8",
    "e8cfdd447dea7023414c4dcb1162aaf2edea46de0b00deb09d8a84673a3ff421",
    "88a2e26ebcdd81a7e92b691e8ffc0932e780a098a5ff3188321523efc922ad98",
    "f26f962cd71ca17af4717e64b6dbfc5d27b5b59b6aae756a6baad8a402b98f7c",
    "9f7f046a4a5f9527cb22bc57df629a9df0bf1fd747fc95571953e36f9124600b",
    "fd7e12bdee037275a97151dde50afe6e0ad0e5a24f20760193e1bdb9ca11c1aa",
    "9fed3c8cd11bccc180ddb32c315b356573bdb3b8e8281d05ba75a2e4b0959dbb",
    "053cc3fcf22b900e122528647abe7abbd657a3d6869975b74e7bd7b15e30d939",
    "2e04d96a3eebb4c06a6e90c83656e309902bfbdf3ab63123dd480324cd05e089",
    "d56594e767c5002e15bd9d110b1a8b81d29672978c18e20c1948f43e72dc8e1c",
    "a04af9c01239546dc29d5b6743f8f130633444e7b64e07471ab806e2a9309801",
    "4543aace9b4eafa97e49e3ef7d7c107c34db4fa06d2a1eae756fd8e8fed7ba80",
    "76fedeb71ef904b715e91ab048548c08c38da920994311607cb0a947d63c1bb9",
    "c66d6196b95ff6f6f34010a42bf1c547adb9cc9412507c0b1618d627765a306a",
    "31453f1cc04b68ac0e42eb3ddc1afdb9e75d6c43d1364047c82c883bbe93e1d5",
    "6126a6c35fe9111c1c3e2c8a63b727d84d78a24bae6242d40c9522e6b16d8b0d",
    "84da2a341079a346ee0e040341fc9746c1ef754f42ba958a6f34ed5f50dabf02",
    "aa18a36a501d51c6f4ae1102182daed957b95d42f3e682cda2031bd3a7f19957",
    "d35144542a607099037d8a7283e2171d97bcd8b458b506b6e90f3bb7052f3d43",
    "017805989088b02f0620c6b4f0d4e1f828f291c6bf4bd234b2bf32fb94004738",
    "6ab66928d33a1abdd2e77217e3aef94c0a911b164bba50a57bd0db3efc61972a",
    "a698784b3c022ec5ffb46df591116b6a3c333596762ead3fcd09c78f25fa4627",
    "0729b785cc5a6129667f7ac9b768c149b6f18e18c53a1e10603612f43f67bb53",
    "cc7af85001fec093e6e89b955e3061cd3f1ecd515b52b4536c0668ee50b297b9",
    "724e3fcb45b69aa3a3811936dd44830adfa39aa326e3a8c3118c72ee0e76f8ba",
    "2e7d7ed8b4bd3576a508c268c3be425b76819116384ab82c8ed0a68a2d4b8806",
    "c2377d181d640b1d102f0e4ade540e987fc390e3a84f05dbac502164b497d26c",
    "31e4aaa4d0d659b756d40ae1f2cfa9ee16a3cb6537cb49c6c1118b1d821eafaa",
    "25906087d186ed15134075ad75d75bcb3b9cc4da2136c76f676a2c797740588f",
    "be39058d581a55c5788f6ec8f94a8cf2f8561529897d648090cb65c36a664491",
    "a35e14caefb4d11811de33858c5067a3f0dfdf8b695fa16626caf9c36d388c68",
    "b4c04761a5ec501666387ce61bfce4ca6e64be98cc9a1bf1653b4788c4044265",
    "60b5b94f27111f49f723a0280f7570fb08c9ace602b6ccb436fdaef173d7c178",
    "c27cd08638d8acd142fde38f8f85d6cb8dfd82f0c022869609f3e02d9854153a",
    "b62bc107c8d1e27268624413ff344280b8eca288eae99cea98353b7cd0ecff01",
    "eaed9a8374e6c7e609947c22004d5e0577b988a28685e0a494f90c6c5a28f45c",
    "a553420240f5e341dbcc6a6ead24ce5f61308744acb95f09c3bd101e010fb075",
    "493b3b253c64de56262b5a18f3885a8db8c368476a7e2a53c7243354359974e9",
    "19c57f6a5dd34c2b0c229fdb264fb1434d448c4822a0ebce921b9003b3402c74",
    "013497784e4f30395f88a853b6730dee0124a36cde489ccfe0cdb2fae7ae3d63",
    "91ce6ac5e156a9c6227be3cc3e8cbc73ed09948e3923d30e9f480390e26b93f1",
    "8b9e95fa81bdaff958a67a1ee5497ce0984fe40231f15980b354cd4e22c97aab",
    "b31f3345a7fa3ad3d12cabf74d964f81a8930a19e65c800a69753f83f7ff1fb4",
    "acc3db68b6c961e4926719d7edbcc21b1e0976ef3b3d9a69dfa27f73269c327e",
    "9fa3452486177a39bd8df34205786947aa6024534e40ad4422da19c6c29408ab",
    "49a244baea5c4516f5504caf4baeb5e3e9b1da0476942235cbb09423a89b63ea",
    "a512478f45009e0b8cdc3348edc42815fda09b07c83005ad89ad5c9433fbc31a",
    "290a5191dc9ded57f1b066d4a8b1d69f5539f159a6271c437b6ac8121b65908f",
    "71db33b2ea98fbe4dcfbc67ab49164c2a8dffa8a3193e2ae58ca5cd4591f814d",
    "4932ecd260113d219452343649779f46a676d83f6c140004ce2551d6d2438b6b",
    "e5d4179937bbef9d2275f51a891e1c32bcfbe9f35e356fe26f225f749a59f16d",
    "f189575875eb904223e2c6aecda9ff0de69dd45eb5b8d3a12344f2e1c1ef537c",
    "97f05b7c90315c7194d513b58d2887c5b17f30874430b823c474e7db7c45cf51",
    "3dc0d8883bc759fcbb37ccc773761e7287ab9b7f4128141da842cd58a4eba3bf",
    "d6ddffeb5941ac6b8fcb4678347929212773077eadc3bef5562b1619a6176937",
    "8f1178f0385f28227b31a90eae871e48e4b670f835ad53372e71ca126b84a370",
    "ad52d7de464ed2952b9f31d04c6fe234e8933639aa8927db99fd4750dbd68653",
    "901bd298e19137feb19320a4d3804feff85c83428a6ac64e7a04865e3ec47060",
    "60c14d6e5d0894bb63fd742bff3eb6e81a7225ccbab06248af8362619bcdfc54",
    "b0b96091d45119ffd092394a43c4596f406df00ccb43c3da4ebc37b30d9005e4",
    "3d6ad95803aec7ed314cb56bb2a778ef631cefa2fb14f1feef1a079a32606b85",
    "a2c02b4d4c325e271a95ecc8042a440e509413cfcc2eae8c2794593d681f36b5",
    "23827a352c0767899e0e13245ac71c62f53dbb4f4267464d8f99b5ac186b6ace",
    "2a14bf949ecd326ef9d4b6ee4070d2cee6f87af2719678b1582c85ff6fd7e851",
    "08954bec92761c9780cd3746e299a03d3203ab6c63387046d2bc2946cb014bb0",
    "d4ea8deb25e89f01880a73cbba305d50d398a8778961dd6bc1b95cadaf8b0247",
    "21a7d80a26eee53d7133fb57338746aa86ddfd1b54fdfd597e01cb7af41d6e4e",
    "6daa4028092407f1ba7ac39fd0eba8503b71c3f558e15a9dbce08f8a8f56476a",
    "4103a87b2cb6b2af9d2b38d465dacb94faaf7cae82d56acff07214e2cda1995d",
    "29fb87bdeee9bfe395a74498d4734138f402d35301074b0eed6873fc8791ef71",
    "a451760e6a3cf13263bd9bdc3cde26518d86014c91c2b734a49d12ec280ab0a3",
    "6f44975a7ec833a6a9ffd8c239201bad46bfbe4bf1e65a442a88180773db8884",
    "eb69216de3a73a7a5bd61260b566cf7c28d2be673c94aea2246e31b844de7057",
    "0c7ba66ff634b5afa8d95f54301800808c1096a339ebb93e956b91cfd8cc8d6d",
    "f5459d01f67c14c2f75736515bc7d5358a33db413943e0b95b913e523391f3ee",
    "a79d15a3cc1c17da3956c82f4d4a301d9b5c40769c68f9ae6c068933c30ddc2c",
    "02470bdadac0122191b3c9b2552139eabedde51bd5e93bf05aa5b3154135a51d",
    "dae40c2062e8a0687884f4f0c08148f4a829e9807c909b8e7238f82728a128b0",
    "01cebe8e595d60ff6a55307a0d19ec4ff3cb1aff36be1855d1709c7d4929608d",
    "82baa4a519eafcb9f67f5ecf3f84570a68969bfcf0008eb6c4a0060dfbd0ac6c",
    "53fd7aa2afcda7347a0293055fb094a41fa3b593d60bfcc4624ddae49587bac0",
    "3ebf0dc8371c4ac3d142110980bbd7ad60e84374ba7f4c85b2d5520350c9a3c7",
    "8afc145acedde702a6e68541cf23a56f0ed269750ac44e72b006e8ce15f5d015",
    "56489dcf656383a5020aafb5c0adb2af81c24f0e91ce3c8f80e3a6bf80c46fd5",
    "d8a6c549119404d64e4f243931058e0c35fde1dfa8a1e81b9c4637c7e9b15469",
    "bbd42f00b5eb0f65145723fb86010f3b53cdf94e412e216e23738d37c835ab6e",
    "1601e72c4eb13d88b07a00530fed0fb389f34261f715139e3123ae5e0a4b39f2",
    "5b74a2eeb435237ccf54e53c55d7ac697c960019ff598d8b161eaef40457f5b5",
    "53c4d2246ab5d269a2f8e964c4a35581998f9961cf2419e3c0d6fbd65a306a69",
    "df65731ac2e18959546d1f6e0ac2769d45a45549eb2cd14d1013c38893ae2581",
    "ebdbb74ec442aa13f1993ffd2bc534c6e0656f6bc9b44341c5d66d007e630cde",
    "9401a63155051379a07890e695ad8dd5cbcb9bb51538997ec03f01af354740ac",
    "9cd696adfee524a55843ce82908e275c6c07c5c5983051de922f859c585d97e6",
    "522dbc599eef7562a0b81cc030a52d05f3ef58a3ca7cf0e0aaa2eb0964194049",
    "f3c908180d88d158c9ff15e97cd16f7af415f963ad056d0743a47fab8da23d9a",
    "56cbdc08bf36f5906dff5cb268322c6bf557ecc6421c0affe601594777959293",
    "f90240c94912748cf1cc55265c4c9d1a0381519f9d5c87d923cccc2e7d17302a",
    "baa2cc4f0a81886d207c91b10783a17dc637f2f7c8c52b3ac76af342c55d7cc1",
    "75fb1c79b867eeaa81ef14105ebc3b9342347ab6d414277b9efe524774af10ab",
    "34f3686ea2e31846499735513531ba0d12d93020debc4b49a274d60547346346",
    "b58050d372578c04c18394208687fa6bbb5d505e88c7299c7d0748737b1244e2",
    "c8d3e686c5c9cc85b10296190a3e834f25f6545dc601e73d9bf657fe54f67426",
    "bb4b2b5280c0ad9f7d8fbcd4b76745f956d8688d884aaa4727dafe25ea564310",
    "fbc68955d4128fbd71608770feb3ce5c9a5f6ac59ba82a6e91550625e189d40b",
    "ed84aec5d0c50fec47e8fa0df693acd4504c2ef35c2e5e318215325a6752d194",
    "fb7d49071b1a15101c45f136231c9cf196d220015a1cd21dd846d285e71e465f",
    "44d6ceb1c5670189536dc5f3d78574f35cda4fe139b2799bb69970f47823c4bd",
    "890681aea3aa7cd3389634f041815a1a010d285be10f4a04d8ad45740ebc1d77",
    "ab9e6ece2ef17521f57608ae2b59b5dea483863f1d1ca388874130baafc2bd6f",
    "9c64b6d78bec8c6c7d61fee2394771712357da0cfdaf8849b3c6d332fcef2c64",
    "7ce46b11999b0e1a7b466412c14bc04c9e6577b6740e61c0435cb1916b6b0230",
    "f68b30437591360d5df50106710ed2eb02ee131dcc1cc7f6b8959ede5e5fa0dc",
    "26ccb0b6d88cd266b68de3bb88d7e3103b7ac372b9622ca1a89def4816aee62f",
    "11e9c74e6ecbfe7e150bdd6952ec604cafe1cdec99be4a71169b8a00e4273f2e",
    "22e974dbb7b5dca9b69e2826b12c222849f61fddadff5af760d49521784b8e44",
    "2b5a2bd83e18a4a8d569d134f2cda8d6438e8b406db89f2dc45a6aba7df3d00a",
    "7632b5c05daa056ab7a23cab4839f85fbfdddbd55790455613a6020de01b87c0",
    "0baf92229fe6ba6481cac0cfd1149526f19ddb3a999807a6c5ce8043ad8ec2b2",
    "2d3acb6cc511dc4ad46c9a11b79bcd258097656527062d4169925bf04e6e9965",
    "6c2d59ea69b971908ea45a1fb42de001b35a5eb531ea3c46272c2843cc38ba00",
    "2035940e87c324f54dbe838562a4b70ceab524db4c18a96d043a068fceca98aa",
    "91fb780e660760ca44baeeed17400ddc6a512f6777f845080f990bee384f9367",
    "54cd0d1f6a258d5ca1a4226301b36742a6abe9f1617430edbf398425d37361e2",
    "fbf44385a352dfd97d879b814f9aac4f3e9b1412eb7209054ea25f5f729782cc",
    "964e8a2182577b8255f5fe7e0d575032ae00205935bfda513e37d704142147e7",
    "801a1d5e02ea05c72ced8706ea0efa47f187efba974ae2d9be28115e0d3335a6",
    "cc9d2ed66a39690762b95b09733096eae8659f0a4411942e06ed0dded699a867",
    "e7613abeeb9d781f588151fe06f444683e2dabaf079aae193069d1500f15eba5",
    "dbd264f49130b453cc15b6842e0abc6150a62678d3fa380531b6d67963def210",
    "0a849a505dd80ac675b59c5dccc249fbd01f64572141e650e5cc537216335c09",
    "39b89364b6a16e2c2e69194e7f681b46d9c6543e5de8af63a529ba6cf39a2332",
    "570c584b9b3613cae66a70059e507f818ea10a49cf41239d3b87a111954c5eeb",
    "3803c236baf0260aaef015b991e19f7d4e4ef0eb321a939c19954733cd6fd8c7",
    "98e0bd20e1a61477c296d47ab0e9db6ca15ed19e1e4481be1093372ac036516f",
    "d23d73dbefdc37c25e04c2f04f5334301077af93cf3cd5dca0f7c14ebbf6c0d5",
    "9e9ed74bf6b04395adf5981d3c9afd580a7233a9f0bbeecd3b892068db8841e6",
    "87804e8796ce4b4396b99024bf43a6087cc895f677c70a16e4d3b2a96fd2158d",
    "a5923bf9bc345804f616c637e5800d142f4c69a4057ffcc509e9c8f8ee92c820",
    "61f320914a42a4d211279d11758c47f2ef8d1076344ec803b6677e474dc64a1f",
    "e348416a51288dd2385e1680c45d81776be4fdd92031f4152fce991f860b1f56",
    "660c6eaaece61ad5b599b943cfc71470856b60728c3c6876f8417c0bb961dac2",
    "f9844e7ee786eafdc987dc0fb264bf786e87f10ea15258fc8841cfd9084ac212",
    "209333d3adb137709900866b2da188d291653cfb32f6a720e1f31adc16f83255",
    "354c63338605cc9a3c7e84d15e69010aed65f41787c732166ce5248d28c115c8",
    "1c08e7008192619785bfe8739becc26e43c432337d5c94e642a119eba2879d81",
    "f220d61aa972439b13d33f3ff30e30ec3506627f35918ad9e5fbba7a25b719a3",
    "045efcd2ec05d78f6e701bbd383e2fdf3a6190b0a3176d5e0532b32ff144edd0",
    "ef9ff9761e753151703bd586386e68e7c9cc3553a4d8932cf70206c5ac53934e",
    "33c91b243684146f78f451dfb236a354842a7dab32cde52fd7f05f5abfd6c2e8",
    "6d472f1c2bca238c89f0a888bc6c59eabb70a29e58a5d94112ac33a49ceaf33b",
    "611f58dccdb50f0780acd3cf2d805410a895da5b71de678cdec7e48e6994c236",
    "ef1bf71883074239dcd5d1807c2776ea648e88470073c4359654f597a3724323",
    "cf7276857c67350770a07c54f7cb34f6c1c5e08eb275f9e0cc5258b91a2ce840",
    "4166910bd0fc769c5054cd8ba2f669f3d4301491bcc1d5ee71403a963cab636c",
    "8c38baea8421f602927e7760dbaa39e41a7f87d160623e8c2616900a3520bcaa",
    "af48b2787a2300fb731c0b61d84b628944eb7d128f28698d1a74d1f6d10d195f",
    "a2c4f1f12d479ad8c26bd1fc9b79a68fa427fdb1c3ddefd3e0d9661e9970df2b",
    "8ccb23dd8f7508bd106955af22214fbe7ed395528ba5187ad4266bd0ab4809b3",
    "3d8c406b031c666d33c303666920a60ef04829e36dd8ff66567acb3690dcc725",
    "f2ee5888cb88cad912e459a5b81c9c0a68100ac349a0b0beb78c84cf708b6bfd",
    "5d326958830010735a071e419c0575835e3c32367afedec356bb04a9b549549f",
    "4b062fd3ff73bf3f11374bf96c315d2e66660482d7cce20448917e104e9f29a0",
    "a02bfa126e2368877d64105648acab54b9d39faab3dbd3ecdca28400adbe40b1",
    "99601e1b017a7bad47952dd7e626257b08ee4292e88ee015737c5f1b7bef9872",
    "0616076210bb6b8c9783157a2560ae4589b295d537f65d282206f7bff302e18b",
    "9cb8dacec8a64ee1b6a7ccc48a6787f322bf8010a8c4ebcc9f979c4edcc5cafa",
    "ffedcf72929197a3e5af5bc59bb705b6009f59ecd3366d1676d54cd38124d7a5",
    "b66e460929562223e8d19b377ca2f388815213c21ac193f65eca897793ff030c",
    "c0281cc5c9f878caa5bae5ba5469eba3acfd872b98bf7d08614fcda7e3a32fe0",
    "33847caf23361232d832bd25215d882fec60f9f89d0c0c9dce9eaca47b997949",
    "a6787ea761e6307cda22b372d60fe1189c30c65be7ff66008a2409f8399889cb",
    "25277343afcd8e8069a1ecb82262804085ef6674736b524e2ed92208b6db1aa4",
    "1af5c48ff9dac0568a1a1b69872ac924741ce54330cab6a65e7055689c992b7c",
    "7fbb6340c48be9b690ceb4c336d542d2efffe39f2bd82b6681db93e6d5fba3e3",
    "61fe138145ed03d5ae42253a2e584cd305ff3bfcc7fa3853e023ea80e61af94d",
    "aed8c092d7dea790f932d6cf7a862eef38ca19c3a31edc9c68d4f56804f95860",
    "2a0a7c8d205b11ba91bb124ccdc372aff6ac33ea2d997258e262e6eb1632568e",
    "0fbf05f16e852f7f11ad813dc179a6b7402fe15b29fc124c0798bac9a45d9b42",
    "dd7822b5eb0b28ce7c1f11da43dbe7d4a0c96b75e294c5adfe656f79620a345f",
    "1c8b5a04e284da7c9e3357d452a5f202fec51ee7440bc2985bb5ff191de5c231",
    "16b7c882f1f0d7d71ab4765901cdb38d7db9af873b1ab32cc7d0ca60221c851e",
    "4ca147ee4984a3702f4ad404f32608036076ebeefdbce4ec0c2eee38d0646dfb",
    "45cb367bba06e6ffeb369a9137c968c8ee14e7bd7c7addfca5dce6abb9a166f4",
    "ba2c0ac7ffaf0519611d5b7c55dd9021d5ec7f01308dd88dd556e0638e31e39f",
    "94e23cff818b9b638ebceed42566d93edf44dcbfa98c6af7070cbe826a1617e4",
    "f8ee03028a1544e34b13fa8f29ea1cbd084a2c9bb9f4397a69da21fc72494f76",
    "4a1a7a81ca27493f414d7b60f42952a2a5d15f8815aacc1547b421bafe19bc42",
    "bd8992412d23dd58fb27643018de6194d5f191b5f407d850a884189f5969e730",
    "4282df9b802bacc0605ab5c4214e096116578b9f41d4e25f064a0a73b1f61e24",
    "38e2b8628bd18020ce3fdec3517c077c15d992250bc0080b6edeba28cb7f2a71",
    "27d9007f388c2ea7cca7b1761a0d89a88de7b9e229d978ded71cdcc64714350a",
    "4b9c4cdcccc4b0c35287ecb78d9aa42c84c62c40b9f3806b77a8dadf60a659ee",
    "1230775c43995e47332b2994a452670b0f959108cdd5d867afa5cc3bb3e7d540",
    "af4207f7869089b5071057404dea0e3afeadc47a8178ac5edda15e64c5717cb5",
    "fe49bfd42e10336e337ae0aeb7b293b5b4b4fdfab2a929ca9d0933d9a2583644",
    "aae1b2e2b18358e0b9c2a5cbf70f5f38a8551433f1f2a9c965a505dd5b64682d"
  ],
  "statistics": {
    "seeds": [
      12401,
      12402,
      12403,
      12404,
      12405,
      12406,
      12407,
      12408,
      12409,
      12410,
      12411,
      12412,
      12413,
      12414
    ],
    "shock_seeds": [
      12401,
      12402
    ],
    "shock_names": [
      "rush_order_insertion",
      "corridor_blockage_vehicle_delay"
    ],
    "shock_builtins": [
      "Workshop-E",
      "railway03_slp"
    ],
    "shock_unseen": "first scenario ID in sort order",
    "primary_horizon_s": 14400,
    "shock_horizon_s": 3600,
    "arms": [
      "Always_B0",
      "B4_v211",
      "Ungated_A1_v1",
      "Ungated_A1_v2",
      "A0_B4_Fair",
      "Frozen_Selector"
    ],
    "shock_arms": [
      "Always_B0",
      "Frozen_Selector"
    ],
    "minimum_unseen_maps": 3,
    "unseen_od_input": "Unique authored dock-to-dock od_pairs with optional positive integer weight",
    "alpha": 0.05,
    "test": "exact two-sided Wilcoxon signed-rank with midranks and zero omission",
    "primary_family": "Steady 4 h Frozen_Selector vs Always_B0 for kit rate on each fleet map",
    "global_family": "All registered pairwise endpoints including primary and falsification contrasts"
  },
  "frozen_protocol_sha256": "5de48380e073ef5a05c2bfc9bf529c20cd0e01c5c9c67bc5b7f860b5785dd1d8"
}
