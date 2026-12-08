"""从 DancingNotes 的对齐结果生成谱带扩展所需的数据文件（window.SCORE）。

数据契约（见本目录 README 第 2 节）：
    window.SCORE = { svg, timemap:[{on:[],off:[],qstamp,tstamp}], clipEnd, renderEnd, source }

时间口径：tstamp 用**音频域 audioSec**（秒 × 1000），来自 prepare_render_data.py 生成的
render-data.json；与三维事件、camera 同一 mapC 结果。母版帧 0 = audioSec −5/60 s。

本版本（第一阶段）只做三件事，不改输出结构：
  1) 接受 --render-data / --svg / --out（默认值保持原有行为）；
  2) 把两个输入文件的 SHA-256 写进 window.SCORE.source；
  3) 对时间域与 mapC 做硬校验，失败写 stderr 并以退出码 1 结束，避免静默错位。
"""
import argparse
import hashlib
import json
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent          # extensions/score-ribbon
PIPE = ROOT.parents[1] / "pipeline" / "DancingNotes"    # pipeline/DancingNotes

DEFAULT_SVG = PIPE / "output" / "engraved_line" / "page-1.svg"
DEFAULT_DATA = PIPE / "src" / "render-data.json"
DEFAULT_OUT = ROOT / "build" / "data.js"

TOL = 1e-9          # 数值容差，只用于浮点比较
RANGE_SLACK = 0.05  # 末音收尾允许超出音频时长的余量（秒）


def fail(code, message):
    print(f"{code}: {message}", file=sys.stderr)
    raise SystemExit(1)


def is_finite_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_mapc(doc, sync_mode):
    """export 模式要求完整 mapC 为 identity（a=1，全局同一偏移 b，边界连续）。"""
    if sync_mode != "export":
        return
    mapc = doc.get("mapC")
    if mapc is None:
        fail("MAPC_NOT_IDENTITY", "export 模式缺少 mapC")
    if not isinstance(mapc, dict) or mapc.get("type") != "affine":
        fail("MAPC_NOT_IDENTITY", f"mapC 结构无法验证: {mapc!r}"[:200])
    segments = mapc.get("segments")
    if not isinstance(segments, list) or not segments:
        fail("MAPC_NOT_IDENTITY", "mapC.segments 为空")
    previous_p0 = None
    base_b = None
    for index, seg in enumerate(segments):
        if not isinstance(seg, dict):
            fail("MAPC_NOT_IDENTITY", f"segment[{index}] 不是对象")
        p0, a, b = seg.get("p0"), seg.get("a"), seg.get("b")
        for name, value in (("p0", p0), ("a", a), ("b", b)):
            if not is_finite_number(value):
                fail("MAPC_NOT_IDENTITY", f"segment[{index}].{name} 不是有限数值: {value!r}")
        if index == 0:
            if abs(p0) > TOL:
                fail("MAPC_NOT_IDENTITY", f"首段 p0 必须为 0，实际 {p0}")
        else:
            if p0 <= previous_p0:
                fail("MAPC_NOT_IDENTITY", f"segment[{index}].p0 未严格递增: {p0} <= {previous_p0}")
        previous_p0 = p0
        if abs(a - 1.0) > TOL:
            fail("MAPC_NOT_IDENTITY", f"segment[{index}].a={a}，export 模式要求 a=1")
        if base_b is None:
            base_b = b
        elif abs(b - base_b) > TOL:
            fail("MAPC_NOT_IDENTITY", f"segment[{index}].b={b} 与前段偏移 {base_b} 不连续")


