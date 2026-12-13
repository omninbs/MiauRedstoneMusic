# LR 非规则调度与复音片段

## 试听

选一份 .schem 粘贴在空白区域，保证音符盒上面留空、全结构区块持续运算。拉杆在结构最小 X、Z 的一角，拨动一次即可，等末音结束后再拨。没有循环时钟，也没有播放中互锁。首次建议试 irregular；较长结构需沿音轨移动，固定位置听音受距离限制。对照 NBS 是 10 TPS 的发声事件谱，重排了层，未保留原始力度、声像和层编号。

|名称|尺寸 X×Y×Z|拉杆（从包围盒最小角算）|首音 gt|单次音数|内容|
|---|---|---|---:|---:|---|
|irregular|59×2×31|0,1,0|10|123|ABACADBC，激活拍 0、16、36、56、73、95、117、136|
|burst|22×3×37|0,2,0|38|25|同拍同音、重叠、相邻拍调用|
|Montagem_Miau|46×2×55|0,1,0|14|134|原分解 voices 9、1、2|
|Montagem_Miau_full|247×2×63|0,1,0|60|786|原曲 347 至 549 拍全部声部|
|We Never精简|54×3×21|0,2,0|22|84|原分解 voices 17、32|
|We Never精简_full|144×3×31|0,2,0|28|342|原曲 861 至 983 拍全部声部|

## 时序

`compile_program(bank, schedule)` 接收模块表和有限调用表。每个模块是 `(相对拍, 乐器, 键)` 列表，从第 0 拍开始；调用为 `(拍, 模块名)`。拍为 10 TPS 整数，1 拍 = 1 rt = 2 gt。每条模块线独立布线，时刻编译进中继器，非运行时可改的地址寄存器。激活间隔规则时仍可使用原有 dispatch4 反馈计数器。

每次启动只产生一个脉冲。主线每隔两格取出一路，延迟 1 rt。每个模块的去程、回程两条线由单向抽头相连，去程和回程的中继器延迟之和等于相邻两次调用的间隔。回程合并信号再经过铜灯、比较器、侦测器整形。和弦按同拍最大音数铺平行音轨，逐轨扣除分线延迟。同一线路的第一个音符按 `1 + spine_rt + delay_rt + 3 + fan_rt` rt 到达，等于 `lead_gt/2 + starts[0]`。报告中的拉杆、铜灯为生成器局部坐标，不是包围盒坐标。

同地址小于 6 rt 的调用分配到不同实体副本。同一副本最短间隔为 g，限档 `min(4, floor((g-1)/2))`。在 We Never 精简全声部片段上，8 rt 间隔与串联 4 rt 中继器曾造成三次播放共漏 147 音；改用最高 3 rt 后，1449 块变为 1491 块，1026 次发声全部匹配。

## 使用与复测

```python
from miaunoteblock.fractal.logic.program import compile_program, compile_clip
from miaunoteblock.fractal.render import save_schem

bank = {'A': [(0, 0, 40), (0, 0, 44)], 'B': [(0, 1, 37), (3, 1, 38)]}
world, stats = compile_program(bank, [(0, 'A'), (7, 'B'), (13, 'A')])
save_schem(world, 'out/lr_demo.schem')
```

`voice_program(report, indices)` 读取顶层分解报告中的完整声部调用。`compile_clip(song, start, stop, report)` 取左闭右开区间，以节奏距离及声部调用间隔提出候选。每次仅试一种距离，按原曲逐个匹配同乐器同音高的事件，保留重复次数，剩余音符走另一模块。实际铺设后按非空气方块数与多声部直铺比较，平手保留直铺。未计听距、区块加载和包围盒；未做整曲跨片段联合优化。

在项目根运行 `python tests/test_lr_program.py`。Paper 复测需本机原曲及 out/lr_sample_check_04 中的报告，运行 `python tests/paper_lr_program.py 4096 out/lr_program_recheck`，选择未用的 X，Z 从 512 起，预留约 260×580 格。本次 X=3584，三次拨动间隔 620 gt，核对全部事件的绝对游戏刻、乐器、音高、数量，含首轮和收尾静音。共 4482 个事件，漏音和多响均为 0。summary.json 记录每组路由、成本和验证结果。
