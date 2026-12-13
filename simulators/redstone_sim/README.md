# redstone_sim

独立于主项目的 Minecraft Java 红石结构模拟器。输入「`setblock` 命令」或
`.schem` 结构，逐游戏 tick 回放红石信号，输出音符盒发声、命令方块与机械
元件事件，并可与生成器给出的计划逐 tick 比对。

它是 MiauRedstoneMusic 的子项目：主项目通过 `miaunoteblock.verifier`
适配层调用它，但它本身不认识 NBS、生成器或网页工作台。

## 适用范围（重要）

本模块（Python 模拟器）是**唯一支持音量排版检测**的验证器：音量/矿车距离排版依赖
矿车随时间的位置变化，Paper 服务端回放无法复现。

* 音量排版（curve 音量）：只能用本模块（`redstone_sim`）。
* 纯红石逻辑：本模块与 `paper_verify`（Paper 真值层）都可以。

## 能力

| 模块 | 职责 |
| :-- | :-- |
| `common.py` | 坐标/方向常量、导体判定、机械元件分类、乐器映射 |
| `blocks.py` | 解析 `setblock` / 读取 `.schem`（WorldEdit v3 / Sponge v2）与 `.litematic`（Litematica v6/v7） |
| `world.py` | 一次遍历把方块按类型分类，供审计与模拟器复用 |
| `dust.py` | 红石粉连接、端点形状、支撑判定、连通分量与逐 tick 电平传播 |
| `components.py` | 中继器/比较器/火把/铜灯/拉杆按钮/侦测器/机械元件的运行期索引 |
| `mechanics.py` | 输入电平、比较器读取、机械激活（§3.1 五条 + JE 半连接性） |
| `storage.py` | 比较器可读的容器装载度、蛋糕、炼药锅、堆肥桶、讲台等（静态 NBT） |
| `containers.py` | 可变容器槽位：漏斗按 8 gt 节奏 push/pull、锁定状态、装载度读数 |
| `simulator.py` | 主循环：计划刻调度、逐 tick 求解状态、事件收集 |
| `audit.py` | 静态审计：电源、端点、支撑、悬空、跨轨串线 |
| `compare.py` / `report.py` | 计划与模拟的逐 tick 比对及文本报告 |
| `cli.py` | 独立命令行入口 |

## 按 AGNETS.md 实现的规则

* **导体**：音符盒、红石灯、发射器/投掷器、合成器、命令方块、标靶、
  探测铁轨/动力铁轨/激活铁轨、避雷针、TNT 等；玻璃、台阶、楼梯、栅栏、
  墙、树叶、冰、红石元件、活塞、铜灯、漏斗、幽匿感测体、门/活板门、
  陷阱箱、阳光探测器等非导体。**不认识的方块默认按可充能实心方块处理。**
* **充能**：强充能给相邻粉（水平四向 + 正上方 + 正下方）供电；弱充能只
  来自粉端点/粉铺在方块上，**被充能方块不会再充能任何相邻导体**。
  中继器/比较器输入除后侧外，紧贴下方的充能方块也算。
* **红石粉**：端点按形状计算（十字四面、直线两端、L/T/X 用连接方向、
  点状无端点）；只连向电源组件与传输组件的连接点——中继器/比较器只有
  输入轴（前/后侧）才连接，侦测器只有输出侧才连接，动力/激活铁轨不连接，
  探测铁轨作为电源组件会连接；斜上/斜下 1 格的粉同样占用水平端点（并受
  压线规则约束）；支撑判定覆盖上半砖、倒置楼梯、漏斗、铜灯顶面、活塞与
  侦测器顶面、上半关闭活板门；避雷针顶面不能承载粉。
* **中继器**：1–4 rt 延迟；短正脉冲被拉长、短负脉冲不传；侧面被指向它的
  中继器/比较器锁存；输出强充能前侧导体。输入只读**后侧格本身**：相邻的
  中继器/比较器/侦测器必须直接贴着并把输出端指向它；隔一格空气不导通
  （空气不保存信号），隔一个导体/粉则按强/弱充能或粉电平读取。
* **比较器**：固定 2 gt；比较/作差；侧输入只接受红石块、激活粉、指向它的
  中继器/比较器/侦测器；主输入同样只读后侧格本身（直接相邻的元件要
  输出端朝向它）；可读容器、蛋糕、炼药锅、堆肥桶、命令方块成功
  次数、铜灯、讲台（按书页数计算）、唱片机（按唱片编号）、重生锚
  （0/3/7/11/15）、雕纹书架、蜂巢等；支持隔一个导体读取，若中间导体被
  强充能到 15 则输出 15。容器/讲台/唱片机/命令方块优先读取方块实体
  NBT（`.schem` 的 BlockEntities 也会完整保留）。
