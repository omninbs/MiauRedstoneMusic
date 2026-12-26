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
2. `dense` 默认只生成 LR 逻辑结构，不再静默回退到 `dense-compact`。需要 Compact 时必须显式加 `--dense-strategy compact-only`；`--dense-strategy lr-only` 和 `pair-only` 分别用于强制 LR 或 Pair LR。无 opening 时返回原因，控制权留给用户。
3. LR Loop、带延迟二进制递增器、Rule-90、同步铜灯、共享时钟和 Compact 都是候选；未经完整物理测量的候选只能作为报告中的 heuristic，不能当成生产成品。
4. 真实实测的控制器、译码、复位、线路、支撑和听距增量才可进入 `strategy_costs`；独立 schem 零件 profile 不得直接当成全曲成本。
5. 选型必须同时考虑方块、中继器、支撑、体积、听距、复位和触发成本；复用率不能掩盖控制器或布线增量。
6. 长谱超过 46 格听距时保留完整结构但要求显式 `--force`；不覆盖已有最佳版本，不自动提交或推送。
7. JSON 中 dense 实际选中的 `circuit` 才代表产出的布局家族；例如没有可用 LR 分解时应明确记录 `dense-compact`，不得把逻辑分析的候选数当成已选中的物理优化。

这两个样本用于后续策略回归、布局比较、Paper 验收和双轮重播验证。
