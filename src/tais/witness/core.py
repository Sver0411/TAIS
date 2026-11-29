"""Witness certificates on integer mC, cm, ms, and us.

Spatial and temporal rates are Q16 mC/cm and mC/ms. A trusted anchor
constrains the target field value through its own error and the rounded-up
spatiotemporal radius. The certificate assumes d = 0 or |d| >= delta_mC.
"""
from dataclasses import dataclass
from enum import IntEnum
from fractions import Fraction
from math import isqrt

Q16 = 1 << 16
UINT32_MAX = (1 << 32) - 1
MAX_QUORUM_ANCHORS = 7
Interval = tuple[int, int]


def _ceil_div(numerator: int, denominator: int) -> int:
    return -(-numerator // denominator)


def distance_cm(first: tuple[int, int], second: tuple[int, int]) -> int:
    squared = (first[0] - second[0]) ** 2 + (first[1] - second[1]) ** 2
    root = isqrt(squared)
    return root + (root * root != squared)


@dataclass(frozen=True)
class Envelope:
    lambda_q16_mC_per_cm: int
    nu_q16_mC_per_ms: int

    def radius_mC(self, distance_cm: int, lag_ms: int) -> int:
        return _ceil_div(
            self.lambda_q16_mC_per_cm * distance_cm + self.nu_q16_mC_per_ms * lag_ms,
            Q16,
        )


def is_eligible(
    envelope: Envelope, distance_cm: int, lag_ms: int,
    target_error_mC: int, anchor_error_mC: int, delta_mC: int,
) -> bool:
    radius_mC = target_error_mC + anchor_error_mC + envelope.radius_mC(distance_cm, lag_ms)
    return 2 * radius_mC < delta_mC


class Certificate(IntEnum):
    UNRESOLVED = 0
    HEALTHY = 1
    FAULT = 2
    OUTSIDE_MODEL = 3


@dataclass(frozen=True)
class Anchor:
    value_mC: int
    error_mC: int
    distance_cm: int
    sample_ms: int
    received_ms: int
    spatial_bound_mC: int | None = None


@dataclass(frozen=True)
class Evaluation:
    certificate: Certificate
    field_mC: Interval | None = None
    fault_mC: Interval | None = None
    physical_excursion: bool = False


def _anchor_bounds(anchor: Anchor, sample_ms: int, decision_ms: int,
                   envelope: Envelope) -> Interval | None:
    lag_ms = abs(sample_ms - anchor.sample_ms)
    if not anchor.sample_ms <= anchor.received_ms <= decision_ms or lag_ms > UINT32_MAX:
        return None
    spatial = anchor.spatial_bound_mC
    radius = (envelope.radius_mC(anchor.distance_cm, lag_ms) if spatial is None else
              spatial + _ceil_div(envelope.nu_q16_mC_per_ms * lag_ms, Q16))
    radius += anchor.error_mC
    return anchor.value_mC - radius, anchor.value_mC + radius


def _evaluate_bounds(value: int, error: int, delta: int, field: Interval,
                     normal: Interval | None, require_margin: bool = False) -> Evaluation:
    lower, upper = field
    fault_low, fault_high = value - upper - error, value - lower + error
    healthy = fault_low <= 0 <= fault_high
    fault = fault_low <= -delta or fault_high >= delta
    if healthy and fault:
        certificate = Certificate.UNRESOLVED
    elif healthy:
        certificate = Certificate.HEALTHY
    elif fault:
        certificate = (Certificate.UNRESOLVED if require_margin and
                       fault_low < delta and fault_high > -delta else Certificate.FAULT)
    else:
        certificate = Certificate.OUTSIDE_MODEL
    excursion = normal is not None and (upper < normal[0] or lower > normal[1])
    return Evaluation(certificate, field, (fault_low, fault_high), excursion)


def interval_eval(
    value_mC: int, error_mC: int, delta_mC: int, sample_ms: int, decision_ms: int,
    anchors: list[Anchor], envelope: Envelope, normal_mC: Interval | None = None,
) -> Evaluation:
    """Project anchors received by decision_ms onto F, then project y-F+/-error onto I.

    An empty F or a nonempty I incompatible with both promised hypotheses is
    outside the model. An excursion requires all feasible field values to
    lie outside the declared closed normal interval.
    """
    if sample_ms > decision_ms:
        return Evaluation(Certificate.UNRESOLVED)
    lower = upper = None
    for anchor in anchors:
        bounds = _anchor_bounds(anchor, sample_ms, decision_ms, envelope)
        if bounds is None:
            continue
        low, high = bounds
        lower = low if lower is None else max(lower, low)
        upper = high if upper is None else min(upper, high)
    if lower is None:
        return Evaluation(Certificate.UNRESOLVED)
    if lower > upper:
        return Evaluation(Certificate.OUTSIDE_MODEL)
    return _evaluate_bounds(value_mC, error_mC, delta_mC, (lower, upper), normal_mC)


def quorum_eval(
    value_mC: int, error_mC: int, delta_mC: int, sample_ms: int, decision_ms: int,
    anchors: list[Anchor], envelope: Envelope, normal_mC: Interval | None = None,
    *, f: int = 1,
) -> Evaluation:
    """Sweep closed feasible components and certify against their outer hull.

    Callers select and deduplicate at most seven anchors by peer identity.
    Invalid timestamps do not count. With two peers and f=1, report their
    intersection when present and require both peers to rule out a fault
    before issuing HEALTHY. Single witnesses remain provisional.
    """
    if sample_ms > decision_ms or len(anchors) > MAX_QUORUM_ANCHORS or f < 0:
        return Evaluation(Certificate.UNRESOLVED)
    if not f:
        return interval_eval(value_mC, error_mC, delta_mC, sample_ms, decision_ms,
                             anchors, envelope, normal_mC)
    bounds = [bound for a in anchors
              if (bound := _anchor_bounds(a, sample_ms, decision_ms, envelope)) is not None]
    m = len(bounds)
    if m < 2 * f + 1:
        if m != 2 or f != 1:
            return Evaluation(Certificate.UNRESOLVED)
        lower, upper = max(a for a, _ in bounds), min(b for _, b in bounds)
        if lower > upper:
            return Evaluation(Certificate.UNRESOLVED)
        result = _evaluate_bounds(value_mC, error_mC, delta_mC, (lower, upper), None)
        safe = all(abs(value_mC - endpoint) + error_mC < delta_mC
                   for interval in bounds for endpoint in interval)
        return Evaluation(Certificate.HEALTHY if safe and result.certificate == Certificate.HEALTHY
                          else Certificate.UNRESOLVED, result.field_mC, result.fault_mC)
    quorum = m - f
    endpoints = sorted(endpoint for lo, hi in bounds for endpoint in ((lo, -1), (hi, 1)))
    lower = upper = None
    depth = 0
    for value, edge in endpoints:
        if edge == -1 and depth == quorum - 1 and lower is None:
            lower = value
        elif edge == 1 and depth == quorum:
            upper = value
        depth -= edge
    if lower is None:
        return Evaluation(Certificate.OUTSIDE_MODEL)
    return _evaluate_bounds(value_mC, error_mC, delta_mC, (lower, upper), normal_mC,
                            require_margin=True)


@dataclass(frozen=True)
class Target:
    id: int
    mote: int
    location_cm: tuple[int, int]
    sample_ms: int
    deadline_ms: int
    error_mC: int
    delta_mC: int
    copies: int = 1


@dataclass(frozen=True)
class Poll:
    id: int
    mote: int
    location_cm: tuple[int, int]
    error_mC: int
    dispatch_by_ms: int
    first_sample_ms: int
    last_sample_ms: int
    return_by_ms: int
    airtime_us: int

    def covers(self, target: Target, now_ms: int, envelope: Envelope) -> bool:
        return (
            self.airtime_us > 0 and self.mote != target.mote
            and target.sample_ms <= now_ms <= self.dispatch_by_ms
            and now_ms <= self.first_sample_ms <= self.last_sample_ms <= self.return_by_ms
            and self.return_by_ms < target.deadline_ms
            and self.last_sample_ms - target.sample_ms <= UINT32_MAX
            and is_eligible(
                envelope, distance_cm(self.location_cm, target.location_cm),
                max(abs(target.sample_ms - self.first_sample_ms),
                    abs(target.sample_ms - self.last_sample_ms)),
                target.error_mC, self.error_mC, target.delta_mC,
            )
        )


@dataclass(frozen=True)
class Grant:
    poll: Poll
    targets: frozenset[int]


class WitnessScheduler:
    """State for one cohort with stable, unique target and transaction IDs."""

    def __init__(self, envelope: Envelope):
        self.envelope = envelope
        self.issued: set[int] = set()
        self.pending: dict[int, Grant] = {}
        self.received: dict[int, int] = {}
        self.witnesses: dict[int, set[int]] = {}

    def expire(self, now_ms: int) -> None:
        for poll_id, grant in tuple(self.pending.items()):
            if grant.poll.return_by_ms < now_ms:
                del self.pending[poll_id]

    def receive(self, poll_id: int, sample_ms: int, received_ms: int) -> bool:
        self.expire(received_ms)
        grant = self.pending.get(poll_id)
        if grant is None:
            return False
        poll = grant.poll
        if not poll.first_sample_ms <= sample_ms <= min(poll.last_sample_ms, received_ms):
            return False
        del self.pending[poll_id]
        for target_id in grant.targets:
            peers = self.witnesses.setdefault(target_id, set())
            peers.add(poll.mote)
            self.received[target_id] = len(peers)
        return True

    def grant_next(
        self, now_ms: int, targets: list[Target], offers: list[Poll],
        available_airtime_us: int,
    ) -> Grant | None:
        self.expire(now_ms)
        reserved = {target_id: peers.copy() for target_id, peers in self.witnesses.items()}
        busy = set()
        for grant in self.pending.values():
            busy.add(grant.poll.mote)
            for target_id in grant.targets:
                reserved.setdefault(target_id, set()).add(grant.poll.mote)
        needed = {target.id for target in targets if len(reserved.get(target.id, ())) < target.copies}
        best = None
        best_gain = 0
        for poll in offers:
            if poll.id in self.issued or poll.mote in busy or poll.airtime_us > available_airtime_us:
                continue
            covered = frozenset(t.id for t in targets if poll.mote not in reserved.get(t.id, ())
                                and poll.covers(t, now_ms, self.envelope))
            gain = len(covered & needed)
            if not gain:
                continue
            if best is not None:
                rank = (gain * best.poll.airtime_us, -poll.airtime_us, -poll.return_by_ms, -poll.id)
                incumbent = (best_gain * poll.airtime_us, -best.poll.airtime_us,
                             -best.poll.return_by_ms, -best.poll.id)
                if rank <= incumbent:
                    continue
            best = Grant(poll, covered)
            best_gain = gain
        if best is not None:
            self.issued.add(best.poll.id)
            self.pending[best.poll.id] = best
        return best


@dataclass(frozen=True)
class Cover:
    id: int
    targets: frozenset[int]
    airtime_us: int


@dataclass(frozen=True)
class Optimum:
    airtime_us: int
    transaction_ids: tuple[int, ...]


def minimum_multicover(required: dict[int, int], transactions: list[Cover]) -> Optimum | None:
    """Minimum charged airtime over distinct, feasible transactions in a small cohort."""
    if len({tx.id for tx in transactions}) != len(transactions):
        raise ValueError("transaction IDs must be unique")
    if any(tx.airtime_us <= 0 for tx in transactions):
        raise ValueError("charged airtime must be positive")
    targets = tuple(t for t, count in required.items() if count > 0)
    options = sorted(transactions, key=lambda tx: (tx.airtime_us, tx.id))
    hits = [tuple(i for i, t in enumerate(targets) if t in tx.targets) for tx in options]
    suffix = [(0,) * len(targets)]
    for indices in reversed(hits):
        suffix.append(tuple(n + (i in indices) for i, n in enumerate(suffix[-1])))
    suffix.reverse()
    best = None

    def search(index: int, left: tuple[int, ...], cost: int, ids: tuple[int, ...]) -> None:
        nonlocal best
        if not any(left):
            candidate = Optimum(cost, tuple(sorted(ids)))
            if best is None or (candidate.airtime_us, candidate.transaction_ids) < (
                best.airtime_us, best.transaction_ids,
            ):
                best = candidate
            return
        if any(n > available for n, available in zip(left, suffix[index])):
            return
        tx = options[index]
        if best is not None and cost + tx.airtime_us > best.airtime_us:
            return
        if any(left[i] for i in hits[index]):
            after = tuple(max(0, n - (i in hits[index])) for i, n in enumerate(left))
            search(index + 1, after, cost + tx.airtime_us, (*ids, tx.id))
        search(index + 1, left, cost, ids)

    search(0, tuple(required[t] for t in targets), 0, ())
    return best


def audit_allowance(n: int, alpha_bits: int) -> int:
    """Upward integer Hoeffding allowance for alpha_n = 2^-alpha_bits / (n(n+1))."""
    if n == 0:
        return 0
    log2_upper = alpha_bits + (n * (n + 1) - 1).bit_length()
    # ln(2)/2 < 355/1024. Integer square roots keep both languages conservative.
    square = _ceil_div(n * log2_upper * 355, 1024)
    root = isqrt(square)
    return root + (root * root != square)


def audit_risk_upper_q16(n: int, pessimistic_errors: int, audit_bits: int, alpha_bits: int) -> int:
    """Upper bound on cumulative true error among n issued certificates.

    Commit each certificate and its true outcome before drawing an independent
    Bernoulli(2^-audit_bits) audit. Count each selected audit as an error until
    it returns correct. This dominates the uncensored selected-error count at
    every prefix and return time, even under outcome-dependent censoring.
    Hoeffding's inequality and the summable alpha_n give simultaneous coverage.
    """
    if n == 0:
        return Q16
    upper = (pessimistic_errors + audit_allowance(n, alpha_bits)) << audit_bits
    return min(Q16, _ceil_div(upper * Q16, n))


class AuditLedger:
    """Track identities of selected audits and accept each result once."""

    def __init__(self, audit_bits: int, alpha_bits: int):
        self.audit_bits = audit_bits
        self.alpha_bits = alpha_bits
        self.certificates = 0
        self.pessimistic_errors = 0
        self.pending: set[int] = set()

    def issue(self, selected: bool) -> int:
        self.certificates += 1
        if selected:
            self.pending.add(self.certificates)
            self.pessimistic_errors += 1
        return self.certificates

    def receive(self, audit_id: int, wrong: bool) -> bool:
        if audit_id not in self.pending:
            return False
        self.pending.remove(audit_id)
        self.pessimistic_errors -= not wrong
        return True

    def upper_q16(self) -> int:
        return audit_risk_upper_q16(
            self.certificates, self.pessimistic_errors, self.audit_bits, self.alpha_bits,
        )


DELTA_MC = 2500
RISK_DENOM_H = MAX_FUNDED_BETS = 24
FUND_Q16 = Q16 // MAX_FUNDED_BETS
ALARM_Q16 = RISK_DENOM_H * Q16
BET_SPACING_MS = 45_000
RING_CAP = WARMUP_BUCKETS = 8
RING_BUCKET_MS = 240_000
WARMUP_MS = 3_600_000
SLOPE_CLIP_Q16 = 150
SEP_SLOPE_LIMITS = (3_300_000, 5_100_000)
OUTSIDE_SLOPE_LIMITS = (3_600_000, 5_700_000)
OUTSIDE_PANEL_CAP = 11
PEEL_MS = 900_000
EW_STAMP_MAX = (1 << 24) - 1
EW_VALUE_BIAS = 1 << 19
BINS = ("temp_le15", "temp_15_30", "temp_gt30", "loc_warmup", "loc_pair")
THRESHOLD_BOUNDS_MC = (
    (1650, 2100, 2200, 2600),
    (1750, 2150, 2250, 2650),
    (2100, 2350, 2600, 2950),
    (1900, 2200, 2400, 2750),
    (2150, 2450, 2650, 2950),
)
FLOOR_THRESHOLDS = tuple((weak, strong) for weak, _, strong, _ in THRESHOLD_BOUNDS_MC)


class SlopePanel(IntEnum):
    NONE = 0
    STRICT = 1
    OUTSIDE = 2


@dataclass(frozen=True, slots=True)
class EWRoster:
    sep: tuple[int, ...]
    near: tuple[int, ...]
    mu: tuple[int | None, ...]


def build_rosters(distances, observed, pair_offsets):
    """Greedy distance/ID order, testing each candidate against every map footprint."""
    n = len(distances)
    ordered = [sorted((j for j in range(n) if j != i), key=lambda j: (row[j], j))
               for i, row in enumerate(distances)]
    footprints = [frozenset((i, *row[:4])) for i, row in enumerate(ordered)]
    conflicts = [{j for footprint in footprints if i in footprint for j in footprint}
                 for i in range(n)]
    result = []
    for i, row in enumerate(ordered):
        peers = tuple(j for j in row if j in observed)
        sep, blocked = [], set()
        for j in peers:
            if j not in blocked:
                sep.append(j)
                blocked.update(conflicts[j])
                for k in footprints[j]:
                    blocked.update(conflicts[k])
                if len(sep) == 7:
                    break
        near = peers[:9]
        result.append(EWRoster(tuple(sep), near, tuple(pair_offsets[i][j] for j in near)))
    return tuple(result)


class EWGateway:
    """Accepted history and evidence for one mote, on the session clock."""

    __slots__ = ("ring", "warmup", "warmup_mC", "last_stamp", "capital_q16",
                 "last_bet_ms", "funded_bets", "suspect_opened_ms", "suspect_peak_tier",
                 "latched")

    def __init__(self, *, bet_spacing_ms=BET_SPACING_MS):
        self.ring = []
        self.warmup = [None] * WARMUP_BUCKETS
        self.warmup_mC = None
        self.last_stamp = -1
        self.capital_q16 = 0
        self.last_bet_ms = -bet_spacing_ms
        self.funded_bets = 0
        self.suspect_opened_ms = 0
        self.suspect_peak_tier = 0
        self.latched = False

    def excluded(self, now):
        return self.latched or (self.suspect_peak_tier >= 2
                                and now - self.suspect_opened_ms <= PEEL_MS)

    def push(self, stamp, value, normal):
        sample = stamp, value, normal
        ring = self.ring
        if ring and (stamp // RING_BUCKET_MS == ring[-1][0] // RING_BUCKET_MS
                     or (len(ring) > 1 and stamp - ring[-2][0] < RING_BUCKET_MS)):
            ring[-1] = sample
        else:
            if len(ring) == RING_CAP:
                del ring[0]
            ring.append(sample)

    def bet(self, stamp, gain):
        funding = FUND_Q16 if self.funded_bets < MAX_FUNDED_BETS else 0
        self.funded_bets += bool(funding)
        self.capital_q16 = min(ALARM_Q16, (self.capital_q16 + funding) * gain // Q16)
        self.last_bet_ms = stamp
        self.latched = self.capital_q16 >= ALARM_Q16


@dataclass(frozen=True, slots=True)
class EWResult:
    certificate: Certificate = Certificate.UNRESOLVED
    physical_excursion: bool = False
    tier: int = -1
    sep_votes: int = 0
    bet: bool = False
    anchor_ms: int = -1
    slope_q16: int = 0
    local_bin: int = -1
    panel: SlopePanel = SlopePanel.NONE


def freeze_thresholds(pools):
    """Nearest-rank empirical thresholds clipped to the materiality envelope."""
    thresholds = []
    quantiles = []
    for bounds, pool in zip(THRESHOLD_BOUNDS_MC, pools, strict=True):
        ordered = sorted(pool)
        n = len(ordered)
        q975 = ordered[_ceil_div(975 * n, 1000) - 1] if n else None
        q99 = ordered[_ceil_div(99 * n, 100) - 1] if n else None
        weak_floor, weak_cap, strong_floor, strong_cap = bounds
        weak = min(max(weak_floor, q975 or 0), weak_cap)
        strong = min(max(weak + 350, strong_floor, q99 or 0), strong_cap)
        thresholds.append((weak, strong))
        quantiles.append({"n": n, "q975": q975, "q99": q99})
    return tuple(thresholds), quantiles


def gain_proposal(n, k1, k2):
    """Allocate Q16 by the 1/4, 1/5, and 11/20 tier weights, rounding down."""
    if n <= 0 or not 0 <= k2 <= k1 <= n:
        raise ValueError("Expected nonempty nested null bet counts")
    u1, u2 = Fraction(k1 + 1, n + 1), Fraction(k2 + 1, n + 1)
    g0 = Q16 // 4
    g1 = min(10 * Q16, g0 + (Q16 // 5) * (n + 1) // (k1 + 1))
    g2 = min(36 * Q16, g1 + (11 * Q16 // 20) * (n + 1) // (k2 + 1))
    ville = g0 + (g1 - g0) * u1 + (g2 - g1) * u2
    return (g0, g1, g2), (u1, u2), ville


def funded_strong_capitals(gain):
    first = FUND_Q16 * gain // Q16
    return first, (first + FUND_Q16) * gain // Q16


def freeze_gains(n, k1, k2):
    gains, tails, ville = gain_proposal(n, k1, k2)
    first, second = funded_strong_capitals(gains[2])
    if not (ville <= Q16 and first < ALARM_Q16 <= second):
        raise ValueError("Null tails cannot support the funded two-hit confirmation gain")
    return gains, tails, ville


def _upper_median(values):
    return sorted(values)[len(values) // 2]


def _trunc_q16(number):
    return number // Q16 if number >= 0 else -(-number // Q16)


def _tier(residual, thresholds):
    return int(residual > thresholds[0]) + int(residual > thresholds[1])


def _latest(state, stamp, max_age):
    for sample in reversed(state.ring):
        if sample[0] <= stamp:
            return sample if stamp - sample[0] <= max_age else None
    return None


def _sep_history(states, peers, stamp, now, limits, *, peel=True):
    max_age, max_span = limits
    history = []
    for j in peers:
        peer = states[j]
        if (peel and peer.excluded(now)) or len(peer.ring) < 2:
            continue
        latest = _latest(peer, stamp, max_age)
        if latest is None:
            continue
        tb, yb, _ = latest
        earlier = [(ta, max(-SLOPE_CLIP_Q16, min(SLOPE_CLIP_Q16, Q16 * (yb - ya) // (tb - ta))))
                   for ta, ya, _ in peer.ring if 180_000 <= tb - ta <= max_span]
        if earlier:
            history.append((j, latest, earlier))
    return history


def _sep_panel(history, stamp, at):
    votes = []
    for j, latest, earlier in history:
        ta, slope = min(earlier, key=lambda item: (abs(item[0] - at), item[0]))
        votes.append((stamp - latest[0], abs(ta - at), j, slope, latest))
    votes.sort()
    count = min(len(votes), OUTSIDE_PANEL_CAP)
    return votes[:count - (count % 2 == 0)] if count else []


def _anchors(ring, stamp):
    middle, old, young = [], None, None
    for at, ay, _ in ring:
        lag = stamp - at
        if RING_BUCKET_MS <= lag <= 1_800_000:
            middle.append((at, ay))
        elif 1_800_000 < lag <= 5_700_000:
            old = at, ay
        elif 120_000 <= lag < RING_BUCKET_MS and young is None:
            young = at, ay
    return middle or ([old] if old else [young] if young else [])


def ew_evaluate(states, roster, thresholds, gains, target, stamp, now, value, normal,
                residuals=None, *, shadow=False, peel=True, warmup_anchoring=True,
                outside_fallback=True, bet_spacing_ms=BET_SPACING_MS):
    """Process a session-clock sample with the same serialized domain as C11.

    Calibration can observe residuals with a shadow ring that accepts every report.
    """
    state = states[target]
    if (not state.last_stamp < stamp <= min(now, EW_STAMP_MAX)
            or not -EW_VALUE_BIAS <= value < EW_VALUE_BIAS
            or not -EW_VALUE_BIAS <= normal < EW_VALUE_BIAS):
        return EWResult()
    state.last_stamp = stamp
    if stamp < WARMUP_MS:
        state.warmup[stamp // (WARMUP_MS // WARMUP_BUCKETS)] = value
        state.warmup_mC = _upper_median([x for x in state.warmup if x is not None])
        state.push(stamp, value, normal)
        return EWResult()

    history = _sep_history(states, roster.sep, stamp, now, SEP_SLOPE_LIMITS, peel=peel)
    panel_source = SlopePanel.STRICT if len(history) >= 3 else SlopePanel.NONE
    if not panel_source and outside_fallback:
        footprint = {target, *roster.near[:4]}
        history = _sep_history(states, (j for j in range(len(states)) if j not in footprint),
                               stamp, now, OUTSIDE_SLOPE_LIMITS, peel=peel)
        panel_source = SlopePanel.OUTSIDE if len(history) >= 3 else SlopePanel.NONE
    anchors = _anchors(state.ring, stamp) if panel_source else ()
    if shadow:
        state.push(stamp, value, normal)

    winner, best_tier, winner_at = None, -1, -1
    best_slope, physical = 0, False
    for at, ay in anchors:
        panel = _sep_panel(history, stamp, at)
        slope = _upper_median([vote[3] for vote in panel])
        lag = stamp - at
        bucket = 0 if lag <= 900_000 else 1 if lag <= 1_800_000 else 2
        residual = abs(value - ay - _trunc_q16(slope * lag))
        if residuals is not None:
            residuals[bucket].append(residual)
        tier = _tier(residual, thresholds[bucket])
        rank = tier, residual * Q16 // thresholds[bucket][1], -at
        if winner is None or rank > winner:
            winner, best_tier, winner_at = rank, tier, at
            best_panel, best_slope = panel, slope
    if panel_source:
        if winner is None:
            best_panel = _sep_panel(history, stamp, stamp - 900_000)
            best_slope = _upper_median([vote[3] for vote in best_panel])
        excursions = [yb + _trunc_q16(best_slope * (stamp - tb)) - baseline
                      for _, _, _, _, (tb, yb, baseline) in best_panel]
        physical = abs(_upper_median(excursions)) >= DELTA_MC // 2
    warmup, pair = [], []
    for j, offset in zip(roster.near, roster.mu):
        peer = states[j]
        if (peel and peer.excluded(now)) or (sample := _latest(peer, stamp, 3_300_000)) is None:
            continue
        tb, yb, _ = sample
        projected = yb + _trunc_q16(best_slope * (stamp - tb))
        if warmup_anchoring and state.warmup_mC is not None and peer.warmup_mC is not None:
            warmup.append(state.warmup_mC + projected - peer.warmup_mC)
            if len(warmup) == 5:
                break
        elif offset is not None and len(pair) < 5:
            pair.append(projected + offset)
    local_bin = -1
    for bucket, predictions in ((3, warmup), (4, pair)):
        if len(predictions) >= 3:
            local_bin = bucket
            if len(predictions) % 2 == 0:
                predictions.pop()
            residual = abs(value - _upper_median(predictions))
            if residuals is not None:
                residuals[bucket].append(residual)
            best_tier = max(best_tier, _tier(residual, thresholds[bucket]))
            break

    if shadow:
        return EWResult(Certificate.UNRESOLVED, physical, best_tier, len(history),
                        False, winner_at, best_slope, local_bin, panel_source)

    bet = not state.latched and best_tier >= 0 and stamp - state.last_bet_ms >= bet_spacing_ms
    if bet:
        state.bet(stamp, gains[best_tier])
    certificate = Certificate.UNRESOLVED
    if state.latched:
        certificate = Certificate.FAULT
    elif best_tier == 0:
        state.suspect_peak_tier = 0
        state.push(stamp, value, normal)
        certificate = Certificate.HEALTHY
    elif best_tier > 0:
        if not state.suspect_peak_tier or now - state.suspect_opened_ms > PEEL_MS:
            state.suspect_opened_ms = now
            state.suspect_peak_tier = 0
        state.suspect_peak_tier = max(state.suspect_peak_tier, best_tier)
    return EWResult(certificate, physical, best_tier, len(history), bet, winner_at,
                    best_slope, local_bin, panel_source)
