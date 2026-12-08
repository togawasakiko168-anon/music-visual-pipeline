#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""D 组：正式渲染数据准备与证据门禁。

只接受「规范事件 + verified mapC + 原始音频」三者一致的数据，生成
`src/render-data.json` 与 `src/render-manifest.json`；任何一项不满足即拒绝，
并删除旧产物（默认拒绝，避免陈旧数据被 Remotion 拾取）。

不做标定、不改 mapC、不改原始素材；阈值必须与 C 组冻结值一致。

首版音频输入仅支持 PCM WAV（Python `wave`）；MP3/FLAC/AAC 等会被拒绝，
不静默转码。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import wave
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
PIPE = HERE.parent
SETTINGS = PIPE / "src" / "settings.json"
SCHEMA_VERSION = "p2-v1.3"
TOOL = "prepare_render_data.py"
TOOL_VERSION = "1.0.0"

REQUIRED_THRESHOLDS = {
    "coverageMin": 0.90,
    "minAnchors": 200,
    "residualP95MaxSec": 0.030,
    "validationResidualP95MaxSec": 0.030,
    "slopeAcceptedRange": [0.95, 1.05],
    "maxSegments": 8,
}
TOL = 1e-3


class GateError(Exception):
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


def remove_if_file(path: Path) -> None:
    try:
        if path.is_dir():
            return
        path.unlink(missing_ok=True)
    except OSError:
        pass


