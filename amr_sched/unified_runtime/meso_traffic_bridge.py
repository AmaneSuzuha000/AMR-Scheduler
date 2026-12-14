"""Causal MesoTE-Flow adapter. Prices are bounded soft costs, never leases."""
from collections import defaultdict, deque
from dataclasses import replace
from math import ceil, isfinite

from amr_sched.mesoteflow.core import P, Parameters, horizon_score


MACRO_PARAMETERS = replace(P, bucket_width=30)


class MesoTrafficBridge:
    def __init__(self, parameters: Parameters = MACRO_PARAMETERS, *, p_max=12.):
        if (parameters.bucket_width <= 0 or parameters.forecast <= 0 or parameters.curvature < 0
                or not 0 < parameters.damping <= 1 or not isfinite(p_max) or p_max < 0):
            raise ValueError('invalid mesoscopic pricing configuration')
        self.parameters, self.p_max = parameters, p_max
        self.prices = {}
        self.delays = deque(maxlen=128)
        self.frontier = -1
        self.epoch = -1
        self.cut = None
        self.diagnostics = {}
        self._toll_cache = {}
        self._last_priced_bucket = -1

    def observe(self, now, resource, delay_s):
        if now < self.frontier or delay_s < 0 or not isfinite(delay_s):
            raise ValueError('noncausal or invalid observation')
        if delay_s and resource:
            self.delays.append((now, resource, delay_s))
            self.cut = None

    @staticmethod
    def _key(resource):
        return resource.startswith(('lane:', 'corridor:', 'group:', 'conflict:', 'follow_gate:', 'opposing:'))

    def update(self, calendar, now):
        """Only already committed calendar leases and observed past delays enter."""
        if now < self.frontier:
            raise ValueError('forecast clock cannot run backwards')
        cut = now, calendar.epoch
        if self.cut == cut:
            return
        p = self.parameters
        width = p.bucket_width
        first = int(now) // width
        last = first + p.forecast
        load, delays = defaultdict(float), defaultdict(float)
        for books in (calendar.bookings, calendar.follow_bookings):
            for resource, rows in books.items():
                if not self._key(resource):
                    continue
                for a, b, *_ in rows:
                    a, b = max(a, now), min(b, last * width)
                    if b <= a:
                        continue
                    for bucket in range(int(a) // width, ceil(b / width)):
                        load[resource, bucket] += (min(b, (bucket + 1) * width) - max(a, bucket * width)) / width
        for at, resource, delay in self.delays:
            if 0 <= now - at < width * p.forecast:
                delays[resource] += min(1., delay / 30.) * (1 - (now - at) / (width * p.forecast))
        old = {k: v for k, v in self.prices.items() if first <= k[1] < last}
        prices = {}
        for resource, bucket in sorted(set(load) | set(old) | {(r, first) for r in delays}):
            rho = min(1., load[resource, bucket])
            raw = min(self.p_max, p.curvature * rho ** 2 + min(1., delays.get(resource, 0.)) * (bucket == first))
            previous = old.get((resource, bucket), 0.)
            value = previous + p.damping * (raw - previous)
            if value > p.comparison_tolerance:
                prices[resource, bucket] = value
        self.prices, self.cut, self.frontier, self.epoch = prices, cut, now, calendar.epoch
        self._toll_cache.clear()
        self._last_priced_bucket = max((b for _, b in prices), default=-1)
        peak = max(prices.values(), default=0.)
        extra = min(p.max_base, ceil(p.base_shadow_gain * peak / max(1., self.p_max)))
        self.diagnostics = dict(bucket_width_s=width, forecast_buckets=p.forecast,
                                max_price=peak, suggested_claim_steps=p.base_span + extra,
                                priced_buckets=len(prices), observed_resources=len(delays))

    def toll(self, calendar, resource, at):
        bucket = int(at) // self.parameters.bucket_width
        if at < self.frontier or bucket > self._last_priced_bucket:
            return 0.
        slot = resource, bucket
        if slot not in self._toll_cache:
            keys = {resource, *(key for key, _ in calendar.resources(resource))}
            if resource in calendar.follow_meta:
                meta = calendar.follow_meta[resource]
                keys.update((f"corridor:{meta['group_id']}", f"follow_gate:{meta['group_id']}:{resource}"))
            self._toll_cache[slot] = max((self.prices.get((key, bucket), 0.) for key in keys), default=0.)
        return self._toll_cache[slot]

    def legal_slot_penalty(self, calendar, steps, now, owner, source, footprint):
        if not steps or not self.prices:
            return 0.
        last = (self._last_priced_bucket + 1) * self.parameters.bucket_width - 1
        depart, _, claims = calendar.plan(steps, now, owner, start_node=source,
                                          footprint=footprint, latest_departure=last)
        return self.tour_penalty(calendar, steps, depart) if claims is not None else 0.

    def tour_penalty(self, calendar, steps, start):
        if not steps or not self.prices:
            return 0.
        t = start
        end = (self._last_priced_bucket + 1) * self.parameters.bucket_width
        if t >= end:
            return 0.
        path = [(None, t)]
        prices = {}
        for step in steps:
            if t >= end:
                break
            slot = step.resource, t
            path.append(slot)
            prices[slot] = self.toll(calendar, *slot)
            t += step.seconds
        # Anchor both ends at the evaluation time to isolate the frozen
        # score's toll term without subtractive cancellation.
        path.append(path[0])
        prices[path[0]] = 0.
        return horizon_score(path, {None: 0.}, prices)
