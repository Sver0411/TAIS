#!/usr/bin/env python3
"""Run the v2 extension suite on dev/tais-v2 using the frozen Phase 3 inputs."""

import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import csv
from dataclasses import asdict, dataclass
import json
from math import ceil, exp, gcd, log
import multiprocessing as mp
import os
from pathlib import Path
import platform
from random import Random
import re
from statistics import mean
import subprocess
import sys
from tempfile import TemporaryDirectory

import run_v2_benchmark as frozen
from benchmark_v2_reporting import div, summarize
from tais.witness import baselines as b, core, replay as r

import numpy as np

ROOT = frozen.ROOT
OUT = ROOT / "results/v2/extensions"
PREFIX_ARCHIVE = Path("/private/tmp/prefix_only_20040228_20040301.txt.gz")
TOOLCHAIN = Path("/Users/mac/.platformio/packages/toolchain-xtensa-esp-elf/bin")
C11 = ROOT / "src/tais/witness/c11"
TIGHT, MEDIUM, _ = r.BUDGETS
CLEAN, SINGLE, COHORT, RAMP, MIXED, CORRUPT = r.SCENARIOS
FULL = "Full (Witness-Sched)"
NO_FALLBACK = "w/o Outside-Footprint Fallback"
ROBUST = "Adaptive-Kalman-Robust"
SPACINGS = (45_000, 90_000, 120_000, 180_000)
KALMAN_SCENARIOS = (CLEAN, SINGLE, COHORT, RAMP, CORRUPT)
MULTIFAULT_POLICIES = (b.WITNESS, b.PASSIVE, b.WHITTLE, b.KALMAN, b.CONFORMAL, b.PCA)
STEP, STUCK, SUBCRIT, BOUNDARY, MODERATE, SPIKE = TAXONOMY = (
    "step_bias_3500", "stuck_at_ramp", "drift_2000_subcrit", "drift_2500_boundary",
    "drift_3000_moderate", "intermittent_spike_5000",
)
AMPLITUDES = {STEP: 3500, SUBCRIT: 2000, BOUNDARY: 2500, MODERATE: 3000}
SPIKE_TIMES = tuple(t * r.MINUTE for t in (75, 95, 115))
STUCK_DELTA = 2200
SPIKE_MAX_DELAY = 2 * r.MINUTE
HUBER_K = 2.5
FORGETTING = .98
KALMAN_QUANTILE = .99
KALMAN_FLOOR = 900


def require(condition, message):
    if not condition:
        raise ValueError(message)


def command(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, capture_output=True, **kwargs).stdout


def check_branch():
    branch = command("git", "-C", ROOT, "branch", "--show-current").strip()
    require(branch == "dev/tais-v2", f"Extensions require dev/tais-v2, current branch is {branch!r}")


class RobustKalman(b.SpatialKalman):
    """Huber-weighted innovations with time-scaled covariance inflation."""

    def __init__(self, models, threshold, scores=None):
        super().__init__(models)
        self.threshold = threshold
        self.scores = scores

    def advance(self, now):
        if now > self.time:
            self.cov *= exp(-log(FORGETTING) * (now - self.time) / r.ASSESS)
        super().advance(now)

    def observe(self, mote, value, sample, now, normal):
        self.advance(now)
        model = self.model
        h = model.latent[mote]
        bias = self.k + mote
        cross = self.cov[:, :self.k] @ h + self.cov[:, bias]
        measurement = (h @ cross[:self.k] + cross[bias] + model.noise[mote]
                       + (now - sample) * (model.bias_q[mote] + (h * h) @ model.latent_q))
        innovation = value - model.initial[mote] - h @ self.state[:self.k] - self.state[bias]
        huber_limit = HUBER_K * measurement ** .5
        weight = huber_limit / max(abs(innovation), huber_limit)
        self.state += cross * (weight * innovation / measurement)
        self.cov -= np.outer(cross, cross) * (weight / measurement)
        field = model.initial[mote] + h @ self.state[:self.k]
        posterior_sd = self.cov[bias, bias] ** .5
        magnitude = abs(self.state[bias])
        if self.scores is not None and sample >= r.WARMUP:
            self.scores.append(float(magnitude / posterior_sd))
        fault = magnitude >= max(KALMAN_FLOOR, self.threshold * posterior_sd)
        return core.Evaluation(core.Certificate.FAULT if fault else core.Certificate.HEALTHY,
                               physical_excursion=abs(field - normal) >= 1250)


@dataclass(frozen=True)
class Arm:
    budget: r.Budget
    policy: str
    options: tuple = ()

    def replay(self, raw, distances, models, truth, profile, point, key, triggers,
               calibration, robust_threshold, scores=None):
        replay = r.Replay(b.KALMAN if self.policy == ROBUST else self.policy, raw, distances,
                          models, truth, profile, self.budget, point, key, triggers,
                          keep_packets=False, calibration=calibration, **dict(self.options))
        if self.policy == ROBUST:
            replay.kalman = RobustKalman(models, robust_threshold, scores)
        return replay


def ablations(budget):
    arms = {
        FULL: Arm(budget, b.WITNESS),
        NO_FALLBACK: Arm(budget, b.WITNESS, (("outside_fallback", False),)),
    }
    if budget == MEDIUM:
        arms.update({
            "w/o Domino Peeling": Arm(budget, b.WITNESS, (("peel", False),)),
            "w/o Warmup Anchoring": Arm(budget, b.WITNESS, (("warmup_anchoring", False),)),
            "w/o Tier-2 Preemption": Arm(budget, b.WITNESS, (("tier2_preemption", False),)),
            "w/o Active Confirmation": Arm(budget, b.PASSIVE),
        })
    return arms


def spacing_arm(spacing):
    return Arm(MEDIUM, b.WITNESS) if spacing == core.BET_SPACING_MS else Arm(
        MEDIUM, b.WITNESS, (("bet_spacing_ms", spacing),
                            ("grant_cooldown_ms", max(r.GRANT_COOLDOWN_MS, spacing))))


def plan():
    arms = {scenario: dict.fromkeys((*ablations(MEDIUM).values(), *ablations(TIGHT).values()))
            for scenario in r.SCENARIOS}
    for scenario in (CLEAN, SINGLE, COHORT, RAMP):
        arms[scenario].update(dict.fromkeys(map(spacing_arm, SPACINGS)))
    for scenario in KALMAN_SCENARIOS:
        arms[scenario].update(dict.fromkeys(Arm(MEDIUM, policy) for policy in (b.KALMAN, ROBUST)))
    for scenario in TAXONOMY:
        arms[scenario] = dict.fromkeys(Arm(MEDIUM, policy) for policy in MULTIFAULT_POLICIES)
    return {scenario: tuple(items) for scenario, items in arms.items()}


