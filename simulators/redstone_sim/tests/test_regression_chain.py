"""紧凑串行门禁链：只有所有红石规则都正确，末尾红石灯才亮。

运行：

    python redstone_sim/tests/test_regression_chain.py

与 ``test_compact_chain.py`` 相比，这条链额外加入本轮修复的形状门禁：

* 粉侧面放中继器不应让粉拐弯（门禁 A）；
* 侦测器背面/侧面不应吸引粉（门禁 A）；
* 动力铁轨不应吸引粉（门禁 B；探测铁轨作为对照会让链断）。

结构保存到游戏 WorldEdit 目录，同时保留 ``docs/schem`` 副本。
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from simulators.redstone_sim import Simulator, load_schem, world_from_commands  # noqa: E402
from simulators.redstone_sim.dust import position_supports_dust  # noqa: E402
from simulators.redstone_sim.validate import validate_world  # noqa: E402

Y = 64
Z = 0
NAME = "sim_regression_chain"
SCHEM_PATH = os.path.join(ROOT, "docs", "schem", NAME + ".schem")
DOC_PATH = os.path.join(ROOT, "docs", "schem", NAME + ".md")
GAME_SCHEM_DIR = (r"D:\MC游戏目录\MC\versions\26.2红石音乐"
                  r"\config\worldedit\schematics")


class Builder:
    def __init__(self):
        self.commands = []

    def set(self, x, y, z, block):
        self.commands.append(f"setblock {x} {y} {z} {block}")

    def boundary(self, x):
        self.set(x, Y, Z, "minecraft:repeater[facing=west,delay=1]")


# ── 模块：返回 (下一个边界 x, 故障命令列表, 描述[, 输出层 Y]) ──

def mod_powder15(b, x):
    b.boundary(x)
    for i in range(1, 16):
        b.set(x + i, Y, Z, "minecraft:redstone_wire")
    b.set(x + 16, Y, Z, "minecraft:repeater[facing=west,delay=1]")
    faults = [f"setblock {x + 8} {Y} {Z} minecraft:air"]
    return x + 17, faults, "15 格红石粉仍能传到中继器"


def mod_endpoint(b, x):
    b.boundary(x)
    b.set(x + 1, Y, Z, "minecraft:redstone_wire")
    b.set(x + 2, Y, Z, "minecraft:redstone_wire")
    b.set(x + 3, Y, Z, "minecraft:stone")
    b.set(x + 4, Y, Z, "minecraft:repeater[facing=west,delay=1]")
    faults = [f"setblock {x + 3} {Y} {Z} minecraft:glass"]
    return x + 5, faults, "粉末端端点弱充能方块，中继器读取"


def mod_shape_a(b, x):
    """粉末端侧面放侦测器（面朝粉）与中继器（侧面）：粉必须保持直线。"""
    b.boundary(x)
    for i in range(1, 4):
        b.set(x + i, Y, Z, "minecraft:redstone_wire")
    b.set(x + 4, Y, Z, "minecraft:stone")
    b.set(x + 5, Y, Z, "minecraft:repeater[facing=west,delay=1]")
    # 南侧侦测器：面朝北（朝向粉），输出朝南 -> 按规则不吸引粉
    b.set(x + 3, Y, Z + 1, "minecraft:observer[facing=north]")
    # 北侧中继器：输入/输出轴沿 X，粉在它的侧面 -> 不吸引粉
    b.set(x + 3, Y, Z - 1, "minecraft:repeater[facing=east,delay=1]")
    faults = [
        # 输出侧朝向粉 -> 应该吸引粉，使末端不再指向石头
        f"setblock {x + 3} {Y} {Z + 1} minecraft:observer[facing=south]",
        # 输出侧朝向粉 -> 应该吸引粉
        f"setblock {x + 3} {Y} {Z - 1} "
        "minecraft:repeater[facing=north,delay=1]",
    ]
    return x + 6, faults, "中继器侧面/侦测器背面不吸引粉"


def mod_shape_b(b, x):
    """粉末端侧面放动力铁轨：动力铁轨不吸引粉。"""
    b.boundary(x)
    for i in range(1, 4):
        b.set(x + i, Y, Z, "minecraft:redstone_wire")
    b.set(x + 4, Y, Z, "minecraft:stone")
    b.set(x + 5, Y, Z, "minecraft:repeater[facing=west,delay=1]")
    b.set(x + 3, Y, Z + 1, "minecraft:powered_rail[powered=false]")
    faults = [
        # 探测铁轨是电源组件，会吸引粉 -> 作为对照应让链断
        f"setblock {x + 3} {Y} {Z + 1} "
        "minecraft:detector_rail[powered=false]",
    ]
    return x + 6, faults, "动力铁轨不吸引粉（探测铁轨吸引，作为对照断链）"


def mod_weak_lamp(b, x):
    b.boundary(x)
    b.set(x + 1, Y, Z, "minecraft:redstone_wire")
    b.set(x + 2, Y, Z, "minecraft:redstone_wire")
    b.set(x + 3, Y, Z, "minecraft:redstone_lamp")
    b.set(x + 4, Y, Z, "minecraft:repeater[facing=west,delay=1]")
    faults = [f"setblock {x + 3} {Y} {Z} minecraft:glass"]
    return x + 5, faults, "弱充能灯仍能给背对它的中继器供能"


def mod_delays(b, x):
    b.boundary(x)
    # 直接相邻才导通；隔一格空气是断的。
    b.set(x + 1, Y, Z, "minecraft:repeater[facing=west,delay=2]")
    b.set(x + 2, Y, Z, "minecraft:repeater[facing=west,delay=3]")
    b.set(x + 3, Y, Z, "minecraft:repeater[facing=west,delay=4]")
    faults = [f"setblock {x + 2} {Y} {Z} "
              "minecraft:repeater[facing=east,delay=3]"]
    return x + 4, faults, "中继器 1/2/3/4 rt 延迟串联"


def mod_compare(b, x):
    b.boundary(x)
    b.set(x + 1, Y, Z, "minecraft:comparator[facing=west,mode=compare]")
    b.set(x + 1, Y, Z + 1, "minecraft:redstone_block")
    faults = [f"setblock {x + 1} {Y} {Z} "
              "minecraft:comparator[facing=west,mode=subtract]"]
    return x + 2, faults, "比较器比较模式 A=15、B=15 -> 15"


def mod_copper_bulb(b, x):
    b.boundary(x)
    b.set(x + 1, Y, Z, "minecraft:redstone_wire")
    b.set(x + 2, Y, Z, "minecraft:copper_bulb[lit=false]")
    b.set(x + 3, Y, Z, "minecraft:comparator[facing=west,mode=compare]")
    faults = [f"setblock {x + 2} {Y} {Z} minecraft:air"]
    return x + 4, faults, "铜灯持续通电后保持亮，比较器读 15"


def mod_strong_above(b, x):
    b.boundary(x)
    b.set(x + 1, Y, Z, "minecraft:stone")
    b.set(x + 1, Y + 1, Z, "minecraft:redstone_wire")
    b.set(x + 2, Y, Z, "minecraft:stone")
    b.set(x + 2, Y + 1, Z, "minecraft:repeater[facing=west,delay=1]")
    b.set(x + 3, Y, Z, "minecraft:stone")
    faults = [f"setblock {x + 1} {Y} {Z} minecraft:glass"]
    return (x + 4, faults,
            "强充能方块正上方的粉有电，输出到末灯", Y + 1)


MODULES = [
    mod_powder15,
    mod_endpoint,
    mod_shape_a,
    mod_shape_b,
    mod_weak_lamp,
    mod_delays,
    mod_compare,
    mod_copper_bulb,
    mod_strong_above,
]


def build():
    b = Builder()
    b.set(0, Y, Z, "minecraft:redstone_block")
    cursor = 1
    lamp_y = Y
    faults = []
    descriptions = []
    for module in MODULES:
        result = module(b, cursor)
        if len(result) == 4:
            cursor, module_faults, description, lamp_y = result
        else:
            cursor, module_faults, description = result
        faults.append((module.__name__, module_faults))
        descriptions.append((module.__name__, description))
    lamp = (cursor - 1, lamp_y, Z)
    b.set(lamp[0], lamp[1], Z, "minecraft:redstone_lamp")

    # 粉的支撑必须先于粉出现。
    supports = []
    pattern = re.compile(
        r"^setblock (-?\d+) (-?\d+) (-?\d+) minecraft:redstone_wire$")
    for command in b.commands:
        match = pattern.match(command)
        if match:
            x, y, z = (int(match.group(1)), int(match.group(2)),
                       int(match.group(3)))
            supports.append(f"setblock {x} {y - 1} {z} minecraft:stone")
    floor = f"fill 0 63 -3 {cursor + 2} 63 3 minecraft:stone"
    b.commands = supports + [floor] + b.commands
    return b.commands, lamp, faults, descriptions


def simulate(commands, world=None):
    world = world or world_from_commands(commands)
    return Simulator(world).run([], max_ticks=180)


def is_lit(result, lamp):
    return result["final_mechanicals"]["lamps"].get(lamp, False)


def _assert_supports(world, label):
    errors = validate_world(world)
    assert not errors, f"{label}: 非法方块状态 {errors[:5]}"
    for position, block in world.items():
        if block["id"] == "redstone_wire":
            assert position_supports_dust(world, position), (
                f"{label}: 红石粉 {position} 缺少支撑")


def write_doc(descriptions, faults, lamp):
    os.makedirs(os.path.dirname(DOC_PATH), exist_ok=True)
    lines = [
        "# sim_regression_chain.schem",
        "",
        "串行门禁链：红石块 -> 各规则模块 -> 末尾红石灯。",
        "任何模块错误，末尾灯都会灭。主层 Y=64，强充能模块输出在 Y=65。",
        "目标：Minecraft Java 26.2（DataVersion=4903）。",
        "结构原点（最低角）为 (0,63,-3)；粘贴后由红石块自动启动。",
        "下表与末尾灯坐标均为构建坐标；相对 schem 原点的偏移是 "
        "(x, y-63, z+3)。",
        "",
        "| 顺序 | 模块 | 验证内容 |",
        "| :-- | :-- | :-- |",
    ]
    for index, (name, description) in enumerate(descriptions, 1):
        lines.append(f"| {index} | `{name}` | {description} |")
    lines += [
        "",
        f"末尾红石灯：`{lamp}`",
        "",
        "## 故障注入（测试会自动验证灯灭）",
        "",
        "| 模块 | 注入的故障 |",
        "| :-- | :-- |",
    ]
    for name, commands in faults:
        lines.append(f"| `{name}` | `{' ; '.join(commands)}` |")
    lines += [
        "",
        "## 游戏内观察",
        "",
        "1. 粘贴后末尾灯应立即亮起并保持。",
        "2. 形状门禁（`mod_shape_a` / `mod_shape_b`）旁的粉应保持直线；"
        "如果把侦测器/中继器/铁轨换成输出侧朝向粉、或换成探测铁轨，"
        "粉会拐弯，末端石头不再被弱充能，灯灭。",
    ]
    with open(DOC_PATH, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def main():
    commands, lamp, faults, descriptions = build()
    world = world_from_commands(commands)
    _assert_supports(world, "commands")
    result = simulate(commands, world)
    assert is_lit(result, lamp), "基础链末尾红石灯未亮"
    print(f"基础链通过：{len(MODULES)} 个模块，末尾灯 {lamp} 亮")

    for name, fault_commands in faults:
        broken = list(commands) + fault_commands
        broken_result = simulate(broken)
        assert not is_lit(broken_result, lamp), (
            f"注入故障后灯仍然亮：{name} / {fault_commands}")
        print(f"  OK  故障 {name} -> 灯灭")

    os.makedirs(os.path.dirname(SCHEM_PATH), exist_ok=True)
    from miaunoteblock.generation import generate_schematic_from_commands
    assert generate_schematic_from_commands(commands, SCHEM_PATH)
    print(f"已保存：{SCHEM_PATH}")
    if os.path.isdir(GAME_SCHEM_DIR):
        game_path = os.path.join(GAME_SCHEM_DIR, NAME + ".schem")
        assert generate_schematic_from_commands(commands, game_path)
        print(f"已保存：{game_path}")

    import nbtlib
    version = int(nbtlib.load(SCHEM_PATH)["DataVersion"])
    assert version == 4903, f"DataVersion 不是 26.2：{version}"
    loaded = load_schem(SCHEM_PATH)
    _assert_supports(loaded, "schem")
    assert is_lit(simulate([], loaded), lamp), "schem 回读后灯不亮"
    print("schem 回读后的模拟结果一致")

    write_doc(descriptions, faults, lamp)
    print(f"说明：{DOC_PATH}")
    if os.path.isdir(GAME_SCHEM_DIR):
        game_doc = os.path.join(GAME_SCHEM_DIR, NAME + ".md")
        with open(DOC_PATH, "r", encoding="utf-8") as src, \
                open(game_doc, "w", encoding="utf-8") as dst:
            dst.write(src.read())
        print(f"游戏目录说明：{game_doc}")


if __name__ == "__main__":
    main()
