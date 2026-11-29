"""Wall-clock replay of a shared half-duplex E220 channel.

Raw opportunities are indexed per mote. Sleeping nodes jump to their next
eligible raw opportunity, so absent observations never create synthetic data.
"""

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from hashlib import sha256
from heapq import heappop, heappush
from itertools import count
from random import Random
from struct import Struct
from statistics import median

import numpy as np

from tais.closed_loop.controller import ClosedLoopPolicy
from tais.config import load as load_v1
from tais.closed_loop.state import LinkTelemetry
from tais.real_data.spatial_identifiability import run_spatial_detector

from . import baselines as b
from .core import (
    BET_SPACING_MS, PEEL_MS, Q16, Certificate, EWGateway, SlopePanel, distance_cm, ew_evaluate,
)

MINUTE = b.MINUTE
SESSION_START = 9 * 60 * MINUTE
WARMUP = 60 * MINUTE
END = 3 * 60 * MINUTE
WINDOW = 5 * MINUTE
ASSESS = 10 * MINUTE
DEADLINE = 15 * MINUTE
POLL_TTL = 75_000
GRANT_COOLDOWN_MS = 48_000
UPLINK_TTL = 120_000
AUX_US = 30_450
OCCUPANCY = (AUX_US + 999) // 1000
WIRE = {
    "uplink": Struct("<BBHIIii"),  # type, flags, mote, seq, timestamp, value, integrity
    "grant": Struct("<BBHIII"),    # type, flags, mote, seq, expiry, integrity
    "response": Struct("<BBHIIIii"),
    "ack": Struct("<BBHII"),
}
SCENARIOS = (
    "clean_background", "single_drift", "cohort_multi_drift", "common_env_ramp",
    "drift_plus_event", "corrupted_ref_stress",
)


@dataclass(frozen=True)
class Budget:
    name: str
    tx: int
    bytes: int
    aux_us: int

    @classmethod
    def frames(cls, name, tx):
        return cls(name, tx, 18 * tx, AUX_US * tx)


BUDGETS = tuple(Budget.frames(name, tx)
                for name, tx in (("tight", 12), ("medium", 24), ("generous", 48)))


@dataclass(frozen=True)
class Packet:
    start_ms: int
    kind: str
    mote: int
    sequence: int
    sample_ms: int
    retry: int
    trace_index: int
    delivered: bool
    bytes: int
    aux_us: int
    grant_id: int = 0


