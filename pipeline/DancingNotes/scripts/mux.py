# -*- coding: utf-8 -*-
"""唯一正式合成入口（P2 v1.3 契约 §9）。

职责：把静音视频（含或不含谱带帧）+ 原始音频，合成最终 MP4。

时间模型：
    I = introFrames / fps       音频在成片时间轴上的起点（秒）
    D = 原始音频时长
    V = 视频时长
    目标长度 T = I + D
    若 V < T：用 tpad=stop_mode=clone 冻结尾帧补到 T（延长的是视频，不是音频）

硬规则：
    * 音频延迟只由 introFrames / fps 决定，不接受任何手填参数；
    * 不裁剪音频（无 atrim / -t / -shortest）；
    * 不改变音频内容（无 afade / atempo / 重采样 / 增益）；
    * 视频帧的时间与顺序不变（只允许尾部冻结）；
    * 合成前后校验源音频 SHA-256 一致。

用法：
    python scripts/mux.py --video out/master.mp4 --audio "out/Audio Export/1251.wav" \
        --frames ../extensions/score-ribbon/frames --out out/final.mp4
    python scripts/mux.py ... --dry-run      # 只打印计划，不编码
"""
import argparse
import hashlib
import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
PIPE = HERE.parent                      # pipeline/DancingNotes
SETTINGS_PATH = PIPE / "src" / "settings.json"


def die(msg: str, code: int = 2):
    print(f"[mux] ERROR: {msg}", file=sys.stderr)
    raise SystemExit(code)


def load_axis():
    if not SETTINGS_PATH.exists():
        die(f"找不到共享配置 {SETTINGS_PATH}；合成时间轴必须与渲染同源，拒绝回退。")
    s = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    fps = int(s["render"]["fps"])
    intro = int(s["render"]["introFrames"])
    return fps, intro


def probe_duration(path: pathlib.Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True)
    if out.returncode != 0 or not out.stdout.strip():
        die(f"ffprobe 读不到时长：{path}")
    return float(out.stdout.strip())


def sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_plan(video: pathlib.Path, audio: pathlib.Path, frames, fps, intro):
    I = intro / fps
    D = probe_duration(audio)
    V = probe_duration(video)
    target = I + D
    pad = max(0.0, target - V)
    return {
        "fps": fps,
        "introFrames": intro,
        "introSec": round(I, 6),
        "audioDuration": round(D, 6),
        "videoDuration": round(V, 6),
        "targetDuration": round(target, 6),
        "padSec": round(pad, 6),
        "padFrames": int(round(pad * fps)),
        "audioDelayMs": int(round(I * 1000)),
        "hasFrames": frames is not None,
        "padRule": "freeze-last-frame" if pad > 0 else "none",
        "audioSha256": sha256(audio),
    }


def build_cmd(video, audio, frames, out, plan, crf, preset):
    fps = plan["fps"]
    cmd = ["ffmpeg", "-hide_banner", "-y", "-i", str(video)]
    cmd += ["-i", str(audio)]
    if frames:
        cmd += ["-framerate", str(fps), "-i", str(frames / "%05d.png")]

    parts = []
    if frames:
        parts.append("[0:v][2:v]overlay=0:0:format=auto[v0]")
    else:
        parts.append("[0:v]null[v0]")
    pad = plan["padSec"]
    if pad > 0:
        parts.append(f"[v0]tpad=stop_mode=clone:stop_duration={pad:.6f}[v]")
    else:
        parts.append("[v0]null[v]")
    parts.append(f"[1:a]adelay={plan['audioDelayMs']}:all=1[a]")

    cmd += ["-filter_complex", ";".join(parts)]
    cmd += ["-map", "[v]", "-map", "[a]"]
    cmd += ["-c:v", "libx264", "-preset", preset, "-crf", str(crf),
            "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    cmd += ["-c:a", "aac", "-b:a", "256k"]
    cmd += [str(out)]
    return cmd


def main():
    ap = argparse.ArgumentParser(description="唯一正式合成入口")
    ap.add_argument("--video", required=True, type=pathlib.Path)
    ap.add_argument("--audio", required=True, type=pathlib.Path)
    ap.add_argument("--frames", default=None, type=pathlib.Path,
                    help="谱带 PNG 序列目录（%%05d.png）；不传则只用视频")
    ap.add_argument("--out", default=None, type=pathlib.Path)
    ap.add_argument("--crf", default=17, type=int)
    ap.add_argument("--preset", default="slow")
    ap.add_argument("--dry-run", action="store_true", help="只打印计划，不编码")
    args = ap.parse_args()

    for p, name in ((args.video, "video"), (args.audio, "audio")):
        if not p.exists():
            die(f"{name} 不存在：{p}")
    if args.frames and not args.frames.is_dir():
        die(f"frames 目录不存在：{args.frames}")
    if not args.dry_run and args.out is None:
        die("缺少 --out")

    fps, intro = load_axis()
    plan = build_plan(args.video, args.audio, args.frames, fps, intro)
    if args.frames:
        expected = int(round(plan["videoDuration"] * fps))
        names = {p.name for p in args.frames.glob("*.png")}
        want = {f"{i:05d}.png" for i in range(expected)}
        if names != want:
            die(f"谱带帧序列不完整：缺 {len(want - names)} 张、多 {len(names - want)} 张；"
                f"要求 00000.png..{expected - 1:05d}.png 连续")
        empty = [p.name for p in args.frames.glob("*.png") if p.stat().st_size == 0]
        if empty:
            die(f"存在空帧：{empty[:5]}")
        plan["framesCount"] = len(names)

    print(json.dumps(plan, ensure_ascii=False, indent=1))
    if args.dry_run:
        cmd = build_cmd(args.video, args.audio, args.frames,
                        args.out or pathlib.Path("(dry-run)"), plan, args.crf, args.preset)
        print("\n[command]\n" + " ".join(cmd))
        return

    # 禁止项自检：命令里不得出现危险滤镜/参数
    cmd = build_cmd(args.video, args.audio, args.frames, args.out, plan, args.crf, args.preset)
    joined = " ".join(cmd)
    for bad in ("afade", "atrim", "atempo", "-shortest", "asetrate"):
        if bad in joined:
            die(f"合成命令出现禁用项：{bad}")
    if "-t" in cmd:
        die("合成命令出现 -t（会截断）")

    before = sha256(args.audio)
    subprocess.run(cmd, check=True)
    after = sha256(args.audio)
    if before != after:
        die("源音频在合成后发生变化，违反素材只读")
    if not args.out.exists():
        die("合成未产出文件")
    print(f"[mux] 输出 {args.out}")
    print(json.dumps({"outDuration": round(probe_duration(args.out), 6),
                      "audioSha256Unchanged": True,
                      "expectedMinDuration": plan["targetDuration"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
