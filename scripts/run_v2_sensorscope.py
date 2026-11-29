#!/usr/bin/env python3
"""Screen and calibrate SensorScope on the prefix, then replay held-out E220 traces."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import csv
from dataclasses import asdict, replace
from fractions import Fraction
from hashlib import sha256
import json
import multiprocessing as mp
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory

# Give each replay process one BLAS thread.
for variable in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[variable] = "1"

import numpy as np

import benchmark_v2_reporting as reporting
from tais.closed_loop.trace_link import load_e220_regimes
from tais.witness import baselines as b, core as ew, replay as r

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/sensorscope_stbernard"
OUT = ROOT / "results/v2/sensorscope"
COORDS = RAW / "station_gsb_XY.txt"
TRACES = ROOT / "configs/e220_hardware_traces.json"
PREFIX = ("2007-09-26", "2007-09-27", "2007-09-28")
HELD = ("2007-09-29", "2007-09-30", *(f"2007-10-{d:02}" for d in range(1, 7)))
STATIONS = (2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 17, 18, 19, 20, 25, 28, 29, 31, 32)
POLICIES = (b.WITNESS, b.PASSIVE, b.WHITTLE, b.CORRELATED, b.KALMAN, b.PCA, b.CONFORMAL, b.ORACLE)
NULL_POLICIES = tuple(p for p in POLICIES[:-1] if p in b.WITNESS_POLICIES)
NULL_SCENARIOS = ("clean_background", "common_env_ramp")
CALIBRATION_SEED = 31
BOOTSTRAPS = 5000
MIN_PREFIX_READINGS = 30
MAX_NETWORK_DEVIATION_MC = 5000
MAX_READING_DEVIATION_MC = 10000
COHORT_SIZE = 3
COHORT_MIN_SESSION_SAMPLES = 63  # 70% of the nominal 90 two-minute readings.
DAY_MS = 86_400_000
WINDOW_MS = 300_000
AIRTIME_US = 30_450
WIRE_BYTES = {"uplink": 20, "grant": 16, "response": 24, "ack": 12}
MEDIUM = r.Budget("medium", 12, 216, 365_400)
# The shared Replay constructor requires an operating point. These arms do not use it.
POINT = {"lambda_q16_mC_per_cm": 131072, "nu_q16_mC_per_ms": 55,
         "epsilon_per_mote_mC": 0, "delta_mC": 2500}
CALIBRATION_NAME = "sensorscope_calibration.json"
RUNS_NAME = "sensorscope_runs.csv"
SUMMARY_NAME = "sensorscope_summary.csv"
PAIRED_NAME = "sensorscope_paired_effects.csv"
REPORT_NAME = "SENSORSCOPE_SUMMARY.md"
MANIFEST_NAME = "manifest.json"


def digest_json(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def digest_file(path):
    with path.open("rb") as source:
        return sha256(source.read()).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def write_csv(path, rows):
    fields = list(dict.fromkeys(field for row in rows for field in row))
    with path.open("w", newline="", encoding="utf-8") as target:
        writer = csv.DictWriter(target, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def coordinates(station_ids):
    rows = COORDS.read_text(encoding="ascii").splitlines()[1:]
    points = {int(station): (int(x), int(y)) for station, y, x, _ in (line.split() for line in rows)}
    if len(rows) != len(STATIONS) or tuple(sorted(points)) != STATIONS:
        raise ValueError("Unexpected SensorScope station geometry")
    return r.topology({station: points[station] for station in station_ids})


def date_tokens(dates):
    return {tuple(day.encode("ascii").split(b"-")): day for day in dates}


def archive_rows(dates, station_ids):
    """Route chronological files by date header and stop at the end of the split."""
    allowed = date_tokens(dates)
    last_day = max(allowed)
    for station in station_ids:
        station_token = str(station).encode("ascii")
        header_size = len(station_token) + len(b" YYYY MM DD ")
        with (RAW / f"stbernard-meteo-{station}.txt").open("rb") as source:
            previous = ()
            while header := source.read(header_size):
                fields = header.split()
                if len(fields) != 4 or fields[0] != station_token or not header.endswith(b" "):
                    raise ValueError(f"Invalid archive date header in the file for {station}")
                day = tuple(fields[1:])
                if day > last_day:
                    break
                if day < previous:
                    raise ValueError(f"Archive dates are out of order in the file for {station}")
                previous = day
                rest = source.readline()
                if day in allowed:
                    yield header + rest


def stage_prefix(path):
    with path.open("wb") as target:
        target.writelines(archive_rows(PREFIX, STATIONS))


def load_measurements(lines, dates):
    """Reject off-split input before parsing any measurement fields."""
    allowed = date_tokens(dates)
    records = {day: defaultdict(list) for day in dates}
    rejected = {day: Counter() for day in dates}
    digest = sha256()
    for line in lines:
        fields = line.split(maxsplit=9)
        day = allowed.get(tuple(fields[1:4]))
        if day is None:
            raise ValueError("Measurement source contains a date outside its declared split")
        digest.update(line)
        station = int(fields[0])
        hour, minute, second = map(int, fields[4:7])
        if station not in STATIONS or not (0 <= hour < 24 and 0 <= minute < 60 and 0 <= second < 60):
            raise ValueError(f"Invalid station or archive clock on {day}")
        temp = float(fields[8])
        if not -40 <= temp <= 60:
            rejected[day][station] += 1
            continue
        # Replay uses the archive's wall clock directly. Epoch and elevation do not enter the fit.
        records[day][station].append(((hour * 3600 + minute * 60 + second) * 1000, round(temp * 1000)))
    for day, stations in records.items():
        if not stations:
            raise ValueError(f"No valid temperatures on required date {day}")
        for samples in stations.values():
            samples.sort()
    return records, rejected, digest.hexdigest()


def sessions(records, offsets, station_ids):
    by_day = {}
    for day, stations in records.items():
        streams = []
        for station in station_ids:
            points = [(stamp - r.SESSION_START, temp - offsets.get(station, 0))
                      for stamp, temp in stations.get(station, ())
                      if r.SESSION_START <= stamp < r.SESSION_START + r.END]
            times, values = zip(*points) if points else ((), ())
            streams.append(r.Raw(times, values))
        if not any(raw.times for raw in streams):
            raise ValueError(f"Missing required 09:00–12:00 session on {day}")
        by_day[day] = tuple(streams)
    return by_day


def coverage(records, by_day, rejected, station_ids):
    return {day: {"valid_24h_observations": sum(len(stations.get(station, ())) for station in station_ids),
                  "invalid_24h_temperatures": sum(rejected[day][station] for station in station_ids),
                  "session_observations": sum(len(raw.times) for raw in by_day[day]),
                  "session_observed_stations": sum(bool(raw.times) for raw in by_day[day]),
                  "session_samples_by_station": {station: len(raw.times)
                                                 for station, raw in zip(station_ids, by_day[day], strict=True)}}
            for day, stations in records.items()}


def screen_prefix(records):
    """Apply the three commissioning criteria to raw in-session prefix readings."""
    if tuple(records) != PREFIX:
        raise ValueError("Commissioning requires the three prefix dates in order")
    by_day = sessions(records, {}, STATIONS)
    observations = {station: [y for day in PREFIX for y in by_day[day][i].values]
                    for i, station in enumerate(STATIONS)}
    network_median = median(y for readings in observations.values() for y in readings)
    retained, excluded, checks = [], [], []
    for station, readings in observations.items():
        midpoint = median(readings) if readings else None
        deviation = abs(midpoint - network_median) if readings else None
        outliers = sum(abs(y - midpoint) > MAX_READING_DEVIATION_MC for y in readings)
        passed = (len(readings) >= MIN_PREFIX_READINGS
                  and deviation <= MAX_NETWORK_DEVIATION_MC and outliers == 0)
        (retained if passed else excluded).append(station)
        checks.append({"station_id": station, "valid_readings": len(readings), "median_mC": midpoint,
                       "distance_from_network_median_mC": deviation, "outliers": outliers, "passed": passed})
    return {"prefix_dates": PREFIX, "session_start_ms_of_day": r.SESSION_START, "session_length_ms": r.END,
            "minimum_valid_readings": MIN_PREFIX_READINGS,
            "max_network_median_deviation_mC": MAX_NETWORK_DEVIATION_MC,
            "reading_outlier_deviation_mC_exclusive": MAX_READING_DEVIATION_MC,
            "max_outliers": 0, "pooled_network_median_mC": network_median,
            "retained_station_ids": retained, "excluded_station_ids": excluded, "station_checks": checks}


def prefix_offsets(records, station_ids):
    """Use the v2 contemporaneous spatial-mean offsets on full prefix days."""
    streams = {}
    votes, network = {}, defaultdict(list)
    for i, station in enumerate(station_ids):
        samples = [(d * DAY_MS + t, y) for d, day in enumerate(PREFIX)
                   for t, y in records[day].get(station, ())]
        if not samples:
            continue
        times, raw = np.array(samples, dtype=np.int64).T
        bins, starts = np.unique(times // 30_000, return_index=True)
        votes[station] = [(int(slot), int(round(np.median(raw[a:z]))))
                          for slot, a, z in zip(bins, starts, np.r_[starts[1:], len(times)])]
        for slot, value in votes[station]:
            network[slot].append(value)
        streams[i] = times, raw
    means = {slot: (2 * sum(values) + len(values)) // (2 * len(values))
             for slot, values in network.items() if len(values) >= 2}
    offsets = {station: int(round(np.median([y - means[slot] for slot, y in bins if slot in means])))
               for station, bins in votes.items()}
    return offsets, {i: (times, values - offsets[station_ids[i]]) for i, (times, values) in streams.items()}


def eligible_centers(by_day, distances):
    # Keep the nearest-neighbor geometry from the shared injector. The Intel six-meter
    # center rule has no support on this map, so require availability of this cohort.
    supported = {i for i in range(len(distances))
                 if all(len(series[i].times) >= COHORT_MIN_SESSION_SAMPLES for series in by_day.values())}
    centers = []
    for i in sorted(supported):
        neighbors = sorted((j for j in range(len(distances)) if j != i), key=lambda j: distances[i, j])
        if all(j in supported for j in neighbors[:COHORT_SIZE - 1]):
            centers.append(i)
    if not centers:
        raise ValueError("The prefix supports no three-station cohorts")
    return tuple(centers)


def scenario(background, xy, distances, models, day, seed, name):
    raw, truth = r.scenario(background, xy, distances, models.cohort_centers, day, seed, name)
    if name == "cohort_multi_drift":
        # The shared injector emits center then nearest neighbors in truth.fault order.
        # Remove injections for extra neighbors, preserving its timing and drift shape.
        ordered = tuple(truth.fault)
        for station in ordered[COHORT_SIZE:]:
            raw[station] = background[station]
        truth = replace(truth, fault={i: truth.fault[i] for i in ordered[:COHORT_SIZE]})
    return raw, truth


def hardware_profiles():
    by_seed = defaultdict(list)
    for profiles in load_e220_regimes(TRACES).values():
        for profile in profiles:
            if not profile.outcomes or set(profile.outcomes) - {0, 1}:
                raise ValueError(f"Invalid E220 trace {profile.run_id}")
            seed = int(profile.run_id.rsplit("seed", 1)[1])
            by_seed[seed].append(profile)
    runs = [profile.run_id for group in by_seed.values() for profile in group]
    if (len(by_seed) != 6 or len(set(runs)) != 24 or CALIBRATION_SEED not in by_seed
            or any(len(group) != 4 or len({p.regime_id for p in group}) != 4 for group in by_seed.values())):
        raise ValueError("Expected 24 empirical profiles in six seeds and four regimes")
    return dict(sorted(by_seed.items()))


def init_worker(by_day, xy, distances, models, station_ids):
    global STATE
    STATE = by_day, xy, distances, models, station_ids


def prefix_worker(job):
    day, profile, name, calibration, shadow = job
    by_day, xy, distances, models, _ = STATE
    raw, truth = scenario(by_day[day], xy, distances, models, day, CALIBRATION_SEED, name)
    triggers = r.raw_triggers(raw)
    pools = [[] for _ in ew.BINS]
    strata = []
    for policy in NULL_POLICIES:
        row, _ = r.Replay(policy, raw, distances, models, truth, profile, MEDIUM, POINT,
                          (day, CALIBRATION_SEED), triggers, keep_packets=False, calibration=calibration,
                          shadow=shadow, residuals=pools if shadow else None).run()
        if not shadow:
            n, k1, k2 = (row[key] for key in ("witness_bets", "witness_bets_ge1", "witness_bets_ge2"))
            strata.append({"day": day, "trace": profile.run_id, "scenario": name, "policy": policy,
                           "n": n, "k1": k1, "k2": k2})
    return pools, strata


def calibrate(prefix_path, workers):
    # This function runs in a fresh spawned process. It opens only the split extract,
    # static station coordinates and hardware traces. It never opens mixed meteo files.
    with prefix_path.open("rb") as source:
        records, rejected, prefix_digest = load_measurements(source, PREFIX)
    screen = screen_prefix(records)
    commissioned = tuple(screen["retained_station_ids"])
    print(f"Prefix screen retained {len(commissioned)}/{len(STATIONS)} stations and excluded "
          f"{screen['excluded_station_ids']}", flush=True)

    unscreened, *_ = fit_prefix(records, rejected, STATIONS, workers, "Unscreened")
    frozen, xy, distances, models, calibration = fit_prefix(records, rejected, commissioned, workers, "Commissioned")
    frozen.update({"prefix_archive_sha256": prefix_digest, "coordinates_sha256": digest_file(COORDS),
                   "commissioning_screen": screen, "unscreened_prefix_gate": unscreened})
    return frozen, xy, distances, models, calibration


def fit_prefix(records, rejected, station_ids, workers, label):
    xy, distances = coordinates(station_ids)
    offsets, streams = prefix_offsets(records, station_ids)
    by_day = sessions(records, offsets, station_ids)
    models = b.fit_models(streams, distances, len(PREFIX) * DAY_MS, r.SESSION_START, r.END)
    original_centers = models.cohort_centers
    models = replace(models, cohort_centers=eligible_centers(by_day, distances))
    rosters = ew.build_rosters(distances, streams.keys(), models.pair_offsets_mC)
    if any(mu is not None and not -32768 < mu <= 32767 for roster in rosters for mu in roster.mu):
        raise ValueError("A commissioned pair offset exceeds the C11 roster range")
    profiles = hardware_profiles()[CALIBRATION_SEED]
    neutral = (ew.Q16 // 2,) * 3
    jobs = [(day, p, name) for day in PREFIX for p in profiles for name in NULL_SCENARIOS]
    with ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("spawn"),
                             initializer=init_worker, initargs=(by_day, xy, distances, models, station_ids)) as pool:
        def replay_prefix(thresholds, shadow):
            return pool.map(prefix_worker, ((*job, (rosters, thresholds, neutral), shadow) for job in jobs))

        def collect(thresholds):
            pools = [[] for _ in ew.BINS]
            for residuals, _ in replay_prefix(thresholds, True):
                for result, values in zip(pools, residuals, strict=True):
                    result.extend(values)
            return ew.freeze_thresholds(pools)

        temporal, temporal_stats = collect(ew.FLOOR_THRESHOLDS)
        local, local_stats = collect(temporal)
        thresholds = temporal[:3] + local[3:]
        quantiles = dict(zip(ew.BINS, temporal_stats[:3] + local_stats[3:]))
        strata = [row for _, result in replay_prefix(thresholds, False) for row in result]

    n, k1, k2 = (sum(row[field] for row in strata) for field in ("n", "k1", "k2"))
    print(f"{label} prefix null bets n={n}, k1={k1}, k2={k2}", flush=True)
    gain_error = None
    try:
        gains, tails, ville = ew.freeze_gains(n, k1, k2)
    except ValueError as error:
        # The unchanged proposal is a diagnostic when the unchanged gate rejects it.
        gains, tails, ville = ew.gain_proposal(n, k1, k2)
        gain_error = str(error)
    one, two = ew.funded_strong_capitals(gains[2])
    roster_rows = [{"station_id": station, "x_cm": x, "y_cm": y,
                    "sep7_count": len(roster.sep), "near9_count": len(roster.near),
                    "sep7_station_ids": [station_ids[j] for j in roster.sep],
                    "near9_station_ids": [station_ids[j] for j in roster.near],
                    "near9_pair_offsets_mC": roster.mu}
                   for station, (x, y), roster in zip(station_ids, xy, rosters, strict=True)]
    core_payload = {
        "rosters": roster_rows, "thresholds_mC": dict(zip(ew.BINS, thresholds)), "gains_q16": gains,
        "commissioning_offsets_mC": {str(station): value for station, value in offsets.items()},
        "frozen_model_sha256": {key: digest_json(value.tolist() if isinstance(value, np.ndarray) else value)
                                for key, value in vars(models).items()},
    }
    frozen = {
        "dataset": "EPFL SensorScope Grand-St-Bernard", "prefix_dates": PREFIX,
        "prefix_coverage": coverage(records, by_day, rejected, station_ids),
        "prefix_observed_stations": sorted(offsets), "stations_in_roster_order": station_ids,
        "cohort_size": COHORT_SIZE, "cohort_min_session_samples": COHORT_MIN_SESSION_SAMPLES,
        "cohort_centers_station_ids": [station_ids[i] for i in models.cohort_centers],
        "native_six_meter_cohort_center_count": len(original_centers),
        "gain_status": "diagnostic" if gain_error else "qualified", "freeze_gains_error": gain_error,
        "risk_denominator_h": ew.RISK_DENOM_H, "max_funded_bets_m": ew.MAX_FUNDED_BETS,
        "bet_spacing_ms": ew.BET_SPACING_MS, "quantiles_mC": quantiles,
        "null_scenarios": NULL_SCENARIOS, "null_policies": NULL_POLICIES, "null_budget": asdict(MEDIUM),
        "null_hardware_seed": CALIBRATION_SEED, "null_hardware_traces": [p.run_id for p in profiles],
        "null_bets": {"n": n, "k1": k1, "k2": k2, "u1": str(tails[0]), "u2": str(tails[1]), "strata": strata},
        "ville_lhs_q16": str(ville), "ville_bound_q16": ew.Q16, "ville_lhs_normalized": str(ville / ew.Q16),
        "ville_lhs_le_bound": ville <= ew.Q16,
        "one_strong_q16": one, "two_strong_q16_before_cap": two, "alarm_q16": ew.ALARM_Q16,
        "funded_two_hit_pass": one < ew.ALARM_Q16 <= two,
        "sha256": {key: digest_json(value) for key, value in core_payload.items()}, **core_payload,
    }
    return frozen, xy, distances, models, (rosters, thresholds, gains)


def audit_budget(packets, row):
    """Recompute the three caps from the emitted packet records, ignoring ledger state."""
    windows = [[0, 0, 0] for _ in range(r.END // WINDOW_MS)]
    for packet in packets:
        size = WIRE_BYTES[packet.kind]
        if not 0 <= packet.start_ms < r.END or packet.bytes != size or packet.aux_us != AIRTIME_US:
            raise ValueError(f"Invalid on-air packet charge {packet}")
        window = windows[packet.start_ms // WINDOW_MS]
        window[0] += 1
        window[1] += size
        window[2] += AIRTIME_US
    tx, size, air = zip(*windows, strict=True)
    expected = (sum(tx), sum(size), sum(air), max(tx), max(size), max(air), sum(bool(x) for x in tx))
    actual = tuple(row[key] for key in ("tx", "bytes", "aux_us", "max_window_tx", "max_window_bytes",
                                        "max_window_aux_us", "charged_windows"))
    caps = row["cap_tx"], row["cap_bytes"], row["cap_aux_us"]
    if expected != actual or caps != (MEDIUM.tx, MEDIUM.bytes, MEDIUM.aux_us):
        raise ValueError(f"Packet recomputation disagrees with the replay ledger: {expected} vs {actual}")
    return {"independent_packet_audit": 1, "audited_windows": len(windows),
            "budget_violation_windows": sum(any(used > cap for used, cap in zip(window, caps)) for window in windows)}


def test_worker(job):
    day, seed, name, profiles, calibration = job
    by_day, xy, distances, models, station_ids = STATE
    raw, truth = scenario(by_day[day], xy, distances, models, day, seed, name)
    triggers = r.raw_triggers(raw)
    injection_counts = (0, 1, COHORT_SIZE, 0, 1, 2)
    if len(truth.fault) != dict(zip(r.SCENARIOS, injection_counts))[name]:
        raise ValueError(f"Wrong number of injected faults on {day} seed {seed} in {name}")
    observed_targets = 0
    for i, onset in truth.fault.items():
        first = raw[i].next(onset)
        observed_targets += first is not None and raw[i].times[first] <= onset + r.DEADLINE
    shared = {"split": "held_out", "day": day, "hardware_seed": seed, "scenario": name,
              "fault_station_ids": " ".join(str(station_ids[i]) for i in truth.fault),
              "reference_station_id": None if truth.reference is None else station_ids[truth.reference],
              "fault_targets_with_samples_by_deadline": observed_targets}
    rows = []
    # Dense acquisition is lossless and has no packet transmissions, so replay it once
    # per day/seed/scenario and index the result under all four paired trace profiles.
    dense, packets = r.Replay(b.ORACLE, raw, distances, models, truth, profiles[0], MEDIUM, POINT,
                              (day, seed), triggers, calibration=calibration).run()
    if packets or dense["tx"] or dense["cap_tx"]:
        raise ValueError("Dense reference unexpectedly used the capped radio")
    for profile in profiles:
        pair = shared | {"trace": profile.run_id, "regime": profile.regime_id}
        for policy in POLICIES[:-1]:
            row, packets = r.Replay(policy, raw, distances, models, truth, profile, MEDIUM, POINT,
                                    (day, seed), triggers, calibration=calibration).run()
            rows.append(pair | {"policy": policy, "budget": MEDIUM.name} | row | audit_budget(packets, row))
        rows.append(pair | {"policy": b.ORACLE, "budget": "dense"} | dense)
    return rows


def paired_effects(rows):
    results = []
    for (name,), group in reporting.group_by(rows, ("scenario",)).items():
        index = {(row["policy"], row["day"], row["hardware_seed"], row["trace"]): row for row in group}
        keys = sorted(key[1:] for key in index if key[0] == b.WITNESS)
        for baseline in POLICIES[1:-1]:
            for metric in reporting.PAIRED_METRICS[name]:
                numerator, denominator = reporting.RATES[metric]
                blocks = defaultdict(list)
                latency = metric == "deadline_censored_latency_min"
                for day, seed, trace in keys:
                    witness = index[b.WITNESS, day, seed, trace]
                    control = index[baseline, day, seed, trace]
                    den = witness[denominator]
                    if not den or den != control[denominator]:
                        raise ValueError(f"Unmatched metric denominator on {(day, seed, trace, name)}")
                    delta = Fraction(witness[numerator] - control[numerator], den)
                    if latency:
                        step = reporting.PAIRED_LATENCY_STEP_MS
                        delta = Fraction(round(delta / step) * step, r.MINUTE)
                    blocks[day, seed].append(delta)
                by_day = defaultdict(list)
                differences = []
                for (day, _), regimes in blocks.items():
                    if len(regimes) != 4:
                        raise ValueError("Incomplete four-regime paired block")
                    delta = sum(regimes) / len(regimes)
                    differences.append(delta)
                    by_day[day].append(delta)
                clusters = [sum(values) / len(values) for values in by_day.values()]
                seed = r.seed_for("sensorscope-paired-bootstrap", name, baseline, metric)
                lo, hi, dz = reporting.uncertainty(differences, BOOTSTRAPS, seed)
                dlo, dhi, _ = reporting.uncertainty(clusters, BOOTSTRAPS, seed)
                p, day_p = reporting.sign_flip(differences), reporting.sign_flip(clusters)
                effect = sum(differences) / len(differences)
                results.append({"split": "held_out", "budget": "medium", "scenario": name,
                                "policy": b.WITNESS, "baseline": baseline, "metric": metric,
                                "n_pairs": len(differences), "n_trace_pairs": len(keys), "n_days": len(clusters),
                                "bootstrap_draws": BOOTSTRAPS, "unit": "min" if latency else "proportion",
                                "paired_difference": float(effect), "paired_difference_exact": str(effect),
                                "ci95_low": lo, "ci95_high": hi, "cohen_dz": dz,
                                "p_exact": p, "p_exact_fraction": str(p),
                                "day_ci95_low": dlo, "day_ci95_high": dhi,
                                "day_p_exact": day_p, "day_p_exact_fraction": str(day_p)})
    reporting.holm(results)
    reporting.holm(results, "day_")
    for row in results:
        row["p_exact"] = float(row["p_exact"])
        row["day_p_exact"] = float(row["day_p_exact"])
    return results


def summarize_runs(rows):
    columns = ("split", "budget", "scenario", "policy")
    results = []
    for keys, group in reporting.group_by(rows, columns).items():
        row = dict(zip(columns, keys)) | reporting.summarize(group)
        for key in ("witness_samples", "strict_slope_samples", "outside_slope_samples", "local_only_samples",
                    "fault_targets_with_samples_by_deadline", "independent_packet_audit", "audited_windows",
                    "budget_violation_windows"):
            row[key] = sum(subset.get(key, 0) for subset in group)
        row["outside_slope_share"] = reporting.div(row["outside_slope_samples"], row["witness_samples"])
        results.append(row)
    return results


def audit_matrix(rows, profiles):
    expected = {(day, name, policy, seed, p.run_id) for day in HELD for name in r.SCENARIOS
                for policy in POLICIES for seed, group in profiles.items() for p in group}
    found = {(row["day"], row["scenario"], row["policy"], row["hardware_seed"], row["trace"]) for row in rows}
    if found != expected or len(rows) != len(expected):
        raise ValueError("Missing or duplicate held-out replay rows")
    budgeted = [row for row in rows if row["budget"] == MEDIUM.name]
    checks = {"budgeted_runs": len(budgeted),
              "independently_audited_runs": sum(row["independent_packet_audit"] for row in budgeted),
              "independently_audited_windows": sum(row["audited_windows"] for row in budgeted),
              "runs_with_budget_violations": sum(row["budget_violation_windows"] > 0 for row in budgeted),
              "budget_violations": sum(row["budget_violation_windows"] for row in budgeted),
              "maximum_window_tx": max(row["max_window_tx"] for row in budgeted),
              "maximum_window_bytes": max(row["max_window_bytes"] for row in budgeted),
              "maximum_window_aux_us": max(row["max_window_aux_us"] for row in budgeted)}
    if checks["budget_violations"] or checks["independently_audited_runs"] != len(budgeted):
        raise ValueError(f"Equal-cap verification failed: {checks}")
    return checks


def outside_footprint_fallback(summary):
    panels = []
    for policy in (*NULL_POLICIES, b.ORACLE):
        arm = [row for row in summary if row["policy"] == policy]
        counts = {key: sum(row[key] for row in arm) for key in
                  ("witness_samples", "strict_slope_samples", "outside_slope_samples", "local_only_samples")}
        witness, outside = counts["witness_samples"], counts["outside_slope_samples"]
        panels.append({"policy": policy, **counts, "outside_footprint_fallback_share": reporting.div(outside, witness),
                       "outside_footprint_fallback_share_exact": str(Fraction(outside, witness)) if witness else None})
    return panels


def gain_text(fit):
    null = fit["null_bets"]
    return (f"Gain status is **{fit['gain_status']}**. The prefix supplied `n={null['n']}`, `k1={null['k1']}`, "
            f"`k2={null['k2']}`, `u1={null['u1']}` and `u2={null['u2']}`. The exact normalized Ville LHS is "
            f"`{fit['ville_lhs_normalized']}` against the bound `1` "
            f"(`{fit['ville_lhs_q16']}` against `{fit['ville_bound_q16']}` in Q16). The tier gains are "
            f"`{fit['gains_q16']}` in Q16. One strong bet yields `{fit['one_strong_q16']}` and two yield "
            f"`{fit['two_strong_q16_before_cap']}` before clamping, against alarm capital `{fit['alarm_q16']}`. "
            f"The funded two-hit check {'passed' if fit['funded_two_hit_pass'] else 'failed'}.")


def report_text(frozen, rows, benchmark):
    summary, effects = benchmark["policy_scenario_summary"], benchmark["paired_effects"]
    audit = benchmark["equal_cap_audit"]
    screen = frozen["commissioning_screen"]
    station_count = len(frozen["stations_in_roster_order"])
    count = Counter(row["sep7_count"] for row in frozen["rosters"])
    distribution = ", ".join(f"{n} stations with {k} peers" for k, n in sorted(count.items()))
    main = {(row["policy"], row["scenario"]): row for row in summary}
    recall = lambda p, s: reporting.pct(main[p, s]["timely_fault_recall"])
    headline = [(p, recall(p, "single_drift"), recall(p, "cohort_multi_drift"), recall(p, "drift_plus_event"),
                 recall(p, "corrupted_ref_stress"), reporting.pct(main[p, "clean_background"]["first_latch_session_risk"]),
                 reporting.pct(main[p, "common_env_ramp"]["physical_event_recall"]),
                 f'{np.mean([main[p, s]["mean_tx"] for s in r.SCENARIOS]):.1f}') for p in POLICIES]
    fault_support = []
    dense = [row for row in rows if row["policy"] == b.ORACLE]
    for name in ("single_drift", "cohort_multi_drift", "drift_plus_event", "corrupted_ref_stress"):
        blocks = {(row["day"], row["hardware_seed"]): row for row in dense if row["scenario"] == name}
        targets = sum(row["fault_total"] for row in blocks.values())
        observed = sum(row["fault_targets_with_samples_by_deadline"] for row in blocks.values())
        fault_support.append((name, len(blocks), targets, observed))
    rejected_ids = ", ".join(map(str, screen["excluded_station_ids"]))
    unscreened = frozen["unscreened_prefix_gate"]
    details = []
    for scenario_id in r.SCENARIOS:
        details.extend([
            f"### {reporting.SCENARIOS[scenario_id]}",
            reporting.table(("Policy", "Runs", "Timely fault recall", "Unresolved faults", "False fault windows",
                             "Unresolved windows", "Event recall", "Event false fault", "First-latch risk",
                             "Deadline-censored latency (min)", "Mean TX"),
                            [(policy, cell["runs"], *(reporting.pct(cell[metric]) for metric in
                               ("timely_fault_recall", "unresolved_fault_rate", "false_fault_rate", "unresolved_rate",
                                "physical_event_recall", "event_false_fault_rate", "first_latch_session_risk")),
                              reporting.num(cell["deadline_censored_latency_min"]), reporting.num(cell["mean_tx"], 1))
                             for policy in POLICIES for cell in (main[policy, scenario_id],)]),
        ])
    inference = []
    for scenario_id in r.SCENARIOS:
        inference.extend([
            "<details>",
            f"<summary>{reporting.SCENARIOS[scenario_id]} paired contrasts</summary>",
            reporting.table(("Baseline", "Metric", "Paired difference (unit)", "Block bootstrap 95% CI",
                             "Exact block p", "Block Holm p", "Day bootstrap 95% CI", "Exact day p", "Day Holm p"),
                            [(row["baseline"], row["metric"], f"{row['paired_difference']:.6g} ({row['unit']})",
                              f"[{row['ci95_low']:.6g}, {row['ci95_high']:.6g}]", row["p_exact_fraction"],
                              f"{row['p_holm']:.6g}", f"[{row['day_ci95_low']:.6g}, {row['day_ci95_high']:.6g}]",
                              row["day_p_exact_fraction"], f"{row['day_p_holm']:.6g}")
                             for row in effects if row["scenario"] == scenario_id]),
            "</details>",
        ])
    return "\n\n".join([
        "# EPFL SensorScope Grand-St-Bernard benchmark",
        (f"The eight held-out days ({HELD[0]} through {HELD[-1]}) produced **{len(rows):,} run rows** across "
         f"all {len(POLICIES)} policies, {len(r.SCENARIOS)} scenarios and {benchmark['hardware_trace_count']} hardware "
         f"traces, with {benchmark['runs_per_scenario_policy']} runs per scenario and policy. Independent packet "
         f"accounting found **{audit['budget_violations']} budget violations** across "
         f"{audit['independently_audited_runs']:,} capped replays and {audit['independently_audited_windows']:,} "
         "five-minute windows."),
        "## Held-out performance",
        reporting.table(("Policy", "Single recall", "Cohort recall", "Drift + event recall", "Corrupt-ref recall",
                         "Clean first-latch risk", "Common-ramp event recall", "Mean TX / session"), headline),
        ("Fault recall counts detections within 15 minutes of materiality onset. Clean first-latch risk is the "
         "share of healthy station-sessions with any false latch. The dense reference receives the causal raw "
         "stream losslessly and sends no radio packets. Its result is indexed under all four traces per day and seed."),
        "## Chronological protocol and coverage",
        (f"The archive splitter staged only {', '.join(PREFIX)}. A fresh calibration process opened the prefix "
         "extract, static map and hardware traces. It froze the station roster, thresholds, gains and baseline models "
         "before the held-out loader ran. Replay and threshold and gain calibration used 09:00–12:00 archive time, "
         "with 60 minutes of warm-up and 120 minutes of scoring. The offsets and baseline models used the full three "
         "prefix days for the corresponding roster. Coordinates are integer `(X, Y)` centimeters. "
         "Finite ambient temperatures from −40 to 60 °C were valid."),
        "### Prefix-only commissioning screen",
        (f"Across the three 09:00–12:00 prefix sessions, a station needed at least {screen['minimum_valid_readings']} "
         f"valid readings, a median within {screen['max_network_median_deviation_mC']:,} m°C of the pooled network "
         f"median ({screen['pooled_network_median_mC']:g} m°C), and zero readings more than "
         f"{screen['reading_outlier_deviation_mC_exclusive']:,} m°C from its own median. The screen retained "
         f"**{station_count} of {len(STATIONS)} stations** and excluded **{rejected_ids}** before fitting."),
        reporting.table(("Station", "Valid readings", "Median (m°C)", "Distance from network (m°C)",
                         "Readings > 10,000 m°C from own median", "Commissioned"),
                        [(row["station_id"], row["valid_readings"], row["median_mC"] if row["median_mC"] is not None else "—",
                          row["distance_from_network_median_mC"] if row["median_mC"] is not None else "—",
                          row["outliers"], "Yes" if row["passed"] else "No")
                         for row in screen["station_checks"]]),
        "### Held-out coverage of commissioned stations",
        reporting.table(("Held-out date", "Stations with session data", "Valid session readings"),
                        [(day, row["session_observed_stations"], row["session_observations"])
                         for day, row in benchmark["coverage"].items()]),
        ("Each cohort is its center plus its two nearest map neighbors. The shared baseline's native six-meter "
         f"center rule yielded {frozen['native_six_meter_cohort_center_count']} centers. The alpine rule uses "
         f"{len(frozen['cohort_centers_station_ids'])} centers for which all three stations supplied at least "
         f"{COHORT_MIN_SESSION_SAMPLES} readings in each prefix session. The shared injector supplies drift "
         "timing, shape, polarity and the environmental ramp. Replay retains missing held-out targets in the "
         "denominator. The table counts unique day × seed targets with a raw sample between onset and deadline."),
        reporting.table(("Scenario", "Day × seed blocks", "Fault targets", "Targets with a timely raw sample"), fault_support),
        "## Prefix qualification gate",
        "### Unscreened diagnostic",
        (f"The pooled qualification check on all {len(unscreened['stations_in_roster_order'])} stations included "
         "the three hardware-defective stations identified by the screen. " + gain_text(unscreened)),
        "### Commissioned thresholds and gains",
        ("The materiality-bounded threshold fit used shadow rings on four witness acquisition arms at the medium "
         "cap, with two null scenarios and the four empirical seed-31 traces. The fit froze temporal bins before "
         "collecting final local residuals. The live null pass used neutral Q16 gains of 0.5 at every tier."),
        reporting.table(("Bin", "Residuals", "q97.5 (m°C)", "q99 (m°C)", "Weak (m°C)", "Strong (m°C)"),
                        [(name, cell["n"], cell["q975"] if cell["q975"] is not None else "—",
                          cell["q99"] if cell["q99"] is not None else "—", *frozen["thresholds_mC"][name])
                         for name, cell in frozen["quantiles_mC"].items()]),
        (gain_text(frozen) + f" Held-out replay used this frozen {frozen['gain_status']} calibration. "
         "The gate uses pooled empirical prefix tails and `H=M=24`."),
        "## Rosters and outside-footprint fallback",
        (f"The {station_count} commissioned stations have the following SEP-7 sizes ({distribution}). Every NEAR-9 "
         "roster has nine peers. When fewer than three usable SEP peers are available, the shared decoder searches "
         "the accepted gateway cache outside the target and its four nearest roster peers. This fallback adds zero "
         "radio bytes. The panel counters below record automatic use during held-out scoring. Dense counts include "
         "the four trace indexes per seed, as in the runs CSV."),
        reporting.table(("Station", "SEP-7 size", "NEAR-9 size", "SEP-7 station IDs"),
                        [(row["station_id"], row["sep7_count"], row["near9_count"],
                          ", ".join(map(str, row["sep7_station_ids"]))) for row in frozen["rosters"]]),
        reporting.table(("Policy", "Witness samples", "Strict panel", "Outside panel", "Outside share"),
                        [(row["policy"], f"{row['witness_samples']:,}", f"{row['strict_slope_samples']:,}",
                          f"{row['outside_slope_samples']:,}", reporting.pct(row["outside_footprint_fallback_share"]))
                         for row in benchmark["outside_footprint_fallback"]]),
        "## Radio audit and paired inference",
        ("Each budgeted policy received 12 TX, 216 bytes and 365.4 ms of AUX airtime per five-minute window "
         f"({MEDIUM.tx / station_count:.2f} TX per station). Frame types, timestamps and wire sizes were used to "
         "recompute charges independently for every window. The observed maxima were "
         f"{audit['maximum_window_tx']} TX, {audit['maximum_window_bytes']} bytes and "
         f"{audit['maximum_window_aux_us'] / 1000:.1f} ms."),
        (f"The tables contain {len(effects)} Witness-Sched minus equal-cap baseline contrasts. Each of the "
         "48 day × seed blocks averages four trace-regime differences. Bootstrap intervals use 5,000 resamples of "
         "those blocks, with a second interval over eight mean day clusters. The two-sided exact sign-flip tests "
         "use the same blocks and days. Holm adjustments are applied across all reported contrasts separately "
         "for each test. Paired latency differences are rounded to the nearest 100 ms before aggregation. "
         f"[Paired effects CSV]({PAIRED_NAME})"),
        *inference,
        "## Held-out results by scenario",
        (f"[Policy and scenario summary CSV]({SUMMARY_NAME}) · [All replay rows CSV]({RUNS_NAME}) · "
         f"[Calibration and benchmark JSON]({CALIBRATION_NAME})"),
        *details,
    ]) + "\n"


def branch_state():
    def git(*args):
        return subprocess.check_output(("git", *args), cwd=ROOT, text=True).strip()

    branch = git("branch", "--show-current")
    if branch != "dev/tais-v2":
        raise RuntimeError(f"SensorScope outputs may only be written on dev/tais-v2, found {branch!r}")
    return branch, git("rev-parse", "HEAD")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=min(os.cpu_count() or 1, 8))
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    if (r.WINDOW, r.AUX_US, {name: frame.size for name, frame in r.WIRE.items()}) != (WINDOW_MS, AIRTIME_US, WIRE_BYTES):
        raise RuntimeError("The replay wire format disagrees with the independent audit constants")
    if (ew.RISK_DENOM_H, ew.MAX_FUNDED_BETS) != (24, 24):
        raise RuntimeError("Expected the v2 H=M=24 detector")
    branch, revision = branch_state()
    source_paths = (Path(__file__).resolve(), ROOT / "scripts/benchmark_v2_reporting.py", TRACES, COORDS,
                    ROOT / "src/tais/witness/core.py", ROOT / "src/tais/witness/replay.py",
                    ROOT / "src/tais/witness/baselines.py", ROOT / "src/tais/closed_loop/trace_link.py")
    source_digests = {str(path.relative_to(ROOT)): digest_file(path) for path in source_paths}
    OUT.mkdir(parents=True, exist_ok=True)
    context = mp.get_context("spawn")
    with TemporaryDirectory(prefix=".run-", dir=OUT) as temporary:
        stage = Path(temporary)
        prefix_path = stage / "prefix_measurements.txt"
        stage_prefix(prefix_path)
        with ProcessPoolExecutor(max_workers=1, mp_context=context) as pool:
            frozen, xy, distances, models, calibration = pool.submit(calibrate, prefix_path, args.workers).result()
        write_json(stage / CALIBRATION_NAME, frozen)
        calibration_hash = digest_file(stage / CALIBRATION_NAME)
        print(f"Frozen {frozen['gain_status']} calibration {calibration_hash} "
              f"u1={frozen['null_bets']['u1']}, u2={frozen['null_bets']['u2']}, "
              f"Ville/Q16={frozen['ville_lhs_normalized']}", flush=True)

        station_ids = frozen["stations_in_roster_order"]
        held, rejected, held_digest = load_measurements(archive_rows(HELD, station_ids), HELD)
        offsets = {int(station): value for station, value in frozen["commissioning_offsets_mC"].items()}
        by_day = sessions(held, offsets, station_ids)
        held_coverage = coverage(held, by_day, rejected, station_ids)
        profiles = hardware_profiles()
        trace_profiles = [{"hardware_seed": seed, "id": p.run_id, "regime": p.regime_id,
                           "attempts": len(p.outcomes), "mean_ack_rtt_ms": p.mean_ack_rtt_ms,
                           "hardware_log_sha256": p.raw_sha256}
                          for seed, group in profiles.items() for p in group]
        jobs = [(day, seed, name, group, calibration) for day in HELD for seed, group in profiles.items()
                for name in r.SCENARIOS]
        rows = []
        with ProcessPoolExecutor(max_workers=args.workers, mp_context=context, initializer=init_worker,
                                 initargs=(by_day, xy, distances, models, station_ids)) as pool:
            for i, result in enumerate(pool.map(test_worker, jobs), 1):
                rows.extend(result)
                if i % 24 == 0 or i == len(jobs):
                    print(f"Held-out replay {i}/{len(jobs)} day × seed × scenario blocks", flush=True)

        audit = audit_matrix(rows, profiles) | {"passed": True}
        summary = summarize_runs(rows)
        effects = paired_effects(rows)
        budget = asdict(MEDIUM) | {"window_ms": WINDOW_MS}
        benchmark = {
            "dates": HELD, "coverage": held_coverage, "station_ids": station_ids,
            "commissioned_archive_rows_sha256": held_digest, "hardware_trace_count": len(trace_profiles),
            "trace_profiles": trace_profiles, "scenarios": r.SCENARIOS, "policies": POLICIES,
            "runs_per_scenario_policy": len(HELD) * len(trace_profiles), "run_rows": len(rows),
            "medium_budget": budget, "equal_cap_audit": audit,
            "outside_footprint_fallback": outside_footprint_fallback(summary),
            "policy_scenario_summary": summary,
            "paired_inference": {"bootstrap_draws": BOOTSTRAPS, "holm_family_size": len(effects),
                                 "day_cluster_count": len(HELD), "paired_blocks": len(HELD) * len(profiles),
                                 "test": "Two-sided exact sign-flip", "holm_families": ["day × seed blocks", "day clusters"]},
            "paired_effects": effects,
            "artifacts": {"runs": RUNS_NAME, "summary": SUMMARY_NAME, "paired_effects": PAIRED_NAME},
        }
        write_json(stage / CALIBRATION_NAME, frozen | {"prefix_calibration_file_sha256": calibration_hash,
                                                     "held_out_benchmark": benchmark})
        write_csv(stage / RUNS_NAME, rows)
        write_csv(stage / SUMMARY_NAME, summary)
        write_csv(stage / PAIRED_NAME, effects)
        (stage / REPORT_NAME).write_text(report_text(frozen, rows, benchmark), encoding="utf-8")
        output_names = (CALIBRATION_NAME, RUNS_NAME, SUMMARY_NAME, PAIRED_NAME, REPORT_NAME)
        if branch_state() != (branch, revision) or any(digest_file(ROOT / path) != value for path, value in source_digests.items()):
            raise RuntimeError("Branch, revision or source inputs changed during replay")
        write_json(stage / MANIFEST_NAME, {
            "dataset": frozen["dataset"], "git_branch": branch, "git_head": revision,
            "python_executable": sys.executable, "python_version": sys.version.split()[0], "numpy_version": np.__version__,
            "prefix_dates": PREFIX, "held_out_dates": HELD, "prefix_archive_sha256": frozen["prefix_archive_sha256"],
            "prefix_calibration_file_sha256": calibration_hash,
            "held_out_archive_rows_sha256": held_digest, "held_out_coverage": held_coverage,
            "session_clock": {"start_ms_of_day": r.SESSION_START, "length_ms": r.END, "warmup_ms": r.WARMUP,
                              "scoring_ms": r.END - r.WARMUP, "assessment_window_ms": r.ASSESS, "deadline_ms": r.DEADLINE},
            "gain_status": frozen["gain_status"], "cohort_size": COHORT_SIZE, "station_ids": station_ids,
            "excluded_station_ids": frozen["commissioning_screen"]["excluded_station_ids"],
            "scenarios": r.SCENARIOS, "policies": POLICIES,
            "medium_budget": budget,
            "oracle_dense_reference": "Lossless causal raw reception without radio transmissions or caps",
            "trace_profiles": trace_profiles, "runs_per_scenario_policy": benchmark["runs_per_scenario_policy"],
            "run_rows": len(rows), "summary_rows": len(summary), "paired_effect_rows": len(effects),
            "paired_bootstrap_draws": BOOTSTRAPS, "equal_cap_audit": audit,
            "source_sha256": source_digests,
            "output_sha256": {name: digest_file(stage / name) for name in output_names},
        })
        for name in (*output_names, MANIFEST_NAME):
            (stage / name).replace(OUT / name)
    print(f"Saved {len(rows):,} held-out run rows and {len(effects)} paired effects; "
          f"{audit['budget_violations']} budget violations.", flush=True)


if __name__ == "__main__":
    main()
