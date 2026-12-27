"""命令行入口：通过中央调度调用生成模式。

默认 native-lr：保留原谱时间网格，完整生成。旧布局可显式选择。

用法::

    python -m miaunoteblock.fractal 歌曲.nbs
    python -m miaunoteblock.fractal 歌曲.nbs --layout copper --no-save
    python -m miaunoteblock.fractal 歌曲.nbs --tec
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import sys

from .dispatch import generate
from .generators import generator_names
from .nbs import load_song
from .render import save_schem, world_bounds


def _default_output(input_path: str, suffix: str) -> str:
    name = os.path.splitext(os.path.basename(input_path))[0]
    return os.path.join("out", f"{name}_{suffix}.schem")


def _normalize(world):
    xs = [pos[0] for pos in world]
    ys = [pos[1] for pos in world]
    zs = [pos[2] for pos in world]
    dx, dy, dz = -min(xs), -min(ys), -min(zs)
    return {(x + dx, y + dy, z + dz): block
            for (x, y, z), block in world.items()}


def _print_report(report: dict) -> None:
    print("=" * 72)
    print(f"{report['song']}")
    print(f"  生成模式     : {report['layout']}")
    print(f"  原始音符     : {report['notes']}（原谱 tick {report['ticks']}）")
    if report['layout'] in ('native-lr', 'dense'):
        m = report['meta']
        print(f"  电路         : {m['circuit']}，拉杆 {m['lever']}，固定前摇 {m['sound_lead_gt']} gt")
        print(f"  建议刻速     : /tick rate {m['tick_rate']:g}，最远音符 {m['radius']} 格")
    print(f"  边界体积     : {report['size'][0]} × {report['size'][1]} × "
          f"{report['size'][2]} = {report['volume']}")
    print(f"  方块总数     : {report['blocks']}")
    print(f"  音符盒       : {report['note_blocks']}")
    print(f"  中继器       : {report['repeaters']}")
    print(f"  输出         : {report['output']}")
    print("=" * 72)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m miaunoteblock.fractal",
        description="NBS → 红石结构（原谱全曲、铜灯分支、有限回环）")
    parser.add_argument("song", help="NBS 文件路径")
    parser.add_argument("--layout", choices=generator_names(),
                        default="dense", help="生成模式（默认 dense LR-first，高复用逻辑结构）")
    parser.add_argument("--per-tick", type=int, default=3,
                        help="每条 lane 每 tick 最多音符数")
    parser.add_argument("--max-ticks", type=int, default=None,
                        help="song 模式的原谱 tick 上限，默认全曲；native-lr 和 dense 始终全曲")
    parser.add_argument("--out", default=None, help="输出 .schem 路径")
    parser.add_argument('--force', action='store_true', help='dense 超出 46 格听距时直接保存全曲')
    parser.add_argument('--dense-strategy', choices=('auto','lr-only','pair-only','compact-only'),
                        default='lr-only', help='dense 结构选择：自动、只生成 LR 逻辑、只生成 Pair LR 或只生成 Compact')
    parser.add_argument("--no-save", action="store_true", help="只统计不保存")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--tec", action="store_true",
                        help="只做 TEC 分解与可行性报告")
    parser.add_argument("--analyze", action="store_true",
                        help="只做逻辑分支分析：周期/变体/局部重复段")
    args = parser.parse_args(argv)

    song = load_song(args.song, native_ticks=True)
    if getattr(song, 'warnings', None) and not args.json:
        print(f'警告：发现 {len(song.warnings)} 个音色/音域问题，已自动规范到 Minecraft 音域。',
              file=sys.stderr)
    if args.max_ticks is not None and args.max_ticks < min(1000, max(song.length, song.redstone_ticks)):
        parser.error('截断至少保留原谱 1000 tick，短曲须完整')
    if not song.notes:
        print("没有可播放的音符（乐器超出原版 0–19）", file=sys.stderr)
        return 2

    if args.analyze:
        from .logic.analyze import analyze_song, find_repeats
        from .logic.sustain import sustain_report
        from .logic.reuse import plan_reuse
        from .logic.lr_fit import analyze_lr
        analysis = analyze_song(song)
        repeats = find_repeats(song)
        sustains = sustain_report(song)
        reuse = plan_reuse(song, window=16, lanes=7)
        lr = analyze_lr(song)
        data = {
            "song": args.song,
            "ticks": analysis.get("ticks"),
            "analysis": {k: v for k, v in analysis.items()
                         if k not in ("plan", "seqs")},
            "plan": analysis["plan"].report() if "plan" in analysis else None,
            "repeats": [r.report() for r in repeats[:20]],
            "sustains": sustains,
            "reuse": reuse.report(),
            "lr": {k: v for k, v in lr.items()
                   if k not in ("module_plan", "nested")},
            "module_plan": lr["module_plan"],
        }
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0

    if args.tec:
        from .copper_head import estimate
        data = estimate(song)
        print(f"{args.song}")
        print(f"  音符 {data['notes']} · 覆盖 {data['covered'] / max(1, data['notes']):.1%}"
              f" · 残余 {data['residual']} · 共享头音符 {data['shared_notes']}")
        for layer in data["layers"]:
            print(f"    d={layer['d']:<4} 头={layer['kernel_notes']:<5}"
                  f" span={layer['span']:<5} 脉冲={layer['pulses']:<3}"
                  f" 共享={'是' if layer['feasible'] else '否'}"
                  f" 省盒={layer['saved_boxes']}")
        print(f"  预计音符盒 {data['estimated_note_boxes']} / 输入 {data['input_notes']}")
        return 0

    result = generate(song, args.layout,
                      {"per_tick": max(1, args.per_tick),
                       "max_ticks": args.max_ticks or song.redstone_ticks,
                       "dense_strategy": args.dense_strategy})
    if not result.world:
        meta = result.meta or {}
        print(f"没有生成结构：{meta.get('error', '空世界')}", file=sys.stderr)
        if args.json:
            print(json.dumps(meta, ensure_ascii=False, indent=2, default=str))
        return 3
    world = result.world if args.layout in ('native-lr', 'dense') else _normalize(result.world)
    bounds = world_bounds(world)
    counts = collections.Counter(block.split('[', 1)[0] for block in world.values())
    output = args.out or _default_output(args.song, args.layout)
    report = {
        "song": args.song,
        "layout": args.layout,
        "notes": len(song.notes),
        "ticks": max(song.length, song.redstone_ticks),
        "size": bounds["size"],
        "volume": bounds["volume"],
        "blocks": sum(counts.values()),
        "note_blocks": counts.get("minecraft:note_block", 0),
        "repeaters": counts.get("minecraft:repeater", 0),
        "launch": [list(pos) for pos in result.launch],
        "output": output,
    }
    if result.meta:
        report["meta"] = result.meta
    if not args.no_save:
        if args.layout == 'dense' and result.meta['radius'] >= 46 and not args.force:
            print(f"最远音符 {result.meta['radius']:.2f} 格，可能听不全。强制保存全曲？[y/N] ",
                  file=sys.stderr, end='', flush=True)
            try:
                confirmed = input().strip().lower() in ('y', 'yes', '是')
            except (EOFError, OSError):
                confirmed = False
            if not confirmed:
                print('已取消保存。非交互运行可加 --force。', file=sys.stderr)
                if args.json:
                    print(json.dumps(dict(report, saved=False), ensure_ascii=False))
                return 4
        save_schem(world, output)
        report["saved"] = True

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
