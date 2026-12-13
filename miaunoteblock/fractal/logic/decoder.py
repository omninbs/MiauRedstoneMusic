"""一位二路互补门控（A/B）：按钮每一次点击决定本轮播 A 还是 B。

布局（``gate_x`` 门控列，``P_DELAY`` = P 支路中继器级数）::

    z0+4  a2 总线（东→西）
    z0+3  a1 总线（东→西）
    z0+2  C1 读铜灯 L1（贴 P 粉，输出南）
    z0+1  L1
    z0     前缀链 + P 粉 + A 支中继器链 → A 门控 + 音符 A
    z0-1  L2（与 L1 互补）
    z0-2  C2（读 L2，输出北）
    z0-3  B 支中继器链 → B 门控 + 音符 B
    z0-4  a2 总线的转弯行

三个必须同时满足的约束（前几轮就是被它们卡住的）：

1. **两个门控的侧格不能相邻/共享**：比较器的侧输入是它两个侧格，
   所以 A(gate,0) 的侧格是 (gate,±1)、B(gate,-3) 的侧格是 (gate,-2/-4)，
   门控之间必须隔 3 格，否则 A 会读到 B 的侧信号。
2. **侧格粉不能被其它电源碰到**：B 支链末端的中继器曾经直接输出到侧格
   旁边，把 B 永久阻断；现在 B 链走 z0-3、侧格在 z0-2，两者对角不相邻。
3. **中继器链不能并排**：两个中继器侧面相邻会互相锁定（A/B 两支最初
   都在 z0 与 z0-1，信号互相锁死），所以 B 支整体下移到 z0-3。

为什么用**两个互补铜灯**而不是「a + 反相器」：铜灯要 2gt 比较器 + 逐格
粉传播才稳定，火把反相又叠一段长链，两条路径延迟差 4-10gt，B 门控会在
a 稳定前评估，表现为「A 也响 / 一轮响两次」。L1/L2 初始 ``lit`` 相反、
被同一次按钮上升沿同时翻转 → 永远互补，两条 a 总线长度对称、延迟相同。

时序（前缀 2 列、P_DELAY=5，按钮 t5）：铜灯翻转 t7 → C 输出 t9 → a 总线
→ 侧输入 t≈13；P 末音 t9 → 5 级中继器 10gt → 门控采样 t≈14、输出 t16。
A/B 音符比前缀末音晚约 5gt，这是二路复用的固有代价。
"""

from __future__ import annotations

from typing import Dict, Sequence, Tuple

from ..bricks import comparator, note_block, repeater
from .patterns import SUPPORT, note_column

Coord = Tuple[int, int, int]
Tone = Tuple[int, int]

#: P 支路的中继器级数。3 太早（门控在 a 稳定前评估），7 以上又会因为
#: 延迟过长出现第二轮误响；4-6 都验证过，取 5 留余量。
P_DELAY = 5


def _dust(east="none", west="none", north="none", south="none") -> str:
    return (f"minecraft:redstone_wire[east={east},north={north},"
            f"power=0,south={south},west={west}]")


def _bulb(lit: bool) -> str:
    return ("minecraft:waxed_copper_bulb[lit=%s,powered=false]"
            % ("true" if lit else "false"))


