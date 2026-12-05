# Third-Party Notices

本文件记录本项目实际使用的第三方软件与素材，以及发布前尚未解决的风险。
**所有数字来自对当前磁盘的实际扫描，未做估算。**

扫描范围：`DancingNotes/package.json` + `DancingNotes/node_modules/**/package.json`、
Python 虚拟环境（`~/.dsh/skills/score-sync-guide/.venv`）的已安装发行版、
项目目录下的素材文件（`DancingNotes/public`、`DmP`、本仓库）。

---

## 1. JavaScript / TypeScript 依赖

| 项 | 数量 |
|---|---|
| 直接运行时依赖 | **9** |
| 直接开发依赖 | **4** |
| 安装树内唯一包（含传递依赖） | **257** |
| 许可证字段缺失 | **2** |

**直接运行时依赖**

```
remotion@4.0.518
@remotion/cli@4.0.518
@remotion/three@4.0.518
@remotion/renderer@4.0.518
@react-three/fiber@9.3.0
react@19.2.3
react-dom@19.2.3
three@0.180.0
verovio@6.3.0
```

**直接开发依赖**

```
typescript@5.9.3
@types/react@19.2.7
@types/three@0.180.0
@types/web@0.0.166
```

**传递依赖许可证分布（257 个包）**

| 许可证 | 数量 |
|---|---|
| MIT | 202 |
| ISC | 12 |
| BSD-2-Clause | 8 |
| Apache-2.0 | 7 |
| "SEE LICENSE IN LICENSE.md" | 6 |
| BSD-3-Clause | 6 |
| MPL-2.0 | 4 |
| Remotion License | 2 |
| Unlicense | 2 |
| UNKNOWN | 2 |
| Remotion License (URL) | 1 |
| Python-2.0 / CC-BY-4.0 / BlueOak-1.0.0 / 0BSD / LGPL-3.0-or-later | 各 1 |

**UNKNOWN 的 2 个包**（均为 Remotion 内部包，`package.json` 未声明 `license` 字段）：

```
@remotion/compositor-win32-x64-msvc
@remotion/media
```

> 这两个包属于 Remotion 生态，应以 Remotion 官方许可条款为准；但其包元数据本身未声明许可证，属于**待确认项**。

---

## 2. Python 依赖

| 项 | 数量 |
|---|---|
| 虚拟环境中已安装发行版 | **52** |
| 元数据未声明许可证（`License` 字段为空） | **30** |

关键包与版本：

```
verovio 6.4.1        music21 10.5.2      librosa 1.0.1
numpy 2.5.5          scipy 1.18.1        numba 0.68.1
partitura 1.9.0      parangonar 3.4.1    pillow 13.0.0
mido 1.3.3           lxml 6.2.1          xmlschema 4.3.2
soundfile 0.14.0
```

`License` 字段为空、需要人工核对的包（30 个，**不代表它们没有许可证**，只代表元数据不可靠）：

```
cffi chardet cloudpickle contourpy elementpath idna joblib lazy-loader
llvmlite more-itertools msgpack narwhals numpy packaging pandas parangonar
pillow pip platformdirs pooch pycparser pyparsing python-dateutil
scikit-learn soxr threadpoolctl typing_extensions urllib3 verovio xmlschema
```

**风险：项目内没有 `requirements.txt` / `pyproject.toml`。** Python 依赖目前只存在于一个虚拟环境里，
没有版本锁定文件，也没有许可清单。这是发布前最需要补的一项。

---

## 3. 素材

| 素材 | 路径 | 来源 | 许可 |
|---|---|---|---|
| 乐谱（MusicXML） | `examples/praeludium/Praeludium.musicxml` | 作者本人 | CC BY 4.0 |
| 演奏 MIDI | `examples/praeludium/Praeludium.mid` | 作者本人 | CC BY 4.0 |
| 录音 | `examples/praeludium/Praeludium.mp3` | 作者本人 | CC BY 4.0 |
| 谱面 SVG | `DancingNotes/public/score/score.svg` | Verovio 由上述 MusicXML 生成 | 派生自作者作品 |
| 钢琴音轨 | `DancingNotes/public/score/piano.wav` | 由上述录音/音源生成（`.gitignore` 已排除） | 派生自作者作品 |
| 封面 | `docs/cover.jpg` | 本项目渲染输出 | MIT（随仓库） |
| 谱带 PNG 序列 | `DmP/demo/frames_ribbon_full/` | 本项目渲染输出（`.gitignore` 已排除） | 派生自作者作品 |

**未发现第三方字体、纹理或图片素材。** 谱面由 SVG 路径绘制，不依赖嵌入字体文件。

---

## 4. 工具与运行环境（非 npm 依赖）

| 工具 | 性质 | 许可 |
|---|---|---|
| FFmpeg | 外部可执行程序，用于编码与合成 | 依构建配置为 LGPL-2.1+/GPL；本机为 WinGet 安装的静态构建，**分发前需确认构建许可** |
| Microsoft Edge | 无头截图宿主（DmP） | 微软条款 |
| Chrome Headless Shell | Remotion 自动下载 | 依 Remotion 条款 |

---

## 5. 本项目自主实现

以下模块为本项目原创，不含第三方源码拷贝：

- `src/performance.ts` — 演奏状态机（`stateAt`）、Hermite 轨迹（`flightPoint`）、
  区间断点检测（`jumpInside`）、静止窗口判定（`isFrozenWindow`）、共享节点切线限幅
- `src/voiceColors.ts` — 四声部配色
- `src/MusicScoreVisualizer.tsx` — 场景、球体、尾迹三角带、星芒、后期与相机
- `DmP/demo/ribbon.html`、`build_score.py`、`render_frames.py` 中的定制部分
- 全部诊断脚本（`tmp_*.ts`、`tmp_*.py`）
- 全部文档

使用了上游思路（DancingNotes 模板、score-sync-guide 对齐流程）的部分已在 `NOTICE.md` 与 `licenses/` 中署名。

---

## 6. 发布前尚未解决的风险

1. **Python 依赖无锁定文件** —— 无 `requirements.txt`，版本与许可均不可复现。
2. **30 个 Python 包的许可证元数据缺失** —— 需逐个核对上游（多数应为主流 OSI 许可，但未经确认）。
3. **`@remotion/media`、`@remotion/compositor-*` 未声明 license 字段** —— 需以 Remotion 官方条款为准。
4. **Remotion 许可** —— 非 OSI 开源许可；团队规模/商业用途有额外要求，README 中已注明，但未做合规判断。
5. **FFmpeg 构建许可未核实** —— 静态构建可能含 GPL 组件。
6. **`DancingNotes/public/score/piano.wav`（22 MB）来源需说明** —— 当前判断为由作者录音生成，但未逐项确认。
7. **本文件不含素材的逐文件哈希** —— 如需更强证明，应补充哈希清单。

---

*生成方式：本地脚本扫描 `package.json`、`node_modules/**/package.json`、Python 发行版元数据与项目素材目录。*
