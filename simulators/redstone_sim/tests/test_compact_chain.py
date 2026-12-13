"""紧凑“全通过”测试链：只有每个特性都正确，末尾红石灯才亮。

运行：

    python redstone_sim/tests/test_compact_chain.py

结构是一条串行信号链，每个模块把“特性正确”转换成 15 强度信号：
任何模块错误都会让链断，最终红石灯熄灭。测试会对每个模块注入一个
故障，并断言灯确实熄灭，从而验证该模块是必要的。

生成：

* ``docs/schem/skill_chain_test.schem`` —— 可直接粘贴进游戏；
* ``docs/schem/skill_chain_test.md`` —— 模块顺序与故障说明。
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from simulators.redstone_sim import Simulator, load_schem, world_from_commands  # noqa: E402
from simulators.redstone_sim.validate import validate_world  # noqa: E402

Y = 64
Z = 0
SCHEM_PATH = os.path.join(ROOT, "docs", "schem", "skill_chain_test.schem")
DOC_PATH = os.path.join(ROOT, "docs", "schem", "skill_chain_test.md")
GAME_SCHEM_DIR = "D:/MC游戏目录/MC/versions/26.2红石音乐/config/worldedit/schematics"


class Builder:
    def __init__(self):
        self.commands = []

    def set(self, x, y, z, block):
        self.commands.append(f"setblock {x} {y} {z} {block}")

    def boundary(self, x):
        self.set(x, Y, Z, "minecraft:repeater[facing=west,delay=1]")

    def floor(self, x0, x1):
        self.commands.append(
            f"fill {x0} 63 -2 {x1} 63 2 minecraft:stone")



# 每个模块返回 (下一个边界 x, 故障命令列表, 描述)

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
    # 中继器必须直接相邻；隔一格空气不会导通。
    b.set(x + 1, Y, Z, "minecraft:repeater[facing=west,delay=2]")
    b.set(x + 2, Y, Z, "minecraft:repeater[facing=west,delay=3]")
    b.set(x + 3, Y, Z, "minecraft:repeater[facing=west,delay=4]")
    faults = [f"setblock {x + 2} {Y} {Z} "
              "minecraft:repeater[facing=east,delay=3]"]
    return x + 4, faults, "中继器 1/2/3/4 rt 延迟串联"


def mod_compare(b, x):
    b.boundary(x)
    b.set(x + 1, Y, Z,
          "minecraft:comparator[facing=west,mode=compare]")
    b.set(x + 1, Y, Z + 1, "minecraft:redstone_block")
    faults = [f"setblock {x + 1} {Y} {Z} "
              "minecraft:comparator[facing=west,mode=subtract]"]
    return x + 2, faults, "比较器比较模式 A=15、B=15 -> 15"


def mod_copper_bulb(b, x):
    b.boundary(x)
    b.set(x + 1, Y, Z, "minecraft:redstone_wire")
    b.set(x + 2, Y, Z, "minecraft:copper_bulb")
    b.set(x + 3, Y, Z, "minecraft:comparator[facing=west,mode=compare]")
    faults = [f"setblock {x + 2} {Y} {Z} minecraft:air"]
    return x + 4, faults, "铜灯持续通电后保持亮，比较器读 15"


def mod_strong_above(b, x):
    b.boundary(x)
    b.set(x + 1, Y, Z, "minecraft:stone")
    b.set(x + 1, Y + 1, Z, "minecraft:redstone_wire")
    b.set(x + 2, Y, Z, "minecraft:stone")          # 输出中继器支撑
    b.set(x + 2, Y + 1, Z,
          "minecraft:repeater[facing=west,delay=1]")
    b.set(x + 3, Y, Z, "minecraft:stone")          # 末灯支撑
    faults = [f"setblock {x + 1} {Y} {Z} minecraft:glass"]
    return (x + 4, faults,
            "强充能方块正上方的粉有电，输出到末灯", Y + 1)


MODULES = [
    mod_powder15,
    mod_endpoint,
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

    # 先放支撑再放粉：某些粘贴工具会按命令顺序应用方块更新，
    # 粉如果先于垫底方块出现会直接掉落消失。
    supports = []
    pattern = re.compile(
        r"^setblock (-?\d+) (-?\d+) (-?\d+) minecraft:redstone_wire$")
    for command in b.commands:
        match = pattern.match(command)
        if match:
            x, y, z = (int(match.group(1)), int(match.group(2)),
                       int(match.group(3)))
            supports.append(f"setblock {x} {y - 1} {z} minecraft:stone")
    floor = f"fill 0 63 -2 {cursor + 2} 63 2 minecraft:stone"
    b.commands = supports + [floor] + b.commands
    return b.commands, lamp, faults, descriptions


def simulate(commands):
    return Simulator(world_from_commands(commands)).run([], max_ticks=160)


def is_lit(result, lamp):
    return result["final_mechanicals"]["lamps"].get(lamp, False)


def write_doc(descriptions, faults, lamp):
    os.makedirs(os.path.dirname(DOC_PATH), exist_ok=True)
    lines = [
        "# skill_chain_test.schem",
        "",
        "串行“全通过”测试链：红石块 -> 各特性模块 -> 末尾红石灯。",
        "只有所有模块都正确，末尾红石灯才亮。主层 Y=64，强充能模块输出在 Y=65。",
        "目标：Minecraft Java 26.2（DataVersion=4903）。",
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
    with open(DOC_PATH, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def _assert_supports(world, label):
    from simulators.redstone_sim.dust import position_supports_dust
    errors = validate_world(world)
    assert not errors, f"{label}: 非法方块状态 {errors[:5]}"
    for position, block in world.items():
        if block["id"] != "redstone_wire":
            continue
        assert position_supports_dust(world, position), (
            f"{label}: 红石粉 {position} 缺少支撑")


def main():
    commands, lamp, faults, descriptions = build()
    world = world_from_commands(commands)
    _assert_supports(world, "commands")
    result = simulate(commands)
    assert is_lit(result, lamp), "基础链末尾红石灯未亮"
    print(f"基础链通过：{len(MODULES)} 个模块，末尾灯 {lamp} 亮")

    for name, fault_commands in faults:
        broken = list(commands) + fault_commands
        broken_result = simulate(broken)
        assert not is_lit(broken_result, lamp), (
            f"注入故障后灯仍然亮：{name} / {fault_commands}")
        print(f"  OK  故障 {name} -> 灯灭")

    save = None
    os.makedirs(os.path.dirname(SCHEM_PATH), exist_ok=True)
    try:
        from miaunoteblock.generation import generate_schematic_from_commands
        save = generate_schematic_from_commands(commands, SCHEM_PATH)
    except ImportError:
        print("跳过 .schem 保存（缺少 mcschematic）")
    if save:
        import nbtlib
        version = int(nbtlib.load(SCHEM_PATH)["DataVersion"])
        assert version == 4903, f"DataVersion 不是 26.2：{version}"
        loaded = load_schem(SCHEM_PATH)
        _assert_supports(loaded, "schem")
        assert is_lit(simulate_loaded(loaded), lamp), "schem 回读后灯不亮"
        print(f"已保存：{SCHEM_PATH}（支撑/回读验证通过）")

    write_doc(descriptions, faults, lamp)
    print(f"说明：{DOC_PATH}")
    if os.path.isdir(GAME_SCHEM_DIR):
        import shutil
        for source in (SCHEM_PATH, DOC_PATH):
            shutil.copyfile(source, os.path.join(
                GAME_SCHEM_DIR, os.path.basename(source)))
        print(f"已同步到游戏目录：{GAME_SCHEM_DIR}")


def simulate_loaded(world):
    return Simulator(world).run([], max_ticks=160)


if __name__ == "__main__":
    main()
