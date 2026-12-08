#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""D 组：prepare_render_data.py 的门禁验收（P1–P25）。

直接运行：python -X utf8 scripts/test_prepare_render_data.py
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import prepare_render_data as prep  # noqa: E402

DANCING = HERE.parent
WORK = DANCING / "output" / "d-stage"
SCRIPT = HERE / "prepare_render_data.py"
VERIFY = HERE / "verify_render_bundle.py"
SETTINGS = DANCING / "src" / "settings.json"

CASES = []
STATE = {}


def case(cid, desc):
    def decorator(fn):
        CASES.append((cid, desc, fn))
        return fn
    return decorator


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_wav(path: Path, seconds: float = 5.0) -> None:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(8000)
        handle.writeframes(b"\x00\x00" * int(8000 * seconds))


def run_tool(script: Path, args):
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", str(script), *args],
        capture_output=True, text=True, encoding="utf-8",
    )
    lines = (proc.stdout or "").strip().splitlines()
    payload = json.loads(lines[-1]) if lines else {"stderr": (proc.stderr or "")[-600:]}
    return proc.returncode, payload


def run(args):
    return run_tool(SCRIPT, args)


def base_docs(tmp: Path):
    events = {
        "schemaVersion": "p2-v1.3",
        "score": {"title": "fixture", "subtitle": "", "composer": "",
                  "svgPath": "score/score.svg", "width": 9530, "height": 327},
        "scoreDuration": 10.0,
        "events": [
            {"eventId": f"e{i}", "scoreId": f"m{i}", "performanceSec": round(1.0 + i * 0.018, 4),
             "durationPerfSec": 0.1, "geometry": {"x": i, "y": 0},
             "pitch": 60, "velocity": 60, "kind": "attack"}
            for i in range(210)
        ],
        "camera": [{"performanceSec": 1.5, "audioSec": None, "x": 0.5, "y": 0}],
    }
    events_path = tmp / "events.json"
    audio_path = tmp / "audio.wav"
    write_wav(audio_path)
    events_path.write_text(json.dumps(events, ensure_ascii=False), encoding="utf-8")
    mapc = {
        "schemaVersion": "p2-v1.3",
        "mapC": {
            "type": "affine",
            "segments": [{"p0": 0.0, "a": 1.0, "b": 0.05}],
            "comparability": "verified",
            "mapConfidence": {"value": 0.9, "source": "fixture", "calibratorVersion": "calib-1.0.0"},
            "evidence": {
                "evidenceVersion": "1.1",
                "inputs": {"audioSha256": sha256(audio_path), "eventsSha256": sha256(events_path),
                           "eventCount": len(events["events"])},
                "thresholds": {"coverageMin": 0.9, "minAnchors": 200,
                               "residualP95MaxSec": 0.03,
                               "validationResidualP95MaxSec": 0.03,
                               "slopeAcceptedRange": [0.95, 1.05],
                               "maxSegments": 8},
                "splitIds": {
                    "fit": [f"e{i}" for i in range(200)],
                    "valA": [f"e{i}" for i in range(200, 205)],
                    "valB": [f"e{i}" for i in range(205, 210)],
                },
                "fit": {"n": 200, "coverage": 1.0, "residualP50": 0.001, "residualP95": 0.002},
                "validation": {
                    "A": {"n": 5, "matched": 5, "coverage": 1.0, "residualP95": 0.002},
                    "B": {"n": 5, "matched": 5, "coverage": 1.0, "residualP95": 0.002},
                },
                "c0": {"offsetPeakRatio": 3.0, "coverageFirst10": 1.0,
                       "coverageLast10": 1.0, "matchDistanceP50": 0.002,
                       "matchDistanceP95": 0.004},
            },
        },
    }
    mapc_path = tmp / "mapc.json"
    mapc_path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")
    return events_path, audio_path, mapc_path, mapc


def run_case(workdir: Path, mutate=None):
    workdir.mkdir(parents=True, exist_ok=True)
    events_path, audio_path, mapc_path, mapc = base_docs(workdir)
    if mutate:
        mutate(events_path, mapc, mapc_path, audio_path)
    data_out = workdir / "render-data.json"
    manifest_out = workdir / "render-manifest.json"
    return run(["--events", str(events_path), "--mapc", str(mapc_path),
                "--audio", str(audio_path), "--data-out", str(data_out),
                "--manifest-out", str(manifest_out)]), data_out, manifest_out


