#!/usr/bin/env python3
"""Freeze the v2 protocol on the calibration prefix and replay paired E220 traces."""
import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import csv
from dataclasses import asdict
from gzip import open as gzip_open
from hashlib import sha256
import json
import multiprocessing as mp
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

# Keep each replay worker single-threaded when NumPy delegates BLAS operations.
for variable in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[variable] = "1"

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tais.closed_loop.trace_link import load_e220_regimes
from tais.real_data.intel_berkeley import load_intel_berkeley
from tais.witness import baselines as b, replay as r
from tais.witness.core import (
    ALARM_Q16, BET_SPACING_MS, BINS, FLOOR_THRESHOLDS, Q16,
    EWRoster, build_rosters, freeze_thresholds, funded_strong_capitals, gain_proposal,
)
from run_v2_prefix_feasibility import OPERATING_POINT, commissioned_streams

PREFIX = ("2004-02-28", "2004-02-29", "2004-03-01")
HELD = tuple(f"2004-03-{day:02}" for day in range(2, 10))
BLIND = ("2004-03-10", "2004-03-11")
RAW = ROOT / "data/raw/intel_berkeley"
OUT = ROOT / "results/v2/benchmark"
FIGURES = ROOT / "results/v2/figures"
FEASIBILITY = ROOT / "results/v2/feasibility"
CALIBRATION = FEASIBILITY / "phase3_calibration.json"
CALIBRATION_RULE = "materiality-bounded-q975-q99-ville24"
NULL_SCENARIOS = ("clean_background", "common_env_ramp")
CALIBRATION_SEED = 31
TRACES = ROOT / "configs/e220_hardware_traces.json"
BOOTSTRAPS = 5000


def write_json(path, value):
    content = json.dumps(value, indent=2, allow_nan=False) + "\n"
    with NamedTemporaryFile("w", dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(content)
            stream.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def write_csv(path, rows):
    names = list(dict.fromkeys(k for row in rows for k in row))
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=names)
        writer.writeheader()
        writer.writerows(rows)


def load_days(days):
    return load_intel_berkeley(RAW / "data.txt.gz", RAW / "mote_locs.txt", set(days))


def load_prefix(archive):
    if archive.resolve() == (RAW / "data.txt.gz").resolve():
        raise ValueError("Calibration requires a separate three-day prefix-only archive")
    with gzip_open(archive, "rt", encoding="ascii") as source:
        if any(line.strip() and line[:10] not in PREFIX for line in source):
            raise ValueError("Calibration archive contains a date outside the prefix")
    dataset = load_intel_berkeley(archive, RAW / "mote_locs.txt", set(PREFIX))
    if set(dataset.records) != set(PREFIX):
        raise ValueError("Expected all three calibration dates")
    return dataset


