"""模拟器共用的类型、方向常量与方块语义判断。

本模块只依赖标准库，是 ``redstone_sim`` 独立子项目的最底层。
乐器映射与主项目生成器保持一致；两侧由主项目的
``tests/test_simulator_project.py`` 做一致性校验。

导体判定遵循 AGNETS.md §4：

* **明确导体**：音符盒、红石灯、发射器/投掷器、合成器、命令方块、标靶、
  探测铁轨/动力铁轨/激活铁轨、避雷针、TNT 等；
* **明确非导体**：玻璃、台阶、楼梯、栅栏、墙、树叶、冰、红石元件、
  活塞、铜灯、漏斗、幽匿感测体、门/活板门、陷阱箱、阳光探测器等；
* **不认识的方块默认按可充能实心方块处理**（用户要求），因此非导体名单
  必须显式覆盖已知的非导体与非完整形状。
"""

from typing import Tuple

Coord = Tuple[int, int, int]
Vector = Tuple[int, int, int]

FACING_VECTORS = {
    "east": (1, 0, 0),
    "west": (-1, 0, 0),
    "south": (0, 0, 1),
    "north": (0, 0, -1),
    "up": (0, 1, 0),
    "down": (0, -1, 0),
}
OPPOSITE = {
    "east": "west", "west": "east",
    "south": "north", "north": "south",
    "up": "down", "down": "up",
}
NEIGHBORS = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))
HORIZONTAL = ((1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1))
# 强充能方块能给哪些方向的红石粉供电（从粉格指向方块）：
# 水平四向 + 正上方（粉在方块上）+ 正下方（粉在方块下）。AGNETS §2/§5。
DUST_POWER_DIRS = ((1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1),
                   (0, -1, 0), (0, 1, 0))

# NBS 乐器 id → 音符盒下方方块。
# 这是模拟器与主项目之间唯一共享的静态数据；复制一份以保证子项目可独立安装。
INSTRUMENT_BLOCK_MAP = {
    0: "minecraft:dirt",
    1: "minecraft:oak_planks",
    2: "minecraft:stone",
    3: "minecraft:sand",
    4: "minecraft:glass",
    5: "minecraft:white_wool",
    6: "minecraft:clay",
    7: "minecraft:gold_block",
    8: "minecraft:packed_ice",
    9: "minecraft:bone_block",
    10: "minecraft:iron_block",
    11: "minecraft:soul_sand",
    12: "minecraft:pumpkin",
    13: "minecraft:emerald_block",
    14: "minecraft:hay_block",
    15: "minecraft:glowstone",
    16: "minecraft:copper_block",
    17: "minecraft:exposed_copper",
    18: "minecraft:weathered_copper",
    19: "minecraft:oxidized_copper",
    20: "minecraft:waxed_copper_block",
    21: "minecraft:waxed_exposed_copper",
    22: "minecraft:waxed_weathered_copper",
    23: "minecraft:waxed_oxidized_copper",
}
REVERSE_INSTRUMENT = {value: key for key, value in INSTRUMENT_BLOCK_MAP.items()}

# Minecraft 音符盒 instrument 名称 → NBS 乐器 id。
# NBS 的顺序是 Piano, Double Bass, Bass Drum, Snare, Click, Guitar,
# Flute, Bell, Chime, Xylophone, Iron Xylophone, Cow Bell, Didgeridoo,
# Bit, Banjo, Pling；与 INSTRUMENT_BLOCK_MAP 一一对应。
NOTE_INSTRUMENT_IDS = {
    "harp": 0,
    "bass": 1,
    "basedrum": 2,
    "snare": 3,
    "hat": 4,
    "guitar": 5,
    "flute": 6,
    "bell": 7,
    "chime": 8,
    "xylophone": 9,
    "iron_xylophone": 10,
    "cow_bell": 11,
    "didgeridoo": 12,
    "bit": 13,
    "banjo": 14,
    "pling": 15,
    "trumpet": 16,
    "trumpet_exposed": 17,
    "trumpet_weathered": 18,
    "trumpet_oxidized": 19,
    "trumpet_waxed": 20,
    "trumpet_waxed_exposed": 21,
    "trumpet_waxed_weathered": 22,
    "trumpet_waxed_oxidized": 23,
}

# 没有垫底方块就会掉落的元件（中继器在游戏里也必须有支撑，由悬空检查覆盖）
FLOATING_IDS = {"redstone_wire"}

# ── 导体判定（AGNETS §4）────────────────────────────────────
# 先查明确导体，保证 TNT / 铁轨等不会被下面的形状后缀误伤。
_CONDUCTOR_IDS = {
    # 机械/功能方块：AGNETS 明确列为导体
    "note_block", "redstone_lamp", "dispenser", "dropper", "crafter",
    "command_block", "chain_command_block", "repeating_command_block",
    "target", "lightning_rod", "tnt",
    "detector_rail", "powered_rail", "activator_rail",
}

