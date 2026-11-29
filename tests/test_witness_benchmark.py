from collections import Counter
from dataclasses import replace
from fractions import Fraction
import gzip
from itertools import product
import json
from pathlib import Path
import sys

import pytest

from tais.closed_loop.trace_link import HardwareTraceProfile
from tais.real_data.intel_berkeley import IntelBerkeleyDataset
from tais.witness import baselines as b, core as ew, replay as r

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import run_v2_benchmark as benchmark


@pytest.fixture(scope="module")
def inputs():
    n = 9
    xy, dist = r.topology({i: (0.72 * (i % 3), 0.74 * (i // 3)) for i in range(n)})
    raw = [
        r.Raw(tuple(range(977 * i, r.END, 31_000)),
              tuple(21500 + (k // 31_000 % 41) * 17 + i * 9
                    for k in range(977 * i, r.END, 31_000)))
        for i in range(n)
    ]
    # Complete synthetic prefix day, distinct from the later replay clock.
    day_ms = 24 * 60 * r.MINUTE
    prefix = {i: (tuple(t + offset for offset in range(0, day_ms, r.END) for t in x.times),
                  x.values * (day_ms // r.END)) for i, x in enumerate(raw)}
    models = b.fit_models(prefix, dist, day_ms, 0)
    profile = HardwareTraceProfile("test", "controlled", (0, 1, 1, 0, 1, 1, 1), 30.45, 743.0, "")
    point = dict(lambda_q16_mC_per_cm=131072, nu_q16_mC_per_ms=55,
                 epsilon_per_mote_mC=0, delta_mC=2500)
    rosters = ew.build_rosters(dist, prefix.keys(), models.pair_offsets_mC)
    calibration = (rosters, ew.FLOOR_THRESHOLDS, ew.freeze_gains(100_000, 1200, 450)[0])
    return raw, xy, dist, models, profile, point, calibration


def run(inputs, policy, budget, raw=None, truth=None):
    baseline, xy, dist, models, profile, point, calibration = inputs
    if raw is None:
        raw, truth = r.scenario(baseline, xy, dist, models.cohort_centers,
                                "synthetic", 31, "cohort_multi_drift")
    return r.Replay(policy, raw, dist, models, truth, profile, budget, point,
                    ("synthetic", 31), r.raw_triggers(raw), calibration=calibration).run()


@pytest.mark.parametrize("policy", b.POLICIES[:-1])
def test_budget_recomputed_independently_for_every_policy(inputs, policy):
    budget = r.BUDGETS[0]
    metrics, packets = run(inputs, policy, budget)
    sizes = {"uplink": 20, "response": 24, "grant": 16, "ack": 12}
    windows = {}
    emitted = Counter()
    last_end = 0
    for packet in packets:
        assert packet.start_ms >= last_end
        last_end = packet.start_ms + 31
        slot = packet.start_ms // 300_000
        charges = windows.setdefault(slot, Counter())
        raw = {"tx": 1, "bytes": sizes[packet.kind], "aux_us": 30_450, packet.kind: 1}
        assert packet.bytes == raw["bytes"] and packet.aux_us == raw["aux_us"]
        charges.update(raw)
        emitted.update(raw)
    assert packets and emitted["ack"] and metrics["packet_audited"]
    assert all(c["tx"] <= budget.tx and c["bytes"] <= budget.bytes
               and c["aux_us"] <= budget.aux_us for c in windows.values())
    assert all(metrics[k] == emitted[k] for k in ("tx", "bytes", "aux_us", *sizes))
    assert metrics["max_window_tx"] == max(c["tx"] for c in windows.values())
    assert metrics["max_window_bytes"] == max(c["bytes"] for c in windows.values())
    assert metrics["max_window_aux_us"] == max(c["aux_us"] for c in windows.values())
    if policy in (b.WHITTLE, b.CORRELATED, b.KALMAN):
        assert emitted["grant"] and emitted["response"]
    if policy == b.PASSIVE:
        assert not emitted["grant"]
    if policy in b.WITNESS_POLICIES:
        assert (metrics["strict_slope_samples"] + metrics["outside_slope_samples"]
                == metrics["quorum_available_samples"])
        assert metrics["quorum_available_samples"] + metrics["local_only_samples"] <= metrics["witness_samples"]
        assert metrics["physical_excursion_samples"] <= metrics["quorum_available_samples"]


def test_split_and_calibration_guard(tmp_path):
    assert benchmark.PREFIX[-1] < benchmark.HELD[0] <= benchmark.HELD[-1] < benchmark.BLIND[0]
    mixed = IntelBerkeleyDataset({}, {benchmark.PREFIX[0]: {}, benchmark.BLIND[0]: {}})
    with pytest.raises(ValueError, match="outside the prefix"):
        benchmark.fit_prefix(mixed, {})
    archive = tmp_path / "mixed.txt.gz"
    with gzip.open(archive, "wt") as output:
        output.write("2099-01-01 synthetic record\n")
    with pytest.raises(ValueError, match="outside the prefix"):
        benchmark.load_prefix(archive)


def test_diagnostic_gain_artifact_requires_explicit_prefix_access(tmp_path):
    path = tmp_path / "calibration.json"
    config = {"rosters": [], "thresholds_mC": dict(zip(ew.BINS, ew.FLOOR_THRESHOLDS)),
              "gains_q16": list(ew.gain_proposal(100_000, 5500, 5000)[0])}
    path.write_text(json.dumps(config | {
        "prefix_dates": benchmark.PREFIX, "phase": 3, "gain_status": "diagnostic",
        "calibration_rule": benchmark.CALIBRATION_RULE,
        "sha256": {key: benchmark.digest_json(value) for key, value in config.items()},
    }))
    with pytest.raises(ValueError, match="failed qualification"):
        benchmark.read_calibration(path)
    frozen, (_, thresholds, gains) = benchmark.read_calibration(path, allow_diagnostic=True)
    assert frozen["gain_status"] == "diagnostic"
    assert thresholds == ew.FLOOR_THRESHOLDS and gains == tuple(config["gains_q16"])


def test_witness_normal_uses_one_causal_slot_then_the_peers_own_warmup(inputs):
    raw, _, dist, models, profile, point, calibration = inputs
    replay = r.Replay(b.WITNESS, raw, dist, models, r.Truth({}, {}, None, 0, 0),
                      profile, r.BUDGETS[0], point, ("day", 31), (), calibration=calibration)
    mote, slot = 1, 20
    stamp = slot * r.WINDOW + 100
    history = replay.slot_history[mote]
    history.update({slot - 13: 9000, slot - 3: 10000, slot: 11000})
    replay.witness_states[0].warmup_mC = 20_000
    assert replay.witness_normal(mote, stamp) == int(models.initial[mote])
    replay.witness_states[mote].warmup_mC = 22_000
    assert replay.witness_normal(mote, stamp) == 22_000
    history[slot - 12] = 24_000
    assert replay.witness_normal(mote, stamp) == 24_000
    history[slot - 4] = 25_001
    assert replay.witness_normal(mote, stamp) == 24_500


@pytest.mark.parametrize("policy", b.POLICIES)
def test_future_observations_cannot_change_earlier_decisions(inputs, monkeypatch, policy):
    base = inputs[0]
    cutoff = r.WARMUP + 8 * r.MINUTE
    changed = [r.Raw(x.times, tuple(y + (8000 if t >= cutoff else 0)
                                   for t, y in zip(x.times, x.values))) for x in base]
    truth = r.Truth({}, {}, None, 0, 0)
    decisions = []
    update = r.Outcomes.update

    def capture(self, mote, stamp, now, certificate, physical):
        if now < cutoff:
            assert stamp <= now
            decisions.append((mote, stamp, now, certificate, physical))
        update(self, mote, stamp, now, certificate, physical)

    monkeypatch.setattr(r.Outcomes, "update", capture)
    _, packets = run(inputs, policy, r.BUDGETS[1], base, truth)
    old = decisions.copy()
    decisions.clear()
    _, revised = run(inputs, policy, r.BUDGETS[1], changed, truth)
    assert old == decisions
    assert [p for p in packets if p.start_ms < cutoff] == [p for p in revised if p.start_ms < cutoff]


@pytest.mark.parametrize("policy", sorted(b.WITNESS_POLICIES))
def test_determinism_and_ground_truth_isolation(inputs, policy):
    one = run(inputs, policy, r.BUDGETS[1])
    assert one == run(inputs, policy, r.BUDGETS[1])
    base, xy, dist, models, *_ = inputs
    raw, truth = r.scenario(base, xy, dist, models.cohort_centers,
                            "synthetic", 31, "cohort_multi_drift")
    metrics, packets = run(inputs, policy, r.BUDGETS[1], raw, replace(truth, fault={}))
    assert one[1] == packets and one[0]["fault_total"] != metrics["fault_total"]
    for counter in ("witness_bets", "witness_bets_ge2", "issued_fault", "physical_excursion_samples"):
        assert one[0].get(counter, 0) == metrics.get(counter, 0)
    if policy != b.ORACLE:
        with pytest.raises(AssertionError):
            r.audit_packets(packets, r.Budget.frames("zero", 0))


def test_confirmation_grant_priority_cooldown_and_caps(inputs):
    raw, _, dist, models, profile, point, calibration = inputs
    replay = r.Replay(b.WITNESS, raw, dist, models, r.Truth({}, {}, None, 0, 0),
                      profile, r.BUDGETS[1], point, ("day", 31), (), calibration=calibration)
    now = r.WARMUP + 60_000
    replay.now = now
    assert replay.schedule_poll() == (None, ())
    for mote in (1, 0):
        state = replay.witness_states[mote]
        state.last_bet_ms = now - ew.BET_SPACING_MS
        state.suspect_opened_ms = now
        state.suspect_peak_tier = 1
        replay.suspects.add(mote)

    trigger = r.Report(3, now, 21500, True)
    assert replay.schedule_witness(trigger) == (None, ())
    assert replay.schedule_witness() == (0, (0,))  # Q16 tie goes to the lowest ID.
    replay.witness_states[1].suspect_peak_tier = 2
    assert replay.schedule_witness(trigger) == (1, (1,))
    assert replay.schedule_witness(replace(trigger, grant=1)) == (None, ())
    assert replay.schedule_witness(replace(trigger, mote=1)) == (None, ())
    replay.send_grant(1, (1,))
    assert replay.schedule_poll() == (0, (0,))
    replay.granted_motes.clear()
    replay.now = now + r.GRANT_COOLDOWN_MS - 1
    assert replay.schedule_witness(trigger) == (None, ())
    replay.now += 1
    replay.witness_states[1].last_bet_ms = replay.now - ew.BET_SPACING_MS + 1
    assert replay.schedule_witness(trigger) == (None, ())
    replay.now += 1
    assert replay.schedule_witness(trigger) == (1, (1,))
    replay.confirmation_grants.update({0: 1, 1: 3})
    assert replay.schedule_poll() == (None, ())


def test_session_risk_counts_first_call_and_latency_charges_misses():
    from benchmark_v2_reporting import summarize

    start = r.WARMUP + r.MINUTE
    results = r.Outcomes(4, r.Truth({0: start, 1: start}, {}, None, start, start + 2 * r.DEADLINE))
    for mote, latency in ((0, r.MINUTE), (2, 2 * r.MINUTE), (2, 3 * r.MINUTE)):
        results.update(mote, start + latency, start + latency, r.Certificate.FAULT, False)
    row = results.metrics()
    summary = summarize([dict(row, scenario="single_drift")])
    assert row["first_latch_false_mote_sessions"] == 1 and row["healthy_mote_sessions"] == 2
    assert summary["first_latch_session_risk"] == .5
    assert summary["mean_hit_latency_min"] == 1
    assert summary["deadline_censored_latency_min"] == (1 + 15) / 2


def test_radio_audit_still_runs_when_packet_export_is_disabled(inputs):
    raw, _, dist, models, profile, point, calibration = inputs
    replay = r.Replay(b.KALMAN, raw, dist, models, r.Truth({}, {}, None, 0, 0),
                      profile, r.BUDGETS[0], point, ("day", 31), (), keep_packets=False)
    counters, exported = replay.run()
    assert counters["packet_audited"] == 1 and exported is None
    assert len(replay.ledger.denial_log) == counters["budget_denials"]


def test_exact_sign_flip_matches_rational_brute_force():
    from benchmark_v2_reporting import sign_flip

    differences = [Fraction(3, 7), Fraction(-2, 3), Fraction(2, 7), Fraction(0), Fraction(4, 9)]
    threshold = abs(sum(differences))
    exact = sum(abs(sum(x * s for x, s in zip(differences, signs))) >= threshold
                for signs in product((-1, 1), repeat=len(differences)))
    assert sign_flip(differences) == Fraction(exact, 2 ** len(differences))


@pytest.mark.parametrize("budget", [
    r.Budget("tx-bound", 1, 100, 100_000),
    r.Budget("byte-bound", 10, 31, 100_000),
    r.Budget("airtime-bound", 10, 100, 60_899),
])
def test_each_resource_independently_reserves_full_ack(budget):
    ledger = r.Ledger(budget)
    assert ledger.admits(0, "grant", 743)
    assert not ledger.admits(0, "uplink", 743)
    assert ledger.packets == [] and ledger.totals["tx"] == 0


def test_one_channel_rejects_overlapping_transmission():
    ledger = r.Ledger(r.BUDGETS[0])
    ledger.charge(1000, "grant", 2, 1, -1, 0, 1, False)
    with pytest.raises(AssertionError):
        ledger.charge(1030, "grant", 3, 2, -1, 0, 2, False)
    ledger.charge(1031, "grant", 3, 2, -1, 0, 2, False)
    assert r.audit_packets(ledger.packets, r.BUDGETS[0]) == ledger.totals