def digest_json(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def read_calibration(path, *, allow_diagnostic=False):
    frozen = json.loads(path.read_text())
    if tuple(frozen["prefix_dates"]) != PREFIX or frozen["phase"] != 3:
        raise ValueError("Expected Phase 3 calibration on the declared three-day prefix")
    if frozen.get("calibration_rule") != CALIBRATION_RULE:
        raise ValueError("Recalibrate with the materiality-bounded prefix rule")
    if frozen["gain_status"] != "qualified" and not allow_diagnostic:
        raise ValueError("Prefix diagnostic gains failed qualification")
    for key in ("rosters", "thresholds_mC", "gains_q16"):
        if digest_json(frozen[key]) != frozen["sha256"][key]:
            raise ValueError(f"Frozen calibration digest mismatch: {key}")
    rosters = tuple(EWRoster(tuple(row["sep"]), tuple(row["near"]), tuple(row["mu"]))
                    for row in frozen["rosters"])
    thresholds = tuple(tuple(frozen["thresholds_mC"][name]) for name in BINS)
    return frozen, (rosters, thresholds, tuple(frozen["gains_q16"]))


def commission(raw, offsets, motes):
    return [r.Raw(series.times, tuple(value - offsets.get(i, 0) for value in series.values))
            for i, series in zip(motes, raw)]


def fit_prefix(dataset, offsets):
    if not set(dataset.records) <= set(PREFIX):
        raise ValueError("Calibration received observations outside the prefix")
    motes = sorted(dataset.locations)
    xy, distances = r.topology(dataset.locations)
    streams = {}
    day_ms = 24 * 60 * r.MINUTE
    for i, mote in enumerate(motes):
        rows = [(d * day_ms + round(sec * 1000), round(temp * 1000) - offsets.get(mote, 0))
                for d, day in enumerate(PREFIX)
                for sec, temp, _ in dataset.records.get(day, {}).get(mote, ())]
        if rows:
            streams[i] = tuple(zip(*rows))
    models = b.fit_models(streams, distances, len(PREFIX) * day_ms, r.SESSION_START, r.END)
    rosters = build_rosters(distances, streams.keys(), models.pair_offsets_mC)
    return xy, distances, models, rosters


def model_digests(models):
    return {name: digest_json(value.tolist() if isinstance(value, np.ndarray) else value)
            for name, value in vars(models).items()}


def evaluate(method, raw, distances, models, truth, profile, budget, point, key, triggers,
             calibration, **options):
    row, _ = r.Replay(method, raw, distances, models, truth, profile, budget, point, key, triggers,
                      keep_packets=False, calibration=calibration, **options).run()
    row["protocol_version"] = 3
    total = row["fault_total"]
    row["deadline_censored_latency_min"] = (
        row["deadline_censored_latency_sum_ms"] / (total * r.MINUTE) if total else None)
    row["first_latch_session_risk"] = (
        row["first_latch_false_mote_sessions"] / row["healthy_mote_sessions"]
        if row["healthy_mote_sessions"] else None)
    return row


def calibration_worker(job):
    day, profile, name, pass_name, calibration = job
    raw_by_day, xy, distances, models, point, _ = STATE
    raw, truth = r.scenario(raw_by_day[day], xy, distances, models.cohort_centers,
                            day, CALIBRATION_SEED, name)
    triggers = r.raw_triggers(raw)
    pools = [[] for _ in BINS]
    rows = []
    for budget in r.BUDGETS:
        for policy in b.POLICIES:
            if policy not in b.WITNESS_POLICIES or policy == b.ORACLE:
                continue
            row = evaluate(policy, raw, distances, models, truth, profile, budget, point,
                           (day, CALIBRATION_SEED), triggers, calibration,
                           shadow=pass_name == "thresholds",
                           residuals=pools if pass_name == "thresholds" else None)
            rows.append({"day": day, "scenario": name, "budget": budget.name, "policy": policy,
                         "trace": profile.run_id, **row})
    return pools, rows


def parallel_map(fn, jobs, shared, workers):
    if workers == 1:
        init_worker(*shared)
        yield from map(fn, jobs)
        return
    with ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("spawn"),
                             initializer=init_worker, initargs=shared) as pool:
        yield from pool.map(fn, jobs)