def setup():
    WORK.mkdir(parents=True, exist_ok=True)
    STATE["tmp"] = WORK / "cases"
    STATE["tmp"].mkdir(parents=True, exist_ok=True)


@case("P1", "合法输入：生成 render-data + manifest，SHA 可复算")
def p1():
    (code, payload), data_out, manifest_out = run_case(STATE["tmp"] / "p1")
    assert code == 0, payload
    data = json.loads(data_out.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_out.read_text(encoding="utf-8"))
    assert data["events"][0]["audioSec"] == 1.05
    assert abs(data["events"][0]["durationAudioSec"] - 0.1) < 1e-9
    assert data["camera"][0]["audioSec"] == 1.55
    assert manifest["output"]["dataSha256"] == sha256(data_out)
    assert manifest["inputs"]["eventsSha256"] == sha256(Path(manifest["inputs"]["eventsPath"]))


@case("P2", "legacy-unverified 正式模式拒绝")
def p2():
    def mutate(_e, mapc, path, _a):
        mapc["mapC"]["comparability"] = "legacy-unverified"
        path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")
    (code, payload), _, _ = run_case(STATE["tmp"] / "p2", mutate)
    assert code == 2 and payload.get("code") == "UNVERIFIED_CALIBRATION", payload


@case("P3", "缺少 evidence 拒绝")
def p3():
    def mutate(_e, mapc, path, _a):
        mapc["mapC"].pop("evidence")
        path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")
    (code, payload), _, _ = run_case(STATE["tmp"] / "p3", mutate)
    assert code == 2 and payload.get("code") == "EVIDENCE_INVALID", payload


@case("P4", "音频 SHA 与证据不符拒绝")
def p4():
    def mutate(_e, mapc, path, _a):
        mapc["mapC"]["evidence"]["inputs"]["audioSha256"] = "0" * 64
        path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")
    (code, payload), _, _ = run_case(STATE["tmp"] / "p4", mutate)
    assert code == 2 and payload.get("code") == "INPUT_IDENTITY_MISMATCH", payload


@case("P5", "splitIds 有交集拒绝")
def p5():
    def mutate(_e, mapc, path, _a):
        mapc["mapC"]["evidence"]["splitIds"] = {
            "fit": [f"e{i}" for i in range(200)],
            "valA": ["e0"],
            "valB": [f"e{i}" for i in range(1, 210)],
        }
        path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")
    (code, payload), _, _ = run_case(STATE["tmp"] / "p5", mutate)
    assert code == 2 and payload.get("code") == "EVIDENCE_INVALID", payload


@case("P6", "阈值与冻结值不符拒绝")
def p6():
    def mutate(_e, mapc, path, _a):
        mapc["mapC"]["evidence"]["thresholds"]["residualP95MaxSec"] = 0.06
        path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")
    (code, payload), _, _ = run_case(STATE["tmp"] / "p6", mutate)
    assert code == 2 and payload.get("code") == "EVIDENCE_INVALID", payload


@case("P7", "audioSec 与 mapC(perf) 不一致拒绝")
def p7():
    def mutate(events_path, mapc, mapc_path, _a):
        doc = json.loads(events_path.read_text(encoding="utf-8"))
        doc["events"][1]["audioSec"] = 99.0
        events_path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        # 同步更新证据里的 events SHA，确保命中 AUDIO_SEC 检查而不是身份检查
        mapc["mapC"]["evidence"]["inputs"]["eventsSha256"] = sha256(events_path)
        mapc_path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")
    (code, payload), _, _ = run_case(STATE["tmp"] / "p7", mutate)
    assert code == 2 and payload.get("code") == "AUDIO_SEC_INCONSISTENT", payload


