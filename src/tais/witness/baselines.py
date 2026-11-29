"""Prefix-fitted schedulers and causal gateway decoders for the radio replay."""

from dataclasses import dataclass
from math import exp
from statistics import median

import numpy as np

from tais.real_data.spatial_identifiability import SpatialParams

from .core import Certificate, Evaluation

WITNESS = "Witness-Sched"
PASSIVE = "Passive-Witness"
WHITTLE = "Whittle-AoI"
CORRELATED = "Correlated-AoI"
INNOVATION = "Innovation-Trigger"
KALMAN = "Spatial-Kalman-Active"
PCA = "Dynamic-PCA"
CONFORMAL = "Adaptive-Conformal-AgeBlind"
V1 = "TAIS-v1-JALC+KNN"
ORACLE = "Oracle-Dense-Ref"
POLICIES = (WITNESS, PASSIVE, WHITTLE, CORRELATED, INNOVATION, KALMAN, PCA, CONFORMAL, V1, ORACLE)
WITNESS_POLICIES = frozenset((WITNESS, PASSIVE, WHITTLE, CORRELATED, INNOVATION, ORACLE))
MINUTE = 60_000
SLOT = 2 * MINUTE
PAIR_GRID_MS = 30_000
PAIR_FRESH_MS = 45_000
PAIR_MIN_OVERLAP = 100
PAIR_PERCENTILE = 98


@dataclass
class Models:
    correlation: np.ndarray
    latent: np.ndarray
    latent_q: np.ndarray
    bias_q: np.ndarray
    noise: np.ndarray
    initial: np.ndarray
    pca_mean: np.ndarray
    pca_scale: np.ndarray
    pca_loadings: np.ndarray
    pca_threshold: np.ndarray
    conformal_scores: np.ndarray
    innovation_scale: np.ndarray
    cohort_centers: tuple
    pair_bounds_mC: np.ndarray
    pair_overlap: np.ndarray
    pair_offsets_mC: tuple


def causal_grid(streams, count, end, step=SLOT, freshness=SLOT):
    ticks = np.arange(step, end + 1, step)
    values = np.full((len(ticks), count), np.nan)
    for mote, (times, samples) in streams.items():
        times = np.asarray(times)
        idx = np.searchsorted(times, ticks, side="left") - 1
        safe = np.maximum(0, idx)
        valid = (idx >= 0) & (ticks - times[safe] <= freshness)
        values[valid, mote] = np.asarray(samples)[safe[valid]]
    return values


