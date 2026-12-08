#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""C 组：`mapC` 标定器（P2 v1.3）。

用真实录音的 onset 与事件集的 `performanceSec` 建立 `performanceSec → audioSec`
映射（全局仿射或连续分段仿射），带独立验证与可复算证据。

验证纪律（冻结）
----------------
- 拟合集：前 80% 内的偶数 2 s 块；
- 验证集 A：前 80% 内的奇数 2 s 块；
- 验证集 B：末尾 20% 连续段，完全隔离；
- 三组按 performanceSec 划分、事件 ID 两两无交集；
- 模型选择只用拟合集；验证集只做最终验收。

只有同时满足 capabilities 阈值才写 `comparability="verified"`。
阈值是验收标准，不是调参目标；不达标即拒绝。

用法：
  python calibrate_mapc.py --audio <wav> --events <json> --out <mapc.json>
      [--audio-sha256 HEX] [--report <report.json>]
退出码：0 产出；2 拒绝（stdout 输出拒绝码）。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import wave
from pathlib import Path

import numpy as np

HOP = 0.010  # onset 包络 10 ms 栅格
CALIBRATOR_VERSION = "calib-1.1.0"
SCHEMA_VERSION = "p2-v1.3"

CAPABILITIES = {
    "coverageMin": 0.90,
    "minAnchors": 200,
    "residualP95MaxSec": 0.030,
    "validationResidualP95MaxSec": 0.030,
    "slopeAcceptedRange": [0.95, 1.05],
    "maxSegments": 8,
    "onsetSearchWindowSec": 0.25,
}

REJECT_CODES = {
    "AUDIO_UNRESOLVED",
    "NO_PERFORMANCE_SOURCE",
    "ALIGN_LOW_CONFIDENCE",
    "INSUFFICIENT_ANCHORS",
    "MAP_SLOPE_OUT_OF_CAPABILITY",
    "VALIDATION_FAILED",
    "UNSOLVABLE_MAP",
    "EVIDENCE_INVALID",
}


class CalibrationError(Exception):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


# ---------------------------------------------------------------- 音频 / onset


def read_wav_mono(path: Path) -> tuple[np.ndarray, int]:
    """96k/24bit/2ch -> 单声道 float32。只在内存里做，不落盘。"""
    with wave.open(str(path), "rb") as handle:
        channels = handle.getnchannels()
        sample_rate = handle.getframerate()
        width = handle.getsampwidth()
        frames = handle.getnframes()
        raw = handle.readframes(frames)
    if width != 3:
        raise CalibrationError("AUDIO_UNRESOLVED", f"expected 24-bit PCM, got {width * 8}-bit")
    data = np.frombuffer(raw, dtype=np.uint8).reshape(-1, width)
    values = (
        data[:, 0].astype(np.int32)
        | (data[:, 1].astype(np.int32) << 8)
        | (data[:, 2].astype(np.int32) << 16)
    )
    values = np.where(values >= 1 << 23, values - (1 << 24), values).astype(np.float32)
    values /= float(1 << 23)
    if channels > 1:
        values = values.reshape(-1, channels).mean(axis=1)
    return values, sample_rate


