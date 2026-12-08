#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""B 组：旧 score-data 迁移器（P2 v1.3 契约）。

只读旧 JSON，输出「规范事件 + 明确域标签」的数据；不覆盖源、不重算几何、
不做音频标定。

判定规则（已拍板）
------------------
1. 旧 `score-data.json`（`timeBase="absolute"`，无 `timeMap`）：
   `activations[].time` 属于 **performanceSec**，逐值保留；
   无标定证据 -> `mapC.type="unavailable" / reason="NO_CALIBRATION"`，
   `audioSec` 全为 `null`。渲染入口必须拒绝 `REQUIRE_CALIBRATION`。
2. `score-data.voicealign.json`（`timeMap.applied=true`）：
   存储的 `time`/`duration` 已经是映射**输出**（脚本里 `time'=a*t+b`、
   `duration'=a*d`）。因此：
     - `performanceSec = (time - b) / a`（逆映射恢复演奏域，含 4 位小数舍入残差）
     - `audioSec      = time`（保留旧产物声称的音频域值）
     - `durationPerfSec = duration / a`，`durationAudioSec = duration`
   `mapC` 记为单段仿射，`comparability="legacy-unverified"`。
3. `camera[].time` 在**两份**文件里都没有被映射过（旧栅格 0..120 / 0.5）。
   迁移只改标签：`performanceSec = time`；有 mapC 时 `audioSec = a*t+b`，
   无 mapC 时 `audioSec = null`。`x/y` 原样保留、不重算（B17）。

音频
----
默认沿用旧 `audioPath` 并记录存在性；不存在只记警告，不阻断（允许未标定落盘）。
显式 `--audio` 提供的路径不存在、或与 `--audio-sha256` 不符 -> 拒绝
`AUDIO_UNRESOLVED`。不做任何静默搜索/替换。

用法
----
  python migrate_legacy.py <legacy.json> --out <out.json> \
      [--audio 录音路径] [--audio-sha256 HEX]

退出码：0 成功；2 拒绝（stdout 输出 {"ok":false,"code":...}）。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

TOOL = "migrate_legacy.py"
TOOL_VERSION = "1.0.0"

# 事件时间 + 时值超出 scoreDuration 的容差（秒）。超过即判定数据不一致。
TAIL_TOLERANCE_SEC = 0.5


class MigrationError(Exception):
    """带拒绝码的迁移失败。"""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


