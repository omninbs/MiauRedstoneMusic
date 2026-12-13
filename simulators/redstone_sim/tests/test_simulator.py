"""``redstone_sim`` 的最小自检，不依赖 pytest。

    python redstone_sim/tests/test_simulator.py

覆盖：

1. ``setblock`` 解析与简单红石链的逐 tick 回放；
2. 红石粉电平逐格递减、15 格上限；
3. 静态审计：悬空红石线与「一字粉侧面音符盒」；
4. 音量模型与 plan 比对；
5. 独立命令行入口。
"""

import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from simulators.redstone_sim import (  # noqa: E402
    Simulator,
    check_dust_endpoints,
    check_structure,
    compare,
    dust_power_faces,
    is_conductor,
    parse_block,
    validate_block,
    volume_from_distance,
    world_from_commands,
)
from simulators.redstone_sim.dust import supports_dust  # noqa: E402
from simulators.redstone_sim.storage import storage_signal  # noqa: E402


class Checks:
    def __init__(self, name):
        self.name = name
        self.count = 0

    def check(self, condition, message, detail=""):
        self.count += 1
        if not condition:
            raise AssertionError(f"{message} {detail}".strip())
        print(f"  OK  {message}")


def _support(commands, x, z, y=63):
    commands.append(f"setblock {x} {y} {z} minecraft:stone")


def test_simple_chain():
    checks = Checks("simple-chain")
    commands = ["setblock 0 64 0 minecraft:redstone_block"]
    for x in range(0, 5):
        _support(commands, x, 0)
    commands += [
        "setblock 1 64 0 minecraft:redstone_wire",
        "setblock 2 64 0 minecraft:redstone_wire",
        "setblock 3 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 4 64 0 minecraft:note_block[note=5]",
    ]
    world = world_from_commands(commands)
    result = Simulator(world).run([(-1, 64, 0)], max_ticks=10)
    checks.check(len(result["events"]) == 1, "中继器链只发声一次",
                 result["events"])
    event = result["events"][0]
    checks.check(event["game_tick"] == 2, "中继器延迟 1 rt = 2 gt",
                 event["game_tick"])
    checks.check(event["pitch"] == 5, "note= 音高被保留", event["pitch"])
    checks.check(event["instrument"] == 2, "音符盒下方 stone → 乐器 2",
                 event["instrument"])


def test_dust_decay():
    checks = Checks("dust-decay")
    commands = ["setblock 0 64 0 minecraft:redstone_block"]
    for x in range(1, 20):
        _support(commands, x, 0)
        commands.append(f"setblock {x} 64 0 minecraft:redstone_wire")
    world = world_from_commands(commands)
    sim = Simulator(world)
    # 直接走粉网络求解：红石块在 (0,64,0)，第 1 格粉应为 15，之后逐格 −1
    sources = {(0, 64, 0): 15}
    level = sim.network.solve(sources, {}, sim.redstone_blocks, sim.levers)
    checks.check(level[(1, 64, 0)] == 15, "首格粉强度 15", level[(1, 64, 0)])
    checks.check(level[(2, 64, 0)] == 14, "第二格 -1", level[(2, 64, 0)])
    checks.check(level[(16, 64, 0)] == 0, "第 16 格衰减到 0", level[(16, 64, 0)])
    checks.check(level[(19, 64, 0)] == 0, "0 强度不再向后传播",
                 level[(19, 64, 0)])


def test_audit():
    checks = Checks("audit")
    floating = world_from_commands(["setblock 1 64 0 minecraft:redstone_wire"])
    checks.check(bool(check_structure(floating)), "悬空红石线被检出")

    world = world_from_commands([
        "setblock 0 64 0 minecraft:redstone_wire",
        "setblock 1 64 0 minecraft:redstone_wire",
        "setblock 2 64 0 minecraft:redstone_wire",
        "setblock 1 64 1 minecraft:note_block[note=0]",
    ])
    result = check_dust_endpoints(world)
    checks.check(result["count"] == 1, "一字粉侧面的音符盒被检出", result)


