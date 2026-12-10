"""Native Rust FFI Bindings & Drop-In Accelerated Mixins (`adaptive_traffic_core.dll`).

Provides:
  1. `RustAdaptiveContext`: Native `PlannerGraph` + `ReservationTable` + `SlotCongestionField`
     + `ExecDensityField` + `CpsAStar` / `OrigSIPP` / `TimeVarying EA-CPSIPP`.
  2. `RustWorldBridge`: Spatial-hashed `RustWorldMap` + `RustShieldProxy` (exact IEEE-754 parity
     with Python `BrakingInvariantShield` + `UnifiedSweptSafeShieldProxy` / `AdaptiveTrafficShieldProxy`)
     + `step_dynamics_batch()` (`M_sub = 5` swept wall/peer/intruder verification in native Rust).
"""

from __future__ import annotations

import ctypes
import math
import pathlib
import sys
from typing import Any, Sequence

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.network import Network
from amr_sched.planners.base import PlannedPath
from amr_sched.reservation import Interval
from experiments.res_guided_avoidance.geometry_and_shield import (
    DT_MICRO,
    MAX_DV_DT,
    MAX_DW_DT,
    MAX_OMEGA_RADPS,
    MAX_V_MPS,
    SUBSTEPS_DEFAULT,
    CircleState,
    ShieldOutput,
    clip_val,
    wrap_pi,
)


def _find_atc_lib() -> pathlib.Path:
    name = "adaptive_traffic_core.dll" if sys.platform == "win32" else (
        "libadaptive_traffic_core.dylib" if sys.platform == "darwin" else "libadaptive_traffic_core.so"
    )
    candidates = (
        ROOT / "crates" / "target" / "release" / name,
        ROOT / "crates" / "adaptive_traffic_core" / "target" / "release" / name,
    )
    for cand in candidates:
        if cand.exists():
            return cand
    raise FileNotFoundError(f"Missing compiled native library: {candidates[0]}")


class CShieldCircle(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_double),
        ("y", ctypes.c_double),
        ("vx", ctypes.c_double),
        ("vy", ctypes.c_double),
        ("radius", ctypes.c_double),
    ]


class CShieldConfig(ctypes.Structure):
    _fields_ = [
        ("radius_m", ctypes.c_double),
        ("half_offset_m", ctypes.c_double),
        ("is_capsule", ctypes.c_uint8),
        ("hard_min_clear_m", ctypes.c_double),
        ("wall_min_clear_m", ctypes.c_double),
        ("horizon_steps", ctypes.c_int32),
        ("dt", ctypes.c_double),
        ("max_v", ctypes.c_double),
        ("max_omega", ctypes.c_double),
        ("max_dv_dt", ctypes.c_double),
        ("max_dw_dt", ctypes.c_double),
        ("min_substep_wall_m", ctypes.c_double),
        ("min_substep_obs_m", ctypes.c_double),
    ]


class CShieldResult(ctypes.Structure):
    _fields_ = [
        ("v_cmd", ctypes.c_double),
        ("omega_cmd", ctypes.c_double),
        ("intervened", ctypes.c_uint8),
        ("infeasible", ctypes.c_uint8),
        ("pred_min_clear_m", ctypes.c_double),
    ]


class CRobotState(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_double),
        ("y", ctypes.c_double),
        ("theta", ctypes.c_double),
        ("v", ctypes.c_double),
        ("omega", ctypes.c_double),
        ("speed_factor", ctypes.c_double),
        ("service_rem_s", ctypes.c_double),
        ("phase_active", ctypes.c_uint8),
        ("cmd_v", ctypes.c_double),
        ("cmd_w", ctypes.c_double),
    ]


class CStepSummary(ctypes.Structure):
    _fields_ = [
        ("wall_collisions", ctypes.c_uint32),
        ("peer_collisions", ctypes.c_uint32),
        ("intruder_collisions", ctypes.c_uint32),
        ("min_clear_m", ctypes.c_double),
        ("wait_steps", ctypes.c_uint32),
        ("active_steps", ctypes.c_uint32),
    ]


