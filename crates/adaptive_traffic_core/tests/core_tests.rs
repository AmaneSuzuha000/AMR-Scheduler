use adaptive_traffic_core::phys_shield::{
    BoxObstacle, CShieldCircle, CShieldConfig, CRobotState, RustWorldMap, shield_filter_unified,
    step_dynamics_and_swept_collisions,
};
use adaptive_traffic_core::time_varying_sipp::{
    AdaptiveSippParams, ExecDensityField, TimeVaryingCpsSippPlanner,
};
use reservation_core::ReservationTable;
use spacetime_planner::{PlannerGraph, SlotCongestionField, SlotFieldConfig};

#[test]
fn test_time_varying_cps_sipp_waits_past_transient_congestion() {
    let mut g = PlannerGraph::new();
    for (nid, x, y) in [
        ("A", 0.0, 0.0),
        ("B", 2.0, 0.0),
        ("C", 4.0, 0.0),
        ("D", 0.0, 4.0),
        ("E", 4.0, 4.0),
    ] {
        let idx = g.set_node_capacity(nid, 2);
        g.set_node_coords_indexed(idx, x, y);
    }
    // Two paths: short A->B->C (2 steps total) vs long detour A->D->E->C (9 steps)
    g.add_edge_with_time("A", "B", 1, 1.0, 2, 2);
    g.add_edge_with_time("B", "C", 1, 1.0, 2, 2);
    g.add_edge_with_time("A", "D", 3, 3.0, 2, 2);
    g.add_edge_with_time("D", "E", 3, 3.0, 2, 2);
    g.add_edge_with_time("E", "C", 3, 3.0, 2, 2);

    let res = ReservationTable::new();
    let mut fld = SlotCongestionField::new(&g, SlotFieldConfig::default());
    // Heavy congestion right at B during t=0..3, clear afterwards!
    let a = g.node_index("A").unwrap();
    let b = g.node_index("B").unwrap();
    let c = g.node_index("C").unwrap();
    fld.add_agv_transitions("P1", &[b, b, b], &[0, 1, 2], Some(20));

    let planner = TimeVaryingCpsSippPlanner::new(2000);
    // Single-departure (earliest_dep=0) gets hit by high congestion on B at t=1
    let r1 = planner.plan(
        &g,
        &res,
        Some(&mut fld),
        None,
        a,
        c,
        0,
        "EGO",
        30,
        AdaptiveSippParams {
            alpha: 1.0,
            beta: 0.5,
            gamma_cps: 10.0,
            gamma_exec: 0.0,
            time_varying_cps: true,
            use_exec_field: false,
            multi_departure_k: 1,
            pareto_labels: 1,
            bottleneck_boost: 1.0,
            goal_park_steps: 1,
            goal_park_until: None,
            max_expansions: 2000,
            exact_wait_dom: false,
            event_driven_dep: true,
            adaptive_k: false,
            deadline_us: 0,
        },
    );
    // Multi-departure + Pareto EA-CPSIPP can pause briefly at A so transit through B happens once congestion clears
    let r2 = planner.plan(
        &g,
        &res,
        Some(&mut fld),
        None,
        a,
        c,
        0,
        "EGO",
        30,
        AdaptiveSippParams {
            alpha: 1.0,
            beta: 0.5,
            gamma_cps: 10.0,
            gamma_exec: 0.0,
            time_varying_cps: true,
            use_exec_field: false,
            multi_departure_k: 4,
            pareto_labels: 3,
            bottleneck_boost: 1.0,
            goal_park_steps: 1,
            goal_park_until: None,
            max_expansions: 2000,
            exact_wait_dom: true,
            event_driven_dep: true,
            adaptive_k: false,
            deadline_us: 0,
        },
    );
    assert!(r1.found && r2.found);
    assert!(r2.arrivals.last().unwrap() <= &10);
}