def load_json(path: Path) -> dict:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise GateError("INPUT_MISSING", f"input not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise GateError("INPUT_INVALID", f"invalid json: {exc}") from exc
    if not isinstance(document, dict):
        raise GateError("INPUT_INVALID", f"top-level json is not an object: {path}")
    return document


def finite(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def exact_positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


SUPPORTED_CALIBRATORS = {"calib-1.0.0", "calib-1.1.0", "identity-1.0.0"}
SYNC_MODES = ("perform", "export")


def identity_mapc(audio_sha: str, events_sha: str, event_count: int) -> dict:
    """同源（MIDI 直接导出音频）的恒等映射。

    这里不是「标定通过」，而是按定义成立：音频由同一份 MIDI 导出，
    音频时间就等于 MIDI 演奏时间。任何拟合都可能把上游的错位伪装成对齐，
    所以同源模式不允许出现斜率/偏移。
    """
    return {
        "type": "affine",
        "segments": [{"p0": 0.0, "a": 1.0, "b": 0.0}],
        "comparability": "verified",
        "syncMode": "export",
        "mapConfidence": {
            "value": 1.0,
            "source": "identity:midi-export",
            "calibratorVersion": "identity-1.0.0",
            "basis": "sync-mode=export (MIDI and audio share one time axis)",
        },
        "evidence": {
            "mode": "export",
            "evidenceVersion": "identity",
            "inputs": {
                "audioSha256": audio_sha,
                "eventsSha256": events_sha,
                "eventCount": event_count,
            },
            "thresholds": REQUIRED_THRESHOLDS,
        },
    }
MIN_ANCHORS = 200


def validate_evidence_metrics(evidence: dict, thresholds: dict) -> None:
    fit = evidence.get("fit")
    validation = evidence.get("validation")
    if not isinstance(fit, dict) or not isinstance(validation, dict):
        raise GateError("EVIDENCE_INVALID", "evidence.fit/validation missing")
    if not exact_positive_int(fit.get("n")) or fit["n"] < MIN_ANCHORS:
        raise GateError("EVIDENCE_INVALID", f"fit anchors {fit.get('n')} < {MIN_ANCHORS}")
    for name, block in (("fit", fit), ("A", validation.get("A")), ("B", validation.get("B"))):
        if not isinstance(block, dict) or not finite(block.get("coverage")) or not finite(block.get("residualP95")):
            raise GateError("EVIDENCE_INVALID", f"evidence.{name} metrics missing")
        if float(block["coverage"]) < thresholds["coverageMin"]:
            raise GateError("EVIDENCE_INVALID", f"evidence.{name}.coverage below threshold")
        if not (0.0 <= float(block["coverage"]) <= 1.0):
            raise GateError("EVIDENCE_INVALID", f"evidence.{name}.coverage outside [0,1]")
        limit = (
            thresholds["residualP95MaxSec"]
            if name == "fit"
            else thresholds["validationResidualP95MaxSec"]
        )
        if float(block["residualP95"]) > limit:
            raise GateError("EVIDENCE_INVALID", f"evidence.{name}.residualP95 above threshold")

    c0 = evidence.get("c0")
    if not isinstance(c0, dict):
        raise GateError("EVIDENCE_INVALID", "evidence.c0 missing")
    for key in ("offsetPeakRatio", "coverageFirst10", "coverageLast10",
                "matchDistanceP50", "matchDistanceP95"):
        if not finite(c0.get(key)):
            raise GateError("EVIDENCE_INVALID", f"evidence.c0.{key} missing or non-finite")
    if float(c0["offsetPeakRatio"]) < 1.5:
        raise GateError("EVIDENCE_INVALID", "c0 offsetPeakRatio < 1.5")
    if float(c0["coverageFirst10"]) < 0.2 or float(c0["coverageLast10"]) < 0.2:
        raise GateError("EVIDENCE_INVALID", "c0 edge coverage < 0.2")
    if not (0.0 <= float(c0["coverageFirst10"]) <= 1.0
            and 0.0 <= float(c0["coverageLast10"]) <= 1.0):
        raise GateError("EVIDENCE_INVALID", "c0 coverage outside [0,1]")
    if float(c0["matchDistanceP50"]) < 0.0 or float(c0["matchDistanceP95"]) < 0.0:
        raise GateError("EVIDENCE_INVALID", "c0 negative match distance")
    if float(c0["matchDistanceP50"]) > float(c0["matchDistanceP95"]):
        raise GateError("EVIDENCE_INVALID", "c0 P50 > P95")
    if float(c0["matchDistanceP50"]) > 0.05:
        raise GateError("EVIDENCE_INVALID", "c0 matchDistanceP50 > 0.05")
    if float(c0["matchDistanceP95"]) > 0.15:
        raise GateError("EVIDENCE_INVALID", "c0 matchDistanceP95 > 0.15")


def parse_axis(settings: dict) -> tuple[int, int]:
    fps_value = settings.get("render", {}).get("fps")
    intro_value = settings.get("render", {}).get("introFrames")
    if not exact_positive_int(fps_value):
        raise GateError("INPUT_INVALID", "settings fps must be a positive integer")
    if not isinstance(intro_value, int) or isinstance(intro_value, bool) or intro_value < 0:
        raise GateError("INPUT_INVALID", "settings introFrames must be a non-negative integer")
    return int(fps_value), int(intro_value)


def validate_mapc(map_c: dict) -> None:
    if not isinstance(map_c, dict) or map_c.get("type") not in ("affine", "piecewise-affine"):
        raise GateError("UNVERIFIED_CALIBRATION", "mapC missing or unsupported type")
    if map_c.get("comparability") != "verified":
        raise GateError(
            "UNVERIFIED_CALIBRATION",
            f"comparability={map_c.get('comparability')!r}; formal render requires 'verified'",
        )
    segments = map_c.get("segments")
    if not isinstance(segments, list) or not segments:
        raise GateError("EVIDENCE_INVALID", "mapC.segments missing")
    for index, segment in enumerate(segments):
        if not isinstance(segment, dict):
            raise GateError("EVIDENCE_INVALID", f"segment[{index}] is not an object")
        for key in ("p0", "a", "b"):
            if not finite(segment.get(key)):
                raise GateError("EVIDENCE_INVALID", f"segment[{index}].{key} not finite")
        if float(segment["a"]) <= 0:
            raise GateError("EVIDENCE_INVALID", f"segment[{index}].a must be > 0")
    if map_c["type"] == "affine" and len(segments) != 1:
        raise GateError("EVIDENCE_INVALID", "affine mapC must have exactly one segment")
    if map_c["type"] == "piecewise-affine":
        for left, right in zip(segments, segments[1:]):
            if not float(right["p0"]) > float(left["p0"]):
                raise GateError("EVIDENCE_INVALID", "piecewise p0 not increasing")
            left_end = float(left["a"]) * float(right["p0"]) + float(left["b"])
            right_start = float(right["a"]) * float(right["p0"]) + float(right["b"])
            if abs(left_end - right_start) > 1e-6:
                raise GateError("EVIDENCE_INVALID", "piecewise segments not continuous")

    confidence = map_c.get("mapConfidence")
    if not isinstance(confidence, dict):
        raise GateError("EVIDENCE_INVALID", "mapConfidence missing")
    if not finite(confidence.get("value")) or not (0.0 <= float(confidence["value"]) <= 1.0):
        raise GateError("EVIDENCE_INVALID", "mapConfidence.value not finite in [0,1]")
    for key in ("source", "calibratorVersion"):
        if not isinstance(confidence.get(key), str) or not confidence[key]:
            raise GateError("EVIDENCE_INVALID", f"mapConfidence.{key} missing")
    if confidence["calibratorVersion"] not in SUPPORTED_CALIBRATORS:
        raise GateError(
            "EVIDENCE_INVALID",
            f"unsupported calibratorVersion {confidence['calibratorVersion']!r}",
        )


def map_apply(map_c: dict, perf: float) -> float:
    segments = map_c["segments"]
    if map_c["type"] == "affine":
        return float(segments[0]["a"]) * perf + float(segments[0]["b"])
    if perf <= float(segments[0]["p0"]):
        return float(segments[0]["a"]) * perf + float(segments[0]["b"])
    for index in range(len(segments) - 1):
        p0, p1 = float(segments[index]["p0"]), float(segments[index + 1]["p0"])
        if p0 <= perf < p1:
            return float(segments[index]["a"]) * perf + float(segments[index]["b"])
    last = segments[-1]
    return float(last["a"]) * perf + float(last["b"])


def map_inverse(map_c: dict, audio_sec: float) -> float:
    segments = map_c["segments"]
    if map_c["type"] == "affine":
        segment = segments[0]
        return (audio_sec - float(segment["b"])) / float(segment["a"])
    for index, segment in enumerate(segments):
        start = float(segment["a"]) * float(segment["p0"]) + float(segment["b"])
        if index + 1 == len(segments):
            return (audio_sec - float(segment["b"])) / float(segment["a"])
        next_segment = segments[index + 1]
        end_p = float(next_segment["p0"])
        end = float(segment["a"]) * end_p + float(segment["b"])
        if start <= audio_sec <= end:
            return (audio_sec - float(segment["b"])) / float(segment["a"])
    first = segments[0]
    return (audio_sec - float(first["b"])) / float(first["a"])


def camera_value_at(points: list[dict], performance_sec: float) -> tuple[float, float]:
    """Match cameraTrack's clamped monotone cubic interpolation at a score time."""
    if not points:
        raise GateError("INPUT_INVALID", "camera keys missing")
    if len(points) == 1 or performance_sec <= float(points[0]["performanceSec"]):
        return float(points[0]["x"]), float(points[0]["y"])
    if performance_sec >= float(points[-1]["performanceSec"]):
        return float(points[-1]["x"]), float(points[-1]["y"])
    index = 0
    while index + 1 < len(points) and float(points[index + 1]["performanceSec"]) <= performance_sec:
        index += 1
    left, right = points[index], points[index + 1]
    t0, t1 = float(left["performanceSec"]), float(right["performanceSec"])
    h = t1 - t0
    u = max(0.0, min(1.0, (performance_sec - t0) / h))

    def component(axis: str) -> float:
        def slope(i: int) -> float:
            return ((float(points[i + 1][axis]) - float(points[i][axis])) /
                    (float(points[i + 1]["performanceSec"]) - float(points[i]["performanceSec"])))

        def tangent(i: int) -> float:
            if i == 0:
                return slope(0)
            if i == len(points) - 1:
                return slope(i - 1)
            before, after = slope(i - 1), slope(i)
            return 0.0 if before * after <= 0 else 2.0 * before * after / (before + after)

        y0, y1 = float(left[axis]), float(right[axis])
        m0, m1 = tangent(index), tangent(index + 1)
        return ((2*u**3 - 3*u**2 + 1) * y0 + (u**3 - 2*u**2 + u) * h * m0
                + (-2*u**3 + 3*u**2) * y1 + (u**3 - u**2) * h * m1)

    return component("x"), component("y")


def read_wav_info(path: Path) -> dict:
    try:
        with wave.open(str(path), "rb") as handle:
            frames = handle.getnframes()
            rate = handle.getframerate()
            return {
                "durationSec": frames / rate,
                "sampleRate": rate,
                "channels": handle.getnchannels(),
                "bits": handle.getsampwidth() * 8,
            }
    except wave.Error as exc:
        raise GateError("UNSUPPORTED_AUDIO_FORMAT", f"only PCM WAV is supported: {exc}") from exc


def first_onset_sec(path: Path, info: dict, window_sec: float = 0.005,
                    consecutive: int = 3) -> float:
    """返回音频里第一个稳定起音的时间（秒）。

    只用于同源模式的「对齐开头起音」：连续 N 个分析窗的 RMS 都越过阈值才算起音，
    避免把单个采样毛刺当成音头。阈值取前 10 秒峰值的一小部分，且不低于 1e-4。
    """
    rate = info["sampleRate"]
    channels = info["channels"]
    width = max(1, int(round(rate * window_sec)))
    with wave.open(str(path), "rb") as handle:
        raw = handle.readframes(min(handle.getnframes(), rate * 10))
    step = width * channels * (info["bits"] // 8)
    usable = len(raw) - (len(raw) % step) if step else 0
    if usable <= 0:
        raise GateError("INPUT_INVALID", "audio too short for onset detection")
    energies = []
    for offset in range(0, usable, step):
        chunk = raw[offset:offset + step]
        total = 0.0
        count = 0
        if info["bits"] == 16:
            samples = memoryview(chunk).cast("h")
            for value in samples:
                total += (value / 32768.0) ** 2
            count = len(samples)
        elif info["bits"] == 24:
            for index in range(0, len(chunk), 3):
                value = int.from_bytes(chunk[index:index + 3], "little", signed=True)
                total += (value / 8388608.0) ** 2
                count += 1
        else:
            for index in range(0, len(chunk), 2):
                value = int.from_bytes(chunk[index:index + 2], "little", signed=True)
                total += (value / 32768.0) ** 2
                count += 1
        energies.append(math.sqrt(total / count) if count else 0.0)
    if not energies:
        raise GateError("INPUT_INVALID", "no audio windows decoded")
    peak = max(energies)
    threshold = max(0.0001, peak * 0.02)
    run = 0
    for index, value in enumerate(energies):
        if value >= threshold:
            run += 1
            if run >= consecutive:
                return (index - consecutive + 1) * window_sec
        else:
            run = 0
    raise GateError("INPUT_INVALID", "could not locate a first onset in audio")


def build_render_data(events_doc: dict, mapc_doc: dict | None, audio_path: Path,
                      events_path: Path, settings: dict, web_audio: str | None = None,
                      sync_mode: str = "perform") -> tuple[dict, dict, dict]:
    audio_sha = sha256_file(audio_path)
    events_sha = sha256_file(events_path)

    if sync_mode not in SYNC_MODES:
        raise GateError("INPUT_INVALID", f"unknown sync mode {sync_mode!r}")

    events = events_doc.get("events")
    if not isinstance(events, list) or not events:
        raise GateError("INPUT_INVALID", "events array missing or empty")
    ids = [event.get("eventId") for event in events]
    if any(not isinstance(value, str) or not value for value in ids) or len(set(ids)) != len(ids):
        raise GateError("INPUT_INVALID", "eventId missing or duplicated")

    if sync_mode == "export":
        # 同源：MIDI 是音频的导出源。用户对「0 补偿」的定义（2026-12-08）：
        # 第一个音弹下去时，小球正好落在谱面第一个音 —— 即把音频的首个起音
        # 对齐到第一个事件的演奏时间：a = 1.0，b = 首个起音 - 第一个音时间。
        # 注意：b 不是字面的 0；b=0 会让球比第一个音响晚到。
        info = read_wav_info(audio_path)
        onset = first_onset_sec(audio_path, info)
        first_perf = min(float(event["performanceSec"]) for event in events)
        b = onset - first_perf
        map_c = identity_mapc(audio_sha, events_sha, len(events))
        map_c["segments"] = [{"p0": 0.0, "a": 1.0, "b": b}]
        map_c["mapConfidence"]["basis"] = (
            f"sync-mode=export: zero compensation = first onset {onset:.4f}s aligned to "
            f"first note {first_perf:.4f}s (b={b:+.6f}s), slope fixed at 1.0"
        )
    else:
        if mapc_doc.get("schemaVersion") != SCHEMA_VERSION:
            raise GateError("LEGACY_SCHEMA", "mapc.json schemaVersion is not p2-v1.3")
        map_c = mapc_doc.get("mapC")
        validate_mapc(map_c)

    if sync_mode != "export":
        evidence = map_c.get("evidence")
        if not isinstance(evidence, dict):
            raise GateError("EVIDENCE_INVALID", "mapC.evidence missing")
        inputs = evidence.get("inputs")
        if not isinstance(inputs, dict):
            raise GateError("EVIDENCE_INVALID", "evidence.inputs missing")
        if inputs.get("audioSha256") != audio_sha:
            raise GateError("INPUT_IDENTITY_MISMATCH", "audio sha256 does not match evidence.inputs")
        if inputs.get("eventsSha256") != events_sha:
            raise GateError("INPUT_IDENTITY_MISMATCH", "events sha256 does not match evidence.inputs")
        thresholds = evidence.get("thresholds")
        if thresholds != REQUIRED_THRESHOLDS:
            raise GateError("EVIDENCE_INVALID", f"thresholds mismatch: {thresholds}")
        if evidence.get("evidenceVersion") != "1.1":
            raise GateError("EVIDENCE_INVALID", "evidenceVersion is not 1.1")
        low, high = thresholds["slopeAcceptedRange"]
        for index, segment in enumerate(map_c["segments"]):
            if not (low <= float(segment["a"]) <= high):
                raise GateError("EVIDENCE_INVALID", f"segment[{index}].a outside accepted slope range")
        if len(map_c["segments"]) > thresholds["maxSegments"]:
            raise GateError("EVIDENCE_INVALID", "mapC segment count exceeds maxSegments")
        if not exact_positive_int(inputs.get("eventCount")) or inputs["eventCount"] != len(events):
            raise GateError("INPUT_IDENTITY_MISMATCH", "evidence.inputs.eventCount is not the exact event count")
        validate_evidence_metrics(evidence, thresholds)

        split_ids = evidence.get("splitIds")
        if not isinstance(split_ids, dict) or set(split_ids) != {"fit", "valA", "valB"}:
            raise GateError("EVIDENCE_INVALID", "evidence.splitIds missing sets")
        for name in ("fit", "valA", "valB"):
            group = split_ids[name]
            if not isinstance(group, list):
                raise GateError("EVIDENCE_INVALID", f"splitIds.{name} is not a list")
            if any(not isinstance(value, str) or not value for value in group):
                raise GateError("EVIDENCE_INVALID", f"splitIds.{name} has invalid id")
            if len(set(group)) != len(group):
                raise GateError("EVIDENCE_INVALID", f"splitIds.{name} has duplicate id")
        sets = {name: set(split_ids[name]) for name in ("fit", "valA", "valB")}
        if sets["fit"] & sets["valA"] or sets["fit"] & sets["valB"] or sets["valA"] & sets["valB"]:
            raise GateError("EVIDENCE_INVALID", "splitIds sets overlap")
        if sets["fit"] | sets["valA"] | sets["valB"] != set(ids):
            raise GateError("EVIDENCE_INVALID", "splitIds do not cover all events exactly")

    audio_info = read_wav_info(audio_path)
    fps, intro = parse_axis(settings)
    audio_duration = audio_info["durationSec"]
    if web_audio is None:
        try:
            web_audio = audio_path.resolve().relative_to((PIPE / "public").resolve()).as_posix()
        except ValueError:
            web_audio = None

    events_out = []
    for event in events:
        perf = event.get("performanceSec")
        if not finite(perf):
            raise GateError("INPUT_INVALID", f"event {event.get('eventId')} performanceSec invalid")
        computed = map_apply(map_c, float(perf))
        # 同源模式的 audioSec 由恒等映射重算，旧文件里记录的是上一次标定的结果，不能拿来对账。
        stored = None if sync_mode == "export" else event.get("audioSec")
        if stored is not None:
            if not finite(stored):
                raise GateError(
                    "AUDIO_SEC_INCONSISTENT",
                    f"event {event.get('eventId')} audioSec is not a finite number",
                )
            if abs(float(stored) - computed) > TOL:
                raise GateError(
                    "AUDIO_SEC_INCONSISTENT",
                    f"event {event.get('eventId')} audioSec {stored} != mapC(perf) {computed}",
                )
        if computed < 0.0 or computed > audio_duration:
            raise GateError(
                "AUDIO_SEC_INCONSISTENT",
                f"event {event.get('eventId')} audioSec {computed} outside [0, {audio_duration}]",
            )
        duration_perf = event.get("durationPerfSec")
        if not finite(duration_perf) or float(duration_perf) < 0:
            raise GateError(
                "INPUT_INVALID", f"event {event.get('eventId')} durationPerfSec invalid"
            )
        end_audio = map_apply(map_c, float(perf) + float(duration_perf))
        if end_audio < 0.0 or end_audio > audio_duration:
            raise GateError(
                "AUDIO_SEC_INCONSISTENT",
                f"event {event.get('eventId')} end {end_audio} outside [0, {audio_duration}]",
            )
        geometry = event.get("geometry") or {}
        if not finite(geometry.get("x")) or not finite(geometry.get("y")):
            raise GateError("INPUT_INVALID", f"event {event.get('eventId')} geometry invalid")
        # The p2 migration envelope keeps legacy score metadata under `source`.
        # Preserve it for the existing renderer, which groups performers by staff|voice.
        source = event.get("source")
        if source is not None and not isinstance(source, dict):
            raise GateError("INPUT_INVALID", f"event {event.get('eventId')} source invalid")
        source = source or {}
        staff = event.get("staff") if event.get("staff") is not None else source.get("staff")
        voice = event.get("voice") if event.get("voice") is not None else source.get("voice")
        system = event.get("system") if event.get("system") is not None else source.get("system")
        for label, value in (("staff", staff), ("system", system)):
            if value is not None and (not isinstance(value, int) or isinstance(value, bool)):
                raise GateError("INPUT_INVALID", f"event {event.get('eventId')} {label} invalid")
        if voice is not None and not isinstance(voice, (int, str)):
            raise GateError("INPUT_INVALID", f"event {event.get('eventId')} voice invalid")
        events_out.append(
            {
                "eventId": event["eventId"],
                "scoreId": event.get("scoreId"),
                "performanceSec": float(perf),
                "audioSec": computed,
                "durationPerfSec": float(duration_perf),
                "durationAudioSec": end_audio - computed,
                "geometry": geometry,
                "staff": staff,
                "voice": voice,
                "system": system,
                "pitch": event.get("pitch"),
                "velocity": event.get("velocity"),
                "kind": event.get("kind"),
            }
        )

    camera_source = events_doc.get("camera") or []
    camera_rows = []
    for index, point in enumerate(camera_source):
        perf = point.get("performanceSec")
        if not finite(perf):
            raise GateError("INPUT_INVALID", f"camera[{index}].performanceSec invalid")
        computed = map_apply(map_c, float(perf))
        stored = None if sync_mode == "export" else point.get("audioSec")
        if stored is not None:
            if not finite(stored):
                raise GateError("AUDIO_SEC_INCONSISTENT", f"camera[{index}] audioSec is not finite")
            if abs(float(stored) - computed) > TOL:
                raise GateError("AUDIO_SEC_INCONSISTENT", f"camera[{index}] audioSec mismatch")
        if computed > audio_duration:
            raise GateError(
                "AUDIO_SEC_INCONSISTENT",
                f"camera[{index}] audioSec {computed} outside [0, {audio_duration}]",
            )
        if not finite(point.get("x")) or not finite(point.get("y")):
            raise GateError("INPUT_INVALID", f"camera[{index}] x/y invalid")
        camera_rows.append({
            "performanceSec": float(perf), "audioSec": computed,
            "x": float(point["x"]), "y": float(point["y"]),
        })
    if any(right["performanceSec"] < left["performanceSec"]
           for left, right in zip(camera_rows, camera_rows[1:])):
        raise GateError("INPUT_INVALID", "camera performanceSec must be non-decreasing")
    first_visible = next((i for i, point in enumerate(camera_rows) if point["audioSec"] >= 0.0), None)
    if first_visible is None:
        if len(camera_rows) != 1:
            raise GateError("AUDIO_SEC_INCONSISTENT", "camera has no keys inside audio duration")
        boundary_perf = map_inverse(map_c, 0.0)
        x0, y0 = camera_value_at(camera_source, boundary_perf)
        camera_out = [{
            "performanceSec": boundary_perf, "audioSec": 0.0, "x": x0, "y": y0,
        }]
        camera_preroll_trimmed = 1
    elif first_visible > 0:
        # Camera is visual state, so discard only its negative-time pre-roll and
        # preserve the exact Hermite position at the first audible video frame.
        boundary_perf = map_inverse(map_c, 0.0)
        x0, y0 = camera_value_at(camera_source, boundary_perf)
        camera_out = [{
            "performanceSec": boundary_perf, "audioSec": 0.0, "x": x0, "y": y0,
        }]
        camera_out.extend(point for point in camera_rows[first_visible:] if point["audioSec"] > 0.0)
        camera_preroll_trimmed = first_visible
    else:
        camera_out = camera_rows
        camera_preroll_trimmed = 0

    data = {
        "schemaVersion": SCHEMA_VERSION,
        "generatedBy": TOOL,
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "fps": fps,
        "introFrames": intro,
        "audio": {"path": str(audio_path), "webPath": web_audio, **audio_info, "sha256": audio_sha},
        "score": events_doc.get("score"),
        "scoreDuration": events_doc.get("scoreDuration"),
        "events": events_out,
        "camera": camera_out,
        "mapC": map_c,
        "provenance": {
            "gate": TOOL,
            "gateVersion": TOOL_VERSION,
            "eventsPath": str(events_path),
            "eventsSha256": events_sha,
            "eventCount": len(events_out),
            "cameraCount": len(camera_out),
            "cameraPrerollTrimmed": camera_preroll_trimmed,
        },
    }
    return data, audio_info, {"audioSha256": audio_sha, "eventsSha256": events_sha}


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="正式渲染数据准备与证据门禁")
    parser.add_argument("--events", required=True)
    parser.add_argument("--mapc", default=None,
                        help="标定产出的 mapC（--sync-mode perform 时必填；export 模式不需要）")
    parser.add_argument("--audio", required=True)
    parser.add_argument("--sync-mode", choices=SYNC_MODES, default="perform",
                        help="export = 音频由同一份 MIDI 直接导出（恒等映射，零补偿）；"
                             "perform = 演奏转 MIDI（音频与 MIDI 不同源，需要标定）")
    parser.add_argument("--data-out", default=str(PIPE / "src" / "render-data.json"))
    parser.add_argument("--manifest-out", default=str(PIPE / "src" / "render-manifest.json"))
    parser.add_argument("--web-audio", default=None,
                        help="public/ 下的音频相对路径（Remotion Audio 用）；缺省自动推导")
    args = parser.parse_args(argv)

    data_path, manifest_path = Path(args.data_out), Path(args.manifest_out)
    events_path = Path(args.events)
    mapc_path = Path(args.mapc) if args.mapc else None
    audio_path = Path(args.audio)

    try:
        settings = load_json(SETTINGS)
        events_doc = load_json(events_path)
        mapc_doc = None if args.sync_mode == "export" else load_json(mapc_path)
        if not audio_path.is_file():
            raise GateError("INPUT_MISSING", f"audio not found: {audio_path}")
        data, audio_info, hashes = build_render_data(
            events_doc, mapc_doc, audio_path, events_path, settings, args.web_audio, args.sync_mode
        )
    except GateError as exc:
        for stale in (data_path, manifest_path):
            remove_if_file(stale)  # 失败即清除旧产物，默认拒绝
        print(json.dumps({"ok": False, "code": exc.code, "detail": exc.detail}, ensure_ascii=False))
        return 2
    except Exception as exc:  # noqa: BLE001 - 任意输入异常都统一拒绝，不产出 traceback PASS
        for stale in (data_path, manifest_path):
            remove_if_file(stale)
        print(
            json.dumps(
                {"ok": False, "code": "INPUT_INVALID", "detail": f"{type(exc).__name__}: {exc}"},
                ensure_ascii=False,
            )
        )
        return 2

    data_tmp = data_path.with_suffix(data_path.suffix + ".tmp")
    manifest_tmp = manifest_path.with_suffix(manifest_path.suffix + ".tmp")
    try:
        data_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        data_tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        manifest = {
            "gate": "passed",
            "tool": TOOL,
            "version": TOOL_VERSION,
            "createdAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "schemaVersion": SCHEMA_VERSION,
            "inputs": {
                "eventsPath": str(events_path),
                "eventsSha256": hashes["eventsSha256"],
                "audioPath": str(audio_path),
                "audioSha256": hashes["audioSha256"],
                "eventCount": data["provenance"]["eventCount"],
                "cameraCount": data["provenance"]["cameraCount"],
            },
            "mapC": {
                "comparability": data["mapC"]["comparability"],
                "calibratorVersion": data["mapC"]["mapConfidence"]["calibratorVersion"],
                "mapcSha256": sha256_file(mapc_path) if mapc_path
                             else hashlib.sha256(b"identity:midi-export").hexdigest(),
            },
            "syncMode": args.sync_mode,
            "thresholds": REQUIRED_THRESHOLDS,
            "output": {
                "dataPath": str(data_path),
                "dataSha256": sha256_file(data_tmp),
                "manifestVersion": 1,
            },
        }
        manifest_tmp.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        if sha256_file(data_tmp) != manifest["output"]["dataSha256"]:
            raise GateError("OUTPUT_HASH_MISMATCH", "temp render-data sha changed before rename")
        # 两次原子替换；manifest 失败时删除已就位的 data，绝不留半对产物
        data_tmp.replace(data_path)
        manifest_tmp.replace(manifest_path)
    except Exception as exc:
        for stale in (data_tmp, manifest_tmp, data_path, manifest_path):
            remove_if_file(stale)
        code = exc.code if isinstance(exc, GateError) else "OUTPUT_WRITE_FAILED"
        print(
            json.dumps(
                {"ok": False, "code": code, "detail": f"{type(exc).__name__}: {exc}"},
                ensure_ascii=False,
            )
        )
        return 2

    print(
        json.dumps(
            {
                "ok": True,
                "data": str(data_path),
                "manifest": str(manifest_path),
                "events": len(data["events"]),
                "camera": len(data["camera"]),
                "audioDuration": audio_info["durationSec"],
                "dataSha256": manifest["output"]["dataSha256"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