@case("P8", "失败时清除旧产物")
def p8():
    workdir = STATE["tmp"] / "p8"
    (code, payload), data_out, manifest_out = run_case(workdir)
    assert code == 0, payload
    assert data_out.exists() and manifest_out.exists()
    events_path, audio_path, mapc_path, mapc = base_docs(workdir)
    mapc["mapC"]["comparability"] = "unverified"
    mapc_path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")
    code, payload = run(["--events", str(events_path), "--mapc", str(mapc_path),
                         "--audio", str(audio_path), "--data-out", str(data_out),
                         "--manifest-out", str(manifest_out)])
    assert code == 2, payload
    assert not data_out.exists() and not manifest_out.exists()


@case("P9", "旧 schema mapc 拒绝")
def p9():
    def mutate(_e, mapc, path, _a):
        mapc["schemaVersion"] = "v1"
        path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")
    (code, payload), _, _ = run_case(STATE["tmp"] / "p9", mutate)
    assert code == 2 and payload.get("code") == "LEGACY_SCHEMA", payload


@case("P10", "manifest 与 render-data 的 SHA-256 绑定")
def p10():
    workdir = STATE["tmp"] / "p10"
    (code, payload), data_out, manifest_out = run_case(workdir)
    assert code == 0, payload
    vcode, vpayload = run_tool(
        VERIFY, ["--data", str(data_out), "--manifest", str(manifest_out)]
    )
    assert vcode == 0 and vpayload.get("ok"), vpayload
    # 篡改数据文件后，哈希绑定必须失效
    data_out.write_text(data_out.read_text(encoding="utf-8") + " ", encoding="utf-8")
    vcode, vpayload = run_tool(
        VERIFY, ["--data", str(data_out), "--manifest", str(manifest_out)]
    )
    assert vcode == 2 and vpayload.get("code") == "OUTPUT_HASH_MISMATCH", vpayload


@case("P11", "camera 时间超出音频范围拒绝")
def p11():
    def mutate(events_path, mapc, mapc_path, _a):
        doc = json.loads(events_path.read_text(encoding="utf-8"))
        doc["camera"][0]["performanceSec"] = 99.0
        events_path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        mapc["mapC"]["evidence"]["inputs"]["eventsSha256"] = sha256(events_path)
        mapc_path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")
    (code, payload), _, _ = run_case(STATE["tmp"] / "p11", mutate)
    assert code == 2 and payload.get("code") == "AUDIO_SEC_INCONSISTENT", payload


@case("P12", "已存 audioSec 非数字拒绝")
def p12():
    def mutate(events_path, mapc, mapc_path, _a):
        doc = json.loads(events_path.read_text(encoding="utf-8"))
        doc["events"][1]["audioSec"] = "1.05"
        events_path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        mapc["mapC"]["evidence"]["inputs"]["eventsSha256"] = sha256(events_path)
        mapc_path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")
    (code, payload), _, _ = run_case(STATE["tmp"] / "p12", mutate)
    assert code == 2 and payload.get("code") == "AUDIO_SEC_INCONSISTENT", payload


@case("P13", "eventCount 非整数拒绝")
def p13():
    def mutate(_e, mapc, path, _a):
        mapc["mapC"]["evidence"]["inputs"]["eventCount"] = True
        path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")
    (code, payload), _, _ = run_case(STATE["tmp"] / "p13", mutate)
    assert code == 2 and payload.get("code") == "INPUT_IDENTITY_MISMATCH", payload


@case("P14", "分段 mapC 不连续拒绝")
def p14():
    def mutate(_e, mapc, path, _a):
        mapc["mapC"]["type"] = "piecewise-affine"
        mapc["mapC"]["segments"] = [
            {"p0": 0.0, "a": 1.0, "b": 0.05},
            {"p0": 5.0, "a": 1.0, "b": 0.06},
        ]
        path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")
    (code, payload), _, _ = run_case(STATE["tmp"] / "p14", mutate)
    assert code == 2 and payload.get("code") == "EVIDENCE_INVALID", payload


@case("P15", "证据指标超过冻结阈值拒绝")
def p15():
    def mutate(_e, mapc, path, _a):
        mapc["mapC"]["evidence"]["fit"]["residualP95"] = 0.060
        path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")
    (code, payload), _, _ = run_case(STATE["tmp"] / "p15", mutate)
    assert code == 2 and payload.get("code") == "EVIDENCE_INVALID", payload


