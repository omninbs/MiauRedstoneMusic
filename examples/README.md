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

## 通用 LR 重构与整曲 Paper 验收（2026-12-27）

本轮加入完整时间列候选分析、精确/移调/节奏签名、加权互斥候选选择、Counter 守恒、DispatchProgram IR、Gray 地址、铜灯 T 触发器、比较器读取以及共享 coarse/fine 延迟控制面。generic exact 与 variable LR 物理候选均通过独立逻辑重建；`rhythm` 仍是分析候选，不会作为固定音高模块直接展开。

全套离线测试：`python -m unittest discover -s tests -p 'test*.py'`，174 项通过。

Paper 使用 `tests/paper_dense_full.py` 串行回放，每种模式两次拨杆；`tests/report_dense_full.py` 直接比较原谱的绝对 tick、乐器和归一化音高，并检查坐标复用、重播一致性及音符盒位置。最终严格汇总：`cache/out/final_paper/audit_summary.json`。

| 曲目 | 源事件 | silent 两轮 | worldedit 两轮 | 音符盒 | 方块 |
|---|---:|---:|---:|---:|---:|
| `We Never精简` | 84 | 168/168，通过 | 168/168，通过 | 41 | 2,195 |
| `圣诞快乐劳伦斯先生` | 3,800 | 7,600/7,600，通过 | 7,600/7,600，通过 | 2,221 | 22,473 |
| `潮汐` | 8,419 | 16,838/16,838，通过 | 16,838/16,838，通过 | 3,956 | 25,034 |
| `BATIDAO_FUNK无延音` | 3,733 | 7,466/7,466，通过 | 7,466/7,466，通过 | 1,324 | 15,729 |
| `雨爱（无延音）` | 6,021 | 12,042/12,042，通过 | 12,042/12,042，通过 | 3,064 | 33,486 |

另有 `潮汐（中）` 回归样本：1,776 个源事件，silent 与 worldedit 均为 3,552/3,552 通过。完整 Schem、JSON、Paper traces 和报告归档在 `cache/out/final_bundle/dense-lr-final.zip`；其 manifest 与哈希在 `cache/out/final_bundle/manifest.json`。

听距半径仍应按各曲目 JSON 元数据核对：BATIDAO 59.5、We Never 43.3、劳伦斯先生 42.35、潮汐 60.33、潮汐（中）50.71、雨爱 83.3 方块。超出 46 方块的成品已按 `--force` 生成并做 Paper 事件验收，摆放时仍需结合实际听音位置安排。
