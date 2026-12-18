"""LR 模板封装 + 结构分发的回归测试。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from miaunoteblock.fractal.logic.templates import (  # noqa: E402
    LR, available, build_structure, get, place)

PASSED = 0


def check(condition: bool, message: str) -> None:
    global PASSED
    if not condition:
        raise AssertionError(message)
    PASSED += 1


def test_available() -> None:
    print("测试 1：全部 LR 参考件可加载")
    names = available()
    check(len(names) == 19, f"应加载 19 个模板，实际 {len(names)}")
    expect = {
        "LR1": (43, (16, 1, 8), 27),
        "LR-Loop-11gt": (18, (9, 1, 10), 2),
        "LR-Loop-14gt": (17, (8, 1, 8), 2),
        "LR-2jz": (22, (13, 1, 8), 0),
    }
    for name, (blocks, size, notes) in expect.items():
        t = get(name)
        check(len(t.blocks) == blocks, f"{name} 方块数应为 {blocks}")
        check(t.size == size, f"{name} 尺寸应为 {size}，实际 {t.size}")
        check(len(t.notes) == notes, f"{name} 音符数应为 {notes}")
    check(LR["LR1"].name == "LR1", "LR[...] 惰性访问应可用")


def test_place_origin() -> None:
    print("测试 2：place 的 origin 偏移")
    t = get("LR-Loop-11gt")
    world = {}
    written = place(world, t, origin=(10, 5, -3))
    check(len(written) == len(t.blocks), "写入数量应等于模板方块数")
    check(all(x >= 10 and y >= 5 and z >= -3 for x, y, z in written),
          "所有坐标应在 origin 之后")


def test_overrides() -> None:
    print("测试 3：overrides 只改属性")
    t = get("LR-Loop-11gt")
    world = {}
    place(world, t, overrides={(2, 0, 3): {"delay": "3"}})
    check("delay=3" in world[(2, 0, 3)], "delay 应被覆盖为 3")
    check("delay=4" in t.blocks[(2, 0, 3)], "修改后缓存的模板应不变")
    check(world[(3, 0, 3)] == t.blocks[(3, 0, 3)],
          "未覆盖的坐标应保持原样")


def test_notes_order() -> None:
    print("测试 4：notes 按坐标序替换（不会错位）")
    t = get("LR1")
    world = {}
    place(world, t, notes=[45, 46, 47, 48, 49])
    values = [world[pos].split("note=")[1].split(",")[0] for pos in t.notes]
    check(values[:5] == ["45", "46", "47", "48", "49"],
          f"前五个音符应为 45..49，实际 {values[:5]}")
    check(all(v == "49" for v in values[5:]), "超出列表的音符应用最后一个值")


def test_structures() -> None:
    print("测试 5：自有结构分发")
    column = build_structure("note_column", x=0, tones=[(0, 33), (0, 35)])
    check(len(column) >= 2, "note_column 应产出至少两个音符")
    sustain = build_structure("sustain", tone=(0, 35), length=13)
    check(len(sustain) > 20, "sustain 结构应有足够方块")
    timeline = build_structure("timeline", ticks=20, ticks_per_row=10)
    check(len(timeline) > 20, "timeline 应产出方块")
    try:
        build_structure("nope")
    except ValueError:
        check(True, "未知结构应抛 ValueError")
    else:
        check(False, "未知结构应抛 ValueError")


def main() -> int:
    for case in (test_available, test_place_origin, test_overrides,
                 test_notes_order, test_structures):
        case()
    print(f"全部测试通过（{PASSED} 条断言）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
