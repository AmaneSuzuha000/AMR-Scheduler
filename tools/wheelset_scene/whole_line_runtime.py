"""Coordinate shared resources for measured eighteen-stage workpiece execution."""

from contextlib import contextmanager
import math

from .finishing_flow import FinishingRuntime, FiniteStorage, FULL_STAGES, STORED_JOB, STORAGE_UNLOAD, at
from .front_flow import ORIGIN
from .material_supply import MaterialSupply
from .resource_runtime import Place, ResourceRuntime


def whole_line_places(capacity=1, station_capacities=None):
    """Build the ordered route with a default or per-place bay count."""
    overrides = dict(station_capacities or {})
    place_ids = {'infeed', *(stage['id'] for stage in FULL_STAGES)}
    if overrides.keys() - place_ids:
        raise ValueError('unknown whole-line place')
    if any(type(count) is not int or count < 1 for count in (capacity, *overrides.values())):
        raise ValueError('place capacity must be a positive integer')
    return [Place('infeed', overrides.get('infeed', capacity), ORIGIN)] + [
        Place(stage['id'], overrides.get(stage['id'], capacity), stage['target'], True)
        for stage in FULL_STAGES
    ]


def stopped_sample(observation, now):
    """Require a recent finite pose with stopped travel, rotation, and probe."""
    try:
        xyz, velocity = observation['xyz'], observation['velocity']
        if len(xyz) != 3 or len(velocity) != 3:
            return False
        values = [observation['time_s'], *xyz, *velocity, observation['omega'],
                  observation['probe'], observation['probe_velocity']]
        return all(math.isfinite(v) for v in values) and 0 <= now - observation['time_s'] <= .15 and (
            max(abs(v) for v in velocity) < .035 and abs(observation['omega']) < .025
            and abs(observation['probe']) < .005 and abs(observation['probe_velocity']) < .015)
    except (KeyError, TypeError, ValueError, OverflowError):
        return False