def ramp_shape(delay):
    return max(0, min(delay, 50 * r.MINUTE, 115 * r.MINUTE - delay))


def target_order(xy, preferred):
    x0, y0 = xy[preferred]
    return sorted(range(len(xy)), key=lambda i: (
        i != preferred, (xy[i][0] - x0) ** 2 + (xy[i][1] - y0) ** 2, i))


def inject_stuck(raw, xy, preferred, start):
    xmin, xmax = min(x for x, _ in xy), max(x for x, _ in xy)
    injected, events, starts = [], {}, []
    for mote, (stream, (x, _)) in enumerate(zip(raw, xy, strict=True)):
        lag = 7 * r.MINUTE * (x - xmin) // (xmax - xmin)
        event_start = start - 15 * r.MINUTE + lag
        amplitude = 2600 + 400 * (x - xmin) // (xmax - xmin)
        crossing = event_start + (1800 * 50 * r.MINUTE + amplitude - 1) // amplitude
        events[mote] = crossing, event_start + 65 * r.MINUTE
        starts.append(event_start)
        ramped = tuple(y + amplitude * ramp_shape(t - event_start) // (50 * r.MINUTE)
                       for t, y in zip(stream.times, stream.values))
        injected.append(r.Raw(stream.times, ramped))
    for target in target_order(xy, preferred):
        stream, ramped, event_start = raw[target], injected[target].values, starts[target]
        freeze = bisect_left(stream.times, event_start)
        if not 0 < freeze < len(stream.times):
            continue
        stuck_value = stream.values[freeze - 1]
        errors = tuple(abs(stuck_value - value) for value in ramped[freeze:])
        onset = next((t for t, error in zip(stream.times[freeze:], errors)
                      if error >= STUCK_DELTA), None)
        if onset is not None and onset < events[target][1] and onset + r.DEADLINE < r.END:
            injected[target] = r.Raw(stream.times, ramped[:freeze] + (stuck_value,) * len(errors))
            return injected, r.Truth({target: onset}, events, None, event_start, r.END), {
                "target": target, "preferred_target": preferred, "material_onset_ms": onset,
                "stuck_peak_error_mC": max(errors),
            }
    raise ValueError(f"No eligible stuck target near {preferred} with a material sample and full follow-up")