#[test]
fn test_wait_cost_aware_pareto_dominance_and_deadline_cut() {
    let mut g = PlannerGraph::new();
    for (nid, x, y) in [("S", 0.0, 0.0), ("M", 2.0, 0.0), ("D", 0.0, 2.0), ("T", 4.0, 0.0)] {
        let idx = g.set_node_capacity(nid, 2);
        g.set_node_coords_indexed(idx, x, y);
    }
    g.add_edge_with_time("S", "M", 1, 1.0, 2, 2);
    g.add_edge_with_time("S", "D", 2, 2.0, 2, 2);
    g.add_edge_with_time("D", "M", 2, 2.0, 2, 2);
    g.add_edge_with_time("M", "T", 1, 1.0, 2, 2);

    let res = ReservationTable::new();
    let mut fld = SlotCongestionField::new(&g, SlotFieldConfig::default());
    let s = g.node_index("S").unwrap();
    let m = g.node_index("M").unwrap();
    let t = g.node_index("T").unwrap();
    // Node M is heavily congested early at t=1..3; arriving early at M incurs high waiting cost!
    fld.add_agv_transitions("P1", &[m, m, m], &[1, 2, 3], Some(12));

    let planner = TimeVaryingCpsSippPlanner::new(1000);
    let r_exact = planner.plan(
        &g,
        &res,
        Some(&mut fld),
        None,
        s,
        t,
        0,
        "EGO",
        25,
        AdaptiveSippParams {
            exact_wait_dom: true,
            pareto_labels: 3,
            multi_departure_k: 4,
            ..Default::default()
        },
    );
    assert!(r_exact.found);
    // Test tiny expansion / adaptive cut flag cleanly
    let r_cut = planner.plan(
        &g,
        &res,
        Some(&mut fld),
        None,
        s,
        t,
        0,
        "EGO",
        25,
        AdaptiveSippParams {
            max_expansions: 1,
            adaptive_k: true,
            ..Default::default()
        },
    );
    assert!(!r_cut.found && r_cut.anytime_cut);
}

#[test]
fn test_exec_field_and_shield_physics() {
    let mut ex = ExecDensityField::new(3);
    ex.add_density(5, 6, 2.0, 2);
    assert!(ex.read(5, 6) >= 1.99);
    ex.decay(0.5);
    assert!(ex.read(5, 6) < 1.2);

    let world = RustWorldMap::new(
        true,
        0.0,
        0.0,
        20.0,
        20.0,
        4.0,
        vec![BoxObstacle {
            x_min: 5.0,
            y_min: 4.0,
            x_max: 7.0,
            y_max: 6.0,
        }],
        Vec::new(),
    );
    assert!(!world.has_line_of_sight(3.0, 5.0, 9.0, 5.0));
    assert!(world.has_line_of_sight(2.0, 2.0, 9.0, 2.0));

    let cfg = CShieldConfig {
        radius_m: 0.45,
        half_offset_m: 0.15,
        is_capsule: 1,
        hard_min_clear_m: 0.18,
        wall_min_clear_m: 0.03,
        horizon_steps: 14,
        dt: 0.25,
        max_v: 1.35,
        max_omega: 1.65,
        max_dv_dt: 1.60,
        max_dw_dt: 3.20,
        min_substep_wall_m: 0.015,
        min_substep_obs_m: 0.06,
    };
    let obs = [CShieldCircle {
        x: 5.2,
        y: 2.0,
        vx: -0.5,
        vy: 0.0,
        radius: 0.45,
    }];
    let out = shield_filter_unified(
        &world,
        &cfg,
        3.5,
        2.0,
        0.0,
        1.1,
        0.0,
        1.2,
        0.0,
        &obs,
        0.0,
        true,
        8.0,
        2.0,
        0.06,
        0.0,
        1.0,
        0.0,
        true,
    );
    assert_eq!(out.intervened, 1);

    let mut rbs = [
        CRobotState {
            x: 3.0,
            y: 2.0,
            theta: 0.0,
            v: 0.5,
            omega: 0.0,
            speed_factor: 1.0,
            service_rem_s: 0.0,
            phase_active: 1,
            cmd_v: 0.8,
            cmd_w: 0.0,
        },
        CRobotState {
            x: 8.0,
            y: 2.0,
            theta: std::f64::consts::PI,
            v: 0.5,
            omega: 0.0,
            speed_factor: 1.0,
            service_rem_s: 0.0,
            phase_active: 1,
            cmd_v: 0.8,
            cmd_w: 0.0,
        },
    ];
    let sum = step_dynamics_and_swept_collisions(
        &world,
        &mut rbs,
        &mut [],
        0.45,
        0.15,
        true,
        0.25,
        1.35,
        1.65,
        1.60,
        3.20,
        5,
    );
    assert_eq!(sum.wall_collisions, 0);
    assert_eq!(sum.peer_collisions, 0);
    assert!(sum.min_clear_m > 1.0);
}
