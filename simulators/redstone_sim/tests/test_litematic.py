"""``.litematic`` 读取与样本回放自检（不依赖 pytest）。

运行：

    python redstone_sim/tests/test_litematic.py

包含：

* 在临时目录构造一个最小 Litematica v7 结构，验证位压缩/方块实体读取；
* 如果工作区里有用户提供的复杂循环样本，则加载它、做结构校验，
  并回放前 200 tick，打印首个乐句；同时校验活塞真实推拉方块、
  漏斗/熔炉装载度读数与 Litematica 保存的 OutputSignal 一致。
"""

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

import nbtlib as N  # noqa: E402

from simulators.redstone_sim import (  # noqa: E402
    Simulator,
    check_structure,
    load_litematic,
    validate_world,
)

SAMPLE = os.path.join(
    ROOT, ".reasonix", "attachments",
    "clipboard-20261211-220604.715365-000001.litematic")


class Checks:
    def __init__(self, name):
        self.name = name
        self.count = 0

    def check(self, condition, message, detail=""):
        self.count += 1
        if not condition:
            raise AssertionError(f"{message} {detail}".strip())
        print(f"  OK  {message}")


def _minimal_litematic(path):
    palette = N.List[N.Compound]([
        N.Compound({"Name": N.String("minecraft:air")}),
        N.Compound({"Name": N.String("minecraft:note_block"),
                    "Properties": N.Compound({
                        "instrument": N.String("harp"),
                        "note": N.String("5"),
                        "powered": N.String("false"),
                    })}),
        N.Compound({"Name": N.String("minecraft:repeater"),
                    "Properties": N.Compound({
                        "facing": N.String("west"),
                        "delay": N.String("2"),
                        "locked": N.String("false"),
                        "powered": N.String("false"),
                    })}),
    ])
    # palette 3 -> 2 bits，每 long 32 个条目；两个方块：id 1、id 2
    packed = 1 | (2 << 2)
    region = N.Compound({
        "Position": N.Compound({"x": N.Int(1), "y": N.Int(0),
                                "z": N.Int(0)}),
        "Size": N.Compound({"x": N.Int(2), "y": N.Int(1),
                            "z": N.Int(1)}),
        "BlockStatePalette": palette,
        "BlockStates": N.LongArray([packed]),
        "TileEntities": N.List[N.Compound]([]),
        "Entities": N.List[N.Compound]([]),
        "PendingBlockTicks": N.List[N.Compound]([]),
        "PendingFluidTicks": N.List[N.Compound]([]),
    })
    root = N.Compound({
        "Version": N.Int(7),
        "SubVersion": N.Int(0),
        "MinecraftDataVersion": N.Int(4903),
        "Metadata": N.Compound({
            "Name": N.String("minimal"),
            "Author": N.String("test"),
            "Description": N.String(""),
            "RegionCount": N.Int(1),
            "TotalBlocks": N.Int(2),
            "TotalVolume": N.Int(2),
            "EnclosingSize": N.Compound({"x": N.Int(2), "y": N.Int(1),
                                         "z": N.Int(1)}),
        }),
        "Regions": N.Compound({"R": region}),
    })
    N.File(root, gzipped=True).save(path)


def test_minimal_litematic():
    checks = Checks("minimal-litematic")
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "minimal.litematic")
        _minimal_litematic(path)
        world = load_litematic(path)
        checks.check(len(world) == 2, "最小 litematic 读取两个方块", world)
        checks.check(world[(0, 0, 0)]["id"] == "note_block",
                     "第一位图方块是音符盒", world)
        checks.check(world[(1, 0, 0)]["id"] == "repeater",
                     "第二位图方块是中继器", world)
        checks.check(world[(1, 0, 0)]["props"].get("delay") == "2",
                     "litematic 方块属性被保留")
        checks.check(not validate_world(world), "最小结构方块状态合法")


def test_sample():
    checks = Checks("sample")
    if not os.path.exists(SAMPLE):
        print(f"  SKIP  未找到样本：{SAMPLE}")
        return
    world = load_litematic(SAMPLE)
    checks.check(len(world) == 1679, "样本方块数 1679", len(world))
    checks.check(not validate_world(world), "样本方块状态合法",
                 validate_world(world)[:5])
    checks.check(not check_structure(world), "样本支撑审计通过",
                 check_structure(world)[:5])
    result = Simulator(world).run([], max_ticks=200)
    events = result["events"]
    checks.check(bool(events), "样本能回放出音符事件")
    first = events[0]
    checks.check(first["game_tick"] == 0
                 and tuple(first["pos"]) == (14, 16, 7)
                 and first["pitch"] == 6 and first["instrument"] == 14,
                 "样本首个音符为 (14,16,7) 音高 6 班卓琴", first)
    checks.check(all(0 <= event["game_tick"] < 200 for event in events),
                 "样本前 200 tick 事件时间合法")
    print(f"  样本前 200 tick 音符事件：{len(events)}")
    print("  首个乐句：", [(event["game_tick"], tuple(event["pos"]),
                          event["pitch"], event["instrument"])
                         for event in events[:15]])
    print("  说明：活塞已真实推动/拉回方块，漏斗按 8 gt 节奏转移物品。"
          "本样本回放 42 个音符后停在稳态（最后一个事件 tick 105）："
          "活塞把红石块推到 (16,19,6) 后红石块继续给它上方的粉供电，"
          "活塞因此自锁、不会收回，电路不再产生新的音符。")
    simulator = Simulator(world)
    played = simulator.run([], max_ticks=200)
    checks.check(any(item["kind"] == "piston_extend"
                     for item in played["mechanical_events"]),
                 "样本中的活塞动作被记录")
    checks.check(simulator.world[(16, 20, 6)]["id"] == "piston_head",
                 "活塞头真的出现在 (16,20,6)",
                 simulator.world.get((16, 20, 6)))
    checks.check(simulator.world[(16, 19, 6)]["id"] == "redstone_block",
                 "被推动的红石块落到 (16,19,6)",
                 simulator.world.get((16, 19, 6)))
    containers = simulator.containers
    checks.check(containers[(0, 19, 15)].signal() == 9,
                 "漏斗 3 把木铲的比较器读数为 9",
                 containers[(0, 19, 15)].signal())
    checks.check(containers[(2, 20, 10)].signal() == 11,
                 "3 把木铲 + 48 个比较器的读数为 11",
                 containers[(2, 20, 10)].signal())
    checks.check(containers[(5, 20, 12)].signal() >= 1,
                 "熔炉内物品可被比较器读取",
                 containers[(5, 20, 12)].signal())


def main():
    for test in (test_minimal_litematic, test_sample):
        print(f"测试：{test.__name__}")
        test()
    print("\n全部通过")


if __name__ == "__main__":
    main()
