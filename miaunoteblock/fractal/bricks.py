"""方块状态构造：与 ``nbs-fractal`` 的 ``layout/blocks.rs`` 一一对应。

这里只做字符串拼接，不依赖 mcschematic；坐标与朝向的语义沿用项目约定：

- 中继器 ``facing`` 属性记录的是**输入侧**，输出方向 = ``-facing``；
- 红石粉的 ``north/south/east/west`` 取 ``none/side/up``；
- 铜灯用氧化铜灯（不影响红石逻辑），``powered`` 恒为 true（被激活时点亮）。
"""

from __future__ import annotations

from typing import Dict, Optional

from ..constants import INSTRUMENT_BLOCK_MAP

# NBS 乐器编号 → 音符盒 instrument 属性
INSTRUMENT_PROPERTY: Dict[int, str] = {
    0: "harp",
    1: "bass",
    2: "basedrum",
    3: "snare",
    4: "hat",
    5: "guitar",
    6: "flute",
    7: "bell",
    8: "chime",
    9: "xylophone",
    10: "iron_xylophone",
    11: "cow_bell",
    12: "didgeridoo",
    13: "bit",
    14: "banjo",
    15: "pling",
    16: "trumpet",
    17: "trumpet_exposed",
    18: "trumpet_weathered",
    19: "trumpet_oxidized",
}

# 需要 axis=y 的乐器底座（干草块 / 骨块是原木类方块）
AXIS_Y_BASES = {"minecraft:hay_block", "minecraft:bone_block"}

FACING_OPPOSITE = {
    "east": "west",
    "west": "east",
    "north": "south",
    "south": "north",
}


def key_to_note(key: int) -> int:
    """NBS 音高 → 音符盒 0–24 音阶（超出音域时按八度折叠）。"""
    return (int(key) - 33) % 25


def playable_instrument(instrument: int) -> bool:
    """只有原版 0–19 号乐器能落到音符盒音色上。"""
    return 0 <= int(instrument) <= 19


def note_block(tone: Optional[tuple], fallback: Optional[str]) -> Optional[str]:
    """音符盒；``tone`` 为 ``(instrument, key, velocity, panning)`` 的元组或 None。"""
    if tone is None:
        return fallback
    instrument, key = tone[0], tone[1]
    prop = INSTRUMENT_PROPERTY.get(int(instrument), "harp")
    return (f"minecraft:note_block[instrument={prop},"
            f"note={key_to_note(key)},powered=false]")


def instrument_block(tone: Optional[tuple], fallback: Optional[str]) -> Optional[str]:
    """音符盒底座；None 表示空气（悬空音符盒）。"""
    if tone is None:
        return fallback
    if int(tone[0]) == 0:
        # 钢琴（harp）音色由「下方不是乐器方块」决定；悬空即可，
        # 不必再垫一块 dirt，省一个方块/音。
        return fallback
    block = INSTRUMENT_BLOCK_MAP.get(int(tone[0]), "minecraft:stone")
    if block in AXIS_Y_BASES:
        return f"{block}[axis=y]"
    return block


# 参考项目里的命名别名
inst_block = instrument_block


def chain_block() -> str:
    """承载电路的实心垫块。"""
    return "minecraft:smooth_stone"


def repeater(delay: int, toward: str, powered: bool = False,
             locked: bool = False) -> str:
    """中继器：``toward`` 是**输出**方向，属性 facing 取其反向。"""
    return (f"minecraft:repeater[delay={int(delay)},"
            f"facing={FACING_OPPOSITE[toward]},"
            f"locked={'true' if locked else 'false'},"
            f"powered={'true' if powered else 'false'}]")


def comparator(facing: str, mode: str = "compare",
               powered: bool = False) -> str:
    """比较器：``facing`` 是**主输入侧**（后侧），输出方向取反。"""
    return (f"minecraft:comparator[facing={facing},mode={mode},"
            f"powered={'true' if powered else 'false'}]")


def wire_state(west: str, east: str, north: str, south: str,
               power: int) -> str:
    """红石粉的最终稳定状态。"""
    return (f"minecraft:redstone_wire[east={east},north={north},"
            f"power={int(power)},south={south},west={west}]")


def redstone_wire() -> str:
    return wire_state("side", "side", "side", "side", 0)


def redstone_torch(lit: bool, facing: Optional[str] = None,
                   attach: Optional[str] = None) -> str:
    """红石火把；``facing`` 非空时是墙上的火把（附着在 facing 方向）。"""
    if facing is None:
        return f"minecraft:redstone_torch[lit={'true' if lit else 'false'}]"
    return (f"minecraft:redstone_wall_torch[facing={facing},"
            f"lit={'true' if lit else 'false'}]")


def copper_bulb(lit: bool) -> str:
    """氧化铜灯：``lit`` 是输出状态，``powered`` 表示当前是否收到信号。"""
    return (f"minecraft:oxidized_copper_bulb[lit={'true' if lit else 'false'},"
            f"powered=true]")


def cut_copper() -> str:
    return "minecraft:oxidized_cut_copper"


def lever(powered: bool = True) -> str:
    return (f"minecraft:lever[face=floor,facing=south,"
            f"powered={'true' if powered else 'false'}]")


def observer(facing: str) -> str:
    """侦测器：``facing`` 是侦测面朝向（输出面在其反向）。"""
    return f"minecraft:observer[facing={facing},powered=false]"


def redstone_block() -> str:
    return "minecraft:redstone_block"


def air() -> Optional[str]:
    return None
