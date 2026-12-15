"""ctypes adapter for candidate generation by TimeVaryingCpsSippPlanner.

The edge ABI cannot represent every G3 constraint (e.g. directional
convoys across multiple edges), so projection is conservative and the caller
must verify native results against the authoritative calendar.
"""
import ctypes as C
from functools import lru_cache
from pathlib import Path
import os
import threading

from amr_sched.rf_mars.traffic import Step

V, S, U, I, L, N, D, B = C.c_void_p, C.c_char_p, C.c_uint32, C.c_int32, C.c_int64, C.c_size_t, C.c_double, C.c_uint8
H = C.c_uint16


@lru_cache(maxsize=1)
def library():
    crates = Path(__file__).resolve().parents[2] / 'crates'
    roots = [crates / 'target' / 'release', crates / 'adaptive_traffic_core' / 'target' / 'release']
    override = os.environ.get('AMR_ADAPTIVE_TRAFFIC_CORE_PATH')
    if override: roots.insert(0, Path(override))
    last_error = None
    for root in roots:
      for name in ('adaptive_traffic_core.dll', 'libadaptive_traffic_core.so', 'libadaptive_traffic_core.dylib'):
        try:
            dll = C.CDLL(str(root / name))
            signatures = {
                'create': (V,), 'destroy': (None, V), 'set_dt': (None, V, D),
                'add_node': (H, V, S, N, D, D), 'add_edge': (C.c_bool, V, S, S, U, D, N, N),
                'init_field': (None, V, U, U, D, D, U, U, U, I, I), 'res_clear': (None, V),
                'res_reserve_node': (C.c_bool, V, H, L, L, S),
                'res_reserve_edge': (C.c_bool, V, H, H, L, L, S),
                'field_add_points': (None, V, S, C.POINTER(H), C.POINTER(I), N, I),
                'exec_add': (None, V, H, I, D, I),
                'plan': (I, V, I, H, H, U, S, U, D, D, D, D, B, B, N, N, D, U, L, N, B, B, B,
                         C.c_uint64, C.POINTER(H), C.POINTER(U), N, C.POINTER(U), C.POINTER(N)),
                'is_poisoned': (I, V), 'recover_reset': (I, V),
            }
            for export, (ret, *args) in signatures.items():
                fn = getattr(dll, f'atc_ctx_{export}')
                fn.restype, fn.argtypes = ret, args
            return dll
        except (OSError, AttributeError) as exc:
            if (root / name).is_file():
                last_error = exc
    if last_error is not None:
        raise RuntimeError('Native adaptive traffic initialization failed') from last_error
    return None


def _merge_all(rows):
    """Merge arbitrary (a, b, ...) intervals into sorted, disjoint (a, b) tuples."""
    raw = [(a, b) for a, b, *_ in rows if a < b]
    if not raw:
        return ()
    raw.sort()
    merged = []
    cur_a, cur_b = raw[0]
    for a, b in raw[1:]:
        if a <= cur_b:
            if b > cur_b:
                cur_b = b
        else:
            merged.append((cur_a, cur_b))
            cur_a, cur_b = a, b
    merged.append((cur_a, cur_b))
    return tuple(merged)


def _union(rows, start, end):
    merged = []
    if start >= end:
        return merged
    for a, b in sorted((max(start, a), min(b, end)) for a, b, *_ in rows
                       if a < b and a < end and start < b):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    return merged


