#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""C 组验收：C1–C12（mapC 标定器）。

直接运行：python -X utf8 scripts/test_calibrate_mapc.py
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
DANCING = HERE.parent
sys.path.insert(0, str(HERE))
import calibrate_mapc as calib  # noqa: E402

SRC = DANCING / "src"
AUDIO = Path(r"C:\Users\21420\Documents\deepseek-harness\default-workspace\out\Audio Export\1251.wav")
EVENTS = DANCING / "output" / "migration" / "score-data.p2.json"
SCRIPT = HERE / "calibrate_mapc.py"

CASES = []
STATE = {}


def case(cid: str, desc: str):
    def decorator(fn):
        CASES.append((cid, desc, fn))
        return fn

    return decorator


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run_cli(args: list[str]):
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", str(SCRIPT), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    lines = (proc.stdout or "").strip().splitlines()
    payload = json.loads(lines[-1]) if lines else {"raw_stderr": (proc.stderr or "")[-800:]}
    return proc.returncode, payload


def synth(a=1.0, b=0.0, n=900, jitter=0.003, decoys=0.02, seed=1, span=(1.0, 100.0), mapping=None):
    rng = np.random.default_rng(seed)
    perf = np.sort(rng.uniform(span[0], span[1], n))
    audio = mapping(perf) if mapping else a * perf + b
    onsets = audio + rng.normal(0.0, jitter, n)
    decoy_count = int(n * decoys)
    decoy = np.sort(rng.uniform(float(audio.min()), float(audio.max()), decoy_count))
    return perf, np.sort(np.concatenate([onsets, decoy]))


def setup() -> None:
    if not AUDIO.is_file():
        raise SystemExit(f"音频不存在：{AUDIO}")
    if not EVENTS.is_file():
        raise SystemExit(f"迁移事件不存在：{EVENTS}")
    STATE["tmp"] = DANCING / "output" / "calibration"
    STATE["tmp"].mkdir(parents=True, exist_ok=True)
    STATE["audio_sha"] = sha256(AUDIO)
    STATE["events_sha"] = sha256(EVENTS)

    audio_before = STATE["audio_sha"]
    events_before = STATE["events_sha"]
    out = STATE["tmp"] / "mapc.json"
    code, payload = run_cli(
        [
            "--audio", str(AUDIO),
            "--events", str(EVENTS),
            "--out", str(out),
            "--audio-sha256", audio_before,
        ]
    )
    STATE["real_code"] = code
    STATE["real_payload"] = payload
    STATE["real_doc"] = json.loads(out.read_text(encoding="utf-8"))
    STATE["real_report"] = json.loads(
        out.with_suffix(out.suffix + ".report.json").read_text(encoding="utf-8")
    )
    STATE["audio_after"] = sha256(AUDIO)
    STATE["events_after"] = sha256(EVENTS)


@case("C1", "输入身份：SHA 不符 -> AUDIO_UNRESOLVED")
def c1() -> None:
    code, payload = run_cli(
        [
            "--audio", str(AUDIO),
            "--events", str(EVENTS),
            "--out", str(STATE["tmp"] / "c1.json"),
            "--audio-sha256", "0" * 64,
        ]
    )
    assert code == 2 and payload.get("code") == "AUDIO_UNRESOLVED", payload


@case("C2", "合成夹具恢复已知仿射（a=1.002, b=0.1）")
def c2() -> None:
    perf, onsets = synth(a=1.002, b=0.1, n=900)
    result = calib.calibrate_from_peaks(perf, onsets)
    mapping = result["mapC"]
    assert mapping["type"] == "affine", mapping["type"]
    segment = mapping["segments"][0]
    assert abs(segment["a"] - 1.002) < 3e-4, segment["a"]
    assert abs(segment["b"] - 0.1) < 1e-3, segment["b"]
    assert mapping["comparability"] == "verified"
    STATE["c2"] = result


@case("C3", "局部漂移：两段斜率可被分段检出")
def c3() -> None:
    def mapping(p):
        return np.where(p <= 50.0, p, 50.0 + 1.004 * (p - 50.0))

    perf, onsets = synth(n=1000, mapping=mapping)
    result = calib.calibrate_from_peaks(perf, onsets)
    mapping_result = result["mapC"]
    assert mapping_result["type"] == "piecewise-affine", mapping_result["type"]
    assert len(mapping_result["segments"]) >= 2
    STATE["c3"] = result


@case("C4", "rubato 不误判为漂移（保持 affine）")
def c4() -> None:
    def mapping(p):
        return 1.001 * p + 0.05 + 0.020 * np.sin(2.0 * np.pi * p / 37.0)

    perf, onsets = synth(n=900, mapping=mapping)
    result = calib.calibrate_from_peaks(perf, onsets)
    assert result["mapC"]["type"] == "affine", result["mapC"]["type"]
    assert result["mapC"]["evidence"]["modelSelection"] == "affine"


