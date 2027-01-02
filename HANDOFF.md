# MiauRedstoneMusic 项目交接：通用 LR 与 Paper 红石调试器

交接日期：2026-12-31。项目根目录：`C:\Users\MSI\Desktop\MiauRedstoneMusic`。主要语言：Python、Java。

**状态：通用 LR 逻辑编译、紧密堆叠与整曲验证尚未完成。** 本文依据上次会话的代码审查与实验记录整理，历史数字不是当前工作树的重新实测。新会话先看文末启动指令。优先评估 Paper 调试平台，再继续整曲优化。

## 1. 用户目标与约束

将任意 NBS 转为 Minecraft Java 版可真实运行的纯红石音符盒结构。压缩音乐执行逻辑，而非只寻找相同时间差。禁止按歌曲特判。

- 按完整时间列保留和弦、多乐器、同拍重数。支持任意起点、可变长度、差异前后缀、插入删除、公共核心、空分支、嵌套分支与递归复用。长乐句和高频短句都要考虑。
- 延音和周期事件应能启动、有限循环、准确停止、复位、再次启动；允许多个周期同时工作。按实际成本决定是否使用循环。
- 保留 LR 交替分支、铜灯 T 触发器、比较器译码、Gray 地址、普通及延迟二进制递增器、低频共享时钟、粗细延迟、普通中继器等方案。按片段选型，避免默认铺长中继器链。
- 残差优先采用参考项目的 Compact、Conveyor。保留旧方案，尊重用户显式选择，避免静默换布局。
- 默认最远音符距离 **<46 格**；达到或超过 46 格仅显式 `--force` 可保存，`--no-save` 用于预览。限制导出不等于已压缩成功。按真实音符盒测距，减少空气、三维紧密堆叠，兼顾复用和方块成本，禁止靠填充无用方块改善占用率。
- 绝对时间、乐器、音高、同拍重数、实际发声坐标逐事件核对。连续两轮验证停机、复位、意外触发、粘贴干扰。检查支撑、充能、粉线连接、方向、音符盒上方空气及中继器活动。

## 2. 接手检查与代码索引

工作树曾有大量修改和未跟踪文件，先检查，保留原件，不清理或回滚，不擅自提交或推送。

```powershell
git status --short
git diff --stat
python -m unittest discover -s tests -p 'test*.py'
```

最后记录为 184 项单测通过，仅代表当时的测试覆盖。旧装箱目标 ID：`goal-44dbed46-59ac-4554-b70a-75c942959820`，新会话核实状态，勿假设自动继承。

| 入口 | 关注点 |
|---|---|
| [RSSKILL](docs/RSSKILL.md)、[规划](plan.md)、[README](README.md)、[示例](examples/README.md) | 先读红石约束；示例验收结论须结合下文复核 |
| [CLI](miaunoteblock/fractal/__main__.py)、[dense](miaunoteblock/fractal/generators/dense.py) | 模式、fallback、候选排序、半径门禁 |
| [multi_lr](miaunoteblock/fractal/logic/multi_lr.py)、[placement](miaunoteblock/fractal/logic/placement.py) | 固定时差重放、真实 bank 移动、上层输入 |
| [generic_lr](miaunoteblock/fractal/logic/generic_lr.py)、[generic_dispatch](miaunoteblock/fractal/logic/generic_dispatch.py) | 时间列、候选展开、exact 物理候选 |
| [variable_ir](miaunoteblock/fractal/logic/variable_ir.py)、[module_plan](miaunoteblock/fractal/logic/module_plan.py)、[lr_variants](miaunoteblock/fractal/logic/lr_variants.py)、[similar](miaunoteblock/fractal/logic/similar.py) | 分支、相似片段及调用关系 |
| [dispatch_ir](miaunoteblock/fractal/logic/dispatch_ir.py)、[copper_scheduler](miaunoteblock/fractal/logic/copper_scheduler.py)、[dispatch_emitter](miaunoteblock/fractal/logic/dispatch_emitter.py) | IR、离线时序与实验控制面，核查真实依赖 |
| [counter](miaunoteblock/fractal/logic/counter.py)、[decoder](miaunoteblock/fractal/logic/decoder.py)、[sustain](miaunoteblock/fractal/logic/sustain.py)、[decks](miaunoteblock/fractal/logic/decks.py) | 计数、译码、延音与分层构件 |
| [compact_main](miaunoteblock/fractal/logic/compact_main.py)、[tree_select](miaunoteblock/fractal/logic/tree_select.py)、[program](miaunoteblock/fractal/logic/program.py) | 紧凑轨道、坡道、折叠延迟、启动与程序编译 |
| [Paper 驱动](simulators/paper_verify/driver.py)、[结构读取](simulators/paper_verify/structure.py)、[对照](simulators/paper_verify/oracle.py) | 已有 Paper 服务端、插件、Schem、事件映射 |
| [整曲回放](tests/paper_dense_full.py)、[审计](tests/report_dense_full.py)、[装箱测试](tests/test_multi_lr_placement.py) | 两轮采集、统计口径、几何验证 |

