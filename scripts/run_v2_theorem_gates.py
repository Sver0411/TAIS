#!/usr/bin/env python3
"""Run independent small-instance, audit, and C11 parity gates."""
from collections import Counter, defaultdict
import csv
from dataclasses import astuple, replace
from decimal import Decimal, localcontext
from itertools import combinations, product
from pathlib import Path
from random import Random
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tais.witness.core import (
    Q16, UINT32_MAX, Anchor, AuditLedger, Certificate, Cover, Envelope, Evaluation, Poll,
    Target, WitnessScheduler, audit_allowance, audit_risk_upper_q16, interval_eval,
    is_eligible, minimum_multicover, quorum_eval,
)
from tais.closed_loop.trace_link import HardwareTraceProfile
from tais.real_data.intel_berkeley import load_mote_locations
from tais.witness import baselines as b, core as ew, replay as r
from tais.witness.node import Config, Frame, INT32_MAX, UINT64_MAX, Node

C11 = ROOT / "src/tais/witness/c11"
FIXTURE_GAINS = ew.freeze_gains(100_000, 1200, 450)[0]


def brute_interval(y, error, delta, anchors, env):
    """Find complete (field, signed fault) solutions by enumerating sensor errors."""
    received = [a for a in anchors if a.sample_ms <= a.received_ms <= 2]
    if not received:
        return Evaluation(Certificate.UNRESOLVED)
    solutions = []
    for field, noise in product(range(-12, 13), range(-error, error + 1)):
        valid = True
        for a in received:
            budget = env.lambda_q16_mC_per_cm * a.distance_cm + env.nu_q16_mC_per_ms * abs(a.sample_ms - 1)
            if not any((abs(a.value_mC - drift - field) - 1) * Q16 < budget
                       for drift in range(-a.error_mC, a.error_mC + 1)):
                valid = False
                break
        if valid:
            solutions.append((field, y - field - noise))
    if not solutions:
        return Evaluation(Certificate.OUTSIDE_MODEL)
    field, faults = zip(*solutions)
    h0 = 0 in faults
    h1 = any(abs(d) >= delta for d in faults)
    label = {
        (False, False): Certificate.OUTSIDE_MODEL, (False, True): Certificate.FAULT,
        (True, False): Certificate.HEALTHY, (True, True): Certificate.UNRESOLVED,
    }[h0, h1]
    return Evaluation(label, (min(field), max(field)), (min(faults), max(faults)))


