# -*- coding: utf-8 -*-
"""以 UTF-8 安全的参数调用 _build_voicealign.py（避免 PowerShell 传参被 GBK 破坏）。"""
import subprocess, sys, pathlib

HERE = pathlib.Path(__file__).resolve().parent
args = [
    sys.executable, "-X", "utf8", str(HERE / "_build_voicealign.py"),
    "--duration", "120.48",
    "--title", "D小调前奏曲",
    "--composer", "作曲 / 编排",
    "--time-scale", "0.998333",
    "--time-offset", "0.005",
    "--cut-after-video", "117.38",
]
# 透传：默认调用方式不变；额外参数（如 --analysis/--geometry/--compare-score-data）追加在固定参数之后，
# 同名选项由 argparse 取最后一次出现的值，因此调用方可以覆盖上面的默认值。
args += sys.argv[1:]
r = subprocess.run(args, capture_output=True)
sys.stdout.reconfigure(encoding="utf-8")
print(r.stdout.decode("utf-8", "replace"))
print(r.stderr.decode("utf-8", "replace"))
raise SystemExit(r.returncode)
