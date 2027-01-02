# 线性密堆与多音传送带

本轮从通过 Paper 验收的 `out/lr_joint_fold` 及同名 JSON 生成 `out/lr_linear_belt`。使用压缩包根目录的四个结构，`evidence` 下包含故意拆线的对照结构，仅供验证。逐曲三轴、体积、材料、空气、密度的前后值和变化见 `out/lr_linear_belt_audit/iteration.md`，包内为 `iteration.md`。14 音俯视图见同目录的 `belt14.png`。

## 设计

参考本地 `参考项目/nbs-fractal/src/layout/conveyor.rs` 的强充能与顶部铺粉两种并列方式，结合 `compact.rs` 的紧凑折返思路。已有线性轨可在中心和两侧放音符盒。本轮增加以下处理。

- `logic/linear_tail.py` 查找有明确前驱音符盒、无侧向分支、到末端的中继器总延迟可核对的直线。只在全部实际触发序列一致时共享输入。这个条件用于判断已布线的电路能否直连，片段发现仍由上游按内容完成。不会按时长或时间窗口划分相似片段。
- 每条可保留的线都轮流作为入口，从其余中继器最多的七条线中枚举子集，按节省方块、节省中继器和新占用排序。四音以内可利用中心、两侧和前端。更大和弦把红石粉放在中间一排实心方块上，沿两侧并列，奇数时再用末端。铺粉长度最多 15 格。音符盒和音色底座一起移动，保留砂块支撑与音符上方净空。独立分组的统计和发声坐标顺序跟随实际入口调整。
- `logic/linear_pack.py` 在四个水平方向检查外缘。当弯道处能把 1 刻延迟转交给已有中继器时，向内收一或两格。若顶层折返旁边有空位，把末排镜像降到下方三格，用平面回头弯替换玻璃上坡。每次要求至少一轴缩短，其他轴不增加，材料不增加，听距小于 46。
- `tests/refresh_lr_linear.py` 检查前版结构、验收记录及原始 NBS 的 SHA-256，导出后重新读取结构并核对每次发声的时刻、音色、音高及重数。最终位置和外框看 `meta.sites` 与顶层统计，原编译器的局部布线参数描述压缩前的生成过程。`linear_tails` 记录原尾线及成品目标位置，`linear_pack` 记录按顺序执行的改动，默认前进方向为正 X，其他方向由 `forward_xz` 指定。

## 实测

| 曲目 | 采用的改动 | 体积变化 | 非空气变化 | 中继器变化 |
|---|---|---:|---:|---:|
| MONTAGEM_SOLITARIA | 4 音并列，382 个音符盒所在的外缘内收一格 | −3192 | −3 | −2 |
| 全面战争模拟器 | 顶部 91 个音符盒所在的折返线降层 | −8925 | −2 | 0 |
| 圣诞快乐劳伦斯先生 | 五条尾线合并为 14 音传送带，另两条合为 5 音 | 0 | −116 | −67 |
| 红色高跟鞋 | 两侧共收三格，两条顶层线侧折 | −22149 | −8 | −2 |
| 合计 | 所有音符盒和既有复用连接保留 | −34266 | −129 | −71 |

总空气与非空气之比从 7.677348 降到 7.234561。材料净变化为中继器 −71、平滑石 −57、玻璃 −9、红石粉 +8。《圣诞快乐劳伦斯先生》释放的空间仍在外框内，空气与非空气之比升高 0.7190%。选择保留节省中继器和方块的方案。

四曲都重新运行原方向静默粘贴和 WorldEdit 各两轮，共检查 154972 声。按既有音域折叠规则，发声、充能、重复位置及复位核对通过。每轮《MONTAGEM_SOLITARIA》有 39 次音高从 60 折至 48。《圣诞快乐劳伦斯先生》每轮 3804 次充能，含 4 次预期活塞遮挡，实际 3800 声。指定听音点到最远音符盒的四曲最大距离为 45.402 格。

三次独立断线均从完整成品开始，每次仅移除入口的一个中继器。两种粘贴方式下，逐事件核对其余坐标和时刻均与成品一致。

| 曲目与并列数 | 入口坐标 | 每轮调用 | 每轮实测减少 |
|---|---|---:|---:|
| MONTAGEM_SOLITARIA · 4 | (31, 10, −21) | 8 | 32 声 |
| 圣诞快乐劳伦斯先生 · 14 | (−25, 52, 39) | 1 | 14 声 |
| 圣诞快乐劳伦斯先生 · 5 | (−54, 8, 19) | 8 | 40 声 |

## 复现

使用新的输出目录和项目已有的本地 Paper 验证环境。以下断线参数对应本轮四首文件的排序。可给生成命令加 `--no-pack` 单独考察并列尾线。

```powershell
$env:DENSE_PASTE_WARMUP_GT = '200'
Get-ChildItem out/lr_joint_fold -Filter '*_denseLR.schem' | ForEach-Object {
    python tests/refresh_lr_linear.py $_.FullName out/lr_joint_fold_audit/summary.json out/try_linear
}
python tests/paper_lr_acceptance.py out/try_linear out/try_linear_audit
$env:DENSE_FULL_OUT = 'out/try_linear_audit'
python tests/report_dense_full.py out/try_linear
python tests/report_lr_control.py out/try_linear out/try_linear_audit
python tests/report_lr_iteration.py out/lr_joint_fold out/lr_joint_fold_audit/summary.json out/try_linear out/try_linear_audit/summary.json
python tests/paper_lr_linear_cut.py out/try_linear/MONTAGEM_SOLITARIA_denseLR.schem out/try_linear_audit out/try_linear_four
$piece = 'out/try_linear/圣诞快乐劳伦斯先生_denseLR.schem'
python tests/paper_lr_linear_cut.py $piece out/try_linear_audit out/try_linear_cut --origin 26000
python tests/paper_lr_linear_cut.py $piece out/try_linear_audit out/try_linear_five --origin 26000 --index 1
```

## 限制

当前为已验收结构的后处理，传送带限于沿 X 轴的独立末端，四向搜索适用于收窄与降层。暂未处理有后继输出的中段、不完全相同调用下的差异音或整个生成过程的联合最优解。早期收窄试验曾因支撑缺失漏音，已修复。新布局仍须实际回放。后续要把中段并列及折返作为默认编译候选，与延音环、LR 公共音、活塞遮挡、Gray 寻址和铜灯粗细延迟一起比较。
