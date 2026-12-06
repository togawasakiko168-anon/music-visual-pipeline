# 帧一致性基准（阶段 2B 验收用）

本目录记录"迁移前"的无损渲染基准。**基准图本身不入库**（6 张 ≈ 10 MB），只入库哈希。

## 环境（必须与基准一致才可比）

| 项 | 值 |
|---|---|
| 命令 | `npx remotion still src/index.ts MusicScoreVisualizer <out>.png --frame=<N> --gl=angle` |
| Remotion / Three / React | 4.0.518 / 0.180.0 / 19.2.3 |
| Node | 22.14.0 |
| 渲染后端 | ANGLE（GPU） |
| 输出 | PNG，1920×1080 |

`--gl=angle` 与默认并发不变；改任何一项都会让哈希失去可比性。

## 基准哈希（迁移前，2026-12-06，2B-0 状态）

| 帧 | 覆盖内容 | MD5 | 字节 |
|---|---|---|---|
| 30 | 首个落点（涟漪可见） | `62B49D3FCD4B58A0588213FF420C8D0B` | 1,486,079 |
| 400 | 连续起跳中的一帧 | `5C759818A3977679F6C9A9B1EBF33F17` | 1,627,509 |
| 401 | 400 的下一帧 | `22832B3CA5BF0FD8B4B3C52E01E3BDFF` | 1,625,890 |
| 600 | 静止段（尾迹应为空） | `843D8E6549A45631F45430740636A52A` | 1,649,922 |
| 900 | 和弦同落点 | `FE47F9CD196A5C2D77C430785900E0EE` | 1,656,677 |
| 1200 | 中段（涟漪与尾迹并存） | `3A57A396AAE51E738A4C990B7A4124F5` | 1,609,582 |

## 验收规则

1. 迁移后同帧重渲，`Get-FileHash -Algorithm MD5` 必须与上表**逐字相同**。
2. 任一帧不同 → 停止，定位差异来源；**不得调参补偿**。
3. 哈希相同是"默认画面一丝不差"的严格证据；mp4 + `ffmpeg psnr` 只作辅助观察，不能替代。
4. 14 帧抽查通过后，仍需对受影响区段做全帧比对（见 `配置白名单-v2.md` §5.1）。

## 已通过的迁移

| 批次 | 子系统 | 结果 |
|---|---|---|
| 2B-1 | `noteRing`（lifetime/expand/flashDecay/expandDecay/outerOpacity） | 6/6 帧 MD5 相同 |
| 2B-2 | `performer`（brightness / size / light / pool） | 6/6 帧 MD5 相同 |

## 重新生成基准（仅在基准本身失效时）

```powershell
cd pipeline/DancingNotes
npx remotion still src/index.ts MusicScoreVisualizer ../../docs/parity/before/f00030.png --frame=30 --gl=angle
```

仅在"基准确实需要更新"（例如做了已批准的视觉改动）时才重录，并在本文件里写明原因与新的哈希，不要为了让比对通过而更新基准。
