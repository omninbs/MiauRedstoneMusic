"""复杂红石测试结构：一次覆盖 AGNETS.md 的主要元件与规则。

运行：

    python redstone_sim/tests/test_complex_structure.py

它会：

1. 用命令构建一个多区域红石测试地图；
2. 用模拟器逐 tick 回放并断言每个探针的结果；
3. 保存 ``docs/schem/skill_complex_test.schem`` 供游戏内粘贴；
4. 写出 ``docs/schem/skill_complex_test.md`` 预期对照表。

游戏内验证方式：用 WorldEdit ``//schem load skill_complex_test`` 后粘贴，
结构会自动由红石块启动；音符盒/红石灯/门/活塞/发射器即为观察点。
传感器区域需要玩家射箭、踩压力板、走动或保持白天。
"""

import os
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from simulators.redstone_sim import Simulator, load_schem, world_from_commands  # noqa: E402
from simulators.redstone_sim.dust import position_supports_dust  # noqa: E402
from simulators.redstone_sim.validate import validate_world  # noqa: E402

SCHEM_PATH = os.path.join(ROOT, "docs", "schem", "skill_complex_test.schem")
DOC_PATH = os.path.join(ROOT, "docs", "schem", "skill_complex_test.md")
GAME_SCHEM_DIR = "D:/MC游戏目录/MC/versions/26.2红石音乐/config/worldedit/schematics"


class Builder:
    def __init__(self):
        self.commands = []

    def set(self, x, y, z, block):
        self.commands.append(f"setblock {x} {y} {z} {block}")

    def floor(self, x0, z0, width=22, depth=11):
        self.commands.append(
            f"fill {x0 - 1} 63 {z0 - 1} {x0 + width} 63 {z0 + depth} "
            "minecraft:stone")

    def note(self, x, y, z, pitch):
        # 用泥土垫底，保证乐器是钢琴，音高只由 note= 决定
        self.set(x, y - 1, z, "minecraft:dirt")
        self.set(x, y, z, f"minecraft:note_block[note={pitch}]")


def note_probe(pos, pitch, count=1, tick=None, min_count=None):
    return {"kind": "note", "pos": pos, "pitch": pitch, "count": count,
            "tick": tick, "min_count": min_count}


def lamp_probe(pos, value=True):
    return {"kind": "lamp", "pos": pos, "value": value}