def inject(raw, xy, centers, day, seed, scenario):
    """Reuse the frozen single-drift target, onset window and polarity draws."""
    rng = Random(r.seed_for("scenario-v2", day, seed))
    target = rng.choice(centers or tuple(range(len(raw))))
    start = r.WARMUP + (15 + rng.randrange(11)) * r.MINUTE
    polarity = rng.choice((-1, 1))
    duration = 45 * r.MINUTE
    if scenario == STUCK:
        return inject_stuck(raw, xy, target, start)

    altered = list(raw)
    metadata = {"target": target}
    if scenario == SPIKE:
        for candidate in target_order(xy, target):
            stream = raw[candidate]
            positions = tuple(bisect_left(stream.times, t) for t in SPIKE_TIMES)
            if all(i < len(stream.times) and stream.times[i] - t <= SPIKE_MAX_DELAY
                   for t, i in zip(SPIKE_TIMES, positions, strict=True)):
                break
        else:
            raise ValueError(f"Missing spike opportunities on {day}, seed {seed}")
        metadata["preferred_target"] = target
        target = metadata["target"] = candidate
        values = list(stream.values)
        for i in positions:
            values[i] += polarity * 5000
        truth = r.Truth({}, {}, None, SPIKE_TIMES[0], r.END)
        metadata["spike_stamps_ms"] = tuple(stream.times[i] for i in positions)
    else:
        stream = raw[target]
        amplitude = AMPLITUDES[scenario]
        ramp_ms = 0 if scenario == STEP else 10 * r.MINUTE
        end = start + duration
        onset = start + (core.DELTA_MC * ramp_ms + amplitude - 1) // amplitude
        material = {target: onset} if amplitude >= core.DELTA_MC else {}
        truth = r.Truth(material, {}, None, start, end)
        values = [y + polarity * (min(amplitude, (t - start) * amplitude // ramp_ms)
                                  if ramp_ms else amplitude) if start <= t < end else y
                  for t, y in zip(stream.times, stream.values)]
    altered[target] = r.Raw(stream.times, tuple(values))
    return altered, truth, metadata


def audited_run(arm, raw, distances, models, truth, profile, point, key, triggers,
                calibration, robust_threshold, scores=None):
    replay = arm.replay(raw, distances, models, truth, profile, point, key, triggers,
                        calibration, robust_threshold, scores)
    row, _ = replay.run()
    budget = arm.budget
    require(row["packet_audited"] == 1 and
            (row["cap_tx"], row["cap_bytes"], row["cap_aux_us"]) ==
            (budget.tx, budget.bytes, budget.aux_us) and
            all(row[field] <= cap for field, cap in (
                ("max_window_tx", budget.tx), ("max_window_bytes", budget.bytes),
                ("max_window_aux_us", budget.aux_us))),
            f"Equal-cap radio audit failed for {key}, {profile.run_id}, {arm}")
    row["budget_violations"] = 0
    row["protocol_version"] = 3
    row["deadline_censored_latency_min"] = div(row["deadline_censored_latency_sum_ms"],
                                               row["fault_total"] * r.MINUTE)
    row["first_latch_session_risk"] = div(row["first_latch_false_mote_sessions"],
                                          row["healthy_mote_sessions"])
    return row, replay


def setup(prefix_archive):
    calibration_json, calibration = frozen.read_calibration(frozen.CALIBRATION)
    archive_sha = frozen.digest(prefix_archive)
    require(archive_sha == calibration_json["prefix_archive_sha256"], "Prefix gzip differs from the frozen archive")
    prefix = frozen.load_prefix(prefix_archive)
    offsets = {int(mote): value for mote, value in calibration_json["commissioning_offsets_mC"].items()}
    xy, distances, models, rosters = frozen.fit_prefix(prefix, offsets)
    require(frozen.model_digests(models) == calibration_json["frozen_model_sha256"]
            and rosters == calibration[0], "Prefix models or rosters differ from the frozen calibration")

    traces = [profile for regime in frozen.load_e220_regimes(frozen.TRACES).values() for profile in regime]
    profiles = defaultdict(list)
    for profile in traces:
        profiles[int(profile.run_id.rsplit("seed", 1)[1])].append(profile)
    require(len(traces) == 24 and len({p.run_id for p in traces}) == 24
            and len(profiles) == 6 and all(len(p) == 4 for p in profiles.values()),
            "Expected the frozen six seeds and 24 unique hardware traces")
    point = frozen.OPERATING_POINT
    protocol = json.loads((frozen.OUT / "frozen_protocol.json").read_text())
    reconstructed = frozen.frozen_protocol(point, calibration_json, traces)
    reconstructed["source_sha256"] = protocol["source_sha256"]
    require(json.loads(json.dumps(reconstructed)) == protocol, "Frozen protocol or hardware provenance mismatch")
    require(calibration_json["bet_spacing_ms"] == core.BET_SPACING_MS == SPACINGS[0],
            "Spacing control must use the frozen bet spacing")
    for name in (str(frozen.TRACES.relative_to(ROOT)), str((frozen.RAW / "mote_locs.txt").relative_to(ROOT))):
        require(frozen.digest(ROOT / name) == protocol["source_sha256"][name], f"Frozen input changed: {name}")
    motes = sorted(prefix.locations)
    require(motes == calibration_json["mote_ids_in_roster_order"], "Frozen roster mote order mismatch")

    scores = []
    prefix_audits = []
    for day in frozen.PREFIX:
        raw = frozen.commission(r.raw_day(prefix.records[day], motes), offsets, motes)
        for scenario in (CLEAN, RAMP):
            values, truth = r.scenario(raw, xy, distances, models.cohort_centers,
                                       day, frozen.CALIBRATION_SEED, scenario)
            triggers = r.raw_triggers(values)
            for profile in profiles[frozen.CALIBRATION_SEED]:
                row, _ = audited_run(Arm(MEDIUM, ROBUST), values, distances, models, truth, profile,
                                     point, (day, frozen.CALIBRATION_SEED), triggers, calibration,
                                     2.1, scores)
                prefix_audits.append(row)
    require(scores and all(np.isfinite(scores)), "Robust Kalman prefix calibration produced invalid scores")
    rank = ceil(KALMAN_QUANTILE * len(scores))
    threshold = sorted(scores)[rank - 1]
    robust = {
        "huber_k_sigma": HUBER_K, "covariance_forgetting_factor_per_10min": FORGETTING,
        "prefix_nearest_rank_quantile": KALMAN_QUANTILE, "prefix_score_count": len(scores),
        "prefix_calibration_standardized_threshold": threshold, "prefix_collection_threshold": 2.1,
        "absolute_bias_floor_mC": KALMAN_FLOOR, "prefix_calibration_runs": len(prefix_audits),
        "prefix_budget_violations": sum(row["budget_violations"] for row in prefix_audits),
        "prefix_dates": frozen.PREFIX, "prefix_scenarios": (CLEAN, RAMP),
        "prefix_hardware_seed": frozen.CALIBRATION_SEED,
    }
    held = frozen.load_days(frozen.HELD)
    require(set(held.records) == set(frozen.HELD) and held.locations == prefix.locations,
            "Held-out observations or topology missing")
    by_day = {day: frozen.commission(r.raw_day(held.records[day], motes), offsets, motes)
              for day in frozen.HELD}
    return (by_day, xy, distances, models, point, calibration, dict(profiles), threshold), robust, archive_sha


def init_worker(*shared):
    global STATE
    STATE = shared


def worker(job):
    day, seed, scenario, arms = job
    by_day, xy, distances, models, point, calibration, profiles, threshold = STATE
    if scenario in TAXONOMY:
        raw, truth, injection = inject(by_day[day], xy, models.cohort_centers, day, seed, scenario)
    else:
        raw, truth = r.scenario(by_day[day], xy, distances, models.cohort_centers, day, seed, scenario)
        injection = {}
    triggers = r.raw_triggers(raw)
    rows = []
    for profile in profiles[seed]:
        identity = {"split": "held_out", "day": day, "hardware_seed": seed, "trace": profile.run_id,
                    "regime": profile.regime_id, "scenario": scenario}
        for arm in arms:
            row, replay = audited_run(arm, raw, distances, models, truth, profile, point, (day, seed),
                                      triggers, calibration, threshold)
            if scenario in TAXONOMY:
                target = injection["target"]
                first_fault = replay.results.first_fault_ms.get(target)
                row["target_fault_session"] = int(first_fault is not None)
                onset = truth.fault.get(target)
                if onset is not None:
                    row["target_observed_within_deadline"] = int(any(
                        p.delivered and p.mote == target and p.kind != "ack"
                        and onset <= p.sample_ms <= p.start_ms + r.OCCUPANCY <= onset + r.DEADLINE
                        for p in replay.ledger.packets))
                if scenario == SPIKE:
                    stamps = injection["spike_stamps_ms"]
                    received = [(p.sample_ms, p.start_ms + r.OCCUPANCY) for p in replay.ledger.packets
                                if p.delivered and p.mote == target and p.sample_ms in stamps
                                and p.kind != "ack"]
                    row["spike_samples_received"] = len({stamp for stamp, _ in received})
                    row["spike_run_received_sample"] = int(bool(received))
                    row["spike_target_false_latch"] = int(first_fault is not None)
                    row["spike_first_fault_on_spike_sample"] = int(any(first_fault == t for _, t in received))
                    row["spike_target_fault_after_first_spike"] = int(
                        first_fault is not None and first_fault >= stamps[0])
            rows.append((arm, {**identity, "policy": arm.policy, "budget": arm.budget.name, **row}))
    return scenario, rows, injection


def replay_held_out(shared, workers):
    profiles = shared[6]
    jobs = [(day, seed, scenario, arms) for scenario, arms in plan().items()
            for day in frozen.HELD for seed in profiles]
    groups = defaultdict(list)
    injections = defaultdict(list)
    with ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("spawn"),
                             initializer=init_worker, initargs=shared) as pool:
        for index, (scenario, rows, injection) in enumerate(pool.map(worker, jobs), 1):
            for arm, row in rows:
                groups[scenario, arm].append(row)
            if injection:
                injections[scenario].append(injection)
            if index % 48 == 0:
                print(f"Held-out blocks {index}/{len(jobs)}", flush=True)
    expected = {(day, profile.run_id) for day in frozen.HELD
                for traces in profiles.values() for profile in traces}
    require(len(expected) == 192, "The frozen held-out grid must contain 192 date/trace pairs")
    for key, rows in groups.items():
        require(len(rows) == 192 and {(row["day"], row["trace"]) for row in rows} == expected,
                f"Missing or duplicate held-out replay in {key}")
    return groups, injections


def csv_text(value):
    return "" if value is None else str(value)


def exact_reference(path, identity, expected):
    """Compare CSV values exactly, including blank fields and floating-point text."""
    unmatched = expected.copy()
    with path.open(newline="") as source:
        for reference in csv.DictReader(source):
            key = tuple(reference[field] for field in identity)
            if key not in unmatched:
                continue
            row = unmatched.pop(key)
            differences = {field: (value, csv_text(row.get(field))) for field, value in reference.items()
                           if value != csv_text(row.get(field))}
            require(not differences, f"{path.name} mismatch for {key}: {differences}")
    require(not unmatched, f"{path.name} missing {len(unmatched)} requested control rows")
    return len(expected)