* **红石火把**：附着方块被强/弱充能即熄灭；≤1 rt 脉冲不响应；60 gt 内
  熄灭 8 次烧毁并冷却；附着红石块时亮 2 gt 后永久熄灭；不充能附着面，
  强充能自身正上方导体。
* **机械元件**：红石灯（立即亮/4 gt 灭）、铜灯（上升沿 1 gt 后翻转）、
  音符盒、活塞/黏性活塞（真实推动方块，黏性活塞收回时拉回 1 格）、
  发射器/投掷器、漏斗（激活=锁定，未锁定时每 8 gt 先 push 后 pull、
  一次移动 1 个物品）、合成器、命令方块、TNT、门/活板门/栅栏门、
  钟/龙首/垂滴叶、动力/激活/探测铁轨。按钮按下后自动弹起
  （石头/抛光黑石 20 gt，木质 30 gt）。
  活塞、投掷器、发射器有 JE 半连接性；活塞面向侧电源无效（红石块、拉杆、
  火把、中继器、比较器、侦测器等电源都算）。门的上/下两半共享 `open`
  状态，任意一半被激活都会打开整扇门。探测铁轨同时是传感器和机械，
  矿车/外部供电与红石激活取并集。被阻挡的活塞只报告一次 `piston_blocked`。
* **侦测器**：每 tick 末尾采样，目标方块状态变化后 2 gt 输出、持续 2 gt，
  输出端强充能导体；检测方块状态与红石/机械状态变化（包括音符盒的
  `powered`、门/活塞/漏斗/铁轨等），不检测箱子内容等方块实体
  数据；两个对脸可形成时钟。
* **传感器/外部输入**：标靶、幽匿感测体、阳光探测器、压力板、绊线钩、
  探测铁轨、陷阱箱、讲台、避雷针、拉杆/按钮。

## 外部输入

模拟器不会主动产生玩家操作、弹射物或振动，因此这些事件通过 API 注入：

```python
from redstone_sim import Simulator, world_from_commands

world = world_from_commands(commands)
sim = Simulator(world, inputs={
    (10, 64, 0): {"power": 12},                  # 标靶被箭击中
    (20, 64, 0): {"vibration_distance": 4},     # 幽匿感测体
    (30, 64, 0): {"light": 15},                  # 阳光探测器
})
result = sim.run(launch, max_ticks=400, tick_inputs={
    40: {(20, 64, 0): {"vibration_distance": 1}},  # 第 40 tick 的振动
})

result["events"]              # 音符盒发声
result["mechanical_events"]   # 发射器/活塞/门/TNT 等动作
```

支持的值：数字（直接强度）、`{"power": n}`、`{"signal": n}`、
`{"light": n}`（结合 `inverted`）、`{"vibration_distance": d}`、
`{"open": bool}`、`{"powered": bool}`。

比较器读取动态数据（矿车、幽匿频率等）可用 `storage` 注入：

```python
Simulator(world, storage={(x, y, z): 9})
```

## 独立使用

作为命令（在仓库根目录）：

```bash
python -m redstone_sim --schem 结构.schem --launch 0,64,0 --ticks 400
python -m redstone_sim --litematic 结构.litematic --launch 0,64,0 --ticks 400
python -m redstone_sim --commands 生成命令.txt --launch 0,64,0 --json
python -m redstone_sim --schem 结构.schem --launch 0,64,0 --plan plan.json
```

单独安装（读取 `.schem` 需要可选依赖 `nbtlib`）：

```bash
pip install ./redstone_sim[schem]
redstone-sim --schem 结构.schem --launch 0,64,0
```

## 自检

不依赖 pytest：

```bash
python redstone_sim/tests/test_simulator.py        # 端到端/元件级自检（13 组）
python redstone_sim/tests/test_skill_rules.py      # 按 AGNETS.md 章节的规则级自检（9 组）
python redstone_sim/tests/test_regressions.py      # 本轮修复的回归自检（16 组）
python redstone_sim/tests/test_complex_structure.py # 20 单元/37 探针，并导出游戏用 .schem
python redstone_sim/tests/test_compact_chain.py    # 7 模块串行门禁 + 每模块故障注入
python redstone_sim/tests/test_regression_map.py   # 22 单元/55 探针紧凑回归地图
python redstone_sim/tests/test_regression_chain.py # 9 模块串行门禁 + 故障注入
python redstone_sim/tests/test_litematic.py       # .litematic 读取 + 复杂循环样本
```

