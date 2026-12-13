"""针对本轮修复的红石模拟器回归自检（不依赖 pytest）。

运行：

    python redstone_sim/tests/test_regressions.py

覆盖：

* ``setblock/fill … air`` 真正删除方块（音符盒不再被空气闷音）；
* 红石粉不连向动力/激活铁轨，只在中继器/比较器的输入轴、侦测器的
  输出侧连接；
* 侦测器能检测音符盒的 powered 变化；
* ``run(launch=…)`` 注入红石块后重算粉端点；
* 门两半共享开关状态；
* 比较器读取讲台/唱片机/容器/重生锚/岩浆炼锅/雕纹书架/命令方块；
* 隔一个强充能 15 的导体读取容器时输出 15；
* ``.schem`` 方块实体 NBT 完整保留；
* 活塞/侦测器顶面可承载红石粉，避雷针不可。
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

import nbtlib as N  # noqa: E402

from simulators.redstone_sim import (  # noqa: E402
    Simulator,
    load_schem,
    parse_block,
    storage_signal,
    world_from_commands,
)
from simulators.redstone_sim.blocks import _apply_block_entity, command_text  # noqa: E402
from simulators.redstone_sim.common import attracts_dust  # noqa: E402
from simulators.redstone_sim.dust import dust_power_faces, supports_dust  # noqa: E402
from simulators.redstone_sim.world import classify_world  # noqa: E402


class Checks:
    def __init__(self, name):
        self.name = name
        self.count = 0

    def check(self, condition, message, detail=""):
        self.count += 1
        if not condition:
            raise AssertionError(f"{message} {detail}".strip())
        print(f"  OK  {message}")


def simulate(commands, launch=(), inputs=None, tick_inputs=None, ticks=30):
    return Simulator(world_from_commands(commands), inputs=inputs).run(
        list(launch), max_ticks=ticks, tick_inputs=tick_inputs)


def block(block_id, props=None, data=None, nbt=None):
    return {"id": block_id, "props": props or {}, "nbt": nbt,
            "nbt_data": data}


def test_air_removal():
    checks = Checks("air-removal")
    commands = [
        "setblock 0 64 0 minecraft:redstone_block",
        "setblock 1 64 0 minecraft:note_block[note=0]",
        "setblock 1 65 0 minecraft:stone",
        "setblock 1 65 0 minecraft:air",
    ]
    world = world_from_commands(commands)
    checks.check((1, 65, 0) not in world, "setblock air 从世界删除方块")
    checks.check(classify_world(world)["muted"] == [],
                 "被空气替换后音符盒不再闷音")
    checks.check(len(simulate(commands)["events"]) == 1,
                 "音符盒正常发声")

    fill_commands = [
        "setblock 0 64 0 minecraft:redstone_block",
        "setblock 1 64 0 minecraft:note_block[note=0]",
        "setblock 1 65 0 minecraft:stone",
        "fill 1 65 0 1 65 0 minecraft:air",
    ]
    checks.check((1, 65, 0) not in world_from_commands(fill_commands),
                 "fill air 从世界删除方块")


def test_dust_connections():
    checks = Checks("dust-connections")

    rail = world_from_commands([
        "setblock 0 64 0 minecraft:redstone_wire",
        "setblock 0 64 1 minecraft:powered_rail[powered=false]",
    ])
    checks.check(len(dust_power_faces(rail)[(0, 64, 0)]) == 4,
                 "动力铁轨不会吸引红石粉")
    checks.check(not attracts_dust("powered_rail")
                 and not attracts_dust("activator_rail"),
                 "动力/激活铁轨不属于吸引粉的方块")
    checks.check(attracts_dust("detector_rail"),
                 "探测铁轨是电源组件，会吸引粉")
    for block_id in ("daylight_detector", "sculk_sensor",
                     "calibrated_sculk_sensor", "trapped_chest"):
        checks.check(attracts_dust(block_id),
                     f"{block_id} 作为电源组件会吸引粉")

    side_repeater = world_from_commands([
        "setblock 1 64 0 minecraft:redstone_wire",
        "setblock 1 64 1 minecraft:repeater[facing=east,delay=1]",
    ])
    checks.check(len(dust_power_faces(side_repeater)[(1, 64, 0)]) == 4,
                 "中继器侧面的粉不连接")

    axis_repeater = world_from_commands([
        "setblock 0 64 0 minecraft:redstone_wire",
        "setblock 1 64 0 minecraft:repeater[facing=west,delay=1]",
    ])
    checks.check(dust_power_faces(axis_repeater)[(0, 64, 0)] == {
        (1, 0, 0), (-1, 0, 0)}, "中继器输入轴的粉正常连接")

    observer_face = world_from_commands([
        "setblock 0 64 0 minecraft:redstone_wire",
        "setblock 0 64 1 minecraft:observer[facing=north]",
    ])
    checks.check(len(dust_power_faces(observer_face)[(0, 64, 0)]) == 4,
                 "侦测器背面/侧面不吸引粉")

    observer_output = world_from_commands([
        "setblock 2 64 0 minecraft:redstone_wire",
        "setblock 1 64 0 minecraft:observer[facing=west]",
    ])
    checks.check(dust_power_faces(observer_output)[(2, 64, 0)] == {
        (1, 0, 0), (-1, 0, 0)}, "侦测器输出侧吸引粉")


def test_side_note_activation():
    checks = Checks("side-note-activation")
    # 粉侧面放中继器：粉保持直线，末端音符盒应响。
    commands = [
        "setblock 0 64 0 minecraft:redstone_block",
        "setblock 1 64 0 minecraft:redstone_wire",
        "setblock 2 64 0 minecraft:redstone_wire",
        "setblock 2 64 1 minecraft:repeater[facing=east,delay=1]",
        "setblock 3 64 0 minecraft:note_block[note=0]",
    ]
    events = simulate(commands)["events"]
    checks.check(len(events) == 1 and tuple(events[0]["pos"]) == (3, 64, 0),
                 "中继器侧面不改变粉形状，末端音符盒发声", events)


def test_observer_note_block():
    checks = Checks("observer-note")
    commands = [
        "setblock 0 64 0 minecraft:note_block[note=0]",
        "setblock -1 64 0 minecraft:redstone_block",
        "setblock 1 64 0 minecraft:observer[facing=west]",
        "setblock 2 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 3 64 0 minecraft:note_block[note=1]",
    ]
    events = simulate(commands, ticks=30)["events"]
    by_pos = {}
    for event in events:
        by_pos.setdefault(tuple(event["pos"]), []).append(event)
    checks.check(len(by_pos.get((0, 64, 0), [])) == 1,
                 "被激活的音符盒自己发声")
    checks.check(len(by_pos.get((3, 64, 0), [])) == 1,
                 "侦测器检测到音符盒 powered 变化", events)


def test_launch_rebuild():
    checks = Checks("launch-rebuild")
    commands = [
        "setblock 0 64 0 minecraft:redstone_wire",
        "setblock 0 64 1 minecraft:note_block[note=0]",
    ]
    world = world_from_commands(commands)
    before = dust_power_faces(world)[(0, 64, 0)]
    checks.check(len(before) == 4, "注入前十字粉四面端点")
    # 红石块注入在东侧；粉应变成东西直线，南侧音符盒不再被端点激活。
    result = Simulator(world).run([(1, 64, 0)], max_ticks=10)
    checks.check(not result["events"],
                 "注入红石块后粉端点重算，南侧音符盒不响", result["events"])


def test_door_halves():
    checks = Checks("door-halves")
    base = [
        "setblock 1 64 0 minecraft:oak_door[facing=east,half=lower,"
        "hinge=left,open=false,powered=false]",
        "setblock 1 65 0 minecraft:oak_door[facing=east,half=upper,"
        "hinge=left,open=false,powered=false]",
    ]
    lower_power = base + ["setblock 0 64 0 minecraft:redstone_block"]
    doors = simulate(lower_power)["final_mechanicals"]["doors"]
    checks.check(doors.get((1, 64, 0)) is True and doors.get((1, 65, 0)) is True,
                 "下半被供电时整扇门打开", doors)

    upper_power = base + ["setblock 2 65 0 minecraft:redstone_block"]
    doors = simulate(upper_power)["final_mechanicals"]["doors"]
    checks.check(doors.get((1, 64, 0)) is True and doors.get((1, 65, 0)) is True,
                 "上半被供电时整扇门打开", doors)


def test_storage_readings():
    checks = Checks("storage-readings")

    book = N.Compound({
        "id": N.String("minecraft:written_book"),
        "count": N.Int(1),
        "components": N.Compound({
            N.String("minecraft:written_book_content"): N.Compound({
                "pages": N.List[N.Compound]([
                    N.Compound({"text": N.String(f"p{i}")})
                    for i in range(5)]),
                "title": N.String("T"), "author": N.String("A"),
            })
        }),
    })
    lectern = block("lectern", {"has_book": "true"},
                    N.Compound({"Book": book, "Page": N.Int(3)}))
    checks.check(storage_signal(lectern, (0, 0, 0)) == 11,
                 "讲台 5 页 / page=3 读数 11")
    lectern0 = block("lectern", {"has_book": "true"},
                     N.Compound({"Book": book, "Page": N.Int(0)}))
    checks.check(storage_signal(lectern0, (0, 0, 0)) == 1,
                 "讲台 5 页 / page=0 读数 1")

    jukebox = block("jukebox", {},
                    N.Compound({"RecordItem": N.Compound({
                        "id": N.String("minecraft:music_disc_cat"),
                        "count": N.Int(1)})}))
    checks.check(storage_signal(jukebox, (0, 0, 0)) == 2,
                 "唱片机 cat 读数 2")
    jukebox5 = block("jukebox", {},
                     N.Compound({"RecordItem": N.Compound({
                         "id": N.String("minecraft:music_disc_5"),
                         "count": N.Int(1)})}))
    checks.check(storage_signal(jukebox5, (0, 0, 0)) == 15,
                 "唱片机 5 读数 15")

    chest = block("chest", {}, N.Compound({"Items": N.List[N.Compound]([
        N.Compound({"id": N.String("minecraft:stone"), "count": N.Int(64)}),
        N.Compound({"id": N.String("minecraft:stone"), "count": N.Int(64)}),
    ])}))
    checks.check(storage_signal(chest, (0, 0, 0)) == 2,
                 "箱子 2 组石头读数 2")

    for charges, want in ((0, 0), (1, 3), (2, 7), (3, 11), (4, 15)):
        anchor = block("respawn_anchor", {"charges": str(charges)})
        checks.check(storage_signal(anchor, (0, 0, 0)) == want,
                     f"重生锚 charges={charges} 读数 {want}")

    checks.check(storage_signal(block("lava_cauldron"), (0, 0, 0)) == 3,
                 "岩浆炼药锅读数 3")
    shelf = block("chiseled_bookshelf", {"last_interacted_slot": "2"})
    checks.check(storage_signal(shelf, (0, 0, 0)) == 3,
                 "雕纹书架最后交互槽 2 读数 3")

    command = block("command_block", {}, N.Compound({
        "Command": N.String("say hi"), "success_count": N.Int(7)}))
    checks.check(storage_signal(command, (0, 0, 0)) == 7,
                 "命令方块小写 success_count 读数 7")


def test_through_block_power_15():
    checks = Checks("through-block-15")
    commands = [
        "setblock 0 64 0 minecraft:cake[bites=3]",
        "setblock 1 64 0 minecraft:stone",
        "setblock 2 64 0 minecraft:comparator[facing=west,mode=compare]",
        "setblock 1 64 -1 minecraft:repeater[facing=north,delay=1]",
        "setblock 1 64 -2 minecraft:redstone_block",
    ]
    result = simulate(commands, ticks=10)
    checks.check(result["final_comparators"].get((2, 64, 0)) == 15,
                 "隔强充能 15 导体读蛋糕输出 15",
                 result["final_comparators"])

    direct = commands[:3]
    result = simulate(direct, ticks=10)
    checks.check(result["final_comparators"].get((2, 64, 0)) == 8,
                 "隔未充能导体读蛋糕仍输出 8",
                 result["final_comparators"])


def test_nbt_and_command_text():
    checks = Checks("nbt-and-command")
    entity = N.Compound({
        "Command": N.String("say hi"),
        "SuccessCount": N.Int(7),
        "Pos": N.List[N.Int]([N.Int(3), N.Int(64), N.Int(0)]),
        "Id": N.String("minecraft:command_block"),
    })
    world = world_from_commands(["setblock 3 64 0 minecraft:command_block"])
    _apply_block_entity(world, entity, (0, 0, 0))
    stored = world[(3, 64, 0)]
    checks.check(stored.get("nbt_data") is not None,
                 "方块实体 NBT 被保留")
    checks.check(command_text(stored.get("nbt")) == "say hi",
                 "带空格的 SNBT Command 可解析", stored.get("nbt"))




def test_diagonal_dust_faces():
    checks = Checks("diagonal-dust-faces")
    base = [
        "setblock 0 62 -1 minecraft:stone",
        "setblock 0 63 -2 minecraft:redstone_block",
        "setblock 0 63 -1 minecraft:repeater[facing=north,delay=1]",
        "setblock 0 63 0 minecraft:stone",
        "setblock 0 64 0 minecraft:redstone_wire",
        "setblock 1 64 0 minecraft:glass",
        "setblock 1 65 0 minecraft:redstone_wire",
        "setblock 0 63 1 minecraft:stone",
        "setblock 0 64 1 minecraft:note_block[note=0]",
    ]
    events = simulate(base, ticks=10)["events"]
    checks.check(not any(tuple(event["pos"]) == (0, 64, 1)
                         for event in events),
                 "斜爬粉占用水平端点，南侧音符盒不被激活", events)

    pinched = list(base)
    pinched[5] = "setblock 1 64 0 minecraft:stone"
    events = simulate(pinched, ticks=10)["events"]
    checks.check(any(tuple(event["pos"]) == (0, 64, 1)
                     for event in events),
                 "导体压线切断斜向连接后恢复十字端点，南侧音符盒发声",
                 events)


def test_observer_no_false_mech_pulse():
    checks = Checks("observer-no-false-mech-pulse")
    # 灯一开始就亮着且已通电：方块状态没有变化，侦测器不应输出假脉冲。
    commands = [
        "setblock 0 64 0 minecraft:redstone_lamp[lit=true]",
        "setblock 1 64 0 minecraft:redstone_block",
        "setblock 0 64 1 minecraft:observer[facing=north]",
        "setblock 0 64 2 minecraft:repeater[facing=north,delay=1]",
        "setblock 0 64 3 minecraft:note_block[note=0]",
    ]
    result = simulate(commands, ticks=20)
    checks.check(not result["events"],
                 "初始已亮的灯不会让侦测器产生假脉冲", result["events"])


def test_observer_no_false_lever_pulse():
    checks = Checks("observer-no-false-lever-pulse")
    commands = [
        "setblock 0 63 0 minecraft:stone",
        "setblock 0 64 0 minecraft:lever[face=floor,powered=true]",
        "setblock 0 64 1 minecraft:observer[facing=north]",
        "setblock 0 64 2 minecraft:repeater[facing=north,delay=1]",
        "setblock 0 64 3 minecraft:note_block[note=0]",
    ]
    result = simulate(commands, ticks=20)
    checks.check(not result["events"],
                 "初始开启的拉杆不会让侦测器产生假脉冲", result["events"])

def test_piston_facing_sources():
    checks = Checks("piston-facing-sources")
    # 中继器在活塞面向侧并向活塞输出：不应激活。
    commands = [
        "setblock 0 64 0 minecraft:piston[facing=east]",
        "setblock 1 64 0 minecraft:repeater[facing=east,delay=1]",
        "setblock 2 64 0 minecraft:redstone_block",
    ]
    result = simulate(commands, ticks=20)
    kinds = [item["kind"] for item in result["mechanical_events"]]
    checks.check("piston_extend" not in kinds,
                 "活塞面向侧的中继器电源无效", kinds)

    # 中继器在活塞背面并向活塞输出：应激活。
    commands = [
        "setblock 0 64 0 minecraft:piston[facing=east]",
        "setblock -1 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock -2 64 0 minecraft:redstone_block",
    ]
    result = simulate(commands, ticks=20)
    kinds = [item["kind"] for item in result["mechanical_events"]]
    checks.check("piston_extend" in kinds,
                 "活塞背面的中继器电源有效", kinds)



def test_piston_blocked_once():
    checks = Checks("piston-blocked-once")
    commands = [
        "setblock 0 64 0 minecraft:piston[facing=east]",
        "setblock 1 64 0 minecraft:obsidian",
        "setblock -1 64 0 minecraft:redstone_block",
    ]
    result = simulate(commands, ticks=20)
    blocked = [item for item in result["mechanical_events"]
               if item["kind"] == "piston_blocked"]
    checks.check(len(blocked) == 1,
                 "被阻挡的活塞只报告一次 piston_blocked", blocked)

def test_detector_rail_sensor():
    checks = Checks("detector-rail-sensor")
    commands = [
        "setblock 0 64 0 minecraft:detector_rail[powered=false]",
        "setblock 1 64 0 minecraft:redstone_wire",
        "setblock 2 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 3 64 0 minecraft:note_block[note=0]",
    ]
    result = Simulator(world_from_commands(commands), inputs={
        (0, 64, 0): {"powered": True},
    }).run([], max_ticks=20)
    checks.check(result["final_mechanicals"]["rails"].get((0, 64, 0)) is True,
                 "探测铁轨的矿车/外部供电不会被机械循环覆写")
    checks.check(any(tuple(event["pos"]) == (3, 64, 0)
                     for event in result["events"]),
                 "探测铁轨供电能传到下游音符盒")

def test_support_shapes():
    checks = Checks("support-shapes")
    checks.check(supports_dust(parse_block("minecraft:piston")),
                 "活塞顶面可承载粉")
    checks.check(supports_dust(parse_block("minecraft:observer")),
                 "侦测器顶面可承载粉")
    checks.check(supports_dust(parse_block("minecraft:slime_block")),
                 "黏液块顶面可承载粉")
    checks.check(supports_dust(parse_block("minecraft:honey_block")),
                 "蜂蜜块顶面可承载粉")
    checks.check(supports_dust(parse_block("minecraft:trapped_chest")),
                 "陷阱箱顶面可承载粉")
    checks.check(supports_dust(parse_block(
        "minecraft:oak_trapdoor[half=top,open=false]")),
        "上半、关闭的活板门可承载粉")
    checks.check(not supports_dust(parse_block(
        "minecraft:oak_trapdoor[half=top,open=true]")),
        "打开的上半活板门不可承载粉")
    checks.check(not supports_dust(parse_block(
        "minecraft:oak_trapdoor[half=bottom,open=false]")),
        "下半活板门不可承载粉")
    checks.check(not supports_dust(parse_block("minecraft:lightning_rod")),
                 "避雷针顶面不可承载粉")


def main():
    tests = [
        test_air_removal,
        test_dust_connections,
        test_side_note_activation,
        test_observer_note_block,
        test_launch_rebuild,
        test_door_halves,
        test_storage_readings,
        test_through_block_power_15,
        test_nbt_and_command_text,
        test_diagonal_dust_faces,
        test_observer_no_false_mech_pulse,
        test_observer_no_false_lever_pulse,
        test_piston_facing_sources,
        test_piston_blocked_once,
        test_detector_rail_sensor,
        test_support_shapes,
    ]
    total = 0
    for test in tests:
        print(f"测试：{test.__name__}")
        test()
        total += 1
    print(f"\n全部通过（{total} 组）")


if __name__ == "__main__":
    main()