@case("C5", "拟合/验证集合严格互斥（前80%偶块/奇块 + 末尾20%）")
def c5() -> None:
    perf = np.sort(np.random.default_rng(7).uniform(0.0, 100.0, 1000))
    fit, val_a, val_b = calib.split_events(perf)
    fit_ids, a_ids, b_ids = set(np.where(fit)[0]), set(np.where(val_a)[0]), set(np.where(val_b)[0])
    assert not (fit_ids & a_ids), "拟合集与验证集 A 有交集"
    assert not (fit_ids & b_ids), "拟合集与验证集 B 有交集"
    assert not (a_ids & b_ids), "验证集 A 与 B 有交集"
    assert len(fit_ids | a_ids | b_ids) == len(perf)
    horizon = float(perf.max()) * 0.8
    assert float(perf[fit].max()) < horizon and float(perf[val_b].min()) >= horizon


@case("C6", "验证集不达标 -> VALIDATION_FAILED，不写 verified")
def c6() -> None:
    def mapping(p):
        base = 1.001 * p + 0.05
        return np.where(p <= 80.0, base, base + 0.080)

    perf, onsets = synth(n=900, mapping=mapping)
    try:
        calib.calibrate_from_peaks(perf, onsets)
    except calib.CalibrationError as exc:
        assert exc.code == "VALIDATION_FAILED", exc.code
        return
    raise AssertionError("末段系统性偏移未被拒绝")


@case("C7", "legacy-unverified 不作真值/初值")
def c7() -> None:
    source = (HERE / "calibrate_mapc.py").read_text(encoding="utf-8")
    assert "0.998333" not in source
    assert "voicealign" not in source
    perf, onsets = synth(a=1.001, b=0.300, n=800)
    result = calib.calibrate_from_peaks(perf, onsets)
    segment = result["mapC"]["segments"][0]
    assert abs(segment["a"] - 1.001) < 3e-4
    assert abs(segment["b"] - 0.300) < 1e-3


@case("C8", "缺音频 / 缺事件 -> 明确拒绝码")
def c8() -> None:
    code, payload = run_cli(
        ["--audio", str(STATE["tmp"] / "missing.wav"), "--events", str(EVENTS),
         "--out", str(STATE["tmp"] / "c8a.json")]
    )
    assert code == 2 and payload.get("code") == "AUDIO_UNRESOLVED", payload
    empty = STATE["tmp"] / "empty-events.json"
    empty.write_text(json.dumps({"events": []}), encoding="utf-8")
    code, payload = run_cli(
        ["--audio", str(AUDIO), "--events", str(empty), "--out", str(STATE["tmp"] / "c8b.json")]
    )
    assert code == 2 and payload.get("code") == "NO_PERFORMANCE_SOURCE", payload


@case("C9", "确定性与幂等（同输入两次结果一致）")
def c9() -> None:
    perf, onsets = synth(a=1.0015, b=0.07, n=700, seed=3)
    first = calib.calibrate_from_peaks(perf, onsets)
    second = calib.calibrate_from_peaks(perf, onsets)
    assert first["mapC"]["segments"] == second["mapC"]["segments"]
    assert first["mapC"]["mapConfidence"] == second["mapC"]["mapConfidence"]


@case("C10", "只读性：音频与事件 SHA 前后一致")
def c10() -> None:
    assert STATE["audio_after"] == STATE["audio_sha"]
    assert STATE["events_after"] == STATE["events_sha"]


@case("C11", "分段契约：节点连续、a>0、段数≤8")
def c11() -> None:
    segments = STATE["c3"]["mapC"]["segments"]
    assert len(segments) <= 8
    for segment in segments:
        assert segment["a"] > 0.0
    for left, right in zip(segments, segments[1:]):
        assert abs((left["a"] * right["p0"] + left["b"]) - (right["a"] * right["p0"] + right["b"])) < 1e-9


@case("C12", "真实数据：要么 verified 且证据完整，要么明确拒绝")
def c12() -> None:
    code = STATE["real_code"]
    document = STATE["real_doc"]
    assert code == 0, STATE["real_payload"]
    mapping = document["mapC"]
    assert mapping["comparability"] == "verified"
    confidence = mapping["mapConfidence"]
    for key in ("value", "source", "calibratorVersion", "basis"):
        assert key in confidence, key
    assert confidence["calibratorVersion"] == "calib-1.1.0"
    evidence = mapping["evidence"]
    assert evidence["fit"]["n"] >= 200
    assert evidence["fit"]["coverage"] >= 0.90
    assert evidence["fit"]["residualP95"] <= 0.030
    assert evidence["validation"]["A"]["coverage"] >= 0.90
    assert evidence["validation"]["B"]["coverage"] >= 0.90
    assert evidence["validation"]["A"]["residualP95"] <= 0.030
    assert evidence["validation"]["B"]["residualP95"] <= 0.030
    assert STATE["real_report"]["inputs"]["pitchGroupCount"] >= 200


