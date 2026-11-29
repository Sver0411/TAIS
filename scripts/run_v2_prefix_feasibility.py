#!/usr/bin/env python3
"""Measure witness geometry and prefix-only calibration on raw Intel Berkeley data."""
import csv
from datetime import date
from itertools import combinations, product
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tais.real_data.intel_berkeley import load_intel_berkeley
from tais.witness.core import Q16, distance_cm

# The calibration prefix in run_phase6_intel_berkeley.py.
DATES = ("2004-02-28", "2004-02-29", "2004-03-01")
DELTAS_MC = (1500, 2000, 2500, 3000)
FRESH_MS = 90_000
COHORTS_MS = (30_000, 60_000, 90_000)
DISTANCE_EDGES_CM = (300, 600, 1200, 2400)
LAG_EDGES_MS = (1000, 10_000, 30_000, 60_000)
QUANTILES_PCT = (90, 95, 98)
# Candidate slopes in mC/m and mC/min, converted outward to Q16.
SPACE_Q16 = tuple((s * Q16 + 99) // 100 for s in (*range(0, 401, 25), 800))
TIME_Q16 = tuple((s * Q16 + 59_999) // 60_000 for s in (0, 25, 50, 100, 200, 400, 800))
TEMPORAL_LAGS_MIN = (1, 5, 10, 15, 30, 60)
OPERATING_POINT = {
    "lambda_q16_mC_per_cm": 131072, "nu_q16_mC_per_ms": 55,
    "epsilon_per_mote_mC": 0, "delta_mC": 2500,
}
DESIGN_CM, DESIGN_MS = 300, 30_000
MIN_ONE_PCT, MIN_TWO_PCT = 95, 80


def commissioned_streams(dataset):
    epoch = date.fromisoformat(DATES[0])
    streams = {}
    for mote in sorted(dataset.locations):
        points = [
            ((date.fromisoformat(day) - epoch).days * 86_400_000 + round(sec * 1000),
             round(temp * 1000))
            for day in DATES for sec, temp, _ in dataset.records.get(day, {}).get(mote, ())
        ]
        if points:
            streams[mote] = np.array(points, dtype=np.int64).T
    # One vote per mote per 30 s bin for the contemporaneous network spatial mean.
    votes = {}
    for mote, (times, raw) in streams.items():
        bins, starts = np.unique(times // 30_000, return_index=True)
        ends = np.r_[starts[1:], len(times)]
        votes[mote] = [(int(b), int(round(np.median(raw[i:j]))))
                       for b, i, j in zip(bins, starts, ends)]
    sums = np.zeros(len(DATES) * 2880 + 1, dtype=np.int64)
    counts = np.zeros_like(sums)
    for bins in votes.values():
        for slot, value in bins:
            sums[slot] += value
            counts[slot] += 1
    offsets = {
        mote: int(round(np.median([
            value - (2 * sums[b] + counts[b]) // (2 * counts[b])
            for b, value in bins if counts[b] >= 2
        ])))
        for mote, bins in votes.items()
    }
    return streams, offsets


def raw_pairs(streams, locations, offsets):
    """Every unordered cross-mote raw pair at absolute lag <= FRESH_MS."""
    for i, j in combinations(streams, 2):
        ti, yi = streams[i]
        tj, yj = streams[j]
        starts = np.searchsorted(tj, ti - FRESH_MS, side="left")
        ends = np.searchsorted(tj, ti + FRESH_MS, side="right")
        lengths = ends - starts
        left = np.repeat(np.arange(len(ti)), lengths)
        if not len(left):
            continue
        right = np.arange(len(left)) + np.repeat(starts - (np.cumsum(lengths) - lengths), lengths)
        times = ti[left]
        lag = np.abs(times - tj[right])
        raw_diff = yi[left] - yj[right]
        corrected = np.abs(raw_diff - (offsets[i] - offsets[j]))
        yield i, j, distance_cm(locations[i], locations[j]), times, lag, np.abs(raw_diff), corrected


def nearest_rank(n, percentile):
    return (n * percentile + 99) // 100


def histogram_stats(hist):
    cumulative = hist.cumsum()
    count = int(cumulative[-1])
    return {
        "pairs": count,
        **{f"p{q}_mC": int(np.searchsorted(cumulative, nearest_rank(count, q))) if count else None
           for q in (50, 90, 95, 98, 100)},
    }


def same_mote_increments(streams):
    """One nearest later observation per source, within 30 s of each nominal lag."""
    rows = []
    for minutes in TEMPORAL_LAGS_MIN:
        lag = minutes * 60_000
        histogram = np.zeros(70_001, dtype=np.int64)
        total_lag = 0
        for times, values in streams.values():
            desired = times + lag
            right = np.minimum(np.searchsorted(times, desired), len(times) - 1)
            left = np.maximum(right - 1, 0)
            nearest = np.where(abs(times[left] - desired) <= abs(times[right] - desired),
                               left, right)
            actual = times[nearest] - times
            valid = (actual > 0) & (abs(actual - lag) <= 30_000)
            histogram += np.bincount(abs(values[nearest[valid]] - values[valid]), minlength=70_001)
            total_lag += int(actual[valid].sum())
        stats = histogram_stats(histogram)
        rows.append({"lag_min": minutes, **stats,
                     "mean_actual_lag_ms": total_lag / stats["pairs"] if stats["pairs"] else None,
                     **{f"p{q}_mC_per_nominal_min": stats[f"p{q}_mC"] / minutes
                        if stats["pairs"] else None for q in (95, 98)}})
    return rows


def fit_envelopes(streams, locations, offsets, min_distance_cm):
    # Select the empirical slopes on a deterministic within-pair subsample.
    # The chosen quantiles, exact violation counts, and hard fits use all pairs.
    sample_dist, sample_lag, sample_diff = [], [], []
    for index, (_, _, dist, _, lag, _, diff) in enumerate(raw_pairs(streams, locations, offsets)):
        rows = slice(index % 64, None, 64)
        sample_dist.append(np.full(len(diff[rows]), dist, dtype=np.int64))
        sample_lag.append(lag[rows])
        sample_diff.append(diff[rows])
    distances = np.concatenate(sample_dist)
    lags = np.concatenate(sample_lag)
    diffs = np.concatenate(sample_diff)
    ranks = [nearest_rank(len(diffs), q) - 1 for q in QUANTILES_PCT]
    best = {}
    for space, time in product(SPACE_Q16, TIME_Q16):
        residuals = diffs - (space * distances + time * lags + Q16 - 1) // Q16
        partitioned = np.partition(residuals, ranks)
        for q, rank in zip(QUANTILES_PCT, ranks):
            score = design_radius(space, time, int(partitioned[rank]))
            candidate = (score, space, time)
            if q not in best or candidate < best[q]:
                best[q] = candidate

    # The loader restricts temperatures to [-10, 60] C. Centering moves
    # each reading by at most the offset range.
    bins = 70_001 + max(offsets.values()) - min(offsets.values())
    n_dist, n_lag = len(DISTANCE_EDGES_CM) + 1, len(LAG_EDGES_MS) + 1
    raw_hist = np.zeros((n_dist, n_lag, bins), dtype=np.int64)
    corrected_hist = np.zeros_like(raw_hist)
    residual_hists = np.zeros((len(best), bins), dtype=np.int64)
    hard_required = np.zeros((len(SPACE_Q16), len(TIME_Q16)), dtype=np.int64)
    obstruction = {"any_witness_radius_at_least_mC": 0}
    for i, j, dist, times, lags, raw, diffs in raw_pairs(streams, locations, offsets):
        simultaneous = np.flatnonzero(lags == 0)
        if len(simultaneous):
            index = simultaneous[diffs[simultaneous].argmax()]
            diff = int(diffs[index])
            # At zero lag, 2*epsilon + lambda*dist > diff - 1 after undoing ceil.
            # At the shortest distance, the radius retains at least that distance ratio.
            forced = min_distance_cm * (diff - 1) // dist + 1
            if forced > obstruction["any_witness_radius_at_least_mC"]:
                obstruction = {
                    "mote_i": i, "mote_j": j, "pair_sample_ms": int(times[index]),
                    "pair_distance_cm": dist, "pair_raw_diff_mC": int(raw[index]),
                    "pair_commissioned_diff_mC": diff, "minimum_peer_distance_cm": min_distance_cm,
                    "any_witness_radius_at_least_mC": forced,
                }
        dbin = np.searchsorted(DISTANCE_EDGES_CM, dist, side="left")
        lbins = np.searchsorted(LAG_EDGES_MS, lags, side="left")
        for lag_bin in range(n_lag):
            mask = lbins == lag_bin
            raw_hist[dbin, lag_bin] += np.bincount(raw[mask], minlength=bins)
            corrected_hist[dbin, lag_bin] += np.bincount(diffs[mask], minlength=bins)
        for row, (_, space, time) in enumerate(best.values()):
            radii = (space * dist + time * lags + Q16 - 1) // Q16
            residual_hists[row] += np.bincount(np.maximum(diffs - radii, 0), minlength=bins)
        scaled_diffs = diffs * Q16
        for t, time in enumerate(TIME_Q16):
            worst = int((scaled_diffs - time * lags).max())
            for s, space in enumerate(SPACE_Q16):
                hard_required[s, t] = max(hard_required[s, t], (worst - space * dist) // Q16)

    strata = []
    for d, t in product(range(n_dist), range(n_lag)):
        strata.append({
            "distance_gt_cm": (None, *DISTANCE_EDGES_CM)[d],
            "distance_le_cm": (*DISTANCE_EDGES_CM, None)[d],
            "lag_gt_ms": (None, *LAG_EDGES_MS)[t],
            "lag_le_ms": (*LAG_EDGES_MS, FRESH_MS)[t],
            "raw": histogram_stats(raw_hist[d, t]),
            "commissioned": histogram_stats(corrected_hist[d, t]),
        })
    pair_count = int(raw_hist.sum())
    fits = []
    for (q, (_, space, time)), hist in zip(best.items(), residual_hists):
        residual = int(np.searchsorted(hist.cumsum(), nearest_rank(pair_count, q)))
        epsilon = (residual + 1) // 2
        fits.append(fit_row(q, space, time, epsilon, pair_count, int(hist[2 * epsilon + 1:].sum())))
    # The complete set of minimum zero-violation epsilons on the slope lattice.
    hard = [
        fit_row(100, space, time, (int(hard_required[s, t]) + 1) // 2, pair_count, 0)
        for s, space in enumerate(SPACE_Q16) for t, time in enumerate(TIME_Q16)
    ]
    return fits, hard, strata, len(distances), obstruction


def design_radius(space, time, residual):
    return 2 * ((max(0, residual) + 1) // 2) + (space * DESIGN_CM + time * DESIGN_MS + Q16 - 1) // Q16


def fit_row(q, space, time, epsilon, pairs, violations):
    return {
        "quantile_pct": q, "lambda_q16_mC_per_cm": space, "nu_q16_mC_per_ms": time,
        "epsilon_per_mote_mC": epsilon, "pairs": pairs, "violations": violations,
        "violation_rate": violations / pairs,
    }


def eligible_lag_ms(fit, delta_mC, dist_cm):
    # Strict 2*(2*epsilon + ceil((space*d + time*lag)/Q16)) < delta.
    radius = (delta_mC - 1) // 2 - 2 * fit["epsilon_per_mote_mC"]
    spare = radius * Q16 - fit["lambda_q16_mC_per_cm"] * dist_cm
    if spare < 0:
        return -1
    rate = fit["nu_q16_mC_per_ms"]
    return min(FRESH_MS, spare // rate) if rate else FRESH_MS


def availability(fit, delta_mC, streams, distances):
    fresh = {i: np.zeros(len(rows[0]), dtype=np.int16) for i, rows in streams.items()}
    shared = [{i: np.zeros(len(rows[0]), dtype=np.int32) for i, rows in streams.items()}
              for _ in COHORTS_MS]
    for (i, j), dist in distances.items():
        lag = eligible_lag_ms(fit, delta_mC, dist)
        if lag < 0:
            continue
        for target, peer in ((i, j), (j, i)):
            t, s = streams[target][0], streams[peer][0]
            fresh[target] += (
                np.searchsorted(s, t, side="right") > np.searchsorted(s, t - lag, side="left")
            )
            end = np.searchsorted(t, s, side="right")
            for window, counts in zip(COHORTS_MS, shared):
                # A recorded peer acquisition stands in for one hypothetical poll.
                # Count all target observations still pending at that acquisition.
                first = np.searchsorted(t, s - min(lag, window - 1), side="left")
                counts[peer] += end - first
    peers = np.concatenate(tuple(fresh.values()))
    row = {
        "delta_mC": delta_mC, "target_observations": len(peers),
        "at_least_one": int((peers >= 1).sum()), "at_least_two": int((peers >= 2).sum()),
    }
    row["one_fraction"] = row["at_least_one"] / len(peers)
    row["two_fraction"] = row["at_least_two"] / len(peers)
    shares = []
    for window, counts in zip(COHORTS_MS, shared):
        distribution = np.bincount(np.concatenate(tuple(counts.values())))
        cdf = distribution.cumsum()
        shares.append({
            "cohort_ms": window, "poll_opportunities": int(cdf[-1]),
            "covered_observations": int(np.arange(len(distribution)) @ distribution),
            "at_least_one": int(cdf[-1] - distribution[0]),
            "at_least_two": int(cdf[-1] - distribution[:2].sum()),
            "p50_targets": int(np.searchsorted(cdf, nearest_rank(int(cdf[-1]), 50))),
            "p95_targets": int(np.searchsorted(cdf, nearest_rank(int(cdf[-1]), 95))),
            "max_targets": len(distribution) - 1,
        })
    row["shareability"] = shares
    return row


def meets_coverage(row):
    n = row["target_observations"]
    return row["at_least_one"] * 100 >= MIN_ONE_PCT * n and row["at_least_two"] * 100 >= MIN_TWO_PCT * n


def flattened(data):
    yield {"metric": "strict_gate", "pass": data["gate"]["strict_zero_violation_pass"],
           "min_one_peer_pct": MIN_ONE_PCT, "min_two_peers_pct": MIN_TWO_PCT,
           **data["gate"]["strict_obstruction"]}
    yield {"metric": "empirical_q98_gate", "pass": data["gate"]["empirical_q98_pass"],
           "min_one_peer_pct": MIN_ONE_PCT, "min_two_peers_pct": MIN_TWO_PCT}
    for strata in data["pair_strata"]:
        for variant in ("raw", "commissioned"):
            yield {"metric": "pair_stratum", "series": variant,
                   **{k: v for k, v in strata.items() if k not in ("raw", "commissioned")},
                   **strata[variant]}
    for fit in data["fits"] + data["zero_violation_lattice"]:
        parent = {k: v for k, v in fit.items() if k != "availability"}
        yield {"metric": "envelope", **parent}
        for row in fit["availability"]:
            yield {"metric": "availability", **parent,
                   **{k: v for k, v in row.items() if k != "shareability"}}
            for share in row["shareability"]:
                yield {"metric": "shareability", **parent, "delta_mC": row["delta_mC"], **share}


def main():
    raw = ROOT / "data/raw/intel_berkeley"
    dataset = load_intel_berkeley(raw / "data.txt.gz", raw / "mote_locs.txt", set(DATES))
    streams, offsets = commissioned_streams(dataset)
    locations = {i: (round(x * 100), round(y * 100)) for i, (x, y) in dataset.locations.items()}
    distances = {(i, j): distance_cm(locations[i], locations[j]) for i, j in combinations(streams, 2)}
    min_dist = min(distance_cm(locations[i], locations[j]) for i, j in combinations(locations, 2))
    fits, hard, strata, fit_sample, obstruction = fit_envelopes(streams, locations, offsets, min_dist)
    obstruction["rules_out_all_tested_deltas"] = 2 * obstruction["any_witness_radius_at_least_mC"] >= max(DELTAS_MC)
    for fit in fits + hard:
        fit["availability"] = [availability(fit, delta, streams, distances) for delta in DELTAS_MC]

    plausible = [(fit, row) for fit in fits for row in fit["availability"] if meets_coverage(row)]
    plausible_q98 = [item for item in plausible if item[0]["quantile_pct"] == 98]
    strict = [(fit, row) for fit in hard for row in fit["availability"] if meets_coverage(row)]
    if obstruction["rules_out_all_tested_deltas"]:
        assert all(row["at_least_one"] == 0 for fit in hard for row in fit["availability"])
    hard_best = min(hard, key=lambda fit: (
        -fit["availability"][-1]["at_least_two"], -fit["availability"][-1]["at_least_one"],
        design_radius(fit["lambda_q16_mC_per_cm"], fit["nu_q16_mC_per_ms"],
                      2 * fit["epsilon_per_mote_mC"]),
    ))

    def point(fit, row):
        return {k: v for k, v in fit.items() if k != "availability"} | row

    data = {
        "prefix_dates": DATES, "mapped_motes": len(locations), "observed_motes": len(streams),
        "same_mote_temporal_increments": {
            "matching": "One nearest strictly later observation per source and nominal lag, within 30000 ms",
            "rows": same_mote_increments(streams),
        },
        "phase2_operating_point": {
            **OPERATING_POINT, "prefix_dates": DATES,
            "temporal_rate_mC_per_min": OPERATING_POINT["nu_q16_mC_per_ms"] * 60_000 / Q16,
            "strict_horizon_at_3m_ms": ((1249 * Q16) - 300 * OPERATING_POINT["lambda_q16_mC_per_cm"])
                                      // OPERATING_POINT["nu_q16_mC_per_ms"],
        },
        "absent_motes": sorted(set(locations) - streams.keys()),
        "observations_per_mote": {i: len(rows[0]) for i, rows in streams.items()},
        "commissioning_offsets_mC": offsets,
        "commissioning_method": "Median per-mote deviation from contemporaneous spatial mean of per-mote 30 s bin medians, with at least two motes per bin",
        "pair_domain": "All unordered distinct-mote raw observation pairs at absolute lag <= 90000 ms, across prefix midnight boundaries",
        "freshness_ms": FRESH_MS, "cohort_windows_ms": COHORTS_MS, "fit_sample_pairs": fit_sample,
        "rate_denominator": Q16, "lambda_grid_q16_mC_per_cm": SPACE_Q16,
        "nu_grid_q16_mC_per_ms": TIME_Q16, "design_distance_cm": DESIGN_CM, "design_lag_ms": DESIGN_MS,
        "pair_strata": strata, "fits": fits, "zero_violation_lattice": hard,
        "gate": {
            "min_one_peer_pct": MIN_ONE_PCT, "min_two_peers_pct": MIN_TWO_PCT,
            "strict_zero_violation_pass": bool(strict), "empirical_q98_pass": bool(plausible_q98),
            "strict_obstruction": obstruction,
            "strict_operating_point": point(*min(strict, key=lambda p: p[1]["delta_mC"])) if strict else None,
            "empirical_operating_point": point(*min(
                plausible, key=lambda p: (-p[0]["quantile_pct"], p[1]["delta_mC"]),
            )) if plausible else None,
            "best_zero_violation_at_delta_3000_mC": point(hard_best, hard_best["availability"][-1]),
        },
    }
    out = ROOT / "results/v2/feasibility"
    out.mkdir(parents=True, exist_ok=True)
    (out / "prefix_feasibility.json").write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    rows = list(flattened(data))
    with (out / "prefix_feasibility.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(dict.fromkeys(k for row in rows for k in row)))
        writer.writeheader()
        writer.writerows(rows)

    print(f"{'/'.join(DATES)}  motes={len(streams)}/{len(locations)}  "
          f"observations={sum(len(v[0]) for v in streams.values()):,}  pairs={fits[0]['pairs']:,}")
    print("fit   lambda/Q16   nu/Q16  eps(mC)  violations        1.5 C       2.0 C       2.5 C       3.0 C")
    for fit in [*fits, hard_best]:
        coverage = "  ".join(f"{100 * a['one_fraction']:5.1f}/{100 * a['two_fraction']:4.1f}"
                             for a in fit["availability"])
        print(f"{fit['quantile_pct']:3}%  {fit['lambda_q16_mC_per_cm']:10d}  "
              f"{fit['nu_q16_mC_per_ms']:6d}  {fit['epsilon_per_mote_mC']:7d}  "
              f"{fit['violations']:10,d}      {coverage}")
    print(f"Coverage columns show >=1/>=2 peers (%). Strict gate {'PASS' if strict else 'FAIL'}"
          f" and 98% empirical gate {'PASS' if plausible_q98 else 'FAIL'} at {MIN_ONE_PCT}%/{MIN_TWO_PCT}%.")
    if obstruction["rules_out_all_tested_deltas"]:
        print(f"Zero-violation witness radius bound: {obstruction['any_witness_radius_at_least_mC']:,} mC"
              f" (motes {obstruction['mote_i']}/{obstruction['mote_j']},"
              f" {obstruction['pair_commissioned_diff_mC']:,} mC at"
              f" {obstruction['pair_distance_cm']} cm and 0 ms).")


if __name__ == "__main__":
    main()
