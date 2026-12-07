#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""渲染前置校验门禁（B11 / B16）。

规范数据（含 `schemaVersion`）进入渲染前必须通过本门禁：

- `maps.mapC.type == "unavailable"` -> 拒绝 `REQUIRE_CALIBRATION`；
- 所有 `events[].audioSec`、`camera[].audioSec` 必须非 null 且有限；
- `audioSec` 必须等于 `mapC(performanceSec)`（容差 1e-3 s），
  以此证明没有把 `performanceSec` 直接当 `audioSec` 用；
- **绝不回退恒等映射**（`a=1, b=0`）。

正式 / 诊断两种模式（默认 formal）
---------------------------------
- `formal`：只放行 `mapC.comparability == "verified"` 的标定结果。
  `legacy-unverified`（旧 `timeMap` 手填参数）、缺失 comparability，
  一律拒绝 `UNVERIFIED_CALIBRATION`。**有非空 audioSec 不等于已可信标定。**
- `diagnostic`：允许查看 `legacy-unverified` 数据，返回
  `"diagnostic-unverified"`，输出必须标明不是正式成片；不可混入正式渲染。

旧 schema（无 `schemaVersion`）不走本门禁：旧消费者继续读旧文件。

用法：
  python render_gate.py <migrated.json> [--mode formal|diagnostic]
退出码：0 放行；2 拒绝（stdout 输出拒绝码）。
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

AUDIO_TOLERANCE_SEC = 1e-3
MODES = ("formal", "diagnostic")


class RenderRejected(Exception):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


def _finite(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _map_c(map_c: dict, perf: float) -> float:
    kind = map_c.get("type")
    if kind == "affine":
        segments = map_c.get("segments") or []
        if not segments:
            raise RenderRejected("INVALID_MAPC", "affine mapC has no segments")
        a = segments[0].get("a", 0)
        b = segments[0].get("b", 0)
        if not _finite(a) or not _finite(b) or float(a) <= 0:
            raise RenderRejected("INVALID_MAPC", "affine mapC has invalid a/b")
        return float(a) * perf + float(b)
    raise RenderRejected("INVALID_MAPC", f"unsupported mapC.type: {kind}")


def _check_series(series: object, label: str, map_c: dict) -> None:
    if series is None:
        return
    if not isinstance(series, list):
        raise RenderRejected("INVALID_DATA_SCHEMA", f"{label} is not an array")
    for index, item in enumerate(series):
        if not isinstance(item, dict):
            raise RenderRejected("INVALID_DATA_SCHEMA", f"{label}[{index}] is not an object")
        perf = item.get("performanceSec")
        audio = item.get("audioSec")
        if not _finite(perf):
            raise RenderRejected(
                "AUDIO_SEC_INCONSISTENT", f"{label}[{index}].performanceSec missing"
            )
        if audio is None:
            raise RenderRejected("REQUIRE_CALIBRATION", f"{label}[{index}].audioSec is null")
        if not _finite(audio):
            raise RenderRejected(
                "AUDIO_SEC_INCONSISTENT", f"{label}[{index}].audioSec is not finite"
            )
        expected = _map_c(map_c, float(perf))
        if abs(float(audio) - expected) > AUDIO_TOLERANCE_SEC:
            raise RenderRejected(
                "AUDIO_SEC_INCONSISTENT",
                f"{label}[{index}].audioSec {audio} != mapC(performanceSec) {expected}",
            )


def check_renderable(data: object, mode: str = "formal") -> str:
    """返回 "legacy" / "renderable" / "diagnostic-unverified"；否则抛异常。"""
    if mode not in MODES:
        raise ValueError(f"unknown mode: {mode}")
    if not isinstance(data, dict):
        raise RenderRejected("INVALID_DATA_SCHEMA", "top-level json is not an object")

    # 旧 schema：本门禁不接管，避免破坏仍在读旧文件的消费者。
    if "schemaVersion" not in data:
        return "legacy"

    maps = data.get("maps")
    if not isinstance(maps, dict):
        raise RenderRejected("INVALID_DATA_SCHEMA", "maps object missing")
    map_c = maps.get("mapC")
    if not isinstance(map_c, dict):
        raise RenderRejected("REQUIRE_CALIBRATION", "mapC missing")
    if map_c.get("type") == "unavailable":
        raise RenderRejected(
            "REQUIRE_CALIBRATION",
            f"mapC unavailable: {map_c.get('reason', 'NO_CALIBRATION')}",
        )

    comparability = map_c.get("comparability")
    verified = comparability == "verified"
    if not verified and mode == "formal":
        raise RenderRejected(
            "UNVERIFIED_CALIBRATION",
            f"formal render requires comparability=verified, got {comparability!r}",
        )

    events = data.get("events")
    if not isinstance(events, list) or not events:
        raise RenderRejected("INVALID_DATA_SCHEMA", "events array missing or empty")
    _check_series(events, "events", map_c)
    _check_series(data.get("camera"), "camera", map_c)

    return "renderable" if verified else "diagnostic-unverified"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="渲染前置校验门禁")
    parser.add_argument("input", help="规范数据路径")
    parser.add_argument("--mode", choices=MODES, default="formal", help="默认 formal")
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    try:
        with Path(args.input).open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        status = check_renderable(data, args.mode)
    except FileNotFoundError:
        print(json.dumps({"ok": False, "code": "INVALID_DATA_SCHEMA", "detail": "not found"}))
        return 2
    except RenderRejected as exc:
        print(
            json.dumps(
                {"ok": False, "code": exc.code, "detail": exc.detail, "mode": args.mode},
                ensure_ascii=False,
            )
        )
        return 2

    print(json.dumps({"ok": True, "status": status, "mode": args.mode}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
