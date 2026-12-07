#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""B 组验收：B1–B17（迁移语义）。

直接运行（不要用 `python -m unittest`，也不要依赖 `node --test`）：
  python -X utf8 scripts/test_migrate_legacy.py

覆盖：
- 正常迁移 B1–B9
- 必须拒绝 B10–B14
- 语义一致性 B15–B17
- 附加守卫：输入文件未被修改、正式数据未被覆盖、兼容视图可回溯。
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DANCING = HERE.parent
SRC = DANCING / "src"
WORKSPACE = SRC.parents[3]
AUDIO = WORKSPACE / "out" / "Audio Export" / "1251.wav"
MIGRATE = HERE / "migrate_legacy.py"
GATE = HERE / "render_gate.py"

LEGACY = SRC / "score-data.json"
VOICE = SRC / "score-data.voicealign.json"

CASES: list[tuple[str, str, object]] = []
STATE: dict = {}


def case(cid: str, desc: str):
    def decorator(fn):
        CASES.append((cid, desc, fn))
        return fn

    return decorator


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_script(script: Path, args: list[str]) -> tuple[int, dict]:
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", str(script), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    last = (proc.stdout or "").strip().splitlines()
    payload = json.loads(last[-1]) if last else {"raw_stderr": (proc.stderr or "")[-800:]}
    return proc.returncode, payload


def run_migrate(src: Path, out: Path, extra: list[str]) -> tuple[int, dict]:
    return run_script(MIGRATE, [str(src), "--out", str(out), *extra])


def write_fixture(name: str, doc: dict) -> Path:
    path = STATE["tmp"] / f"{name}.json"
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return path


def close(a: float, b: float, tol: float) -> bool:
    return abs(float(a) - float(b)) <= tol


def events_of(doc: dict) -> list[dict]:
    return doc.get("activations") if doc.get("activations") else doc.get("events")


def _ensure_tmp_root() -> Path:
    """沙箱只保证工作区可写；测试产物直接放已存在的 output/migration/（已忽略）。"""
    root = DANCING / "output" / "migration"
    root.mkdir(parents=True, exist_ok=True)
    return root


# ---------------------------------------------------------------- setup


