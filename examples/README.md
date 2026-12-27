# 示例谱与结构

这些文件作为 LR/dense 生成器的固定示例输入与输出：

- `圣诞快乐劳伦斯先生.nbs`：长谱、重复片段、并行声部和高复用压力样本。
- `潮汐（中）.nbs`：中等长度通用回退样本。
- 对应的 `_dense.schem` 与 `_dense.json`：使用当前 `dense` 生成器生成的结构和统计报告。
- 对应的 `_analysis.json`：使用 `--analyze` 生成的重复/复用/模块候选与逐音符展开校验报告。

## 生成命令

```powershell
python -X utf8 -m miaunoteblock.fractal examples/圣诞快乐劳伦斯先生.nbs `
  --layout dense --out examples/圣诞快乐劳伦斯先生_dense.schem --force --json `
  > examples/圣诞快乐劳伦斯先生_dense.json

python -X utf8 -m miaunoteblock.fractal examples/潮汐（中）.nbs `
  --layout dense --out examples/潮汐（中）_dense.schem --force --json `
  > examples/潮汐（中）_dense.json

python -X utf8 -m miaunoteblock.fractal examples/圣诞快乐劳伦斯先生.nbs --analyze `
  > examples/圣诞快乐劳伦斯先生_analysis.json
python -X utf8 -m miaunoteblock.fractal examples/潮汐（中）.nbs --analyze `
  > examples/潮汐（中）_analysis.json
```

## 规则

1. 原谱事件、同拍同音重数、和弦、音色、层和时序必须完整保留；生成后必须用 JSON 统计和 Paper/模拟回放核对。
2. `dense` 默认只生成 LR 逻辑结构；严格 Pair/Fold 候选失败时会进入 `dense-lr-loop-fallback`，仍保留 LR Loop/残余逻辑，不再静默回退到 `dense-compact`。需要 Compact 时必须显式加 `--dense-strategy compact-only`；`--dense-strategy lr-only` 和 `pair-only` 分别用于强制 LR 或 Pair LR。无 opening 等失败原因会写入 `fallbacks`，控制权留给用户。
3. LR Loop、带延迟二进制递增器、Rule-90、同步铜灯、共享时钟和 Compact 都是候选；未经完整物理测量的候选只能作为报告中的 heuristic，不能当成生产成品。
4. 真实实测的控制器、译码、复位、线路、支撑和听距增量才可进入 `strategy_costs`；独立 schem 零件 profile 不得直接当成全曲成本。
5. 选型必须同时考虑方块、中继器、支撑、体积、听距、复位和触发成本；复用率不能掩盖控制器或布线增量。
6. 长谱超过 46 格听距时保留完整结构但要求显式 `--force`；不覆盖已有最佳版本，不自动提交或推送。
7. JSON 中 dense 实际选中的 `circuit` 才代表产出的布局家族；例如没有可用 LR 分解时应明确记录 `dense-compact`，不得把逻辑分析的候选数当成已选中的物理优化。

这两个样本用于后续策略回归、布局比较、Paper 验收和双轮重播验证。

## 本轮上传谱验收

用户追加的三首谱已复制并生成：

| 输入 | LR 验收结构 | LR-first dense 结果 | 显式 Compact 备选 |
|---|---|---|---|
| `潮汐.nbs` | `潮汐_nativeLR.schem` | `dense --dense-strategy lr-only` 报 `pair-lr: unequal attack grids; dense-lr: no opening`；`native-lr` 成功生成，30962 方块、7515 音符盒、6757 中继器 | `潮汐_Compact.schem`，28265 方块 |
| `BATIDAO_FUNK无延音.nbs` | `BATIDAO_FUNK无延音_nativeLR.schem` | `native-lr` 成功，19158 方块、3435 音符盒、5136 中继器；dense LR-first 报 `approach outside fold budget` | `BATIDAO_FUNK无延音_Compact.schem`，16382 方块 |
| `雨爱（无延音）.nbs` | `雨爱（无延音）_nativeLR.schem` | `native-lr` 成功生成；dense LR-first 报 `expected two aligned phrases / approach outside fold budget` | `雨爱（无延音）_Compact.schem`，26097 方块 |