同时检查 `simulators/` 中的其他实现和参考项目 `nbs-fractal`，先列可复用能力。

## 3. 当前进度和阻塞点

1. **分解层**：已实现完整时间列、exact/interval/rhythm 签名、非零首调用偏移修复、重数、互斥选择与 Counter 重建。rhythm 仅分析；移调识别不等于物理音高替换。差异分支、递归、联合覆盖、长稀疏输入性能仍需完善。
2. **主力结构**：`dense-lr-multi-program` 常用 `(4,2,2)`、`(2,2,2)` 提取固定时差事件，折叠延迟重放，剩余铺 Compact。它是有效候选，但不等同于通用 LR 分支。历史 BATIDAO 材料统计有 5797 个中继器，铜灯与比较器均为 0。延音循环还没和各类复用方案统一竞争。
3. **控制依赖**：实验 emitter 曾先用 `compile_program` 生成音乐再加控制线路。必须证明铜灯翻转、比较器读取、译码输出驱动音乐入口，断开关键输出后对应模块按预期停响，恢复后正常，第二轮初态正确。存在方块、计划表或整曲发声正确均不足以证明因果关系。
4. **装箱**：已加入候选听距分桶、间距 2/4/6/8/12/18 搜索和顶部净空检查。从只重排模块发展到连同本地 timer、输入二极管、坡道一起刚性移动，比较 `z_serial` 和 `yz_2x2`。合成样本半径下降，但包围体积可能上升（216→270）。主干主要在 Y=0，优先检查上层 `entry`、`deck_y` 是否有真实纵向供电和延迟补偿。Counter 守恒不代表有电。最新潮汐预览选中串排，54×45×98、24981 块、半径 53.75，仍超距。新布局无整曲 Paper 通过证据。

## 4. 历史对照数据（非新堆叠结果）

| 输入 | 源事件 | 音符盒 | 中继器 | 非空气 | 复用事件覆盖 | 音符盒节省 | 半径/格 |
|---|---:|---:|---:|---:|---:|---:|---:|
| We Never 精简样本 |84|41|661|2195|61.90%|51.19%|43.30|
| 圣诞快乐劳伦斯先生 |3800|2221|8139|22473|64.16%|41.55%|42.35|
| 潮汐 |8419|3956|7424|25034|86.78%|53.01%|60.33|
| BATIDAO FUNK |3733|1324|5797|15729|94.78%|64.53%|59.50|
| 潮汐（中），附加回归 |1776|777|1805|5766|85.02%|56.25%|50.71|
| 雨爱 |6021|3064|12137|33486|80.02%|49.11%|83.30|