def verify_frozen_controls(groups):
    run_key = ("split", "day", "hardware_seed", "trace", "scenario", "policy", "budget")
    summary_key = ("split", "budget", "scenario", "policy")
    runs, summaries = {}, {}
    for scenario in r.SCENARIOS:
        arms = [Arm(TIGHT, b.WITNESS), Arm(MEDIUM, b.WITNESS), Arm(MEDIUM, b.PASSIVE)]
        if scenario in KALMAN_SCENARIOS:
            arms.append(Arm(MEDIUM, b.KALMAN))
        for arm in arms:
            rows = groups[scenario, arm]
            for row in rows:
                runs[tuple(csv_text(row[field]) for field in run_key)] = row
            row = dict(split="held_out", budget=arm.budget.name, scenario=scenario, policy=arm.policy)
            row.update(summarize(rows))
            summaries[tuple(row[field] for field in summary_key)] = row
    return {
        "exact_per_run_rows": exact_reference(frozen.OUT / "runs.csv", run_key, runs),
        "exact_summary_rows": exact_reference(frozen.OUT / "summary.csv", summary_key, summaries),
        "controls": ("Witness-Sched Medium and Tight on six scenarios",
                     "Passive-Witness Medium on six scenarios",
                     "Spatial-Kalman-Active Medium on five scenarios"),
    }


def totals(rows):
    counts = Counter()
    for row in rows:
        counts.update({field: value for field, value in row.items() if isinstance(value, int)})
    return counts


def recall(g):
    return div(g["fault_hits"], g["fault_total"])


def latency(g):
    return div(g["deadline_censored_latency_sum_ms"], g["fault_total"] * r.MINUTE)


def risk(g):
    return div(g["first_latch_false_mote_sessions"], g["healthy_mote_sessions"])


def false_windows(g):
    return div(g["false_fault_windows"], g["healthy_windows"])


def ramp_false(g):
    return div(g["event_false"], g["event_healthy_total"])


def slope_pct(count, samples):
    return div(100 * count, samples)


def study_rows(groups, arms, scenarios):
    """Produce scenario rows and one count-weighted pooled row for each arm."""
    result = []
    for label, arm in arms.items():
        subsets = {s: groups[s, arm] for s in scenarios}
        for scenario, rows in (*subsets.items(), ("pooled", [r for rs in subsets.values() for r in rs])):
            selected = {s: totals(data) for s, data in subsets.items()
                        if scenario in (s, "pooled")}
            g = totals(rows)
            clean, ramp = selected.get(CLEAN, Counter()), selected.get(RAMP, Counter())
            result.append({
                "split": "held_out", "budget": arm.budget.name, "variant": label, "policy": arm.policy,
                "scenario": scenario, "runs": len(rows), "fault_hits": g["fault_hits"],
                "fault_total": g["fault_total"],
                **{field: recall(selected.get(s, Counter())) for field, s in (
                    ("single_recall", SINGLE), ("cohort_recall", COHORT), ("mixed_recall", MIXED),
                    ("corrupt_recall", CORRUPT))},
                "pooled_recall": recall(g) if scenario == "pooled" else None,
                "clean_false_fault": false_windows(clean), "ramp_false_fault": ramp_false(ramp),
                "ramp_false_fault_windows_rate": false_windows(ramp), "clean_session_risk": risk(clean),
                "censored_latency_min": latency(g),
                "strict_slope_pct": slope_pct(g["strict_slope_samples"], g["witness_samples"]),
                "outside_slope_pct": slope_pct(g["outside_slope_samples"], g["witness_samples"]),
                "slope_coverage_pct": slope_pct(g["strict_slope_samples"] + g["outside_slope_samples"],
                                                g["witness_samples"]),
                "local_only_pct": slope_pct(g["local_only_samples"], g["witness_samples"]),
                **{field: g[field] for field in (
                    "false_fault_windows", "healthy_windows", "first_latch_false_mote_sessions",
                    "healthy_mote_sessions", "event_false", "event_healthy_total",
                    "deadline_censored_latency_sum_ms", "witness_samples", "strict_slope_samples",
                    "outside_slope_samples", "local_only_samples", "budget_violations", "packet_audited")},
            })
    return result


def multifault_rows(groups, injections):
    result = []
    for scenario in TAXONOMY:
        for policy in MULTIFAULT_POLICIES:
            rows = groups[scenario, Arm(MEDIUM, policy)]
            g = totals(rows)
            n = len(rows)
            spike = scenario == SPIKE
            is_witness = policy in b.WITNESS_POLICIES
            result.append({
                "split": "held_out", "budget": MEDIUM.name, "scenario": scenario, "policy": policy,
                "runs": n, "injected_amplitude_mC": 5000 if spike else AMPLITUDES.get(scenario),
                "materiality_threshold_mC": STUCK_DELTA if scenario == STUCK else core.DELTA_MC,
                "timely_fault_recall": recall(g), "fault_hits": g["fault_hits"], "fault_total": g["fault_total"],
                "target_observed_within_deadline_runs": (
                    g["target_observed_within_deadline"] if g["fault_total"] else None),
                "censored_latency_min": latency(g), "healthy_false_fault_rate": false_windows(g),
                "healthy_false_fault_windows": g["false_fault_windows"], "healthy_windows": g["healthy_windows"],
                "healthy_session_risk": risk(g), "target_fault_session_rate": div(g["target_fault_session"], n),
                "spike_target_fault_session_rate": div(g["spike_target_false_latch"], n) if spike else None,
                "spike_false_latch_rate": div(g["spike_target_false_latch"], n) if spike and is_witness else None,
                "spike_target_fault_after_first_spike_rate": (
                    div(g["spike_target_fault_after_first_spike"], n) if spike else None),
                "spike_samples_received": g["spike_samples_received"] if spike else None,
                "spike_runs_with_received_sample": g["spike_run_received_sample"] if spike else None,
                "spike_first_fault_on_spike_sample_runs": g["spike_first_fault_on_spike_sample"] if spike else None,
                "spike_samples_injected": n * len(SPIKE_TIMES) if spike else None,
                "clean_false_fault_windows": g["false_fault_windows"] if not g["fault_total"] else None,
                "clean_false_fault": false_windows(g) if not g["fault_total"] else None,
                "stuck_min_peak_error_mC": (
                    min(item["stuck_peak_error_mC"] for item in injections[STUCK]) if scenario == STUCK else None),
                "budget_violations": g["budget_violations"], "packet_audited": g["packet_audited"],
            })
    return result