def test_volume_and_compare():
    checks = Checks("volume-compare")
    checks.check(abs(volume_from_distance(24.0) - 0.5) < 1e-9,
                 "距离 24 格 = 50% 音量")
    parsed = parse_block("minecraft:repeater[facing=west,delay=3]")
    checks.check(parsed["id"] == "repeater" and parsed["props"]["delay"] == "3",
                 "方块串解析")

    class Note:
        key = 45
        instrument = 0

    plan = {"notes": [{"tick": 0, "note": Note(), "side": 0}]}
    simulation = {
        "events": [{"game_tick": 0, "pos": (0, 64, 0), "pitch": 12,
                    "instrument": 0, "song_tick": 0}],
        "player": (0.0, 64.0, 0.0),
    }
    result = compare(plan, simulation, tick_offset=0)
    checks.check(result["stats"]["passed"], "一致的计划比对通过", result["stats"])


def test_cli():
    checks = Checks("cli")
    commands = ["setblock 0 64 0 minecraft:redstone_block"]
    for x in range(0, 5):
        _support(commands, x, 0)
    commands += [
        "setblock 1 64 0 minecraft:redstone_wire",
        "setblock 2 64 0 minecraft:redstone_wire",
        "setblock 3 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 4 64 0 minecraft:note_block[note=5]",
    ]
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "commands.txt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(commands))
        process = subprocess.run(
            [sys.executable, "-m", "simulators.redstone_sim", "--commands", path,
             "--launch", "-1,64,0", "--ticks", "10", "--json"],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        checks.check(process.returncode == 0, "CLI 退出码 0", process.stderr)
        data = json.loads(process.stdout)
        checks.check(len(data["events"]) == 1, "CLI 输出 1 个音符事件", data)


def test_conductor_rules():
    checks = Checks("conductor-rules")
    conductors = [
        "tnt", "detector_rail", "powered_rail", "activator_rail", "target",
        "lightning_rod", "note_block", "redstone_lamp", "dispenser",
        "dropper", "crafter", "command_block", "stone", "dirt", "chest",
    ]
    non_conductors = [
        "glass", "oak_slab", "stone_stairs", "oak_fence", "cobblestone_wall",
        "oak_leaves", "ice", "copper_bulb", "hopper", "piston",
        "sticky_piston", "repeater", "comparator", "redstone_wire",
        "daylight_detector", "sculk_sensor", "trapped_chest", "iron_bars",
        "oak_door", "oak_trapdoor", "glass_pane",
    ]
    for block_id in conductors:
        checks.check(is_conductor(block_id), f"{block_id} 应可充能")
    for block_id in non_conductors:
        checks.check(not is_conductor(block_id), f"{block_id} 不应可充能")
    checks.check(is_conductor("some_unknown_full_block"),
                 "不认识的实心方块默认按导体处理")


def test_dust_shapes():
    checks = Checks("dust-shapes")
    cross = world_from_commands(["setblock 0 64 0 minecraft:redstone_wire"])
    checks.check(len(dust_power_faces(cross)[(0, 64, 0)]) == 4,
                 "十字粉四面都是端点")

    line = world_from_commands([
        "setblock 0 64 0 minecraft:redstone_wire",
        "setblock 1 64 0 minecraft:redstone_wire",
    ])
    faces = dust_power_faces(line)
    checks.check(faces[(0, 64, 0)] == {(1, 0, 0), (-1, 0, 0)},
                 "直线粉两端是端点", faces[(0, 64, 0)])

    corner = world_from_commands([
        "setblock 0 64 0 minecraft:redstone_wire",
        "setblock 1 64 0 minecraft:redstone_wire",
        "setblock 1 64 1 minecraft:redstone_wire",
    ])
    faces = dust_power_faces(corner)
    checks.check(faces[(1, 64, 0)] == {(-1, 0, 0), (0, 0, 1)},
                 "L 形拐角端点就是连接方向", faces[(1, 64, 0)])

    dot = world_from_commands([
        "setblock 0 64 0 minecraft:redstone_wire",
    ])
    checks.check(dust_power_faces(dot, dot_dust={(0, 64, 0)})[(0, 64, 0)] == set(),
                 "点状粉没有端点")

    target = world_from_commands([
        "setblock 0 64 0 minecraft:redstone_wire",
        "setblock 1 64 0 minecraft:target",
    ])
    checks.check(dust_power_faces(target)[(0, 64, 0)] == {(1, 0, 0), (-1, 0, 0)},
                 "标靶会吸引粉朝向自己")


def test_charge_rules():
    checks = Checks("charge-rules")
    below = [
        "setblock 0 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 1 64 0 minecraft:stone",
        "setblock 1 63 0 minecraft:redstone_wire",
        "setblock 2 63 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 3 63 0 minecraft:note_block[note=0]",
    ]
    events = Simulator(world_from_commands(below)).run(
        [(-1, 64, 0)], max_ticks=10)["events"]
    checks.check(len(events) == 1, "强充能方块正下方的粉有电", events)

    no_weak = [
        "setblock 0 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 1 64 0 minecraft:stone",
        "setblock 1 64 1 minecraft:stone",
        "setblock 2 64 1 minecraft:repeater[facing=west,delay=1]",
        "setblock 3 64 1 minecraft:note_block[note=0]",
    ]
    events = Simulator(world_from_commands(no_weak)).run(
        [(-1, 64, 0)], max_ticks=10)["events"]
    checks.check(len(events) == 0, "强充能方块不再给相邻导体弱充能", events)

    below_input = [
        "setblock 0 63 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 1 63 0 minecraft:stone",
        "setblock 1 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 2 64 0 minecraft:note_block[note=0]",
    ]
    events = Simulator(world_from_commands(below_input)).run(
        [(-1, 63, 0)], max_ticks=10)["events"]
    checks.check(len(events) == 1, "中继器下方紧贴的充能方块也算输入", events)


def test_repeater_pulses():
    checks = Checks("repeater-pulses")
    base = [
        "setblock 1 64 0 minecraft:repeater[facing=west,delay=2]",
        "setblock 2 64 0 minecraft:note_block[note=0]",
    ]
    short_positive = Simulator(world_from_commands(base)).run(
        [], max_ticks=12, tick_inputs={0: {(0, 64, 0): 15}})
    checks.check(len(short_positive["events"]) == 1,
                 "短正脉冲会被延迟拉长", short_positive["events"])

    long_high = {tick: {(0, 64, 0): 15} for tick in range(0, 26) if tick != 10}
    short_negative = Simulator(world_from_commands(base)).run(
        [], max_ticks=26, tick_inputs=long_high)
    checks.check(len(short_negative["events"]) == 1,
                 "短负脉冲不会传到输出", short_negative["events"])


def _run_chain(commands, launch, inputs=None, ticks=12):
    return Simulator(world_from_commands(commands),
                     inputs=inputs).run(launch, max_ticks=ticks)


def test_sensor_inputs():
    checks = Checks("sensor-inputs")
    target = [
        "setblock 0 64 0 minecraft:target",
        "setblock 1 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 2 64 0 minecraft:note_block[note=0]",
    ]
    events = _run_chain(target, [], {(0, 64, 0): {"power": 15}})["events"]
    checks.check(len(events) == 1, "标靶按外部强度供能", events)

    sunlight = [
        "setblock 0 64 0 minecraft:daylight_detector[inverted=true]",
        "setblock 1 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 2 64 0 minecraft:note_block[note=0]",
    ]
    events = _run_chain(sunlight, [], {(0, 64, 0): {"light": 0}})["events"]
    checks.check(len(events) == 1, "反向阳光探测器在光照 0 时输出", events)
    events = _run_chain(sunlight, [], {(0, 64, 0): {"light": 15}})["events"]
    checks.check(len(events) == 0, "反向阳光探测器在光照 15 时无输出", events)

    sculk = [
        "setblock 0 64 0 minecraft:sculk_sensor",
        "setblock 1 64 0 minecraft:redstone_wire",
        "setblock 2 64 0 minecraft:redstone_wire",
        "setblock 3 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 4 64 0 minecraft:note_block[note=0]",
    ]
    events = _run_chain(sculk, [],
                        {(0, 64, 0): {"vibration_distance": 4}})["events"]
    checks.check(len(events) == 1, "幽匿感测体按距离输出", events)

    pressure = [
        "setblock 0 63 0 minecraft:stone",
        "setblock 0 64 0 minecraft:stone_pressure_plate[powered=true]",
        "setblock 1 63 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 2 63 0 minecraft:note_block[note=0]",
    ]
    events = _run_chain(pressure, [])["events"]
    checks.check(len(events) == 1, "压力板强充能下方方块", events)

    lever = [
        "setblock 0 63 0 minecraft:stone",
        "setblock 0 64 0 minecraft:lever[face=floor,powered=true]",
        "setblock 1 63 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 2 63 0 minecraft:note_block[note=0]",
    ]
    events = _run_chain(lever, [])["events"]
    checks.check(len(events) == 1, "拉杆强充能附着方块", events)


def test_quasi_and_piston():
    checks = Checks("quasi-piston")
    quasi = [
        "setblock 0 64 0 minecraft:dispenser[facing=down]",
        "setblock 0 65 1 minecraft:redstone_block",
        "setblock 3 64 0 minecraft:note_block[note=0]",
        "setblock 3 65 1 minecraft:redstone_block",
    ]
    result = Simulator(world_from_commands(quasi)).run([], max_ticks=10)
    kinds = [item["kind"] for item in result["mechanical_events"]]
    checks.check("dispense" in kinds, "发射器有半连接性", kinds)
    checks.check(len(result["events"]) == 0, "音符盒没有半连接性", result["events"])

    piston_front = [
        "setblock 0 64 0 minecraft:piston[facing=east]",
        "setblock 1 64 0 minecraft:redstone_block",
    ]
    result = Simulator(world_from_commands(piston_front)).run([], max_ticks=6)
    kinds = [item["kind"] for item in result["mechanical_events"]]
    checks.check("piston_extend" not in kinds, "活塞面向侧的电源无效", kinds)

    piston_back = [
        "setblock 0 64 1 minecraft:piston[facing=east]",
        "setblock -1 64 1 minecraft:redstone_block",
    ]
    result = Simulator(world_from_commands(piston_back)).run([], max_ticks=6)
    kinds = [item["kind"] for item in result["mechanical_events"]]
    checks.check("piston_extend" in kinds, "活塞背面电源有效", kinds)


def test_comparator_side():
    checks = Checks("comparator-side")
    side_powder = [
        "setblock 0 64 0 minecraft:comparator[facing=east,mode=subtract]",
        "setblock 1 64 0 minecraft:redstone_block",
        "setblock -1 64 0 minecraft:note_block[note=0]",
        "setblock 0 64 1 minecraft:redstone_wire",
        "setblock 0 64 2 minecraft:redstone_block",
    ]
    result = Simulator(world_from_commands(side_powder)).run([], max_ticks=10)
    checks.check(len(result["events"]) == 0,
                 "比较器侧输入接受激活粉", result["events"])

    side_lever = [
        "setblock 0 64 0 minecraft:comparator[facing=east,mode=subtract]",
        "setblock 1 64 0 minecraft:redstone_block",
        "setblock -1 64 0 minecraft:note_block[note=0]",
        "setblock 0 64 1 minecraft:lever[face=ceiling,powered=true]",
        "setblock 0 65 1 minecraft:stone",
    ]
    result = Simulator(world_from_commands(side_lever)).run([], max_ticks=10)
    checks.check(len(result["events"]) == 1,
                 "比较器侧输入忽略拉杆", result["events"])


def test_storage_and_support():
    checks = Checks("storage-support")
    empty = parse_block("minecraft:chest")
    checks.check(storage_signal(empty, (0, 0, 0)) == 0, "空容器读数为 0")
    full = parse_block(
        'minecraft:chest{Items:[{id:"minecraft:stone",Count:64b}]}')
    value = storage_signal(full, (0, 0, 0))
    checks.check(1 <= value <= 15, "容器装载度读数为 1-15", value)
    cake = parse_block("minecraft:cake[bites=3]")
    checks.check(storage_signal(cake, (0, 0, 0)) == 8, "蛋糕读数 14-2*bites")
    composter = parse_block("minecraft:composter[level=5]")
    checks.check(storage_signal(composter, (0, 0, 0)) == 5, "堆肥桶读数")
    new_format = parse_block(
        'minecraft:chest{Items:[{slot:0b,id:"minecraft:stone",count:64}]}')
    checks.check(1 <= storage_signal(new_format, (0, 0, 0)) <= 15,
                 "1.20.5+ 小写 count 的容器 NBT 也能读取")
    invalid = parse_block("minecraft:redstone_wire[dot=true]")
    checks.check(bool(validate_block(invalid)),
                 "非法方块属性会被校验（dot 不是红石线状态）")

    checks.check(supports_dust(parse_block("minecraft:glass")),
                 "玻璃顶面可以承载粉")
    checks.check(not supports_dust(parse_block("minecraft:oak_fence")),
                 "栅栏不能承载粉")
    checks.check(supports_dust(parse_block("minecraft:oak_slab[type=top]")),
                 "上半砖可以承载粉")
    checks.check(not supports_dust(parse_block("minecraft:oak_slab[type=bottom]")),
                 "下半砖不能承载粉")
    checks.check(supports_dust(parse_block("minecraft:oak_stairs[half=top]")),
                 "倒置楼梯可以承载粉")
    checks.check(supports_dust(parse_block("minecraft:hopper")),
                 "漏斗顶面可以承载粉")
    checks.check(supports_dust(parse_block("minecraft:copper_bulb")),
                 "铜灯顶面可以承载粉")
    checks.check(not supports_dust(parse_block("minecraft:oak_leaves")),
                 "树叶不能承载粉")


def test_piston_push_pull():
    checks = Checks("piston-push-pull")
    push = [
        "setblock 0 64 0 minecraft:piston[facing=west]",
        "setblock 1 64 0 minecraft:redstone_block",
        "setblock -1 64 0 minecraft:white_wool",
    ]
    simulator = Simulator(world_from_commands(push))
    result = simulator.run([], max_ticks=6)
    kinds = [item["kind"] for item in result["mechanical_events"]]
    checks.check("piston_extend" in kinds, "活塞被背面红石块激活", kinds)
    checks.check(simulator.world[(-1, 64, 0)]["id"] == "piston_head",
                 "活塞头占据前方格", simulator.world.get((-1, 64, 0)))
    checks.check(simulator.world[(-2, 64, 0)]["id"] == "white_wool",
                 "被推动的羊毛前进一格")

    pull = [
        "setblock 0 64 0 minecraft:sticky_piston[facing=west]",
        "setblock 1 64 0 minecraft:lever[face=floor,facing=east,powered=false]",
        "setblock -1 64 0 minecraft:white_wool",
    ]
    simulator = Simulator(world_from_commands(pull))
    result = simulator.run([], max_ticks=30,
                           tick_inputs={0: {(1, 64, 0): True},
                                        12: {(1, 64, 0): False}})
    kinds = [item["kind"] for item in result["mechanical_events"]]
    checks.check("piston_retract" in kinds, "黏性活塞断电后收回", kinds)
    checks.check(simulator.world[(-1, 64, 0)]["id"] == "white_wool",
                 "黏性活塞把羊毛拉回")
    checks.check((-2, 64, 0) not in simulator.world, "原位置的方块被清空")

    # 活塞推入红石粉时 Wiki 规则是直接破坏；被删掉的粉不能继续供电。
    broken = [
        "setblock 0 64 0 minecraft:piston[facing=down]",
        "setblock 1 64 0 minecraft:redstone_block",
        "setblock 0 63 0 minecraft:redstone_wire",
        "setblock 0 62 0 minecraft:redstone_block",
    ]
    simulator = Simulator(world_from_commands(broken))
    result = simulator.run([], max_ticks=6)
    checks.check(simulator.world[(0, 63, 0)]["id"] == "piston_head",
                 "活塞头覆盖被破坏的红石粉")
    checks.check((0, 63, 0) not in simulator.dust,
                 "被破坏的粉从粉集合里移除")
    checks.check((0, 63, 0) not in result["final_dust"],
                 "被破坏的粉不再残留电平（不会继续弱充能）")


def test_hopper_transfer():
    checks = Checks("hopper-transfer")
    items = '{Items:[{Slot:0b,id:"minecraft:stone",count:8}]}'
    commands = [
        f"setblock 0 64 0 minecraft:hopper[facing=down]{items}",
        "setblock 0 63 0 minecraft:furnace[facing=west]",
        "setblock 1 63 0 minecraft:comparator[facing=west]",
    ]
    simulator = Simulator(world_from_commands(commands))
    hopper = simulator.containers[(0, 64, 0)]
    furnace = simulator.containers[(0, 63, 0)]
    checks.check(hopper.slots[0] == ("minecraft:stone", 8),
                 "从方块实体 NBT 读出漏斗初始物品", hopper.slots)
    simulator.run([], max_ticks=1)
    checks.check(furnace.slots[0] == ("minecraft:stone", 1),
                 "漏斗一次只移动 1 个物品", furnace.slots)
    cooled = Simulator(world_from_commands(commands))
    cooled.run([], max_ticks=10)
    cooled_furnace = cooled.containers[(0, 63, 0)]
    checks.check(cooled_furnace.slots[0] == ("minecraft:stone", 2),
                 "8 gt 冷却后再移动 1 个", cooled_furnace.slots)
    checks.check(cooled_furnace.signal() >= 1, "熔炉装载度读数大于 0",
                 cooled_furnace.signal())

    locked_commands = [
        f"setblock 0 64 0 minecraft:hopper[facing=down]{items}",
        "setblock 0 63 0 minecraft:furnace[facing=west]",
        "setblock 1 64 0 minecraft:redstone_block",
    ]
    locked = Simulator(world_from_commands(locked_commands))
    locked.run([], max_ticks=20)
    checks.check(locked.containers[(0, 64, 0)].slots[0]
                 == ("minecraft:stone", 8),
                 "红石激活的漏斗被锁定、不转移物品")
    checks.check(locked.containers[(0, 63, 0)].slots[0] is None,
                 "被锁定的漏斗不会向熔炉推物品")


def test_button_and_copper_bulb():
    checks = Checks("button-bulb")
    stone = [
        "setblock 0 63 0 minecraft:stone",
        "setblock 0 64 0 minecraft:stone_button[face=floor,facing=north,powered=false]",
        "setblock 0 65 0 minecraft:redstone_lamp[lit=false]",
    ]
    pressed = Simulator(world_from_commands(stone))
    result = pressed.run([], max_ticks=10,
                         tick_inputs={0: {(0, 64, 0): True}})
    checks.check(result["final_mechanicals"]["lamps"][(0, 65, 0)] is True,
                 "石头按钮按下后保持 20 gt，灯亮")
    expired = Simulator(world_from_commands(stone))
    result = expired.run([], max_ticks=40,
                         tick_inputs={0: {(0, 64, 0): True}})
    checks.check(result["final_mechanicals"]["lamps"][(0, 65, 0)] is False,
                 "20 gt 后按钮自动弹起、灯灭")

    wooden = list(stone)
    wooden[1] = ("setblock 0 64 0 minecraft:oak_button"
                 "[face=floor,facing=north,powered=false]")
    result = Simulator(world_from_commands(wooden)).run(
        [], max_ticks=25, tick_inputs={0: {(0, 64, 0): True}})
    checks.check(result["final_mechanicals"]["lamps"][(0, 65, 0)] is True,
                 "木质按钮 25 gt 时仍保持按下、灯亮")
    result = Simulator(world_from_commands(wooden)).run(
        [], max_ticks=36, tick_inputs={0: {(0, 64, 0): True}})
    checks.check(result["final_mechanicals"]["lamps"][(0, 65, 0)] is False,
                 "木质按钮 30 gt 后弹起、灯在 4 gt 后熄灭")

    bulb = [
        "setblock 0 63 0 minecraft:stone",
        "setblock 0 64 0 minecraft:stone_button[face=floor,facing=north,powered=false]",
        "setblock 0 65 0 minecraft:waxed_copper_bulb[lit=false]",
    ]
    result = Simulator(world_from_commands(bulb)).run(
        [], max_ticks=1, tick_inputs={0: {(0, 64, 0): True}})
    checks.check(result["final_bulbs"][(0, 65, 0)] is False,
                 "铜灯不会在同一个 tick 内翻转")
    result = Simulator(world_from_commands(bulb)).run(
        [], max_ticks=3, tick_inputs={0: {(0, 64, 0): True}})
    checks.check(result["final_bulbs"][(0, 65, 0)] is True,
                 "铜灯在 1 gt 后翻转")


def test_target_reads():
    checks = Checks("target")
    commands = [
        "setblock 0 64 0 minecraft:target",
        "setblock 1 64 0 minecraft:comparator[facing=west]",
    ]
    simulator = Simulator(world_from_commands(commands),
                          inputs={(0, 64, 0): {"power": 12}})
    result = simulator.run([], max_ticks=4)
    checks.check(result["final_comparators"].get((1, 64, 0)) == 12,
                 "比较器读取标靶上的弹射物信号",
                 result["final_comparators"].get((1, 64, 0)))


def main():
    tests = [test_simple_chain, test_dust_decay, test_audit,
             test_volume_and_compare, test_cli, test_conductor_rules,
             test_dust_shapes, test_charge_rules, test_repeater_pulses,
             test_sensor_inputs, test_quasi_and_piston, test_comparator_side,
             test_storage_and_support, test_piston_push_pull,
             test_hopper_transfer, test_button_and_copper_bulb,
             test_target_reads]
    total = 0
    for test in tests:
        print(f"测试：{test.__name__}")
        test()
        total += 1
    print(f"\n全部通过（{total} 组）")


if __name__ == "__main__":
    main()