class WholeLineRuntime(ResourceRuntime):
    """Run one finishing worker per workpiece with shared bins, supply, and storage.

    Place capacities describe addressable bays. The finishing recipe still uses
    one shared storage slot and the measured dock-to-shuttle supply interface.
    """

    def __init__(self, run_id, *, supply=None, bin_capacity=4, timeout_s=600., worker_geometry=None,
                 capacity=1, station_capacities=None, carrier_ids=None, storage_capacity=1):
        """Configure positive bay counts and one or more uniquely named carriers."""
        places = whole_line_places(capacity, station_capacities)
        if isinstance(carrier_ids, str):
            raise ValueError('carrier_ids must be a sequence of carrier IDs')
        self.carrier_ids = tuple(carrier_ids) if carrier_ids is not None else tuple(
            f'carrier-{i}' for i in range(1, capacity + 1))
        if (not self.carrier_ids or any(not isinstance(item, str) or not item for item in self.carrier_ids)
                or len(set(self.carrier_ids)) != len(self.carrier_ids)):
            raise ValueError('unique nonempty carrier IDs required')
        self.bays = {p.id: tuple(f'{p.id}:{i}' for i in range(1, p.capacity + 1)) for p in places}
        if set(self.carrier_ids).intersection(bay for bays in self.bays.values() for bay in bays):
            raise ValueError('carrier and bay IDs must be distinct')
        self._legacy_identity = len(self.carrier_ids) == 1 and all(p.capacity == 1 for p in places)
        self._carrier_context = None
        self.carrier_commands = {}
        self.in_flight = {}
        self.bay_reservations = {}
        super().__init__(places, run_id=run_id, timeout_s=timeout_s)
        if not isinstance(bin_capacity, int) or bin_capacity < 2:
            raise ValueError('bin holds at least one identified pair')
        self.workers = {}
        self.storage = FiniteStorage(run_id, capacity=storage_capacity)
        self.worker_geometry = worker_geometry or {}
        self.supply = supply if supply is not None else MaterialSupply(run_id)
        self.bins = {'cap_bin': [], 'bearing_bin': []}
        self.bin_capacity = bin_capacity
        self.bin_holds = {name: set() for name in self.bins}
        self.waits = set()

    @property
    def carrier(self):
        """Expose the legacy transfer token, scoped to one carrier in base operations."""
        if self._carrier_context is not None:
            return self.carrier_commands.get(self._carrier_context)
        return next(iter(self.carrier_commands.values()), None)

    @carrier.setter
    def carrier(self, token):
        """Apply the base resource protocol's token update to its selected carrier."""
        carrier_id = self._carrier_context or self.carrier_ids[0]
        if token is None:
            self.carrier_commands.pop(carrier_id, None)
        else:
            self.carrier_commands[carrier_id] = token

    @contextmanager
    def _using_carrier(self, carrier_id):
        """Select the carrier whose token the base resource operation can change."""
        previous = self._carrier_context
        self._carrier_context = carrier_id
        try:
            yield
        finally:
            self._carrier_context = previous

    def _job_bay(self, job, place):
        """Return the occupied bay, including states seeded by legacy callers."""
        bays = self.bays[place]
        return bays[0] if len(bays) == 1 else self.jobs[job]['bay_id']

    @property
    def bay_occupants(self):
        """Return the workpiece currently occupying each occupied bay."""
        return {self._job_bay(job, place): job for place, jobs in self.stock.items() for job in jobs}

    def available_bay(self, place):
        """Find a bay free of both present workpieces and incoming reservations."""
        occupied = {self._job_bay(job, place) for job in self.stock[place]}
        return next((bay for bay in self.bays[place]
                     if bay not in occupied and bay not in self.bay_reservations), None)

    def admit(self, job, now, *, observation):
        """Admit an identified stopped workpiece into a free infeed bay."""
        if not isinstance(job, str) or not job or ':' in job:
            raise ValueError('unique nonempty workpiece identity required')
        if observation.get('entity') != job or not stopped_sample(observation, now) or not at(observation, ORIGIN, now):
            return False
        worker = FinishingRuntime(self.run_id + ':' + job, job, storage=self.storage)
        if job in self.worker_geometry:
            geometry = self.worker_geometry[job]
            if set(geometry['parts']) != set(worker.items) or set(geometry['components']) != set(worker.components):
                raise ValueError('workpiece geometry identities')
            worker.items = geometry['parts']
            worker.components = geometry['components']
        bay_id = self.available_bay('infeed')
        if bay_id is None or not self._admit(job, now, bay_id=bay_id):
            return False
        worker.bins = self.bins
        worker.capacity = self.bin_capacity
        self.workers[job] = worker
        return True

    def _issue(self, job, kind, source, target, now):
        """Bind both command protocols to the same job, carrier, and destination bay."""
        worker = self.workers[job]
        index = next(i for i, stage in enumerate(FULL_STAGES) if stage['id'] == target)
        state = self.jobs[job]
        previous = self.commands.get(self.in_flight.get(job))
        source_bay = self._job_bay(job, source)
        if previous is not None:
            carrier_id, bay_id = previous['carrier_id'], previous['bay_id']
        elif kind == 'transfer':
            carrier_id = next(item for item in self.carrier_ids if item not in self.carrier_commands)
            bay_id = self.available_bay(target)
        else:
            carrier_id = state.get('carrier_id', self.carrier_ids[0])
            bay_id = source_bay

        local = worker.issue(index, kind, now, replacement=worker.current)
        with self._using_carrier(carrier_id):
            command = super()._issue(job, kind, source, target, now)
        identities = dict(execution_id=local, stage_id=target, carrier_id=carrier_id,
                          source_bay_id=source_bay, bay_id=bay_id)
        command.update(identities)
        self.commands[command['id']].update(identities)
        self.pending[-1].update(identities)
        self.events[-1]['command'].update(identities)
        self.in_flight[job] = command['id']
        if kind == 'transfer':
            self.bay_reservations[bay_id] = job
        if kind == 'device' and target in {'opening', 'demount'}:
            bin_id = 'cap_bin' if target == 'opening' else 'bearing_bin'
            self.bin_holds[bin_id].update(n for n, item in worker.items.items() if item['bin'] == bin_id)
        if kind == 'device' and (job, target) not in self.supply.consumed:
            self.supply.consume(job, target, local, now)
        return command

    def _bin_available(self, job, station):
        """Test whether the shared part bin can accept the job's identified parts."""
        if station not in {'opening', 'demount'}:
            return True
        bin_id = 'cap_bin' if station == 'opening' else 'bearing_bin'
        names = {n for n, item in self.workers[job].items.items() if item['bin'] == bin_id}
        return len(set(self.bins[bin_id]) | self.bin_holds[bin_id] | names) <= self.bin_capacity

    def dispatch(self, now, *, device_ready=None, transfer_ready=None):
        """Issue eligible device operations and transfers with independent reservations."""
        self._time(now)
        for job, state in sorted(self.jobs.items(), key=lambda pair: (-pair[1]['index'], pair[0])):
            if state['state'] != 'ready' or job in self.in_flight:
                continue
            place = self.places[state['index']]
            if place.device and not state['device_done']:
                if device_ready is not None and not device_ready(place.id):
                    continue
                if not self._bin_available(job, place.id):
                    key = (job, place.id)
                    if key not in self.waits:
                        self.waits.add(key)
                        self._event('PART_BIN_WAIT', now, job=job, station=place.id)
                    continue
                if self.supply.can_start(job, place.id, now):
                    self._issue(job, 'device', place.id, place.id, now)
            elif state['index'] + 1 < len(self.places) and len(self.carrier_commands) < len(self.carrier_ids):
                target = self.places[state['index'] + 1]
                bay = self.available_bay(target.id)
                if bay is not None:
                    carrier = next(cid for cid in self.carrier_ids if cid not in self.carrier_commands)
                    if transfer_ready is None or transfer_ready(job, carrier, bay, now):
                        self._issue(job, 'transfer', place.id, target.id, now)
        result, self.pending = self.pending, []
        return result

    def observe(self, *args, **kwargs):
        """Reject the unmeasured resource-only completion interface."""
        raise ValueError('use complete with identified measured observation, not a device_complete flag')

    def complete(self, token, now, observation, *, simulate_device=None):
        """Advance only the active command with matching stopped arrival evidence."""
        self._time(now)
        command = self.commands.get(token)
        if (command is None or command['status'] != 'active'
                or self.in_flight.get(command['job']) != token):
            return False
        if now - command['issued_at'] >= self.timeout:
            self._fail(command, 'feedback_timeout', now)
            return False
        expected = dict(command_id=token, stage_id=command['stage_id'], carrier_id=command['carrier_id'],
                        bay_id=command['bay_id'])
        if any(observation.get(key, value if self._legacy_identity else None) != value
               for key, value in expected.items()):
            return False
        job, bay_id = command['job'], command['bay_id']
        transfer = command['kind'] == 'transfer'
        if transfer and (self.bay_reservations.get(bay_id) != job
                         or self.carrier_commands.get(command['carrier_id']) != token):
            return False
        if observation.get('entity') != job or not stopped_sample(observation, now):
            return False
        if observation['time_s'] < command['issued_at']:
            return False
        target = next(p.target for p in self.places if p.id == command['target'])
        if not at(observation, target, now):
            return False
        worker = self.workers[job]
        if not transfer and simulate_device is not None:
            simulate_device(worker, command['execution_id'], now, observation)
        if not worker.complete(command['execution_id'], now, observation):
            return False
        with self._using_carrier(command['carrier_id']):
            accepted = super().observe(token, now=now, observed_at=observation['time_s'],
                                       pose=observation['xyz'], device_complete=not transfer)
        if not accepted:
            raise RuntimeError('measured completion rejected by resource runtime')
        del self.in_flight[job]
        if transfer:
            del self.bay_reservations[bay_id]
            self.jobs[job].update(bay_id=bay_id, carrier_id=command['carrier_id'])
        else:
            for names in self.bin_holds.values():
                names.difference_update(worker.items)
        return True

    def _fail(self, command, reason, now):
        """Latch the fault in both protocols while retaining the occupied resources."""
        worker = self.workers[command['job']]
        if not worker.fail(command['execution_id'], now, reason):
            raise RuntimeError('worker fault latch rejected')
        with self._using_carrier(command['carrier_id']):
            super()._fail(command, reason, now)

    def fail(self, token, now, reason):
        """Fail an active command without giving away its carrier or bay."""
        self._time(now)
        command = self.commands.get(token)
        if command is None or command['status'] != 'active':
            return False
        self._fail(command, reason, now)
        return True

    def confirm_stopped(self, token, *, now, observations):
        """Require fresh stopped measurements from every axis of the failed job."""
        self._time(now)
        command = self.commands.get(token)
        if command is None or command['status'] != 'failed':
            return False
        worker = self.workers[command['job']]
        required = {worker.job, *worker.items, *worker.components}
        if command['target'] == 'press':
            required.update({'press_ram_left', 'press_ram_right'})
        if not required.issubset(observations):
            return False
        fault_time = next((event['time_s'] for event in self.events
                           if event['event'] == 'FAULT_LATCHED' and event['command_id'] == token), None)
        if fault_time is None:
            return False
        for name in required:
            sample = observations[name]
            if sample.get('entity') != name or not stopped_sample(sample, now) or sample['time_s'] < fault_time:
                return False
        stamp = min(observations[name]['time_s'] for name in required)
        with self._using_carrier(command['carrier_id']):
            accepted = super().confirm_stopped(token, now=now, observed_at=stamp, stopped=True)
        if not accepted:
            return False
        if not worker.stopped(command['execution_id'], now, observations):
            raise RuntimeError('worker stop confirmation rejected')
        return True

    def recover(self, token, now, *, transfer_ready=None):
        """Replace the stopped command on its original carrier and bay."""
        command = self.commands.get(token)
        if command is None:
            return super().recover(token, now)
        if (command['kind'] == 'transfer' and command['status'] == 'failed' and command['stop_confirmed']
                and transfer_ready is not None
                and not transfer_ready(command['job'], command['carrier_id'], command['bay_id'], now)):
            return None
        with self._using_carrier(command['carrier_id']):
            return super().recover(token, now)

    def check(self):
        """Check that each occupied or reserved bay and carrier belongs to one job."""
        if self._legacy_identity:
            return super().check()
        if self._carrier_context is not None:
            return
        for place in self.places:
            occupied = [self._job_bay(job, place.id) for job in self.stock[place.id]]
            incoming = {bay: self.bay_reservations[bay] for bay in self.bays[place.id]
                        if bay in self.bay_reservations}
            if not set(occupied).issubset(self.bays[place.id]):
                raise RuntimeError('bay occupancy outside declared place bays')
            if not (len(set(occupied)) == len(occupied) and set(occupied).isdisjoint(incoming)):
                raise RuntimeError('duplicate bay occupancy or reserved/occupied overlap')
            if len(set(incoming.values())) != len(incoming):
                raise RuntimeError('duplicate incoming bay reservation')
            if set(incoming.values()) != self.reserved[place.id]:
                raise RuntimeError('bay reservations disagree with reserved stock')
        transfers = {}
        for job, token in self.in_flight.items():
            command = self.commands[token]
            if command['job'] != job or job not in self.stock[command['source']]:
                raise RuntimeError('in-flight command disagrees with its source stock')
            if command['kind'] == 'transfer':
                if command['carrier_id'] in transfers:
                    raise RuntimeError('two transfers share one carrier')
                transfers[command['carrier_id']] = token
                if self.bay_reservations.get(command['bay_id']) != job:
                    raise RuntimeError('transfer bay reservation disagrees with in-flight job')
        if self.carrier_commands != transfers:
            raise RuntimeError('carrier tokens disagree with in-flight transfers')

    def release_outfeed(self, *args, **kwargs):
        """Keep final station occupancy until measured storage unload."""
        raise ValueError('storage occupancy is released only by complete_unload')

    def begin_unload(self, now):
        """Issue a release token for the next ready finished workpiece in storage."""
        self._time(now)
        for slot in self.storage.slots:
            job = slot['occupant']
            if job is None or slot['release_token'] is not None:
                continue
            if job != STORED_JOB:
                state = self.jobs.get(job)
                if state is None or state['index'] != len(self.places) - 1 or state['state'] != 'ready' or not state['device_done']:
                    continue
            return self.storage.begin_release(now, job=job)
        return None

    def complete_unload(self, token, now, observation):
        """Release only the storage slot paired with ``token`` after measured unloading."""
        self._time(now)
        job = self.storage.occupant_for_token(token)
        if token is None or job is None:
            return False
        if observation.get('entity') != job or not stopped_sample(observation, now):
            return False
        issued = next(event['time_s'] for event in self.storage.events
                      if event['event'] == 'STORAGE_RELEASE_ISSUED' and event['command_id'] == token)
        if observation['time_s'] < issued or not at(observation, STORAGE_UNLOAD, now):
            return False
        if not self.storage.released(token, now, observation):
            return False
        if job != STORED_JOB:
            if not super().release_outfeed(job, now):
                raise RuntimeError('outfeed release rejected after storage unload')
        return True
