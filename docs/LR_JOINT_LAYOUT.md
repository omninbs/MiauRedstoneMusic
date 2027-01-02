# 延音、共享等待与外框折返

本轮基线为 `out/lr_fork_final`。成品在 `out/lr_joint_fold`，逐项变化在 `out/lr_joint_fold_audit/iteration.md`。四曲体积从 657325 降至 650697，非空气从 75015 降至 74988，音符盒从 13205 降至 13199，中继器从 21907 降至 21889，空气与非空气之比从 7.762581 降至 7.677348。材料按方块统计，未折算合成配方。

## 何时值得增加一个循环

《红色高跟鞋》第一声部每轮调用 8 次。在每次调用的第 11 红石刻开始，长笛和班卓琴各连续响 5 次。原来需要 10 个盒，新环两相各使用两个盒，合计承担 80 声。取电点在 (25, 4, 46)，铜灯在正下方。将原音符盒移到侧面，并让另一个侧边音符盒占用空出的导体。此前第二声部的两组环原样保留。片段匹配仍依据音符内容、次序和重数，时序约束用于选择电路与验证发声。

第二声部有两条同向、同调用的玻璃爬升线，分别在第 2006 和 2027 红石刻收到信号。把后者原有的 108 红石刻等待换成从前者末端分出的 21 刻折返支路，27 个中继器减为 6 个。保留两端的玻璃和爬升方向。

| 方案 | 节省音符盒 | 节省其他材料 | 节省中继器 | 节省非空气 |
|---|---:|---:|---:|---:|
| 保留原轨 | 0 | 0 | 0 | 0 |
| 单独增加延音环并归位 | 6 | −30 | −7 | −24 |
| 仅共用等待 | 0 | 39 | 21 | 39 |
| 两者一起采用 | 6 | 9 | 14 | 15 |

联合方案优先降低音符盒数量，要求其他材料总数和中继器均不增加。仅共用等待能少用更多材料。整曲外框不变，选择联合方案后空气与非空气之比上升 0.0620%。

## 选择与验证

1. `logic/joint_layout.py` 在首棵 Gray 树中比较原线路、分岔延音、直轨延音、跨层和同层共享等待。等待线路尝试水平旋转和镜像。延音环允许正反两种横向轨道，侦测器保留已验收的朝西方向。按实际放置、撤走、归位后的方块计价。
2. 根据占位、相邻方块和爬升线来源排除冲突，再按材料余量排序，使用默认宽度 64 的束搜索。候选组合按节省音符盒、节省非空气、节省中继器的顺序比较。保留原布局作为可回退选项。搜索没有证明全局最优。记录中的 `plans` 每项依次为节省音符盒、节省非空气、节省中继器和候选编号列表。
3. 《红色高跟鞋》最终枚举 65 个局部候选，保留 54 个组合含原轨，只对选出的成品做正式回放。《全面战争模拟器》的 20 个局部候选均未通过组合材料限制，保留原轨再压缩边界。其他两首没有符合本次 Gray 搜索入口的候选。
4. `logic/edge_fold.py` 对四个水平边界分别尝试提前转弯、玻璃中间台阶侧移和完整爬升线转向。仅在整面能清空、各轴不增长且总体积下降时接受。《MONTAGEM_SOLITARIA》改变一处弯道和 12 处玻璃折返，《全面战争模拟器》改变一处弯道和一处玻璃折返。两首 X 各减少两格，各省两个中继器和四个平滑石。外框压缩在联合选择之后执行。
5. 早期朝东的侦测器在两种粘贴方式下都额外触发 10 声。另一个候选紧邻原有玻璃红石线路，每种方式两轮漏 10888 声。均已淘汰，筛选增加了方向和邻线约束。静态筛选仍不能代替 Paper 验证。

## 回放结果

改动的三首均使用原方向，静默粘贴和 WorldEdit 各两轮，按时刻、位置、音色、音高、重数、充能与复位核查。《圣诞快乐劳伦斯先生》哈希一致，沿用上轮回放并重新审计。四曲合计核对 154972 声。《MONTAGEM_SOLITARIA》沿用 39 次音域折叠，每次双轮回放有 78 个音高与未折叠源谱不同。最大实际听距 45.683 格。

《红色高跟鞋》两种方式每种两轮 33012 声，2016 条已对齐连接均保留。拆掉新增铜灯每轮仅少 80 声。分别断开 Gray 高位、低位读头每轮多 8802、3358 声。三组断线实验逐事件符合预测。压缩包根目录的四个结构为成品，`evidence` 中的断线结构仅用于验证。

## 复现

从已有上轮结构和同名 JSON、上轮验收记录及原始 NBS 开始。使用新的输出目录。Paper 验证需项目已有的本地服务端与验证插件。

```powershell
$env:DENSE_PASTE_WARMUP_GT = '200'
Get-ChildItem out/lr_fork_final -Filter '*_denseLR.schem' | ForEach-Object {
    python tests/refresh_lr_joint.py $_.FullName out/lr_fork_final_audit/summary.json out/try_joint
}
python tests/paper_lr_acceptance.py out/try_joint out/try_joint_audit
$env:DENSE_FULL_OUT = 'out/try_joint_audit'
python tests/report_dense_full.py out/try_joint
python tests/report_lr_control.py out/try_joint out/try_joint_audit
$piece = 'out/try_joint/红色高跟鞋_denseLR.schem'
python tests/paper_lr_cut.py $piece out/try_joint_audit out/try_joint_cut --joint-loop 0
python tests/paper_lr_address_cut.py $piece out/try_joint_audit out/try_joint_high --bit 0
python tests/paper_lr_address_cut.py $piece out/try_joint_audit out/try_joint_low --bit 1
```

入口是已验收结构的后处理。重新编译四首后，逐格方块状态、元数据及搜索记录一致。下一步将外框成本纳入搜索，支持更多 Gray 树、长轨差异音活塞遮挡、通用铜灯粗细延迟和默认编译流程。
