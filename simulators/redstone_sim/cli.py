"""独立命令行：对 ``.schem`` 或 setblock 命令跑一次红石模拟。

示例::

    python -m redstone_sim --schem 结构.schem --launch 0,64,0 --ticks 400
    python -m redstone_sim --commands 生成命令.txt --launch 0,64,0 --json
    python -m redstone_sim --schem 结构.schem --launch 0,64,0 --plan plan.json

``--plan`` 与主项目生成器的 plan 结构相同，用于逐 tick 比对；
不提供时只输出模拟到的音符事件。
"""

import argparse
import json
import sys
from types import SimpleNamespace

from .blocks import load_litematic, load_schem, world_from_commands
from .compare import compare
from .report import format_report
from .simulator import Simulator


def _parse_coord(text: str):
    parts = [part.strip() for part in text.split(",")]
    if len(parts) != 3:
        raise ValueError(f"坐标必须是 x,y,z 形式：{text!r}")
    return tuple(int(part) for part in parts)


def _parse_float_coord(text: str):
    parts = [part.strip() for part in text.split(",")]
    if len(parts) != 3:
        raise ValueError(f"坐标必须是 x,y,z 形式：{text!r}")
    return tuple(float(part) for part in parts)


def _load_world(args):
    if args.schem:
        return load_schem(args.schem)
    if args.litematic:
        return load_litematic(args.litematic)
    with open(args.commands, encoding="utf-8") as handle:
        return world_from_commands(handle.read().splitlines())


def _load_plan(path):
    """把 JSON plan 里的 ``note`` 字典还原成可访问 ``key/instrument`` 的对象。"""
    with open(path, encoding="utf-8") as handle:
        plan = json.load(handle)
    for entry in plan.get("notes", []):
        note = entry.get("note")
        if isinstance(note, dict):
            entry["note"] = SimpleNamespace(**note)
    return plan


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m redstone_sim",
        description="独立的 Minecraft 红石结构模拟器（逐游戏 tick 回放）")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--schem", help=".schem 结构文件")
    source.add_argument("--litematic", help="Litematica .litematic 结构文件")
    source.add_argument("--commands", help="setblock 命令文本文件（每行一条）")
    parser.add_argument("--launch", action="append", default=[],
                        help="启动红石块坐标 x,y,z，可重复")
    parser.add_argument("--ticks", type=int, default=2000,
                        help="模拟的游戏 tick 数（默认 2000）")
    parser.add_argument("--player", default=None,
                        help="听者脚底坐标 x,y,z（可选）")
    parser.add_argument("--plan", default=None,
                        help="生成器 plan JSON（可选，用于逐 tick 比对）")
    parser.add_argument("--sound-range", type=float, default=48.0,
                        help="音符盒可听半径（默认 48）")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args(argv)

    try:
        world = _load_world(args)
        launch = [_parse_coord(item) for item in args.launch]
        player = _parse_float_coord(args.player) if args.player else None
    except (OSError, ValueError) as exc:
        print(f"加载失败：{exc}", file=sys.stderr)
        return 2

    if not launch:
        print("需要至少一个 --launch 坐标来启动红石链", file=sys.stderr)
        return 2

    simulation = Simulator(world).run(launch, max_ticks=args.ticks,
                                      initial_player=player)
    result = {
        "blocks": len(world),
        "ticks": args.ticks,
        "events": simulation["events"],
        "player": simulation["player"],
        "initial_player": simulation["initial_player"],
        "powered_repeaters": sorted(simulation["powered_repeaters"] or []),
    }
    if args.plan:
        try:
            plan = _load_plan(args.plan)
        except (OSError, ValueError) as exc:
            print(f"加载 plan 失败：{exc}", file=sys.stderr)
            return 2
        result["comparison"] = compare(plan, simulation,
                                       sound_range=args.sound_range)

    if args.json:
        printable = dict(result)
        printable["powered_repeaters"] = len(result["powered_repeaters"])
        if "comparison" in printable:
            printable["comparison"] = printable["comparison"]["stats"]
        print(json.dumps(printable, ensure_ascii=False, indent=2))
    else:
        print(f"结构方块 {result['blocks']} · 模拟 {result['ticks']} tick · "
              f"音符事件 {len(result['events'])}")
        if result["events"]:
            first = result["events"][0]
            print(f"首个发声：tick {first['game_tick']} @ {first['pos']} "
                  f"音高 {first['pitch']} 音色 {first['instrument']}")
        if "comparison" in result:
            print(format_report(result["comparison"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