[历史 Schem](cache/out/final_dense/) · [Paper traces](cache/out/final_paper/) · [详细统计](cache/out/final_paper/summary.json) · [审计](cache/out/final_paper/audit_summary.json) · [清单](cache/out/final_bundle/manifest.json) · [压缩包](cache/out/final_bundle/dense-lr-final.zip) · [v6](cache/out/dense_full/v6/)。保留 v3/v6 和原交付目录，实验使用全新输出目录。历史包最后记录 SHA-256：`6565AD6171C96FC0B18DDF1C9C16BB377BF208F67E92252245EEADB3501873D1`。

### 验收纠偏

- **潮汐**：原谱两轮 16838，匹配 16826，漏/多各 12；乐器 8 的 key 59 折叠为 47。后续用 `normalize_note_key` 归一化期望才通过。原谱、转换后、转换事件清单分别报告。
- **We Never**：[缓存样本](cache/out/lr_program/We%20Never精简.nbs) 仅 84 事件。核对 `C:\Users\MSI\Desktop\Big制作\Nbs\We Never精简.nbs` 是否存在，比较哈希、事件数、时长、节奏。同一候选不同位置曾出现 168/168 和 85/168，汇总采用成功记录。保留所有失败，排查原点、区块边界、朝向、加载、粘贴和初态。
- **启动延迟**：部分旧布局缺 `lead_gt`，曾用 silent 首声反推。预测值、实测值、校准后相对节奏分列；校准结果不当作绝对起拍证明。检查两轮真实拨杆、位置、尾段、实际发声与上电记录，避免仅依赖汇总布尔值。
- **复用指标**：按单轮坐标统计，复用事件覆盖率=使用至少两次的坐标发出的全部事件/源事件；音符盒节省率=1−音符盒数/源事件；复用盒占比=使用至少两次的盒数/总盒数；平均发声次数=源事件/盒数。另报次数分布、最大值、分支/延音/固定重放贡献、残差、有效控制器、支撑、中继器、空气、听距和相对 Compact 的整机成本。

## 5. 下一阶段建议：Paper 实验与逐 Tick 调试平台（待开发）

让 Paper 执行红石，Python 定义实验和断言，Java 插件控制输入、记录观测。RSSKILL 是设计手册，不是运行证据。调试器解决“实际发生什么”，音乐分析器和成本优化器仍要独立解决“设计什么、选择什么”。先评估已有能力，不从零复制 Minecraft 物理引擎。

```text
Python / AI → 实验描述 → Paper 插件 → 真实世界更新
    ↑                                   ↓
首次差异、波形、断言 ← JSONL ← 状态探针和事件采集
```

### P0 最小版本

1. 支持独立小型 Schem，无需 NBS；记录结构哈希、原点、方向、粘贴模式、初态和预热时间。明确支持范围，记录不支持的方块实体或状态。
2. 可编程输入，指定 game tick（GT）、执行阶段、输入名和目标状态，记录实际执行时间。示例为拟议协议：

```json
{"duration_gt":100,"inputs":[{"tick":10,"name":"start","state":true},{"tick":12,"name":"start","state":false},{"tick":30,"name":"start","state":true},{"tick":32,"name":"start","state":false}]}
```

3. 坐标和区域探针：输入、铜灯 `powered/lit`、比较器前后与侧输入、红石粉强度和连接、中继器 `powered/locked/delay`、侦测器、模块入口、分支出口、音符盒上电和实际发声。区分直接测量与推导值。
4. 初始快照＋逐 GT 差分＋周期关键帧。先支持批量运行后逐帧查询，再做实时单步。拟议接口：`load/reset/run/step/watch/inspect/trace/assert/export`。
5. JSONL 示例（字段示意，非实测时序）：

```json
{"tick":27,"phase":"event","seq":4,"pos":[12,3,8],"block":"waxed_copper_bulb","before":{"powered":false,"lit":false},"after":{"powered":true,"lit":true}}
```

6. 支持按时间窗口查询、文本波形、CSV、首次差异定位及上游探针摘要。输出预期、实际、首次偏离 GT、可疑区段及原始记录路径。
7. 干净重跑，保存所有成功和失败；先跑铜灯 T 触发器、比较器、LR 双分支、有限循环器、垂直传递五类真实夹具。每个构件记录接口、初态、最短间隔、脉宽、延迟、停止和复位条件、体积、成本、版本及失败条件。