_LIB = ctypes.CDLL(str(_find_atc_lib()))

_LIB.atc_ctx_create.restype = ctypes.c_void_p
_LIB.atc_ctx_destroy.argtypes = [ctypes.c_void_p]
_LIB.atc_ctx_set_dt.argtypes = [ctypes.c_void_p, ctypes.c_double]
_LIB.atc_ctx_add_node.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_double, ctypes.c_double]
_LIB.atc_ctx_add_node.restype = ctypes.c_uint16
_LIB.atc_ctx_add_edge.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint32, ctypes.c_double, ctypes.c_size_t, ctypes.c_size_t]
_LIB.atc_ctx_add_edge.restype = ctypes.c_bool
_LIB.atc_ctx_init_field.argtypes = [
    ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_double, ctypes.c_double,
    ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int32, ctypes.c_int32,
]
_LIB.atc_ctx_res_clear.argtypes = [ctypes.c_void_p]
_LIB.atc_ctx_res_purge_before.argtypes = [ctypes.c_void_p, ctypes.c_int64]
_LIB.atc_ctx_res_release_agv.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
_LIB.atc_ctx_res_reserve_node.argtypes = [ctypes.c_void_p, ctypes.c_uint16, ctypes.c_int64, ctypes.c_int64, ctypes.c_char_p]
_LIB.atc_ctx_res_reserve_node.restype = ctypes.c_bool
_LIB.atc_ctx_res_reserve_edge.argtypes = [ctypes.c_void_p, ctypes.c_uint16, ctypes.c_uint16, ctypes.c_int64, ctypes.c_int64, ctypes.c_char_p]
_LIB.atc_ctx_res_reserve_edge.restype = ctypes.c_bool
_LIB.atc_ctx_field_add_points.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_uint16), ctypes.POINTER(ctypes.c_int32), ctypes.c_size_t, ctypes.c_int32]
_LIB.atc_ctx_field_slot_phi.argtypes = [ctypes.c_void_p, ctypes.c_uint16, ctypes.c_int32]
_LIB.atc_ctx_field_slot_phi.restype = ctypes.c_double
_LIB.atc_ctx_exec_decay.argtypes = [ctypes.c_void_p, ctypes.c_double]
_LIB.atc_ctx_exec_add.argtypes = [ctypes.c_void_p, ctypes.c_uint16, ctypes.c_int32, ctypes.c_double, ctypes.c_int32]
_LIB.atc_ctx_set_traffic_indexed.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint16), ctypes.POINTER(ctypes.c_uint16), ctypes.POINTER(ctypes.c_uint32), ctypes.c_size_t, ctypes.c_uint32]
_LIB.atc_ctx_last_anytime_cut.argtypes = [ctypes.c_void_p]
_LIB.atc_ctx_last_anytime_cut.restype = ctypes.c_uint8
_LIB.atc_ctx_plan.argtypes = [
    ctypes.c_void_p, ctypes.c_int32, ctypes.c_uint16, ctypes.c_uint16, ctypes.c_uint32,
    ctypes.c_char_p, ctypes.c_uint32, ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double,
    ctypes.c_uint8, ctypes.c_uint8, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_double,
    ctypes.c_uint32, ctypes.c_int64, ctypes.c_size_t,
    ctypes.c_uint8, ctypes.c_uint8, ctypes.c_uint8, ctypes.c_uint64,
    ctypes.POINTER(ctypes.c_uint16), ctypes.POINTER(ctypes.c_uint32), ctypes.c_size_t,
    ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_size_t),
]
_LIB.atc_ctx_plan.restype = ctypes.c_int32