def fit_models(streams, distances, end, session_start, session_length=3 * 60 * MINUTE):
    """Shared latent field and robust residual calibration on chronological prefix slices."""
    n = len(distances)
    grid = causal_grid(streams, n, end)
    split = 2 * len(grid) // 3
    train = grid[:split]
    delta = np.diff(train, axis=0)
    observed = np.isfinite(delta).any(axis=0)
    pair_data = np.nan_to_num(delta[:, observed] - np.nanmedian(delta[:, observed], axis=0))
    corr = np.zeros((n, n))
    norm = (pair_data ** 2).sum(axis=0) ** .5
    scaled = pair_data / np.maximum(1, norm)
    corr[np.ix_(observed, observed)] = (scaled.T @ scaled) ** 2
    np.fill_diagonal(corr, 1)
    measured = np.isfinite(train).any(axis=0)
    mean = np.full(n, np.nanmedian(train))
    mean[measured] = np.nanmedian(train[:, measured], axis=0)
    filled = np.where(np.isfinite(grid), grid, mean)
    centered = filled - mean
    _, _, vt = np.linalg.svd(centered[:split], full_matrices=False)
    latent = vt[:3].T.copy()
    factors = centered @ latent
    residual = centered - factors @ latent.T
    noise = np.maximum(160**2, (np.median(abs(residual[:split]), axis=0) * 1.4826) ** 2)
    latent_q = np.maximum(30**2, np.median(np.diff(factors[:split], axis=0)**2, axis=0)) / SLOT
    bias_q = np.maximum(140**2, np.median(np.diff(residual[:split], axis=0)**2, axis=0)) / SLOT

    lagged = np.column_stack((filled[1:], filled[:-1]))
    location = np.median(lagged[:split - 1], axis=0)
    scale = np.maximum(180, np.median(abs(lagged[:split - 1] - location), axis=0) * 1.4826)
    z = (lagged - location) / scale
    _, _, vt = np.linalg.svd(z[:split - 1], full_matrices=False)
    loadings = vt[:5].T.copy()
    projected = z[split - 1:] @ loadings @ loadings.T
    # Leave-one-coordinate-out residuals for calibration match the online isolation score.
    leverage = (loadings[:n] ** 2).sum(axis=1)
    pca_res = abs(z[split - 1:, :n] - projected[:, :n]) * scale[:n] / (1 - leverage)
    pca_threshold = np.maximum(950, np.quantile(pca_res, .99, axis=0))

    neighbors = np.argsort(distances, axis=1)[:, 1:7]
    con = np.empty((len(grid) - split, n))
    for i, peers in enumerate(neighbors):
        con[:, i] = abs(filled[split:, i] - np.median(filled[split:, peers], axis=1))
    innovation_scale = np.full(n, 150.)
    innovation_scale[observed] = np.maximum(100, np.nanquantile(abs(delta[:, observed]), .90, axis=0))
    coverage = np.isfinite(grid).mean(axis=0)
    centers = tuple(i for i in range(n) if coverage[i] >= .7
                    and sum(coverage[j] >= .7 and distances[i, j] <= 600
                            for j in neighbors[i]) >= 5)
    time_of_day = session_start // SLOT
    day_slots = 86_400_000 // SLOT
    initial = filled[time_of_day + np.arange(0, len(grid) // day_slots) * day_slots]
    pairs = causal_grid(streams, n, end, PAIR_GRID_MS, PAIR_FRESH_MS)
    pair_ticks = (np.arange(1, len(pairs) + 1) * PAIR_GRID_MS - 1) % 86_400_000 + 1
    pairs = pairs[(pair_ticks > session_start) & (pair_ticks <= session_start + session_length)]
    pair_bounds = np.full((n, n), -1, dtype=np.int64)
    pair_overlap = np.zeros((n, n), dtype=np.int64)
    offsets = [[None] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            differences = pairs[:, i] - pairs[:, j]
            signed = differences[np.isfinite(differences)]
            if len(signed):
                offsets[i][j] = int(np.median(signed))
                offsets[j][i] = -offsets[i][j]
            samples = abs(signed)
            pair_overlap[i, j] = pair_overlap[j, i] = len(samples)
            if len(samples) >= PAIR_MIN_OVERLAP:
                rank = (PAIR_PERCENTILE * len(samples) + 99) // 100 - 1
                pair_bounds[i, j] = pair_bounds[j, i] = int(np.partition(samples, rank)[rank])
    return Models(corr, latent, latent_q, bias_q, noise, np.median(initial, axis=0),
                  location, scale, loadings, pca_threshold, np.sort(con, axis=0),
                  innovation_scale, centers, pair_bounds, pair_overlap, tuple(map(tuple, offsets)))


class Innovation:
    """Closed-loop exponential-quadratic send rule and ACK-synchronized predictor."""

    def __init__(self, scale):
        self.scale = scale
        self.confirmed = None

    def offer(self, value, tick, uniform, interval):
        if self.confirmed is None:
            return True
        time, previous = self.confirmed
        age = tick - time
        # Age-dependent uncertainty allows refresh under quiet conditions.
        width = self.scale * (1 + age / (15 * MINUTE)) ** .5
        send = 1 - exp(-.5 * ((value - previous) / (5 * width)) ** 2)
        return age >= interval or uniform < send


class SpatialKalman:
    """Random-walk shared field and mote biases with elapsed-time covariance updates."""

    def __init__(self, models):
        self.model = models
        self.n, self.k = models.latent.shape
        self.state = np.zeros(self.n + self.k)
        self.cov = np.diag(np.r_[np.full(self.k, 2500.**2), models.noise.copy()])
        self.q = np.r_[models.latent_q, models.bias_q]
        self.diagonal = np.diag_indices_from(self.cov)
        self.time = 0

    def advance(self, now):
        if now > self.time:
            self.cov[self.diagonal] += (now - self.time) * self.q
            self.time = now

    def observe(self, mote, value, sample, now, normal):
        self.advance(now)
        model = self.model
        h = model.latent[mote]
        bias = self.k + mote
        cross = self.cov[:, :self.k] @ h + self.cov[:, bias]
        measurement = (h @ cross[:self.k] + cross[bias] + model.noise[mote]
                       + (now - sample) * (model.bias_q[mote] + (h*h) @ model.latent_q))
        innovation = value - model.initial[mote] - h @ self.state[:self.k] - self.state[bias]
        self.state += cross * (innovation / measurement)
        self.cov -= np.outer(cross, cross) / measurement
        field = model.initial[mote] + h @ self.state[:self.k]
        fault = abs(self.state[bias]) >= max(900, 2.1 * self.cov[bias, bias] ** .5)
        return Evaluation(Certificate.FAULT if fault else Certificate.HEALTHY,
                          physical_excursion=abs(field - normal) >= 1250)

    def reduction(self, now, targets):
        self.advance(now)
        cross = self.cov[:, :self.k] @ self.model.latent.T + self.cov[:, self.k:]
        var = ((self.model.latent.T * cross[:self.k]).sum(axis=0)
               + cross[self.k:].diagonal() + self.model.noise)
        return (cross[self.k:][targets] ** 2).sum(axis=0) / var


class DynamicPCA:
    def __init__(self, models):
        self.models = models

    def evaluate(self, target, value, current, previous, normal):
        model = self.models
        x = np.r_[current, previous]
        x[target] = np.nan
        mask = np.isfinite(x)
        if mask.sum() < 6:
            return Evaluation(Certificate.UNRESOLVED)
        h = model.pca_loadings[mask]
        z = (x[mask] - model.pca_mean[mask]) / model.pca_scale[mask]
        scores = np.linalg.solve(h.T @ h + .15 * np.eye(h.shape[1]), h.T @ z)
        prediction = model.pca_mean[target] + model.pca_scale[target] * (model.pca_loadings[target] @ scores)
        fault = abs(value - prediction) > model.pca_threshold[target]
        return Evaluation(Certificate.FAULT if fault else Certificate.HEALTHY,
                          physical_excursion=abs(prediction - normal) >= 1250)


class AdaptiveConformal:
    def __init__(self, models):
        self.scores = models.conformal_scores
        self.alpha = np.full(len(models.initial), .05)

    def evaluate(self, target, value, peers, normal):
        if len(peers) < 2:
            return Evaluation(Certificate.UNRESOLVED)
        estimate = median(peers)
        scores = self.scores[:, target]
        level = self.alpha[target]
        rank = int(np.ceil((len(scores) + 1) * (1 - level))) - 1
        threshold = scores[rank] if 0 <= rank < len(scores) else (float("inf") if rank >= len(scores) else -1)
        error = abs(value - estimate) > threshold
        self.alpha[target] += .003 * (.05 - error)
        return Evaluation(Certificate.FAULT if error else Certificate.HEALTHY,
                          physical_excursion=abs(estimate - normal) >= 1250)


def whittle_linear(age, success, slot):
    """Tripathi–Modiano linear age-cost index, in decision-slot units."""
    age = age / slot + 1
    return age + success * age * (age - 1) / 2


V1_SPATIAL = SpatialParams()
