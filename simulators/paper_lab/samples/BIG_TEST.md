# 大型测试结果（2026-12-12）

## 样本

| 样本 | 排版 | 方块数 | schem |
| :-- | :-- | :-- | :-- |
| x-cool_volume（X-COOL!音量测试） | curve | 519154 | `samples/x-cool_volume.schem` |
| yual_volume（雨爱音量测试） | curve | 948476 | `samples/yual_volume.schem` |
| someone_volume_supplement（补充；目录里文件名含“音量”的只有 2 个） | curve | 63728 | `samples/someone_volume_supplement.schem` |
| we-never_flat（We Never精简） | flat | 157349 | `samples/we-never_flat.schem` |
| gouzhi_flat（勾指起誓） | flat | 177019 | `samples/gouzhi_flat.schem` |

## Py 模拟器（`simulators/redstone_sim`）

| 样本 | 事件数 | 耗时 |
| :-- | --: | --: |
| x-cool_volume | 6672 | 330.4s |
| we-never_flat | 1024 | 77.0s |
| yual_volume | 跳过（948K 方块，超大） | — |
| someone_volume_supplement | 未完成（超时终止） | — |
| gouzhi_flat | 未完成（超时终止） | — |

说明：flat/curve 结构靠命令方块链启动，Py 侧需要从命令方块的 `setblock` 解析启动红石块坐标后注入；已按此方式跑通 x-cool 与 we-never。

## Paper 模拟器（`simulators/paper_verify`）

| 项目 | 结果 |
| :-- | :-- |
| we-never_flat 粘贴 | 157349 方块，约 4.3s（silent 模式） |
| 服务端启动 | 约 9s（复用世界） |
| 回放 | 600 tick，tick sprint 可用 |
| 采集音符 | **0 个**（silent / worldedit 模式）；remove-place 模式曾采到 2 个 |
| 总耗时 | 12–38s，**未达到 <10s** |

### 未达标原因

1. **启动固定成本约 9s**：Paper 加载配方/注册表/世界；单次启动不可能低于 10s。
2. **粘贴/区块**：157K 方块、结构跨度 3569 格，区块加载与逐方块写入约 4s。
3. **启动链**：flat 结构依赖命令方块链逐 tick 放置红石块；一次性注入 22 个红石块不等价于命令方块链的时序，导致电路未按预期起振。
4. **tick 范围**：结构跨度 223 chunk，远超 `simulation-distance` 的有效 tick 范围（最大 32 chunk），大部分区块不参与红石 tick。

## 结论与下一步

- **Py 模拟器**：能验证大型结构（包括音量排版），但耗时随方块数增长（519K ≈ 330s）；948K 的样本建议跳过或缩短长度。
- **Paper 模拟器**：适合小结构（≤ 数百方块、约 10s 内）；大型结构目前既不满足 <10s，也无法可靠起振。
- 若要 Paper 达到 <10s：需要**常驻服务端**（启动一次，多次任务复用）+ 预生成世界 + 仅粘贴/回放；单次启动模式无法满足。
- 大结构的红石逻辑验证，现阶段建议优先用 Py；Paper 作为小结构真值抽查。