_LIB.atc_world_create.argtypes = [
    ctypes.c_uint8, ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double,
    ctypes.c_double, ctypes.POINTER(ctypes.c_double), ctypes.c_size_t, ctypes.POINTER(ctypes.c_double), ctypes.c_size_t,
]
_LIB.atc_world_create.restype = ctypes.c_void_p
_LIB.atc_world_destroy.argtypes = [ctypes.c_void_p]
_LIB.atc_world_wall_clearance.argtypes = [ctypes.c_void_p, ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_uint8]
_LIB.atc_world_wall_clearance.restype = ctypes.c_double
_LIB.atc_world_has_los.argtypes = [ctypes.c_void_p, ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double]
_LIB.atc_world_has_los.restype = ctypes.c_uint8
_LIB.atc_shield_filter.argtypes = [
    ctypes.c_void_p, ctypes.POINTER(CShieldConfig),
    ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double,
    ctypes.c_double, ctypes.c_double,
    ctypes.POINTER(CShieldCircle), ctypes.c_size_t,
    ctypes.c_double, ctypes.c_uint8, ctypes.c_double, ctypes.c_double,
    ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_uint8,
    ctypes.POINTER(CShieldResult),
]
_LIB.atc_shield_filter.restype = ctypes.c_bool
_LIB.atc_step_batch.argtypes = [
    ctypes.c_void_p, ctypes.POINTER(CRobotState), ctypes.c_size_t, ctypes.POINTER(CShieldCircle), ctypes.c_size_t,
    ctypes.c_double, ctypes.c_double, ctypes.c_uint8,
    ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_size_t,
    ctypes.POINTER(CStepSummary),
]
_LIB.atc_step_batch.restype = ctypes.c_bool


