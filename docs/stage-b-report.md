# 阶段 B 实施报告

日期：2026-12-08　范围：阶段 B（可显式指定输入与输出名）　状态：B1、B2 完成并通过验收；包装器有既有缺陷（见 §6）

## 1. 改了什么

| 文件 | 改动 |
| --- | --- |
| `pipeline/DancingNotes/scripts/read-music.py` | 新增 `--analysis-name`、`--identified-name`、`--print-json`；`mxl/midi/OUT` 全部 `resolve()`；输出改为 `OUT/<name>`；缺失输入抛 `INPUT_MISSING` |
| `pipeline/DancingNotes/scripts/_build_voicealign.py` | 新增 `--analysis`、`--geometry`、`--compare-score-data`；`_resolve()` 显式路径生效、未指定回落原默认；`A/G` 从解析后的路径加载；correspondence 哈希对实际输入文件计算；默认数据不存在的对比打印 skip |
| `pipeline/DancingNotes/scripts/_run_build_final.py` | 追加 `args += sys.argv[1:]` 透传，默认参数顺序与取值不变 |

关键行位置：`read-music.py` 参数与写文件段在 `:6-40`、`:61-93`；`_build_voicealign.py` 参数在 `:20-36`，路径解析与加载在 `:60-80`，correspondence 哈希在 `:318-319`，差异对比块在文件末尾。未改 `src/`、未改渲染产物目录、未改任何素材。

## 2. 怎么验的

**(a) 显式路径生效**：把 `output/analysis/music-analysis.json`、`output/geometry_line.json` 复制到 `_scratch/stage-b/inputs/ma.json`、`geo.json`，以 `--analysis ma.json --geometry geo.json --compare-score-data none` 运行，exit 0，打印 `skip: score-data 差异对比`，correspondence 中 `inputs.analysisSha256/geometrySha256` 记录的是这两份文件。

**(b) 未指定时默认不变（逐字节）**：把本轮修改前的脚本副本临时放到 `pipeline/DancingNotes/scripts/_baseline_tmp.py` 运行（保证 ROOT 正确），与新版默认参数运行对比：

- `va-old.json` vs `va-new.json` → **SHA256 相同**
- `va-old.corr.json` vs `va-new.corr.json` → **SHA256 相同**

**(c) 显式缺失失败**：`--analysis nope.json` exit 1；`--geometry nope.json` exit 1；`--compare-score-data nope.json` exit 1（均打印 `INPUT_MISSING: ... -> <绝对路径>`）。`--analysis-name ..\evil.json` 被路径校验拒绝，exit 1。

**(d) 既有测试**（bundled node v24.21.0，`pipeline/DancingNotes/scripts/` 下）：

```
timeAxis.test.mjs      exit=0
regression.test.mjs    exit=0
renderContract.test.mjs exit=0
```

仓库 `package.json` 没有 `lint` 脚本（只有 `studio`/`typecheck`/`test`），故未跑 lint；本轮未动 TS。

## 3. 已知边界

1. 新默认输出与仓库里冻结的 `output/correspondence/score-data.voicealign.json` 不一致（`same=False`）。原因已核实：工作区 `output/analysis/music-analysis.json` 是已修改状态（`M`），冻结件由 HEAD 版本生成；本轮以“旧脚本 vs 新脚本”为基线，结论不受影响。
2. 修改了 `_build_voicealign.py` 之后，correspondence 的 `inputsSha256`（inputs 摘要）会因文件内容微调而变化，这是预期内的：summary 的 `inputsSha256` 变了，但 `summarySha256` 与 `eventsSha256` 不变（若事件内容未变）。
3. 未提交、未推送。

## 4. 未改动的部分（需 reviewer 确认）

- `render_final.py` 的 `DATA/MANIFEST` 仍是写死的 `src/render-data.json`、`src/render-manifest.json`，未做成可配置。
- `SKILL.md:170` 的人工 `Copy-Item` 覆盖 `score-data.json` 流程未动。
- `src/render-data.json`、`render-manifest.json`（CI 桩）未动。

## 5. 回滚

`_scratch/stage-b/backup/` 下有修改前的 `read-music.py`、`_build_voicealign.py`、`_run_build_final.py`、`timeAxis.test.mjs`、`renderContract.test.mjs`、`regression.test.mjs` 副本；把这三个脚本从备份覆盖回去即可回到本阶段开始状态。`_scratch/stage-b/` 全部是本轮临时产物，可整体删除。

## 6. 包装器的既有缺陷

`_run_build_final.py` 的固定参数里 `--time-scale 0.998333`、`--time-offset 0.005`、`--cut-after-video 117.38` 现在都会触发 `_build_voicealign.py` 的守卫（`:44-45` 拒绝预缩放/平移；`:42-43` 拒绝截断），因此**这个包装器的默认调用链路本身跑不通**，与本次透传无关。改它等于改默认行为，超出本轮批准范围，先记录不动。

## 7. 工作区状态

本轮新增/修改：`read-music.py`、`_build_voicealign.py`、`_run_build_final.py`（`_run_build_final.py` 本来未跟踪）、`docs/stage-b-plan.md`、`_scratch/stage-b/`。

工作区其余 `M`/`??` 均为既有改动或历史产物（`music-analysis.json`、`score-data.json`、`prepare_render_data.py`、`render_final.py`、`migrate_legacy.py`、`verify_render_bundle.py`、`docs/audit-2026-12-08.md`、`extensions/score-ribbon/*`、`DmP/` 等），未在本轮范围内清理。
