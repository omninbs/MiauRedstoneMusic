# 红石模拟器｜AI 操作指南

从仓库根目录执行。先选任务，再运行最小实验，最后用局部证据解释结果。

| 任务 | 入口 |
| --- | --- |
| 快速检查结构、做 Python 模拟 | `python -m simulators.redstone_sim --help` |
| 在真实 Paper 上测试模块、控制器或整曲 | `python -m simulators.paper_lab.experiment` |
| 已有 trace，查状态、波形、首错 | `python -m simulators.paper_lab.replay` |
| 用 NBS 对照完整结构 | `python -m simulators.paper_lab --help` |

## 先跑铜灯实验

Paper 26.2 需要 Java 25，沿用 `cache/paper_verify/server` 的 Paper、libraries 和 versions。首次运行需由使用者同意 Minecraft EULA 后添加 `--accept-eula`。仅离线回放无需 Java。

```sh
python -m simulators.paper_lab.experiment simulators/paper_lab/samples/bulb_lab.json --out out/bulb_lab
python -m simulators.paper_lab.replay out/bulb_lab/B.json first-divergence
python -m simulators.paper_lab.replay out/bulb_lab/A.json watch start.powered bulb.lit gate.power branch_A.notes --start 9 --end 16
```

先读输出目录的 `report.json`。示例 A 完整、B 移除比较器、C 恢复，预期发声次数 1/0/1。B 在 GT 15 断言失败是预期结果，`first-divergence` 此时返回 1。若 A/C 一致且 B 仍完整播放，检查旁路或断点选择。

## 换成自己的电路

复制[示例](samples/bulb_lab.json)，保留 `blocks` 或换成 `"schem":"controller.schem"`（相对配置文件路径），二选一。使用结构本地 `[x,y,z]`，无需 NBS。

- `duration_gt` 覆盖 GT 0 到 N−1。`ports` 命名拉杆、按钮或红石块注入点；`inputs` 按 tick 执行，同刻保持列表顺序。
- `probes` 命名输入、门和分支输出；`regions` 指定含两端的监控区域。`assertions` 填 `tick/signal/equals/upstream`。
- 普通实验去掉 `cut`，读取 `trace.json`；断开实验用 `cut` 指定移除坐标，`outputs` 选择下游信号，读取 A/B/C 三份 JSON。

## 定位问题

```sh
python -m simulators.paper_lab.replay out/bulb_lab/A.json inspect gate --tick 12
python -m simulators.paper_lab.replay out/bulb_lab/A.json trace bulb --start 29 --end 31
python -m simulators.paper_lab.replay out/bulb_lab/A.json waveform out/bulb_lab/wave.csv bulb.lit gate.power
python -m simulators.paper_lab.replay out/bulb_lab/A.json coverage
```

先查首错，再缩到前后几 GT。`watch` 看刻末状态，`trace` 看同刻事件；`seq` 是插件观测顺序，并非全部内部写入。覆盖提示只说明本次输入的表现。报告首错 GT、期望/实际值、上游证据和下一步实验，避免粘贴整份 trace。