def setup() -> None:
    if not AUDIO.is_file():
        raise SystemExit(f"录音不存在，无法执行 B10 音频身份用例：{AUDIO}")
    STATE["tmp"] = _ensure_tmp_root()
    STATE["sha_legacy"] = sha256(LEGACY)
    STATE["sha_voice"] = sha256(VOICE)
    STATE["legacy_doc"] = json.loads(LEGACY.read_text(encoding="utf-8"))
    STATE["voice_doc"] = json.loads(VOICE.read_text(encoding="utf-8"))

    legacy_out = STATE["tmp"] / "migrated-legacy.json"
    voice_out = STATE["tmp"] / "migrated-voicealign.json"
    compat_out = STATE["tmp"] / "compat-legacy.json"

    code, summary = run_migrate(
        LEGACY, legacy_out, ["--audio", str(AUDIO), "--compat-out", str(compat_out)]
    )
    assert code == 0, f"旧数据迁移失败: {summary}"
    code, summary = run_migrate(VOICE, voice_out, ["--audio", str(AUDIO)])
    assert code == 0, f"候选数据迁移失败: {summary}"

    STATE["legacy_out_path"] = legacy_out
    STATE["voice_out_path"] = voice_out
    STATE["legacy_out"] = json.loads(legacy_out.read_text(encoding="utf-8"))
    STATE["voice_out"] = json.loads(voice_out.read_text(encoding="utf-8"))
    STATE["compat"] = json.loads(compat_out.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- B1–B9


@case("B1", "事件数守恒")
def b1() -> None:
    old_src = events_of(STATE["legacy_doc"])
    voice_src = events_of(STATE["voice_doc"])
    assert len(STATE["legacy_out"]["events"]) == len(old_src) == 1314
    assert len(STATE["voice_out"]["events"]) == len(voice_src) == 1302


@case("B2", "performanceSec 与旧 time 逐值相等（旧数据）/ 逆映射可复原（候选）")
def b2() -> None:
    src = events_of(STATE["legacy_doc"])
    out = STATE["legacy_out"]["events"]
    for i, (a, b) in enumerate(zip(src, out)):
        assert b["performanceSec"] == a["time"], f"旧数据 event[{i}] performanceSec 被改动"
    scale = 0.998333
    offset = 0.005
    for i, (a, b) in enumerate(zip(events_of(STATE["voice_doc"]), STATE["voice_out"]["events"])):
        stored = b["audioSec"]
        recovered = b["performanceSec"]
        assert close(scale * recovered + offset, stored, 1e-3), f"候选 event[{i}] 逆映射不自洽"
        assert recovered != a["time"], f"候选 event[{i}] 未做域还原（time 被直接当 performanceSec）"


@case("B3", "durationPerfSec 与旧 duration 逐值相等（旧数据）")
def b3() -> None:
    for i, (a, b) in enumerate(
        zip(events_of(STATE["legacy_doc"]), STATE["legacy_out"]["events"])
    ):
        assert b["durationPerfSec"] == a["duration"], f"event[{i}] duration 被改动"
    scale = 0.998333
    for i, (a, b) in enumerate(
        zip(events_of(STATE["voice_doc"]), STATE["voice_out"]["events"])
    ):
        assert b["durationAudioSec"] == a["duration"], f"候选 event[{i}] audio 时值被改动"
        assert close(b["durationPerfSec"] * scale, a["duration"], 1e-6)


@case("B4", "geometry 与旧 x/y 逐值相等（不重算）")
def b4() -> None:
    for i, (a, b) in enumerate(
        zip(events_of(STATE["legacy_doc"]), STATE["legacy_out"]["events"])
    ):
        assert b["geometry"]["x"] == a["x"] and b["geometry"]["y"] == a["y"], f"event[{i}]"
    for i, (a, b) in enumerate(
        zip(events_of(STATE["voice_doc"]), STATE["voice_out"]["events"])
    ):
        assert b["geometry"]["x"] == a["x"] and b["geometry"]["y"] == a["y"], f"候选 event[{i}]"


@case("B5", "mapC 与 audioSec 一致：未标定 -> unavailable + 全 null；候选 -> legacy-unverified")
def b5() -> None:
    old = STATE["legacy_out"]
    assert old["maps"]["mapC"] == {"type": "unavailable", "reason": "NO_CALIBRATION"}
    assert all(e["audioSec"] is None for e in old["events"])
    assert all(c["audioSec"] is None for c in old["camera"])
    voice = STATE["voice_out"]
    map_c = voice["maps"]["mapC"]
    assert map_c["type"] == "affine"
    assert map_c["comparability"] == "legacy-unverified"
    assert "no calibration record" in map_c["evidence"]
    assert all(e["audioSec"] is not None for e in voice["events"])


@case("B6", "eventId / scoreId 唯一性保持")
def b6() -> None:
    for name, doc in (("legacy", STATE["legacy_out"]), ("voice", STATE["voice_out"])):
        ids = [e["eventId"] for e in doc["events"]]
        score_ids = [e["scoreId"] for e in doc["events"]]
        assert len(ids) == len(set(ids)), f"{name} eventId 有重复"
        assert len(score_ids) == len(set(score_ids)), f"{name} scoreId 有重复"
    src_ids = {e["eventId"] for e in events_of(STATE["legacy_doc"])}
    out_ids = {e["eventId"] for e in STATE["legacy_out"]["events"]}
    assert src_ids == out_ids


@case("B7", "camera 条数 / performanceSec 栅格 / x,y 不变")
def b7() -> None:
    for name, src_doc, out_doc in (
        ("legacy", STATE["legacy_doc"], STATE["legacy_out"]),
        ("voice", STATE["voice_doc"], STATE["voice_out"]),
    ):
        src_cam = src_doc["camera"]
        out_cam = out_doc["camera"]
        assert len(out_cam) == len(src_cam) == 241, f"{name} camera 条数"
        for i, (a, b) in enumerate(zip(src_cam, out_cam)):
            assert b["performanceSec"] == a["time"], f"{name} camera[{i}] time"
            assert b["x"] == a["x"] and b["y"] == a["y"], f"{name} camera[{i}] x/y"


@case("B8", "scoreDuration = 120.48 且不再决定帧数")
def b8() -> None:
    assert STATE["legacy_out"]["scoreDuration"] == 120.48
    assert STATE["voice_out"]["scoreDuration"] == 120.48
    assert "does not determine frame count" in STATE["legacy_out"]["durationPolicy"]


@case("B9", "只保留一份事件数组；兼容视图可逐值回溯")
def b9() -> None:
    normalized = STATE["legacy_out"]
    assert "activations" not in normalized
    assert "events" in normalized and isinstance(normalized["events"], list)
    assert "time" not in normalized["events"][0]
    compat = STATE["compat"]
    src = events_of(STATE["legacy_doc"])
    acts = compat["activations"]
    assert len(acts) == len(src) == 1314
    for i, (a, b) in enumerate(zip(src, acts)):
        for key in ("time", "duration", "x", "y", "staff", "voice", "pitch",
                    "velocity", "scoreId", "kind", "system", "eventId"):
            assert b[key] == a[key], f"兼容视图 event[{i}].{key} 不可回溯"


# ---------------------------------------------------------------- B10–B14


@case("B10", "audioPath 不存在 / SHA 不符 -> AUDIO_UNRESOLVED")
def b10() -> None:
    missing = STATE["tmp"] / "no-such.wav"
    code, payload = run_migrate(LEGACY, STATE["tmp"] / "x1.json", ["--audio", str(missing)])
    assert code == 2 and payload.get("code") == "AUDIO_UNRESOLVED", payload
    code, payload = run_migrate(
        LEGACY,
        STATE["tmp"] / "x2.json",
        ["--audio", str(AUDIO), "--audio-sha256", "0" * 64],
    )
    assert code == 2 and payload.get("code") == "AUDIO_UNRESOLVED", payload
    # 决策 1：旧路径缺失不是拒绝，只记录不可解析 + 警告
    code, payload = run_migrate(LEGACY, STATE["tmp"] / "x3.json", [])
    assert code == 0, payload
    out = json.loads((STATE["tmp"] / "x3.json").read_text(encoding="utf-8"))
    assert out["audio"]["exists"] is False
    assert out["audio"]["identityVerified"] is False
    assert any("LEGACY_AUDIO_PATH_MISSING" in w for w in payload["warnings"])


@case("B11", "未标定 -> REQUIRE_CALIBRATION；legacy-unverified 正式门禁 -> UNVERIFIED_CALIBRATION")
def b11() -> None:
    code, payload = run_script(GATE, [str(STATE["legacy_out_path"])])
    assert code == 2 and payload.get("code") == "REQUIRE_CALIBRATION", payload
    # legacy-unverified 不能因为 audioSec 非空就获得正式渲染资格
    code, payload = run_script(GATE, [str(STATE["voice_out_path"])])
    assert code == 2 and payload.get("code") == "UNVERIFIED_CALIBRATION", payload
    # 诊断模式允许查看，但状态必须显式标为未验证
    code, payload = run_script(GATE, ["--mode", "diagnostic", str(STATE["voice_out_path"])])
    assert code == 0 and payload.get("status") == "diagnostic-unverified", payload
    # 旧 schema 不归本门禁管（旧消费者仍读旧文件）
    code, payload = run_script(GATE, [str(SRC / "score-data.json")])
    assert code == 0 and payload.get("status") == "legacy", payload


@case("B12", "timeMap scale/offset 非法 -> LEGACY_MAP_INVALID")
def b12() -> None:
    variants = [
        {"scale": 0, "offset": 0.0, "applied": True},
        {"scale": None, "offset": 0.0, "applied": True},
        {"scale": 0.998333, "offset": 0.005, "applied": False},
    ]
    for index, map_value in enumerate(variants):
        doc = json.loads(json.dumps(STATE["legacy_doc"]))
        doc["timeMap"] = map_value
        src = write_fixture(f"bad-map-{index}", doc)
        code, payload = run_migrate(
            src, STATE["tmp"] / f"bad-map-{index}.out.json", ["--audio", str(AUDIO)]
        )
        assert code == 2 and payload.get("code") == "LEGACY_MAP_INVALID", payload


@case("B13", "时间非单调 / 负时值 / 末端越界 -> LEGACY_DATA_INCONSISTENT")
def b13() -> None:
    doc = json.loads(json.dumps(STATE["legacy_doc"]))
    doc["activations"][10]["time"] = doc["activations"][0]["time"] - 1.0
    src = write_fixture("bad-monotonic", doc)
    code, payload = run_migrate(src, STATE["tmp"] / "b13a.json", ["--audio", str(AUDIO)])
    assert code == 2 and payload.get("code") == "LEGACY_DATA_INCONSISTENT", payload

    doc = json.loads(json.dumps(STATE["legacy_doc"]))
    doc["activations"][5]["duration"] = -0.1
    src = write_fixture("bad-duration", doc)
    code, payload = run_migrate(src, STATE["tmp"] / "b13b.json", ["--audio", str(AUDIO)])
    assert code == 2 and payload.get("code") == "LEGACY_DATA_INCONSISTENT", payload

    doc = json.loads(json.dumps(STATE["legacy_doc"]))
    last = doc["activations"][-1]
    last["duration"] = doc["musicDuration"] - last["time"] + 1.0
    src = write_fixture("bad-overflow", doc)
    code, payload = run_migrate(src, STATE["tmp"] / "b13c.json", ["--audio", str(AUDIO)])
    assert code == 2 and payload.get("code") == "LEGACY_DATA_INCONSISTENT", payload


@case("B14", "camera 为空 / 与事件轴无重叠 -> CAMERA_UNUSABLE")
def b14() -> None:
    doc = json.loads(json.dumps(STATE["legacy_doc"]))
    doc["camera"] = []
    src = write_fixture("bad-camera-empty", doc)
    code, payload = run_migrate(src, STATE["tmp"] / "b14a.json", ["--audio", str(AUDIO)])
    assert code == 2 and payload.get("code") == "CAMERA_UNUSABLE", payload

    doc = json.loads(json.dumps(STATE["legacy_doc"]))
    for point in doc["camera"]:
        point["time"] += 1000.0
    src = write_fixture("bad-camera-shift", doc)
    code, payload = run_migrate(src, STATE["tmp"] / "b14b.json", ["--audio", str(AUDIO)])
    assert code == 2 and payload.get("code") == "CAMERA_UNUSABLE", payload


# ---------------------------------------------------------------- B15–B17


@case("B15", "camera 与事件同域，无未声明的时间域转换")
def b15() -> None:
    for name, doc in (("legacy", STATE["legacy_out"]), ("voice", STATE["voice_out"])):
        for i, event in enumerate(doc["events"]):
            assert "time" not in event, f"{name} event[{i}] 仍带歧义 time 字段"
            assert isinstance(event["performanceSec"], float), f"{name} event[{i}]"
        for i, point in enumerate(doc["camera"]):
            assert "time" not in point, f"{name} camera[{i}] 仍带歧义 time 字段"
            assert isinstance(point["performanceSec"], float), f"{name} camera[{i}]"
        audio_values = [event["audioSec"] for event in doc["events"]]
        camera_audio = [point["audioSec"] for point in doc["camera"]]
        assert all(v is None for v in audio_values) == all(v is None for v in camera_audio)
    map_c = STATE["voice_out"]["maps"]["mapC"]
    scale, offset = map_c["segments"][0]["a"], map_c["segments"][0]["b"]
    for event in STATE["voice_out"]["events"]:
        assert close(event["audioSec"], scale * event["performanceSec"] + offset, 1e-3)
    for point in STATE["voice_out"]["camera"]:
        assert close(point["audioSec"], scale * point["performanceSec"] + offset, 1e-3)


@case("B16", "渲染门禁不把 performanceSec 当 audioSec（无恒等回落）")
def b16() -> None:
    doc = json.loads(json.dumps(STATE["legacy_out"]))
    # 伪造：有人把 performanceSec 复制进 audioSec，但 mapC 仍不可用
    for event in doc["events"]:
        event["audioSec"] = event["performanceSec"]
    for point in doc["camera"]:
        point["audioSec"] = point["performanceSec"]
    path = write_fixture("swapped-audio", doc)
    code, payload = run_script(GATE, [str(path)])
    assert code == 2 and payload.get("code") == "REQUIRE_CALIBRATION", payload

    # 伪造：mapC 存在但 audioSec 仍是未映射的 performanceSec（比例不是 1）
    doc = json.loads(json.dumps(STATE["legacy_out"]))
    doc["maps"]["mapC"] = {
        "type": "affine",
        "segments": [{"p0": 0.4818, "a": 0.998333, "b": 0.005}],
        "comparability": "verified",  # 即使谎称已验证，域不一致也必须被抓住
    }
    for event in doc["events"]:
        event["audioSec"] = event["performanceSec"]
    path = write_fixture("identity-fallback", doc)
    code, payload = run_script(GATE, [str(path)])
    assert code == 2 and payload.get("code") == "AUDIO_SEC_INCONSISTENT", payload


@case("B17", "迁移不重算 camera 的 x/y（也不重算事件几何）")
def b17() -> None:
    for name, src_doc, out_doc in (
        ("legacy", STATE["legacy_doc"], STATE["legacy_out"]),
        ("voice", STATE["voice_doc"], STATE["voice_out"]),
    ):
        for i, (a, b) in enumerate(zip(src_doc["camera"], out_doc["camera"])):
            assert b["x"] == a["x"], f"{name} camera[{i}].x 被重算"
            assert b["y"] == a["y"], f"{name} camera[{i}].y 被重算"
    # 候选数据的 performanceSec 已被逆映射改变，几何却必须不变
    changed = sum(
        1
        for a, b in zip(events_of(STATE["voice_doc"]), STATE["voice_out"]["events"])
        if a["time"] != b["performanceSec"]
    )
    assert changed > 0, "候选数据性能时间未发生域变化，本用例失去区分力"


# ---------------------------------------------------------------- guards


def guard_checks() -> list[tuple[str, str, bool, str]]:
    results = []
    results.append(
        (
            "G1",
            "输入文件未被修改（SHA-256 前后一致）",
            sha256(LEGACY) == STATE["sha_legacy"] and sha256(VOICE) == STATE["sha_voice"],
            f"{sha256(LEGACY)[:12]} / {sha256(VOICE)[:12]}",
        )
    )
    official = json.loads(LEGACY.read_text(encoding="utf-8"))
    results.append(
        (
            "G2",
            "正式数据未被覆盖（旧数据仍 1314 条 / 旧 timeBase）",
            len(official["activations"]) == 1314 and official.get("timeBase") == "absolute",
            f"{len(official['activations'])} 条 / {official.get('timeBase')}",
        )
    )
    results.append(
        (
            "G3",
            "输出未写入 src/",
            STATE["legacy_out_path"].parent != SRC and STATE["voice_out_path"].parent != SRC,
            str(STATE["legacy_out_path"].parent),
        )
    )
    report = json.loads(
        STATE["legacy_out_path"].with_suffix(".json.report.json").read_text(encoding="utf-8")
    )
    status = report["fieldStatus"]
    results.append(
        (
            "G4",
            "四态统计严格为 preserved/transformed/unavailable/rejected",
            set(status) == {"preserved", "transformed", "unavailable", "rejected"},
            ",".join(f"{k}={len(v)}" for k, v in status.items()),
        )
    )
    results.append(
        (
            "G6",
            "被移除旧字段单列 disposition（不混入四态）",
            "dropped" in report.get("disposition", {}),
            ",".join(report.get("disposition", {}).keys()),
        )
    )
    results.append(
        (
            "G5",
            "迁移器未标定 / 未重算几何（报告 scope 声明）",
            report["scope"]
            == {"overwritesSource": False, "recomputesGeometry": False, "performsCalibration": False},
            json.dumps(report["scope"], ensure_ascii=False),
        )
    )
    return results


def main() -> int:
    setup()
    rows: list[tuple[str, str, bool, str]] = []
    for cid, desc, fn in CASES:
        try:
            fn()
            rows.append((cid, desc, True, "ok"))
        except AssertionError as exc:
            rows.append((cid, desc, False, str(exc)))
        except Exception as exc:  # noqa: BLE001 - 验收要报告任何异常
            rows.append((cid, desc, False, f"{type(exc).__name__}: {exc}"))

    for cid, desc, ok, detail in rows:
        print(f"{cid:<4} {'PASS' if ok else 'FAIL'}  {desc}" + ("" if ok else f"\n       -> {detail}"))
    print("-" * 72)
    for cid, desc, ok, detail in guard_checks():
        print(f"{cid:<4} {'PASS' if ok else 'FAIL'}  {desc}  [{detail}]")
        if not ok:
            rows.append((cid, desc, False, detail))

    failed = [row for row in rows if not row[2]]
    print("-" * 72)
    print(f"B1-B17: {17 - len([r for r in failed if r[0].startswith('B')])}/17 PASS; 失败 {len([r for r in failed if r[0].startswith('B')])}")
    print(f"临时输出: {STATE['tmp']}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
