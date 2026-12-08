#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""C 组只读逐块诊断。

目的：解释现有 VALIDATION_FAILED，不改算法、不改阈值、不覆盖 mapc.json。
做法：复用 calibrate_mapc.py 的公开原语（粗对齐、稳健仿射、块级偏移、分段、
匹配、评估），按与标定器相同的步骤复现 affine / piecewise 两个候选模型，
然后在 8 s 块与 fit/valA/valB 三个集合上统计同一口径的残差与覆盖率。

口径（两个模型完全一致）：
- 预测 = 模型给出的 audioSec；
- 每个事件取最近 onset，|onset − 预测| ≤ 0.25 s 记为匹配；
- 残差 = |onset − 预测|，只对匹配事件统计 P50/P95；
- 覆盖率 = 匹配事件数 / 事件数；
- 唯一锚点 = 匹配到的 onset 时间（10 ms 栅格）去重后的数量。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import calibrate_mapc as cm  # noqa: E402

DANCING = HERE.parent
AUDIO = Path(r"C:\Users\21420\Documents\deepseek-harness\default-workspace\out\Audio Export\1251.wav")
EVENTS = DANCING / "output" / "migration" / "score-data.p2.json"
OUT_JSON = DANCING / "output" / "calibration" / "diagnostic-blocks.json"
OUT_MD = DANCING / "output" / "calibration" / "diagnostic-blocks.md"


def pct(values: np.ndarray, q: float):
    return round(float(np.percentile(values, q)), 6) if len(values) else None