class RustAdaptiveContext:
    """Self-contained native Rust planner + reservation + Gaussian + execution density context."""

    def __init__(
        self,
        network: Network,
        *,
        max_speed: float = 0.85,
        dt: float = 1.0,
        spatial_radius_l: int = 1,
        temporal_radius_t: int = 1,
        slot_delta: int = 3,
        max_horizon: int = 240,
    ) -> None:
        self.network = network
        self.max_speed = float(max_speed)
        self.dt = max(1e-6, float(dt))
        self._ptr = _LIB.atc_ctx_create()
        _LIB.atc_ctx_set_dt(self._ptr, self.dt)
        self.idx_map: dict[str, int] = {}
        self.names: list[str] = []
        for nd in network.nodes.values():
            idx = int(_LIB.atc_ctx_add_node(self._ptr, nd.node_id.encode("utf-8"), nd.capacity, float(nd.x), float(nd.y)))
            self.idx_map[nd.node_id] = idx
        self.names = [""] * len(self.idx_map)
        for k, v in self.idx_map.items():
            self.names[v] = k

        for (u, v), e in network.edges.items():
            t_s = max(0.1, float(e.length) / self.max_speed)
            steps = max(1, int(math.ceil(t_s / self.dt - 1e-9)))
            pc = min(e.capacity, network.edge(v, u).capacity) if network.has_edge(v, u) else e.capacity
            _LIB.atc_ctx_add_edge(self._ptr, u.encode("utf-8"), v.encode("utf-8"), steps, t_s, e.capacity, pc)

        _LIB.atc_ctx_init_field(
            self._ptr, int(spatial_radius_l), int(temporal_radius_t), 2.0, 2.0, 1, 3, int(slot_delta), int(max_horizon), 0
        )
        self._out_cap = 2048
        self._out_nodes = (ctypes.c_uint16 * self._out_cap)()
        self._out_arrs = (ctypes.c_uint32 * self._out_cap)()
        self._out_waits = ctypes.c_uint32(0)
        self._out_exps = ctypes.c_size_t(0)
        self.last_expansions = 0
        self.last_anytime_cut = False

    def __del__(self) -> None:
        if getattr(self, "_ptr", None):
            _LIB.atc_ctx_destroy(self._ptr)
            self._ptr = None

    def clear(self) -> None:
        _LIB.atc_ctx_res_clear(self._ptr)

    def purge_before(self, step: int) -> None:
        _LIB.atc_ctx_res_purge_before(self._ptr, int(step))

    def release_agv(self, agv_id: str) -> None:
        _LIB.atc_ctx_res_release_agv(self._ptr, agv_id.encode("utf-8"))

    def reserve_node(self, node_id: str, iv: Interval, agv_id: str) -> None:
        ui = self.idx_map.get(node_id)
        if ui is not None:
            _LIB.atc_ctx_res_reserve_node(self._ptr, ui, int(iv.start), int(iv.end), agv_id.encode("utf-8"))

    def reserve_edge(self, u: str, v: str, iv: Interval, agv_id: str) -> None:
        ui, vi = self.idx_map.get(u), self.idx_map.get(v)
        if ui is not None and vi is not None:
            _LIB.atc_ctx_res_reserve_edge(self._ptr, ui, vi, int(iv.start), int(iv.end), agv_id.encode("utf-8"))

    def reserve_step_points_indexed(self, agv_id: str, pts: list[tuple[str, int]], *, park_until: int | None = None) -> None:
        if not pts:
            return
        agv_b = agv_id.encode("utf-8")
        # Group consecutive transitions and reserve nodes/edges matching _reserve_exact_span
        for i in range(len(pts)):
            nd, tk = pts[i]
            ui = self.idx_map.get(nd)
            if ui is None:
                continue
            end_k = tk + 1
            if i + 1 < len(pts):
                nxt_nd, nxt_k = pts[i + 1]
                vi = self.idx_map.get(nxt_nd)
                if vi is not None and nxt_nd != nd and nxt_k > tk:
                    _LIB.atc_ctx_res_reserve_edge(self._ptr, ui, vi, int(tk), int(nxt_k), agv_b)
                if nxt_nd == nd and nxt_k > tk:
                    end_k = nxt_k + 1
            elif park_until is not None and park_until > tk + 1:
                end_k = int(park_until)
            _LIB.atc_ctx_res_reserve_node(self._ptr, ui, int(tk), int(end_k), agv_b)

    def add_agv_path(self, agv_id: str, pts: list[tuple[str, int]], *, horizon: int = -1) -> None:
        if not pts:
            return
        n_arr = (ctypes.c_uint16 * len(pts))()
        s_arr = (ctypes.c_int32 * len(pts))()
        cnt = 0
        for nd, st in pts:
            ui = self.idx_map.get(nd)
            if ui is not None:
                n_arr[cnt] = ui
                s_arr[cnt] = int(st)
                cnt += 1
        _LIB.atc_ctx_field_add_points(self._ptr, agv_id.encode("utf-8"), n_arr, s_arr, cnt, int(horizon))

    def slot_phi(self, node_id: str, step: int) -> float:
        ui = self.idx_map.get(node_id)
        return 0.0 if ui is None else float(_LIB.atc_ctx_field_slot_phi(self._ptr, ui, int(step)))

    def exec_decay(self, factor: float) -> None:
        _LIB.atc_ctx_exec_decay(self._ptr, float(factor))

    def exec_add(self, node_id: str, step: int, delta: float, horizon_slots: int = 4) -> None:
        ui = self.idx_map.get(node_id)
        if ui is not None:
            _LIB.atc_ctx_exec_add(self._ptr, ui, int(step), float(delta), int(horizon_slots))

    def set_traffic_weights_indexed(self, weights: list[tuple[str, str, int]], cutoff_step: int) -> None:
        cnt = len(weights)
        if cnt == 0:
            _LIB.atc_ctx_set_traffic_indexed(self._ptr, None, None, None, 0, int(cutoff_step))
            return
        us = (ctypes.c_uint16 * cnt)()
        vs = (ctypes.c_uint16 * cnt)()
        ws = (ctypes.c_uint32 * cnt)()
        n_valid = 0
        for u, v, w in weights:
            ui, vi = self.idx_map.get(u), self.idx_map.get(v)
            if ui is not None and vi is not None:
                us[n_valid] = ui
                vs[n_valid] = vi
                ws[n_valid] = int(w)
                n_valid += 1
        _LIB.atc_ctx_set_traffic_indexed(self._ptr, us, vs, ws, n_valid, int(cutoff_step))

    def plan_leg(
        self,
        start_node: str,
        goal_node: str,
        start_step: int,
        agv_id: str,
        horizon: int,
        *,
        mode: int = 2,  # 0=CPSA*, 1=OrigSIPP, 2=EA-CPSIPP
        alpha: float = 1.0,
        beta: float = 0.5,
        gamma_cps: float = 3.0,
        gamma_exec: float = 2.0,
        time_varying: bool = True,
        use_exec: bool = True,
        multi_dep_k: int = 4,
        pareto_labels: int = 3,
        bottleneck_boost: float = 1.0,
        goal_park_steps: int = 1,
        goal_park_until: int | None = None,
        max_expansions: int = 4500,
        exact_wait_dom: bool = False,
        event_driven_dep: bool = True,
        adaptive_k: bool = True,
        deadline_us: int = 0,
    ) -> PlannedPath | None:
        si, gi = self.idx_map.get(start_node), self.idx_map.get(goal_node)
        if si is None or gi is None:
            self.last_expansions = 0
            self.last_anytime_cut = False
            return None
        gpu = -1 if goal_park_until is None else int(goal_park_until)
        rc = int(_LIB.atc_ctx_plan(
            self._ptr, int(mode), si, gi, int(start_step), agv_id.encode("utf-8"), int(horizon),
            float(alpha), float(beta), float(gamma_cps), float(gamma_exec),
            1 if time_varying else 0, 1 if use_exec else 0,
            int(multi_dep_k), int(pareto_labels), float(bottleneck_boost),
            int(goal_park_steps), gpu, int(max_expansions),
            1 if exact_wait_dom else 0, 1 if event_driven_dep else 0,
            1 if adaptive_k else 0, int(deadline_us),
            self._out_nodes, self._out_arrs, self._out_cap,
            ctypes.byref(self._out_waits), ctypes.byref(self._out_exps),
        ))
        self.last_expansions = int(self._out_exps.value)
        self.last_anytime_cut = bool(_LIB.atc_ctx_last_anytime_cut(self._ptr))
        if rc < 0:
            return None
        names = self.names
        nodes = [names[self._out_nodes[i]] for i in range(rc)]
        arrs = [int(self._out_arrs[i]) for i in range(rc)]
        return PlannedPath(nodes=nodes, arrival_steps=arrs, wait_steps=int(self._out_waits.value))