`test_complex_structure.py` 会生成
`docs/schem/skill_complex_test.schem` 与 `docs/schem/skill_complex_test.md`；
`test_compact_chain.py` 会生成 `docs/schem/skill_chain_test.schem` 与
`docs/schem/skill_chain_test.md`。前者是逐单元观察地图，后者是单灯门禁链：
只有链上每个模块都正确，末尾红石灯才亮。

`test_regression_map.py` 与 `test_regression_chain.py` 生成本轮修复的
`sim_compact_regression.schem` / `sim_regression_chain.schem`，并在
`D:\MC游戏目录\MC\versions\26.2红石音乐\config\worldedit\schematics`
存在时同时写一份到游戏目录（附同名 `.md` 预期对照表）：

* `sim_compact_regression`：22 个紧凑单元，覆盖粉形状（中继器侧面、
  侦测器背面/输出侧、动力铁轨）、空气删除、侦测器检测音符盒、门两半、
  隔方块读容器 8/15、讲台/唱片机/重生锚/岩浆炼药锅/箱子读数、探测器、
  时钟、强/弱充能灯等；
* `sim_regression_chain`：9 模块串行门禁，末尾灯亮才算全部规则正确；
  含粉形状门禁与探测铁轨对照故障。
* `test_litematic.py`：在临时目录构造最小 Litematica 验证位压缩读取；
  若工作区里存在用户提供的复杂循环样本，则加载、审计并回放前 200 tick，
  打印首个乐句，并校验活塞真实推拉方块与漏斗/熔炉装载度读数。
  该样本（`clipboard-20261211-220604…litematic`）回放 42 个音符后停在
  稳态：活塞把红石块推到 (16,19,6) 后，红石块继续给它上方的粉供电，
  活塞因此自锁、不会收回，电路不再产生新音符。

> 串行门禁链只合并“能持续输出红石信号”的特性。声音（闷音/并排三连）、
> 发射器/门/铁轨/传感器等不输出红石信号的元件无法驱动同一盏灯，仍由
> 20 单元地图单独观察。

## 已知边界

* **活塞会重排世界方块**（推动/黏回后重建粉与元件索引），但只建模单次
  推动：被破坏的方块直接移除（不产生掉落物）、被移动方块上的非方块状态
  （告示牌文字等）不迁移、飞行中的 `moving_piston` 不建模（活塞头直接
  出现在目标格）。被阻挡的活塞只报告一次 `piston_blocked`。
* **命令方块只处理 `tp`（玩家轨迹）**；`setblock`/`summon` 等命令不会改变
  模拟世界，链式/循环命令方块的自动链式执行也未完整模拟。音符/传输/
  机械元件的模拟不受影响。
* **动力铁轨只按直接红石源激活**，未模拟同一股道最多 9 格的相邻动力铁轨
  传播；探测铁轨的矿车/外部供电会与红石激活取并集。
* **静态审计**（`check_power_paths`）以中继器输出格/红石块为主要电源
  判据；由火把、比较器、观察者或传感器供电的粉段可能被保守地标记为
  “无源”，请结合模拟器的逐 tick 结果判断。
* **漏斗只处理方块容器**：不收集上方掉落的物品实体、不处理漏斗矿车/
  箱子矿车，也不模拟熔炉熔炼进度（燃料消耗、`cooking_time`）；熔炉读数只
  反映当前槽位装载度。`TransferCooldown` 初值未读取，一律按解锁后立即
  开始计时。
* 容器内容优先从方块 NBT `Items` 读取；`.schem` 的 `BlockEntities`
  会完整保留（命令方块 Command/SuccessCount、讲台 Book/Page、唱片机
  RecordItem 等）。动态读数（矿车、幽匿频率）请用 `storage=` 注入。
* 容器装载度按「每格 count / maxStack」求和再除以槽位数计算
  （`1 + floor(装载度/容量 × 14)`），能区分 1/16/64 三种堆叠；双箱子按
  单半 27 格计算。
* 侦测器只按方块状态变化建模，不模拟方块实体数据（箱子内容、熔炉进度）。
* 模拟器只读世界，不修改输入结构（`Simulator` 会复制世界并允许注入启动
  红石块；注入后会重算粉端点/连通网络）。
* 只依赖标准库；`nbtlib` 仅在 `load_schem()`、`setblock` NBT 结构化读取
  （可选，带缓存）内部延迟导入。
* 与主项目共享的静态数据只有乐器方块映射（`common.INSTRUMENT_BLOCK_MAP`）
  与音量公式（`volume.py`）；主项目测试会校验两份数据一致。
* 红石语义依据项目根目录的 `AGNETS.md`。修改模拟规则时请同步该文档与
  `redstone_sim/tests/test_simulator.py`。