def gate_t1(binary=None):
    pool = [Anchor(value, error, dist, s, r) for value, error, dist, (s, r) in product(
        (-2, 0, 2), range(2), range(2), ((1, 1), (0, 2), (2, 2), (2, 3), (2, 1)),
    )]
    counts = Counter()
    checked = reordered = empty = inconsistent = 0
    for env in (Envelope(0, 0), Envelope(Q16 // 2, Q16 // 2), Envelope(Q16, 2 * Q16)):
        for anchors in [(), *((a,) for a in pool), *combinations(pool, 2)]:
            for y, error, delta in product((-2, 0, 2), range(2), (1, 2, 4)):
                result = interval_eval(y, error, delta, 1, 2, anchors, env)
                assert result == brute_interval(y, error, delta, anchors, env)
                assert result == interval_eval(y, error, delta, 1, 2, anchors[::-1], env)
                checked += 1
                reordered += len(anchors) == 2
                counts[result.certificate.name] += 1
                empty += not anchors
                inconsistent += result.certificate == Certificate.OUTSIDE_MODEL and result.field_mC is None
    assert empty and inconsistent
    rows = [{"case": "exhaustive_integer", "checks": checked, "reordered": reordered,
             "empty_anchor_checks": empty, "inconsistent_intersections": inconsistent,
             **dict(sorted(counts.items())), "pass": True}]
    for delta, difference in product((1, 2, 1500, 3000), (-1, 0, 1)):
        diameter = delta + difference
        half = (diameter + 1) // 2
        anchors = [Anchor(center, half, 0, 0, 0) for center in (half, diameter - half)]
        assert all(abs(diameter - a.value_mC) <= a.error_mC for a in anchors)
        h1_field = diameter - delta
        h1_feasible = all(abs(h1_field - a.value_mC) <= a.error_mC for a in anchors)
        assert (diameter == h1_field + delta) and h1_feasible == (difference >= 0)
        result = interval_eval(diameter, 0, delta, 0, 0, anchors, Envelope(0, 0))
        assert result.fault_mC == (0, diameter)
        assert result.certificate == (Certificate.UNRESOLVED if h1_feasible else Certificate.HEALTHY)
        rows.append({"case": "identical_transcript_boundary", "delta_mC": delta,
                     "diameter_mC": diameter, "h0_field_mC": diameter, "h1_field_mC": h1_field,
                     "h1_fault_mC": delta, "identical_worlds": h1_feasible,
                     "certificate": result.certificate.name, "pass": True})
    commands, expected = quorum_cases()
    if binary is None:
        with TemporaryDirectory(prefix="tais-v2-t1-") as temp:
            _, binary = compile_bench(temp)
            count = check_replay(binary, commands, expected)
    else:
        count = check_replay(binary, commands, expected)
    rows.append({"case": "quorum_exhaustive_field_and_c11_parity", "checks": count, "pass": True})

    checked = 0
    for f, diameter, error, delta in product(range(3), range(5), range(3), range(1, 8)):
        honest = [Anchor(diameter // 2, 0, 0, 0, 0, (diameter + 1) // 2),
                  Anchor((diameter + 1) // 2, 0, 0, 0, 0, (diameter + 1) // 2)]
        anchors = [*honest, *([honest[0]] * f), *([Anchor(100, 0, 0, 0, 0)] * f)]
        # Every x in the quorum hull can be the true field in this construction.
        result = quorum_eval(0, error, delta, 0, 0, anchors, Envelope(0, 0), f=f)
        assert result.field_mC == (0, diameter)
        clean = {x + e for x, e in product(range(diameter + 1), range(-error, error + 1))}
        faulty = {x + d for x, d in product(clean, (*range(-20, -delta + 1), *range(delta, 21)))}
        assert clean.isdisjoint(faulty) == (diameter + 2 * error < delta)
        checked += 1
    rows.append({"case": "quorum_uniform_identifiability_with_target_error",
                 "checks": checked, "pass": True})
    return rows


def brute_optimum(required, offers):
    def covers(picked):
        return all(sum(target in tx.targets for tx in picked) >= n for target, n in required.items())

    return min(
        ((sum(tx.airtime_us for tx in picked), tuple(sorted(tx.id for tx in picked)))
         for count in range(len(offers) + 1) for picked in combinations(offers, count)
         if covers(picked)),
        default=None,
    )


def compare_scheduler(targets, polls, env):
    required = {t.id: t.copies for t in targets}
    offers = [Cover(p.id, frozenset(t.id for t in targets if p.covers(t, 0, env)), p.airtime_us)
              for p in polls]
    optimum = minimum_multicover(required, offers)
    assert (astuple(optimum) if optimum else None) == brute_optimum(required, offers)
    scheduler = WitnessScheduler(env)
    cost = 0
    while grant := scheduler.grant_next(0, targets, polls, 1000):
        cost += grant.poll.airtime_us
    for grant_id in tuple(scheduler.pending):
        assert scheduler.receive(grant_id, 0, 0)
    complete = all(scheduler.received.get(t, 0) >= copies for t, copies in required.items())
    if optimum is None:
        assert not complete
        return None
    assert complete and cost >= optimum.airtime_us
    return cost, optimum.airtime_us


def gate_t2():
    erasure_masks = {b: [m for m in range(16) if m.bit_count() <= b] for b in range(4)}
    checks = Counter()
    for masks in product(range(1, 8), repeat=4):
        for target in range(3):
            covered = sum(1 << i for i, mask in enumerate(masks) if mask & (1 << target))
            for b, erasures in erasure_masks.items():
                surviving = [bool(covered & ~erased) for erased in erasures]
                assert all(surviving) == (covered.bit_count() >= b + 1)
                checks[b] += len(erasures)
    rows = []
    delta = 3
    env = Envelope(0, 0)
    assert is_eligible(env, 0, 0, 0, 1, delta)
    for b in range(4):
        transcript_checks = 0
        # An empty transcript has identical target readings in both worlds.
        # Every retained eligible reading separates H0 and both signed H1s.
        for y, bias in product((-1, 0, 1), (-delta, 0, delta)):
            for noises in product((-1, 0, 1), repeat=b + 1):
                anchors = [Anchor(y - bias + n, 1, 0, 0, 0) for n in noises]
                for erased in erasure_masks[b]:
                    if erased >= 1 << (b + 1):
                        continue
                    returned = [a for i, a in enumerate(anchors) if not erased & (1 << i)]
                    result = interval_eval(y, 0, delta, 0, 0, returned, env)
                    assert result.certificate == (Certificate.FAULT if bias else Certificate.HEALTHY)
                    transcript_checks += 1
                assert interval_eval(y, 0, delta, 0, 0, (), env).certificate == Certificate.UNRESOLVED
                transcript_checks += 1
        erased = (1 << b) - 1
        assert erased & ~erased == 0 and ((1 << (b + 1)) - 1) & ~erased
        rows.append({"case": "exhaustive_erasure", "loss_budget": b, "checks": checks[b],
                     "transcript_checks": transcript_checks, "failing_transaction_count": b,
                     "adversarial_erasure_ids": " ".join(map(str, range(b))),
                     "guaranteed_transaction_count": b + 1, "pass": True})

    for b, f in product(range(4), range(1, 3)):
        needed = b + 2 * f + 1
        checked = 0
        for m in (needed - 1, needed):
            for erased_count in range(b + 1):
                for erased in combinations(range(m), erased_count):
                    survivors = set(range(m)) - set(erased)
                    for corrupt_count in range(f + 1):
                        for corrupted in combinations(sorted(survivors), corrupt_count):
                            if len(survivors) < 2 * f + 1:
                                continue
                            for y in (0, delta, -delta):
                                anchors = [Anchor(y if i in corrupted else 0, 0, 0, 0, 0)
                                           for i in sorted(survivors)[:7]]
                                result = quorum_eval(y, 0, delta, 0, 0, anchors, env, f=f)
                                assert result.certificate == (Certificate.FAULT if y else Certificate.HEALTHY)
                                checked += 1
        # Erasing B leaves 2f peers in the smaller plan. Either f-identity
        # block can be honest, with the same target reading in both worlds.
        ambiguous = [Anchor(0, 0, 0, 0, 0)] * f + [Anchor(delta, 0, 0, 0, 0)] * f
        assert quorum_eval(delta, 0, delta, 0, 0, ambiguous, env, f=f).certificate == Certificate.UNRESOLVED
        rows.append({"case": "byzantine_distinct_peer_threshold_point_geometry",
                     "loss_budget": b, "fault_budget": f, "checks": checked + 1,
                     "guaranteed_transaction_count": needed, "pass": True})
    wide = [Anchor(-2, 2, 0, 0, 0), Anchor(2, 2, 0, 0, 0), Anchor(0, 4, 0, 0, 0)]
    assert interval_eval(5, 0, 5, 0, 0, wide[:2], env).certificate == Certificate.FAULT
    result = quorum_eval(5, 0, 5, 0, 0, wide, env)
    assert result.field_mC == (-4, 4) and result.certificate == Certificate.UNRESOLVED
    rows.append({"case": "peer_count_alone_does_not_bound_quorum_geometry", "checks": 1, "pass": True})

    env = Envelope(Q16, 0)
    targets = [Target(i, i, (x, 0), 0, 5, 0, 12) for i, x in enumerate((0, 10))]
    polls = [Poll(i, i + 10, (x, 0), 0, 0, 0, 0, 0, cost)
             for i, (x, cost) in enumerate(((0, 2), (5, 5), (10, 4)))]
    assert compare_scheduler(targets, polls, env) == (6, 5)
    rows.append({"case": "explicit_greedy_gap", "checks": 1, "greedy_us": 6, "optimum_us": 5,
                 "gap_us": 1, "pass": True})

    rng = Random(5214)
    checked = feasible = exact = 0
    worst_greedy = worst_optimum = worst_gap = 0
    for _ in range(320):
        targets = [Target(i, i, (rng.randrange(25), 0), 0, 5, 0, rng.randrange(10, 27),
                          rng.randrange(1, 4)) for i in range(rng.randrange(2, 6))]
        polls = [Poll(i, 10 + i, (rng.randrange(25), 0), 0, 0, 0, 0, rng.choice([0, 0, 5]),
                      rng.randrange(1, 25)) for i in range(9)]
        result = compare_scheduler(targets, polls, env)
        checked += 1
        if result is not None:
            greedy, optimum = result
            feasible += 1
            exact += greedy == optimum
            if worst_optimum == 0 or greedy * worst_optimum > worst_greedy * optimum:
                worst_greedy, worst_optimum = greedy, optimum
            worst_gap = max(worst_gap, greedy - optimum)
    rows.append({"case": "seeded_small_cohorts", "checks": checked, "feasible": feasible, "greedy_exact": exact,
                 "greedy_us": worst_greedy, "optimum_us": worst_optimum,
                 "max_absolute_gap_us": worst_gap, "pass": True})
    return rows


def gate_t3():
    rows = []
    trials, length, audit_bits, alpha_bits = 32, 4096, 2, 7
    for scenario in ("random_loss", "informative_wrong_blackout", "delayed_reordered", "complete_blackout"):
        stats = Counter()
        final_upper = []
        final_naive = []
        for seed in range(trials):
            outcomes, coins, channel = Random(2048 + seed), Random(4096 + seed), Random(8192 + seed)
            ledger = AuditLedger(audit_bits, alpha_bits)
            true_errors = observed_errors = observed = old_id = 0
            returns = defaultdict(list)
            anytime_failure = False
            for t in range(1, length + 1):
                wrong = outcomes.randrange(8) == 0
                selected = coins.getrandbits(audit_bits) == 0
                true_errors += wrong
                audit_id = ledger.issue(selected)
                stats["audits_selected"] += selected
                if selected and scenario != "complete_blackout":
                    if ((scenario != "random_loss" or channel.randrange(4) != 0) and
                        (scenario != "informative_wrong_blackout" or not wrong)):
                        delay = channel.randrange(1, 157) if scenario == "delayed_reordered" else 0
                        returns[t + delay].append((audit_id, wrong))
                for returning, result in reversed(returns.pop(t, ())):
                    assert ledger.receive(returning, result)
                    stats["reordered_returns"] += returning < old_id
                    old_id = max(old_id, returning)
                    observed += 1
                    observed_errors += result
                upper = ledger.upper_q16()
                under = upper * t < Q16 * true_errors
                anytime_failure |= under
                stats["undercoverage_prefixes"] += under
                stats["naive_undefined_prefixes"] += not observed
                if observed:
                    stats["naive_underestimate_prefixes"] += observed_errors * t < true_errors * observed
                if scenario == "complete_blackout":
                    assert upper == Q16
                if scenario == "informative_wrong_blackout":
                    assert observed_errors == 0
            stats["true_errors_at_horizon"] += true_errors
            stats["audits_returned_at_horizon"] += observed
            stats["wrong_audits_returned_at_horizon"] += observed_errors
            stats["anytime_failures"] += anytime_failure
            final_upper.append(upper)
            if observed:
                final_naive.append(observed_errors / observed)
        assert not stats["undercoverage_prefixes"]
        if scenario == "delayed_reordered":
            assert stats["reordered_returns"] > 0
        rows.append({
            "case": scenario, "trials": trials, "prefix_checks": trials * length,
            "audit_probability_denominator": 1 << audit_bits, "confidence_alpha_denominator": 1 << alpha_bits,
            "true_errors_at_horizon": stats["true_errors_at_horizon"],
            "audits_selected": stats["audits_selected"], "audits_returned_at_horizon": stats["audits_returned_at_horizon"],
            "wrong_audits_returned_at_horizon": stats["wrong_audits_returned_at_horizon"],
            "reordered_returns": stats["reordered_returns"], "anytime_failures": stats["anytime_failures"],
            "undercoverage_prefixes": stats["undercoverage_prefixes"],
            "naive_underestimate_prefixes": stats["naive_underestimate_prefixes"],
            "naive_undefined_prefixes": stats["naive_undefined_prefixes"],
            "mean_final_upper_q16": sum(final_upper) / trials,
            "mean_final_naive_risk": sum(final_naive) / len(final_naive) if final_naive else None,
            "pass": True,
        })
    n_values = [*range(1, 1001), *(1 << k for k in range(1, 32)), UINT32_MAX]
    with localcontext() as context:
        context.prec = 45
        for n, bits in product(n_values, (0, 1, 7, 32)):
            actual_square = Decimal(n) * (Decimal(n * (n + 1)).ln() + bits * Decimal(2).ln()) / 2
            assert audit_allowance(n, bits) ** 2 >= actual_square
    rows.append({"case": "upward_allowance_vs_decimal", "prefix_checks": len(n_values) * 4, "pass": True})
    return rows


def compile_bench(directory, *, ubsan=False):
    directory = Path(directory)
    obj, binary = directory / "witness.o", directory / "bench_witness"
    cc = ["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2"]
    if ubsan:
        cc += ["-fsanitize=undefined", "-fno-sanitize-recover=all"]
    subprocess.run([*cc, "-c", C11 / "witness.c", "-o", obj], check=True)
    subprocess.run([*cc, C11 / "bench_witness.c", obj, "-o", binary], check=True)
    return obj, binary


def snapshot(node):
    state = (
        node.raw_ms, node.now_ms, *node.credit,
        node.last_sample_ms is not None, node.last_sample_ms or 0,
        node.candidate_base_mC is not None, node.candidate_base_mC or 0,
        node.dropped, node.last_grant_id, node.last_tx_id, node.grant_until_ms,
        node.ack_until_ms, node.awaiting, node.grant_sample is not None, len(node.queue),
    )
    for sample in [node.grant_sample, *node.queue]:
        if sample is not None:
            state += astuple(sample)
    return tuple(map(int, state))


def all_windows(config, times, charges):
    unique = sorted(set(times))
    totals = [(0, 0, 0)]
    for t in unique:
        totals.append(tuple(a + b for a, b in zip(totals[-1], charges[t])))
    checked = 0
    margins = [value * 1000 for value in config.burst]
    for i, s in enumerate(unique):
        before = totals[i]
        for j in range(i, len(unique)):
            elapsed = unique[j] - s
            for r in range(3):
                used = (totals[j + 1][r] - before[r]) * 1000
                limit = config.burst[r] * 1000 + config.per_second[r] * elapsed
                assert used <= limit
                margins[r] = min(margins[r], limit - used)
            checked += 1
    return checked, margins


def node_trace(config, start, events):
    node = Node(config, start)
    commands = [("N", start, *[v for pair in zip(config.burst, config.per_second) for v in pair],
                 config.min_sample_ms, config.trigger_mC, config.ack_timeout_ms)]
    expected = [(1, 0, *snapshot(node))]
    stats = Counter()
    times = [start]
    charges = defaultdict(lambda: (0, 0, 0))
    for event in events:
        command, raw, *args = event
        commands.append(event)
        tx = None
        if command == "D":
            tx = node.admit(raw, *args)
            code = tx is not None
        elif command == "Z":
            node.last_tx_id, node.dropped, node.now_ms = raw, *args
            code = 1
        else:
            method = {"A": node.ack, "G": node.grant, "S": node.sample, "T": node.tick, "P": node.ready}
            code = method[command](raw, *args)
        payload = (0,)
        if tx is not None:
            payload = (tx.kind, tx.id, tx.grant_id, tx.bytes, tx.airtime_us, *astuple(tx.sample))
            charges[node.now_ms] = tuple(a + b for a, b in zip(charges[node.now_ms], (1, tx.bytes, tx.airtime_us)))
            stats["witness_tx" if tx.kind == Frame.WITNESS else "candidate_tx"] += 1
        times.append(node.now_ms)
        stats[f"{command}_{'accepted' if code else 'rejected'}"] += 1
        expected.append((int(code), *map(int, payload), *snapshot(node)))
    checked, margins = all_windows(config, times, charges)
    return commands, expected, {"checks": len(commands), "charged_windows": checked,
                                "min_attempt_slack_x1000": margins[0],
                                "min_byte_slack_x1000": margins[1],
                                "min_airtime_us_slack_x1000": margins[2], **stats}


def node_cases():
    start = UINT32_MAX - 4
    config = Config((2, 10, 70), (333, 1500, 10_000), 2, 100, 6)
    # Adversarial queue/expiry/clock trace with exact deadline and rounding cases.
    relative = [
        ("S", 0, -2147483648), ("S", 1, 0), ("G", 1, 1, 11), ("G", 1, 1, 11),
        ("P", 1), ("S", 2, 2147483647), ("S", 4, 0), ("P", 4),
        ("D", 4, 1, 4, 30), ("D", 4, 2, 6, 60), ("G", 4, 2, 12),
        ("A", 5, 0), ("A", 5, 1), ("A", 5, 1), ("G", 5, 1, 11),
        ("G", 5, 2, 8), ("S", 6, 350), ("S", 8, -500),
        ("D", 8, 2, 4, 30), ("D", 8, 1, 4, 30), ("D", 8, 1, 1, 10),
        ("G", 8, 3, 10), ("S", 10, 0), ("G", 10, 4, 9), ("T", 9),
        ("D", 10, 1, 1, 10), ("A", 14, 2), ("T", 20), ("D", 20, 1, 5, 50),
        ("A", 26, 3), ("G", 30, UINT32_MAX, 38), ("S", 30, -4000),
        ("D", 31, 2, 1, 10), ("A", 38, 4), ("G", 40, 1, 45),
        ("T", 40 + INT32_MAX), ("T", 41 + INT32_MAX + INT32_MAX),
    ]
    events = [
        (cmd, (start + t) & UINT32_MAX, *(args if cmd != "G" else [args[0], (start + args[1]) & UINT32_MAX]))
        for cmd, t, *args in relative
    ]
    yield "clock_wrap_expiry_acks", config, start, events

    for name, burst, rates, wire in (
        ("exhaust_attempts", (1, 20, 20), (333, 5000, 5000), (3, 3)),
        ("exhaust_bytes", (4, 4, 20), (1000, 333, 5000), (4, 3)),
        ("exhaust_airtime", (4, 20, 4), (1000, 5000, 333), (3, 4)),
        ("exhaust_uint32_costs", (4, UINT32_MAX, UINT32_MAX), (0, UINT32_MAX, UINT32_MAX),
         (UINT32_MAX, UINT32_MAX)),
    ):
        events = [("S", 0, 1), ("S", 0, 2), ("D", 0, 1, *wire), ("A", 0, 1),
                  ("D", 0, 1, *wire), ("D", 3, 1, *wire), ("D", 4, 1, *wire),
                  ("D", 999, 1, *wire), ("D", 1000, 1, *wire),
                  ("D", INT32_MAX, 1, *wire), ("A", INT32_MAX, 2)]
        yield name, Config(burst, rates, 0, 1, 5), 0, events

    config = Config((2, 9, 90), (0, 0, 0), 0, 0, UINT32_MAX)
    events = [("Z", UINT32_MAX - 1, UINT32_MAX - 1, UINT64_MAX - UINT32_MAX - 1)]
    events += [("S", 0, value) for value in range(7)]
    events += [("D", 1, 1, 3, 30), ("A", 2, UINT32_MAX), ("A", 1, UINT32_MAX),
               ("G", 1, 1, 2), ("S", 1, 8), ("D", 1, 2, 3, 30), ("T", 2)]
    yield "queue_id_and_timestamp_saturation", config, 0, events

    for seed in range(8):
        rng = Random(700 + seed)
        start = (UINT32_MAX - 100 + seed) & UINT32_MAX
        config = Config((2, 30, 200), (rng.randrange(100, 700), rng.randrange(700, 4000),
                                       rng.randrange(4000, 20_000)), 2, 5, 8)
        node = Node(config, start)
        events = []
        clock = start
        next_grant = 0
        for _ in range(420):
            clock = (clock + rng.randrange(7)) & UINT32_MAX
            op = rng.randrange(11)
            if op <= 4:
                value = rng.randrange(-20, 20)
                events.append(("S", clock, value))
                node.sample(clock, value)
            elif op <= 7:
                kind = node.ready(clock)
                args = (kind, rng.randrange(1, 41), rng.randrange(1, 250))
                events.append(("D", clock, *args))
                node.admit(clock, *args)
            elif op == 8:
                next_grant += 1
                grant_id = next_grant - rng.randrange(2)
                expiry = (clock + rng.randrange(1, 21)) & UINT32_MAX
                events.append(("G", clock, grant_id, expiry))
                node.grant(clock, grant_id, expiry)
            elif op == 9:
                tx_id = max(0, node.last_tx_id - rng.randrange(2))
                events.append(("A", clock, tx_id))
                node.ack(clock, tx_id)
            else:
                events.append(("T", clock))
                node.tick(clock)
        yield f"seeded_interleaving_{seed}", config, start, events


def eval_fields(result):
    return (int(result.certificate), int(result.field_mC is not None), int(result.physical_excursion),
            *(result.field_mC or ()), *(result.fault_mC or ()))


def quorum_command(env, y, e, delta, sample, now, normal, anchors, f):
    wire = [(*astuple(a)[:5], int(a.spatial_bound_mC is not None), a.spatial_bound_mC or 0)
            for a in anchors]
    return ("Q", *astuple(env), y, e, delta, sample, now, int(normal is not None),
            *(normal or (0, 0)), len(anchors), f, *(v for a in wire for v in a))


def quorum_cases():
    rng = Random(71409)
    env = Envelope(Q16 // 2, Q16 // 2)
    commands, expected = [], []
    narrow = [-1, 0, 1]
    explicit = [[Anchor(x, 0, 0, 1, 1, r) for x, r in intervals] for intervals in (
        ((0, 1), (2, 1), (1, 0)),  # a single shared closed endpoint
        ((0, 0), (2, 0), (1, 1)),  # disconnected feasible set
        ((0, 0), (2, 0)), ((0, 0), (0, 0)), ((0, 0),),
        ((-3, 0), (0, 0), (3, 0)),  # no quorum
    )]
    seeded = [
        [Anchor(rng.randint(-6, 6), rng.randrange(3), rng.randrange(4), rng.randrange(3),
                rng.randrange(4), rng.choice([None, 0, 2, 4])) for _ in range(n)]
        for n in range(8) for _ in range(100)
    ]
    for anchors in [*explicit, *seeded]:
        received = [a for a in anchors if a.sample_ms <= a.received_ms <= 2]
        votes = []
        for anchor in received:
            space = (env.lambda_q16_mC_per_cm * anchor.distance_cm if anchor.spatial_bound_mC is None
                     else anchor.spatial_bound_mC * Q16)
            budget = space + env.nu_q16_mC_per_ms * abs(anchor.sample_ms - 1)
            votes.append({x for x in range(-15, 16)
                          if (abs(x - anchor.value_mC) - anchor.error_mC - 1) * Q16 < budget})
        for f, y in product(range(3), narrow):
            delta = rng.choice([1, 2, 4])
            error = rng.randrange(2)
            normal = (-1, 1) if rng.randrange(2) else None
            m = len(votes)
            two = m == 2 and f == 1
            supported = m >= 2 * f + 1
            q = 2 if two else m - f
            field = [x for x in range(-15, 16) if sum(x in v for v in votes) >= q]
            certificate = Certificate.OUTSIDE_MODEL if supported else Certificate.UNRESOLVED
            model = Evaluation(certificate)
            if (supported or two) and field:
                low, high = min(field), max(field)
                biases = [y - x - noise for x, noise in product(range(low, high + 1),
                                                                range(-error, error + 1))]
                h0 = 0 in biases
                h1 = any(abs(d) >= delta for d in biases)
                clean = h0 and not h1
                if two:
                    clean &= all(abs(y - x) + error < delta for v in votes for x in v)
                    certificate = Certificate.HEALTHY if clean else Certificate.UNRESOLVED
                elif clean:
                    certificate = Certificate.HEALTHY
                elif h1:
                    full_margin = min(biases) >= delta or max(biases) <= -delta
                    certificate = Certificate.FAULT if not h0 and (not f or full_margin) else Certificate.UNRESOLVED
                excursion = bool(normal and not two and (high < normal[0] or low > normal[1]))
                model = Evaluation(certificate, (low, high), (min(biases), max(biases)), excursion)
            for order in (anchors, anchors[::-1]):
                result = quorum_eval(y, error, delta, 1, 2, order, env, normal, f=f)
                assert result == model
                commands.append(quorum_command(env, y, error, delta, 1, 2, normal, order, f))
                expected.append(eval_fields(model))
    return commands, expected


def arithmetic_cases():
    rng = Random(440)
    expected = []
    commands = []
    summaries = Counter()
    for space, time, dist, lag, e_i, e_a in product(
        (0, 1, Q16 // 2, Q16, UINT32_MAX), (0, 1, Q16, UINT32_MAX),
        (0, 1, 777, UINT32_MAX), (0, 1, 90_000, UINT32_MAX), (0, 999), (0, 7),
    ):
        env = Envelope(space, time)
        edge = 2 * (e_i + e_a + env.radius_mC(dist, lag))
        for delta in {max(1, min(UINT32_MAX, edge + diff)) for diff in (-1, 0, 1)}:
            commands.append(("E", space, time, dist, lag, e_i, e_a, delta))
            expected.append((int(is_eligible(env, dist, lag, e_i, e_a, delta)),))
            summaries["eligibility_cases"] += 1

    for index in range(2400):
        env = Envelope(rng.choice([0, 1, Q16, UINT32_MAX]), rng.choice([0, Q16 // 2, UINT32_MAX]))
        y = rng.choice([-INT32_MAX - 1, INT32_MAX, rng.randrange(-30, 31)])
        e, delta = rng.choice([0, 3, UINT32_MAX]), rng.choice([1, 1500, UINT32_MAX])
        epoch = rng.choice([0, UINT32_MAX - 2, UINT64_MAX - UINT32_MAX - 20])
        t, now = epoch + rng.randrange(8), epoch + 4
        anchors = [
            Anchor(rng.randrange(-30, 31), rng.choice([0, 3, UINT32_MAX]),
                   rng.choice([0, 1, UINT32_MAX]), epoch + rng.randrange(8),
                   epoch + rng.choice([0, 4, 7, UINT32_MAX + 10]))
            for _ in range(index % 5)
        ]
        if index % 13 == 0:
            anchors.append(Anchor(y, e, 1, 0, epoch))
        normal = (-10, 10) if index % 2 else None
        commands.append(("I", *astuple(env), y, e, delta, t, now, int(normal is not None),
                         *(normal or (0, 0)), len(anchors), *(v for a in anchors for v in astuple(a)[:5])))
        result = interval_eval(y, e, delta, t, now, anchors, env, normal)
        expected.append(eval_fields(result))
        summaries["interval_cases"] += 1
        calibrated = [Anchor(*astuple(a)[:5], rng.choice([None, 0, UINT32_MAX])) for a in anchors]
        f = index % 3
        commands.append(quorum_command(env, y, e, delta, t, now, normal, calibrated, f))
        expected.append(eval_fields(quorum_eval(y, e, delta, t, now, calibrated, env, normal, f=f)))
        summaries["quorum_arithmetic_cases"] += 1

    for n, a, b in product([*range(80), 512, 4096, 65536, UINT32_MAX], (0, 1, 2, 8, 31), (0, 1, 7, 32)):
        for p in {0, n // 8, n // 2, n}:
            commands.append(("R", n, p, a, b))
            expected.append((audit_risk_upper_q16(n, p, a, b),))
            summaries["audit_cases"] += 1
    return commands, expected, summaries


def check_replay(binary, commands, expected, mode="--replay"):
    script = "".join(" ".join(map(str, cmd)) + "\n" for cmd in commands)
    output = subprocess.run([binary, mode], input=script, text=True, capture_output=True)
    assert output.returncode == 0 and not output.stderr, (output.returncode, output.stderr)
    actual = [tuple(map(int, line.split())) for line in output.stdout.splitlines()]
    assert len(actual) == len(expected)
    for index, (observed, wanted) in enumerate(zip(actual, expected)):
        assert observed == wanted, (index, observed, wanted)
    return len(actual)


def ew_cases(thresholds, gains, *, directed_only=False):
    """Serialized state and result comparisons on deterministic multi-mote sessions."""
    rng = Random(903)
    commands, expected = [], []
    stats = Counter()
    def start_session(count, defined_rosters):
        commands.append(("I", count, *(x for pair in thresholds for x in pair), *gains))
        states = [ew.EWGateway() for _ in range(count)]
        rosters = [ew.EWRoster((), (), ())] * count
        for target, roster in defined_rosters.items():
            rosters[target] = roster
            sep = roster.sep + (255,) * (7 - len(roster.sep))
            near = roster.near + (255,) * (9 - len(roster.near))
            offsets = roster.mu + (None,) * (9 - len(roster.mu))
            commands.append(("P", target, *sep,
                             *(x for j, mu in zip(near, offsets)
                               for x in (j, -32768 if mu is None else mu))))

        def sample(mote, stamp, now, value, normal):
            state = states[mote]
            previous = state.last_stamp
            result = ew.ew_evaluate(states, rosters[mote], thresholds, gains, mote,
                                    stamp, now, value, normal)
            commands.append(("W", mote, stamp, now, value, normal))
            expected.append((*astuple(result), state.last_stamp, state.last_bet_ms,
                             state.suspect_opened_ms, state.capital_q16, state.funded_bets,
                             state.suspect_peak_tier,
                             *(-2**31 if x is None else x for x in state.warmup),
                             len(state.ring), *(x for triple in state.ring for x in triple)))
            stats["ties_or_rejected"] += previous == state.last_stamp
            stats["warmup"] += previous < state.last_stamp < ew.WARMUP_MS
            stats["physical"] += result.physical_excursion
            stats["pair"] += result.local_bin == 4
            stats["did"] += result.local_bin == 3
            stats["latch"] += state.latched
            stats["negative_slope"] += result.slope_q16 < 0
            stats["positive_slope"] += result.slope_q16 > 0
            stats["strict_panel"] += result.panel == ew.SlopePanel.STRICT
            stats["outside_panel"] += result.panel == ew.SlopePanel.OUTSIDE
            stats["outside_panel_cap"] += result.panel == ew.SlopePanel.OUTSIDE and result.sep_votes >= 11
            stats["local_only"] += result.panel == ew.SlopePanel.NONE and result.local_bin >= 0
            return result

        return sample

    for session in range(0 if directed_only else 10):
        rosters = {}
        for target in range(12):
            peers = [j for j in range(12) if j != target]
            rng.shuffle(peers)
            near = tuple(peers[:9])
            offsets = tuple((target - j) * 20 if j % 5 else None for j in near)
            rosters[target] = ew.EWRoster(tuple(peers[:3 + session % 5]), near, offsets)
        sample = start_session(12, rosters)

        direction = -1 if session % 2 else 1
        for tick in range(0, 12_000_000, 45_000):
            order = list(range(12))
            rng.shuffle(order)
            for mote in order:
                if (mote == 11 and tick < ew.WARMUP_MS) or rng.random() < .10:
                    continue
                if session % 3 == 0 and mote in (7, 8, 9) and 2_200_000 < tick < 6_100_000:
                    continue
                stamp = max(0, tick - rng.choice((0, 1, 45_001, 119_999, 239_999)))
                baseline = -12_000 if session % 3 == 0 else 21_000
                nominal = baseline + 20 * mote + direction * (stamp // (125 if session % 3 == 0 else 1200))
                fault = 7_000 if mote in (0, 11) and tick >= 4_500_000 else 0
                sample(mote, stamp, tick, nominal + fault + rng.randrange(-60, 61),
                       nominal - (1350 if session % 2 else -1350))
            if tick % 450_000 == 0:
                sample(0, tick + 1, tick, -524288, 524287)
        # Largest serialized clock and full signed range, plus a duplicate.
        sample(0, 0xffffff, 0xffffff, 524287, -524288)
        sample(0, 0xffffff, 0xffffff, -524288, 524287)
    at, tb, stamp = 2_700_000, 3_500_000, ew.WARMUP_MS
    near = tuple(range(1, 10))
    # Five hostile votes survive the rank cutoff. Higher-ID and worse-mismatch
    # additions would overturn the median if the cutoff were skipped.
    for sep, source, slope in (((5, 6, 7), ew.SlopePanel.STRICT, 150),
                               ((5, 6), ew.SlopePanel.OUTSIDE, 0)):
        sample = start_session(255, {0: ew.EWRoster(sep, near, (0,) * 9)})
        sample(0, at, at, 20_000, 20_000)
        for j in (*range(1, 18), 254):
            bad = j < 10 or j > 15
            earlier = at - 240_000 if j == 254 else at
            sample(j, earlier, earlier, 10_000 if bad else 20_000, 20_000)
            sample(j, tb, tb, 20_000, 18_000)
        result = sample(0, stamp, stamp, 20_000, 20_000)
        assert (result.panel, result.sep_votes, result.slope_q16) == (
            source, 3 if source == ew.SlopePanel.STRICT else 14, slope)
        assert result.anchor_ms == at and result.physical_excursion

    sample = start_session(10, {0: ew.EWRoster((5, 6, 7), near, (0,) * 9)})
    sample(0, at, at, 20_000, 20_000)
    for j in range(1, 4):
        sample(j, tb, tb, 20_000, 18_000)
    result = sample(0, stamp, stamp, 20_000, 20_000)
    assert result.panel == ew.SlopePanel.NONE and result.local_bin == 3
    assert result.certificate == Certificate.HEALTHY and result.bet
    assert result.anchor_ms == -1 and not result.slope_q16 and not result.physical_excursion
    if not directed_only:
        assert all(stats.values()), stats
    return commands, expected, stats


def gate_t4(directory, thresholds=ew.FLOOR_THRESHOLDS, gains=FIXTURE_GAINS):
    obj, binary = compile_bench(directory)
    bench = subprocess.check_output([binary], text=True).strip()
    fields = {k: int(v) for k, v in (part.split("=") for part in bench.split())}
    assert fields["acked"] == fields["iterations"] and fields["acked"] > 0
    assert fields["sizeof_node_bytes"] == 208 and fields["sizeof_total_bytes"] <= 352
    assert fields["sizeof_total_bytes"] == sum(fields[f"sizeof_{x}_bytes"]
                                               for x in ("node", "gateway", "roster"))
    symbols = subprocess.check_output(["nm", obj, binary], text=True)
    allocators = r"malloc|calloc|realloc|reallocarray|free|aligned_alloc|posix_memalign|memalign|valloc|pvalloc|strdup|strndup"
    bad = re.findall(rf"\b_?(?:{allocators})(?:@\S+)?$", symbols, re.M)
    assert not bad, bad
    rows = [{"case": "strict_c11_bench_nm", **{k: v for k, v in fields.items() if "ticks" not in k},
             "heap_symbols": len(bad), "pass": True}]
    sanitized = Path(directory) / "sanitized"
    sanitized.mkdir()
    sobj, sbinary = compile_bench(sanitized, ubsan=True)
    proc = subprocess.run([sbinary], check=True, text=True, capture_output=True)
    assert not proc.stderr
    assert not re.findall(rf"\b_?(?:{allocators})(?:@\S+)?$",
                          subprocess.check_output(["nm", sobj, sbinary], text=True), re.M)
    for name, config, start, events in node_cases():
        commands, expected, stats = node_trace(config, start, events)
        assert check_replay(sbinary, commands, expected) == stats["checks"]
        rows.append({"case": name, **stats, "pass": True})
    commands, expected, stats = arithmetic_cases()
    assert check_replay(sbinary, commands, expected) == sum(stats.values())
    rows.append({"case": "integer_arithmetic_parity", "checks": len(commands), **stats, "pass": True})
    commands, expected = quorum_cases()
    rows.append({"case": "quorum_field_parity", "checks": check_replay(sbinary, commands, expected), "pass": True})
    commands, expected, stats = ew_cases(thresholds, gains)
    rows.append({"case": "phase3_ubsan_transition_parity", "ubsan": True,
                 "checks": check_replay(sbinary, commands, expected, "--ew-replay"),
                 **stats, "pass": True})
    return rows


def phase3_fixture():
    xy, dist = r.topology({i: (i * 2., 0.) for i in range(24)})
    raw = [r.Raw(times := tuple(range(571 * i, r.END, 31_000)),
                 tuple(22000 + i * 20 + (t // 31_000 % 44) * 19 for t in times))
           for i in range(len(xy))]
    day_ms = 24 * 60 * r.MINUTE
    prefix = {i: (tuple(t + offset for offset in range(0, day_ms, r.END) for t in raw[i].times),
                  raw[i].values * (day_ms // r.END)) for i in range(len(raw))}
    models = b.fit_models(prefix, dist, day_ms, 0)
    rosters = ew.build_rosters(dist, prefix.keys(), models.pair_offsets_mC)
    profile = HardwareTraceProfile("gate", "test", (0, 1, 1, 1, 0, 1, 1, 1, 1), 30.45, 743., "")
    return xy, dist, raw, models, rosters, profile


def phase3_t1(distances, rosters, observed, thresholds, gains=FIXTURE_GAINS):
    order = [sorted((j for j in range(len(distances)) if i != j),
                    key=lambda j: (distances[i][j], j)) for i in range(len(distances))]
    feet = [{i, *peers[:4]} for i, peers in enumerate(order)]
    checks = 0
    for i, roster in enumerate(rosters):
        assert len(set(roster.sep)) == len(roster.sep) <= 7
        assert roster.near == tuple(j for j in order[i] if j in observed)[:9]
        assert all(j in observed for j in roster.sep)
        assert tuple(sorted(roster.sep, key=order[i].index)) == roster.sep
        for foot in feet:
            assert len(foot.intersection(roster.sep)) <= 1
            checks += 1
        for j, k in combinations(roster.sep, 2):
            assert not feet[j].intersection(feet[k])
            checks += 1
        assert all(mu is None or -32768 < mu <= 32767 for mu in roster.mu)
    rows = [{"case": "strict_sep_and_near_rosters", "checks": checks, "pass": True}]
    checks = 0
    for n in (3, 5, 7):
        for majority in product(range(-1, 2), repeat=n // 2 + 1):
            for arbitrary in product((-9, 0, 9), repeat=n // 2):
                assert abs(ew._upper_median((*majority, *arbitrary))) <= 1
                checks += 1
    for weak, strong in thresholds:
        for sign in (-1, 1):
            for at, tier in ((weak, 0), (weak + 1, 1), (strong, 1), (strong + 1, 2)):
                assert ew._tier(abs(sign * at), (weak, strong)) == tier
                checks += 1
    for age, eligible in ((119999, False), (120000, True), (239999, True),
                          (240000, True), (1800000, True), (1800001, True),
                          (5700000, True), (5700001, False)):
        assert bool(ew._anchors([(0, 0, 0)], age)) == eligible
        checks += 1
    rows.append({"case": "median_signed_threshold_and_anchor_boundaries", "checks": checks, "pass": True})
    checks = 0
    tb = 6_000_000
    for limits in (ew.SEP_SLOPE_LIMITS, ew.OUTSIDE_SLOPE_LIMITS):
        max_age, max_span = limits
        for age, span in product((max_age - 1, max_age, max_age + 1),
                                 (179_999, 180_000, max_span, max_span + 1)):
            peer = ew.EWGateway()
            peer.push(tb - span, 22_000, 22_000)
            peer.push(tb, 20_000, 20_000)
            assert bool(ew._sep_history([peer], (0,), tb + age, tb + age, limits)) == (
                age <= max_age and 180_000 <= span <= max_span)
            checks += 1
    rows.append({"case": "slope_freshness_and_span_boundaries", "checks": checks, "pass": True})
    checks = 0
    for bad_count in range(6):
        for bad in combinations(range(11), bad_count):
            for outlier in (-150, 150):
                history = [(j, (tb, 20_000, 20_000), [(tb - 240_000, outlier if j in bad else 9)])
                           for j in range(11)]
                panel = ew._sep_panel(history, tb, tb - 240_000)
                assert len(panel) == 11 and ew._upper_median([vote[3] for vote in panel]) == 9
                checks += 1
    rows.append({"case": "outside_panel_majority_up_to_five_faults", "checks": checks, "pass": True})
    with TemporaryDirectory(prefix="tais-v2-panel-parity-") as temp:
        _, binary = compile_bench(temp)
        commands, expected, stats = ew_cases(thresholds, gains, directed_only=True)
        checks = check_replay(binary, commands, expected, "--ew-replay")
    return rows + [{"case": "directed_strict_outside_local_parity", "checks": checks,
                    **{key: stats[key] for key in ("strict_panel", "outside_panel", "local_only")},
                    "pass": True}]


def phase3_t2(n, k1, k2, *, frozen=None):
    gains, (u1, u2), lhs = ew.gain_proposal(n, k1, k2)
    g0, g1, g2 = gains
    assert ew.FUND_Q16 == 2730 and ew.ALARM_Q16 == 1_572_864
    assert ew.MAX_FUNDED_BETS * ew.FUND_Q16 == 65_520 <= Q16
    assert g0 + (g1 - g0) * u1 + (g2 - g1) * u2 == lhs <= Q16
    weights = 1 - u1, u1 - u2, u2
    checks = 0
    for capital in range(0, ew.ALARM_Q16, 977):
        for funded in (0, ew.MAX_FUNDED_BETS - 1, ew.MAX_FUNDED_BETS):
            reserve = (ew.MAX_FUNDED_BETS - funded) * ew.FUND_Q16
            next_states = []
            for gain in gains:
                state = ew.EWGateway()
                state.capital_q16, state.funded_bets = capital, funded
                state.bet(ew.WARMUP_MS, gain)
                funding = min(reserve, ew.FUND_Q16)
                assert state.funded_bets == funded + bool(funding)
                assert state.last_bet_ms == ew.WARMUP_MS
                assert state.capital_q16 == min(ew.ALARM_Q16, (capital + funding) * gain // Q16)
                assert state.latched == (state.capital_q16 == ew.ALARM_Q16)
                next_states.append(state.capital_q16 + reserve - funding)
                checks += 1
            assert sum(w * c for w, c in zip(weights, next_states)) <= capital + reserve
    state = ew.EWGateway()
    state.bet(0, g2)
    first = state.capital_q16
    assert not state.latched
    state.bet(ew.BET_SPACING_MS, g2)
    second = (first + ew.FUND_Q16) * g2 // Q16
    assert state.capital_q16 == min(second, ew.ALARM_Q16)
    qualified = first < ew.ALARM_Q16 <= second
    assert state.latched == qualified
    result = ew.ew_evaluate([state], ew.EWRoster((), (), ()), ew.FLOOR_THRESHOLDS, gains,
                            0, ew.WARMUP_MS, ew.WARMUP_MS, 0, 0)
    assert result.certificate == (Certificate.FAULT if qualified else Certificate.UNRESOLVED)
    assert state.funded_bets == 2
    cases = [(n, k1, k2), (100_000, 1200, 450), (100_000, 5500, 5000),
             (UINT32_MAX, 0, 0), (UINT32_MAX, UINT32_MAX, UINT32_MAX)]
    expected = []
    for counts in cases:
        proposal, _, ville = ew.gain_proposal(*counts)
        one, two = ew.funded_strong_capitals(proposal[2])
        expected.append((*proposal, ville <= Q16 and one < ew.ALARM_Q16 <= two))
    clamp_cases = [ew.freeze_thresholds(pools) for pools in (
        [[]] * len(ew.BINS), [[5450]] * len(ew.BINS), [[2100], [2150], [2940], [2905], [2872]],
    )]
    if frozen is not None:
        clamp_cases.append(([frozen["thresholds_mC"][name] for name in ew.BINS],
                            [frozen["quantiles"][name] for name in ew.BINS]))
    clamp_inputs = [tuple(row[key] or 0 for row in stats for key in ("q975", "q99"))
                    for _, stats in clamp_cases]
    clamp_outputs = [tuple(value for pair in limits for value in pair) for limits, _ in clamp_cases]
    with TemporaryDirectory(prefix="tais-v2-ville-parity-") as temp:
        _, binary = compile_bench(temp, ubsan=True)
        checks += check_replay(binary, cases, expected, "--ew-gains")
        checks += check_replay(binary, clamp_inputs, clamp_outputs, "--ew-thresholds")
    # Nonnegative gains imply g2 * u2 <= Q16, even with no spend on other tiers.
    max_g2 = Q16 // u2
    first_max = ew.FUND_Q16 * max_g2 // Q16
    second_max = (first_max + ew.FUND_Q16) * max_g2 // Q16
    return [{"case": "laplace_exact_ville_and_funded_two_hit", "n": n, "k1": k1, "k2": k2,
             "u1": str(u1), "u2": str(u2), "lhs_q16": str(lhs), "one_hit_q16": first,
             "two_hit_q16_before_cap": second, "ville_max_strong_gain_q16": max_g2,
             "two_hit_q16_at_ville_max": second_max, "alarm_q16": ew.ALARM_Q16,
             "reserve_q16": ew.MAX_FUNDED_BETS * ew.FUND_Q16, "c11_gain_checks": len(cases),
             "c11_clamp_checks": len(clamp_cases),
             "checks": checks + 4, "pass": qualified}]


def phase3_t3(thresholds, gains):
    xy, dist, baseline, models, rosters, profile = phase3_fixture()
    cutoff = r.WARMUP + 40 * r.MINUTE
    raw, truth = r.scenario(baseline, xy, dist, (12,), "synthetic", 31, "drift_plus_event")
    changed = [r.Raw(s.times, tuple(y + (6000 if t >= cutoff else 0)
                                   for t, y in zip(s.times, s.values))) for s in raw]
    disguised = replace(truth, fault={0: 0}, event={}, reference=0)
    rows = []

    class TraceOutcomes(r.Outcomes):
        def update(self, mote, stamp, now, certificate, physical):
            trace.append((now, mote, stamp, certificate, physical))
            super().update(mote, stamp, now, certificate, physical)

    def run(method, streams, labels, budget):
        trace.clear()
        sim = r.Replay(method, streams, dist, models, labels, profile, budget, {},
                       ("synthetic", 31), r.raw_triggers(streams), calibration=(rosters, thresholds, gains))
        sim.results = TraceOutcomes(len(streams), labels)
        metrics, packets = sim.run()
        assert bool(metrics["packet_audited"]) == (method != b.ORACLE)
        if method != b.ORACLE:
            assert r.audit_packets(packets, budget, profile, sim.offset) == sim.ledger.totals
        return tuple(trace), packets, len(sim.ledger.used)

    trace = []
    for budget in r.BUDGETS:
        for policy in b.POLICIES:
            decisions, packets, windows = run(policy, raw, truth, budget)
            alternative, later_packets, _ = run(policy, changed, truth, budget)
            labels, labeled_packets, _ = run(policy, raw, disguised, budget)
            assert decisions == labels and packets == labeled_packets
            assert [d for d in decisions if d[0] < cutoff] == [d for d in alternative if d[0] < cutoff]
            earlier = [p for p in packets if p.start_ms < cutoff]
            assert earlier == [p for p in later_packets if p.start_ms < cutoff]
            rows.append({"case": policy, "budget": budget.name,
                         "checks": len(decisions) + len(earlier), "charged_windows": windows,
                         "grants": sum(p.kind == "grant" for p in packets),
                         "responses": sum(p.kind == "response" for p in packets), "pass": True})
    assert sum(row["responses"] for row in rows if row["case"] == b.WITNESS) > 0
    return rows


def write_gate(out, name, rows):
    with (out / f"gate_{name}.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(dict.fromkeys(k for row in rows for k in row)))
        writer.writeheader()
        writer.writerows(rows)


def main():
    from run_v2_benchmark import CALIBRATION, RAW, read_calibration

    out = ROOT / "results/v2/gates"
    out.mkdir(parents=True, exist_ok=True)
    frozen, (rosters, thresholds, gains) = read_calibration(CALIBRATION, allow_diagnostic=True)
    locations = load_mote_locations(RAW / "mote_locs.txt")
    assert sorted(locations) == frozen["mote_ids_in_roster_order"]
    _, distances = r.topology(locations)
    observed = {i for i, mote in enumerate(sorted(locations))
                if str(mote) in frozen["commissioning_offsets_mC"]}
    counts = frozen["null_bets"]
    n, k1, k2 = (counts[key] for key in ("n", "k1", "k2"))
    expected_gains, tails, lhs = ew.gain_proposal(n, k1, k2)
    assert gains == expected_gains and str(lhs) == frozen["ville_lhs_q16"]
    assert tuple(map(str, tails)) == (counts["u1"], counts["u2"])
    assert all(sum(row[key] for row in counts["strata"]) == counts[key]
               for key in ("n", "k1", "k2"))
    all_pass = True
    with TemporaryDirectory(prefix="tais-v2-gates-") as temp:
        gates = (
            ("t1", lambda: phase3_t1(distances, rosters, observed, thresholds, gains)),
            ("t2", lambda: phase3_t2(n, k1, k2, frozen=frozen)),
            ("t3", lambda: phase3_t3(thresholds, gains)),
            ("t4", lambda: gate_t4(temp, thresholds, gains)),
        )
        for name, verify in gates:
            rows = verify()
            write_gate(out, name, rows)
            checks = sum(int(row.get("checks", 0)) for row in rows)
            passed = all(row["pass"] for row in rows)
            if name == "t2":
                assert passed == (frozen["gain_status"] == "qualified")
            all_pass &= passed
            print(f"{name.upper()} {'PASS' if passed else 'FAIL'} "
                  f"({len(rows)} {'row' if len(rows) == 1 else 'rows'}, {checks:,} checks)", flush=True)
    if not all_pass:
        raise SystemExit("Phase 3 theorem gates failed qualification")


if __name__ == "__main__":
    main()