这些结果说明 `native-lr` 当前能为三首谱生成 LR 结构，而 dense 的 LR 候选库仍会因具体 fold/opening/attack 约束失败；Compact 只作为显式备选生成，没有把失败静默改成 LR。潮汐与雨爱 native-LR 的 CLI 输出包含超听距警告，文件已经生成，后续需按 `--force` 规则做 Paper 回放验收。

## 最新 dense LR-first 验收（2026-12-26）

| 输入 | dense LR-first 结果 | 方块 | 音符盒 | 中继器 | 严格候选失败 |
|---|---|---:|---:|---:|---|
| `潮汐.nbs` | `潮汐_denseLR.schem` / `dense-lr-loop-fallback` | 91,270 | 8,349 | 19,673 | pair attack grid 不同；dense 无 opening |
| `BATIDAO_FUNK无延音.nbs` | `BATIDAO_FUNK无延音_denseLR.schem` / `dense-lr-residual-fallback` | 99,720 | 3,733 | 22,498 | pair attack grid 不同；approach 超 fold budget |
| `雨爱（无延音）.nbs` | `雨爱（无延音）_denseLR.schem` / `dense-lr-residual-fallback` | 165,568 | 6,021 | 37,365 | pair 缺 aligned phrase；approach 超 fold budget |

三首都按 `--layout dense --dense-strategy lr-only --force` 生成并保存。残差 fallback 目前保证完整 dense LR 输出，但 BATIDAO、雨爱没有识别可放置 Loop，逻辑复用不足、线路仍重；它们不能被标记为高复用达标。

后续候选扫描更新：`潮汐` 有 10 个 variable 候选，但未找到比 loop residual 更低成本的可编译候选；`BATIDAO_FUNK无延音` 有 57 个、尝试 8 个；`雨爱（无延音）` 有 107 个、尝试 8 个。BATIDAO 最佳候选共享 64 tick、调用长度 77/69，变量调度编译后 30,198 方块，残差基线 99,720；雨爱最终候选调用 tick 2516/2580，共享 43 tick、长度 59/43，编译后 47,550 方块，残差基线 165,568。两者均做了完整 absolute event multiset 检查。新增 denseLR Schem/JSON 已在本轮重新生成。此 tap 程序复用了任意时刻有限延迟线路与铜灯脉冲整形，不是共享状态钟。

### Variable-program Paper 微型回放（2026-12-26）

新增 `tests/paper_variable_program.py`，以四次连续启动的合成变量长度候选验证编译器输出。夹具包含不同长度调用、共享片段前导休止、分支前缀/尾部、同刻重复音、六音和弦拆 lane 及残余事件；本次区间内验证 33 个源事件、四轮共 132 个发声事件。

| 粘贴模式 | 方块 | 期望/实测事件 | 漏音 | 多音 |
|---|---:|---:|---:|---:|
| `silent` | 311 | 132 / 132 | 0 | 0 |
| `worldedit` | 311 | 132 / 132 | 0 | 0 |

报告位于 `cache/out/lr_variable_paper/summary-silent.json` 与 `summary-worldedit.json`，逐 tick 原始采集分别保存在对应 `trace-*.json`。以上仅为微型夹具。

### 已保存 denseLR 整曲实测（取代上方残差基线）

`tests/paper_dense_full.py` 串行回放，`tests/report_dense_full.py` 核对原谱与 NotePlayEvent、上电坐标和重播一致性。每种模式两次拨杆；worldedit 为 Bukkit 逐块模拟。汇总见 `cache/out/dense_full/v2/summary.json`。

| 成品 | 非空气 | 音符盒 | 中继器 | silent / worldedit 实际发声 | 复用事件覆盖率 |
|---|---:|---:|---:|---:|---:|
| BATIDAO | 30,198 | 3,629 | 11,232 | 7,466 / 7,466，通过 | 5.57% |
| 雨爱 | 47,550 | 5,977 | 17,400 | 12,042 / 12,042，通过 | 1.46% |
| 潮汐 | 91,270 | 8,349 | 19,673 | 0 / 7,599，启动失败 | 未验证 |

潮汐 (1,0,0) 为红石块，两次控制均无效；worldedit 首声早于拨杆。三曲均超 46 格，旧 radius=0 非真实听距。
