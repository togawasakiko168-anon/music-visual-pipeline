# 阶段 B 方案：上游输入参数化（待审，未实施）

日期：2026-12-08　状态：**方案，未改代码**

> 依据《通用化改造执行纪律》§2.2：先提交方案，审查通过后再实施。本文件只描述改动，不含实现。

## 1. 当前实现与问题（证据见 stage-a-audit.md）

| 脚本 | 写死/隐式依赖 | 证据 |
|---|---|---|
| `scripts/read-music.py` | 输出目录由参数给，但输出文件名固定为 `identified.musicxml`、`music-analysis.json` | `:37`、`:76` |
| `scripts/_build_voicealign.py` | 输入固定 `ROOT/output/analysis/music-analysis.json`、`ROOT/output/geometry_line.json`；另读 `ROOT/src/score-data.json` 仅打印差异；correspondence 的 `inputs` 哈希固定为这两份 | `:60-61`、`:318-319`、`:381` |

后果：换曲必须把新文件写到 1251 的固定位置，旧 analysis 被原地覆盖；两首曲子无法并存；correspondence 无法证明"这份事件表来自哪份 MIDI"。

## 2. 目标实现（仅参数化，不改算法）

### B1. `read-music.py`

新增（全部可选，默认值 = 当前行为）：

- `--analysis-name`（默认 `music-analysis.json`）
- `--identified-name`（默认 `identified.musicxml`）
- `--print-json`（默认关闭；打印一行 `{"analysis": <绝对路径>, "sha256": ..., "noteCount": N, "eventCount": M}` 供调用方抓取）

不变：MXL/MIDI 解析逻辑、tempo map、事件时间计算、唯一 id 规则、单 part 断言。

### B2. `_build_voicealign.py`

新增（全部可选，默认值 = 当前行为）：

- `--analysis`（默认 `ROOT/output/analysis/music-analysis.json`）
- `--geometry`（默认 `ROOT/output/geometry_line.json`）
- `--compare-score-data`（默认 `ROOT/src/score-data.json`；传 `none` 关闭差异打印）

变更点：

1. `:60-61` 的 `A`/`G` 改为从上述参数读取；
2. `:318-319` 的 `inputs.analysisSha256/geometrySha256` 改为对**实际读取的文件**取哈希；
3. `:381` 只在 `--compare-score-data` 不为 `none` 时执行，文件缺失时打印跳过而不是 `FileNotFoundError`；
4. 打印行改为输出 `--out` 与 `--correspondence-out` 的绝对路径（便于上层抓取），其余报告格式不变。

不变：配对算法（baseline LCS + 拍组 DP + rescue + shared-unison + grace）、`--time-scale/--time-offset` 拒绝逻辑、`--duration` 默认 120.45、camera 生成、unmatched 清单格式、rescue 阈值常量（W_SEED/W_FINAL/RESCUE/CHORD_GAP）。

## 3. 输入输出契约变化

- 输入契约：两个脚本的路径不再隐含"当前曲目"，但**默认值保持 1251 兼容**。
- 输出契约：文件名不变（仍 `music-analysis.json` / `score-data.voicealign.json` / `unmatched-notes.json` / `*.correspondence.json`），只是位置可由参数决定；B1 额外打印来源摘要，不改磁盘格式。
- `_run_build_final.py` 需要透传上述新参数（否则包装器仍然只能跑默认路径）。

## 4. 对现有 1251 工作流的兼容性

- 不传新参数时，行为与当前逐字节一致（同一输入、同一输出路径、同一算法）。
- 1251 的 `output/analysis/music-analysis.json`、`output/geometry_line.json`、`src/score-data.json`、`score-data.voicealign.json` 均不会被本次改动写入。
- `_run_build_final.py` 只加透传，不改它默认调用的参数组合。

## 5. 失败处理

- `--analysis`/`--geometry` 指向不存在文件：`GateError("INPUT_MISSING", 路径)`，退出码非 0，不静默回退到默认路径。
- `--compare-score-data` 文件缺失：打印 `skip`，继续。
- `read-music.py --print-json`：仅在解析成功后打印；失败沿用现有 traceback。