@case("P16", "splitIds 组内重复拒绝")
def p16():
    def mutate(_e, mapc, path, _a):
        mapc["mapC"]["evidence"]["splitIds"]["fit"] = (
            [f"e{i}" for i in range(200)] + ["e0"]
        )
        path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")
    (code, payload), _, _ = run_case(STATE["tmp"] / "p16", mutate)
    assert code == 2 and payload.get("code") == "EVIDENCE_INVALID", payload


@case("P17", "负 audioSec 严格拒绝")
def p17():
    def mutate(_e, mapc, path, _a):
        mapc["mapC"]["segments"][0]["b"] = -2.0
        path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")
    (code, payload), _, _ = run_case(STATE["tmp"] / "p17", mutate)
    assert code == 2 and payload.get("code") == "AUDIO_SEC_INCONSISTENT", payload


@case("P18", "分段斜率超出冻结范围拒绝")
def p18():
    def mutate(_e, mapc, path, _a):
        mapc["mapC"]["segments"][0]["a"] = 1.2
        path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")
    (code, payload), _, _ = run_case(STATE["tmp"] / "p18", mutate)
    assert code == 2 and payload.get("code") == "EVIDENCE_INVALID", payload


@case("P19", "C0 预检证据不达标拒绝")
def p19():
    def mutate(_e, mapc, path, _a):
        mapc["mapC"]["evidence"]["c0"]["offsetPeakRatio"] = 1.0
        path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")
    (code, payload), _, _ = run_case(STATE["tmp"] / "p19", mutate)
    assert code == 2 and payload.get("code") == "EVIDENCE_INVALID", payload


@case("P20", "C0 matchDistanceP50 超过 0.05 拒绝")
def p20():
    def mutate(_e, mapc, path, _a):
        mapc["mapC"]["evidence"]["c0"]["matchDistanceP50"] = 0.051
        path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")
    (code, payload), _, _ = run_case(STATE["tmp"] / "p20", mutate)
    assert code == 2 and payload.get("code") == "EVIDENCE_INVALID", payload


@case("P21", "fps/introFrames 边界一致（intro=0 允许）")
def p21():
    assert prep.parse_axis({"render": {"fps": 60, "introFrames": 0}}) == (60, 0)
    for bad in (
        {"render": {"fps": 0, "introFrames": 5}},
        {"render": {"fps": 60, "introFrames": -1}},
        {"render": {"fps": True, "introFrames": 5}},
    ):
        try:
            prep.parse_axis(bad)
        except prep.GateError:
            continue
        raise AssertionError(f"parse_axis accepted {bad}")


@case("P22", "staff/voice/system 不被静默折叠")
def p22():
    def mutate(events_path, mapc, mapc_path, _a):
        doc = json.loads(events_path.read_text(encoding="utf-8"))
        doc["events"][0].update({"staff": 1, "voice": "2", "system": 1})
        doc["events"][1].update({"staff": 2, "voice": "5", "system": 0})
        events_path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        mapc["mapC"]["evidence"]["inputs"]["eventsSha256"] = sha256(events_path)
        mapc_path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")
    (code, payload), data_out, _ = run_case(STATE["tmp"] / "p22", mutate)
    assert code == 0, payload
    data = json.loads(data_out.read_text(encoding="utf-8"))
    assert data["events"][0]["staff"] == 1 and data["events"][0]["voice"] == "2"
    assert data["events"][1]["staff"] == 2 and data["events"][1]["voice"] == "5"


@case("P23", "输出写入失败时不留下半对产物")
def p23():
    workdir = STATE["tmp"] / "p23"
    workdir.mkdir(parents=True, exist_ok=True)
    events_path, audio_path, mapc_path, _ = base_docs(workdir)
    data_out = workdir / "render-data.json"
    # 把 manifest 输出指向一个目录，强制写入失败
    manifest_dir = workdir / "manifest-dir"
    manifest_dir.mkdir(exist_ok=True)
    code, payload = run(["--events", str(events_path), "--mapc", str(mapc_path),
                         "--audio", str(audio_path), "--data-out", str(data_out),
                         "--manifest-out", str(manifest_dir)])
    assert code == 2 and payload.get("code") == "OUTPUT_WRITE_FAILED", payload
    assert not data_out.exists()
    assert not data_out.with_suffix(".json.tmp").exists()
    assert not manifest_dir.with_suffix(".tmp").exists()