class RustWorldBridge:
    """Native Rust spatial-hashed geometry, braking-invariant shield, and batch swept stepper."""

    def __init__(self, mmap: Any) -> None:
        self.mmap = mmap
        wb = getattr(mmap, "world_bounds", None)
        has_b = 1 if wb is not None else 0
        x0, y0, x1, y1 = wb if wb is not None else (0.0, 0.0, 0.0, 0.0)
        boxes = list(getattr(mmap, "wall_boxes", ()))
        caps = list(getattr(mmap, "corridor_capsules", ()))
        b_arr = (ctypes.c_double * max(1, len(boxes) * 4))()
        for i, b in enumerate(boxes):
            b_arr[i * 4] = b.x_min
            b_arr[i * 4 + 1] = b.y_min
            b_arr[i * 4 + 2] = b.x_max
            b_arr[i * 4 + 3] = b.y_max
        c_arr = (ctypes.c_double * max(1, len(caps) * 5))()
        for i, c in enumerate(caps):
            c_arr[i * 5] = c.ax
            c_arr[i * 5 + 1] = c.ay
            c_arr[i * 5 + 2] = c.bx
            c_arr[i * 5 + 3] = c.by
            c_arr[i * 5 + 4] = c.half_width_m
        self._ptr = _LIB.atc_world_create(
            has_b, float(x0), float(y0), float(x1), float(y1), float(getattr(mmap, "_cell_size", 4.0)),
            b_arr if boxes else None, len(boxes), c_arr if caps else None, len(caps),
        )
        self._obs_buf = (CShieldCircle * 128)()
        self._res_buf = CShieldResult()

    def __del__(self) -> None:
        if getattr(self, "_ptr", None):
            _LIB.atc_world_destroy(self._ptr)
            self._ptr = None

    def wall_clearance(self, x: float, y: float, theta: float, fp: Any) -> float:
        return float(_LIB.atc_world_wall_clearance(
            self._ptr, float(x), float(y), float(theta), float(fp.radius_m), float(fp.half_offset_m),
            1 if fp.mode == "capsule" else 0,
        ))

    def has_los(self, ax: float, ay: float, bx: float, by: float) -> bool:
        return bool(_LIB.atc_world_has_los(self._ptr, float(ax), float(ay), float(bx), float(by)))

    def shield_filter(
        self,
        cfg: CShieldConfig,
        *,
        x: float,
        y: float,
        theta: float,
        v: float,
        omega: float,
        v_cmd: float,
        omega_cmd: float,
        obstacles: Sequence[CircleState],
        center_w: float,
        wx: float | None,
        wy: float | None,
        obs_pos_std_m: float,
        obs_vel_std_mps: float,
        speed_factor: float = 1.0,
        info_delay_s: float = 0.0,
        hardened_proxy: bool = True,
    ) -> ShieldOutput:
        n_obs = min(len(obstacles), 128)
        for i in range(n_obs):
            o = obstacles[i]
            self._obs_buf[i].x = o.x
            self._obs_buf[i].y = o.y
            self._obs_buf[i].vx = o.vx
            self._obs_buf[i].vy = o.vy
            self._obs_buf[i].radius = o.radius
        has_wp = 1 if (wx is not None and wy is not None) else 0
        _LIB.atc_shield_filter(
            self._ptr, ctypes.byref(cfg),
            float(x), float(y), float(theta), float(v), float(omega), float(v_cmd), float(omega_cmd),
            self._obs_buf, n_obs, float(center_w), has_wp, float(wx or 0.0), float(wy or 0.0),
            float(obs_pos_std_m), float(obs_vel_std_mps), float(speed_factor), float(info_delay_s),
            1 if hardened_proxy else 0, ctypes.byref(self._res_buf),
        )
        return ShieldOutput(
            v_cmd=float(self._res_buf.v_cmd),
            omega_cmd=float(self._res_buf.omega_cmd),
            intervened=bool(self._res_buf.intervened),
            infeasible=bool(self._res_buf.infeasible),
            pred_min_clear_m=float(self._res_buf.pred_min_clear_m),
        )

    def step_batch(
        self,
        r_arr: Any,
        n_robots: int,
        i_arr: Any,
        n_intr: int,
        fp: Any,
        summary_out: CStepSummary,
    ) -> None:
        _LIB.atc_step_batch(
            self._ptr, r_arr, n_robots, i_arr if n_intr > 0 else None, n_intr,
            float(fp.radius_m), float(fp.half_offset_m), 1 if fp.mode == "capsule" else 0,
            DT_MICRO, MAX_V_MPS, MAX_OMEGA_RADPS, MAX_DV_DT, MAX_DW_DT, SUBSTEPS_DEFAULT,
            ctypes.byref(summary_out),
        )


