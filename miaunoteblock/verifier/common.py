"""验证器共用的类型、常量与方块语义判断。

这个包与原项目代码隔离：只依赖标准库和 ``miaunoteblock`` 的少量只读常量，
不会反向修改生成器的任何状态。生成器与验证器之间唯一的数据契约是
「setblock 命令 + 计划元数据」。
"""

from typing import Tuple

from ..constants import INSTRUMENT_BLOCK_MAP

Coord = Tuple[int, int, int]

FACING_VECTORS = {
    "east": (1, 0, 0),
    "west": (-1, 0, 0),
    "south": (0, 0, 1),
    "north": (0, 0, -1),
    "up": (0, 1, 0),
    "down": (0, -1, 0),
}
NEIGHBORS = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))
HORIZONTAL = ((1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1))
# 强充能方块能给哪些方向的红石粉供电：水平四向 + 正下方的方块（红石粉在它上面）。
# 红石粉在强充能方块「正下方」时拿不到电。
DUST_POWER_DIRS = ((1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1), (0, -1, 0))
REVERSE_INSTRUMENT = {value: key for key, value in INSTRUMENT_BLOCK_MAP.items()}

# 没有垫底方块就会掉落的元件（中继器在游戏里也必须有支撑，由悬空检查覆盖）
FLOATING_IDS = {"redstone_wire"}

_REDSTONE_COMPONENT_IDS = {
    "repeater", "comparator", "redstone_torch", "redstone_wall_torch",
    "lever", "redstone_block", "redstone_wire", "tripwire_hook",
}


def _is_redstone_component(block_id: str) -> bool:
    return (block_id in _REDSTONE_COMPONENT_IDS
            or block_id.endswith("_button")
            or block_id.endswith("_pressure_plate"))