def onset_envelope(mono: np.ndarray, sample_rate: int, target_sr: int = 16000) -> tuple[np.ndarray, float]:
    factor = max(1, sample_rate // target_sr)
    usable = (len(mono) // factor) * factor
    x = mono[:usable].reshape(-1, factor).mean(axis=1)
    frame, hop = 512, 160
    if len(x) <= frame:
        raise CalibrationError("AUDIO_UNRESOLVED", "audio too short")
    windows = np.lib.stride_tricks.sliding_window_view(x, frame)[::hop]
    window = np.hanning(frame).astype(np.float32)
    magnitude = np.abs(np.fft.rfft(windows * window, axis=1))
    flux = np.maximum(0.0, np.diff(magnitude, axis=0)).sum(axis=1)
    kernel = np.ones(21) / 21.0
    local_mean = np.convolve(flux, kernel, mode="same")
    env = np.maximum(0.0, flux - local_mean)
    peak = float(env.max())
    if peak <= 0:
        raise CalibrationError("ALIGN_LOW_CONFIDENCE", "onset envelope is flat")
    env = env / peak
    hop_sec = hop / target_sr
    return env, hop_sec


def detect_onsets(env: np.ndarray, hop_sec: float) -> np.ndarray:
    if len(env) < 3:
        return np.zeros(0)
    threshold = float(env.mean() + env.std())
    candidates = np.where(
        (env[1:-1] > env[:-2]) & (env[1:-1] >= env[2:]) & (env[1:-1] > threshold)
    )[0] + 1
    kept = []
    last = -1
    min_gap = max(1, int(round(0.030 / hop_sec)))
    for index in candidates:
        if index - last >= min_gap:
            kept.append(int(index))
            last = index
    return np.asarray(kept, dtype=float) * hop_sec


def env_from_peaks(peaks: np.ndarray, duration: float, hop_sec: float = HOP) -> np.ndarray:
    size = int(duration / hop_sec) + 3
    env = np.zeros(size)
    indices = np.rint(np.asarray(peaks, dtype=float) / hop_sec).astype(int)
    indices = indices[(indices >= 0) & (indices < size)]
    np.add.at(env, indices, 1.0)
    return env


def impulse_hist(times: np.ndarray, size: int, hop_sec: float = HOP) -> np.ndarray:
    hist = np.zeros(size)
    indices = np.rint(np.asarray(times, dtype=float) / hop_sec).astype(int)
    indices = indices[(indices >= 0) & (indices < size)]
    np.add.at(hist, indices, 1.0)
    return hist


def scan_offset(env: np.ndarray, hist: np.ndarray, max_shift_sec: float = 2.0, hop_sec: float = HOP):
    """score(s) = Σ hist[i]·env[i+s]；返回 (best_shift, best_score, ratio)。"""
    max_shift = int(round(max_shift_sec / hop_sec))
    size = len(env)
    scores = {}
    for shift in range(-max_shift, max_shift + 1):
        # score(s) = Σ_i hist[i] · env[i + s]
        if shift >= 0:
            score = float(np.dot(hist[: size - shift], env[shift:]))
        else:
            score = float(np.dot(hist[-shift:], env[: size + shift]))
        scores[shift] = score
    best_shift = max(scores, key=lambda key: (scores[key], -abs(key)))
    exclusion = max(1, int(round(0.050 / hop_sec)))
    second = max(
        (value for shift, value in scores.items() if abs(shift - best_shift) > exclusion),
        default=0.0,
    )
    ratio = scores[best_shift] / second if second > 0 else float("inf")
    return best_shift * hop_sec, scores[best_shift], ratio


# ---------------------------------------------------------------- 拟合


def match_predicted(perf: np.ndarray, onsets: np.ndarray, predicted: np.ndarray, window: float):
    if len(onsets) == 0:
        return np.zeros(len(perf), dtype=bool), np.full(len(perf), np.inf), np.zeros(len(perf))
    right = np.searchsorted(onsets, predicted)
    candidates = np.stack(
        [
            onsets[np.clip(right - 1, 0, len(onsets) - 1)],
            onsets[np.clip(right, 0, len(onsets) - 1)],
            onsets[np.clip(right + 1, 0, len(onsets) - 1)],
        ],
        axis=1,
    )
    distances = np.abs(candidates - predicted[:, None])
    choice = np.argmin(distances, axis=1)
    best_distance = distances[np.arange(len(predicted)), choice]
    best_onset = candidates[np.arange(len(predicted)), choice]
    return best_distance <= window, best_distance, best_onset


def match_events(perf: np.ndarray, onsets: np.ndarray, a: float, b: float, window: float):
    return match_predicted(perf, onsets, a * perf + b, window)


def robust_affine(perf: np.ndarray, onset: np.ndarray) -> tuple[float, float]:
    """Theil–Sen 近似：确定性抽样 + 成对斜率中位数。不用 RANSAC 共识。"""
    n = len(perf)
    sample_n = min(n, 120)
    index = np.linspace(0, n - 1, sample_n).astype(int)
    p = perf[index]
    o = onset[index]
    slopes = []
    for i in range(sample_n):
        for j in range(i + 1, sample_n):
            dp = p[j] - p[i]
            if dp > 1e-9:
                slopes.append((o[j] - o[i]) / dp)
    if not slopes:
        raise CalibrationError("UNSOLVABLE_MAP", "not enough distinct event times")
    a = float(np.median(slopes))
    b = float(np.median(o - a * p))
    return a, b


def coarse_align(perf: np.ndarray, onsets: np.ndarray, window: float) -> tuple[float, float, dict]:
    env = env_from_peaks(onsets, float(perf.max()) + 5.0)
    hist = impulse_hist(perf, len(env))
    offset, peak, ratio = scan_offset(env, hist)
    a, b = 1.0, offset
    for _ in range(4):
        ok, _, matched = match_events(perf, onsets, a, b, window)
        if ok.sum() < 50:
            break
        a, b = robust_affine(perf[ok], matched[ok])
    hist_a = impulse_hist(a * perf, len(env))
    _, _, ratio = scan_offset(env, hist_a)
    return a, b, {"offsetPeakRatio": ratio, "initialPeakScore": peak}


def pitch_group_observations(
    perf: np.ndarray,
    pitches: np.ndarray,
    mono: np.ndarray,
    sample_rate: int,
    onsets: np.ndarray,
    capabilities: dict,
) -> tuple[np.ndarray, tuple[float, float, dict], dict]:
    """Build ordered, pitch-conditioned onset observations; fit only on fit groups."""
    perf = np.asarray(perf, dtype=float)
    pitches = np.asarray(pitches, dtype=int)
    if len(perf) != len(pitches) or np.any(pitches < 0) or np.any(pitches > 127):
        raise CalibrationError("NO_PERFORMANCE_SOURCE", "invalid or missing MIDI pitches")
    fit_mask, val_a_mask, val_b_mask = split_events(perf)
    split_code = np.where(fit_mask, 0, np.where(val_a_mask, 1, 2))

    # Notes within 10 ms can share a physical attack. Never merge across split boundaries.
    group_id = np.full(len(perf), -1, dtype=int)
    members: list[list[int]] = []
    for index in np.argsort(perf, kind="stable"):
        index = int(index)
        if (
            not members
            or split_code[index] != split_code[members[-1][-1]]
            or perf[index] - perf[members[-1][0]] > 0.010
        ):
            members.append([index])
        else:
            members[-1].append(index)
        group_id[index] = len(members) - 1
    group_times = np.array([float(np.median(perf[group])) for group in members])
    group_pitches = [np.unique(pitches[group]) for group in members]
    group_splits = np.array([split_code[group[0]] for group in members])

    target_sr = 16000
    factor = max(1, sample_rate // target_sr)
    usable = (len(mono) // factor) * factor
    x = mono[:usable].reshape(-1, factor).mean(axis=1)
    effective_sr = sample_rate / factor
    frame, hop, nfft = 1024, 80, 2048
    if len(x) <= frame:
        raise CalibrationError("AUDIO_UNRESOLVED", "audio too short for pitch onset analysis")
    windows = np.lib.stride_tricks.sliding_window_view(x, frame)[::hop]
    spectrum = np.fft.rfft(windows * np.hanning(frame), n=nfft, axis=1)
    magnitude = np.log1p(np.abs(spectrum))
    flux = np.maximum(0.0, np.diff(magnitude, axis=0))
    activation = np.zeros((len(flux), 128), dtype=np.float32)
    bin_hz = effective_sr / nfft
    for pitch in np.unique(pitches):
        f0 = 440.0 * (2 ** ((int(pitch) - 69) / 12))
        for harmonic in range(1, 9):
            center = int(round(f0 * harmonic / bin_hz))
            if center >= flux.shape[1] - 1:
                break
            band = flux[:, max(0, center - 1):center + 2].max(axis=1)
            activation[:, pitch] += (band / harmonic).astype(np.float32)
    if len(activation) > 2:
        activation[1:-1] = (activation[:-2] + activation[1:-1] + activation[2:]) / 3.0
    times = (np.arange(len(activation)) + 1) * hop / effective_sr

    # Scale pitch activations using fit events only.
    init_a, init_b, init_diag = coarse_align(
        perf[fit_mask], onsets, float(capabilities["onsetSearchWindowSec"])
    )
    scales = np.ones(128, dtype=np.float32)
    fit_indices = np.flatnonzero(fit_mask)
    for pitch in np.unique(pitches[fit_mask]):
        values = []
        for index in fit_indices[pitches[fit_indices] == pitch]:
            target = init_a * perf[index] + init_b
            left = int(np.searchsorted(times, target - 0.12))
            right = int(np.searchsorted(times, target + 0.12, side="right"))
            if right > left:
                values.append(float(activation[left:right, pitch].max()))
        if values:
            scales[pitch] = max(float(np.percentile(values, 50)), 1e-7)

    def group_curve(group_index: int) -> np.ndarray:
        return sum(
            (activation[:, pitch] / scales[pitch] for pitch in group_pitches[group_index]),
            np.zeros(len(times), dtype=np.float32),
        )

    def ordered_peaks(group_indices: np.ndarray, targets: np.ndarray, radius: float) -> np.ndarray:
        candidate_times, candidate_costs, backrefs = [], [], []
        previous_times = previous_costs = None
        for group_index, target in zip(group_indices, targets):
            curve = group_curve(int(group_index))
            left = int(np.searchsorted(times, target - radius))
            right = int(np.searchsorted(times, target + radius, side="right"))
            if right - left < 3:
                raise CalibrationError("ALIGN_LOW_CONFIDENCE", "pitch search window is empty")
            local = curve[left:right]
            peaks = np.flatnonzero(
                (local[1:-1] >= local[:-2]) & (local[1:-1] > local[2:])
            ) + 1
            if not len(peaks):
                peaks = np.array([int(np.argmax(local))])
            choices = times[left + peaks]
            strengths = curve[left + peaks]
            max_strength = max(float(strengths.max()), 1e-12)
            costs = ((choices - target) / 0.030) ** 2 - 0.02 * np.log(
                np.maximum(strengths, 1e-12) / max_strength
            )
            if previous_times is None:
                back = np.full(len(choices), -1, dtype=int)
                total = costs
            else:
                prefix_cost = np.minimum.accumulate(previous_costs)
                prefix_arg = np.empty(len(previous_costs), dtype=int)
                best = 0
                for candidate_index in range(len(previous_costs)):
                    if previous_costs[candidate_index] < previous_costs[best]:
                        best = candidate_index
                    prefix_arg[candidate_index] = best
                limits = np.searchsorted(previous_times, choices, side="right") - 1
                back = np.full(len(choices), -1, dtype=int)
                valid = limits >= 0
                back[valid] = prefix_arg[limits[valid]]
                total = np.full(len(choices), np.inf)
                total[valid] = costs[valid] + prefix_cost[limits[valid]]
            candidate_times.append(choices)
            candidate_costs.append(costs)
            backrefs.append(back)
            previous_times, previous_costs = choices, total
        if not candidate_times:
            return np.zeros(0)
        current = int(np.argmin(previous_costs))
        selected = np.empty(len(candidate_times))
        for group_index in range(len(candidate_times) - 1, -1, -1):
            selected[group_index] = candidate_times[group_index][current]
            if group_index:
                current = int(backrefs[group_index][current])
                if current < 0:
                    raise CalibrationError("ALIGN_LOW_CONFIDENCE", "no ordered pitch-onset path")
        return selected

    fit_groups = np.flatnonzero(group_splits == 0)
    a, b = init_a, init_b
    for _ in range(4):
        observed = ordered_peaks(fit_groups, a * group_times[fit_groups] + b, 0.16)
        a, b = robust_affine(group_times[fit_groups], observed)

    observations = np.full(len(group_times), np.nan)
    for split in (0, 1, 2):
        group_indices = np.flatnonzero(group_splits == split)
        observations[group_indices] = ordered_peaks(
            group_indices, a * group_times[group_indices] + b,
            float(capabilities["onsetSearchWindowSec"]),
        )
    if not np.isfinite(observations).all() or np.any(np.diff(observations) < 0):
        inversions = int(np.sum(np.diff(observations) < 0))
        raise CalibrationError(
            "ALIGN_LOW_CONFIDENCE", f"pitch-onset assignments missing or non-monotone ({inversions})"
        )
    diagnostics = {
        "pitchGroupCount": int(len(group_times)),
        "pitchGroupingWindowSec": 0.010,
        "pitchFeatureHopSec": round(float(hop / effective_sr), 6),
        "pitchAlignment": "fit-only affine; split-wise monotone harmonic-flux groups",
    }
    return observations, (a, b, init_diag), diagnostics


def split_events(perf: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """前 80% 偶数块拟合 / 奇数块验证 A；末尾 20% 验证 B。返回布尔掩码。"""
    p_max = float(perf.max())
    horizon = p_max * 0.8
    in_front = perf < horizon
    block = np.floor(perf / 2.0).astype(int)
    fit = in_front & (block % 2 == 0)
    val_a = in_front & (block % 2 == 1)
    val_b = ~in_front
    return fit, val_a, val_b


def percentile(values: np.ndarray, q: float) -> float:
    if len(values) == 0:
        return float("inf")
    return float(np.percentile(values, q))


def interp_weights(perf: np.ndarray, knots: np.ndarray) -> np.ndarray:
    perf = np.asarray(perf, dtype=float)
    j = np.clip(np.searchsorted(knots, perf) - 1, 0, len(knots) - 2)
    w = (perf - knots[j]) / (knots[j + 1] - knots[j])
    weights = np.zeros((len(perf), len(knots)))
    rows = np.arange(len(perf))
    weights[rows, j] = 1.0 - w
    weights[rows, j + 1] = w
    return weights


def eval_piecewise(perf: np.ndarray, knots: np.ndarray, values: np.ndarray) -> np.ndarray:
    perf = np.asarray(perf, dtype=float)
    result = np.interp(perf, knots, values)
    left = perf < knots[0]
    right = perf > knots[-1]
    if left.any():
        slope = (values[1] - values[0]) / (knots[1] - knots[0])
        result[left] = values[0] + (perf[left] - knots[0]) * slope
    if right.any():
        slope = (values[-1] - values[-2]) / (knots[-1] - knots[-2])
        result[right] = values[-1] + (perf[right] - knots[-1]) * slope
    return result


def piecewise_segments(knots: np.ndarray, values: np.ndarray) -> list[dict]:
    segments = []
    for index in range(len(knots) - 1):
        span = knots[index + 1] - knots[index]
        slope = (values[index + 1] - values[index]) / span
        intercept = values[index] - slope * knots[index]
        segments.append({"p0": float(knots[index]), "a": float(slope), "b": float(intercept)})
    return segments


def fit_piecewise(perf: np.ndarray, onset: np.ndarray, max_segments: int, horizon: float):
    start = math.floor(float(perf.min()) / 10.0) * 10.0
    stop = math.ceil(horizon / 10.0) * 10.0
    knots = np.arange(start, stop + 10.0, 10.0)
    if len(knots) - 1 > max_segments:
        knots = np.linspace(start, stop, max_segments + 1)
    weights = interp_weights(perf, knots)
    values, *_ = np.linalg.lstsq(weights, onset, rcond=None)
    return knots, values


# ---------------------------------------------------------------- 核心


def block_offsets(perf: np.ndarray, onsets: np.ndarray, a: float, b: float,
                  horizon: float, block: float = 4.0, search: float = 0.30):
    """块级偏移：用整块事件的求和相关找局部偏移，避开逐事件邻音错配。"""
    env = env_from_peaks(onsets, horizon + 5.0)
    env = np.convolve(env, np.ones(3) / 3.0, mode="same")
    size = len(env)
    offsets = []
    for start in np.arange(0.0, horizon, block):
        mask = (perf >= start) & (perf < start + block)
        if int(mask.sum()) < 6:
            continue
        base = a * perf[mask] + b
        best_score, best_shift = -1.0, 0.0
        for shift in np.arange(-search, search + 1e-9, HOP):
            indices = np.rint((base + shift) / HOP).astype(int)
            indices = indices[(indices >= 0) & (indices < size)]
            score = float(env[indices].sum())
            if score > best_score:
                best_score, best_shift = score, float(shift)
        offsets.append((float(start + block / 2.0), best_shift))
    return offsets


def piecewise_from_blocks(offsets: list[tuple[float, float]], a: float, b: float,
                          horizon: float, max_segments: int):
    centers = np.array([center for center, _ in offsets])
    values_at_centers = np.array([a * center + b + shift for center, shift in offsets])
    start = math.floor(float(centers.min()) / 10.0) * 10.0
    stop = math.ceil(horizon / 10.0) * 10.0
    knots = np.arange(start, stop + 10.0, 10.0)
    if len(knots) - 1 > max_segments:
        knots = np.linspace(start, stop, max_segments + 1)
    weights = interp_weights(centers, knots)
    values, *_ = np.linalg.lstsq(weights, values_at_centers, rcond=None)
    return knots, values
    return {
        "type": "affine",
        "segments": [{"p0": 0.0, "a": float(a), "b": float(b)}],
    }


def build_map(a: float, b: float) -> dict:
    return {
        "type": "affine",
        "segments": [{"p0": 0.0, "a": float(a), "b": float(b)}],
    }


def map_apply(mapping: dict, perf: np.ndarray) -> np.ndarray:
    perf = np.asarray(perf, dtype=float)
    if mapping["type"] == "affine":
        segment = mapping["segments"][0]
        return segment["a"] * perf + segment["b"]
    knots = np.array([segment["p0"] for segment in mapping["segments"]] + [mapping["segments"][-1]["p0"] + 10.0])
    # 由 segments 还原节点值：t(p0)=a*p0+b，用段首值；最后一段右端点由斜率外推。
    values = np.array([segment["a"] * segment["p0"] + segment["b"] for segment in mapping["segments"]])
    last = mapping["segments"][-1]
    knots[-1] = last["p0"] + 10.0
    values = np.append(values, last["a"] * knots[-1] + last["b"])
    return eval_piecewise(perf, knots, values)


def calibrate_from_peaks(perf: np.ndarray, onsets: np.ndarray, caps: dict | None = None,
                        event_ids: list[str] | None = None,
                        initial_fit: tuple[float, float, dict] | None = None) -> dict:
    capabilities = dict(CAPABILITIES if caps is None else caps)
    perf = np.asarray(perf, dtype=float)
    onsets = np.asarray(onsets, dtype=float)
    if len(perf) == 0:
        raise CalibrationError("NO_PERFORMANCE_SOURCE", "no events")
    if len(onsets) == 0:
        raise CalibrationError("ALIGN_LOW_CONFIDENCE", "no onsets")

    window = float(capabilities["onsetSearchWindowSec"])
    fit_mask, val_a_mask, val_b_mask = split_events(perf)

    # ---- 粗对齐只用拟合集，验证集不参与
    if initial_fit is None:
        a, b, c0 = coarse_align(perf[fit_mask], onsets, window)
    else:
        a, b, c0 = initial_fit

    ok_all, dist_all, _ = match_events(perf, onsets, a, b, window)
    p_min, p_max = float(perf.min()), float(perf.max())
    span = max(p_max - p_min, 1e-9)
    first = perf <= p_min + 0.1 * span
    last = perf >= p_max - 0.1 * span
    c0["coverageFirst10"] = float(ok_all[first].mean()) if first.any() else 0.0
    c0["coverageLast10"] = float(ok_all[last].mean()) if last.any() else 0.0
    matched_distances = dist_all[ok_all]
    c0["matchDistanceP50"] = percentile(matched_distances, 50)
    c0["matchDistanceP95"] = percentile(matched_distances, 95)

    if c0["offsetPeakRatio"] < 1.5:
        raise CalibrationError(
            "ALIGN_LOW_CONFIDENCE", f"offset peak ratio {c0['offsetPeakRatio']:.3f} < 1.5"
        )
    if c0["coverageFirst10"] < 0.2 or c0["coverageLast10"] < 0.2:
        raise CalibrationError(
            "ALIGN_LOW_CONFIDENCE",
            f"edge coverage {c0['coverageFirst10']:.3f}/{c0['coverageLast10']:.3f}",
        )
    if c0["matchDistanceP95"] > 0.15:
        raise CalibrationError(
            "ALIGN_LOW_CONFIDENCE", f"match distance P95 {c0['matchDistanceP95']:.3f}s"
        )

    # ---- 拟合集最终拟合（迭代重匹配，降低密集音符邻音错配）
    horizon = float(perf.max()) * 0.8

    def refine_affine():
        aa, bb = a, b
        ok, _, matched = match_events(perf, onsets, aa, bb, window)
        ok &= fit_mask
        for _ in range(3):
            if ok.sum() < 50:
                break
            aa, bb = robust_affine(perf[ok], matched[ok])
            ok2, _, matched2 = match_predicted(perf, onsets, aa * perf + bb, window)
            ok2 &= fit_mask
            ok, matched = ok2, matched2
        residual = matched[ok] - (aa * perf[ok] + bb)
        return aa, bb, ok, residual

    def refine_piecewise(start_a: float, start_b: float, offsets: list[tuple[float, float]]):
        if len(offsets) < 4:
            return None
        knots, values = piecewise_from_blocks(
            offsets, start_a, start_b, horizon, int(capabilities["maxSegments"])
        )
        if np.any(np.diff(values) <= 0):
            return None
        # 2) 用分段预测在拟合集上做逐事件精修；验证集不参与
        for _ in range(3):
            ok2, _, matched2 = match_predicted(
                perf, onsets, eval_piecewise(perf, knots, values), window
            )
            ok2 &= fit_mask
            if ok2.sum() < 50:
                return None
            weights = interp_weights(perf[ok2], knots)
            values, *_ = np.linalg.lstsq(weights, matched2[ok2], rcond=None)
            if np.any(np.diff(values) <= 0):
                return None
        residual = matched2[ok2] - eval_piecewise(perf[ok2], knots, values)
        return knots, values, ok2, residual

    a, b, ok_fit, fit_residual = refine_affine()
    affine_p95 = percentile(np.abs(fit_residual), 95)
    # 漂移证据来自块级偏移（独立时间窗口），不依赖逐事件最近邻残差
    offsets: list[tuple[float, float]] = []
    drift = 0.0
    persistent = False
    if horizon >= 20:
        offsets = block_offsets(perf[fit_mask], onsets, a, b, horizon)
        if len(offsets) >= 6:
            centers = np.array([center for center, _ in offsets])
            shifts = np.array([shift for _, shift in offsets])
            smoothed = np.convolve(shifts, np.ones(3) / 3.0, mode="valid")
            differences = np.diff(smoothed)
            significant = differences[np.abs(differences) >= 0.005]
            sign_changes = (
                int(np.sum(np.sign(significant[1:]) * np.sign(significant[:-1]) < 0))
                if len(significant) > 1
                else 0
            )
            quarter = max(1, len(shifts) // 4)
            drift = abs(float(np.median(shifts[-quarter:]) - np.median(shifts[:quarter])))
            persistent = sign_changes <= 1 and len(significant) >= 1
    chosen = build_map(a, b)
    piece_note = "affine"
    if drift > 0.015 and persistent:
        refined = refine_piecewise(a, b, offsets)
        if refined is None:
            piece_note = "piecewise-unavailable"
        else:
            knots, values, _, piece_residual = refined
            piece_p95 = percentile(np.abs(piece_residual), 95)
            if piece_p95 <= affine_p95 * 0.7 and len(knots) - 1 <= int(capabilities["maxSegments"]):
                chosen = {"type": "piecewise-affine", "segments": piecewise_segments(knots, values)}
                piece_note = "piecewise-accepted"
            else:
                piece_note = "piecewise-rejected-fit-improvement"

    slopes = [segment["a"] for segment in chosen["segments"]]
    low, high = capabilities["slopeAcceptedRange"]
    if any(not math.isfinite(slope) or slope <= 0 for slope in slopes) or any(
        slope < low or slope > high for slope in slopes
    ):
        raise CalibrationError(
            "MAP_SLOPE_OUT_OF_CAPABILITY", f"segment slopes {slopes} outside [{low}, {high}]"
        )

    # ---- 模型冻结后，用该模型重新匹配拟合集，统计最终证据
    ok_fit, _, onset_fit = match_predicted(perf, onsets, map_apply(chosen, perf), window)
    ok_fit &= fit_mask
    n_fit = int(ok_fit.sum())
    if n_fit < int(capabilities["minAnchors"]):
        raise CalibrationError(
            "INSUFFICIENT_ANCHORS", f"fit anchors {n_fit} < {capabilities['minAnchors']}"
        )
    fit_coverage = float(ok_fit.sum() / max(int(fit_mask.sum()), 1))
    chosen_fit_p95 = percentile(
        np.abs(onset_fit[ok_fit] - map_apply(chosen, perf[ok_fit])), 95
    )

    # ---- 验证：只用验证集与冻结模型，不再拟合、不再选模型
    def evaluate(mask: np.ndarray) -> dict:
        p = perf[mask]
        predicted = map_apply(chosen, p)
        if len(onsets) == 0:
            return {"n": int(mask.sum()), "matched": 0, "coverage": 0.0, "residualP95": float("inf")}
        right = np.searchsorted(onsets, predicted)
        candidates = np.stack(
            [
                onsets[np.clip(right - 1, 0, len(onsets) - 1)],
                onsets[np.clip(right, 0, len(onsets) - 1)],
                onsets[np.clip(right + 1, 0, len(onsets) - 1)],
            ],
            axis=1,
        )
        distances = np.abs(candidates - predicted[:, None])
        choice = np.argmin(distances, axis=1)
        best_distance = distances[np.arange(len(predicted)), choice]
        best_onset = candidates[np.arange(len(predicted)), choice]
        matched = best_distance <= window
        residual = (best_onset - predicted)[matched]
        return {
            "n": int(mask.sum()),
            "matched": int(matched.sum()),
            "coverage": float(matched.mean()) if len(matched) else 0.0,
            "residualP95": percentile(np.abs(residual), 95),
        }

    val_a = evaluate(val_a_mask)
    val_b = evaluate(val_b_mask)

    # 证据用真实事件 ID 记录三个集合；只用于独立检查互斥性，不参与拟合/验证
    split_ids = None
    if event_ids is not None:
        ids = list(event_ids)
        if len(ids) != len(perf):
            raise CalibrationError("EVIDENCE_INVALID", "event_ids length mismatch")
        if any(not isinstance(value, str) or not value for value in ids):
            raise CalibrationError("EVIDENCE_INVALID", "eventId must be non-empty string")
        if len(set(ids)) != len(ids):
            raise CalibrationError("EVIDENCE_INVALID", "duplicate eventId in calibration input")
        split_ids = {
            "fit": [ids[index] for index in np.where(fit_mask)[0].tolist()],
            "valA": [ids[index] for index in np.where(val_a_mask)[0].tolist()],
            "valB": [ids[index] for index in np.where(val_b_mask)[0].tolist()],
        }

    verified = True
    reasons = []
    if fit_coverage < capabilities["coverageMin"]:
        verified = False
        reasons.append(f"fit coverage {fit_coverage:.3f} < {capabilities['coverageMin']}")
    if chosen_fit_p95 > capabilities["residualP95MaxSec"]:
        verified = False
        reasons.append(f"fit residual P95 {chosen_fit_p95:.3f} > {capabilities['residualP95MaxSec']}")
    for name, block in (("A", val_a), ("B", val_b)):
        if block["coverage"] < capabilities["coverageMin"]:
            verified = False
            reasons.append(f"validation {name} coverage {block['coverage']:.3f}")
        if block["residualP95"] > capabilities["validationResidualP95MaxSec"]:
            verified = False
            reasons.append(
                f"validation {name} residual P95 {block['residualP95']:.3f} > "
                f"{capabilities['validationResidualP95MaxSec']}"
            )

    if not verified:
        raise CalibrationError("VALIDATION_FAILED", "; ".join(reasons))

    confidence = min(
        1.0,
        max(
            0.0,
            (1.0 - min(1.0, val_a["residualP95"] / capabilities["validationResidualP95MaxSec"]) * 0.5)
            * val_a["coverage"]
            * val_b["coverage"],
        ),
    )
    return {
        "ok": True,
        "code": None,
        "mapC": {
            "type": chosen["type"],
            "segments": chosen["segments"],
            "comparability": "verified",
            "mapConfidence": {
                "value": round(float(confidence), 4),
                "source": "mapC:affine-fit" if chosen["type"] == "affine" else "mapC:piecewise-fit",
                "calibratorVersion": CALIBRATOR_VERSION,
                "basis": (
                    f"n={n_fit},coverage={fit_coverage:.3f},"
                    f"residualP95={affine_p95:.4f}s,"
                    f"validationP95={max(val_a['residualP95'], val_b['residualP95']):.4f}s"
                ),
            },
            "evidence": {
                "fit": {
                    "n": n_fit,
                    "coverage": round(fit_coverage, 4),
                    "residualP50": round(percentile(np.abs(fit_residual), 50), 6),
                    "residualP95": round(affine_p95, 6),
                },
                "validation": {
                    "A": {key: round(value, 6) if isinstance(value, float) else value
                          for key, value in val_a.items()},
                    "B": {key: round(value, 6) if isinstance(value, float) else value
                          for key, value in val_b.items()},
                },
                "split": "fit=front80-even2s, valA=front80-odd2s, valB=tail20-isolated",
                "splitIds": split_ids,
                "evidenceVersion": "1.1",
                "modelSelection": piece_note,
                "c0": {key: round(value, 6) if isinstance(value, float) else value
                       for key, value in c0.items()},
            },
        },
    }


# ---------------------------------------------------------------- 输入 / CLI


def load_events(path: Path) -> tuple[np.ndarray, list[str], str]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise CalibrationError("NO_PERFORMANCE_SOURCE", "events json is not an object")
    events = doc.get("events")
    if isinstance(events, list) and events and "performanceSec" in events[0]:
        times = np.array([float(event["performanceSec"]) for event in events])
        ids = [str(event.get("eventId", index)) for index, event in enumerate(events)]
        return times, ids, "normalized.events.performanceSec"
    activations = doc.get("activations")
    if isinstance(activations, list) and activations and "time" in activations[0]:
        times = np.array([float(event["time"]) for event in activations])
        ids = [str(event.get("eventId", index)) for index, event in enumerate(activations)]
        return times, ids, "legacy.activations.time"
    raise CalibrationError("NO_PERFORMANCE_SOURCE", "no performanceSec/time events")


def load_event_pitches(path: Path) -> np.ndarray | None:
    """Read MIDI pitches from the same event source used for performance times."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    events = doc.get("events")
    if not isinstance(events, list) or not events or "performanceSec" not in events[0]:
        events = doc.get("activations")
    if not isinstance(events, list) or not events:
        return None
    if "pitch" not in events[0]:
        if any(isinstance(event, dict) and "pitch" in event for event in events):
            raise CalibrationError("NO_PERFORMANCE_SOURCE", "pitch is missing from some events")
        return None
    pitches = []
    for index, event in enumerate(events):
        pitch = event.get("pitch") if isinstance(event, dict) else None
        if isinstance(pitch, bool) or not isinstance(pitch, int) or not 0 <= pitch <= 127:
            raise CalibrationError("NO_PERFORMANCE_SOURCE", f"invalid pitch at event {index}")
        pitches.append(pitch)
    return np.asarray(pitches, dtype=int)


def _is_sha256_hex(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(char in "0123456789abcdefABCDEF" for char in value)
    )


def build_provenance(map_c: dict, *, audio_sha: str, events_sha: str, event_count: int,
                     capabilities: dict) -> dict:
    """把实际输入与阈值写进证据（纯增量，不改变映射或判定）。"""
    if not _is_sha256_hex(audio_sha) or not _is_sha256_hex(events_sha):
        raise CalibrationError("EVIDENCE_INVALID", "audio/events sha must be 64-char hex")
    if isinstance(event_count, bool) or not isinstance(event_count, int) or event_count <= 0:
        raise CalibrationError("EVIDENCE_INVALID", "event_count must be a positive integer")
    evidence = map_c.setdefault("evidence", {})
    evidence["inputs"] = {
        "audioSha256": audio_sha,
        "eventsSha256": events_sha,
        "eventCount": int(event_count),
    }
    evidence["thresholds"] = {
        "coverageMin": capabilities["coverageMin"],
        "minAnchors": capabilities["minAnchors"],
        "residualP95MaxSec": capabilities["residualP95MaxSec"],
        "validationResidualP95MaxSec": capabilities["validationResidualP95MaxSec"],
        "slopeAcceptedRange": list(capabilities["slopeAcceptedRange"]),
        "maxSegments": capabilities["maxSegments"],
    }
    return map_c


def calibrate_audio(audio_path: Path, event_times: np.ndarray, caps: dict | None = None,
                    expected_audio_sha: str | None = None,
                    event_ids: list[str] | None = None,
                    events_sha256: str | None = None,
                    event_pitches: np.ndarray | None = None) -> tuple[dict, dict]:
    if event_ids is None or events_sha256 is None:
        raise CalibrationError(
            "EVIDENCE_INVALID", "event_ids and events_sha256 are required for formal evidence"
        )
    if len(event_ids) != len(event_times):
        raise CalibrationError("EVIDENCE_INVALID", "event_ids length != event_times length")
    if any(not isinstance(value, str) or not value for value in event_ids):
        raise CalibrationError("EVIDENCE_INVALID", "eventId must be non-empty string")
    if len(set(event_ids)) != len(event_ids):
        raise CalibrationError("EVIDENCE_INVALID", "duplicate eventId in calibration input")
    audio_sha = sha256_file(audio_path)
    if expected_audio_sha and audio_sha.lower() != expected_audio_sha.lower():
        raise CalibrationError(
            "AUDIO_UNRESOLVED", f"audio sha256 {audio_sha} != {expected_audio_sha}"
        )
    mono, sample_rate = read_wav_mono(audio_path)
    env, hop_sec = onset_envelope(mono, sample_rate)
    onsets = detect_onsets(env, hop_sec)
    diagnostics = {
        "audioSha256": audio_sha,
        "eventCount": int(len(event_times)),
        "onsetCount": int(len(onsets)),
        "durationSec": round(len(mono) / sample_rate, 6),
        "sampleRate": sample_rate,
    }
    try:
        if event_pitches is None:
            result = calibrate_from_peaks(event_times, onsets, caps, event_ids=event_ids)
        else:
            pitch_onsets, initial_fit, pitch_diagnostics = pitch_group_observations(
                event_times, event_pitches, mono, sample_rate, onsets,
                caps if caps is not None else CAPABILITIES,
            )
            diagnostics.update(pitch_diagnostics)
            diagnostics["alignmentOnsetCount"] = int(len(pitch_onsets))
            result = calibrate_from_peaks(
                event_times, pitch_onsets, caps, event_ids=event_ids, initial_fit=initial_fit
            )
    except CalibrationError as exc:
        exc.diagnostics = diagnostics  # 拒绝时也保留输入质量指标
        raise
    build_provenance(
        result["mapC"],
        audio_sha=audio_sha,
        events_sha=events_sha256,
        event_count=len(event_times),
        capabilities=caps if caps is not None else CAPABILITIES,
    )
    return result, diagnostics


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="mapC 标定器（P2 v1.3）")
    parser.add_argument("--audio", required=True)
    parser.add_argument("--events", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--report", default=None)
    parser.add_argument("--audio-sha256", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    audio_path = Path(args.audio)
    events_path = Path(args.events)
    try:
        if not audio_path.is_file():
            raise CalibrationError("AUDIO_UNRESOLVED", f"audio not found: {audio_path}")
        event_times, event_ids, event_source = load_events(events_path)
        event_pitches = load_event_pitches(events_path)
        result, diagnostics = calibrate_audio(
            audio_path,
            event_times,
            CAPABILITIES,
            args.audio_sha256,
            event_ids=event_ids,
            events_sha256=sha256_file(events_path),
            event_pitches=event_pitches,
        )
    except CalibrationError as exc:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schemaVersion": SCHEMA_VERSION,
            "mapC": None,
            "reject": {"code": exc.code, "detail": exc.detail},
        }
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        rejected_report = {
            "schemaVersion": SCHEMA_VERSION,
            "inputs": {
                "audio": str(audio_path),
                "events": str(events_path),
                "eventsSha256": sha256_file(events_path) if events_path.is_file() else None,
                **getattr(exc, "diagnostics", {}),
            },
            "capabilities": CAPABILITIES,
            "mapC": None,
            "reject": {"code": exc.code, "detail": exc.detail},
        }
        report_path = (
            Path(args.report) if args.report else out_path.with_suffix(out_path.suffix + ".report.json")
        )
        report_path.write_text(
            json.dumps(rejected_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(json.dumps({"ok": False, "code": exc.code, "detail": exc.detail}, ensure_ascii=False))
        return 2

    payload = {"schemaVersion": SCHEMA_VERSION, "mapC": result["mapC"], "reject": None}
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    report = {
        "schemaVersion": SCHEMA_VERSION,
        "inputs": {
            "audio": str(audio_path),
            "events": str(events_path),
            "eventsSha256": sha256_file(events_path),
            "eventSource": event_source,
            **diagnostics,
        },
        "capabilities": CAPABILITIES,
        "mapC": result["mapC"],
        "reject": None,
    }
    report_path = Path(args.report) if args.report else out_path.with_suffix(out_path.suffix + ".report.json")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "ok": True,
                "out": str(out_path),
                "report": str(report_path),
                "type": result["mapC"]["type"],
                "comparability": result["mapC"]["comparability"],
                "segments": len(result["mapC"]["segments"]),
                "confidence": result["mapC"]["mapConfidence"]["value"],
                "onsets": diagnostics["onsetCount"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