## 6. 测试与验收

1. **默认回归**：不传新参数跑 B1+B2，产物与当前 `output/analysis/music-analysis.json`、`score-data.voicealign.json` 的 SHA-256 一致（允许 JSON 键序差异时先规范化再比）。
2. **显式路径**：把同一组输入复制到 `_scratch/stage-b/` 用新参数跑，产物内容一致、路径正确、不覆盖原文件。
3. **负向**：`--analysis nope.json` 必须非 0 退出；`--compare-score-data none` 必须无差异打印且成功。
4. **门禁**：`node scripts/regression.test.mjs`、`npm run lint` 通过。
5. **覆盖检查**：跑完 `git status --porcelain`，除 `_scratch/` 外无文件变化。

## 7. 回滚

单个 commit 可 `git revert`；无数据迁移、无格式变更，回滚后行为恢复原状。

## 8. 实施顺序（审查通过后）

1. B1 参数 + `--print-json`；
2. B2 参数 + inputs 哈希改为实读文件；
3. `_run_build_final.py` 透传；
4. 默认回归 + 显式路径 + 负向测试；
5. 提交 diff 与测试输出，不 commit/push（除非另行授权）。

## 9. 审查补充契约（v1.1，2026-12-08，已采纳）

### 9.1 `--print-json` 输出结构

```json
{
  "analysis": {"path": "<绝对路径>/music-analysis.json", "sha256": "<hex>", "noteCount": 1339, "eventCount": 1332},
  "identified": {"path": "<绝对路径>/identified.musicxml"}
}
```

只描述 `analysis` 的哈希与计数，`identified` 本阶段只给路径（不计算 SHA，provenance 统一放阶段 C）。`--analysis-name`/`--identified-name` 只接受**纯文件名**：空串、含 `\`、`/`、`:` 或 `.`/`..` 的名字直接拒绝并非零退出。

### 9.2 相对路径解析规则

- 默认值按现有 `ROOT` 规则解析（相对脚本所在项目根）。
- 显式传入的相对路径按调用时 CWD 解析（`Path.resolve()` 之后使用）。
- 绝对路径直接使用。
- 必需输入不存在：非零退出，错误信息带完整解析后路径；**不得静默回退默认路径**。

### 9.3 `--compare-score-data` 语义

| 情况 | 行为 |
|---|---|
| 不传（默认 `ROOT/src/score-data.json`） | 读取并打印差异 |
| 显式路径，文件存在 | 只读该文件并打印差异 |
| 显式 `none` | 完全不读取、不打印差异 |
| 默认文件缺失 | 打印 `skip: <path> missing`，继续 |
| 显式路径文件缺失 | 非零退出 `INPUT_MISSING` |

### 9.4 默认回归的"逐字节一致"范围

- 逐字节一致只针对**生成的正式产物**（`music-analysis.json`、`score-data.voicealign.json`、`unmatched-notes.json`、`*.correspondence.json`），不针对 stdout。
- 同一输入、同一默认参数、同一环境，逐文件比较 SHA-256；任何一处不同先定位原因。
- 只有确认属于非语义性序列化差异（键序、空白）才允许规范化比较，且必须同时报告原始 SHA。
- stdout 允许新增路径信息，但不得改变原有统计值。

### 9.5 回滚方式（不 commit 前提下）

- 修改前把目标文件复制到 `_scratch/stage-b/backup/`（含 `read-music.py`、`_build_voicealign.py`、`_run_build_final.py`）。
- 每步独立 diff，只回滚本轮授权的文件。
- 不使用 `git checkout .` / `git reset --hard`；不触碰用户已有未提交修改；不覆盖 `_scratch/` 之外内容。

## 10. 明确不做

- 不改 `prepare_render_data.py` / `render_final.py` / `verify_render_bundle.py`（属阶段 E）。
- 不加 provenance 字段（属阶段 C）。
- 不重跑 1251 正式产物，不覆盖任何冻结资产。
