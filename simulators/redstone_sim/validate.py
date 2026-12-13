"""方块状态合法性校验。

模拟器允许“不认识的方块默认可充能”，但**已知方块**如果带了不存在的
属性（例如 ``redstone_wire[dot=true]``），游戏里会拒绝该方块状态。
``.schem`` 保存前/测试中应调用 :func:`validate_world` 提前发现这类错误。
"""

from typing import Dict, Iterable, List

Coord = tuple

# 已知方块的合法属性集合；未知方块不在此校验（按可充能实心方块处理）。
_ALLOWED_PROPS = {
    "redstone_wire": {"power", "north", "east", "south", "west"},
    "repeater": {"facing", "delay", "locked", "powered"},
    "comparator": {"facing", "mode", "powered"},
    "redstone_torch": {"lit"},
    "redstone_wall_torch": {"facing", "lit"},
    "observer": {"facing", "powered"},
    "piston": {"facing", "extended"},
    "sticky_piston": {"facing", "extended"},
    "dispenser": {"facing", "triggered"},
    "dropper": {"facing", "triggered"},
    "hopper": {"enabled", "facing"},
    "copper_bulb": {"lit", "powered"},
    "daylight_detector": {"inverted", "power"},
    "sculk_sensor": {"power", "sculk_sensor_phase", "waterlogged"},
    "calibrated_sculk_sensor": {"power", "sculk_sensor_phase",
                                "waterlogged", "facing"},
    "target": {"power"},
    "stone_pressure_plate": {"powered"},
    "oak_pressure_plate": {"powered"},
    "tripwire_hook": {"attached", "facing", "powered"},
    "trapped_chest": {"facing", "type", "waterlogged"},
    "chest": {"facing", "type", "waterlogged"},
    "lectern": {"facing", "has_book", "powered"},
    "powered_rail": {"powered", "shape", "waterlogged"},
    "activator_rail": {"powered", "shape", "waterlogged"},
    "detector_rail": {"powered", "shape", "waterlogged"},
    "note_block": {"instrument", "note", "powered"},
    "redstone_lamp": {"lit"},
    "redstone_block": set(),
    "cake": {"bites"},
    "oak_door": {"facing", "half", "hinge", "open", "powered"},
    "glass": set(),
    "stone": set(),
    "dirt": set(),
    "oak_planks": set(),
    "iron_bars": {"east", "north", "south", "west", "waterlogged"},
    "oak_fence": {"east", "north", "south", "west", "waterlogged"},
    "oak_slab": {"type", "waterlogged"},
    "stone_stairs": {"facing", "half", "shape", "waterlogged"},
    "oak_leaves": {"distance", "persistent", "waterlogged"},
}

_BOOL_PROPS = {"lit", "locked", "powered", "extended", "inverted", "open",
               "waterlogged", "attached", "has_book", "persistent",
               "triggered", "enabled"}
_FACING = {"north", "south", "east", "west", "up", "down"}


def validate_block(block: Dict) -> List[str]:
    """检查一个已知方块的状态属性；未知方块直接放行。"""
    block_id = block["id"]
    allowed = _ALLOWED_PROPS.get(block_id)
    if allowed is None:
        return []
    errors: List[str] = []
    props = block.get("props") or {}
    for key, value in props.items():
        if key not in allowed:
            errors.append(f"{block_id} 不支持属性 {key}={value}")
    for key, value in props.items():
        if key in _BOOL_PROPS and value not in ("true", "false"):
            errors.append(f"{block_id} 属性 {key} 必须是 true/false")
        if key == "facing" and value not in _FACING:
            errors.append(f"{block_id} facing 非法：{value}")
        if block_id in ("repeater",) and key == "delay":
            if value not in ("1", "2", "3", "4"):
                errors.append(f"repeater delay 非法：{value}")
        if block_id == "comparator" and key == "mode":
            if value not in ("compare", "subtract"):
                errors.append(f"comparator mode 非法：{value}")
        if block_id == "note_block" and key == "note":
            try:
                if not 0 <= int(value) <= 24:
                    errors.append(f"note_block note 越界：{value}")
            except ValueError:
                errors.append(f"note_block note 非整数：{value}")
        if block_id == "cake" and key == "bites":
            try:
                if not 0 <= int(value) <= 6:
                    errors.append(f"cake bites 越界：{value}")
            except ValueError:
                errors.append(f"cake bites 非整数：{value}")
    return errors


def validate_world(world: Dict[Coord, Dict]) -> List[str]:
    """返回世界中所有非法方块状态的描述。"""
    errors: List[str] = []
    for position, block in world.items():
        for message in validate_block(block):
            errors.append(f"{position}: {message}")
    return errors