def make_cshield_config(inner_shield: Any, *, min_substep_wall_m: float = 0.015, min_substep_obs_m: float = 0.06) -> CShieldConfig:
    fp = inner_shield.fp
    return CShieldConfig(
        radius_m=float(fp.radius_m),
        half_offset_m=float(fp.half_offset_m),
        is_capsule=1 if fp.mode == "capsule" else 0,
        hard_min_clear_m=float(inner_shield.hard_min_clear_m),
        wall_min_clear_m=float(inner_shield.wall_min_clear_m),
        horizon_steps=int(inner_shield.horizon_steps),
        dt=float(inner_shield.dt),
        max_v=float(inner_shield.max_v),
        max_omega=float(inner_shield.max_omega),
        max_dv_dt=float(inner_shield.max_dv_dt),
        max_dw_dt=float(inner_shield.max_dw_dt),
        min_substep_wall_m=float(min_substep_wall_m),
        min_substep_obs_m=float(min_substep_obs_m),
    )


class RustShieldProxy:
    """Drop-in shield object executing inside native Rust `atc_shield_filter`."""

    def __init__(self, inner: Any, bridge: RustWorldBridge, sim_ref: Any, *, min_substep_wall_m: float = 0.015, min_substep_obs_m: float = 0.06, info_delay_s: float = 0.0, hardened_proxy: bool = True) -> None:
        self._inner = inner
        self._bridge = bridge
        self._sim_ref = sim_ref
        self.info_delay_s = float(info_delay_s)
        self.hardened_proxy = bool(hardened_proxy)
        self.min_substep_wall_m = float(min_substep_wall_m)
        self.min_substep_obs_m = float(min_substep_obs_m)
        self._cfg = make_cshield_config(inner, min_substep_wall_m=min_substep_wall_m, min_substep_obs_m=min_substep_obs_m)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def filter(self, **kwargs: Any) -> ShieldOutput:
        x, y, th = float(kwargs["x"]), float(kwargs["y"]), float(kwargs["theta"])
        sf = 1.0
        for rb in self._sim_ref.robots.values():
            if abs(rb.x - x) < 1e-9 and abs(rb.y - y) < 1e-9:
                sf = float(getattr(rb, "speed_factor", 1.0))
                break
        wx = getattr(self._sim_ref, "_cur_shield_wx", None)
        wy = getattr(self._sim_ref, "_cur_shield_wy", None)
        return self._bridge.shield_filter(
            self._cfg,
            x=x, y=y, theta=th, v=float(kwargs["v"]), omega=float(kwargs["omega"]),
            v_cmd=float(kwargs["v_cmd"]), omega_cmd=float(kwargs["omega_cmd"]),
            obstacles=kwargs["obstacles"], center_w=float(kwargs.get("center_w", 0.0)),
            wx=wx, wy=wy,
            obs_pos_std_m=float(kwargs.get("obs_pos_std_m", 0.0)),
            obs_vel_std_mps=float(kwargs.get("obs_vel_std_mps", 0.0)),
            speed_factor=sf, info_delay_s=self.info_delay_s, hardened_proxy=self.hardened_proxy,
        )


