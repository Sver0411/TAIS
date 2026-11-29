#!/usr/bin/env python3
"""Calibrate the Alpine-δ envelope on the SensorScope prefix and replay two arms."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
from dataclasses import asdict
from fractions import Fraction
import json
import multiprocessing as mp
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import run_v2_sensorscope as ss
from run_v2_sensorscope import b, ew, r

ALPINE_DELTA_MC = 3500
SCORING_ONSET_MC = 2500
INJECTED_DRIFT_PEAK_MC = 4000
ALPINE_THRESHOLD_BOUNDS_MC = tuple(
    (w_lo + 400, w_hi + 700, s_lo + 600, s_hi + 1000)
    for w_lo, w_hi, s_lo, s_hi in ew.THRESHOLD_BOUNDS_MC
)
ALPINE_POINT = ss.POINT | {"delta_mC": ALPINE_DELTA_MC}
ARMS = {policy: f"{policy} (Alpine-δ)" for policy in (b.WITNESS, b.PASSIVE)}
CALIBRATION_NAME = "alpine_delta_calibration.json"
RUNS_NAME = "alpine_delta_runs.csv"
SUMMARY_NAME = "alpine_delta_summary.csv"
MANIFEST_NAME = "alpine_delta_manifest.json"
SCORING = {"delta_mC": ALPINE_DELTA_MC, "scoring_onset_mC": SCORING_ONSET_MC,
           "injected_drift_peak_abs_mC": INJECTED_DRIFT_PEAK_MC}
PAIR_FIELDS = ("day", "hardware_seed", "scenario", "trace", "policy")
TRUTH_FIELDS = ("regime", "fault_station_ids", "reference_station_id", "fault_targets_with_samples_by_deadline",
                "fault_total", "healthy_mote_sessions", "healthy_windows", "assessment_windows",
                "event_total", "event_healthy_total")


def calibrate(prefix_path, workers):
    # This spawned process sees only the staged prefix, coordinates and hardware traces.
    with prefix_path.open("rb") as source:
        records, rejected, prefix_digest = ss.load_measurements(source, ss.PREFIX)
    screen = ss.screen_prefix(records)
    station_ids = tuple(screen["retained_station_ids"])
    if len(station_ids) != 20 or set(screen["excluded_station_ids"]) != {6, 18, 19}:
        raise ValueError("Alpine-δ requires the original 20 commissioned stations")

    floors = tuple((weak, strong) for weak, _, strong, _ in ALPINE_THRESHOLD_BOUNDS_MC)
    # The parent fit freezes thresholds. Its spawned replay workers receive those
    # thresholds explicitly, so the override stays inside this calibration process.
    with patch.multiple(ew, THRESHOLD_BOUNDS_MC=ALPINE_THRESHOLD_BOUNDS_MC, FLOOR_THRESHOLDS=floors):
        frozen, xy, distances, models, calibration = ss.fit_prefix(
            records, rejected, station_ids, workers, "Alpine-δ commissioned"
        )
    frozen.update(SCORING | {
        "threshold_bounds_mC": dict(zip(ew.BINS, ALPINE_THRESHOLD_BOUNDS_MC, strict=True)),
        "threshold_bound_order": ["weak_floor", "weak_cap", "strong_floor", "strong_cap"],
        "prefix_archive_sha256": prefix_digest,
        "coordinates_sha256": ss.digest_file(ss.COORDS),
        "commissioning_screen": screen,
    })
    return frozen, xy, distances, models, calibration


def replay_block(job):
    day, seed, name, profiles, calibration = job
    by_day, xy, distances, models, station_ids = ss.STATE
    raw, truth = ss.scenario(by_day[day], xy, distances, models, day, seed, name)
    onset_after_start = 10 * r.MINUTE * SCORING_ONSET_MC // INJECTED_DRIFT_PEAK_MC
    if any(onset != truth.start + onset_after_start for onset in truth.fault.values()):
        raise ValueError(f"Scoring onset changed for {day}, seed {seed}, {name}")
    triggers = r.raw_triggers(raw)
    observed_targets = 0
    for i, onset in truth.fault.items():
        first = raw[i].next(onset)
        observed_targets += first is not None and raw[i].times[first] <= onset + r.DEADLINE
    shared = {"split": "held_out", "day": day, "hardware_seed": seed, "scenario": name,
              "fault_station_ids": " ".join(str(station_ids[i]) for i in truth.fault),
              "reference_station_id": None if truth.reference is None else station_ids[truth.reference],
              "fault_targets_with_samples_by_deadline": observed_targets}
    rows = []
    for profile in profiles:
        pair = shared | {"trace": profile.run_id, "regime": profile.regime_id}
        for policy in ARMS:
            row, packets = r.Replay(policy, raw, distances, models, truth, profile, ss.MEDIUM, ALPINE_POINT,
                                    (day, seed), triggers, calibration=calibration).run()
            rows.append(pair | {"policy": policy, "budget": ss.MEDIUM.name} | row | ss.audit_budget(packets, row))
    return rows


def verify_published_truth(rows):
    def csv_values(row, fields):
        return tuple("" if row[field] is None else str(row[field]) for field in fields)

    with (ss.OUT / ss.RUNS_NAME).open(newline="", encoding="utf-8") as source:
        reference = {csv_values(row, PAIR_FIELDS): csv_values(row, TRUTH_FIELDS)
                     for row in csv.DictReader(source) if row["policy"] in ARMS}
    for row in rows:
        key = csv_values(row, PAIR_FIELDS)
        if reference.pop(key, None) != csv_values(row, TRUTH_FIELDS):
            raise ValueError(f"Held-out truth disagrees with {ss.RUNS_NAME} on {key}")
    if reference:
        raise ValueError(f"Missing {len(reference)} published SensorScope pairings")


def print_gate(frozen):
    null = frozen["null_bets"]
    print(f"gain_status = {frozen['gain_status']}; n = {null['n']}, k1 = {null['k1']}, k2 = {null['k2']}")
    print(f"u1 = {null['u1']}; u2 = {null['u2']}")
    print(f"Ville LHS = {frozen['ville_lhs_normalized']} <= 1: {frozen['ville_lhs_le_bound']} "
          f"(Q16: {frozen['ville_lhs_q16']} <= {frozen['ville_bound_q16']})")
    print(f"Q16 gains = {tuple(frozen['gains_q16'])}; 1-hit = {frozen['one_strong_q16']} < "
          f"alarm = {frozen['alarm_q16']} <= 2-hit = {frozen['two_strong_q16_before_cap']}: "
          f"{frozen['funded_two_hit_pass']}", flush=True)


def print_summary(summary):
    def ratio(row, num, den):
        return f"{row[num]}/{row[den]}" if row[den] else "—"

    print(ss.reporting.table(
        ("Scenario", "Policy", "Runs", "Timely fault recall", "Fault unresolved", "Event recall",
         "False first latch", "Mean TX/session"),
        [(row["scenario"], row["policy"], row["runs"], ratio(row, "fault_hits", "fault_total"),
          ratio(row, "fault_unresolved", "fault_total"), ratio(row, "event_hits", "event_total"),
          ratio(row, "first_latch_false_mote_sessions", "healthy_mote_sessions"),
          str(Fraction(row["mean_tx"]).limit_denominator(row["runs"]))) for row in summary],
    ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")

    branch, revision = ss.branch_state()
    sources = (Path(__file__).resolve(), Path(ss.__file__).resolve(), Path(ew.__file__).resolve(),
               Path(r.__file__).resolve(), Path(b.__file__).resolve(), Path(ss.reporting.__file__).resolve(),
               ss.ROOT / "src/tais/closed_loop/trace_link.py", ss.TRACES, ss.COORDS)
    source_digests = {str(path.relative_to(ss.ROOT)): ss.digest_file(path) for path in sources}
    context = mp.get_context("spawn")
    with TemporaryDirectory(prefix=".alpine-delta-", dir=ss.OUT) as temporary:
        stage = Path(temporary)
        prefix_path = stage / "prefix_measurements.txt"
        ss.stage_prefix(prefix_path)
        with ProcessPoolExecutor(max_workers=1, mp_context=context) as pool:
            frozen, xy, distances, models, calibration = pool.submit(calibrate, prefix_path, args.workers).result()
        print_gate(frozen)
        if (frozen["gain_status"] != "qualified" or not frozen["ville_lhs_le_bound"]
                or not frozen["funded_two_hit_pass"]):
            raise ValueError("Alpine-δ failed the prefix qualification gate")
        ss.write_json(stage / CALIBRATION_NAME, frozen)
        calibration_hash = ss.digest_file(stage / CALIBRATION_NAME)

        station_ids = frozen["stations_in_roster_order"]
        reference_manifest_path = ss.OUT / ss.MANIFEST_NAME
        reference = json.loads(reference_manifest_path.read_text(encoding="utf-8"))
        reference_calibration = json.loads((ss.OUT / ss.CALIBRATION_NAME).read_text(encoding="utf-8"))
        same_prefix = ("prefix_archive_sha256", "coordinates_sha256", "stations_in_roster_order",
                       "commissioning_offsets_mC", "frozen_model_sha256", "cohort_centers_station_ids")
        if any(frozen[key] != reference_calibration[key] for key in same_prefix if key != "stations_in_roster_order") or (
            list(station_ids) != reference_calibration["stations_in_roster_order"]
        ):
            raise ValueError("Frozen prefix inputs disagree with the published SensorScope fit")

        held, rejected, held_digest = ss.load_measurements(ss.archive_rows(ss.HELD, station_ids), ss.HELD)
        offsets = {int(station): value for station, value in frozen["commissioning_offsets_mC"].items()}
        by_day = ss.sessions(held, offsets, station_ids)
        profiles = ss.hardware_profiles()
        trace_profiles = [{"hardware_seed": seed, "id": p.run_id, "regime": p.regime_id,
                           "attempts": len(p.outcomes), "mean_ack_rtt_ms": p.mean_ack_rtt_ms,
                           "hardware_log_sha256": p.raw_sha256}
                          for seed, group in profiles.items() for p in group]
        budget = asdict(ss.MEDIUM) | {"window_ms": ss.WINDOW_MS}
        if (list(ss.HELD), held_digest, trace_profiles, budget) != (
            reference["held_out_dates"], reference["held_out_archive_rows_sha256"],
            reference["trace_profiles"], reference["medium_budget"],
        ) or source_digests[str(ss.TRACES.relative_to(ss.ROOT))] != reference["source_sha256"][
            str(ss.TRACES.relative_to(ss.ROOT))
        ]:
            raise ValueError("Held-out dates, archive, hardware traces or budget differ from the published benchmark")

        jobs = [(day, seed, name, group, calibration) for day in ss.HELD for seed, group in profiles.items()
                for name in r.SCENARIOS]
        rows = []
        with ProcessPoolExecutor(max_workers=args.workers, mp_context=context, initializer=ss.init_worker,
                                 initargs=(by_day, xy, distances, models, station_ids)) as pool:
            for i, result in enumerate(pool.map(replay_block, jobs), 1):
                rows.extend(result)
                if i % 24 == 0 or i == len(jobs):
                    print(f"Held-out replay {i}/{len(jobs)} day × seed × scenario blocks", flush=True)

        # Use the same matrix and budget checks on the two-arm subset.
        with patch.object(ss, "POLICIES", tuple(ARMS)):
            audit = ss.audit_matrix(rows, profiles) | {"passed": True}
        verify_published_truth(rows)
        for row in rows:
            row["policy"] = ARMS[row["policy"]]
            row.update(SCORING)
        summary = [row | SCORING for row in ss.summarize_runs(rows)]
        runs_per_scenario_policy = len(ss.HELD) * len(trace_profiles)
        if (len(rows) != 2304 or len(summary) != 12 or runs_per_scenario_policy != 192
                or any(row["runs"] != runs_per_scenario_policy for row in summary)):
            raise ValueError("Expected 192 runs per scenario and arm across 2,304 held-out runs")

        benchmark = SCORING | {
            "held_out_dates": ss.HELD, "held_out_archive_rows_sha256": held_digest,
            "held_out_coverage": ss.coverage(held, by_day, rejected, station_ids),
            "station_ids": station_ids, "excluded_station_ids": frozen["commissioning_screen"]["excluded_station_ids"],
            "scenarios": r.SCENARIOS, "policies": tuple(ARMS.values()), "hardware_trace_count": len(trace_profiles),
            "trace_profiles": trace_profiles, "medium_budget": budget, "equal_cap_audit": audit,
            "runs_per_scenario_policy": runs_per_scenario_policy, "run_rows": len(rows), "summary_rows": len(summary),
            "published_truth_rows_matched": len(rows),
        }
        ss.write_json(stage / CALIBRATION_NAME, frozen | {"prefix_calibration_file_sha256": calibration_hash,
                                                         "held_out_benchmark": benchmark})
        ss.write_csv(stage / RUNS_NAME, rows)
        ss.write_csv(stage / SUMMARY_NAME, summary)
        output_names = (CALIBRATION_NAME, RUNS_NAME, SUMMARY_NAME)
        if ss.branch_state() != (branch, revision) or any(
            ss.digest_file(ss.ROOT / path) != digest for path, digest in source_digests.items()
        ):
            raise RuntimeError("Branch, revision or source inputs changed during replay")
        ss.write_json(stage / MANIFEST_NAME, benchmark | {
            "dataset": frozen["dataset"], "git_branch": branch, "git_head": revision, "workers": args.workers,
            "python_executable": sys.executable, "python_version": sys.version.split()[0],
            "numpy_version": ss.np.__version__, "prefix_dates": ss.PREFIX,
            "prefix_archive_sha256": frozen["prefix_archive_sha256"], "prefix_calibration_file_sha256": calibration_hash,
            "gain_status": frozen["gain_status"], "session_clock": reference["session_clock"],
            "published_manifest_sha256": ss.digest_file(reference_manifest_path), "source_sha256": source_digests,
            "output_sha256": {name: ss.digest_file(stage / name) for name in output_names},
        })
        for name in (*output_names, MANIFEST_NAME):
            (stage / name).replace(ss.OUT / name)

    print_summary(summary)
    print(f"Saved {len(rows):,} budgeted runs across {audit['independently_audited_windows']:,} audited windows; "
          f"{audit['budget_violations']} budget violations.", flush=True)


if __name__ == "__main__":
    main()