_NON_CONDUCTOR_IDS = {
    # 空气与流体
    "air", "cave_air", "void_air", "water", "lava",
    # 红石元件（本身不是导体）
    "redstone_wire", "repeater", "comparator",
    "redstone_torch", "redstone_wall_torch", "lever",
    "tripwire_hook", "tripwire", "observer",
    "piston", "sticky_piston", "moving_piston", "piston_head",
    "hopper", "rail",
    # AGNETS 明确的非导体
    "glass", "glowstone", "sea_lantern", "ice", "packed_ice", "blue_ice",
    "frosted_ice", "slime_block", "honey_block",
    "copper_bulb", "waxed_copper_bulb",
    "exposed_copper_bulb", "weathered_copper_bulb", "oxidized_copper_bulb",
    "waxed_exposed_copper_bulb", "waxed_weathered_copper_bulb",
    "waxed_oxidized_copper_bulb",
    "daylight_detector", "trapped_chest",
    "sculk_sensor", "calibrated_sculk_sensor", "sculk_shrieker",
    # 非完整形状 / 不能充能的常见方块
    "iron_bars", "chain", "conduit", "sea_pickle", "cake", "flower_pot",
    "brewing_stand", "lectern", "campfire", "soul_campfire",
    "ladder", "scaffolding", "cobweb", "lily_pad", "nether_wart", "cocoa",
    "sugar_cane", "bamboo", "cactus", "snow", "mud",
    "end_rod", "torch", "soul_torch", "redstone_torch",
    "vine", "glow_lichen", "hanging_roots", "big_dripleaf", "small_dripleaf",
    "kelp", "kelp_plant", "seagrass", "tall_seagrass",
    "turtle_egg", "frogspawn", "pointed_dripstone", "bell", "grindstone",
    "stonecutter", "decorated_pot",
}

_NON_CONDUCTOR_SUFFIXES = (
    "_glass", "_glass_pane", "_pane", "_leaves", "_slab", "_stairs", "_fence",
    "_fence_gate", "_wall", "_trapdoor", "_door", "_carpet", "_button",
    "_pressure_plate", "_bulb", "_sign", "_banner", "_bed", "_candle",
    "_skull", "_head", "_torch", "_lantern", "_bars", "_chain",
    "_rail",              # 普通铁轨非导体；明确导体已在上方提前返回
    "_crop", "_stem", "_sapling", "_flower", "_mushroom", "_roots",
    "_sprouts", "_cluster", "_bud", "_vines", "_kelp", "_seagrass",
    "_coral_fan", "_coral_wall_fan", "_dripleaf", "_pickle",
)


def is_conductor(block_id: str) -> bool:
    """方块能否被充能。

    不认识的方块默认返回 ``True``（可充能实心方块）；
    已知的非导体与非完整形状返回 ``False``。
    """
    if block_id in _CONDUCTOR_IDS:
        return True
    if block_id in _NON_CONDUCTOR_IDS:
        return False
    if block_id.endswith(_NON_CONDUCTOR_SUFFIXES):
        return False
    return True


# 红石粉会主动连接/被吸引的方块。
# 依据 Minecraft Wiki（Redstone dust → Placement）：
# 粉只连向「电源组件」与「传输组件的连接点」；
# 动力铁轨/激活铁轨属于机械组件，不会让粉拐向自己；
# 探测铁轨是电源组件，会吸引粉。
DUST_ATTRACT_IDS = {
    "redstone_wire", "repeater", "comparator", "redstone_torch",
    "redstone_wall_torch", "lever", "redstone_block", "target",
    "detector_rail", "tripwire_hook",
    # 电源组件（Wiki: Redstone dust → Placement）也会让粉拐向自己。
    "daylight_detector", "sculk_sensor", "calibrated_sculk_sensor",
    "trapped_chest",
}


def attracts_dust(block_id: str) -> bool:
    """该方块是否会让相邻红石粉把端点指向它。"""
    return (block_id in DUST_ATTRACT_IDS
            or block_id.endswith("_button")
            or block_id.endswith("_pressure_plate"))


def dust_connects_to(block: dict, dust_cell: Coord,
                     block_cell: Coord) -> bool:
    """相邻方块是否会占用红石粉的端点（方向敏感）。

    * 中继器/比较器只有位于其输入轴（后侧或前侧）的粉才连接，
      侧面的粉保持原来的形状；
    * 侦测器只在输出侧吸引粉（Wiki：只从输出侧重定向粉）；
    * 其余电源组件按 :func:`attracts_dust` 处理。
    """
    block_id = block["id"]
    props = block.get("props") or {}
    if block_id in ("repeater", "comparator", "observer"):
        facing = FACING_VECTORS.get(props.get("facing", "north"),
                                    (0, 0, 1))
        back = add(block_cell, facing)
        front = add(block_cell, (-facing[0], -facing[1], -facing[2]))
        if block_id == "observer":
            return dust_cell == front
        return dust_cell in (back, front)
    return attracts_dust(block_id)


def is_redstone_component(block_id: str) -> bool:
    """会与红石粉自动连接、并占用其端点的方块。"""
    return attracts_dust(block_id)


# 机械元件（AGNETS §3.1 / §6.4）：收到方块更新时按五条规则判断激活。
MECHANICAL_IDS = {
    "note_block", "redstone_lamp", "copper_bulb", "piston", "sticky_piston",
    "dispenser", "dropper", "hopper", "crafter", "command_block",
    "chain_command_block", "repeating_command_block", "tnt",
    "powered_rail", "activator_rail", "detector_rail",
    "bell", "dragon_head", "piglin_head", "big_dripleaf",
}


def is_mechanical(block_id: str) -> bool:
    """该方块是否属于“被红石激活后改变状态”的机械元件。"""
    if block_id in MECHANICAL_IDS:
        return True
    return (block_id.endswith("_door") or block_id.endswith("_trapdoor")
            or block_id.endswith("_fence_gate") or block_id.endswith("_bulb"))


# 只有活塞、投掷器、发射器拥有 JE 半连接性（AGNETS §3.1 第 5 条）。
QUASI_CONNECTIVITY_IDS = {"piston", "sticky_piston", "dropper", "dispenser"}


def add(position: Coord, vector: Vector) -> Coord:
    return (position[0] + vector[0], position[1] + vector[1],
            position[2] + vector[2])


def sides(vector: Vector) -> Tuple[Vector, Vector]:
    """与给定水平方向垂直的左右方向。"""
    if vector[0]:
        return (0, 0, 1), (0, 0, -1)
    return (1, 0, 0), (-1, 0, 0)