def main():
    parser = argparse.ArgumentParser(description="生成谱带 window.SCORE 数据")
    parser.add_argument("--render-data", type=pathlib.Path, default=DEFAULT_DATA)
    parser.add_argument("--svg", type=pathlib.Path, default=DEFAULT_SVG)
    parser.add_argument("--out", type=pathlib.Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    data_path = args.render_data.resolve()
    svg_path = args.svg.resolve()
    out_path = args.out.resolve()

    if not data_path.is_file():
        fail("TIME_RANGE_INVALID", f"render-data 不存在: {data_path}")
    if not svg_path.is_file():
        fail("TIME_RANGE_INVALID", f"svg 不存在: {svg_path}")

    try:
        doc = json.loads(data_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        fail("TIME_RANGE_INVALID", f"render-data 无法解析: {exc}")

    events = doc.get("events")
    if not isinstance(events, list) or not events:
        fail("TIME_RANGE_INVALID", "events 为空或不是数组")

    audio = doc.get("audio")
    if not isinstance(audio, dict) or not is_finite_number(audio.get("durationSec")) or audio["durationSec"] <= 0:
        fail("TIME_RANGE_INVALID", "audio.durationSec 缺失、非有限或非正")

    audio_duration = float(audio["durationSec"])

    for index, event in enumerate(events):
        if not isinstance(event, dict):
            fail("TIME_RANGE_INVALID", f"event[{index}] 不是对象")
        if "audioSec" not in event:
            fail("TIME_DOMAIN=performance",
                 f"event[{index}] (scoreId={event.get('scoreId')!r}) 缺少 audioSec：疑似 MIDI 性能时间")
        start = event["audioSec"]
        if not is_finite_number(start):
            fail("TIME_RANGE_INVALID", f"event[{index}].audioSec 非有限数值: {start!r}")
        if "durationAudioSec" not in event:
            fail("TIME_RANGE_INVALID", f"event[{index}].durationAudioSec 缺失")
        duration = event["durationAudioSec"]
        if not is_finite_number(duration) or duration <= 0:
            fail("TIME_RANGE_INVALID", f"event[{index}].durationAudioSec 非有限或非正: {duration!r}")
        if start < -TOL:
            fail("TIME_RANGE_INVALID", f"event[{index}].audioSec 为负: {start}")
        if start + duration > audio_duration + RANGE_SLACK:
            fail("TIME_RANGE_INVALID",
                 f"event[{index}] 收尾 {start + duration:.6f}s 超出音频时长 {audio_duration:.6f}s")

    sync_mode = None
    mapc = doc.get("mapC")
    if isinstance(mapc, dict):
        sync_mode = mapc.get("syncMode")
    validate_mapc(doc, sync_mode)

    def key(milliseconds):
        return round(milliseconds, 1)

    on, off = {}, {}
    for event in events:
        on.setdefault(key(event["audioSec"] * 1000), []).append(event["scoreId"])
        end = event["audioSec"] + event["durationAudioSec"]
        off.setdefault(key(end * 1000), []).append(event["scoreId"])

    stamps = sorted(set(on) | set(off))
    if not stamps:
        fail("TIME_RANGE_INVALID", "timemap 为空")
    timemap = [{"on": on.get(ts, []), "off": off.get(ts, []), "qstamp": i, "tstamp": ts}
               for i, ts in enumerate(stamps)]

    clip_end = round(max(event["audioSec"] + event["durationAudioSec"] for event in events), 3)
    render_end = round(audio_duration, 3)
    if render_end < clip_end:
        render_end = clip_end

    svg = svg_path.read_text(encoding="utf-8")
    data = {
        "svg": svg,
        "timemap": timemap,
        "clipEnd": clip_end,
        "renderEnd": render_end,
        "source": {
            "renderDataPath": str(data_path),
            "renderDataSha256": sha256_file(data_path),
            "svgSha256": sha256_file(svg_path),
        },
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("window.SCORE = " + json.dumps(data, ensure_ascii=False) + ";\n",
                        encoding="utf-8")

    summary = {
        "status": "ok",
        "renderDataSha256": data["source"]["renderDataSha256"],
        "svgSha256": data["source"]["svgSha256"],
        "eventCount": len(events),
        "timemapCount": len(timemap),
        "firstTstampMs": stamps[0],
        "lastTstampMs": stamps[-1],
        "clipEnd": clip_end,
        "renderEnd": render_end,
        "out": str(out_path),
    }
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