class Ledger:
    def __init__(self, budget, keep=True):
        self.budget = budget
        self.used = defaultdict(lambda: [0, 0, 0])
        self.reserved = Counter()
        self.totals = Counter()
        self.packets = [] if keep else None
        self.busy_until = 0
        self.denials = 0
        self.denial_log = []

    def deny(self, now, kind, reason):
        self.denials += 1
        self.denial_log.append((now, kind, reason))
        return False

    def admits(self, now, kind, ack_rtt):
        window = now // WINDOW
        ack = kind != "grant"
        if now + (ack_rtt if ack else OCCUPANCY) + OCCUPANCY >= (window + 1) * WINDOW:
            return self.deny(now, kind, "window_boundary")
        tx, size, air = self.used[window]
        reserve = self.reserved[window] + ack
        if (tx + 1 + reserve > self.budget.tx
                or size + WIRE[kind].size + reserve * WIRE["ack"].size > self.budget.bytes
                or air + (1 + reserve) * AUX_US > self.budget.aux_us):
            return self.deny(now, kind, "resource_cap")
        return True

    def charge(self, now, kind, mote, sequence, sample, retry, trace_index, delivered, grant_id=0):
        assert now >= self.busy_until
        if sample >= 0:
            assert sample <= now
        self.busy_until = now + OCCUPANCY
        size = WIRE[kind].size
        row = self.used[now // WINDOW]
        row[0] += 1
        row[1] += size
        row[2] += AUX_US
        self.totals[kind] += 1
        self.totals["tx"] += 1
        self.totals["bytes"] += size
        self.totals["aux_us"] += AUX_US
        self.totals["retries"] += bool(retry and kind != "ack")
        assert row[0] <= self.budget.tx and row[1] <= self.budget.bytes and row[2] <= self.budget.aux_us
        if self.packets is not None:
            self.packets.append(Packet(now, kind, mote, sequence, sample, retry, trace_index,
                                       delivered, size, AUX_US, grant_id))


def audit_packets(packets, budget, profile=None, offset=0):
    """Rebuild resource charges, delivery trace order, and transaction lineage."""
    windows = defaultdict(lambda: [0, 0, 0])
    totals = Counter()
    last_end = 0
    initiating, unacked, grants = {}, {}, {}
    attempts = 0
    for p in packets:
        assert p.start_ms >= last_end and (p.sample_ms < 0 or p.sample_ms <= p.start_ms)
        last_end = p.start_ms + OCCUPANCY
        size = WIRE[p.kind].size
        assert p.bytes == size and p.aux_us == AUX_US
        window = p.start_ms // WINDOW
        row = windows[window]
        row[0] += 1
        row[1] += size
        row[2] += AUX_US
        key = p.sequence, p.retry
        if p.kind == "ack":
            parent = unacked.pop(key)
            assert parent.mote == p.mote and parent.sample_ms == p.sample_ms
            assert parent.grant_id == p.grant_id and parent.trace_index == p.trace_index
            assert parent.start_ms // WINDOW == window and p.delivered
        else:
            if profile is not None:
                index = (offset + attempts) % len(profile.outcomes)
                assert p.trace_index == index and p.delivered == bool(profile.outcomes[index])
            attempts += 1
            if p.kind == "grant":
                assert not p.grant_id and p.sequence not in grants and not p.retry
                grants[p.sequence] = p
            else:
                assert key not in initiating and p.retry in (0, 1)
                if p.retry:
                    parent = initiating[p.sequence, 0]
                    assert not parent.delivered and parent.mote == p.mote
                    assert parent.sample_ms == p.sample_ms and parent.grant_id == p.grant_id
                initiating[key] = p
                if p.delivered:
                    unacked[key] = p
                if p.kind == "response":
                    grant = grants[p.grant_id]
                    assert grant.delivered and grant.mote == p.mote
                    assert grant.start_ms + OCCUPANCY <= p.sample_ms <= p.start_ms < grant.start_ms + POLL_TTL
                else:
                    assert not p.grant_id
        totals.update({p.kind: 1, "tx": 1, "bytes": size, "aux_us": AUX_US,
                       "retries": int(bool(p.retry and p.kind != "ack"))})
    assert not unacked
    assert all(tx <= budget.tx and size <= budget.bytes and air <= budget.aux_us
               for tx, size, air in windows.values())
    return totals


@dataclass(frozen=True)
class Raw:
    times: tuple
    values: tuple

    def next(self, when):
        position = bisect_left(self.times, when)
        return position if position < len(self.times) else None


def topology(locations):
    xy = [tuple(round(x * 100) for x in locations[mote]) for mote in sorted(locations)]
    return xy, np.array([[distance_cm(a, c) for c in xy] for a in xy])


def raw_day(records, mote_ids):
    result = []
    for mote in mote_ids:
        samples = [(round(sec * 1000) - SESSION_START, round(temp * 1000))
                   for sec, temp, _ in records.get(mote, ())
                   if SESSION_START <= round(sec * 1000) < SESSION_START + END]
        result.append(Raw(tuple(t for t, _ in samples), tuple(y for _, y in samples)))
    return result


def seed_for(*parts):
    return int.from_bytes(sha256("|".join(map(str, parts)).encode()).digest()[:8], "big")


@dataclass
class Truth:
    fault: dict
    event: dict
    reference: int | None
    start: int
    fault_end: int

    def is_fault(self, mote, sample):
        return mote in self.fault and self.fault[mote] <= sample < self.fault_end


def scenario(raw, xy, distances, centers, day, seed, name):
    n = len(raw)
    rng = Random(seed_for("scenario-v2", day, seed))
    center = rng.choice(centers or tuple(range(n)))
    close = sorted((i for i in range(n) if i != center), key=lambda i: distances[center, i])
    start = WARMUP + (15 + rng.randrange(11)) * MINUTE
    polarity = rng.choice((-1, 1))
    cluster = rng.randint(3, 5)
    affected = [center, *close[:cluster - 1]] if name == "cohort_multi_drift" else [center]
    if name in ("clean_background", "common_env_ramp"):
        affected = []
    reference = close[0] if name == "corrupted_ref_stress" else None
    fault_length = 44 * MINUTE
    fade = 7 * MINUTE
    onset = start + 375_000  # Linear 0->4000 mC in 10 min crosses 2500 mC here.
    truth = Truth({i: onset for i in affected}, {}, reference, start, start + fault_length)
    if reference is not None:
        truth.fault[reference] = onset
    xmin, xmax = min(x for x, _ in xy), max(x for x, _ in xy)
    environmental = name in ("common_env_ramp", "drift_plus_event")
    injected = []
    for i, stream in enumerate(raw):
        if i not in truth.fault and not environmental:
            injected.append(stream)
            continue
        x, _ = xy[i]
        span = max(1, xmax - xmin)
        lag = 7 * MINUTE * (x - xmin) // span
        amplitude = 2150 + 350 * (x - xmin) // span
        ramp_length = 50 * MINUTE
        event_start = start - 15 * MINUTE + lag
        if environmental:
            crossing = event_start + (1800 * ramp_length + amplitude - 1) // amplitude
            truth.event[i] = (crossing, event_start + 65 * MINUTE)
        values = []
        for t, y in zip(stream.times, stream.values):
            if i in truth.fault:
                at = t - start
                if 0 <= at < fault_length:
                    y += polarity * min(4000, at * 4000 // (10 * MINUTE))
                elif fault_length <= at < fault_length + fade:
                    y += polarity * (fault_length + fade - at) * 4000 // fade
            if environmental:
                at = t - event_start
                if 0 <= at < 65 * MINUTE:
                    y += amplitude * min(at, ramp_length) // ramp_length
                elif 65 * MINUTE <= at < 115 * MINUTE:
                    y += amplitude * (115 * MINUTE - at) // ramp_length
            values.append(y)
        injected.append(Raw(stream.times, tuple(values)))
    return injected, truth


def raw_triggers(raw, threshold=550):
    """Loss-independent node-local change detector, computed as a causal scan."""
    events = []
    for mote, stream in enumerate(raw):
        if not stream.times:
            continue
        base = stream.values[0]
        last = stream.times[0]
        for t, value in zip(stream.times, stream.values):
            if t - last >= 95_000 and abs(value - base) >= threshold:
                events.append((t, mote, value))
                base, last = value, t
    return tuple(sorted(events))


class Outcomes:
    def __init__(self, n, truth):
        self.truth = truth
        self.rows = [0] * (n * ((END - WARMUP) // ASSESS))
        self.healthy = [True] * len(self.rows)
        for mote, start in truth.fault.items():
            for sample in range(WARMUP, END, ASSESS):
                if sample < truth.fault_end and sample + ASSESS > start:
                    self.healthy[(sample - WARMUP) // ASSESS * n + mote] = False
        self.n = n
        self.fault_hits = {}
        self.first_fault_ms = {}
        self.fault_decisive = set()
        self.event_hits = {}
        self.event_false = set()
        self.certificates = Counter()

    def update(self, mote, stamp, now, certificate, physical):
        if not WARMUP <= stamp < END or now >= END:
            return
        truth = self.truth
        fault = certificate == Certificate.FAULT
        if fault:
            self.first_fault_ms.setdefault(mote, now)
        decisive = fault or certificate == Certificate.HEALTHY
        index = (stamp - WARMUP) // ASSESS * self.n + mote
        self.rows[index] |= 1 * decisive | 2 * fault
        self.certificates[certificate.name.lower()] += 1
        onset = truth.fault.get(mote)
        if onset is not None and onset <= stamp <= now <= onset + DEADLINE:
            if decisive:
                self.fault_decisive.add(mote)
            if fault:
                self.fault_hits.setdefault(mote, now - onset)
        event = truth.event.get(mote)
        if event and event[0] <= stamp < event[1]:
            if physical and now <= event[0] + DEADLINE:
                self.event_hits.setdefault(mote, now - event[0])
            if fault and mote not in truth.fault:
                self.event_false.add(mote)

    def metrics(self):
        fault_latencies = list(self.fault_hits.values())
        return {
            "fault_hits": len(fault_latencies), "fault_total": len(self.truth.fault),
            "fault_unresolved": len(self.truth.fault) - len(self.fault_decisive),
            "latency_sum_ms": sum(fault_latencies),
            "deadline_censored_latency_sum_ms": (sum(fault_latencies)
                                                 + (len(self.truth.fault) - len(fault_latencies)) * DEADLINE),
            "first_latch_false_mote_sessions": len(self.first_fault_ms.keys() - self.truth.fault.keys()),
            "healthy_mote_sessions": self.n - len(self.truth.fault),
            "false_fault_windows": sum(bool(row & 2) for row, good in zip(self.rows, self.healthy) if good),
            "healthy_windows": sum(self.healthy), "unresolved_windows": sum(not row & 1 for row in self.rows),
            "assessment_windows": len(self.rows), "event_hits": len(self.event_hits),
            "event_total": len(self.truth.event), "event_false": len(self.event_false),
            "event_healthy_total": len(self.truth.event.keys() - self.truth.fault.keys()),
            "reference_fault_hit": int(self.truth.reference in self.fault_hits),
            "primary_stress_hit": int(self.truth.reference is not None and
                                      any(i != self.truth.reference for i in self.fault_hits)),
            **{f"issued_{key}": self.certificates[key]
               for key in ("healthy", "fault", "unresolved", "outside_model")},
        }


@dataclass(frozen=True)
class Report:
    mote: int
    stamp: int
    value: int
    trigger: bool
    grant: int = 0
    seq: int = 0
    retry: int = 0
    copies: int = 1
    snapshot: dict | None = None


class Replay:
    def __init__(self, method, raw, distances, models, truth, profile, budget,
                 point, pair_key, triggers, keep_packets=True, *, calibration=None,
                 shadow=False, residuals=None, peel=True, warmup_anchoring=True,
                 outside_fallback=True, tier2_preemption=True, bet_spacing_ms=BET_SPACING_MS,
                 grant_cooldown_ms=GRANT_COOLDOWN_MS):
        self.method, self.raw, self.models = method, raw, models
        self.profile, self.budget = profile, budget
        self.n = len(raw)
        self.keep_packets = keep_packets
        self.ledger = Ledger(budget)
        self.neighbors = np.argsort(distances, axis=1)[:, 1:].tolist()
        self.bet_spacing_ms = bet_spacing_ms
        self.grant_cooldown_ms = grant_cooldown_ms
        self.tier2_preemption = tier2_preemption
        self.witness_options = dict(peel=peel, warmup_anchoring=warmup_anchoring,
                                    outside_fallback=outside_fallback, bet_spacing_ms=bet_spacing_ms)
        self.witness_states = None
        if method in b.WITNESS_POLICIES:
            if calibration is None:
                raise ValueError("The shared witness decoder requires a prefix calibration")
            self.rosters, self.thresholds, self.gains = calibration
            self.witness_states = [EWGateway(bet_spacing_ms=bet_spacing_ms) for _ in raw]
        self.shadow, self.residuals = shadow, residuals
        self.confirmation_grants = {}
        self.suspects = set()
        self.online_loss_q16 = Q16 // 4
        self.mote_loss_q16 = [0] * self.n
        self.eventq = []
        self.serial = count()
        self.identifiers = count(1)
        self.offset = seed_for("e220-v2", pair_key, profile.run_id) % len(profile.outcomes)
        self.rng = Random(seed_for("innovation-v2", pair_key))
        self.attempts = 0
        self.rtt = round(profile.mean_ack_rtt_ms)
        self.now = self.dispatch_after = 0
        self.mac_due = None
        self.offers = {}
        self.grants = {}
        self.granted_motes = {}
        self.awaiting = {}
        self.pending = {}
        self.cache = [None] * self.n
        self.history = [[] for _ in raw]
        self.slot_history = [{} for _ in raw]
        self.normal_cache = {}
        self.stamps = np.full(self.n, -WINDOW, dtype=np.int64)
        self.last_grant = self.stamps.copy()
        self.results = Outcomes(self.n, truth)
        self.counts = Counter(poll_target_resolutions=0, multi_target_polls=0)
        if self.witness_states is not None:
            self.counts.update(dict.fromkeys(
                ("witness_samples", "witness_available_samples", "quorum_available_samples",
                 "strict_slope_samples", "outside_slope_samples", "local_only_samples",
                 "witness_bets", "witness_bets_ge1", "witness_bets_ge2", "physical_excursion_samples"), 0))
        self.confirmed = [{} for _ in raw]
        self.loss_ema = [0.] * self.n
        self.jalc = None
        if method == b.V1:
            config = load_v1()
            config["channels"] = {"temperature": config["channels"]["temperature"]}
            self.jalc = [ClosedLoopPolicy(config) for _ in raw]
        self.innov = [b.Innovation(s) for s in models.innovation_scale] if method == b.INNOVATION else None
        self.kalman = b.SpatialKalman(models) if method == b.KALMAN else None
        self.pca = b.DynamicPCA(models) if method == b.PCA else None
        self.aci = b.AdaptiveConformal(models) if method == b.CONFORMAL else None
        self.dense = method == b.ORACLE
        self.round_robin = method in (b.WITNESS, b.PASSIVE, b.PCA, b.CONFORMAL)
        self.active = method in (b.WITNESS, b.WHITTLE, b.CORRELATED, b.KALMAN)
        self.online_loss = 0.25
        self.triggers = triggers

    def push(self, when, handler, *args):
        if when < END:
            heappush(self.eventq, (when, next(self.serial), handler, args))

    def wake(self, mote, when, reason, grant=0):
        index = self.raw[mote].next(when)
        if index is not None:
            self.push(self.raw[mote].times[index], self.acquire, mote, index, reason, grant)

    def start(self):
        if self.dense:
            for mote, stream in enumerate(self.raw):
                for index in range(len(stream.times)):
                    self.push(stream.times[index], self.acquire, mote, index, "dense", 0)
        else:
            if not self.jalc and not self.innov:
                for t, mote, value in self.triggers:
                    self.push(t, self.local_trigger, mote, t, value, True)
            for i in range(self.n):
                if self.jalc or self.innov or self.round_robin:
                    step = WINDOW if self.round_robin else MINUTE
                    self.wake(i, (i * step) // self.n, "periodic")
            if self.active and self.method != b.WITNESS:
                self.kick(0)
            for now in range(WARMUP, END, ASSESS):
                self.push(now, self.age_probe)

    def age_probe(self):
        self.counts["age_sum_ms"] += int(np.sum(self.now - self.stamps))
        self.counts["age_probes"] += self.n
        self.counts["stale_probes"] += int(np.sum(self.now - self.stamps > 15 * MINUTE))

    def run(self):
        self.start()
        while self.eventq:
            self.now, _, handler, args = heappop(self.eventq)
            handler(*args)
        if self.jalc:
            self.spatial_knn()
            for policy in self.jalc:
                for sensor in policy.trust.values():
                    sensor.close()
        if not self.dense:
            assert audit_packets(self.ledger.packets, self.budget, self.profile, self.offset) == self.ledger.totals
        windows = self.ledger.used
        row = self.results.metrics() | dict(self.counts)
        row.update({key: self.ledger.totals[key] for key in
                    ("tx", "bytes", "aux_us", "grant", "response", "ack", "uplink", "retries")})
        row["packet_audited"] = int(not self.dense)
        row.update({"cap_tx": 0 if self.dense else self.budget.tx,
                    "cap_bytes": 0 if self.dense else self.budget.bytes,
                    "cap_aux_us": 0 if self.dense else self.budget.aux_us,
                    "charged_windows": len(windows), "budget_denials": self.ledger.denials,
                    "max_window_tx": max((v[0] for v in windows.values()), default=0),
                    "max_window_bytes": max((v[1] for v in windows.values()), default=0),
                    "max_window_aux_us": max((v[2] for v in windows.values()), default=0)})
        return row, self.ledger.packets if self.keep_packets else None

    def acquire(self, mote, index, reason, grant):
        raw = self.raw[mote]
        stamp, value = raw.times[index], raw.values[index]
        assert stamp == self.now
        if reason == "grant":
            if grant in self.grants and self.now < self.grants[grant][1]:
                self.offer(Report(mote, stamp, value, False, grant=grant))
            return
        if self.dense:
            self.receive(Report(mote, stamp, value, True))
            return
        if self.jalc:
            policy = self.jalc[mote]
            controller = policy.controller
            t = stamp / 1000
            if controller.last_t is not None and t < controller.last_t + controller.last_interval - 1e-9:
                self.wake(mote, int(np.ceil((controller.last_t + controller.last_interval) * 1000 - 1e-7)), "periodic")
                return
            if controller.last_t is not None and stamp <= round(controller.last_t * 1000):
                self.wake(mote, stamp + 1, "periodic")
                return
            policy.update(t, {"temperature": value / 1000}, self.telemetry(mote))
            decision = policy.last_decision
            if decision.upload:
                rush = any(reason.split(":", 1)[0] in
                           ("first", "event_edge", "health_edge", "validity", "deadband")
                           for reason in decision.reasons)
                self.offer(Report(mote, stamp, value, rush, copies=decision.redundancy_k,
                                  snapshot=controller._pending_snapshot))
            self.wake(mote, round(decision.next_sample_s * 1000), "periodic")
        elif self.innov:
            predictor = self.innov[mote]
            if predictor.offer(value, stamp, self.rng.random(), WINDOW):
                trigger = predictor.confirmed is not None and abs(value - predictor.confirmed[1]) >= 550
                self.local_trigger(mote, stamp, value, trigger)
            self.wake(mote, stamp + 30_000, "periodic")
        else:
            self.local_trigger(mote, stamp, value, False)
            due = (stamp // WINDOW + 1) * WINDOW + (mote * WINDOW) // self.n
            if due - stamp > WINDOW:
                due -= WINDOW
            self.wake(mote, due, "periodic")

    def telemetry(self, mote):
        return LinkTelemetry(loss_ema=self.loss_ema[mote], last_confirmed_finite_t=self.confirmed[mote])

    def local_trigger(self, mote, stamp, value, trigger):
        self.offer(Report(mote, stamp, value, trigger))

    def offer(self, report):
        key = report.mote, bool(report.grant)
        old = self.offers.get(key)
        if old is None or report.trigger or not old.trigger or self.now - old.stamp >= UPLINK_TTL:
            self.offers[key] = report
        self.kick(self.now)

    def kick(self, when):
        when = max(when, self.dispatch_after)
        if self.mac_due is None or when < self.mac_due:
            self.mac_due = when
            self.push(when, self.dispatch, when)

    def dispatch(self, ticket):
        if ticket != self.mac_due:
            return
        self.mac_due = None
        now = self.now
        if now < self.ledger.busy_until:
            self.kick(self.ledger.busy_until)
            return
        window = now // WINDOW
        charge = self.ledger.used[window][0] + self.ledger.reserved[window]
        if charge >= self.budget.tx:
            self.ledger.deny(now, "dispatch", "resource_cap")
            self.kick((window + 1) * WINDOW)
            return
        release = window * WINDOW + max(0, (charge - 2) * WINDOW // self.budget.tx)
        if release > now:
            self.kick(release)
            return
        choices = []
        for key, r in tuple(self.offers.items()):
            if now - r.stamp >= UPLINK_TTL or (r.grant and r.grant not in self.grants):
                del self.offers[key]
            elif r.mote not in self.awaiting:
                choices.append((not bool(r.grant), not r.trigger, r.stamp, r.mote, key, r))
        report = min(choices)[-1] if choices else None
        kind = "response" if report and report.grant else "uplink"
        offered = report
        if report is not None and not self.ledger.admits(now, kind, self.rtt):
            report = None
        if self.method == b.WITNESS and self.suspects:
            mote, targets = self.schedule_witness(offered)
            if not self.tier2_preemption and report and report.trigger and not report.grant:
                mote = None
            if mote is not None and self.ledger.admits(now, "grant", self.rtt):
                self.send_grant(mote, targets)
                report = None
        if report is not None:
            del self.offers[report.mote, bool(report.grant)]
            self.send_report(kind, report)
        elif self.active and self.method != b.WITNESS and self.ledger.admits(now, "grant", self.rtt):
            mote, targets = self.schedule_poll()
            if mote is not None:
                self.send_grant(mote, targets)
        polling = self.active and (self.method != b.WITNESS or self.suspects)
        if polling or self.offers:
            self.dispatch_after = now + (WINDOW // self.budget.tx if (polling or report) else 1000)
            self.kick(self.dispatch_after)

    def link(self):
        index = (self.offset + self.attempts) % len(self.profile.outcomes)
        self.attempts += 1
        return index, bool(self.profile.outcomes[index])

    def send_report(self, kind, report):
        if not report.seq:
            report = replace(report, seq=next(self.identifiers))
        index, arrives = self.link()
        now = self.now
        self.ledger.charge(now, kind, report.mote, report.seq, report.stamp, report.retry, index, arrives, report.grant)
        self.ledger.reserved[now // WINDOW] += 1
        self.awaiting[report.mote] = report.seq
        if arrives:
            self.push(now + OCCUPANCY, self.receive, report)
            self.push(now + self.rtt - OCCUPANCY, self.ack_tx, report, now // WINDOW, index)
        else:
            self.push(now + self.rtt + 40, self.timeout, report, now // WINDOW)

    def ack_tx(self, report, window, index):
        if self.now < self.ledger.busy_until:
            self.push(self.ledger.busy_until, self.ack_tx, report, window, index)
            return
        self.ledger.reserved[window] -= 1
        self.ledger.charge(self.now, "ack", report.mote, report.seq, report.stamp,
                           report.retry, index, True, report.grant)
        self.push(self.now + OCCUPANCY, self.feedback, report, True)

    def timeout(self, report, window):
        self.ledger.reserved[window] -= 1
        self.feedback(report, False)
        if report.retry == 0 and (report.trigger or report.grant or report.copies > 1):
            key = report.mote, bool(report.grant)
            if key not in self.offers and self.now - report.stamp < UPLINK_TTL:
                self.offer(replace(report, retry=1))

    def feedback(self, report, successful):
        mote = report.mote
        self.awaiting.pop(mote, None)
        self.online_loss = .95 * self.online_loss + .05 * (not successful)
        self.loss_ema[mote] = .8 * self.loss_ema[mote] + .2 * (not successful)
        if self.method == b.WITNESS:
            loss = 0 if successful else Q16
            self.online_loss_q16 = (19 * self.online_loss_q16 + loss) // 20
            self.mote_loss_q16[mote] = (4 * self.mote_loss_q16[mote] + loss) // 5
        if successful:
            self.confirmed[mote]["temperature"] = report.stamp / 1000
            if self.innov:
                self.innov[mote].confirmed = report.stamp, report.value
        if self.jalc:
            controller = self.jalc[mote].controller
            latest = self.offers.get((mote, False))
            controller._pending_snapshot = report.snapshot
            controller.on_tx_result(self.now / 1000, successful, self.telemetry(mote))
            if latest is not None:
                controller._pending_snapshot = latest.snapshot

    def send_grant(self, mote, targets):
        now = self.now
        identifier = next(self.identifiers)
        expires = now + POLL_TTL
        self.grants[identifier] = mote, expires, targets
        self.granted_motes[mote] = identifier
        self.last_grant[mote] = now
        if self.method == b.WITNESS:
            assert targets == (mote,)
            self.confirmation_grants[mote] = self.confirmation_grants.get(mote, 0) + 1
        index, arrives = self.link()
        self.ledger.charge(now, "grant", mote, identifier, -1, 0, index, arrives)
        if arrives:
            self.push(now + OCCUPANCY, self.grant_arrival, mote, identifier)
        self.push(expires, self.expire, identifier)

    def grant_arrival(self, mote, identifier):
        self.wake(mote, self.now, "grant", identifier)

    def expire(self, identifier):
        state = self.grants.pop(identifier, None)
        if state:
            self.granted_motes.pop(state[0], None)
            self.counts["grants_expired"] += 1

    def schedule_poll(self):
        now = self.now
        if self.method == b.WITNESS:
            return self.schedule_witness()
        candidates = [i for i in range(self.n) if i not in self.granted_motes and i not in self.awaiting]
        if not candidates:
            return None, ()
        ages = now - np.maximum(self.stamps, self.last_grant)
        if self.method == b.WHITTLE:
            scores = b.whittle_linear(ages, (1 - self.online_loss) ** 2, WINDOW / self.budget.tx)
            return max(candidates, key=scores.__getitem__), ()
        if self.method == b.CORRELATED:
            scores = self.models.correlation @ (ages.astype(float) ** 2)
            return max(candidates, key=scores.__getitem__), ()
        targets = [i for i, r in self.pending.items() if now - r.stamp <= DEADLINE]
        if not targets:
            targets = np.argsort(ages)[-8:]
        gain = self.kalman.reduction(now, targets)
        scores = gain / max(1., float(gain.max())) + .12 * ages / max(MINUTE, int(ages.max()))
        return max(candidates, key=scores.__getitem__), ()

    def schedule_witness(self, report=None):
        now = self.now
        for mote in tuple(self.suspects):
            if now - self.witness_states[mote].suspect_opened_ms > PEEL_MS:
                self.suspects.remove(mote)
                self.confirmation_grants.pop(mote, None)
        if report and (report.grant or (report.trigger and report.mote in self.suspects)):
            return None, ()
        minimum_tier = 2 if report and report.trigger else 1
        candidates = []
        for mote in self.suspects:
            state = self.witness_states[mote]
            peak = state.suspect_peak_tier
            if (state.latched or peak < minimum_tier or mote in self.granted_motes or mote in self.awaiting
                    or self.confirmation_grants.get(mote, 0) >= (3 if peak == 2 else 1)
                    or now - state.last_bet_ms < self.bet_spacing_ms
                    or now - self.last_grant[mote] < self.grant_cooldown_ms):
                continue
            success = Q16 - (3 * self.online_loss_q16 + self.mote_loss_q16[mote]) // 4
            score = (10 * peak * Q16 + state.capital_q16) * success // Q16
            candidates.append((score, -mote))
        if not candidates:
            return None, ()
        mote = -max(candidates)[1]
        return mote, (mote,)

    def witness_normal(self, mote, stamp):
        """Freeze a peer baseline using its received history at the sample clock."""
        slot = stamp // WINDOW
        history = self.slot_history[mote]
        values = [history[i] for i in range(max(0, slot - 12), slot - 3) if i in history]
        if values:
            return int(median(values))
        warmup = self.witness_states[mote].warmup_mC
        return warmup if warmup is not None else int(self.models.initial[mote])

    def witness(self, report, normal):
        i, stamp, value = report.mote, report.stamp, report.value
        state = self.witness_states[i]
        if (self.method == b.WITNESS and state.suspect_peak_tier
                and self.now - state.suspect_opened_ms > PEEL_MS):
            self.suspects.discard(i)
            self.confirmation_grants.pop(i, None)
        was_suspect = (state.suspect_peak_tier > 0 and not state.latched
                       and self.now - state.suspect_opened_ms <= PEEL_MS)
        result = ew_evaluate(self.witness_states, self.rosters[i], self.thresholds,
                             self.gains, i, stamp, self.now, value,
                             normal, self.residuals, shadow=self.shadow, **self.witness_options)
        if self.method == b.WITNESS:
            if not state.suspect_peak_tier or state.latched:
                self.suspects.discard(i)
                self.confirmation_grants.pop(i, None)
            elif self.now - state.suspect_opened_ms <= PEEL_MS:
                self.suspects.add(i)
                self.kick(self.now)
        if stamp >= WARMUP:
            self.counts["witness_samples"] += 1
            self.counts["witness_available_samples"] += result.sep_votes > 0
            self.counts["quorum_available_samples"] += result.sep_votes >= 3
            self.counts["strict_slope_samples"] += result.panel == SlopePanel.STRICT
            self.counts["outside_slope_samples"] += result.panel == SlopePanel.OUTSIDE
            self.counts["local_only_samples"] += result.panel == SlopePanel.NONE and result.local_bin >= 0
            self.counts["witness_bets"] += result.bet
            self.counts["witness_bets_ge1"] += result.bet and result.tier >= 1
            self.counts["witness_bets_ge2"] += result.bet and result.tier >= 2
            self.counts["physical_excursion_samples"] += result.physical_excursion
            if report.grant and was_suspect:
                self.counts["poll_target_resolutions"] += result.certificate in (
                    Certificate.HEALTHY, Certificate.FAULT)
        return result

    def normal(self, mote, stamp):
        slot = stamp // WINDOW
        key = mote, slot
        if key not in self.normal_cache:
            hist = self.slot_history[mote]
            values = [hist[i] for i in range(max(0, slot - 12), slot - 3) if i in hist]
            self.normal_cache[key] = median(values) if len(values) >= 2 else self.models.initial[mote]
        return self.normal_cache[key]

    def clear_pending(self, mote, stamp):
        report = self.pending.get(mote)
        if report is not None and report.stamp == stamp:
            del self.pending[mote]

    def receive(self, report):
        i, stamp, value = report.mote, report.stamp, report.value
        grant = self.grants.pop(report.grant, None) if report.grant else None
        if grant:
            self.granted_motes.pop(i, None)
            self.counts["polls_returned"] += 1
            self.counts["poll_targets_reserved"] += len(grant[2])
        old = self.cache[i]
        if old is not None and old[0] >= stamp:
            return
        now = self.now
        self.cache[i] = stamp, now, value
        self.stamps[i] = stamp
        self.slot_history[i][stamp // WINDOW] = value
        if self.jalc or self.pca:
            self.history[i].append((now, stamp, value))
        if self.jalc:
            return
        if self.witness_states is not None:
            normal = self.witness_normal(i, stamp)
            self.record(report, self.witness(report, normal))
            return
        normal = self.normal(i, stamp)
        if self.kalman:
            result = self.kalman.observe(i, value, stamp, now, normal)
        elif self.aci:
            peers = [self.cache[j][2] for j in self.neighbors[i][:6] if self.cache[j] is not None]
            result = self.aci.evaluate(i, value, peers, normal)
        elif self.pca:
            current = np.asarray([r[2] if r and now - r[0] <= ASSESS else np.nan for r in self.cache])
            previous = np.full(self.n, np.nan)
            cut = now - b.SLOT
            for j, seen in enumerate(self.history):
                k = bisect_right(seen, (cut, END, float("inf"))) - 1
                if k >= 0 and cut - seen[k][1] <= ASSESS:
                    previous[j] = seen[k][2]
            result = self.pca.evaluate(i, value, current, previous, normal)
        self.record(report, result)
        previous = self.pending.get(i)
        if (self.kalman and result.certificate == Certificate.FAULT
                or report.trigger and result.certificate == Certificate.UNRESOLVED):
            self.pending[i] = report
            self.push(stamp + DEADLINE, self.clear_pending, i, stamp)
        elif previous and previous.stamp < stamp:
            self.clear_pending(i, previous.stamp)

    def record(self, report, evaluation):
        self.results.update(report.mote, report.stamp, self.now, evaluation.certificate,
                            evaluation.physical_excursion)

    def spatial_knn(self):
        grids = []
        stamps = []
        for hist in self.history:
            values, times = [], []
            for tick in range(b.SLOT, END, b.SLOT):
                k = bisect_right(hist, (tick, END, float("inf"))) - 1
                fresh = k >= 0 and tick - hist[k][1] < ASSESS
                values.append(hist[k][2] / 1000 if fresh else None)
                times.append(hist[k][1] if fresh else None)
            grids.append(values)
            stamps.append(times)
        for i in range(self.n):
            result = run_spatial_detector(grids[i], [grids[j] for j in self.neighbors[i][:4]],
                                          0., [0.] * 4, "SpatialKNN", b.V1_SPATIAL)
            fault, event = set(result["drift_onsets"]), set(result["env_onsets"])
            for k, stamp in enumerate(stamps[i]):
                if stamp is not None:
                    self.results.update(i, stamp, (k + 1) * b.SLOT,
                                        Certificate.FAULT if k in fault else Certificate.HEALTHY,
                                        k in event)