@case("C16", "MIDI pitch 同步读取，缺失或非法 pitch 不猜测")
def c16() -> None:
    source = STATE["tmp"] / "pitch-events.json"
    source.write_text(json.dumps({"events": [
        {"performanceSec": 0.0, "pitch": 60},
        {"performanceSec": 0.5, "pitch": 64},
    ]}), encoding="utf-8")
    assert calib.load_event_pitches(source).tolist() == [60, 64]
    source.write_text(json.dumps({"events": [
        {"performanceSec": 0.0, "pitch": 60},
        {"performanceSec": 0.5},
    ]}), encoding="utf-8")
    try:
        calib.load_event_pitches(source)
    except calib.CalibrationError as exc:
        assert exc.code == "NO_PERFORMANCE_SOURCE", exc.code
    else:
        raise AssertionError("部分缺失 pitch 被静默接受")


@case("C13", "证据增量：thresholds / splitIds / inputs 可机验")
def c13() -> None:
    perf, onsets = synth(n=600, seed=5)
    ids = [f"x{index}" for index in range(len(perf))]
    result = calib.calibrate_from_peaks(perf, onsets, event_ids=ids)
    calib.build_provenance(
        result["mapC"], audio_sha="a" * 64, events_sha="b" * 64,
        event_count=len(ids), capabilities=calib.CAPABILITIES,
    )
    evidence = result["mapC"]["evidence"]
    assert evidence["evidenceVersion"] == "1.1"
    assert evidence["thresholds"] == {
        "coverageMin": 0.90,
        "minAnchors": 200,
        "residualP95MaxSec": 0.030,
        "validationResidualP95MaxSec": 0.030,
        "slopeAcceptedRange": [0.95, 1.05],
        "maxSegments": 8,
    }
    split = evidence["splitIds"]
    sets = {name: set(split[name]) for name in ("fit", "valA", "valB")}
    for name in ("fit", "valA", "valB"):
        assert len(split[name]) == len(sets[name]), f"{name} has duplicate id"
    assert not (sets["fit"] & sets["valA"])
    assert not (sets["fit"] & sets["valB"])
    assert not (sets["valA"] & sets["valB"])
    assert sets["fit"] | sets["valA"] | sets["valB"] == set(ids)
    assert result["mapC"]["evidence"]["inputs"]["audioSha256"] == "a" * 64
    assert result["mapC"]["evidence"]["inputs"]["eventsSha256"] == "b" * 64


@case("C14", "event_ids 长度不符 / 非法 SHA 拒绝")
def c14() -> None:
    perf, onsets = synth(n=700, seed=6)
    try:
        calib.calibrate_from_peaks(perf, onsets, event_ids=[f"x{i}" for i in range(10)])
    except calib.CalibrationError as exc:
        assert exc.code == "EVIDENCE_INVALID", exc.code
    else:
        raise AssertionError("event_ids 长度不符未拒绝")
    result = calib.calibrate_from_peaks(
        perf, onsets, event_ids=[f"x{i}" for i in range(len(perf))]
    )
    try:
        calib.build_provenance(
            result["mapC"], audio_sha="zz", events_sha="a" * 64,
            event_count=len(perf), capabilities=calib.CAPABILITIES,
        )
    except calib.CalibrationError as exc:
        assert exc.code == "EVIDENCE_INVALID", exc.code
    else:
        raise AssertionError("非法 SHA 未拒绝")


@case("C15", "重复 eventId 拒绝")
def c15() -> None:
    perf, onsets = synth(n=700, seed=7)
    ids = [f"x{i}" for i in range(len(perf))]
    ids[1] = ids[0]
    try:
        calib.calibrate_from_peaks(perf, onsets, event_ids=ids)
    except calib.CalibrationError as exc:
        assert exc.code == "EVIDENCE_INVALID", exc.code
    else:
        raise AssertionError("重复 eventId 未拒绝")


def main() -> int:
    setup()
    rows = []
    for cid, desc, fn in CASES:
        try:
            fn()
            rows.append((cid, desc, True, "ok"))
        except AssertionError as exc:
            rows.append((cid, desc, False, str(exc)))
        except Exception as exc:  # noqa: BLE001
            rows.append((cid, desc, False, f"{type(exc).__name__}: {exc}"))

    for cid, desc, ok, detail in rows:
        print(f"{cid:<4} {'PASS' if ok else 'FAIL'}  {desc}" + ("" if ok else f"\n       -> {detail}"))
    failed = [row for row in rows if not row[2]]
    print("-" * 72)
    print(f"C1-C{len(CASES)}: {len(CASES) - len(failed)}/{len(CASES)} PASS; 失败 {len(failed)}")
    if STATE.get("real_code") is not None:
        print(f"真实数据: exit={STATE['real_code']} {STATE['real_payload']}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