def is_finite(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> dict:
    try:
        with path.open("r", encoding="utf-8") as handle:
            doc = json.load(handle)
    except FileNotFoundError as exc:
        raise MigrationError("LEGACY_DATA_INCONSISTENT", f"input not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise MigrationError("LEGACY_DATA_INCONSISTENT", f"invalid json: {exc}") from exc
    if not isinstance(doc, dict):
        raise MigrationError("LEGACY_DATA_INCONSISTENT", "top-level json is not an object")
    return doc


def read_time_map(doc: dict) -> dict | None:
    """读取并校验旧 timeMap；非法即拒绝 LEGACY_MAP_INVALID。"""
    raw = doc.get("timeMap")
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise MigrationError("LEGACY_MAP_INVALID", "timeMap is not an object")
    scale = raw.get("scale")
    offset = raw.get("offset")
    if not is_finite(scale) or not is_finite(offset):
        raise MigrationError("LEGACY_MAP_INVALID", "timeMap.scale/offset must be finite")
    if float(scale) <= 0.0:
        raise MigrationError("LEGACY_MAP_INVALID", "timeMap.scale must be > 0")
    if raw.get("applied") is not True:
        raise MigrationError(
            "LEGACY_MAP_INVALID",
            "timeMap.applied is not true; refusing to guess whether it was applied",
        )
    return {"scale": float(scale), "offset": float(offset)}


def pick_events(doc: dict) -> list[dict]:
    """activations 是渲染实际消费方；events 只是旧兼容副本。"""
    activations = doc.get("activations")
    events = doc.get("events")
    if isinstance(activations, list) and activations:
        return activations
    if isinstance(events, list) and events:
        return events
    raise MigrationError("LEGACY_DATA_INCONSISTENT", "no non-empty activations/events array")


def validate_events(events: list[dict], score_duration: float) -> None:
    """B13：单调、非负时值、末端不越界过多。"""
    previous = -math.inf
    for index, event in enumerate(events):
        for key in ("time", "duration", "x", "y"):
            if key not in event or not is_finite(event[key]):
                raise MigrationError(
                    "LEGACY_DATA_INCONSISTENT", f"event[{index}].{key} missing or non-finite"
                )
        time = float(event["time"])
        duration = float(event["duration"])
        if time < 0.0:
            raise MigrationError("LEGACY_DATA_INCONSISTENT", f"event[{index}].time < 0")
        if time < previous:
            raise MigrationError(
                "LEGACY_DATA_INCONSISTENT", f"event[{index}].time not monotonic"
            )
        if duration < 0.0:
            raise MigrationError("LEGACY_DATA_INCONSISTENT", f"event[{index}].duration < 0")
        previous = time
        if time + duration > score_duration + TAIL_TOLERANCE_SEC:
            raise MigrationError(
                "LEGACY_DATA_INCONSISTENT",
                f"event[{index}] ends at {time + duration:.6f}s, "
                f"beyond scoreDuration {score_duration}",
            )


def validate_camera(camera: list[dict], events: list[dict]) -> None:
    """B14：非空、数值有限、时间单调、且与事件时间轴有重叠。"""
    if not isinstance(camera, list) or not camera:
        raise MigrationError("CAMERA_UNUSABLE", "camera array is empty")
    previous = -math.inf
    for index, point in enumerate(camera):
        for key in ("time", "x", "y"):
            if key not in point or not is_finite(point[key]):
                raise MigrationError(
                    "CAMERA_UNUSABLE", f"camera[{index}].{key} missing or non-finite"
                )
        time = float(point["time"])
        if time < previous:
            raise MigrationError("CAMERA_UNUSABLE", f"camera[{index}].time not monotonic")
        previous = time
    camera_first = float(camera[0]["time"])
    camera_last = float(camera[-1]["time"])
    event_first = float(events[0]["time"])
    event_last = float(events[-1]["time"])
    if camera_last < event_first or camera_first > event_last:
        raise MigrationError(
            "CAMERA_UNUSABLE",
            "camera time span does not overlap the event time span",
        )


def resolve_audio(doc: dict, input_path: Path, explicit: str | None, expected_sha: str | None) -> dict:
    """按已拍板决策解析音频；不搜索、不猜测、不替换。"""
    legacy_path = doc.get("audioPath")
    if explicit:
        path = Path(explicit)
        if not path.is_file():
            raise MigrationError("AUDIO_UNRESOLVED", f"explicit audio not found: {path}")
        sha = sha256_file(path)
        if expected_sha and sha.lower() != expected_sha.lower():
            raise MigrationError(
                "AUDIO_UNRESOLVED",
                f"explicit audio sha256 mismatch: {sha} != {expected_sha}",
            )
        return {
            "path": str(path),
            "source": "explicit",
            "exists": True,
            "sha256": sha,
            "identityVerified": bool(expected_sha),
        }

    if not isinstance(legacy_path, str) or not legacy_path:
        return {
            "path": None,
            "source": "legacy",
            "exists": False,
            "sha256": None,
            "identityVerified": False,
            "reason": "LEGACY_AUDIO_PATH_MISSING",
        }

    path = Path(legacy_path)
    if not path.is_absolute():
        path = input_path.parent / path
    exists = path.is_file()
    if expected_sha:
        if not exists:
            raise MigrationError("AUDIO_UNRESOLVED", f"legacy audio not found: {path}")
        sha = sha256_file(path)
        if sha.lower() != expected_sha.lower():
            raise MigrationError(
                "AUDIO_UNRESOLVED", f"legacy audio sha256 mismatch: {sha} != {expected_sha}"
            )
        return {
            "path": str(path),
            "source": "legacy",
            "exists": True,
            "sha256": sha,
            "identityVerified": True,
        }
    return {
        "path": str(path),
        "source": "legacy",
        "exists": exists,
        "sha256": sha256_file(path) if exists else None,
        "identityVerified": False,
    }


def build_maps(time_map: dict | None, first_perf: float) -> dict:
    if time_map is None:
        return {
            "mapB": {"type": "absent", "reason": "NO_SCORE_INPUT"},
            "mapT": {"type": "absent", "reason": "NO_MIDI_BEAT_SOURCE"},
            "mapC": {"type": "unavailable", "reason": "NO_CALIBRATION"},
            "mapN": {"type": "absent", "reason": "NO_SCORE_INPUT"},
        }
    return {
        "mapB": {"type": "absent", "reason": "NO_SCORE_INPUT"},
        "mapT": {"type": "absent", "reason": "NO_MIDI_BEAT_SOURCE"},
        "mapC": {
            "type": "affine",
            "segments": [
                {
                    "p0": first_perf,
                    "a": time_map["scale"],
                    "b": time_map["offset"],
                }
            ],
            "source": "legacy.timeMap",
            "comparability": "legacy-unverified",
            "evidence": (
                "two hand-fed constants, no calibration record; "
                "must not be treated as verified mapC"
            ),
        },
        "mapN": {"type": "absent", "reason": "NO_SCORE_INPUT"},
    }


def migrate(doc: dict, input_path: Path, args: argparse.Namespace) -> tuple[dict, dict]:
    score_duration = doc.get("musicDuration")
    if not is_finite(score_duration):
        raise MigrationError("LEGACY_DATA_INCONSISTENT", "musicDuration missing or non-finite")
    score_duration = float(score_duration)

    time_map = read_time_map(doc)
    source_events = pick_events(doc)
    validate_events(source_events, score_duration)

    camera = doc.get("camera")
    validate_camera(camera, source_events)

    audio = resolve_audio(doc, input_path, args.audio, args.audio_sha256)

    # 事件与 camera 的 performanceSec 起点；仿射段用事件首时刻作 p0。
    first_perf = (
        float(source_events[0]["time"])
        if time_map is None
        else (float(source_events[0]["time"]) - time_map["offset"]) / time_map["scale"]
    )
    maps = build_maps(time_map, first_perf)

    def to_audio(perf: float) -> float | None:
        if time_map is None:
            return None
        return time_map["scale"] * perf + time_map["offset"]

    events_out = []
    for event in source_events:
        stored_time = float(event["time"])
        stored_duration = float(event["duration"])
        if time_map is None:
            perf = stored_time
            perf_duration = stored_duration
            audio_sec = None
            audio_duration = None
        else:
            perf = (stored_time - time_map["offset"]) / time_map["scale"]
            perf_duration = stored_duration / time_map["scale"]
            # 保留旧产物存储值，避免逆映射再正映射引入舍入漂移。
            audio_sec = stored_time
            audio_duration = stored_duration
        events_out.append(
            {
                "eventId": event.get("eventId"),
                "source": {
                    "file": str(input_path),
                    "format": "legacy-score-data-v0",
                    "staff": event.get("staff"),
                    "voice": event.get("voice"),
                    "system": event.get("system"),
                },
                "scoreId": event.get("scoreId"),
                "midiEventId": event.get("midiEventId"),
                "matchMethod": event.get("matchMethod"),
                "scoreBeat": None,
                "midiBeat": None,
                "performanceSec": perf,
                "notationSec": None,
                "audioSec": audio_sec,
                "durationPerfSec": perf_duration,
                "durationAudioSec": audio_duration,
                "alignmentResidualSec": None,
                "notationDeviationSec": None,
                "mapConfidence": None,
                "pitch": event.get("pitch"),
                "velocity": event.get("velocity"),
                "kind": event.get("kind"),
                "geometry": {"x": float(event["x"]), "y": float(event["y"])},
            }
        )

    camera_out = []
    for point in camera:
        perf = float(point["time"])
        camera_out.append(
            {
                "performanceSec": perf,
                "audioSec": to_audio(perf),
                "x": float(point["x"]),
                "y": float(point["y"]),
            }
        )

    legacy_events = doc.get("events")
    activations = doc.get("activations")
    compat = {
        "events": len(legacy_events) if isinstance(legacy_events, list) else 0,
        "activations": len(activations) if isinstance(activations, list) else 0,
        "kind": "events==activations" if legacy_events is activations else "distinct-arrays",
    }
    if isinstance(legacy_events, list) and isinstance(activations, list):
        compat["identical"] = legacy_events == activations
        if not compat["identical"]:
            compat["consumer"] = "activations"

    warnings: list[str] = []
    if not audio.get("exists"):
        warnings.append("LEGACY_AUDIO_PATH_MISSING: 旧 audioPath 不存在，需标定时显式提供录音")
    if time_map is not None:
        warnings.append(
            "LEGACY_UNVERIFIED_MAP: audioSec 由手填 timeMap 得出，未经音频标定验证"
        )
        warnings.append(
            "ROUNDING_RESIDUAL: 旧 time/duration 存为 4 位小数，逆映射恢复存在舍入残差"
        )
    else:
        warnings.append("NO_CALIBRATION: 旧数据无 mapC，audioSec 全为 null，渲染必须拒绝")

    payload = {
        "schemaVersion": "p2-v1.3",
        "kind": "migrated-legacy",
        "score": {
            "title": doc.get("title"),
            "subtitle": doc.get("subtitle"),
            "composer": doc.get("composer"),
            "svgPath": doc.get("svgPath"),
            "width": doc.get("width"),
            "height": doc.get("height"),
            "paperTail": doc.get("paperTail", 0),
        },
        "scoreDuration": score_duration,
        "durationPolicy": "renamed from musicDuration; does not determine frame count",
        "audio": audio,
        "events": events_out,
        "camera": camera_out,
        "maps": maps,
        "legacy": {
            "sourceFile": str(input_path),
            "sourceSha256": sha256_file(input_path),
            "timeBase": doc.get("timeBase"),
            "audioLeadIn": doc.get("audioLeadIn"),
            "timeMap": doc.get("timeMap"),
            "eventCount": len(source_events),
            "trigger": compat,
        },
        "migration": {
            "tool": TOOL,
            "toolVersion": TOOL_VERSION,
            "migratedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        },
    }

    report = build_report(payload, input_path, time_map, warnings)
    return payload, report


def build_report(payload: dict, input_path: Path, time_map: dict | None, warnings: list[str]) -> dict:
    has_map = time_map is not None
    field_status = {
        "preserved": [
            "title/subtitle/composer/svgPath/width/height/paperTail",
            "activations[].eventId/scoreId/pitch/velocity/kind/staff/voice/system",
            "activations[].x/y -> events[].geometry.x/y (未重算)",
            "camera[].time -> camera[].performanceSec (未映射过的旧栅格)",
            "camera[].x/y (未重算)",
            "musicDuration 数值 -> scoreDuration",
        ],
        "transformed": [
            {
                "legacy": "activations[].time",
                "new": "events[].performanceSec",
                "note": "演奏域；旧 absolute 文件逐值相等" if not has_map
                else "由 timeMap 逆映射恢复演奏域（含 4 位小数舍入残差）",
            },
            {
                "legacy": "activations[].duration",
                "new": "events[].durationPerfSec",
                "note": "旧 absolute 文件逐值相等" if not has_map
                else "除以 timeMap.scale 恢复演奏域时值",
            },
            {
                "legacy": "timeMap",
                "new": "maps.mapC",
                "note": "单段仿射；comparability=legacy-unverified" if has_map
                else "不存在 -> mapC.type=unavailable",
            },
        ],
        "unavailable": [
            "events[].scoreBeat/midiBeat/notationSec/notationDeviationSec（无谱面输入）",
            "events[].audioSec/durationAudioSec（无 mapC）" if not has_map
            else "events[].mapConfidence（无标定记录）",
            "events[].alignmentResidualSec（无对齐观测）",
        ],
        "rejected": [],
    }
    # 四态统计只放 preserved/transformed/unavailable/rejected；
    # 被移除的旧字段属于「去向」，单列 disposition，避免污染状态口径。
    disposition = {
        "dropped": [
            "events（与 activations 内容相同的第二份事件数组，只保留一份）",
            "timeBase（原值记入 legacy.timeBase）",
            "audioLeadIn（等值于首个 performanceSec，无需单列）",
        ],
        "note": "dropped 是字段去向，不计入四态状态统计",
    }
    return {
        "tool": TOOL,
        "toolVersion": TOOL_VERSION,
        "source": {
            "file": str(input_path),
            "sha256": payload["legacy"]["sourceSha256"],
            "eventCount": payload["legacy"]["eventCount"],
            "cameraCount": len(payload["camera"]),
            "timeBase": payload["legacy"]["timeBase"],
        },
        "output": {
            "eventCount": len(payload["events"]),
            "cameraCount": len(payload["camera"]),
            "mapC": payload["maps"]["mapC"]["type"],
            "audioSecNull": sum(1 for e in payload["events"] if e["audioSec"] is None),
        },
        "audio": payload["audio"],
        "fieldStatus": field_status,
        "disposition": disposition,
        "warnings": warnings,
        "scope": {
            "overwritesSource": False,
            "recomputesGeometry": False,
            "performsCalibration": False,
        },
    }


def build_compat_view(payload: dict) -> dict:
    """旧消费者兼容视图（独立产物，不放进规范数据，避免 B9 的第二份事件数组）。

    旧消费者读 `activations[].time` / `camera[].time`。本视图把规范字段还原成
    旧字段名，值取**演奏域**（旧 `absolute` 文件因此可逐值回溯）。
    """
    activations = []
    for event in payload["events"]:
        activations.append(
            {
                "time": event["performanceSec"],
                "x": event["geometry"]["x"],
                "y": event["geometry"]["y"],
                "staff": event["source"]["staff"],
                "voice": event["source"]["voice"],
                "pitch": event["pitch"],
                "velocity": event["velocity"],
                "duration": event["durationPerfSec"],
                "scoreId": event["scoreId"],
                "kind": event["kind"],
                "system": event["source"]["system"],
                "eventId": event["eventId"],
                "midiEventId": event.get("midiEventId"),
                "matchMethod": event.get("matchMethod"),
            }
        )
    return {
        "title": payload["score"]["title"],
        "subtitle": payload["score"]["subtitle"],
        "composer": payload["score"]["composer"],
        "svgPath": payload["score"]["svgPath"],
        "width": payload["score"]["width"],
        "height": payload["score"]["height"],
        "musicDuration": payload["scoreDuration"],
        "timeBase": "compat-view: performanceSec",
        "activations": activations,
        "events": [dict(item) for item in activations],
        "camera": [
            {"time": point["performanceSec"], "x": point["x"], "y": point["y"]}
            for point in payload["camera"]
        ],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="旧 score-data 迁移器（P2 v1.3）")
    parser.add_argument("input", help="旧 JSON 路径（只读，不会被写回）")
    parser.add_argument("--out", required=True, help="规范化输出路径")
    parser.add_argument("--audio", default=None, help="显式录音路径（可选，必须存在）")
    parser.add_argument("--audio-sha256", default=None, help="期望录音 SHA-256（可选）")
    parser.add_argument("--report", default=None, help="迁移报告输出路径（默认 <out>.report.json）")
    parser.add_argument("--compat-out", default=None, help="旧消费者兼容视图输出路径（可选）")
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    input_path = Path(args.input)

    try:
        doc = load_json(input_path)
        payload, report = migrate(doc, input_path, args)
    except MigrationError as exc:
        print(
            json.dumps(
                {"ok": False, "code": exc.code, "detail": exc.detail},
                ensure_ascii=False,
            )
        )
        return 2

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")

    # 若旧格式旁有显式配对资产，迁移时复制到新事件文件旁；不覆盖已有文件。
    source_pair = input_path.with_suffix(".correspondence.json")
    output_pair = out_path.with_suffix(".correspondence.json")
    if source_pair.is_file() and not output_pair.exists():
        output_pair.parent.mkdir(parents=True, exist_ok=True)
        correspondence = json.loads(source_pair.read_text(encoding="utf-8"))
        correspondence["eventsSha256"] = sha256_file(out_path)
        output_pair.write_text(json.dumps(correspondence, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8")

    # 迁移报告：默认与输出同目录、同基名。
    report_path = args.report or str(out_path.with_suffix(out_path.suffix + ".report.json"))
    with Path(report_path).open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")

    if args.compat_out:
        compat_path = Path(args.compat_out)
        compat_path.parent.mkdir(parents=True, exist_ok=True)
        with compat_path.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(build_compat_view(payload), handle, ensure_ascii=False, indent=2)
            handle.write("\n")

    print(
        json.dumps(
            {
                "ok": True,
                "out": str(out_path),
                "report": report_path,
                "eventCount": len(payload["events"]),
                "cameraCount": len(payload["camera"]),
                "mapC": payload["maps"]["mapC"]["type"],
                "audioSecNull": sum(1 for e in payload["events"] if e["audioSec"] is None),
                "warnings": report["warnings"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
