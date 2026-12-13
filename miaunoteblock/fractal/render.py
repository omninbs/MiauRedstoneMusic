"""把布局渲染成世界字典，再导出 setblock 命令或 ``.schem``。"""

from __future__ import annotations

import os
from typing import Dict, Iterable, Optional, Tuple

Coord = Tuple[int, int, int]


def render(layout, origin: Coord = (0, 0, 0)) -> Dict[Coord, str]:
    """遍历布局包围盒，收集非空气方块。"""
    size = layout.size()
    world: Dict[Coord, str] = {}
    for x in range(size[0]):
        for y in range(size[1]):
            for z in range(size[2]):
                block = layout.block_at((x, y, z))
                if block is not None:
                    world[(x + origin[0], y + origin[1], z + origin[2])] = block
    return world


def commands_from_world(world: Dict[Coord, str]) -> Iterable[str]:
    for (x, y, z), block in sorted(world.items()):
        yield f"setblock {x} {y} {z} {block}"


def save_schem(world: Dict[Coord, str], output_path: str) -> None:
    import mcschematic

    schem = mcschematic.MCSchematic()
    for (x, y, z), block in world.items():
        schem.setBlock((x, y, z), block)
    directory = os.path.dirname(os.path.abspath(output_path))
    base = os.path.basename(output_path)
    if base.endswith(".schem"):
        base = base[:-6]
    os.makedirs(directory, exist_ok=True)
    schem.save(directory, base, mcschematic.Version.JE_1_21)


def world_bounds(world: Dict[Coord, str]) -> dict:
    if not world:
        return {"min": (0, 0, 0), "max": (0, 0, 0), "size": (0, 0, 0),
                "volume": 0, "blocks": 0}
    xs = [pos[0] for pos in world]
    ys = [pos[1] for pos in world]
    zs = [pos[2] for pos in world]
    size = (max(xs) - min(xs) + 1, max(ys) - min(ys) + 1, max(zs) - min(zs) + 1)
    return {
        "min": (min(xs), min(ys), min(zs)),
        "max": (max(xs), max(ys), max(zs)),
        "size": size,
        "volume": size[0] * size[1] * size[2],
        "blocks": len(world),
    }


def count_blocks(world: Dict[Coord, str]) -> dict:
    counts: Dict[str, int] = {}
    for block in world.values():
        name = block.split("[", 1)[0]
        counts[name] = counts.get(name, 0) + 1
    return counts
