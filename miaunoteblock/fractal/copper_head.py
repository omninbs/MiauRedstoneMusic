"""铜灯抽象头延迟线（Copper Head Delay）——架构与规划。

目标
----
把 TEC（平移等价类）的 **kernel 头** 放到一条抽头延迟线上：铜灯控制器产生
有限个时钟脉冲，延迟链在每个 scatter 偏移处抽头，抽头脉冲重放同一个头。
这是参考项目 ``copper.rs`` + ``tap.rs`` + ``tapped.rs`` 的核心组合。

约束
----
- 严格保留全部输入音符（不合并、不降采样）；
- 有限脉冲：``|scatter|`` 个，不是持续振荡；
- 铜灯：控制器负责时钟/分频，铜灯 T 触发器计数与门控；
- 体积优先：头共享、延迟链共享、密集折行。

本模块先提供规划与可行性报告；世界生成需要把 ``tap.rs`` 的 chain/bus
逐坐标移植（见 ``docs/copper-head.md`` 的实现顺序）。
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from .tec import plane_from_notes, summarize
from .bricks import chain_block


def plan(song, max_len: int = 6, max_layers: int = 6,
         min_step: int = 4) -> dict:
    """返回铜灯抽象头延迟的层规划与预估。"""
    summary = summarize(plane_from_notes(song.notes), max_len=max_len,
                        max_layers=max_layers, min_step=min_step)
    layers = []
    for layer in summary["layers"]:
        offsets = [0] + list(layer["scatter"])
        # 共享头时，音符盒只生成 kernel 一份；否则每偏移一份
        shared = layer["feasible"]
        note_boxes = layer["notes"] if shared else layer["notes"] * len(offsets)
        layers.append({
            "d": layer["d"],
            "offsets": offsets,
            "kernel_notes": layer["notes"],
            "span": layer["span"],
            "feasible": shared,
            "note_boxes": note_boxes,
            "saved_boxes": layer["notes"] * (len(offsets) - 1) if shared else 0,
            "pulses": len(offsets),
        })
    covered = sum(layer["kernel_notes"] * len(layer["offsets"])
                  for layer in layers)
    return {
        "notes": summary["notes"],
        "residual": summary["residual"],
        "covered": covered,
        "layers": layers,
        "shared_notes": sum(layer["kernel_notes"] for layer in layers
                            if layer["feasible"]),
        "saved_boxes": sum(layer["saved_boxes"] for layer in layers),
    }


def estimate(song) -> dict:
    """给 CLI 用的体积预估：共享头 + 残余（残余暂按 compact 计）。"""
    data = plan(song)
    boxes = sum(layer["note_boxes"] for layer in data["layers"])
    boxes += data["residual"]
    return {
        **data,
        "estimated_note_boxes": boxes,
        "input_notes": len(song.notes),
    }


def build_layer_copper(layer: dict) -> dict:
    """用铜灯单脉冲启动一个 feasible TEC 层的抽头延迟线。

    结构（x 方向）：
      红石块 / 铜灯 / 比较器 / 侦测器 / 导体 / 延迟链
    铜灯翻转 → 比较器 15 → 侦测器 2gt 脉冲 → 强充能导体 →
    链首中继器，得到一路 2gt 启动脉冲。
    """
    from .tapped import build_layer
    world = {pos: block for pos, block in build_layer(layer).items()
             if block is not None}
    world.pop((-1, 1, 0), None)          # 去掉原红石块
    shifted = {(x + 4, y, z): block for (x, y, z), block in world.items()}
    shifted.update({
        (-1, 1, 0): "minecraft:redstone_block",
        (0, 1, 0): "minecraft:oxidized_copper_bulb[lit=false,powered=false]",
        (1, 1, 0): "minecraft:comparator[facing=west,mode=compare,powered=false]",
        (2, 1, 0): "minecraft:observer[facing=west,powered=false]",
        (3, 1, 0): chain_block(),
    })
    return shifted


def build_world(song, max_len: int = 6, max_layers: int = 6,
                min_step: int = 4, per_tick: int = 3):
    """铜灯头层 + 残余 compact；返回 ``(world, launch)``。"""
    from collections import Counter
    from .compacted import build_compact_world
    from .nbs import Song

    summary = summarize(plane_from_notes(song.notes), max_len=max_len,
                        max_layers=max_layers, min_step=min_step)
    layers = [layer for layer in summary["layers"] if layer["feasible"]]

    pool = Counter((note.tick, note.instrument, note.key) for note in song.notes)
    world: Dict = {}
    launch: List = []
    for index, layer in enumerate(layers):
        for offset in [0] + list(layer["scatter"]):
            for (tick, packed), count in layer["kernel"].items():
                for _ in range(count):
                    key = (offset + tick, packed[0], packed[1])
                    if pool.get(key, 0) > 0:
                        pool[key] -= 1
        layer_world = build_layer_copper(layer)
        for (x, y, z), block in layer_world.items():
            world[(x, y + 4 * index, z)] = block
        launch.append((-1, 1 + 4 * index, 0))

    residual = []
    for note in sorted(song.notes, key=lambda n: (n.tick, n.layer, n.key)):
        key = (note.tick, note.instrument, note.key)
        if pool.get(key, 0) > 0:
            pool[key] -= 1
            residual.append(note)

    base_y = 4 * len(layers)
    if residual:
        sub = Song(path=song.path, tempo=song.tempo, length=song.length,
                   loop=song.loop, notes=residual, layer_count=song.layer_count)
        cw, stats = build_compact_world(sub, wrap=16, width=5, per_tick=per_tick)
        for (x, y, z), block in cw.items():
            world[(x, y + base_y, z)] = block
        for offset in stats["layout"].offsets:
            launch.append((offset - 1, 2 + base_y, 0))
    return world, launch
