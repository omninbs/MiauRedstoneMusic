"""紧凑回归测试地图：把本轮的修复点与核心红石规则放在一张小地图里。

运行：

    python redstone_sim/tests/test_regression_map.py

会：

1. 用命令构建一张 61×53 的紧凑测试地图（共享石地板，单元间距 ≥2 格）；
2. 用模拟器逐 tick 回放并断言每个单元；
3. 保存 ``sim_compact_regression.schem`` 到游戏 WorldEdit 目录
   （``D:\\MC游戏目录\\MC\\versions\\26.2红石音乐\\config\\worldedit\\schematics``），
   同时保留一份到 ``docs/schem``；
4. 写同名的 ``.md`` 预期对照表。

地图自动由红石块启动；除传感器区（标靶/压力板/阳光/幽匿）外都不需要
玩家操作。坐标以结构最低角 (0,63,0) 为原点。
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from simulators.redstone_sim import Simulator, load_schem, world_from_commands  # noqa: E402
from simulators.redstone_sim.audit import check_structure  # noqa: E402
from simulators.redstone_sim.dust import position_supports_dust  # noqa: E402
from simulators.redstone_sim.validate import validate_world  # noqa: E402

NAME = "sim_compact_regression"
SCHEM_PATH = os.path.join(ROOT, "docs", "schem", NAME + ".schem")
DOC_PATH = os.path.join(ROOT, "docs", "schem", NAME + ".md")
GAME_SCHEM_DIR = (r"D:\MC游戏目录\MC\versions\26.2红石音乐"
                  r"\config\worldedit\schematics")

Y = 64
FLOOR = (0, 63, 0, 60, 63, 52)


class Builder:
    def __init__(self):
        self.commands = []

    def set(self, x, y, z, block):
        self.commands.append(f"setblock {x} {y} {z} {block}")

    def fill(self, x1, y1, z1, x2, y2, z2, block):
        self.commands.append(f"fill {x1} {y1} {z1} {x2} {y2} {z2} {block}")

    def note(self, x, y, z, pitch):
        # 支撑方块必须在音符盒之前，否则粘贴工具会让音符盒掉落/失去乐器
        self.set(x, y - 1, z, "minecraft:stone")
        self.set(x, y, z, f"minecraft:note_block[note={pitch}]")

    def support(self, x, y, z):
        if y > 63:
            self.set(x, y - 1, z, "minecraft:stone")

    def repeater(self, x, y, z, facing, delay=1):
        self.support(x, y, z)
        self.set(x, y, z,
                 f"minecraft:repeater[facing={facing},delay={delay}]")

    def comparator(self, x, y, z, facing, mode="compare"):
        self.support(x, y, z)
        self.set(x, y, z,
                 f"minecraft:comparator[facing={facing},mode={mode}]")

    def dust(self, x, y, z):
        self.support(x, y, z)
        self.set(x, y, z, "minecraft:redstone_wire")

    def lamp(self, x, y, z):
        self.support(x, y, z)
        self.set(x, y, z, "minecraft:redstone_lamp")


def note_probe(pos, pitch, count=1, tick=None, min_count=None):
    return {"kind": "note", "pos": pos, "pitch": pitch, "count": count,
            "tick": tick, "min_count": min_count}


def lamp_probe(pos, value=True):
    return {"kind": "lamp", "pos": pos, "value": value}


def comparator_probe(pos, value):
    return {"kind": "comparator", "pos": pos, "value": value}


def door_probe(pos, value=True):
    return {"kind": "door", "pos": pos, "value": value}


def bulb_probe(pos, value=True):
    return {"kind": "bulb", "pos": pos, "value": value}


def piston_probe(pos, value=True):
    return {"kind": "piston", "pos": pos, "value": value}


def rail_probe(pos, value=True):
    return {"kind": "rail", "pos": pos, "value": value}


def dispense_probe(pos):
    return {"kind": "dispense", "pos": pos}


# ── 单元 ──────────────────────────────────────────────────

def unit_dust_strong(b, x, z, probes):
    """强充能方块 -> 上方粉 -> 中继器 -> 音符盒。"""
    b.set(x, Y, z, "minecraft:redstone_block")
    b.repeater(x + 1, Y, z, "west")
    b.set(x + 2, Y, z, "minecraft:stone")
    b.dust(x + 2, Y + 1, z)
    b.repeater(x + 3, Y + 1, z, "west")
    b.note(x + 4, Y + 1, z, 0)
    probes.append(note_probe((x + 4, Y + 1, z), 0, tick=4))


def unit_dust_weak(b, x, z, probes):
    """弱充能方块不能给正上方粉供电。"""
    b.set(x, Y, z, "minecraft:redstone_block")
    b.repeater(x + 1, Y, z, "west")
    b.dust(x + 2, Y, z)
    b.dust(x + 3, Y, z)
    b.set(x + 4, Y, z, "minecraft:stone")
    b.dust(x + 4, Y + 1, z)
    b.repeater(x + 5, Y + 1, z, "west")
    b.lamp(x + 6, Y + 1, z)
    probes.append(lamp_probe((x + 6, Y + 1, z), False))


def unit_repeater_side(b, x, z, probes):
    """中继器侧面的粉不拐弯，末端音符盒仍被端点激活。"""
    b.set(x, Y, z, "minecraft:redstone_block")
    b.dust(x + 1, Y, z)
    b.dust(x + 2, Y, z)
    b.repeater(x + 2, Y, z + 1, "east")
    b.note(x + 3, Y, z, 0)
    probes.append(note_probe((x + 3, Y, z), 0, tick=0))


def unit_powered_rail(b, x, z, probes):
    """动力铁轨不吸引粉；作为对照，红石块旁的铁轨应激活。"""
    b.set(x, Y, z, "minecraft:redstone_block")
    b.dust(x + 1, Y, z)
    b.dust(x + 2, Y, z)
    b.set(x + 2, Y, z + 1, "minecraft:powered_rail[powered=false]")
    b.note(x + 3, Y, z, 1)
    b.set(x, Y, z + 2, "minecraft:redstone_block")
    b.set(x + 1, Y, z + 2, "minecraft:powered_rail[powered=false]")
    probes.append(note_probe((x + 3, Y, z), 1, tick=0))
    probes.append(rail_probe((x + 2, Y, z + 1), False))
    probes.append(rail_probe((x + 1, Y, z + 2), True))


def unit_observer_output(b, x, z, probes):
    """侦测器输出侧吸引粉：粉变成 L，东侧音符盒不被端点激活。"""
    b.set(x, Y, z, "minecraft:redstone_block")
    b.dust(x + 1, Y, z)
    b.set(x + 1, Y, z + 1, "minecraft:observer[facing=south]")
    b.note(x + 2, Y, z, 2)
    probes.append(note_probe((x + 2, Y, z), 2, count=0))


def unit_observer_face(b, x, z, probes):
    """侦测器背面/侧面不吸引粉：粉保持直线，东侧音符盒发声。"""
    b.set(x, Y, z, "minecraft:redstone_block")
    b.dust(x + 1, Y, z)
    b.set(x + 1, Y, z + 1, "minecraft:observer[facing=north]")
    b.note(x + 2, Y, z, 3)
    probes.append(note_probe((x + 2, Y, z), 3, tick=0))


def unit_observer_note(b, x, z, probes):
    """侦测器检测音符盒 powered 变化，下游音符盒延迟发声。"""
    b.set(x, Y, z, "minecraft:redstone_block")
    b.note(x + 1, Y, z, 4)
    b.set(x + 2, Y, z, "minecraft:observer[facing=west]")
    b.repeater(x + 3, Y, z, "west")
    b.note(x + 4, Y, z, 5)
    probes.append(note_probe((x + 1, Y, z), 4, tick=0))
    probes.append(note_probe((x + 4, Y, z), 5, tick=4))


def unit_door(b, x, z, probes):
    """门的两半共享开关状态：供下半或上半都能打开整扇门。"""
    for dx in (1, 4):
        b.set(x + dx, Y, z,
              "minecraft:oak_door[facing=east,half=lower,hinge=left,"
              "open=false,powered=false]")
        b.set(x + dx, Y + 1, z,
              "minecraft:oak_door[facing=east,half=upper,hinge=left,"
              "open=false,powered=false]")
    b.set(x, Y, z, "minecraft:redstone_block")
    b.set(x + 5, Y + 1, z, "minecraft:redstone_block")
    for dx in (1, 4):
        probes.append(door_probe((x + dx, Y, z), True))
        probes.append(door_probe((x + dx, Y + 1, z), True))


def unit_cake_direct(b, x, z, probes):
    """蛋糕 -> 未充能石头 -> 比较器：输出 8，10 格粉后中继器不响应。"""
    b.set(x, Y, z, "minecraft:cake[bites=3]")
    b.set(x + 1, Y, z, "minecraft:stone")
    b.comparator(x + 2, Y, z, "west")
    for i in range(3, 13):
        b.dust(x + i, Y, z)
    b.repeater(x + 13, Y, z, "west")
    b.lamp(x + 14, Y, z)
    probes.append(comparator_probe((x + 2, Y, z), 8))
    probes.append(lamp_probe((x + 14, Y, z), False))


def unit_cake_strong(b, x, z, probes):
    """石头被强充能 15 时，隔方块读容器输出 15，10 格粉后仍能点亮灯。"""
    b.set(x, Y, z, "minecraft:cake[bites=3]")
    b.set(x + 1, Y, z, "minecraft:stone")
    b.comparator(x + 2, Y, z, "west")
    for i in range(3, 13):
        b.dust(x + i, Y, z)
    b.repeater(x + 13, Y, z, "west")
    b.lamp(x + 14, Y, z)
    b.repeater(x + 1, Y, z - 1, "north")
    b.set(x + 1, Y, z - 2, "minecraft:redstone_block")
    probes.append(comparator_probe((x + 2, Y, z), 15))
    probes.append(lamp_probe((x + 14, Y, z), True))


def unit_repeater_lock(b, x, z, probes):
    """中继器侧面被另一中继器锁存时，输出保持低。"""
    b.set(x, Y, z, "minecraft:redstone_block")
    b.repeater(x + 1, Y, z, "west", delay=2)
    b.lamp(x + 2, Y, z)
    b.repeater(x + 1, Y, z + 1, "south", delay=1)
    b.set(x + 1, Y, z + 2, "minecraft:redstone_block")
    probes.append(lamp_probe((x + 2, Y, z), False))


def unit_comparator_modes(b, x, z, probes):
    """比较模式 A=B=15 -> 15；作差模式 -> 0。"""
    b.comparator(x + 1, Y, z, "east", "compare")
    b.set(x + 2, Y, z, "minecraft:redstone_block")
    b.set(x + 1, Y, z + 1, "minecraft:redstone_block")
    b.lamp(x, Y, z)
    b.comparator(x + 1, Y, z + 3, "east", "subtract")
    b.set(x + 2, Y, z + 3, "minecraft:redstone_block")
    b.set(x + 1, Y, z + 4, "minecraft:redstone_block")
    b.lamp(x, Y, z + 3)
    probes.append(comparator_probe((x + 1, Y, z), 15))
    probes.append(comparator_probe((x + 1, Y, z + 3), 0))
    probes.append(lamp_probe((x, Y, z), True))
    probes.append(lamp_probe((x, Y, z + 3), False))


def unit_copper_bulb(b, x, z, probes):
    """铜灯持续通电只翻转一次；比较器读亮 15 -> 灯亮。"""
    b.set(x, Y, z, "minecraft:copper_bulb[lit=false]")
    b.set(x + 1, Y, z, "minecraft:redstone_block")
    b.comparator(x, Y, z + 1, "north")
    b.lamp(x, Y, z + 2)
    probes.append(bulb_probe((x, Y, z), True))
    probes.append(lamp_probe((x, Y, z + 2), True))


def unit_torch_surfaces(b, x, z, probes):
    """火把在玻璃上常亮；在红石块上永久熄灭。"""
    b.set(x, Y, z, "minecraft:glass")
    b.set(x, Y + 1, z, "minecraft:redstone_torch[lit=true]")
    b.lamp(x + 1, Y + 1, z)
    b.set(x, Y, z + 2, "minecraft:redstone_block")
    b.set(x, Y + 1, z + 2, "minecraft:redstone_torch[lit=true]")
    b.lamp(x + 1, Y + 1, z + 2)
    probes.append(lamp_probe((x + 1, Y + 1, z), True))
    probes.append(lamp_probe((x + 1, Y + 1, z + 2), False))


def unit_piston(b, x, z, probes):
    """活塞半连接性；面向侧的电源无效。"""
    b.set(x, Y, z, "minecraft:piston[facing=up]")
    b.set(x, Y + 1, z + 1, "minecraft:redstone_block")
    b.set(x + 3, Y, z, "minecraft:piston[facing=east]")
    b.set(x + 4, Y, z, "minecraft:redstone_block")
    probes.append(piston_probe((x, Y, z), True))
    probes.append(piston_probe((x + 3, Y, z), False))


def unit_dispenser_rail(b, x, z, probes):
    """发射器发射一支箭；红石块旁的铁轨激活。"""
    b.set(x, Y, z,
          'minecraft:dispenser[facing=east]{Items:[{Slot:0b,'
          'id:"minecraft:arrow",count:1}]}')
    b.set(x, Y, z + 1, "minecraft:redstone_block")
    b.set(x + 2, Y, z, "minecraft:powered_rail[powered=false]")
    b.set(x + 2, Y, z + 1, "minecraft:redstone_block")
    probes.append(dispense_probe((x, Y, z)))
    probes.append(rail_probe((x + 2, Y, z), True))


def unit_note_chord(b, x, z, probes):
    """中继器强充能中间音符盒，同 tick 激活两侧音符盒。"""
    b.set(x, Y, z, "minecraft:redstone_block")
    b.repeater(x + 1, Y, z, "west")
    b.note(x + 2, Y, z, 6)
    b.note(x + 2, Y, z + 1, 10)
    b.note(x + 2, Y, z - 1, 14)
    for dz in (-1, 0, 1):
        probes.append(note_probe((x + 2, Y, z + dz),
                                 6 if dz == 0 else (10 if dz == 1 else 14),
                                 tick=2))


def unit_storage(b, x, z, probes):
    """比较器读取讲台/唱片机/重生锚/岩浆炼药锅/箱子。"""
    lectern_nbt = (
        'minecraft:lectern[facing=north,has_book=true]'
        '{Book:{id:"minecraft:written_book",count:1,components:{'
        '"minecraft:written_book_content":{pages:[{text:"p1"},{text:"p2"},'
        '{text:"p3"},{text:"p4"},{text:"p5"}],title:"T",author:"A"}}},Page:3}'
    )
    entries = [
        (x, lectern_nbt, 11),
        (x + 4, 'minecraft:jukebox{RecordItem:{id:"minecraft:music_disc_cat",'
                'count:1}}', 2),
        (x + 8, "minecraft:respawn_anchor[charges=3]", 11),
        (x + 12, "minecraft:lava_cauldron", 3),
        (x + 16, 'minecraft:chest[facing=north]{Items:[{Slot:0b,'
                 'id:"minecraft:stone",count:64},{Slot:1b,'
                 'id:"minecraft:stone",count:64}]}', 2),
    ]
    for dx, block, value in entries:
        b.set(dx, Y, z, block)
        b.comparator(dx + 1, Y, z, "west")
        b.lamp(dx + 2, Y, z)
        probes.append(comparator_probe((dx + 1, Y, z), value))
        probes.append(lamp_probe((dx + 2, Y, z), True))


def unit_sensors(b, x, z, probes):
    """标靶/压力板/阳光/幽匿：游戏内需要玩家交互。"""
    # 标靶
    b.set(x, Y, z, "minecraft:target")
    b.repeater(x + 1, Y, z, "west")
    b.lamp(x + 2, Y, z)
    # 压力板
    b.set(x, Y, z + 2, "minecraft:stone_pressure_plate")
    b.repeater(x + 1, Y, z + 2, "west")
    b.lamp(x + 2, Y, z + 2)
    # 阳光探测器
    b.set(x, Y, z + 4, "minecraft:daylight_detector[inverted=false]")
    b.repeater(x + 1, Y, z + 4, "west")
    b.lamp(x + 2, Y, z + 4)
    # 幽匿感测体
    b.set(x, Y, z + 6, "minecraft:sculk_sensor")
    b.dust(x + 1, Y, z + 6)
    b.dust(x + 2, Y, z + 6)
    b.repeater(x + 3, Y, z + 6, "west")
    b.lamp(x + 4, Y, z + 6)
    for dx in (x + 2,):
        probes.append(lamp_probe((dx, Y, z), True))
        probes.append(lamp_probe((dx, Y, z + 2), True))
        probes.append(lamp_probe((dx, Y, z + 4), True))
    probes.append(lamp_probe((x + 4, Y, z + 6), True))


def unit_observer_clock(b, x, z, probes):
    """两个对脸侦测器构成时钟；下游音符盒连续发声。"""
    b.set(x, Y, z, "minecraft:observer[facing=east]")
    b.set(x + 1, Y, z, "minecraft:observer[facing=west]")
    b.repeater(x + 2, Y, z, "west")
    b.note(x + 3, Y, z, 15)
    probes.append(note_probe((x + 3, Y, z), 15, count=0, min_count=3))


def unit_lamp_charging(b, x, z, probes):
    """强充能灯给上方粉供电；弱充能灯不能。"""
    b.set(x, Y, z, "minecraft:redstone_block")
    b.repeater(x + 1, Y, z, "west")
    b.lamp(x + 2, Y, z)
    # 粉铺在灯顶面：灯本身就是支撑，不能再把灯替换成石头。
    b.set(x + 2, Y + 1, z, "minecraft:redstone_wire")
    b.repeater(x + 3, Y + 1, z, "west")
    b.note(x + 4, Y + 1, z, 16)

    b.set(x, Y, z + 2, "minecraft:redstone_block")
    b.repeater(x + 1, Y, z + 2, "west")
    b.dust(x + 2, Y, z + 2)
    b.dust(x + 3, Y, z + 2)
    b.lamp(x + 4, Y, z + 2)
    b.set(x + 4, Y + 1, z + 2, "minecraft:redstone_wire")
    b.repeater(x + 5, Y + 1, z + 2, "west")
    b.note(x + 6, Y + 1, z + 2, 18)
    probes.append(lamp_probe((x + 2, Y, z), True))
    probes.append(lamp_probe((x + 4, Y, z + 2), True))
    probes.append(note_probe((x + 4, Y + 1, z), 16, tick=4))
    probes.append(note_probe((x + 6, Y + 1, z + 2), 18, count=0))


def unit_air_mute(b, x, z, probes):
    """setblock air 删除头顶方块后音符盒发声；玻璃头顶仍闷音。"""
    b.set(x, Y, z, "minecraft:redstone_block")
    b.note(x + 1, Y, z, 20)
    b.set(x + 1, Y + 1, z, "minecraft:stone")
    b.set(x + 1, Y + 1, z, "minecraft:air")

    b.set(x, Y, z + 2, "minecraft:redstone_block")
    b.note(x + 1, Y, z + 2, 22)
    b.set(x + 1, Y + 1, z + 2, "minecraft:glass")
    probes.append(note_probe((x + 1, Y, z), 20, tick=0))
    probes.append(note_probe((x + 1, Y, z + 2), 22, count=0))


UNITS = [
    ("强充能→粉→中继器", 0, 0, unit_dust_strong),
    ("弱充能方块不给上方粉供电", 12, 0, unit_dust_weak),
    ("空气删除后音符盒发声", 42, 0, unit_air_mute),
    ("中继器侧面不吸引粉", 0, 8, unit_repeater_side),
    ("侦测器输出侧吸引粉", 12, 8, unit_observer_output),
    ("侦测器背面不吸引粉", 24, 8, unit_observer_face),
    ("动力铁轨不吸引粉", 24, 0, unit_powered_rail),
    ("侦测器检测音符盒", 0, 16, unit_observer_note),
    ("门两半联动", 12, 16, unit_door),
    ("隔方块读蛋糕（未充能 8）", 24, 16, unit_cake_direct),
    ("隔方块读蛋糕（强充能 15）", 42, 16, unit_cake_strong),
    ("中继器侧面锁存", 0, 24, unit_repeater_lock),
    ("比较器比较/作差", 12, 24, unit_comparator_modes),
    ("铜灯上升沿翻转", 24, 24, unit_copper_bulb),
    ("火把在玻璃/红石块上", 42, 24, unit_torch_surfaces),
    ("发射器与动力铁轨", 0, 32, unit_dispenser_rail),
    ("并排三连音符盒", 12, 32, unit_note_chord),
    ("比较器读讲台/唱片机/重生锚/岩浆炼药锅/箱子", 24, 32, unit_storage),
    ("活塞半连接/面向侧无效", 52, 32, unit_piston),
    ("标靶/压力板/阳光/幽匿", 0, 40, unit_sensors),
    ("侦测器对脸时钟", 12, 40, unit_observer_clock),
    ("强充能灯 vs 弱充能灯", 24, 44, unit_lamp_charging),
]


def build_map():
    b = Builder()
    b.fill(*FLOOR, "minecraft:stone")
    probes = []
    for name, x, z, builder in UNITS:
        builder(b, x, z, probes)
    return b.commands, probes


def run_simulation(world, tick_inputs=None):
    inputs = {
        (0, Y, 40): {"power": 15},                 # 标靶
        (0, Y, 42): {"powered": True},             # 压力板
        (0, Y, 44): {"light": 15},                 # 阳光探测器
        (0, Y, 46): {"vibration_distance": 4},     # 幽匿感测体
    }
    tick_inputs = dict(tick_inputs or {})
    tick_inputs.setdefault(1, {})
    tick_inputs[1][(13, Y, 40)] = 15
    tick_inputs.setdefault(2, {})
    tick_inputs[2][(13, Y, 40)] = 0
    simulator = Simulator(world, inputs=inputs)
    return simulator.run([], max_ticks=80, tick_inputs=tick_inputs)


def assert_probes(probes, result):
    events_by_pos = {}
    for event in result["events"]:
        events_by_pos.setdefault(tuple(event["pos"]), []).append(event)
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
                    f"音符 {pos} 事件数 {len(got)} != {probe['count']}: {got}")
            if got and probe.get("pitch") is not None:
                assert all(event["pitch"] == probe["pitch"] for event in got), (
                    f"音符 {pos} 音高不符：{got}")
            if probe.get("tick") is not None:
                assert all(event["game_tick"] == probe["tick"] for event in got), (
                    f"音符 {pos} 时序 {[e['game_tick'] for e in got]} "
                    f"!= {probe['tick']}")
        elif kind == "lamp":
            value = mech["lamps"].get(pos, False)
            assert value is probe["value"], f"红石灯 {pos} 状态 {value}"
        elif kind == "comparator":
            value = result["final_comparators"].get(pos, 0)
            assert value == probe["value"], (
                f"比较器 {pos} 输出 {value} != {probe['value']}")
        elif kind == "door":
            value = mech["doors"].get(pos, False)
            assert value is probe["value"], f"门 {pos} 状态 {value}"
        elif kind == "bulb":
            value = result["final_bulbs"].get(pos, False)
            assert value is probe["value"], f"铜灯 {pos} 状态 {value}"
        elif kind == "piston":
            value = mech["pistons"].get(pos, False)
            assert value is probe["value"], f"活塞 {pos} 状态 {value}"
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
    if kind == "comparator":
        return f"比较器 {pos}：输出 {probe['value']}"
    if kind == "door":
        return f"门 {pos}：{'打开' if probe['value'] else '关闭'}"
    if kind == "bulb":
        return f"铜灯 {pos}：{'亮' if probe['value'] else '灭'}"
    if kind == "piston":
        return f"活塞 {pos}：{'伸出' if probe['value'] else '不伸出'}"
    if kind == "rail":
        return f"铁轨 {pos}：{'激活' if probe['value'] else '未激活'}"
    if kind == "dispense":
        return f"发射器 {pos}：发射一次"
    return f"{kind} {pos}"


def write_doc(probes):
    os.makedirs(os.path.dirname(DOC_PATH), exist_ok=True)
    lines = [
        "# sim_compact_regression.schem 游戏内对照",
        "",
        "目标：Minecraft Java 26.2（DataVersion=4903）。",
        "结构原点（最低角）为 (0,63,0)，共享石地板在 Y=63；"
        "除传感器区外全部由红石块自动启动。",
        "",
        "## 单元布局",
        "",
        "| 单元 | 原点 (x,z) | 观察内容 |",
        "| :-- | :-- | :-- |",
    ]
    for name, x, z, _builder in UNITS:
        lines.append(f"| {name} | ({x}, {z}) | 见下方探针 |")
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
        "* 标靶 `(0,64,40)`：用箭/三叉戟射中靶心，右侧灯亮。",
        "* 石压力板 `(0,64,42)`：站上去，右侧灯亮。",
        "* 阳光探测器 `(0,64,44)`：白天/室外，右侧灯亮。",
        "* 幽匿感测体 `(0,64,46)`：在旁边走动或放置方块，右侧灯亮。",
        "* 侦测器对脸时钟 `(12,64,40)`：粘贴后应自动开始；"
        "若不动，右键附近方块触发一次更新。",
        "",
        "## 重点观察（本轮修复）",
        "",
        "1. **粉形状**：中继器侧面、侦测器背面、动力铁轨旁边的粉应保持"
        "直线/十字，不会拐向它们。",
        "2. **隔方块读容器**：蛋糕→石头→比较器，石头未充能时输出 8；"
        "被中继器强充能 15 时输出 15（10 格粉后的灯亮）。",
        "3. **讲台/唱片机/重生锚/岩浆炼药锅/箱子**：比较器都不应读成 0。",
        "4. **门**：只给下半或只给上半通电，整扇门都应打开。",
        "5. **侦测器检测音符盒**：红石块激活音符盒后，"
        "观察者下游的音符盒会晚几 tick 响。",
        "",
        "模拟器逐探针断言见 `redstone_sim/tests/test_regression_map.py`。",
    ]
    with open(DOC_PATH, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def _assert_world(world, label):
    errors = validate_world(world)
    assert not errors, f"{label}: 非法方块状态 {errors[:5]}"
    issues = check_structure(world)
    assert not issues, f"{label}: 结构问题 {issues[:5]}"


def save_to_game(commands):
    os.makedirs(os.path.dirname(SCHEM_PATH), exist_ok=True)
    from miaunoteblock.generation import generate_schematic_from_commands
    assert generate_schematic_from_commands(commands, SCHEM_PATH)
    saved = [SCHEM_PATH]
    if os.path.isdir(GAME_SCHEM_DIR):
        game_path = os.path.join(GAME_SCHEM_DIR, NAME + ".schem")
        assert generate_schematic_from_commands(commands, game_path)
        saved.append(game_path)
    return saved


def main():
    commands, probes = build_map()
    world = world_from_commands(commands)
    _assert_world(world, "commands")
    result = run_simulation(world)
    assert_probes(probes, result)
    print(f"模拟器断言通过：{len(probes)} 个探针，{len(commands)} 条命令")

    for path in save_to_game(commands):
        print(f"已保存：{path}")

    import nbtlib
    for path in [SCHEM_PATH] + (
            [os.path.join(GAME_SCHEM_DIR, NAME + ".schem")]
            if os.path.isdir(GAME_SCHEM_DIR) else []):
        version = int(nbtlib.load(path)["DataVersion"])
        assert version == 4903, f"DataVersion 不是 26.2：{version}"
        loaded = load_schem(path)
        _assert_world(loaded, os.path.basename(path))
        assert_probes(probes, run_simulation(loaded))
    print("schem 回读后的模拟结果一致")

    write_doc(probes)
    print(f"预期对照表：{DOC_PATH}")
    if os.path.isdir(GAME_SCHEM_DIR):
        game_doc = os.path.join(GAME_SCHEM_DIR, NAME + ".md")
        with open(DOC_PATH, "r", encoding="utf-8") as src, \
                open(game_doc, "w", encoding="utf-8") as dst:
            dst.write(src.read())
        print(f"游戏目录对照表：{game_doc}")


if __name__ == "__main__":
    main()
