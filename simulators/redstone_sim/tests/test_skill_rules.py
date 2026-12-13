"""基于 AGNETS.md（红石 SKILL）的规则级单元测试。

不依赖 pytest，直接运行：

    python redstone_sim/tests/test_skill_rules.py

测试按 SKILL 章节组织，覆盖充能三态、机械激活、红石粉、传输元件、
火把/铜灯、常见事故与静态审计。与 ``test_simulator.py`` 互补：
后者偏端到端与 CI，本文件偏逐条规则推导。
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from simulators.redstone_sim import (  # noqa: E402
    Simulator,
    check_dust_endpoints,
    check_power_paths,
    check_structure,
    dust_power_faces,
    world_from_commands,
)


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


# ── §2 方块的三种状态 ──────────────────────────────────────

def test_charge_states():
    checks = Checks("charge-states")

    # 强充能方块 -> 上方粉有电
    strong = [
        "setblock 0 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 1 64 0 minecraft:stone",
        "setblock 1 65 0 minecraft:redstone_wire",
        "setblock 2 65 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 3 65 0 minecraft:note_block[note=0]",
    ]
    events = simulate(strong, [(-1, 64, 0)])["events"]
    checks.check(len(events) == 1, "强充能方块给粉供电", events)

    # 弱充能方块 -> 正下方粉仍然不亮
    weak = [
        "setblock 0 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 1 64 0 minecraft:redstone_wire",
        "setblock 2 64 0 minecraft:redstone_wire",
        "setblock 3 64 0 minecraft:stone",
        "setblock 3 63 0 minecraft:redstone_wire",
        "setblock 4 63 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 5 63 0 minecraft:note_block[note=0]",
    ]
    events = simulate(weak, [(-1, 64, 0)])["events"]
    checks.check(len(events) == 0, "弱充能方块不会给下方粉供电", events)

    # 仅被激活的红石灯不能给背对它的中继器供能
    activated = [
        "setblock 1 64 0 minecraft:redstone_lamp",
        "setblock 1 64 1 minecraft:redstone_block",
        "setblock 2 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 3 64 0 minecraft:note_block[note=0]",
    ]
    events = simulate(activated)["events"]
    checks.check(len(events) == 0, "仅被激活的灯不能供能中继器", events)

    # 被强充能的红石灯可以供能背对它的中继器
    charged_lamp = [
        "setblock 0 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 1 64 0 minecraft:redstone_lamp",
        "setblock 2 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 3 64 0 minecraft:note_block[note=0]",
    ]
    events = simulate(charged_lamp, [(-1, 64, 0)])["events"]
    checks.check(len(events) == 1, "被充能的灯可以供能中继器", events)


# ── §3 机械激活与例外 ──────────────────────────────────────

def test_mechanical_activation():
    checks = Checks("mechanical-activation")

    # 1. 毗邻开启电源
    rule1 = [
        "setblock 0 64 0 minecraft:note_block[note=0]",
        "setblock 0 64 1 minecraft:redstone_block",
    ]
    events = simulate(rule1)["events"]
    checks.check(len(events) == 1, "规则 1：毗邻电源激活", events)

    # 2. 毗邻被充能方块
    rule2 = [
        "setblock 0 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 1 64 0 minecraft:stone",
        "setblock 1 64 1 minecraft:note_block[note=0]",
    ]
    events = simulate(rule2, [(-1, 64, 0)])["events"]
    checks.check(len(events) == 1, "规则 2：毗邻充能方块激活", events)

    # 3. 指向它的中继器
    rule3 = [
        "setblock 0 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 1 64 0 minecraft:note_block[note=0]",
    ]
    events = simulate(rule3, [(-1, 64, 0)])["events"]
    checks.check(len(events) == 1, "规则 3：中继器输出端激活", events)

    # 4. 粉端点指向它
    rule4 = [
        "setblock 0 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 1 64 0 minecraft:redstone_wire",
        "setblock 2 64 0 minecraft:note_block[note=0]",
    ]
    events = simulate(rule4, [(-1, 64, 0)])["events"]
    checks.check(len(events) == 1, "规则 4：粉端点指向激活", events)

    # 附着在自己身上的火把不激活
    attached_torch = [
        "setblock 0 64 0 minecraft:note_block[note=0]",
        "setblock 1 64 0 minecraft:redstone_wall_torch[facing=east,lit=true]",
    ]
    events = simulate(attached_torch)["events"]
    checks.check(len(events) == 0, "附着火把不激活附着的方块", events)

    # 活塞面向侧的火把无效
    piston_torch = [
        "setblock 0 64 0 minecraft:piston[facing=east]",
        "setblock 1 64 0 minecraft:redstone_torch[lit=true]",
    ]
    result = simulate(piston_torch)
    kinds = [item["kind"] for item in result["mechanical_events"]]
    checks.check("piston_extend" not in kinds,
                 "活塞面向侧的火把不激活活塞", kinds)


# ── §5 红石粉：16 格断链与压线 ─────────────────────────────

def test_dust_reach_and_pinching():
    checks = Checks("dust-reach-pinching")

    # 15 格粉（末端强度 1）可以驱动中继器
    reach15 = ["setblock 0 64 0 minecraft:redstone_block"]
    reach15 += [f"setblock {x} 64 0 minecraft:redstone_wire"
                for x in range(1, 16)]
    reach15 += [
        "setblock 16 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 17 64 0 minecraft:note_block[note=0]",
    ]
    events = simulate(reach15)["events"]
    checks.check(len(events) == 1, "第 15 格粉仍有信号", events)

    # 第 16 格强度 0，断链
    reach16 = ["setblock 0 64 0 minecraft:redstone_block"]
    reach16 += [f"setblock {x} 64 0 minecraft:redstone_wire"
                for x in range(1, 17)]
    reach16 += [
        "setblock 17 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 18 64 0 minecraft:note_block[note=0]",
    ]
    events = simulate(reach16)["events"]
    checks.check(len(events) == 0, "第 16 格粉强度 0，断链", events)

    # 斜向上爬时上方是导体 -> 压线
    pinched = Simulator(world_from_commands([
        "setblock 0 64 0 minecraft:redstone_wire",
        "setblock 1 64 0 minecraft:stone",
        "setblock 1 65 0 minecraft:redstone_wire",
    ]))
    checks.check((1, 65, 0) not in pinched.network.near[(0, 64, 0)],
                 "导体压线时斜向连接断开")

    # 上方是玻璃（非导体）-> 不压线
    clear = Simulator(world_from_commands([
        "setblock 0 64 0 minecraft:redstone_wire",
        "setblock 1 64 0 minecraft:glass",
        "setblock 1 65 0 minecraft:redstone_wire",
    ]))
    checks.check((1, 65, 0) in clear.network.near[(0, 64, 0)],
                 "非导体不压线，斜向连接保留")


# ── §6 传输元件 ────────────────────────────────────────────

def test_repeater_locking():
    checks = Checks("repeater-locking")
    # B 先输出高并指向 A 的侧面；A 随后收到输入时应被锁存，输出保持低
    world = [
        "setblock 1 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 2 64 0 minecraft:note_block[note=0]",
        "setblock 1 64 2 minecraft:redstone_block",
        "setblock 1 64 1 minecraft:repeater[facing=south,delay=1]",
    ]
    inputs = {tick: {(0, 64, 0): 15} for tick in range(5, 20)}
    result = simulate(world, tick_inputs=inputs, ticks=20)
    checks.check(len(result["events"]) == 0,
                 "被侧面中继器锁存时输出保持低", result["events"])


def test_comparator_modes():
    checks = Checks("comparator-modes")
    compare_world = [
        "setblock 0 64 0 minecraft:comparator[facing=east,mode=compare]",
        "setblock 1 64 0 minecraft:redstone_block",
        "setblock 0 64 1 minecraft:redstone_block",
        "setblock -1 64 0 minecraft:note_block[note=0]",
    ]
    events = simulate(compare_world)["events"]
    checks.check(len(events) == 1, "比较模式 A>=B 输出 A", events)

    subtract_world = [
        "setblock 0 64 0 minecraft:comparator[facing=east,mode=subtract]",
        "setblock 1 64 0 minecraft:redstone_block",
        "setblock 0 64 1 minecraft:redstone_block",
        "setblock -1 64 0 minecraft:note_block[note=0]",
    ]
    events = simulate(subtract_world)["events"]
    checks.check(len(events) == 0, "作差模式 max(A-B,0)", events)


def test_bulb_and_torch():
    checks = Checks("bulb-torch")
    # 铜灯持续通电只翻转一次；比较器读亮 15
    bulb = [
        "setblock 0 64 0 minecraft:copper_bulb",
        "setblock 1 64 0 minecraft:redstone_block",
        "setblock 0 64 1 minecraft:comparator[facing=north]",
        "setblock 0 64 2 minecraft:note_block[note=0]",
    ]
    result = simulate(bulb, ticks=24)
    checks.check(result["final_bulbs"][(0, 64, 0)] is True,
                 "铜灯被持续通电后保持亮")
    checks.check(len(result["events"]) == 1,
                 "铜灯只翻转一次，下游只响一次", result["events"])

    # 火把插在玻璃上：非导体永不熄灭
    glass_torch = [
        "setblock 0 63 0 minecraft:glass",
        "setblock 0 64 0 minecraft:redstone_torch[lit=true]",
        "setblock 1 64 0 minecraft:note_block[note=0]",
    ]
    result = simulate(glass_torch, ticks=20)
    checks.check(result["final_torches"][(0, 64, 0)] is True,
                 "玻璃上的火把不会熄灭")

    # 火把放在红石块上：2 gt 后永久熄灭
    block_torch = [
        "setblock 0 63 0 minecraft:redstone_block",
        "setblock 0 64 0 minecraft:redstone_torch[lit=true]",
        "setblock 1 64 0 minecraft:note_block[note=0]",
    ]
    result = simulate(block_torch, ticks=10)
    checks.check(result["final_torches"][(0, 64, 0)] is False,
                 "红石块上的火把永久熄灭")


# ── §7 常见事故清单 ────────────────────────────────────────

def test_accident_checklist():
    checks = Checks("accident-checklist")

    # 强充能方块 -> 相邻导体 -> 机械：第二段导体不被充能，活塞不动
    indirect = [
        "setblock 0 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 1 64 0 minecraft:stone",
        "setblock 1 64 1 minecraft:stone",
        "setblock 1 64 2 minecraft:piston[facing=east]",
    ]
    result = simulate(indirect, [(-1, 64, 0)])
    kinds = [item["kind"] for item in result["mechanical_events"]]
    checks.check("piston_extend" not in kinds,
                 "强充能方块隔一个导体不能推动活塞", kinds)

    # 音符盒头顶有方块 -> 闷音
    muted = [
        "setblock 0 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 1 64 0 minecraft:note_block[note=0]",
        "setblock 1 65 0 minecraft:stone",
    ]
    events = simulate(muted, [(-1, 64, 0)])["events"]
    checks.check(len(events) == 0, "音符盒头顶有方块时闷音", events)

    # 红石粉铺到第 16 格断链（上文已测，这里检查审计也能发现无源段）
    unpowered = world_from_commands([
        "setblock 0 64 0 minecraft:redstone_wire",
        "setblock 1 64 0 minecraft:redstone_wire",
    ])
    report = check_power_paths(unpowered)
    checks.check(report["components"] == 1, "无源粉段被审计发现", report)


# ── §8 静态审计谓词 ────────────────────────────────────────

def test_audit_predicates():
    checks = Checks("audit-predicates")
    side_note = world_from_commands([
        "setblock 0 64 0 minecraft:redstone_wire",
        "setblock 1 64 0 minecraft:redstone_wire",
        "setblock 2 64 0 minecraft:redstone_wire",
        "setblock 1 64 1 minecraft:note_block[note=0]",
    ])
    checks.check(check_dust_endpoints(side_note)["count"] == 1,
                 "一字粉侧面的音符盒被审计发现")

    on_fence = world_from_commands([
        "setblock 0 63 0 minecraft:oak_fence",
        "setblock 0 64 0 minecraft:redstone_wire",
    ])
    checks.check(any("缺少合法支撑" in item for item in check_structure(on_fence)),
                 "栅栏上的粉被判定为缺少支撑")

    on_glass = world_from_commands([
        "setblock 0 63 0 minecraft:glass",
        "setblock 0 64 0 minecraft:redstone_wire",
    ])
    checks.check(not check_structure(on_glass),
                 "玻璃上的粉支撑合法")


def test_lamp_charging():
    checks = Checks("lamp-charging")
    # 弱充能灯：粉端点指向灯，灯亮，背后中继器导通
    weak = [
        "setblock 0 64 0 minecraft:redstone_block",
        "setblock 1 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 2 64 0 minecraft:redstone_wire",
        "setblock 3 64 0 minecraft:redstone_wire",
        "setblock 4 64 0 minecraft:redstone_lamp",
        "setblock 5 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 6 64 0 minecraft:note_block[note=0]",
        # 弱充能灯正上方再放一段粉：它不应该被供电
        "setblock 4 65 0 minecraft:redstone_wire",
        "setblock 4 65 1 minecraft:repeater[facing=north,delay=1]",
        "setblock 4 65 2 minecraft:note_block[note=1]",
    ]
    result = simulate(weak, [(-1, 64, 0)], ticks=20)
    checks.check(result["final_mechanicals"]["lamps"].get((4, 64, 0)) is True,
                 "弱充能灯会亮")
    by_pos = {}
    for event in result["events"]:
        by_pos.setdefault(tuple(event["pos"]), []).append(event)
    checks.check(len(by_pos.get((6, 64, 0), [])) == 1,
                 "弱充能灯能导通背后的中继器", result["events"])
    checks.check(len(by_pos.get((4, 65, 2), [])) == 0,
                 "弱充能灯不能给上方粉供电", result["events"])

    # 强充能灯：中继器输出正对灯，灯亮，并且能给正上方的粉供电
    strong = [
        "setblock 0 64 0 minecraft:redstone_block",
        "setblock 1 64 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 2 64 0 minecraft:redstone_lamp",
        "setblock 2 65 0 minecraft:redstone_wire",
        "setblock 3 65 0 minecraft:repeater[facing=west,delay=1]",
        "setblock 4 65 0 minecraft:note_block[note=2]",
    ]
    result = simulate(strong, [(-1, 64, 0)], ticks=20)
    checks.check(result["final_mechanicals"]["lamps"].get((2, 64, 0)) is True,
                 "强充能灯会亮")
    events = [event for event in result["events"]
              if tuple(event["pos"]) == (4, 65, 0)]
    checks.check(len(events) == 1,
                 "强充能灯能给正上方的粉供电", result["events"])


def main():
    tests = [
        test_charge_states,
        test_mechanical_activation,
        test_dust_reach_and_pinching,
        test_repeater_locking,
        test_comparator_modes,
        test_bulb_and_torch,
        test_lamp_charging,
        test_accident_checklist,
        test_audit_predicates,
    ]
    for test in tests:
        print(f"测试：{test.__name__}")
        test()
    print(f"\n全部通过（{len(tests)} 组）")


if __name__ == "__main__":
    main()