def calibrate_prefix(archive, shared, rosters, offsets, motes, workers):
    _, _, _, models, _, profiles = shared
    if any(mu is not None and not -32768 < mu <= 32767 for roster in rosters for mu in roster.mu):
        raise ValueError("Commissioned pair offset does not fit the C11 roster")
    neutral = (Q16 // 2,) * 3
    calibration = rosters, FLOOR_THRESHOLDS, neutral
    jobs = [(day, profile, name) for day in PREFIX for profile in profiles[CALIBRATION_SEED]
            for name in NULL_SCENARIOS]

    def run(pass_name, params):
        return parallel_map(calibration_worker, ((*job, pass_name, params) for job in jobs),
                            shared, workers)

    def collect(params):
        pools = [[] for _ in BINS]
        for residuals, _ in run("thresholds", params):
            for pool, values in zip(pools, residuals):
                pool.extend(values)
        return pools

    temporal, temporal_stats = freeze_thresholds(collect(calibration))
    local, local_stats = freeze_thresholds(collect((rosters, temporal, neutral)))
    thresholds = temporal[:3] + local[3:]
    stats = temporal_stats[:3] + local_stats[3:]
    strata = []
    count_fields = ("witness_bets", "witness_bets_ge1", "witness_bets_ge2")
    for _, rows in run("gains", (rosters, thresholds, neutral)):
        for row in rows:
            n, k1, k2 = (row[key] for key in count_fields)
            strata.append({key: row[key] for key in ("day", "scenario", "budget", "policy", "trace")}
                          | {"n": n, "k1": k1, "k2": k2, "u1": f"{k1 + 1}/{n + 1}",
                             "u2": f"{k2 + 1}/{n + 1}"})
    n, k1, k2 = (sum(row[key] for row in strata) for key in ("n", "k1", "k2"))
    print(f"Prefix null bets n={n} k1={k1} k2={k2}", flush=True)
    gains, tails, ville = gain_proposal(n, k1, k2)
    first, second = funded_strong_capitals(gains[2])
    qualified = ville <= Q16 and first < ALARM_Q16 <= second
    max_strong_gain = Q16 // tails[1]
    payload = {"rosters": [asdict(roster) for roster in rosters],
               "thresholds_mC": dict(zip(BINS, thresholds)), "gains_q16": gains}
    frozen = {
        "phase": 3, "calibration_rule": CALIBRATION_RULE,
        "gain_status": "qualified" if qualified else "diagnostic",
        "prefix_dates": PREFIX, "prefix_archive_sha256": digest(archive),
        "mote_ids_in_roster_order": motes,
        "commissioning_offsets_mC": offsets, "frozen_model_sha256": model_digests(models),
        "null_scenarios": NULL_SCENARIOS, "hardware_seed": CALIBRATION_SEED,
        "residual_policy": "Shadow rings on five radio acquisition arms across all three budgets; "
                           "freeze temporal thresholds before collecting final local residuals",
        "null_bet_policy": "Live ring and peeling with gain 0.5 at all tiers to collect eligible bets "
                           "before any latch; stratified by date, arm, budget, scenario and trace",
        "empty_residual_bin_policy": "Use materiality floors; empirical quantiles are null",
        "bet_spacing_ms": BET_SPACING_MS,
        "quantiles": dict(zip(BINS, stats)),
        "null_bets": {"n": n, "k1": k1, "k2": k2,
                      "u1": str(tails[0]), "u2": str(tails[1]), "strata": strata},
        "funded_confirmation": {"one_strong_q16": first,
                                "two_strong_q16_before_cap": second,
                                "alarm_q16": ALARM_Q16,
                                "ville_max_strong_gain_q16": max_strong_gain,
                                "two_strong_q16_at_ville_max": funded_strong_capitals(max_strong_gain)[1]},
        "ville_lhs_q16": str(ville),
        "sha256": {key: digest_json(value) for key, value in payload.items()}, **payload,
    }
    return frozen, (rosters, thresholds, gains)


def prefix_sanity(shared, calibration, workers, *, gain_status):
    by_day, xy, distances, models, point, profiles = shared
    state = by_day, xy, distances, models, (point, calibration), profiles
    jobs = [("prefix", PREFIX[-1], seed, name) for seed in profiles for name in r.SCENARIOS]
    rows = [row for group in parallel_map(worker, jobs, state, workers) for row in group]
    clean_jobs = [(day, profile, name, "sanity", calibration)
                  for day in PREFIX for profile in profiles[CALIBRATION_SEED] for name in NULL_SCENARIOS]
    checks = [row for _, group in parallel_map(calibration_worker, clean_jobs, shared, workers)
              for row in group]
    from benchmark_v2_reporting import prefix_summary
    return rows, checks, prefix_summary(rows, checks, gain_status=gain_status)


def digest(path):
    with path.open("rb") as handle:
        return sha256(handle.read()).hexdigest()


def frozen_protocol(point, frozen, profiles):
    return {
        "prefix_dates": PREFIX, "held_out_dates": HELD, "blind_confirmatory_dates": BLIND,
        "frozen_operating_point": point,
        "protocol_version": 3, "calibration_only": True,
        "session_start_ms_of_day": r.SESSION_START, "session_length_ms": r.END,
        "warmup_ms": r.WARMUP, "assessment_window_ms": r.ASSESS,
        "deadline_ms": r.DEADLINE, "budget_window_ms": r.WINDOW,
        "scenarios": r.SCENARIOS, "policies": b.POLICIES, "budgets": [asdict(x) for x in r.BUDGETS],
        "frozen_model_sha256": frozen["frozen_model_sha256"],
        "phase3_calibration_sha256": frozen["sha256"],
        "dense_reference": "Lossless causal raw stream using the shared truth-blind decoder",
        "frame_bytes": {key: wire.size for key, wire in r.WIRE.items()},
        "frame_aux_proxy_us": r.AUX_US, "exclusive_channel_occupancy_ms": r.OCCUPANCY,
        "channel": "Cyclic hardware outcome per primary frame; successful data gets a charged ACK.",
        "mac": "Serialized paced admission, same-window ACK reservations, grant expiry, and confirmation priority.",
        "traces": [{"regime": p.regime_id, "id": p.run_id, "attempts": len(p.outcomes),
                    "ack_rtt_ms": p.mean_ack_rtt_ms, "hardware_log_sha256": p.raw_sha256} for p in profiles],
        "source_sha256": {
            str(path.relative_to(ROOT)): digest(path) for path in (
                Path(__file__).resolve(), ROOT / "src/tais/witness/replay.py",
                ROOT / "src/tais/witness/baselines.py", ROOT / "src/tais/witness/core.py",
                ROOT / "src/tais/witness/c11/witness.c", ROOT / "src/tais/witness/c11/witness.h",
                ROOT / "scripts/run_v2_prefix_feasibility.py", TRACES, RAW / "mote_locs.txt",
            )
        },
    }


def init_worker(raw_by_day, xy, distances, models, point, profiles):
    global STATE
    STATE = raw_by_day, xy, distances, models, point, profiles


def worker(job):
    split, day, seed, name = job
    raw_by_day, xy, distances, models, (point, calibration), profiles = STATE
    raw, truth = r.scenario(raw_by_day[day], xy, distances, models.cohort_centers, day, seed, name)
    triggers = r.raw_triggers(raw)
    key = day, seed
    rows = []
    for index, profile in enumerate(profiles[seed]):
        pair = {"split": split, "day": day, "hardware_seed": seed, "trace": profile.run_id,
                "regime": profile.regime_id, "scenario": name}
        if index == 0:
            dense = evaluate(b.ORACLE, raw, distances, models, truth, profile, r.BUDGETS[0], point, key, triggers, calibration)
        rows.append(pair | {"policy": b.ORACLE, "budget": "dense"} | dense)
        for budget in r.BUDGETS:
            for policy in b.POLICIES[:-1]:
                metrics = evaluate(policy, raw, distances, models, truth, profile, budget, point, key, triggers, calibration)
                rows.append(pair | {"policy": policy, "budget": budget.name} | metrics)
    return rows


def replay_split(split, days, motes, offsets, args, shared, profiles):
    data = load_days(days)
    by_day = {day: commission(r.raw_day(data.records.get(day, {}), motes), offsets, motes) for day in days}
    coverage = {day: {"raw_observations": sum(len(raw.times) for raw in streams),
                      "observed_motes": sum(bool(raw.times) for raw in streams)}
                for day, streams in by_day.items()}
    if any(not row["raw_observations"] for row in coverage.values()):
        raise ValueError(f"Missing required replay day in {split}")
    jobs = [(split, day, seed, name) for day in days for seed in profiles for name in r.SCENARIOS]
    result = []
    context = mp.get_context("spawn")
    with ProcessPoolExecutor(max_workers=args.workers, mp_context=context,
                             initializer=init_worker, initargs=(by_day, *shared, profiles)) as pool:
        for i, rows in enumerate(pool.map(worker, jobs), 1):
            result.extend(rows)
            if i % 24 == 0 or i == len(jobs):
                print(f"{split} {i}/{len(jobs)} paired scenario blocks", flush=True)
    return result, coverage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=min(os.cpu_count() or 1, 8))
    parser.add_argument("--calibrate-only", action="store_true")
    parser.add_argument("--prefix-archive", type=Path,
                        help="Gzip archive containing only the three calibration dates")
    parser.add_argument("--recalibrate", action="store_true")
    parser.add_argument("--prefix-sanity", action="store_true", help="Run the Monday table; exit after prefix checks")
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.report_only:
        with (OUT / "runs.csv").open(newline="") as source:
            rows = list(csv.DictReader(source))
        if not rows or any(row.get("protocol_version") != "3" for row in rows):
            parser.error("--report-only requires a Phase 3 runs.csv")
        for row in rows:
            for key in row.keys() - {"split", "day", "hardware_seed", "trace", "regime", "scenario", "policy", "budget",
                                      "deadline_censored_latency_min", "first_latch_session_risk"}:
                row[key] = int(row[key] or 0)
        from benchmark_v2_reporting import report
        report(rows, OUT, FIGURES, BOOTSTRAPS)
        return
    if args.prefix_archive is None:
        parser.error("--prefix-archive is required for fitting the commissioned models")
    prefix = load_prefix(args.prefix_archive)
    _, offsets = commissioned_streams(prefix)
    point = OPERATING_POINT
    xy, distances, models, rosters = fit_prefix(prefix, offsets)
    motes = sorted(prefix.locations)
    profiles = defaultdict(list)
    flat = []
    for regime in load_e220_regimes(TRACES).values():
        for profile in regime:
            seed = int(profile.run_id.rsplit("seed", 1)[1])
            profiles[seed].append(profile)
            flat.append(profile)
    assert len(flat) == 24 and len(profiles) == 6 and all(len(v) == 4 for v in profiles.values())
    by_day = {day: commission(r.raw_day(prefix.records[day], motes), offsets, motes) for day in PREFIX}
    shared = by_day, xy, distances, models, point, profiles
    if args.recalibrate or not CALIBRATION.exists():
        frozen, calibration = calibrate_prefix(args.prefix_archive, shared, rosters, offsets, motes, args.workers)
        FEASIBILITY.mkdir(parents=True, exist_ok=True)
        write_json(CALIBRATION, frozen)
    else:
        frozen, calibration = read_calibration(CALIBRATION, allow_diagnostic=args.prefix_sanity)
        if (frozen["prefix_archive_sha256"] != digest(args.prefix_archive)
                or frozen["frozen_model_sha256"] != model_digests(models) or calibration[0] != rosters):
            raise ValueError("Prefix archive or commissioned model differs from frozen calibration")
    print("Thresholds", frozen["thresholds_mC"], "gains Q16", frozen["gains_q16"], flush=True)
    gain_status = frozen["gain_status"]
    if gain_status == "qualified":
        protocol = frozen_protocol(point, frozen, flat)
        write_json(OUT / "frozen_protocol.json", protocol)
    if args.prefix_sanity:
        sanity, checks, markdown = prefix_sanity(shared, calibration, args.workers, gain_status=gain_status)
        write_csv(FEASIBILITY / "phase3_prefix_sanity_runs.csv", sanity)
        write_csv(FEASIBILITY / "phase3_prefix_radio_checks.csv", checks)
        (FEASIBILITY / "phase3_prefix_sanity.md").write_text(markdown + "\n")
        print(markdown, flush=True)
    if gain_status != "qualified":
        raise SystemExit("Prefix gain qualification failed: the diagnostic gains do not support a funded two-hit alarm")
    if args.calibrate_only or args.prefix_sanity:
        return
    worker_shared = xy, distances, models, (point, calibration)
    rows, coverage = replay_split("held_out", HELD, motes, offsets, args, worker_shared, profiles)
    write_csv(OUT / "held_out_checkpoint.csv", rows)
    blind, blind_coverage = replay_split("blind_confirmatory", BLIND, motes, offsets, args,
                                         worker_shared, profiles)
    rows.extend(blind)
    write_csv(OUT / "runs.csv", rows)
    write_json(OUT / "manifest.json", protocol | {"coverage": coverage | blind_coverage,
                                                  "run_rows": len(rows), "bootstrap_draws": BOOTSTRAPS})
    (OUT / "held_out_checkpoint.csv").unlink()
    from benchmark_v2_reporting import report
    report(rows, OUT, FIGURES, BOOTSTRAPS)

if __name__ == "__main__":
    main()
