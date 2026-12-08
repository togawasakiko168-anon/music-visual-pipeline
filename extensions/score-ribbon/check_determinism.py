"""比较两次独立渲染的帧目录，给出逐帧确定性报告。

用法：
    python -X utf8 check_determinism.py A_DIR B_DIR [--max-delta 1] [--max-pixels 16]

判定标准（截图器的合成器舍入噪声是有界的，不是零）：
  - 同一帧号的最大单通道差值 <= --max-delta
  - 每帧超过 0 的像素数 <= --max-pixels
两项同时满足才算通过；任何超界帧都会列出。
"""
import argparse
import json
import pathlib
import sys

from PIL import Image
import numpy as np


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("a", type=pathlib.Path)
    ap.add_argument("b", type=pathlib.Path)
    ap.add_argument("--max-delta", type=int, default=1)
    ap.add_argument("--max-pixels", type=int, default=16)
    args = ap.parse_args()

    names_a = {p.name for p in args.a.glob("*.png")}
    names_b = {p.name for p in args.b.glob("*.png")}
    if not names_a and not names_b:
        print(json.dumps({"ok": False, "reason": "NO_FRAMES", "dir": str(args.a)}))
        return 1
    missing_in_b = sorted(names_a - names_b)
    missing_in_a = sorted(names_b - names_a)
    names = sorted(names_a & names_b)
    worst_delta = 0
    worst_pixels = 0
    failures = [{"frame": n, "reason": "MISSING_IN_B"} for n in missing_in_b[:20]]
    failures += [{"frame": n, "reason": "MISSING_IN_A"} for n in missing_in_a[:20]]
    for name in names:
        pa, pb = args.a / name, args.b / name
        a = Image.open(pa).convert("RGBA")
        b = Image.open(pb).convert("RGBA")
        if a.size != b.size:
            failures.append({"frame": name, "reason": "SIZE", "a": a.size, "b": b.size})
            continue
        da = np.asarray(a, dtype=np.int16)
        db = np.asarray(b, dtype=np.int16)
        diff = np.abs(da - db).max(axis=2)
        md = int(diff.max())
        npix = int((diff > 0).sum())
        worst_delta = max(worst_delta, md)
        worst_pixels = max(worst_pixels, npix)
        if md > args.max_delta or npix > args.max_pixels:
            failures.append({"frame": name, "maxDelta": md, "pixels": npix})

    ok = not failures and worst_delta <= args.max_delta and worst_pixels <= args.max_pixels
    print(json.dumps({
        "ok": ok,
        "frames": len(names),
        "worstMaxDelta": worst_delta,
        "worstDifferentPixels": worst_pixels,
        "failures": failures[:20],
        "thresholds": {"maxDelta": args.max_delta, "maxPixels": args.max_pixels},
    }, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