### 观测边界与技术取舍

- L1：每 GT 指定阶段读取状态。L2：结合 Bukkit/Paper 红石、发声等事件。L3：需要时才做服务端内部计划刻和邻居更新插桩。优先 L1+L2。单 Tick 内 `0→15→0` 可能被快照漏掉，`seq` 仅说明已采集事件的顺序，不冒充完整内部更新顺序。
- 固定并记录 Minecraft 版本、Paper 构建、红石配置、插件、世界设置、模拟距离及区块状态。关键构件在目标环境交叉复验。历史 `worldedit` 标签需核查实际粘贴实现，勿直接等同真实客户端环境。
- 30000 块×10000 GT 为 3 亿次遍历。小夹具全区域采样，大结构按探针采集，服务端本地批量写差分，异常只提取附近窗口。常驻服务器用于快测，严格复验使用干净世界或新进程，隔离残留计划刻、时钟、实体和区块干扰。
- 先做历史回看而非倒退执行。恢复方块外观不会恢复计划刻、邻居队列、实体、活塞和世界时间。修改历史输入时从干净状态重放。
- 因果对照：A 完整运行，B 只断开关键输出，C 恢复。断言目标模块按预期变化且无关模块不受影响。检查未通电中继器、未翻转铜灯、无输出比较器、未覆盖分支、持续时钟；未活动可能仅代表输入覆盖不足，先对照再判定冗余。

## 6. 后续路线与验收纪律

1. **P0**：调试平台与经过实测的元件库。五类夹具后扩展空分支、脉冲整形、延音循环、二进制递增器、地址译码、粗细延迟、自动停机复位。
2. **P1**：统一音乐逻辑 IR：`ExactRepeat / Branch / EmptyBranch / VariableBranch / NestedBranch / SustainLoop / PeriodicLoop / SharedPhrase / Residual`。候选共同竞争事件，记录输入、调用、分支条件、成本及物理实现。
3. **P1**：控制编译器比较直接分流、循环、状态调度、计数和延迟方案。以断开实验确认真实控制依赖，避免只挂装饰线路。
4. **P1**：联合三维布局和布线，用探针验证上层入口、时序补偿、串线、支撑、净空、复位与实际听距。
5. **P2**：五首真实目标输入及附加回归，离线与 Paper 两模式、多位置、至少两轮。交付代码、测试、统计、原始记录与完整 Schem 包。图形时间轴、三维回放、条件断点和跨版本对比放到后续。

分别汇报单测、几何、真实电气和整曲验证。禁止以候选代替编译成果、以计划事件代替发声、以存在元件代替控制证据、以改变验收口径消除失败。对具体方案保持独立判断并说明取舍。

## 7. 可直接发给新会话的第一条指令

> 你正在接手 MiauRedstoneMusic。先阅读根目录 HANDOFF.md、docs/RSSKILL.md、plan.md，检查 Git 状态、simulators/paper_verify、Java 插件及已有红石模拟器。用当前代码和实验证据核实历史结论。第一步先输出项目审查结果、可复用能力清单、技术方案和开发计划。
>
> 优先评估并增量实现基于真实 Paper 的通用红石调试器，不要先调 dense 排列参数或批量生成歌曲。最小版支持独立 Schem、输入时间线、任意坐标和区域探针、逐 GT 差分、JSONL 查询、自动断言与首次差异、干净重跑。用铜灯 T 触发器、比较器、LR 双分支、有限循环器和垂直传递做真实测试。明确 Tick 快照、插件事件和同 Tick 内部更新的区别。
>
> 随后建设实测元件库、统一音乐 IR、控制器选型和三维布局。保留旧算法与基线，不按歌曲特判，不擅自提交，不掩盖失败。尚未验证的结论明确标注。