def fit_models(perf: np.ndarray, onsets: np.ndarray, caps: dict):
    """与 calibrate_mapc 相同的拟合/分段步骤（只读复现）。"""
    window = float(caps["onsetSearchWindowSec"])
    fit_mask, val_a_mask, val_b_mask = cm.split_events(perf)
    a, b, c0 = cm.coarse_align(perf[fit_mask], onsets, window)
    horizon = float(perf.max()) * 0.8

    ok, _, matched = cm.match_events(perf, onsets, a, b, window)
    ok &= fit_mask
    for _ in range(3):
        if ok.sum() < 50:
            break
        a, b = cm.robust_affine(perf[ok], matched[ok])
        ok, _, matched = cm.match_events(perf, onsets, a, b, window)
        ok &= fit_mask
    affine = cm.build_map(a, b)

    offsets = cm.block_offsets(perf[fit_mask], onsets, a, b, horizon)
    drift = 0.0
    persistent = False
    if len(offsets) >= 6:
        shifts = np.array([shift for _, shift in offsets])
        smoothed = np.convolve(shifts, np.ones(3) / 3.0, mode="valid")
        significant = np.diff(smoothed)
        significant = significant[np.abs(significant) >= 0.005]
        sign_changes = (
            int(np.sum(np.sign(significant[1:]) * np.sign(significant[:-1]) < 0))
            if len(significant) > 1
            else 0
        )
        quarter = max(1, len(shifts) // 4)
        drift = abs(float(np.median(shifts[-quarter:]) - np.median(shifts[:quarter])))
        persistent = sign_changes <= 1 and len(significant) >= 1

    piecewise = None
    piece_note = "affine-only"
    if drift > 0.015 and persistent:
        refined = _refine_piecewise(perf, onsets, fit_mask, a, b, horizon, offsets, caps, window)
        if refined is None:
            piece_note = "piecewise-unavailable"
        else:
            knots, values = refined
            piecewise = {"type": "piecewise-affine", "segments": cm.piecewise_segments(knots, values)}
            piece_note = "piecewise-built"
    return {
        "affine": affine,
        "piecewise": piecewise,
        "note": piece_note,
        "drift": round(drift, 6),
        "persistent": persistent,
        "c0": {key: (round(value, 6) if isinstance(value, float) else value) for key, value in c0.items()},
        "split": (fit_mask, val_a_mask, val_b_mask),
        "coarse": (a, b),
    }


def _refine_piecewise(perf, onsets, fit_mask, a, b, horizon, offsets, caps, window):
    knots, values = cm.piecewise_from_blocks(offsets, a, b, horizon, int(caps["maxSegments"]))
    if np.any(np.diff(values) <= 0):
        return None
    for _ in range(3):
        ok2, _, matched2 = cm.match_predicted(perf, onsets, cm.eval_piecewise(perf, knots, values), window)
        ok2 &= fit_mask
        if ok2.sum() < 50:
            return None
        weights = cm.interp_weights(perf[ok2], knots)
        values, *_ = np.linalg.lstsq(weights, matched2[ok2], rcond=None)
        if np.any(np.diff(values) <= 0):
            return None
    return knots, values


def stats(perf: np.ndarray, onsets: np.ndarray, model: dict | None, mask: np.ndarray, window: float):
    if model is None:
        return {"events": int(mask.sum()), "matched": None, "coverage": None,
                "residualP50": None, "residualP95": None, "anchors": None}
    p = perf[mask]
    if len(p) == 0:
        return {"events": 0, "matched": 0, "coverage": None,
                "residualP50": None, "residualP95": None, "anchors": 0}
    predicted = cm.map_apply(model, p)
    ok, distance, matched_onset = cm.match_predicted(p, onsets, predicted, window)
    residual = distance[ok]
    anchors = len(set(np.round(matched_onset[ok] / cm.HOP).astype(int).tolist())) if ok.any() else 0
    return {
        "events": int(mask.sum()),
        "matched": int(ok.sum()),
        "coverage": round(float(ok.mean()), 4),
        "residualP50": pct(residual, 50),
        "residualP95": pct(residual, 95),
        "anchors": anchors,
    }


def main() -> int:
    caps = dict(cm.CAPABILITIES)
    event_times, ids, source = cm.load_events(EVENTS)
    mono, sample_rate = cm.read_wav_mono(AUDIO)
    env, hop = cm.onset_envelope(mono, sample_rate)
    onsets = cm.detect_onsets(env, hop)
    models = fit_models(event_times, onsets, caps)
    fit_mask, val_a_mask, val_b_mask = models["split"]
    window = float(caps["onsetSearchWindowSec"])

    span = float(event_times.max()) - float(event_times.min())
    blocks = []
    for start in np.arange(0.0, float(mono.size / sample_rate), 8.0):
        end = start + 8.0
        in_block = (event_times >= start) & (event_times < end)
        onset_count = int(((onsets >= start) & (onsets < end)).sum())
        blocks.append(
            {
                "start": round(float(start), 3),
                "end": round(float(end), 3),
                "onsets": onset_count,
                "affine": stats(event_times, onsets, models["affine"], in_block, window),
                "piecewise": stats(event_times, onsets, models["piecewise"], in_block, window),
            }
        )

    summary = {
        "fit": {
            "affine": stats(event_times, onsets, models["affine"], fit_mask, window),
            "piecewise": stats(event_times, onsets, models["piecewise"], fit_mask, window),
        },
        "valA": {
            "affine": stats(event_times, onsets, models["affine"], val_a_mask, window),
            "piecewise": stats(event_times, onsets, models["piecewise"], val_a_mask, window),
        },
        "valB": {
            "affine": stats(event_times, onsets, models["affine"], val_b_mask, window),
            "piecewise": stats(event_times, onsets, models["piecewise"], val_b_mask, window),
            "beyondFitHorizon": True,
        },
    }

    document = {
        "inputs": {
            "audio": str(AUDIO),
            "events": str(EVENTS),
            "eventSource": source,
            "events": int(len(event_times)),
            "onsets": int(len(onsets)),
            "durationSec": round(float(mono.size / sample_rate), 6),
            "spanSec": round(span, 6),
        },
        "capabilities": caps,
        "models": {
            "affine": {
                "a": models["affine"]["segments"][0]["a"],
                "b": models["affine"]["segments"][0]["b"],
            },
            "piecewise": models["piecewise"],
            "note": models["note"],
            "driftSec": models["drift"],
            "persistent": models["persistent"],
            "c0": models["c0"],
        },
        "blocks": blocks,
        "summary": summary,
    }

    OUT_JSON.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def row(label, block, model):
        s = block[model]
        return (
            f"| {label} | {block['onsets']} | {s['events']} | {s['matched'] if s['matched'] is not None else '—'} | "
            f"{s['anchors'] if s['anchors'] is not None else '—'} | "
            f"{s['coverage'] if s['coverage'] is not None else '—'} | "
            f"{s['residualP50'] if s['residualP50'] is not None else '—'} | "
            f"{s['residualP95'] if s['residualP95'] is not None else '—'} |"
        )

    lines = [
        "# 只读逐块诊断表",
        "",
        f"- 事件 {len(event_times)} / onset {len(onsets)} / 时长 {document['inputs']['durationSec']} s",
        f"- 模型：{models['note']}，drift={models['drift']:.4f}s，persistent={models['persistent']}",
        "",
        "| 块 (s) | onset | 事件 | 匹配 | 唯一锚点 | 覆盖 | P50 | P95 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for block in blocks:
        lines.append(row(f"{block['start']:.0f}–{block['end']:.0f}", block, "affine"))
        if block["piecewise"]["matched"] is not None:
            lines.append(row(f"{block['start']:.0f}–{block['end']:.0f} (分段)", block, "piecewise"))
    lines += ["", "## 集合汇总（同一匹配口径）", "",
              "| 集合 | 模型 | 事件 | 匹配 | 覆盖 | P50 | P95 |",
              "|---|---|---|---|---|---|---|"]
    for name, key in (("fit", "fit"), ("valA", "valA"), ("valB (尾段, 超出拟合区间)", "valB")):
        for model in ("affine", "piecewise"):
            s = summary[keys][model] if False else summary[key][model]
            lines.append(
                f"| {name} | {model} | {s['events']} | {s['matched']} | {s['coverage']} | "
                f"{s['residualP50']} | {s['residualP95']} |"
            )
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "json": str(OUT_JSON), "md": str(OUT_MD), "note": models["note"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
