from fractions import Fraction
from pathlib import Path
import sys

import pytest

from tais.witness import core as ew
from tais.witness.core import (
    Q16, Anchor, AuditLedger, Certificate, Cover, Envelope, Poll, Target, WitnessScheduler,
    audit_risk_upper_q16, distance_cm, interval_eval, is_eligible, minimum_multicover,
)
from tais.witness.node import Config, Frame, Node

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from run_v2_theorem_gates import (
    FIXTURE_GAINS, gate_t1, gate_t2, gate_t3, gate_t4, phase3_fixture, phase3_t1, phase3_t2,
)


@pytest.mark.parametrize("gate", [gate_t1, gate_t2, gate_t3])
def test_theorem_gate(gate):
    assert all(row["pass"] for row in gate())


def test_c11_parity_and_budget_gate(tmp_path):
    assert all(row["pass"] for row in gate_t4(tmp_path))


def test_outward_rounding_and_strict_boundary():
    envelope = Envelope(Q16 // 2, Q16 // 2)
    assert distance_cm((1, 1), (2, 2)) == 2
    assert envelope.radius_mC(1, 1) == 1
    assert envelope.radius_mC(1, 2) == 2
    assert not is_eligible(envelope, 1, 2, 2, 3, 14)
    assert is_eligible(envelope, 1, 2, 2, 3, 15)


def test_interval_causality_and_simultaneous_excursion():
    envelope = Envelope(0, Q16)
    early = Anchor(20_000, 100, 0, 99, 100)
    future_but_received_by_decision = Anchor(20_050, 10, 0, 105, 108)
    late = Anchor(-20_000, 0, 0, 100, 109)
    bad_clock = Anchor(-20_000, 0, 0, 107, 105)
    actual = interval_eval(
        22_000, 50, 1500, 100, 108, [early, future_but_received_by_decision, late, bad_clock],
        envelope, (18_000, 20_000),
    )
    assert actual.field_mC == (20_035, 20_065)
    assert actual.fault_mC == (1885, 2015)
    assert actual.certificate == Certificate.FAULT
    assert actual.physical_excursion
    assert interval_eval(0, 0, 1, 109, 108, [early], envelope).certificate == Certificate.UNRESOLVED


def test_classifier_two_hypothesis_gap_and_negative_fault():
    envelope = Envelope(0, 0)
    anchors = [Anchor(20, 1, 0, 1, 1)]
    assert interval_eval(17, 0, 5, 1, 1, anchors, envelope).certificate == Certificate.OUTSIDE_MODEL
    assert interval_eval(15, 0, 5, 1, 1, anchors, envelope).certificate == Certificate.FAULT


def test_scheduler_deadlines_freshness_and_unique_grants():
    scheduler = WitnessScheduler(Envelope(0, Q16))
    targets = [Target(1, 7, (0, 0), 0, 10, 0, 15), Target(2, 8, (2, 5), 3, 12, 0, 15)]
    late = Poll(1, 9, (2, 2), 0, 4, 5, 5, 12, 1)
    too_old = Poll(2, 9, (2, 2), 0, 4, 5, 8, 8, 1)
    shared = Poll(3, 10, (2, 2), 0, 4, 5, 7, 8, 3)
    retry = Poll(4, 10, (2, 2), 0, 9, 9, 9, 9, 5)
    assert not late.covers(targets[0], 4, scheduler.envelope)
    assert not too_old.covers(targets[0], 4, scheduler.envelope)
    assert scheduler.grant_next(4, targets, [shared], 2) is None

    grant = scheduler.grant_next(4, targets, [shared], 3)
    assert grant.targets == frozenset({1, 2})
    assert not scheduler.receive(shared.id, 4, 5)
    assert scheduler.grant_next(4, targets, [shared], 10) is None
    assert not scheduler.receive(shared.id, 7, 9)
    assert scheduler.grant_next(9, targets, [shared, retry], 10).targets == frozenset({2})
    assert scheduler.receive(retry.id, 9, 9)
    assert not scheduler.receive(retry.id, 9, 10)
    assert scheduler.received == {2: 1}


def test_scheduler_reuses_shared_anchor_after_reserved_copy_expires():
    scheduler = WitnessScheduler(Envelope(0, 0))
    first = Target(1, 1, (0, 0), 0, 10, 0, 1)
    second = Target(2, 2, (0, 0), 1, 10, 0, 1)
    earlier = Poll(1, 3, (0, 0), 0, 0, 2, 2, 3, 1)
    later = Poll(2, 4, (0, 0), 0, 1, 4, 4, 5, 1)
    assert scheduler.grant_next(0, [first, second], [earlier], 1).targets == {1}
    assert scheduler.grant_next(1, [first, second], [later], 1).targets == {1, 2}
    assert scheduler.receive(2, 4, 4)
    assert scheduler.received == {1: 1, 2: 1}


def test_exact_multicover_requires_distinct_transactions():
    cover = frozenset({1, 2})
    cases = [Cover(4, cover, 3), Cover(3, cover, 3), Cover(8, frozenset({1}), 1)]
    assert minimum_multicover({1: 2, 2: 1}, cases).transaction_ids == (3, 8)
    assert minimum_multicover({1: 2, 2: 3}, cases) is None
    with pytest.raises(ValueError, match="unique"):
        minimum_multicover({1: 2}, [cases[0], cases[0]])


def test_scheduler_does_not_count_two_reads_from_one_peer_as_two_witnesses():
    scheduler = WitnessScheduler(Envelope(0, 0))
    target = Target(1, 1, (0, 0), 0, 10, 0, 3, copies=2)
    first = Poll(1, 2, (0, 0), 0, 0, 2, 2, 3, 1)
    retry = Poll(2, 2, (0, 0), 0, 3, 4, 4, 5, 1)
    second = Poll(3, 3, (0, 0), 0, 3, 4, 4, 5, 2)
    assert scheduler.grant_next(0, [target], [first], 1).poll == first
    assert scheduler.receive(first.id, 2, 2)
    assert scheduler.grant_next(3, [target], [retry, second], 2).poll == second
    assert scheduler.receive(second.id, 4, 4)
    assert scheduler.received == {1: 2}


def test_audit_ledger_charges_unreturned_and_rejects_replays():
    ledger = AuditLedger(2, 7)
    first, second, third = ledger.issue(True), ledger.issue(False), ledger.issue(True)
    assert ledger.pessimistic_errors == 2
    assert not ledger.receive(second, False)
    assert ledger.receive(third, True)
    assert ledger.receive(first, False)
    assert not ledger.receive(first, True)
    assert ledger.pessimistic_errors == 1
    assert audit_risk_upper_q16(0, 0, 2, 7) == Q16
    assert audit_risk_upper_q16(4096, 0, 2, 7) < audit_risk_upper_q16(4096, 64, 2, 7)


@pytest.mark.parametrize("burst,wire", [
    ((0, 10, 10), (1, 1)),
    ((1, 2, 10), (3, 1)),
    ((1, 10, 2), (1, 3)),
])
def test_node_admission_is_atomic_for_each_resource(burst, wire):
    node = Node(Config(burst, (0, 0, 0), 0, 0, 30), 0)
    assert node.sample(0, 10)
    credit = node.credit.copy()
    assert node.admit(0, Frame.CANDIDATE, *wire) is None
    assert node.credit == credit
    assert len(node.queue) == 1
    assert node.last_tx_id == 0


def test_node_grant_latch_expiry_and_ack_across_wrap():
    node = Node(Config((4, 16, 50), (0, 0, 0), 2, 5, 50), 0xFFFF_FFFC)
    assert node.sample(0xFFFF_FFFC, 22_000)
    assert node.grant(0xFFFF_FFFD, 1, 3)
    assert not node.sample(0xFFFF_FFFD, 22_010)
    assert node.sample(0xFFFF_FFFE, 22_015)
    assert node.sample(0, 22_020)
    assert node.ready(0) == Frame.WITNESS
    tx = node.admit(0, Frame.WITNESS, 4, 10)
    assert (tx.grant_id, tx.sample.time_ms, tx.sample.value_mC) == (1, 0xFFFF_FFFE, 22_015)
    assert not node.grant(1, 2, 5)
    assert not node.ack(3, tx.id)
    assert not node.ack(3, tx.id)
    assert not node.grant(3, 2, 3)
    assert node.grant(3, 2, 5)
    assert node.sample(5, 22_030)
    assert node.ready(5) == Frame.CANDIDATE



def test_phase3_prefix_quantiles_and_exact_gain_gate():
    thresholds, info = ew.freeze_thresholds(
        [list(range(2000, 2200)), [], [5450], [2100], [2200]],
    )
    assert info[0] == {"n": 200, "q975": 2194, "q99": 2197}
    assert thresholds == ((2100, 2450), (1750, 2250), (2350, 2950), (2100, 2450), (2200, 2650))
    assert ew.freeze_thresholds([[5450]] * 5)[0] == (
        (2100, 2600), (2150, 2650), (2350, 2950), (2200, 2750), (2450, 2950),
    )
    assert ew.freeze_thresholds([[]] * 5)[0] == ew.FLOOR_THRESHOLDS
    assert FIXTURE_GAINS == (Q16 // 4, 10 * Q16, 36 * Q16)
    gains, tails, ville = ew.freeze_gains(999, 49, 24)
    assert gains == (16_384, 278_524, 1_720_284)
    assert tails == (Fraction(1, 20), Fraction(1, 40))
    assert ville == 65_535
    assert phase3_t2(999, 49, 24)[0]["pass"]


def test_phase3_gain_proposal_rejects_incompatible_two_hit_requirement():
    _, (_, u2), ville = ew.gain_proposal(100_000, 5500, 5000)
    assert ville <= Q16
    assert ew.funded_strong_capitals(Q16 // u2)[1] < ew.ALARM_Q16
    with pytest.raises(ValueError, match="two-hit"):
        ew.freeze_gains(100_000, 5500, 5000)


def test_phase3_strict_rosters_and_ordering():
    _, distances, raw, _, rosters, _ = phase3_fixture()
    assert all(row["pass"] for row in phase3_t1(
        distances, rosters, set(range(len(raw))), ew.FLOOR_THRESHOLDS,
    ))


def test_phase3_sparse_local_bootstraps_and_protects_ring_after_warmup():
    states = [ew.EWGateway() for _ in range(4)]
    roster = ew.EWRoster((1, 2, 3), (1, 2, 3), (0, 0, 0))
    target, thresholds, gains = states[0], ew.FLOOR_THRESHOLDS, FIXTURE_GAINS
    now = ew.WARMUP_MS
    for state in states[:3]:
        state.push(now - 300_000, 20000, 18000)
    previous = target.ring.copy()
    result = ew.ew_evaluate(states, roster, thresholds, gains, 0, now, now, 20000, 5000)
    assert result.certificate == Certificate.UNRESOLVED and not result.bet and target.ring == previous
    states[3].push(now + 1 - 3_300_000, 20000, 18000)
    result = ew.ew_evaluate(states, roster, thresholds, gains, 0, now + 1, now + 1, 20000, 5000)
    assert result.certificate == Certificate.HEALTHY and result.bet and not result.physical_excursion
    assert result.panel == ew.SlopePanel.NONE and result.anchor_ms == -1 and result.slope_q16 == 0
    assert result.local_bin == 4 and target.ring[-1][:2] == (now + 1, 20000)
    states[3].push(now - 300_000, 20000, 18000)
    result = ew.ew_evaluate(states, roster, thresholds, gains, 0, now + 45_000, now + 45_000, 25000, 25000)
    assert result.tier == 2 and not result.bet
    assert target.ring[-1][0] == now + 1
    result = ew.ew_evaluate(states, roster, thresholds, gains, 0, now + 45_001, now + 45_001, 25000, 25000)
    assert result.tier == 2 and result.bet


def test_phase3_outside_panel_ranking_and_even_drop():
    stamp, at = 7_000_000, 3_500_000
    states = [ew.EWGateway() for _ in range(11)]
    roster = ew.EWRoster((1, 2), tuple(range(1, 10)), (0,) * 9)
    states[0].push(at, 20000, 20000)
    for j, (ta, tb, ya) in enumerate((
        (at, stamp, 10000), (at, stamp, 10000), (at, stamp, 10000), (at, stamp, 10000),
        (at, stamp - 1, 17000), (at - 240_000, stamp, 22000),
        (at, stamp, 22000), (at, stamp, 22000), (at, stamp, 10000), (at, stamp, 10000),
    ), 1):
        states[j].push(ta, ya, 20000)
        states[j].push(tb, 20000, 20000)
    states[10].suspect_peak_tier, states[10].suspect_opened_ms = 2, stamp
    history = ew._sep_history(states, range(5, 11), stamp, stamp, ew.OUTSIDE_SLOPE_LIMITS)
    assert [vote[2] for vote in ew._sep_panel(history, stamp, at)] == [7, 8, 9, 6, 5]
    states[9].latched = True
    result = ew.ew_evaluate(states, roster, ew.FLOOR_THRESHOLDS, FIXTURE_GAINS,
                            0, stamp, stamp, 20000, 20000)
    assert result.panel == ew.SlopePanel.OUTSIDE and result.sep_votes == 4
    assert result.slope_q16 == -38 and result.anchor_ms == at