def install_native_rust_physics(sim: Any, *, hardened_proxy: bool = True, info_delay_s: float = 0.0) -> RustWorldBridge:
    """Attach native Rust geometry, LOS, swept braking shield, and batch swept collision step to any sim."""
    bridge = RustWorldBridge(sim.mmap)
    sim._rust_world = bridge
    inner = sim.shield._inner if hasattr(sim.shield, "_inner") else sim.shield
    sim.shield = RustShieldProxy(
        inner, bridge, sim,
        min_substep_wall_m=0.015 if hardened_proxy else 0.012,
        min_substep_obs_m=0.06 if hardened_proxy else 0.04,
        info_delay_s=info_delay_s,
        hardened_proxy=hardened_proxy,
    )
    # Redirect wall_clearance & LOS cleanly on this sim's instance map clone / reference
    sim.mmap.wall_clearance = lambda x, y, theta, fp=sim.fp: bridge.wall_clearance(x, y, theta, fp)  # type: ignore[method-assign]
    sim.mmap.has_line_of_sight = lambda ax, ay, bx, by: bridge.has_los(ax, ay, bx, by)  # type: ignore[method-assign]
    sim._rust_r_buf = (CRobotState * max(1, len(sim.robot_ids)))()
    sim._rust_i_buf = (CShieldCircle * max(1, len(sim.intruders)))()
    sim._rust_step_sum = CStepSummary()
    return bridge
