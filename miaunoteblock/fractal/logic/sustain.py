"""伪延音识别：把「连续同音高」的列折叠成 Loop。

NBS 里的长音常写成同一 (instrument, key) 在每个 tick 重复触发。
线性布局需要 L 个音符盒；一个 Loop 用 2 个音符盒 + lock 链覆盖
4–13 tick（见 :mod:`loop` 的实测表）。更长的段需要串联，当前只报告、
不生成（``docs/logic-plan.md`` §8）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from .loop import LoopPlan, loop_for_length

Tone = Tuple[int, int]
Column = List[Tone]


@dataclass
class Sustain:
    start: int
    length: int
    tone: Tone
    loop: Optional[LoopPlan]

    @property
    def saved(self) -> int:
        """相对线性布局省下的音符盒数（Loop 固定用 2 个）。"""
        return max(0, self.length - 2) if self.loop else 0

    @property
    def linear_blocks(self) -> int:
        """线性布局：每 tick 音符盒 + 中继器 + 支撑。"""
        return 3 * self.length

    @property
    def loop_blocks(self) -> int:
        """实测：L=18 的单段结构共 78 块（含支撑、预热、触发链）。"""
        return 78 if self.loop else 0

    @property
    def saved_blocks(self) -> int:
        return max(0, self.linear_blocks - self.loop_blocks) if self.loop else 0

    def report(self) -> dict:
        return {
            "start": self.start,
            "length": self.length,
            "tone": list(self.tone),
            "loop": self.loop.version if self.loop else None,
            "delays": [self.loop.delay_a, self.loop.delay_b] if self.loop else None,
            "saved": self.saved,
            "linear_blocks": self.linear_blocks,
            "loop_blocks": self.loop_blocks,
            "saved_blocks": self.saved_blocks,
        }


def find_sustains(song, min_len: int = 4) -> List[Sustain]:
    """按**音高**找连续 tick；同 tick 的其它音由别的 lane 负责。

    NBS 的伪延音是「同一个 (instrument,key) 每 tick 触发一次」，
    和弦/鼓点会同时存在，所以不能按整列判断。
    """
    by_tone = {}
    for note in song.notes:
        by_tone.setdefault((note.instrument, note.key), set()).add(note.tick)
    runs = []
    for tone, ticks in by_tone.items():
        ordered = sorted(ticks)
        start = prev = ordered[0]
        for tick in ordered[1:]:
            if tick == prev + 1:
                prev = tick
                continue
            length = prev - start + 1
            if length >= min_len:
                runs.append(Sustain(start, length, tone, loop_for_length(length)))
            start = prev = tick
        length = prev - start + 1
        if length >= min_len:
            runs.append(Sustain(start, length, tone, loop_for_length(length)))
    runs.sort(key=lambda run: -run.length)
    return runs


def sustain_report(song) -> dict:
    runs = find_sustains(song)
    cover = sum(r.length for r in runs)
    saved = sum(r.saved for r in runs)
    unsupported = [r for r in runs if r.loop is None]
    return {
        "ticks": max((n.tick for n in song.notes), default=0) + 1,
        "runs": len(runs),
        "covered_ticks": cover,
        "saved_note_blocks": saved,
        "saved_blocks": sum(r.saved_blocks for r in runs),
        "profitable_runs": sum(1 for r in runs if r.saved_blocks > 0),
        "supported": sum(1 for r in runs if r.loop),
        "unsupported": [r.report() for r in unsupported][:10],
        "runs_detail": [r.report() for r in runs][:10],
    }


def build_sustain_section(tone: Tone, length: int, z0: int = 0
                          ) -> Optional[dict]:
    """生成「5 tick 预热 + 单脉冲触发 + Loop」的独立延音段。

    预热 5 tick 是实测延迟：音符盒 → r1s → 方块 → 铜灯 → 比较器 →
    侦测器 → Loop 首音 = 10 gt。铜灯+比较器用来把「上升/下降两个边沿」
    变成「只翻转一次」，否则按住按钮会在松开时重启一轮 Loop。
    """
    from ..bricks import note_block, repeater
    from .geometry import rotate_point, rotate_world, translate
    from .loop import loop_blocks

    if length < 9:
        return None
    plan = loop_for_length(length - 5)
    plus1 = False
    if plan is None:
        # 尝试「lock 链入口插一个 r4」：+4 音（已验证）
        base = loop_for_length(length - 5 - 4)
        if base is not None:
            plan = base
            plus1 = True
    if plan is None:
        return None
    world: Dict[Tuple[int, int, int], str] = {}
    for i in range(5):
        world[(-2 * i, 0, z0)] = repeater(1, "west")
        world[(-2 * i - 1, 0, z0)] = note_block(
            (tone[0], tone[1], 100, 100), None)
    tx = -9
    world[(tx, 0, z0 + 1)] = (
        "minecraft:repeater[delay=1,facing=north,locked=false,powered=false]")
    world[(tx, 0, z0 + 2)] = "minecraft:smooth_stone"
    world[(tx, 0, z0 + 3)] = "minecraft:waxed_copper_bulb[lit=false,powered=false]"
    world[(tx, 0, z0 + 4)] = (
        "minecraft:comparator[facing=north,mode=compare,powered=false]")
    if plus1:
        from .loop import build_loop_plus1
        loop_world = build_loop_plus1(plan)
        _, trigger = loop_blocks(plan)
    else:
        loop_world, trigger = loop_blocks(plan)
    loop_world = rotate_world(loop_world, 2)
    from ..bricks import INSTRUMENT_PROPERTY, key_to_note
    note_prop = (f"minecraft:note_block[instrument="
                 f"{INSTRUMENT_PROPERTY.get(tone[0], 'harp')},"
                 f"note={key_to_note(tone[1])},powered=false]")
    for pos, block in list(loop_world.items()):
        if block.startswith("minecraft:note_block"):
            loop_world[pos] = note_prop
    rotated = rotate_point(trigger, 2)
    dx = tx - rotated[0]
    dz = (z0 + 4) - rotated[2]
    loop_world = translate(loop_world, dx, 0, dz)
    world.update(loop_world)
    for (x, y, z) in list(world):
        if (x, y - 1, z) not in world:
            world[(x, y - 1, z)] = "minecraft:smooth_stone"
    return {
        "world": world,
        "trigger": (tx, 0, z0 + 4),
        "covered": length,
        "loop": plan,
        "plus1": plus1,
        "note_boxes": 5 + 2,
    }