def spacing_rows(groups):
    result = []
    scenarios = (CLEAN, SINGLE, COHORT, RAMP)
    for spacing in SPACINGS:
        arm = spacing_arm(spacing)
        clean, single, cohort, ramp = (totals(groups[s, arm]) for s in scenarios)
        g = clean + single + cohort + ramp
        result.append({
            "analysis_type": "post_hoc_diagnostic_sensitivity", "split": "held_out",
            "budget": MEDIUM.name, "policy": b.WITNESS, "bet_spacing_ms": spacing,
            "grant_cooldown_ms": max(r.GRANT_COOLDOWN_MS, spacing), "runs_per_scenario": len(groups[CLEAN, arm]),
            "runs": g["packet_audited"], "clean_false_fault": false_windows(clean),
            "clean_session_risk": risk(clean), "ramp_false_fault": ramp_false(ramp),
            "ramp_false_fault_windows_rate": false_windows(ramp),
            "single_recall": recall(single), "cohort_recall": recall(cohort),
            "pooled_single_cohort_recall": recall(single + cohort),
            "single_censored_latency_min": latency(single), "cohort_censored_latency_min": latency(cohort),
            "grants_sent": g["grant"], "grants_returned": g["polls_returned"],
            "targets_resolved": g["poll_target_resolutions"],
            "budget_violations": g["budget_violations"],
        })
    return result


