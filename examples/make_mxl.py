"""把单个 .musicxml 打包成 read-music.py 需要的 .mxl。

用法：
    python examples/make_mxl.py <输入.musicxml> <输出.mxl>

read-music.py 只接受 zip 形式的 MXL（必须是 META-INF/container.xml + 一个谱面文件），
普通 .musicxml 必须先过这一步，否则报 BadZipFile。
"""
import sys
import zipfile
from pathlib import Path

CONTAINER = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<container><rootfiles>'
    '<rootfile full-path="score.musicxml" media-type="application/vnd.recordare.musicxml+xml"/>'
    '</rootfiles></container>'
)


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    if not src.is_file():
        print(f"输入不存在: {src}")
        return 1
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("META-INF/container.xml", CONTAINER)
        z.writestr("score.musicxml", src.read_bytes())
    print(f"wrote {dst} ({dst.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