def unit_origin(index):
    return (index % 5) * 30, (index // 5) * 30


# ── 各测试单元 ─────────────────────────────────────────────

def unit_dust_strong(b, x, z):
    b.set(x, 64, z, "minecraft:redstone_block")
    b.set(x + 1, 64, z, "minecraft:repeater[facing=west,delay=1]")
    b.set(x + 2, 64, z, "minecraft:stone")
    b.set(x + 2, 65, z, "minecraft:redstone_wire")
    b.set(x + 3, 65, z, "minecraft:repeater[facing=west,delay=1]")
    b.note(x + 4, 65, z, 0)
    return [note_probe((x + 4, 65, z), 0, tick=4)]


def unit_dust_weak(b, x, z):
    b.set(x, 64, z, "minecraft:redstone_block")
    b.set(x + 1, 64, z, "minecraft:repeater[facing=west,delay=1]")
    b.set(x + 2, 64, z, "minecraft:redstone_wire")
    b.set(x + 3, 64, z, "minecraft:redstone_wire")
    b.set(x + 4, 64, z, "minecraft:stone")
    b.set(x + 4, 65, z, "minecraft:redstone_wire")
    b.set(x + 5, 65, z, "minecraft:repeater[facing=west,delay=1]")
    b.set(x + 6, 65, z, "minecraft:redstone_lamp")
    return [lamp_probe((x + 6, 65, z), False)]


def unit_dust_15(b, x, z):
    b.set(x, 64, z, "minecraft:redstone_block")
    for i in range(1, 16):
        b.set(x + i, 64, z, "minecraft:redstone_wire")
    b.set(x + 16, 64, z, "minecraft:repeater[facing=west,delay=1]")
    b.note(x + 17, 64, z, 2)
    return [note_probe((x + 17, 64, z), 2, tick=2)]


def unit_dust_16(b, x, z):
    b.set(x, 64, z, "minecraft:redstone_block")
    for i in range(1, 17):
        b.set(x + i, 64, z, "minecraft:redstone_wire")
    b.set(x + 17, 64, z, "minecraft:repeater[facing=west,delay=1]")
    b.set(x + 18, 64, z, "minecraft:redstone_lamp")
    return [lamp_probe((x + 18, 64, z), False)]


def unit_dust_corner(b, x, z):
    b.set(x, 64, z, "minecraft:redstone_block")
    b.set(x + 1, 64, z, "minecraft:repeater[facing=west,delay=1]")
    b.set(x + 2, 64, z, "minecraft:redstone_wire")
    b.set(x + 3, 64, z, "minecraft:redstone_wire")
    b.set(x + 3, 64, z + 1, "minecraft:redstone_wire")
    b.note(x + 3, 64, z + 2, 3)
    return [note_probe((x + 3, 64, z + 2), 3, tick=2)]


def unit_dust_pinch(b, x, z):
    # 导体压线：斜向连接断开
    b.set(x, 64, z, "minecraft:redstone_block")
    b.set(x + 1, 64, z, "minecraft:redstone_wire")
    b.set(x + 2, 64, z, "minecraft:stone")
    b.set(x + 2, 65, z, "minecraft:redstone_wire")
    b.set(x + 3, 65, z, "minecraft:repeater[facing=west,delay=1]")
    b.set(x + 4, 65, z, "minecraft:redstone_lamp")
    # 玻璃不压线：斜向连接保留
    b.set(x, 64, z + 3, "minecraft:redstone_block")
    b.set(x + 1, 64, z + 3, "minecraft:redstone_wire")
    b.set(x + 2, 64, z + 3, "minecraft:glass")
    b.set(x + 2, 65, z + 3, "minecraft:redstone_wire")
    b.set(x + 3, 65, z + 3, "minecraft:repeater[facing=west,delay=1]")
    b.set(x + 4, 65, z + 3, "minecraft:redstone_lamp")
    return [lamp_probe((x + 4, 65, z), False),
            lamp_probe((x + 4, 65, z + 3), True)]


def unit_repeater_delays(b, x, z):
    probes = []
    for i, delay in enumerate((1, 2, 3, 4)):
        zz = z + 2 * i
        b.set(x, 64, zz, "minecraft:redstone_block")
        b.set(x + 1, 64, zz,
              f"minecraft:repeater[facing=west,delay={delay}]")
        b.note(x + 2, 64, zz, 4 + i)
        probes.append(note_probe((x + 2, 64, zz), 4 + i, tick=2 * delay))
    return probes


def unit_repeater_lock(b, x, z):
    b.set(x, 64, z, "minecraft:redstone_block")
    b.set(x + 1, 64, z, "minecraft:repeater[facing=west,delay=2]")
    b.set(x + 2, 64, z, "minecraft:redstone_lamp")
    b.set(x + 1, 64, z + 2, "minecraft:redstone_block")
    b.set(x + 1, 64, z + 1, "minecraft:repeater[facing=south,delay=1]")
    return [lamp_probe((x + 2, 64, z), False)]


def unit_comparator_modes(b, x, z):
    b.set(x + 1, 64, z, "minecraft:comparator[facing=east,mode=compare]")
    b.set(x + 2, 64, z, "minecraft:redstone_block")
    b.set(x + 1, 64, z + 1, "minecraft:redstone_block")
    b.set(x, 64, z, "minecraft:redstone_lamp")
    b.set(x + 1, 64, z + 3,
          "minecraft:comparator[facing=east,mode=subtract]")
    b.set(x + 2, 64, z + 3, "minecraft:redstone_block")
    b.set(x + 1, 64, z + 4, "minecraft:redstone_block")
    b.set(x, 64, z + 3, "minecraft:redstone_lamp")
    return [lamp_probe((x, 64, z), True),
            lamp_probe((x, 64, z + 3), False)]


def unit_comparator_chest(b, x, z):
    # 用蛋糕而不是箱子：方块状态会写进 .schem，游戏中也能直接看到
    b.set(x, 64, z, "minecraft:cake[bites=3]")
    b.set(x, 64, z + 1, "minecraft:comparator[facing=north]")
    b.set(x, 64, z + 2, "minecraft:redstone_lamp")
    return [lamp_probe((x, 64, z + 2), True)]


def unit_torch_inverter(b, x, z):
    b.set(x, 64, z, "minecraft:redstone_block")
    b.set(x + 1, 64, z, "minecraft:repeater[facing=west,delay=1]")
    b.set(x + 2, 64, z, "minecraft:stone")
    b.set(x + 2, 65, z, "minecraft:redstone_torch[lit=true]")
    b.set(x + 3, 65, z, "minecraft:redstone_lamp")
    b.set(x + 2, 64, z + 2, "minecraft:stone")
    b.set(x + 2, 65, z + 2, "minecraft:redstone_torch[lit=true]")
    b.set(x + 3, 65, z + 2, "minecraft:redstone_lamp")
    return [lamp_probe((x + 3, 65, z), False),
            lamp_probe((x + 3, 65, z + 2), True)]


def unit_torch_surfaces(b, x, z):
    b.set(x, 64, z, "minecraft:glass")
    b.set(x, 65, z, "minecraft:redstone_torch[lit=true]")
    b.set(x + 1, 65, z, "minecraft:redstone_lamp")
    b.set(x, 64, z + 2, "minecraft:redstone_block")
    b.set(x, 65, z + 2, "minecraft:redstone_torch[lit=true]")
    b.set(x + 1, 65, z + 2, "minecraft:redstone_lamp")
    return [lamp_probe((x + 1, 65, z), True),
            lamp_probe((x + 1, 65, z + 2), False)]


def unit_lamp_weak(b, x, z):
    b.set(x, 64, z, "minecraft:redstone_block")
    b.set(x + 1, 64, z, "minecraft:repeater[facing=west,delay=1]")
    b.set(x + 2, 64, z, "minecraft:redstone_wire")
    b.set(x + 3, 64, z, "minecraft:redstone_wire")
    b.set(x + 4, 64, z, "minecraft:redstone_lamp")
    b.set(x + 5, 64, z, "minecraft:repeater[facing=west,delay=1]")
    b.note(x + 6, 64, z, 5)
    return [lamp_probe((x + 4, 64, z), True),
            note_probe((x + 6, 64, z), 5, tick=4)]


def unit_copper_bulb(b, x, z):
    b.set(x, 64, z, "minecraft:copper_bulb")
    b.set(x + 1, 64, z, "minecraft:redstone_block")
    b.set(x, 64, z + 1, "minecraft:comparator[facing=north]")
    b.set(x, 64, z + 2, "minecraft:redstone_lamp")
    return [lamp_probe((x, 64, z + 2), True),
            {"kind": "bulb", "pos": (x, 64, z), "value": True}]


def unit_observer_clock(b, x, z):
    b.set(x, 64, z, "minecraft:observer[facing=east]")
    b.set(x + 1, 64, z, "minecraft:observer[facing=west]")
    b.set(x + 2, 64, z, "minecraft:repeater[facing=west,delay=1]")
    b.note(x + 3, 64, z, 6)
    return [note_probe((x + 3, 64, z), 6, min_count=2)]


def unit_pistons(b, x, z):
    b.set(x, 64, z, "minecraft:piston[facing=up]")
    b.set(x, 65, z, "minecraft:stone")
    b.set(x, 65, z + 1, "minecraft:redstone_block")
    b.set(x, 64, z + 3, "minecraft:piston[facing=east]")
    b.set(x + 1, 64, z + 3, "minecraft:redstone_block")
    return [{"kind": "piston", "pos": (x, 64, z), "value": True},
            {"kind": "piston", "pos": (x, 64, z + 3), "value": False}]


def unit_dispenser(b, x, z):
    b.set(x, 64, z, "minecraft:redstone_block")
    b.set(x + 1, 64, z, "minecraft:dispenser[facing=east]")
    return [{"kind": "dispense", "pos": (x + 1, 64, z)}]


def unit_door_rail(b, x, z):
    b.set(x, 64, z,
          "minecraft:oak_door[facing=east,half=lower,hinge=left,"
          "open=false,powered=false]")
    b.set(x, 65, z,
          "minecraft:oak_door[facing=east,half=upper,hinge=left,"
          "open=false,powered=false]")
    b.set(x + 1, 64, z, "minecraft:redstone_block")
    b.set(x, 64, z + 2, "minecraft:redstone_block")
    b.set(x + 1, 64, z + 2, "minecraft:powered_rail[powered=false]")
    return [{"kind": "door", "pos": (x, 64, z), "value": True},
            {"kind": "rail", "pos": (x + 1, 64, z + 2), "value": True}]


def unit_sensors(b, x, z):
    b.set(x, 64, z, "minecraft:target")
    b.set(x + 1, 64, z, "minecraft:repeater[facing=west,delay=1]")
    b.note(x + 2, 64, z, 7)

    b.set(x, 64, z + 2,
          "minecraft:stone_pressure_plate[powered=true]")
    b.set(x + 1, 64, z + 2, "minecraft:repeater[facing=west,delay=1]")
    b.note(x + 2, 64, z + 2, 8)

    b.set(x, 64, z + 4,
          "minecraft:daylight_detector[power=0,inverted=false]")
    b.set(x + 1, 64, z + 4, "minecraft:repeater[facing=west,delay=1]")
    b.note(x + 2, 64, z + 4, 9)

    b.set(x, 64, z + 6, "minecraft:sculk_sensor")
    b.set(x + 1, 64, z + 6, "minecraft:redstone_wire")
    b.set(x + 2, 64, z + 6, "minecraft:redstone_wire")
    b.set(x + 3, 64, z + 6, "minecraft:repeater[facing=west,delay=1]")
    b.note(x + 4, 64, z + 6, 10)

    return [note_probe((x + 2, 64, z), 7, tick=2),
            note_probe((x + 2, 64, z + 2), 8, tick=2),
            note_probe((x + 2, 64, z + 4), 9, tick=2),
            note_probe((x + 4, 64, z + 6), 10, tick=2)]


def unit_note_features(b, x, z):
    b.set(x, 64, z, "minecraft:redstone_block")
    b.note(x + 1, 64, z, 11)
    b.set(x + 1, 65, z, "minecraft:stone")

    b.set(x, 64, z + 2, "minecraft:redstone_block")
    b.set(x + 1, 64, z + 2, "minecraft:repeater[facing=west,delay=1]")
    b.note(x + 2, 64, z + 2, 12)
    b.note(x + 2, 64, z + 1, 13)
    b.note(x + 2, 64, z + 3, 14)
    return [note_probe((x + 1, 64, z), 11, count=0),
            note_probe((x + 2, 64, z + 2), 12, tick=2),
            note_probe((x + 2, 64, z + 1), 13, tick=2),
            note_probe((x + 2, 64, z + 3), 14, tick=2)]


UNITS = [
    ("强充能 -> 粉 -> 中继器", unit_dust_strong),
    ("弱充能方块不能给粉供电", unit_dust_weak),
    ("粉第 15 格仍有信号", unit_dust_15),
    ("粉第 16 格断链", unit_dust_16),
    ("L 形粉端点指向音符盒", unit_dust_corner),
    ("斜爬压线（导体/玻璃）", unit_dust_pinch),
    ("中继器 1-4 rt 延迟", unit_repeater_delays),
    ("中继器侧面锁存", unit_repeater_lock),
    ("比较器比较/作差", unit_comparator_modes),
    ("比较器读蛋糕装载度", unit_comparator_chest),
    ("火把非门", unit_torch_inverter),
    ("火把在玻璃/红石块上", unit_torch_surfaces),
    ("弱充能灯供电与点亮", unit_lamp_weak),
    ("铜灯持续通电只翻一次", unit_copper_bulb),
    ("侦测器对脸时钟", unit_observer_clock),
    ("活塞半连接/面向侧无效", unit_pistons),
    ("发射器", unit_dispenser),
    ("门与动力铁轨", unit_door_rail),
    ("标靶/压力板/阳光/幽匿", unit_sensors),
    ("音符盒闷音与并排三连", unit_note_features),
]


def build_structure():
    b = Builder()
    probes = []
    layout = []
    for index, (name, builder) in enumerate(UNITS):
        x, z = unit_origin(index)
        b.floor(x, z)
        item_probes = builder(b, x, z)
        probes.extend(item_probes)
        layout.append((name, index, x, z))
    return b.commands, probes, layout


def run_simulation(world, tick_inputs=None):
    inputs = {
        # 标靶/阳光/幽匿需要外部输入；压力板使用自身 powered=true
        # 坐标在 unit_sensors 中固定：x=120, z=90（第 19 个单元）
    }
    # 单元索引 18 -> 第 4 行第 4 列：x=120, z=90
    sensor_x, sensor_z = unit_origin(18)
    inputs[(sensor_x, 64, sensor_z)] = {"power": 15}
    inputs[(sensor_x, 64, sensor_z + 4)] = {"light": 15}
    inputs[(sensor_x, 64, sensor_z + 6)] = {"vibration_distance": 4}
    # 侦测器时钟需要一个初始状态变化来启动（单元索引 14 -> x=90, z=60）
    clock_x, clock_z = unit_origin(14)
    tick_inputs = dict(tick_inputs or {})
    tick_inputs.setdefault(1, {})
    tick_inputs[1][(clock_x + 1, 64, clock_z)] = 15
    tick_inputs.setdefault(2, {})
    tick_inputs[2][(clock_x + 1, 64, clock_z)] = 0
    simulator = Simulator(world, inputs=inputs)
    return simulator.run([], max_ticks=48, tick_inputs=tick_inputs)


def assert_probes(probes, result):
    events_by_pos = defaultdict(list)
    for event in result["events"]:
        events_by_pos[tuple(event["pos"])].append(event)
    mech = result["final_mechanicals"]

    for probe in probes:
        kind = probe["kind"]
        pos = tuple(probe["pos"])
        if kind == "note":
            got = events_by_pos.get(pos, [])
            if probe.get("min_count") is not None:
                assert len(got) >= probe["min_count"], (
                    f"音符 {pos} 事件不足：{len(got)} < {probe['min_count']}")
            else:
                assert len(got) == probe["count"], (
                    f"音符 {pos} 事件数 {len(got)} != {probe['count']}")
            if got and probe.get("pitch") is not None:
                assert all(event["pitch"] == probe["pitch"]
                           for event in got), f"音符 {pos} 音高不符"
            if probe.get("tick") is not None:
                assert all(event["game_tick"] == probe["tick"]
                           for event in got), (
                    f"音符 {pos} 时序 {[e['game_tick'] for e in got]} "
                    f"!= {probe['tick']}")
        elif kind == "lamp":
            value = mech["lamps"].get(pos, False)
            assert value is probe["value"], f"红石灯 {pos} 状态 {value}"
        elif kind == "bulb":
            value = result["final_bulbs"].get(pos, False)
            assert value is probe["value"], f"铜灯 {pos} 状态 {value}"
        elif kind == "piston":
            value = mech["pistons"].get(pos, False)
            assert value is probe["value"], f"活塞 {pos} 状态 {value}"
        elif kind == "door":
            value = mech["doors"].get(pos, False)
            assert value is probe["value"], f"门 {pos} 状态 {value}"
        elif kind == "rail":
            value = mech["rails"].get(pos, False)
            assert value is probe["value"], f"铁轨 {pos} 状态 {value}"
        elif kind == "dispense":
            assert any(item["kind"] == "dispense"
                       and tuple(item["pos"]) == pos
                       for item in result["mechanical_events"]), (
                f"发射器 {pos} 没有发射事件")


def _probe_text(probe):
    kind = probe["kind"]
    pos = tuple(probe["pos"])
    if kind == "note":
        if probe.get("min_count") is not None:
            return f"音符 {pos}：至少响 {probe['min_count']} 次"
        if probe["count"] == 0:
            return f"音符 {pos}：必须不响"
        tick = f"，第 {probe['tick']} gt" if probe.get("tick") is not None else ""
        return f"音符 {pos}：响 {probe['count']} 次{tick}，音高 {probe['pitch']}"
    if kind == "lamp":
        return f"红石灯 {pos}：{'亮' if probe['value'] else '灭'}"
    if kind == "bulb":
        return f"铜灯 {pos}：{'亮' if probe['value'] else '灭'}"
    if kind == "piston":
        return f"活塞 {pos}：{'伸出' if probe['value'] else '不伸出'}"
    if kind == "door":
        return f"门 {pos}：{'打开' if probe['value'] else '关闭'}"
    if kind == "rail":
        return f"铁轨 {pos}：{'激活' if probe['value'] else '未激活'}"
    if kind == "dispense":
        return f"发射器 {pos}：发射一次"
    return f"{kind} {pos}"


def write_expected_doc(layout, probes):
    os.makedirs(os.path.dirname(DOC_PATH), exist_ok=True)
    lines = [
        "# skill_complex_test.schem 游戏内预期",
        "",
        "粘贴后结构自动由红石块启动。每个单元间距 30 格，互不串线。",
        "坐标是结构内相对坐标；建议把结构最低层粘贴到 Y=63。",
        "目标：Minecraft Java 26.2（DataVersion=4903）。",
        "",
        "| # | 单元 | 原点 (x,z) |",
        "| :-- | :-- | :-- |",
    ]
    for name, index, x, z in layout:
        lines.append(f"| {index + 1} | {name} | ({x}, {z}) |")
    lines += [
        "",
        "## 逐探针预期",
        "",
        "| 探针 | 预期 |",
        "| :-- | :-- |",
    ]
    for probe in probes:
        lines.append(f"| `{probe['kind']}` | {_probe_text(probe)} |")
    lines += [
        "",
        "## 需要玩家交互的单元",
        "",
        "* 标靶：用箭/三叉戟射中靶心。",
        "* 压力板：站上去（结构里已设为 powered=true，可直接看到输出）。",
        "* 阳光探测器：白天/室外。",
        "* 幽匿感测体：在旁边走动或放置方块。",
        "* 侦测器时钟：粘贴后应立即开始脉冲；如不动，右键附近方块触发一次更新。",
        "* 门/动力铁轨：红石块会自动打开门；矿车放到动力铁轨上可观察加速。",
        "",
        "模拟器逐单元断言见 `redstone_sim/tests/test_complex_structure.py`。",
    ]
    with open(DOC_PATH, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def _assert_supports(world, label):
    errors = validate_world(world)
    assert not errors, f"{label}: 非法方块状态 {errors[:5]}"
    for position, block in world.items():
        if block["id"] == "redstone_wire":
            assert position_supports_dust(world, position), (
                f"{label}: 红石粉 {position} 缺少支撑")


def main():
    commands, probes, layout = build_structure()
    world = world_from_commands(commands)
    _assert_supports(world, "commands")
    result = run_simulation(world)
    assert_probes(probes, result)
    print(f"模拟器断言通过：{len(probes)} 个探针，{len(commands)} 条方块命令")

    os.makedirs(os.path.dirname(SCHEM_PATH), exist_ok=True)
    from miaunoteblock.generation import generate_schematic_from_commands
    saved = generate_schematic_from_commands(commands, SCHEM_PATH)
    assert saved, "schem 保存失败"
    print(f"已保存：{SCHEM_PATH}")

    import nbtlib
    version = int(nbtlib.load(SCHEM_PATH)["DataVersion"])
    assert version == 4903, f"DataVersion 不是 26.2：{version}"
    loaded = load_schem(SCHEM_PATH)
    _assert_supports(loaded, "schem")
    reloaded = run_simulation(loaded)
    assert_probes(probes, reloaded)
    print("schem 回读后的模拟结果一致")

    write_expected_doc(layout, probes)
    print(f"预期对照表：{DOC_PATH}")
    if os.path.isdir(GAME_SCHEM_DIR):
        import shutil
        for source in (SCHEM_PATH, DOC_PATH):
            shutil.copyfile(source, os.path.join(
                GAME_SCHEM_DIR, os.path.basename(source)))
        print(f"已同步到游戏目录：{GAME_SCHEM_DIR}")


if __name__ == "__main__":
    main()