def build_choice2(prefix: Sequence[Sequence[Tone]], tone_a: Tone, tone_b: Tone,
                  lamp_lit: bool = False, z0: int = 0,
                  delay: int = P_DELAY) -> Tuple[Dict[Coord, str], Coord]:
    """返回 ``(world, button)``；``lamp_lit`` 是点击前 L1 的状态。

    ``lamp_lit=false`` → 本轮 A 响、B 静；``true`` → A 静、B 响。
    """
    if not prefix:
        raise ValueError("prefix 不能为空")
    world: Dict[Coord, str] = {}
    for index, tones in enumerate(prefix):
        x = -2 * index
        world[(x, 0, z0)] = repeater(1, "west")
        world[(x, -1, z0)] = SUPPORT
        world.update(note_column(x - 1, 0, z0, tones))
    gate_x = -7 - delay
    k = delay

    # 按钮 + 两个互补铜灯（都贴最后音符盒西侧的 P 粉）
    button = (1, 0, z0)
    world[(1, 0, z0)] = "minecraft:stone_button[face=floor,facing=west,powered=false]"
    world[(1, -1, z0)] = SUPPORT
    world[(-4, 0, z0 + 1)] = _bulb(lamp_lit)
    world[(-4, 0, z0 - 1)] = _bulb(not lamp_lit)
    world[(-4, 0, z0 + 2)] = comparator("north")   # C1 → 南
    world[(-4, 0, z0 - 2)] = comparator("south")   # C2 → 北

    # P 粉（四向连接：南北两侧要点亮铜灯）
    world[(-4, 0, z0)] = _dust(east="side", west="side",
                               north="side", south="side")
    # A 支：粉 (-5, -6) + k 级中继器 → 门控
    world[(-5, 0, z0)] = _dust(east="side", west="side", south="side")
    world[(-6, 0, z0)] = _dust(east="side", west="side", south="side")
    for i in range(k):
        world[(-7 - i, 0, z0)] = repeater(1, "west")
    # B 支：从 (-6,z0) 向南三格，再 k 级中继器（z0-3，避免与 A 链并排锁定）
    world[(-6, 0, z0 - 1)] = _dust(north="side", south="side")
    world[(-6, 0, z0 - 2)] = _dust(north="side", south="side")
    world[(-6, 0, z0 - 3)] = _dust(north="side", west="side")
    for i in range(k):
        world[(-7 - i, 0, z0 - 3)] = repeater(1, "west")
    world[(gate_x + 1, 0, z0 - 3)] = _dust(east="side")

    # a1 总线（z0+3）→ 竖到 (gate-2, z0+1)
    for x in range(-4, gate_x - 3, -1):
        world[(x, 0, z0 + 3)] = _dust(east="side", west="side")
    world[(gate_x - 2, 0, z0 + 3)] = _dust(east="side", south="side")
    world[(gate_x - 2, 0, z0 + 2)] = _dust(north="side", south="side")
    world[(gate_x - 2, 0, z0 + 1)] = _dust(north="none", south="side")
    # a2 总线（z0-4）→ 竖到 (gate-2, z0-2)
    world[(-4, 0, z0 - 3)] = _dust(west="side")            # C2 输出格
    world[(-4, 0, z0 - 4)] = _dust(north="side", west="side")
    for x in range(-5, gate_x - 3, -1):
        world[(x, 0, z0 - 4)] = _dust(east="side", west="side")
    world[(gate_x - 2, 0, z0 - 4)] = _dust(east="side", north="side")
    world[(gate_x - 2, 0, z0 - 3)] = _dust(north="side", south="side")
    world[(gate_x - 2, 0, z0 - 2)] = _dust(north="side", south="side")

    # 门控：A 在 z0（侧格 z0+1），B 在 z0-3（侧格 z0-2）
    for gate_z, side_z, tone in ((z0, z0 + 1, tone_a),
                                 (z0 - 3, z0 - 2, tone_b)):
        world[(gate_x, 0, gate_z)] = comparator("east", mode="subtract")
        world[(gate_x, -1, gate_z)] = SUPPORT
        world[(gate_x - 1, 0, gate_z)] = note_block(
            (tone[0], tone[1], 100, 100), None)
        world[(gate_x - 1, 0, side_z)] = repeater(1, "east")
        world[(gate_x, -1, side_z)] = SUPPORT
        world[(gate_x, 0, side_z)] = _dust(north="side", south="side")

    _supports(world)
    return world, button


def _supports(world: Dict[Coord, str]) -> None:
    comps = {"minecraft:redstone_wire", "minecraft:repeater",
             "minecraft:comparator", "minecraft:stone_button"}
    for (x, y, z), block in list(world.items()):
        if block.split("[", 1)[0] in comps and (x, y - 1, z) not in world:
            world[(x, y - 1, z)] = SUPPORT