@case("P24", "目录不可创建时同样返回 OUTPUT_WRITE_FAILED")
def p24():
    workdir = STATE["tmp"] / "p24"
    workdir.mkdir(parents=True, exist_ok=True)
    blocker = workdir / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    events_path, audio_path, mapc_path, _ = base_docs(workdir)
    data_out = blocker / "render-data.json"
    code, payload = run(["--events", str(events_path), "--mapc", str(mapc_path),
                         "--audio", str(audio_path), "--data-out", str(data_out),
                         "--manifest-out", str(workdir / "manifest.json")])
    assert code == 2 and payload.get("code") == "OUTPUT_WRITE_FAILED", payload
    assert not data_out.exists()


@case("P25", "fit/valA/valB coverage 超出 [0,1] 拒绝")
def p25():
    targets = (
        ("fit", ("fit",)),
        ("valA", ("validation", "A")),
        ("valB", ("validation", "B")),
    )
    for label, parts in targets:
        def mutate(_e, mapc, path, _a, keys=parts):
            node = mapc["mapC"]["evidence"]
            for key in keys[:-1]:
                node = node[key]
            node[keys[-1]]["coverage"] = 1.5
            path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")
        (code, payload), _, _ = run_case(STATE["tmp"] / f"p25-{label}", mutate)
        assert code == 2 and payload.get("code") == "EVIDENCE_INVALID", (label, payload)


@case("P26", "仅裁掉音频起点前的 camera 预滚并在 0 秒保留位置")
def p26():
    def mutate(events_path, mapc, mapc_path, _audio_path):
        events = json.loads(events_path.read_text(encoding="utf-8"))
        events["camera"] = [{"performanceSec": 0.0, "audioSec": None, "x": 0.5, "y": 0.0}]
        events_path.write_text(json.dumps(events, ensure_ascii=False), encoding="utf-8")
        mapc["mapC"]["segments"][0]["b"] = -0.1
        mapc["mapC"]["evidence"]["inputs"]["eventsSha256"] = sha256(events_path)
        mapc_path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")

    (code, payload), data_out, _ = run_case(STATE["tmp"] / "p26", mutate)
    assert code == 0, payload
    data = json.loads(data_out.read_text(encoding="utf-8"))
    assert len(data["camera"]) == 1
    assert data["camera"][0]["audioSec"] == 0.0
    assert abs(data["camera"][0]["performanceSec"] - 0.1) < 1e-9
    assert data["camera"][0]["x"] == 0.5 and data["camera"][0]["y"] == 0.0
    assert data["provenance"]["cameraPrerollTrimmed"] == 1


@case("P27", "迁移事件从 source 保留 staff/voice，供现有声部配色分组")
def p27():
    groups = [(1, "1"), (1, "2"), (2, "5"), (2, "6")]

    def mutate(events_path, mapc, mapc_path, _audio_path):
        events = json.loads(events_path.read_text(encoding="utf-8"))
        for event, (staff, voice) in zip(events["events"], groups):
            event["source"] = {"staff": staff, "voice": voice, "system": staff - 1}
        events_path.write_text(json.dumps(events, ensure_ascii=False), encoding="utf-8")
        mapc["mapC"]["evidence"]["inputs"]["eventsSha256"] = sha256(events_path)
        mapc_path.write_text(json.dumps(mapc, ensure_ascii=False), encoding="utf-8")

    (code, payload), data_out, _ = run_case(STATE["tmp"] / "p27", mutate)
    assert code == 0, payload
    data = json.loads(data_out.read_text(encoding="utf-8"))
    actual = {(event["staff"], event["voice"], event["system"])
              for event in data["events"][:len(groups)]}
    assert actual == {(staff, voice, staff - 1) for staff, voice in groups}


def main():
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
    print(f"P1-P{len(rows)}: {len(rows) - len(failed)}/{len(rows)} PASS; 失败 {len(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
