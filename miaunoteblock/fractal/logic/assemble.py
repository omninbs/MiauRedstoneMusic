"""拼装器：把「优化后 NBS + 分解报告」拼成完整世界。

流程（对应 `logic-plan` §30–§36 的结论）：

1. **主体**：`build_linear_song` 按 tick 铺中继器 + 3 音列（这条路径 Paper
   全曲验证过）；
2. **Loop 段**：按 `loops[*]` 的 `start/notes` 贴 `build_loop_single_pulse`
   （模板来自 LR-Loop，delay 由 `loop_for_length` 的实测表决定），每个段
   一条独立触发链，先摆在 lane 外侧的专用 Z 区；
3. **分支段**：LR1 需要把共享前缀和两个变体接到同一时序上，当前版本**只
   统计不拼装**（`branches_skipped`），避免产出语义错误的电路。

输出统计里的 `size` 就是「拼装后的实际包围盒」——这是判断能否进
100×100×100 的直接依据（主体未折叠时必然是长条）。

用法::

    python -m miaunoteblock.fractal.logic.assemble 歌曲.nbs [输出目录]
"""

from __future__ import annotations

import json
import os
import sys
from typing import Dict, List, Optional, Tuple

from ..nbs import Song, load_song
from ..render import save_schem
from .loop import (LoopPlan, build_loop_extended, build_loop_single_pulse,
                   loop_for_length)
from .lr_fit import analyze_lr, loop_cover
from .song import build_linear_song

Coord = Tuple[int, int, int]

#: Loop 结构在 lane 外侧的 Z 间距（LR-Loop 结构 z 深 9–10）
LOOP_Z_GAP = 10
#: Loop 区按 Z 分几层轮转（每段独立一行会把 Z 撑到几千格）
LOOP_Z_LANES = 4
#: lane 之间留的间隔
LANE_GAP = 4


def loop_world_from_plan(plan: LoopPlan) -> Dict[Coord, str]:
    """无按钮版 Loop（与 `build_loop_single_pulse` 同结构，只是不接触发链）。"""
    from .loop import loop_blocks
    world, _trigger = loop_blocks(plan)
    for (x, y, z) in list(world):
        if (x, y - 1, z) not in world:
            world[(x, y - 1, z)] = "minecraft:smooth_stone"
    return world


def assemble(song_path: str, decompose: Optional[dict] = None,
             out_path: Optional[str] = None,
             tick_rate: float = 10.0,
             max_ticks: Optional[int] = None) -> Tuple[Dict[Coord, str], dict]:
    """拼装整曲，返回 ``(world, stats)``；``out_path`` 非空时顺便存 schem。"""
    song = load_song(song_path, tick_rate=tick_rate)
    report = decompose or analyze_lr(song)
    ticks = max_ticks or song.redstone_ticks

    body, launch, body_stats = build_linear_song(song, max_ticks=ticks)
    world: Dict[Coord, str] = dict(body)

    lanes = int(body_stats["lanes"])
    z_cursor = lanes * LANE_GAP + 4
    placed = 0
    skipped: List[dict] = []
    for index, item in enumerate(report.get("loops", [])):
        z_row = z_cursor + (index % LOOP_Z_LANES) * LOOP_Z_GAP
        # 判定侧用的是 loop_cover（允许部分覆盖），这里必须同口径，
        # 否则「可覆盖但非精确」的段会被误跳（Never 曾因此丢 122 段）。
        cover = loop_cover(int(item["notes"]))
        plan = loop_for_length(int(item["notes"]))
        if cover is None and plan is None:
            skipped.append({"reason": "no-plan", "notes": item["notes"]})
            continue
        if plan is not None:
            loop_world, _button = build_loop_single_pulse(plan)
        else:
            covered, version, delay_a, delay_b, pairs = cover
            plan = LoopPlan(version, delay_a, delay_b, covered,
                            2 * (covered - 1))
            loop_world = (build_loop_extended(plan, pairs) if pairs
                          else loop_world_from_plan(plan))
        offset_x = -2 * int(item["start"])
        for (x, y, z), block in loop_world.items():
            world[(x + offset_x, y, z_row + z)] = block
        placed += 1

    xs = [p[0] for p in world]
    ys = [p[1] for p in world]
    zs = [p[2] for p in world]
    size = (max(xs) - min(xs) + 1, max(ys) - min(ys) + 1, max(zs) - min(zs) + 1)
    stats = {
        "song": song_path,
        "ticks": ticks,
        "notes": len(song.notes),
        "lanes": lanes,
        "loops_planned": len(report.get("loops", [])),
        "loops_placed": placed,
        "loops_skipped": skipped,
        "branches_planned": len(report.get("branches", [])),
        "branches_skipped": len(report.get("branches", [])),
        "blocks": len(world),
        "note_blocks": sum(1 for b in world.values()
                           if b.startswith("minecraft:note_block")),
        "size": list(size),
        "volume": size[0] * size[1] * size[2],
        "launch": [list(pos) for pos in launch],
        "within_100_cube": max(size) <= 100,
    }
    if out_path:
        save_schem(world, out_path)
        stats["written"] = os.path.abspath(out_path)
    return world, stats


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("用法: python -m miaunoteblock.fractal.logic.assemble "
              "<song.nbs> [输出目录] [--ticks N]")
        return 2
    song_path = argv[0]
    out_dir = argv[1] if len(argv) > 1 and not argv[1].startswith("--") else None
    max_ticks = None
    if "--ticks" in argv:
        max_ticks = int(argv[argv.index("--ticks") + 1])
    out_path = None
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        name = os.path.splitext(os.path.basename(song_path))[0]
        out_path = os.path.join(out_dir, f"{name}_assembled.schem")
    _world, stats = assemble(song_path, out_path=out_path,
                             max_ticks=max_ticks)
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
