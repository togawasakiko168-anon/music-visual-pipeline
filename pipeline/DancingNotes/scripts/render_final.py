#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""D 组：唯一正式渲染编排入口。

流程（任一步失败即停止，不产出成片）：
  1. prepare_render_data.py   身份 / 证据 / 时间映射门禁 → render-data.json
  2. verify_render_bundle.py  重算 SHA-256，确认 data 与 manifest 绑定
  3. remotion render          构建期 remotion.config.ts 再校验哈希
  4. mux.py                   唯一合成入口（音频只读、不裁剪）
  5. ffprobe                  最终 MP4 摘要

用法：
  python scripts/render_final.py --events <规范化事件.json> --mapc output/calibration/mapc.json \
      --audio "<录音>" --out output/final.mp4 [--frames <谱带帧目录>]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PIPE = HERE.parent
DATA = PIPE / "src" / "render-data.json"
MANIFEST = PIPE / "src" / "render-manifest.json"
REMOTION_CLI = PIPE / "node_modules" / "@remotion" / "cli" / "remotion-cli.js"
MIN_NODE_MAJOR = 18


def run(cmd: list[str], *, cwd: Path = PIPE) -> int:
    print("[render_final]", " ".join(str(part) for part in cmd))
    try:
        return subprocess.run(cmd, cwd=cwd).returncode
    except FileNotFoundError as exc:
        print(f"[render_final] 找不到可执行文件: {exc}", file=sys.stderr)
        return 127


def abspath(raw: str) -> Path:
    """用户给的相对路径按调用者的当前目录解析。

    所有子进程 cwd=PIPE；若把原样相对路径传下去，会被解析到
    pipeline/DancingNotes 下，与用户在命令行里的意思不一致。
    """
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    return path.resolve()


def node_major(exe: str) -> int | None:
    try:
        out = subprocess.run([exe, "-v"], capture_output=True, text=True, timeout=20)
    except OSError:
        return None
    if out.returncode != 0:
        return None
    match = re.match(r"v?(\d+)", out.stdout.strip())
    return int(match.group(1)) if match else None


def resolve_node(explicit: str | None) -> tuple[str | None, list[str]]:
    """选够新的 Node：显式参数 > PATH > DSH 捆绑运行时。"""
    candidates: list[str] = []
    if explicit:
        candidates.append(str(abspath(explicit)))
    found = shutil.which("node")
    if found:
        candidates.append(found)
    candidates += sorted(
        str(p) for p in Path.home().glob(".dsh/dsh-runtimes/*/dependencies/node/bin/node.exe")
    )
    tried: list[str] = []
    for exe in candidates:
        major = node_major(exe)
        tried.append(f"{exe} (v{major if major is not None else '?'})")
        if major is not None and major >= MIN_NODE_MAJOR:
            return exe, tried
    return None, tried


VIDEO_SUFFIXES = {".mp4", ".mov", ".mkv", ".m4v"}


def purge_stale(path: Path, protected: set[Path]) -> bool:
    """删除上一次运行留下的同名产物，返回是否真的删了。

    拒绝删除目录、非视频扩展名，以及与任何输入文件同路径的目标：
    正式入口无权借「清理旧成片」删掉用户的录音、事件或标定文件。
    """
    if not path.exists():
        return False
    resolved = path.resolve()
    if resolved in protected:
        raise ValueError(f"拒绝删除 {path}：与输入文件相同")
    if path.is_dir():
        raise ValueError(f"拒绝删除 {path}：是目录")
    if path.suffix.lower() not in VIDEO_SUFFIXES:
        raise ValueError(f"拒绝删除 {path}：扩展名 {path.suffix!r} 不是视频")
    path.unlink()
    print(f"[render_final] 已清除旧产物 {path}")
    return True