class NativeCandidate:
    @classmethod
    def open(cls, router, vehicle):
        dll = library()
        return cls(dll, router, vehicle) if dll else None

    def __init__(self, dll, router, vehicle):
        self._lock = threading.RLock()
        self.dll = dll
        self.ctx = dll.atc_ctx_create()
        if not self.ctx:
            raise RuntimeError('could not allocate adaptive traffic context')
        dll.atc_ctx_set_dt(self.ctx, 1.)
        self.ids = {n.id: dll.atc_ctx_add_node(self.ctx, n.id.encode(), 1, n.x, n.y)
                    for n in router.topology.nodes.values() if n.capacity.units >= vehicle.footprint}
        self.names = {v: k for k, v in self.ids.items()}
        self.arcs = {}
        for a in router.topology.arcs:
            if a.source in self.ids and a.target in self.ids and a.max_vehicle_units >= vehicle.footprint:
                key = self.ids[a.source], self.ids[a.target]
                seconds = router.arc_time(vehicle, a)
                if key in self.arcs and self.arcs[key][1] <= seconds:
                    continue
                self.arcs[key] = a, seconds
        for a, seconds in self.arcs.values():
            dll.atc_ctx_add_edge(self.ctx, a.source.encode(), a.target.encode(), seconds + 1, seconds + 1., 1, 1)
        self.projection = {}
        self._arc_static_cal_id = None
        self._arc_static = ()
        self._node_keys = tuple((name, i, f'node:{name}') for name, i in self.ids.items())
        self._ids2 = (H * 2)()
        self._ticks2 = (I * 2)()
        self.nodes_out, self.times_out = (H * 512)(), (U * 512)()

    def __del__(self):
        lock = getattr(self, '_lock', None)
        if lock:
            with lock:
                if getattr(self, 'ctx', None):
                    self.dll.atc_ctx_destroy(self.ctx); self.ctx = None

    def is_poisoned(self) -> bool:
        with self._lock:
            ctx = getattr(self, 'ctx', None)
            if not ctx:
                return True
            return self.dll.atc_ctx_is_poisoned(ctx) != 0

    def plan(self, calendar, start, final, now, limit, observations):
        with self._lock:
            return self._plan_locked(calendar, start, final, now, limit, observations)

    def _ensure_arc_static(self, calendar):
        cal_id = id(calendar)
        if self._arc_static_cal_id == cal_id:
            return
        static = []
        for (u, v), (arc, _) in self.arcs.items():
            lane = arc.resource
            lock_keys = tuple({lane, *(key for key, _ in calendar.resources(lane))})
            meta = calendar.follow_meta.get(lane)
            if meta:
                corridor = f"corridor:{meta['group_id']}"
                direction = calendar.follow_directions.get((lane, arc.source, arc.target), 1)
            else:
                corridor = None
                direction = 0
            static.append((u, v, lane, lock_keys, corridor, direction))
        self._arc_static = tuple(static)
        self._arc_static_cal_id = cal_id

    def _plan_locked(self, calendar, start, final, now, limit, observations):
        goal = final.resource.removeprefix('node:')
        if start not in self.ids or goal not in self.ids or limit <= now:
            return None
        closures_dict = calendar.closures
        closures_count = sum(len(v) for v in closures_dict.values()) if closures_dict else 0
        keys = (id(calendar), calendar.epoch, closures_count)
        if self.projection.get('epoch') != keys:
            self._ensure_arc_static(calendar)
            bookings = calendar.bookings
            follow_bookings = calendar.follow_bookings
            has_closures = bool(closures_count)
            edges = []
            for u, v, lane, lock_keys, corridor, direction in self._arc_static:
                rows = []
                for key in lock_keys:
                    b = bookings.get(key)
                    if b:
                        rows.extend(b)
                    if has_closures:
                        c = closures_dict.get(key)
                        if c:
                            rows.extend(c)
                if corridor is not None:
                    fb_corr = follow_bookings.get(corridor)
                    if fb_corr:
                        for a, b, d, _ in fb_corr:
                            if d != direction:
                                rows.append((a - 1, b + 1))
                    fb_lane = follow_bookings.get(lane)
                    if fb_lane:
                        for a, b, _, _, h, *_ in fb_lane:
                            rows.append((a - h + 1, b + h))
                    if has_closures:
                        c_corr = closures_dict.get(corridor)
                        if c_corr:
                            rows.extend(c_corr)
                if rows:
                    merged = _merge_all(rows)
                    if merged:
                        edges.append((u, v, merged))
            nodes = []
            for _, i, key in self._node_keys:
                b = bookings.get(key)
                c = closures_dict.get(key) if has_closures else None
                if b or c:
                    rows = list(b) if b else []
                    if c:
                        rows.extend(c)
                    merged = _merge_all(rows)
                    if merged:
                        nodes.append((i, merged))
            self.projection = dict(epoch=keys, edges=tuple(edges), nodes=tuple(nodes), cache={})

        active_obs = tuple(
            (at, name, delay)
            for at, name, delay in observations
            if name in self.ids and 0 <= now - at <= 60 and delay > 0
        )
        res_cache = self.projection['cache']
        res_key = (start, final, now, limit, active_obs)
        if res_key in res_cache:
            return res_cache[res_key]

        dll, ctx = self.dll, self.ctx
        dll.atc_ctx_res_clear(ctx)
        # Relative ticks keep the online field's array bounded even in 24 h runs.
        width = limit - now + 2
        end_win = now + width
        dll.atc_ctx_init_field(ctx, 1, 1, 1., 1., 1, 2, 3, width, 0)
        ids2, ticks2 = self._ids2, self._ticks2
        for u, v, merged in self.projection['edges']:
            ids2[0], ids2[1] = u, v
            for a, b in merged:
                if a >= end_win:
                    break
                if b <= now:
                    continue
                ca = now if a < now else a
                cb = end_win if b > end_win else b
                if ca < cb:
                    ra, rb = ca - now, cb - now
                    dll.atc_ctx_res_reserve_edge(ctx, u, v, ra, rb, b'g3_edge')
                    ticks2[0], ticks2[1] = ra, rb
                    dll.atc_ctx_field_add_points(ctx, f'{u}:{v}:{ca}'.encode(), ids2, ticks2, 2, width)
        for i, merged in self.projection['nodes']:
            for a, b in merged:
                if a >= end_win:
                    break
                if b <= now:
                    continue
                ca = now if a < now else a
                cb = end_win if b > end_win else b
                if ca < cb:
                    dll.atc_ctx_res_reserve_node(ctx, i, ca - now, cb - now, b'g3_node')
        for at, name, delay in active_obs:
            dll.atc_ctx_exec_add(ctx, self.ids[name], 0, min(1., delay / 30.) * (1 - (now - at) / 60), 3)
        waits, expansions = U(), N()
        size = dll.atc_ctx_plan(ctx, 2, self.ids[start], self.ids[goal], 0, b'proposal', width,
                               1., 0., .01, .01, 1, 1, 3, 8, 1., max(0, final.seconds - 1), -1, 1200,
                               1, 1, 1, 0, self.nodes_out, self.times_out, len(self.nodes_out),
                               C.byref(waits), C.byref(expansions))
        if size < 0 and self.is_poisoned():
            raise RuntimeError("Native AdaptivePlannerCtx is poisoned")
        result = None
        if size >= 1:
            steps, t = [], 0
            u = self.ids[start]
            valid = True
            for i in range(size):
                v = self.nodes_out[i]
                found = self.arcs.get((u, v))
                if found is None:
                    valid = False
                    break
                arc, seconds = found
                at = self.times_out[i] - seconds - 1
                if at < t:
                    valid = False
                    break
                if at > t:
                    steps.append(Step(f'node:{arc.source}', at - t, 'reserved_wait'))
                steps.extend((Step(arc.resource, seconds), final if i == size - 1 else Step(f'node:{arc.target}', 1)))
                t, u = self.times_out[i], v
            if valid and now + sum(s.seconds for s in steps) <= limit:
                result = tuple(steps)
        if len(res_cache) >= 2048:
            res_cache.clear()
        res_cache[res_key] = result
        return result