def host_timing(directory, thresholds, gains):
    from run_v2_theorem_gates import ew_cases

    require(platform.machine() == "arm64", "C11 latency requires an ARM64 host process")
    with (ROOT / "results/v2/gates/gate_t4.csv").open(newline="") as source:
        audited = next(row for row in csv.DictReader(source) if row["case"] == "phase3_ubsan_transition_parity")
    commands, expected, stats = ew_cases(thresholds, gains)
    require(len(expected) == int(audited["checks"]) == 27_518 and audited["pass"] == "True"
            and all(int(audited[k]) == n for k, n in stats.items()), "Frozen C11 parity workload mismatch")
    stream = "".join(" ".join(map(str, cmd)) + "\n" for cmd in commands)
    source = (C11 / "bench_witness.c").read_text()

    call = """            const ew_eval_t result = ew_evaluate(states, state_count, &rosters[mote], &config,
                                                mote, stamp, now, value, normal);
            ew_snapshot(&states[mote], result);"""
    timed = r"""            struct timespec begin, end;
            if (timing && clock_gettime(CLOCK_MONOTONIC, &begin) != 0) {
                return 3;
            }
            const ew_eval_t result = ew_evaluate(states, state_count, &rosters[mote], &config,
                                                mote, stamp, now, value, normal);
            if (timing) {
                if (clock_gettime(CLOCK_MONOTONIC, &end) != 0 || calls >= EW_TIMED_CALLS) {
                    return 3;
                }
                elapsed_ns[calls++] = (end.tv_sec - begin.tv_sec) * INT64_C(1000000000)
                                     + (end.tv_nsec - begin.tv_nsec);
            } else {
                ew_snapshot(&states[mote], result);
            }"""
    signature = "static int ew_replay(void)\n{"
    suffix = "    return 0;\n}\n\nstatic int ew_gains(void)"
    require(all(source.count(marker) == 1 for marker in (call, signature, suffix)),
            "C11 replay driver differs from expected timing instrumentation anchors")
    source = source.replace("#include <stdio.h>", "#include <stdio.h>\n#include <stdlib.h>", 1)
    source = source.replace(signature, signature + """
    const bool timing = getenv("TAIS_EXTENSIONS_TIMING") != NULL;
    static int64_t elapsed_ns[EW_TIMED_CALLS];
    size_t calls = 0;""")
    source = source.replace(call, timed).replace(suffix, r"""    if (timing) {
        if (calls != EW_TIMED_CALLS) {
            return 3;
        }
        for (size_t i = 0; i < calls; ++i) {
            printf("%" PRId64 "\n", elapsed_ns[i]);
        }
    }
""" + suffix)
    instrumented = directory / "timed_bench.c"
    instrumented.write_text(source)
    host_flags = ("-arch", "arm64", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror")
    obj, binary = directory / "host_witness.o", directory / "timed_bench"
    command("cc", *host_flags, "-c", C11 / "witness.c", "-o", obj)
    command("cc", *host_flags, "-DEW_TIMED_CALLS=27518", "-I", C11, instrumented, obj, "-o", binary)
    require("arm64" in command("file", "-b", binary), "Timing executable is not ARM64")
    env = os.environ.copy()
    env.pop("TAIS_EXTENSIONS_TIMING", None)
    verified = command(binary, "--ew-replay", input=stream, env=env)
    actual = [tuple(map(int, line.split())) for line in verified.splitlines()]
    require(actual == expected, "Instrumented C11 host driver failed transition parity")
    env["TAIS_EXTENSIONS_TIMING"] = "1"
    samples = sorted(map(int, command(binary, "--ew-replay", input=stream, env=env).splitlines()))
    require(len(samples) == len(expected) and samples[0] >= 0 and samples[-1] > 0, "Invalid host timing samples")
    return {
        "architecture": platform.machine(), "compiler": command("cc", "--version").splitlines()[0],
        "flags": host_flags, "timer": "clock_gettime(CLOCK_MONOTONIC)",
        "method": "One interval per ew_evaluate call. Parsing and timing output are outside each interval. "
                  "Includes clock instrumentation overhead. p99 uses nearest rank.",
        "transitions": len(samples), "parity_verified_transitions": len(actual),
        "transition_command_stream_sha256": frozen.sha256(stream.encode()).hexdigest(),
        "total_ns": sum(samples), "mean_us_per_call": mean(samples) / 1000,
        "p99_us": samples[ceil(.99 * len(samples)) - 1] / 1000,
        "min_ns": samples[0], "max_ns": samples[-1],
        "observed_interval_granularity_ns": gcd(*samples), "zero_duration_intervals": samples.count(0),
    }


def esp32_profile(directory, thresholds, gains):
    compiler = TOOLCHAIN / "xtensa-esp32s3-elf-gcc"
    version = command(compiler, "--version").splitlines()[0]
    require(command(compiler, "-dumpfullversion").strip() == "14.2.0", "Expected ESP32-S3 GCC 14.2.0")
    flags = ("-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-mlongcalls", "-fstack-usage")
    obj = directory / "witness.o"
    command(compiler, *flags, "-c", C11 / "witness.c", "-o", obj)

    def binutil(tool, *args):
        return command(TOOLCHAIN / f"xtensa-esp-elf-{tool}", *args)

    header = binutil("readelf", "-h", obj)
    require("ELF32" in header and "Xtensa" in header and "little endian" in header, "Unexpected target ELF ABI")
    sections = {name: int(size) for name, size in re.findall(r"(?m)^(\.\S+)\s+(\d+)\s+\d+\s*$",
                                                            binutil("size", "-A", obj))}
    require(all(key in sections for key in (".text", ".data", ".bss")), "Required target object sections missing")
    berkeley = dict(zip(("text", "data", "bss"), map(int, binutil("size", obj).splitlines()[1].split()[:3])))
    stack_usage = {}
    for line in obj.with_suffix(".su").read_text().splitlines():
        location, size, qualifier = line.split("\t")
        filename, source_line, column, name = location.rsplit(":", 3)
        stack_usage[name] = {"bytes": int(size), "qualifier": qualifier, "line": int(source_line)}
    require({"ew_evaluate", "ew_panel"} <= stack_usage.keys(), "Missing C11 stack frames")
    symbols = binutil("nm", "-S", obj)
    allocators = ("malloc", "calloc", "realloc", "reallocarray", "free", "aligned_alloc", "posix_memalign",
                  "memalign", "valloc", "pvalloc", "strdup", "strndup", "sbrk")
    allocators = "|".join(allocators)
    heap_symbols = re.findall(rf"(?m)\b(?:_{{0,2}}(?:{allocators})(?:_r)?)(?:@\S+)?$", symbols)
    require(not heap_symbols, f"Unexpected target heap references: {heap_symbols}")
    start, size = (int(field, 16) for field in re.search(
        r"(?m)^([0-9a-f]+) ([0-9a-f]+) T ew_evaluate$", symbols).groups())
    disassembly = binutil("objdump", "-d", "-z", "--disassemble=ew_evaluate", obj)
    instruction_rows = re.findall(r"(?m)^\s*([0-9a-f]+):\s+([0-9a-f]+)\s+([a-z][a-z0-9_.]*)\b", disassembly)
    instructions = [(int(addr, 16), op) for addr, op, _ in instruction_rows]
    require(instructions and instructions[0][0] == start
            and all(start <= addr < start + size for addr, _ in instructions)
            and len({addr for addr, _ in instructions}) == len(instructions),
            "Xtensa ew_evaluate instruction range mismatch")

    abi_types = ("tais_witness_node_t", "ew_gateway_t", "ew_roster_t", "ew_config_t")
    probe = directory / "abi_sizes.c"
    probe.write_text('#include "witness.h"\n'
                     '_Static_assert(sizeof(void *) == 4 && sizeof(size_t) == 4, "expected 32-bit ABI");\n'
                     + "".join(f"const unsigned char abi_{name}[sizeof({name})] = {{1}};\n" for name in abi_types))
    abi_obj = directory / "abi_sizes.o"
    command(compiler, *flags, "-I", C11, "-c", probe, "-o", abi_obj)
    abi_symbols = binutil("nm", "-S", "--defined-only", abi_obj)
    abi_sizes = {name: int(size, 16) for size, name in re.findall(
        r"(?m)^[0-9a-f]+ ([0-9a-f]+) R abi_(\w+)$", abi_symbols)}
    require(set(abi_sizes) == set(abi_types) and all(abi_sizes.values()), "Incomplete 32-bit ABI sizes")
    return {
        "target": "ESP32-S3 Xtensa LX7", "compiler": str(compiler), "compiler_version": version,
        "compiler_flags": flags, "elf_class": "ELF32", "elf_machine": "Xtensa", "pointer_bytes": 4,
        "size_t_bytes": 4, "abi_struct_sizes_bytes": abi_sizes, "object_section_sizes_bytes": sections,
        "size_berkeley_totals_bytes": berkeley, "function_stack_usage": stack_usage,
        "heap_symbols": heap_symbols, "heap_symbol_count": len(heap_symbols),
        "ew_evaluate_static_instruction_count": len(instructions), "ew_evaluate_symbol_size_bytes": size,
        "ew_evaluate_decoded_instruction_bytes": sum(len(op) // 2 for _, op in instructions),
        "arm64_host_timing": host_timing(directory, thresholds, gains),
    }


def injection_metadata(injections):
    stuck = injections[STUCK]
    spikes = injections[SPIKE]
    return {
        "all_taxonomy_scenarios_use_original_raw_sample_timestamps": True,
        "seeding": "The first three frozen single-drift PRNG draws set the preferred target, "
                   "nominal fault start and polarity. The start is 75–85 minutes into the session.",
        "step_and_drift_duration_min": 45,
        "step_material_onset": "Nominal fault start, where the injected bias steps to ±3500 mC.",
        "drift_material_onset": "First millisecond when the integer 10-minute injected linear drift "
                               "reaches an absolute bias of 2500 mC. The 2000 mC condition has empty fault truth.",
        "stuck_at_ramp": {
            "ramp_mC_west_to_east": [2600, 3000],
            "ramp_rise_min": 50, "ramp_hold_min": 15, "ramp_fade_min": 50, "travel_min": 7,
            "freeze_at": "Local ramp start, at the last pre-ramp reading, through the session end.",
            "materiality_mC": STUCK_DELTA,
            "material_onset": "First raw sample at/after freeze with absolute difference >=2200 mC "
                              "between the frozen reading and the original reading plus traveling ramp.",
            "preferred_target_rule": "Use the seeded target if the crossing occurs before the ramp hold ends "
                                     "and allows a full 15-minute deadline. Otherwise select the closest "
                                     "eligible mote by map distance and then mote ID.",
            "date_seed_pairs": len(stuck),
            "substituted_date_seed_pairs": sum(i["target"] != i["preferred_target"] for i in stuck),
            "material_date_seed_pairs": len(stuck),
            "min_peak_counterfactual_error_mC": min(i["stuck_peak_error_mC"] for i in stuck),
            "actual_onset_ms_range": [min(i["material_onset_ms"] for i in stuck),
                                      max(i["material_onset_ms"] for i in stuck)],
        },
        "intermittent_spike_5000": {
            "nominal_minutes": [t // r.MINUTE for t in SPIKE_TIMES],
            "sample_selection": "First original sample at or after each nominal time; one sample per spike; "
                                "same seeded polarity for a given date/seed pair. If the seeded target "
                                "has no sample within two minutes of any nominal time, select the closest "
                                "eligible mote by map distance and then mote ID.",
            "date_seed_pairs": len(spikes),
            "substituted_date_seed_pairs": sum(i["target"] != i["preferred_target"] for i in spikes),
            "maximum_observed_delay_ms": max(stamp - target for i in spikes
                                             for stamp, target in zip(i["spike_stamps_ms"], SPIKE_TIMES)),
            "persistent_fault_truth": {},
            "false_latch_definition": "Fraction of all 192 runs in which the healthy spiked target first "
                                      "receives a FAULT certificate during scoring. Only witness-family "
                                      "policies latch internally. The target FAULT session rate covers all policies.",
        },
    }


def summary_report(tables, profile, verification, audit, metadata, robust):
    def pct(value):
        return f"{100 * value:.2f}%"

    def find(filename, field, value):
        return next(row for row in tables[filename] if row["scenario"] == "pooled" and row[field] == value)

    timing = profile["arm64_host_timing"]
    section = profile["object_section_sizes_bytes"]
    tight_full = find("ablation_tight_fallback.csv", "variant", FULL)
    tight_off = find("ablation_tight_fallback.csv", "variant", NO_FALLBACK)
    spike = next(row for row in tables["multifault_medium.csv"]
                 if row["scenario"] == SPIKE and row["policy"] == b.WITNESS)
    lines = [
        "# TAIS v2 extensions",
        "",
        f"March 2–9, 2004 × 24 frozen E220 traces yielded 192 runs per scenario and arm. "
        f"The packet ledger was independently reconstructed for all {audit['held_out_runs']:,} "
        f"unique held-out replays and {audit['prefix_calibration_runs']} prefix replays. "
        f"Budget violations totaled {audit['budget_violations']}.",
        "",
        f"Every field matched in {verification['exact_per_run_rows']:,} frozen control runs "
        f"and {verification['exact_summary_rows']} frozen summary rows.",
        "",
        "## Ablations",
        "",
        "| Medium variant | Pooled recall | Clean false-fault windows | Clean session risk | Slope coverage |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for row in tables["ablation_medium.csv"]:
        if row["scenario"] == "pooled":
            lines.append(f"| {row['variant']} | {pct(row['pooled_recall'])} | {pct(row['clean_false_fault'])} | "
                         f"{pct(row['clean_session_risk'])} | {row['slope_coverage_pct']:.2f}% |")
    lines += [
        "",
        f"At Tight, enabling the outside-footprint fallback changed pooled recall from "
        f"{pct(tight_off['pooled_recall'])} to {pct(tight_full['pooled_recall'])} "
        f"({100 * (tight_full['pooled_recall'] - tight_off['pooled_recall']):+.2f} pp) and slope coverage "
        f"from {tight_off['slope_coverage_pct']:.2f}% to {tight_full['slope_coverage_pct']:.2f}% "
        f"({tight_full['slope_coverage_pct'] - tight_off['slope_coverage_pct']:+.2f} pp). "
        f"The fallback uses previously received samples and adds zero bytes to each frame.",
        "",
        "## Fault taxonomy",
        "",
        "| Medium policy | Step ±3.5°C | Stuck at ramp | Drift ±2.5°C | Drift ±3.0°C | Spike target FAULT sessions |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    taxonomy = {(row["scenario"], row["policy"]): row for row in tables["multifault_medium.csv"]}
    for policy in MULTIFAULT_POLICIES:
        recalls = [pct(taxonomy[s, policy]["timely_fault_recall"]) for s in (STEP, STUCK, BOUNDARY, MODERATE)]
        rate = pct(taxonomy[SPIKE, policy]["spike_target_fault_session_rate"])
        lines.append(f"| {policy} | {' | '.join(recalls)} | {rate} |")
    subcrit = taxonomy[SUBCRIT, b.WITNESS]
    lines += [
        "",
        f"The 2.0°C drift is below the frozen 2.5°C materiality threshold. "
        f"Witness-Sched issued a target FAULT in {pct(subcrit['target_fault_session_rate'])} of those sessions. "
        f"The stuck-at ramp used a 2.6–3.0°C traveling excursion and a 2.2°C sample-level crossing. "
        f"Every stuck run had a material onset and a full 15-minute follow-up. "
        f"The target-selection rule substituted "
        f"{metadata[STUCK]['substituted_date_seed_pairs']} of 48 date/seed placements for stuck-at and "
        f"{metadata[SPIKE]['substituted_date_seed_pairs']} of 48 for spikes.",
        "",
        f"Witness-Sched latched the healthy spike target in {pct(spike['spike_false_latch_rate'])} of runs. "
        f"It received {spike['spike_samples_received']} of {spike['spike_samples_injected']} injected samples "
        f"across {spike['spike_runs_with_received_sample']} runs, with "
        f"{spike['spike_first_fault_on_spike_sample_runs']} first latches on a received spike sample. "
        f"Across all healthy motes the spike arm had {spike['clean_false_fault_windows']:,} false-fault "
        f"windows of {spike['healthy_windows']:,} ({pct(spike['clean_false_fault'])}).",
        "",
        f"All six policies had zero timely stuck-at detections. Witness-Sched received a post-onset "
        f"target sample within the deadline in {taxonomy[STUCK, b.WITNESS]['target_observed_within_deadline_runs']} "
        f"of {taxonomy[STUCK, b.WITNESS]['runs']} runs.",
        "",
        "## Post-hoc bet spacing",
        "",
        "| Bet spacing | Pooled single/cohort recall | Clean false-fault windows | Clean session risk | Grants sent |",
        "| ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in tables["bet_spacing_sensitivity.csv"]:
        lines.append(f"| {row['bet_spacing_ms'] // 1000} s | {pct(row['pooled_single_cohort_recall'])} | "
                     f"{pct(row['clean_false_fault'])} | {pct(row['clean_session_risk'])} | {row['grants_sent']:,} |")
    lines += [
        "",
        "## Adaptive robust Kalman",
        "",
        f"The robust arm used a {robust['huber_k_sigma']}σ Huber limit, a "
        f"{robust['covariance_forgetting_factor_per_10min']} covariance forgetting factor per 10 minutes, "
        f"and a standardized posterior-bias threshold of {robust['prefix_calibration_standardized_threshold']:.4f} "
        f"from {robust['prefix_score_count']:,} prefix scores.",
        "",
        "| Medium policy | Pooled recall | Clean false-fault windows | Ramp false-fault sessions | Clean session risk |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for row in tables["robust_kalman_check.csv"]:
        if row["scenario"] == "pooled":
            lines.append(f"| {row['policy']} | {pct(row['pooled_recall'])} | {pct(row['clean_false_fault'])} | "
                         f"{pct(row['ramp_false_fault'])} | {pct(row['clean_session_risk'])} |")
    lines += [
        "",
        "## ESP32-S3 and ARM64 profile",
        "",
        f"Xtensa GCC 14.2.0 emitted {section['.text']:,} bytes of .text, {section['.data']} bytes of .data, "
        f"and {section['.bss']} bytes of .bss, with {profile['heap_symbol_count']} heap symbols. "
        f"ew_evaluate compiled to {profile['ew_evaluate_static_instruction_count']} static instructions. "
        f"The reported stack frames are {profile['function_stack_usage']['ew_evaluate']['bytes']:,} bytes for "
        f"ew_evaluate and {profile['function_stack_usage']['ew_panel']['bytes']} bytes for ew_panel.",
        "",
        f"ARM64 host timing over {timing['transitions']:,} parity-verified calls measured "
        f"{timing['mean_us_per_call']:.3f} µs/call and {timing['p99_us']:.3f} µs p99. "
        f"The observed timing increment was {timing['observed_interval_granularity_ns']:,} ns. "
        f"The measurement includes timer overhead and varies with host load.",
        "",
    ]
    return "\n".join(lines)


def protected_digests():
    root = OUT.parent
    return {str(path.relative_to(ROOT)): frozen.digest(path)
            for directory in ("benchmark", "feasibility", "gates")
            for path in sorted((root / directory).rglob("*")) if path.is_file()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix-archive", type=Path, default=PREFIX_ARCHIVE,
                        help="Original three-day gzip, checked byte-for-byte against the frozen SHA-256")
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()
    require(args.workers > 0 and sys.flags.optimize == 0, "Use positive workers and enable Python audit assertions")
    check_branch()
    require(OUT.resolve() == OUT, "Extensions output directory must resolve inside the repository")
    OUT.mkdir(parents=True, exist_ok=True)
    protected = protected_digests()
    benchmark_manifest = json.loads((frozen.OUT / "manifest.json").read_text())
    for file in ("runs.csv", "summary.csv"):
        require(protected[f"results/v2/benchmark/{file}"] == benchmark_manifest["artifact_sha256"][f"benchmark/{file}"],
                f"Published benchmark artifact digest mismatch for {file}")
    shared, robust, archive_sha = setup(args.prefix_archive)
    print(f"Frozen inputs verified. Replaying with {args.workers} worker processes.", flush=True)
    groups, injections = replay_held_out(shared, args.workers)
    verification = verify_frozen_controls(groups)
    print(f"Matched {verification['exact_summary_rows']} frozen summary rows. Measuring C11 on ARM64.", flush=True)
    tables = {
        "ablation_medium.csv": study_rows(groups, ablations(MEDIUM), r.SCENARIOS),
        "ablation_tight_fallback.csv": study_rows(groups, ablations(TIGHT), r.SCENARIOS),
        "multifault_medium.csv": multifault_rows(groups, injections),
        "bet_spacing_sensitivity.csv": spacing_rows(groups),
        "robust_kalman_check.csv": study_rows(groups, {p: Arm(MEDIUM, p) for p in (b.WITNESS, b.KALMAN, ROBUST)},
                                              KALMAN_SCENARIOS),
    }
    all_rows = [row for rows in groups.values() for row in rows]
    audit = {
        "method": "Replay ledger assertions plus per-packet reconstruction of occupancy, TX, bytes, auxiliary "
                  "airtime, trace offsets, ACKs, retries and grant lineage. Rejected admissions are counted "
                  "separately from violations. An audit failure aborts the suite.",
        "held_out_runs": len(all_rows), "prefix_calibration_runs": robust["prefix_calibration_runs"],
        "held_out_unique_runs_by_budget": dict(Counter(row["budget"] for row in all_rows)),
        "budget_violations": sum(row["budget_violations"] for row in all_rows) + robust["prefix_budget_violations"],
    }
    require(sum(row["packet_audited"] for row in all_rows) == len(all_rows) and not audit["budget_violations"],
            "Unverified extension replay")
    metadata = injection_metadata(injections)
    with TemporaryDirectory(prefix=".stage-", dir=OUT) as workdir:
        stage = Path(workdir)
        _, thresholds, gains = shared[5]
        profile = esp32_profile(stage, thresholds, gains)
        for name, rows in tables.items():
            frozen.write_csv(stage / name, rows)
        frozen.write_json(stage / "esp32s3_profile.json", profile)
        report = stage / "EXTENSIONS_SUMMARY.md"
        report.write_text(summary_report(tables, profile, verification, audit, metadata, robust), encoding="utf-8")
        artifacts = [*tables, "esp32s3_profile.json", report.name]
        manifest = {
            "schema_version": 1, "branch": "dev/tais-v2", "base_commit": command("git", "-C", ROOT, "rev-parse", "HEAD").strip(),
            "held_out_dates": frozen.HELD, "traces_per_date": 24, "runs_per_scenario_arm": 192,
            "budgets": [asdict(TIGHT), asdict(MEDIUM)], "budget_window_ms": r.WINDOW,
            "python": str(Path(sys.executable)), "workers": args.workers,
            "prefix_archive_sha256": archive_sha, "raw_archive_sha256": frozen.digest(frozen.RAW / "data.txt.gz"),
            "source_sha256": {name: frozen.digest(ROOT / name) for name in (
                "scripts/run_v2_extensions.py", "src/tais/witness/core.py", "src/tais/witness/replay.py",
                "src/tais/witness/baselines.py", "src/tais/witness/c11/bench_witness.c",
                "src/tais/witness/c11/witness.c", "src/tais/witness/c11/witness.h")},
            "protected_inputs_sha256": protected,
            "frozen_control_verification": verification, "radio_audit": audit,
            "fault_taxonomy": metadata, "robust_kalman": robust,
            "metric_definitions": {
                "pooled_recall": "Total timely fault hits / total materially faulty mote sessions.",
                "corrupt_recall": "Recall pooled over the primary drifting and corrupted reference motes.",
                "censored_latency_min": "Per-material-fault mean over detection latency and 15 minutes for misses.",
                "clean_false_fault": "Clean false-fault mote-windows / clean healthy mote-windows.",
                "clean_session_risk": "Healthy motes with at least one issued FAULT / healthy mote sessions.",
                "ramp_false_fault": "Frozen headline metric: healthy motes receiving FAULT during the event "
                                    "divided by healthy event mote sessions. The window rate is also emitted.",
                "slope_percentages": "Percent of scored witness samples. Slope coverage sums the strict and "
                                     "outside panel shares. Local-only requires NEAR-9 without a slope panel.",
                "missing_values": "Blank CSV cells indicate undefined or inapplicable metrics.",
            },
            "artifact_sha256": {name: frozen.digest(stage / name) for name in artifacts},
        }
        frozen.write_json(stage / "manifest.json", manifest)
        check_branch()
        require(protected == protected_digests(), "Frozen result files changed during replay")
        for file in (*artifacts, "manifest.json"):
            (stage / file).replace(OUT / file)
    print(f"Wrote {len(artifacts) + 1} artifacts to {OUT} after auditing {len(all_rows):,} held-out runs.", flush=True)


if __name__ == "__main__":
    main()