def probe(path: Path) -> dict:
    """读取最终成片摘要。任何一项不成立都返回 error，调用方必须据此失败。"""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries",
             "format=duration:stream=codec_type,width,height,r_frame_rate,sample_rate,channels",
             "-of", "json", str(path)],
            capture_output=True, text=True,
        )
    except FileNotFoundError:
        return {"error": "ffprobe 不存在（PATH 上找不到）"}
    if out.returncode != 0:
        return {"error": f"ffprobe 退出码 {out.returncode}: {out.stderr[-400:]}"}
    try:
        info = json.loads(out.stdout)
    except json.JSONDecodeError as exc:
        return {"error": f"ffprobe 输出不是合法 JSON: {exc}"}
    duration = info.get("format", {}).get("duration")
    try:
        duration_value = float(duration)
    except (TypeError, ValueError):
        return {"error": f"ffprobe 没有给出可解析的时长: {duration!r}"}
    if not math.isfinite(duration_value) or duration_value <= 0:
        return {"error": f"成片时长无效（NaN/Inf 或非正）: {duration_value}"}
    streams = info.get("streams") or []
    video = [s for s in streams if s.get("codec_type") == "video"]
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    if not video or not video[0].get("width") or not video[0].get("height"):
        return {"error": "成片缺少可用的视频流"}
    if not audio or not audio[0].get("sample_rate") or not audio[0].get("channels"):
        return {"error": "成片缺少可用的音频流"}
    return info


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="唯一正式渲染入口")
    parser.add_argument("--events", required=True)
    parser.add_argument("--correspondence", default=None,
                        help="独立谱面↔MIDI对应资产；缺省取 events 同目录的 <stem>.correspondence.json")
    parser.add_argument("--mapc", default=None,
                        help="标定产出的 mapC；--sync-mode perform 时必填，export 模式不需要")
    parser.add_argument("--sync-mode", choices=("export", "perform"), default=None,
                        help="export = MIDI 直接导出音频（1:1，零补偿）；"
                             "perform = 演奏转写 MIDI（与录音不同源，需要标定补偿）。"
                             "不给时会在交互终端里询问")
    parser.add_argument("--audio", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--master", default=str(PIPE / "output" / "_master_gated.mp4"))
    parser.add_argument("--frames", default=None)
    parser.add_argument("--crf", default="17")
    parser.add_argument("--preset", default="slow")
    parser.add_argument("--node", default=None, help="Node 可执行文件（默认自动探测 >=18）")
    parser.add_argument("--web-audio", default=None,
                        help="public/ 下的音频相对路径（透传给 prepare_render_data.py；"
                             "音频不在 public/ 内时必须给，否则 staticFile 会拒绝绝对路径）")
    args = parser.parse_args(argv)

    sync_mode = args.sync_mode
    if sync_mode is None:
        if not sys.stdin.isatty():
            print(json.dumps({"ok": False, "stage": "sync-mode",
                              "detail": "缺少 --sync-mode，且当前不是交互终端"},
                             ensure_ascii=False))
            return 2
        print("MIDI 与音频的关系？")
        print("  1) MIDI 直接导出音频（时间轴 1:1，零补偿）")
        print("  2) 演奏/转写 MIDI 与录音不同源（需要标定补偿）")
        choice = (input("请选择 [1/2，默认 1]：") or "1").strip()
        sync_mode = "perform" if choice == "2" else "export"

    events = abspath(args.events)
    correspondence = abspath(args.correspondence) if args.correspondence else events.with_suffix(".correspondence.json")
    if sync_mode == "perform" and not args.mapc:
        print(json.dumps({"ok": False, "stage": "sync-mode",
                          "detail": "perform 模式必须提供 --mapc"}, ensure_ascii=False))
        return 2
    if sync_mode == "export":
        print("[render_final] sync-mode=export：MIDI 与音频同源，时间轴按恒等处理（零补偿）")
        mapc = None
    else:
        mapc = abspath(args.mapc)
    audio = abspath(args.audio)
    out_path = abspath(args.out)
    master = abspath(args.master)
    frames = abspath(args.frames) if args.frames else None

    # 配对是正式输入事实：旧数据没有独立对应资产时，在任何输出清理/渲染前拒绝。
    code = run([sys.executable, "-X", "utf8", str(HERE / "verify_score_midi_correspondence.py"),
                "--events", str(events), "--correspondence", str(correspondence)])
    if code != 0:
        print(json.dumps({"ok": False, "stage": "correspondence", "code": code}, ensure_ascii=False))
        return 2

    # 0) 先清除上一次的成片与中间产物：失败的任何阶段都不留「看起来像成功」的旧文件
    if out_path == master:
        print(json.dumps({"ok": False, "stage": "purge",
                          "detail": f"--out 与 --master 指向同一个文件: {out_path}"},
                         ensure_ascii=False))
        return 2
    protected = {events.resolve(), correspondence.resolve(), audio.resolve()}
    if mapc is not None:
        protected.add(mapc.resolve())
    if frames is not None:
        protected.add(frames.resolve())
    purged: list[str] = []
    for target in (out_path, master):
        try:
            if purge_stale(target, protected):
                purged.append(str(target))
        except ValueError as exc:
            print(json.dumps({"ok": False, "stage": "purge", "detail": str(exc)},
                             ensure_ascii=False))
            return 2

    python = sys.executable
    # 1) 门禁 + 生成规范数据
    prepare_cmd = [python, "-X", "utf8", str(HERE / "prepare_render_data.py"),
                   "--events", str(events), "--audio", str(audio),
                   "--sync-mode", sync_mode]
    if mapc is not None:
        prepare_cmd += ["--mapc", str(mapc)]
    if args.web_audio:
        prepare_cmd += ["--web-audio", args.web_audio]
    code = run(prepare_cmd)
    if code != 0:
        print(json.dumps({"ok": False, "stage": "prepare", "code": code}, ensure_ascii=False))
        return 2

    # 将配对清单哈希钉入本次 render manifest，供后续 bundle 校验及成片追溯。
    try:
        manifest_doc = json.loads(MANIFEST.read_text(encoding="utf-8"))
        manifest_doc["correspondence"] = {
            "path": str(correspondence),
            "sha256": hashlib.sha256(correspondence.read_bytes()).hexdigest(),
        }
        manifest_doc["syncMode"] = sync_mode
        MANIFEST.write_text(json.dumps(manifest_doc, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
    except (OSError, ValueError, TypeError) as exc:
        print(json.dumps({"ok": False, "stage": "correspondence-bind", "detail": str(exc)},
                         ensure_ascii=False))
        return 2

    # 2) 哈希绑定
    code = run([python, "-X", "utf8", str(HERE / "verify_render_bundle.py"),
                "--data", str(DATA), "--manifest", str(MANIFEST)])
    if code != 0:
        print(json.dumps({"ok": False, "stage": "verify", "code": code}, ensure_ascii=False))
        return 2

    # 3) Remotion 渲染（remotion.config.ts 会在构建期再校验一次）
    node, tried = resolve_node(args.node)
    if node is None:
        print(json.dumps({"ok": False, "stage": "node",
                          "detail": f"没有可用的 Node >= {MIN_NODE_MAJOR}", "tried": tried},
                         ensure_ascii=False))
        return 2
    if not REMOTION_CLI.is_file():
        print(json.dumps({"ok": False, "stage": "remotion-cli",
                          "detail": f"缺少 {REMOTION_CLI}（先运行 02_install.bat）"},
                         ensure_ascii=False))
        return 2
    print(f"[render_final] node = {node}")
    code = run([node, str(REMOTION_CLI), "render", "src/index.ts", "MusicScoreVisualizer",
                str(master), "--muted", "--gl=angle", "--concurrency=2",
                "--bundle-cache=false"])
    if code != 0:
        master.unlink(missing_ok=True)          # 本项目次留下的半成品不保留
        print(json.dumps({"ok": False, "stage": "remotion", "code": code}, ensure_ascii=False))
        return 2

    # 4) 唯一合成入口（先清除旧成片，失败时也不留可误认的 MP4）
    out_path.unlink(missing_ok=True)
    mux_cmd = [python, "-X", "utf8", str(HERE / "mux.py"),
               "--video", str(master), "--audio", str(audio), "--out", str(out_path),
               "--crf", args.crf, "--preset", args.preset]
    if frames:
        mux_cmd += ["--frames", str(frames)]
    code = run(mux_cmd)
    if code != 0:
        out_path.unlink(missing_ok=True)
        print(json.dumps({"ok": False, "stage": "mux", "code": code}, ensure_ascii=False))
        return 2

    # 5) 最终摘要：成片读不出预期音视频流时，本次运行必须失败，不能报 ok
    info = probe(out_path)
    if "error" in info:
        out_path.unlink(missing_ok=True)        # 无法验证的成片按失败处理，不留可误认文件
        print(json.dumps({"ok": False, "stage": "probe", "detail": info["error"]},
                         ensure_ascii=False))
        return 2
    summary = {"ok": True, "out": str(out_path), "probe": info, "purged": purged,
               "manifest": json.loads(MANIFEST.read_text(encoding="utf-8"))}
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
