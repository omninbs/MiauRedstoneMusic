"""bamboo 紧凑单元：一个 3×3×2 的「竹节」承载 2–3 个音符。

对应 ``nbs-fractal`` 的 ``layout/bamboo.rs``。一行竹节沿 Z 方向相接，
每个竹节的主干（stem）用中继器/红石粉承担等待，帽（cap）放音符盒。

约定：``south_bound`` 为真时行朝 +Z，否则朝 -Z；行内局部 ``z`` 取 0/1。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from .bricks import (chain_block, comparator, inst_block, note_block, repeater,
                     wire_state)
from .events import MAX_TICK, Events

Tone = tuple  # (instrument, key, velocity, panning)


@dataclass
class State:
    raised: bool = False
    terminal: bool = False
    chained: bool = False
    debt: int = 0


# ── 单个竹节 ────────────────────────────────────────────────

@dataclass
class Joint:
    kind: str                       # hold / sink / node
    stem: int = 0
    cap: Tuple = (None, None, None)
    raised: bool = False
    south: bool = True

    def stem_ticks(self) -> int:
        return 0 if self.kind in ("sink", "node") and self.stem == 0 else self.stem

    def south_bound(self) -> bool:
        return self.south

    def wire(self) -> str:
        forward = "up" if self.kind == "node" else "side"
        backward = "up" if self.raised else "side"
        if self.south:
            north, south = backward, forward
        else:
            north, south = forward, backward
        return wire_state("none", "none", north, south, 0)

    @staticmethod
    def lifted_wire() -> str:
        return wire_state("none", "none", "side", "side", 0)

    def block_at(self, pos: Tuple[int, int, int]) -> Optional[str]:
        x, y, z = pos
        local_z = z if self.south else 1 - z
        facing = "south" if self.south else "north"

        def stem_block():
            if (x, y) == (1, 0):
                return chain_block()
            if (x, y) == (1, 1):
                if self.stem_ticks() == 0:
                    return self.wire()
                return repeater(self.stem_ticks(), facing)
            return None

        def hold_block(cap: int):
            if (x, y) == (1, 0):
                return chain_block()
            if (x, y) == (1, 1):
                return repeater(cap, facing)
            return None

        def node_block(cap: Tuple):
            if (x, y) == (1, 0):
                return chain_block()
            if (x, y) == (1, 1):
                # 中间格也可以放第 3 个音符：它被 stem 中继器强充能，
                # 再弱充能左右两侧；续链仍走 y=2 的抬升粉。
                return note_block(cap[2], chain_block())
            if (x, y) == (1, 2):
                return self.lifted_wire()
            if (x, y) == (0, 0):
                return inst_block(cap[0], None)
            if (x, y) == (0, 1):
                return note_block(cap[0], None)
            if (x, y) == (2, 0):
                return inst_block(cap[1], None)
            if (x, y) == (2, 1):
                return note_block(cap[1], None)
            return None

        def sink_block(cap: Tuple):
            if (x, y) == (1, 0):
                return inst_block(cap[0], chain_block())
            if (x, y) == (1, 1):
                return note_block(cap[0], chain_block())
            if (x, y) == (0, 0):
                return inst_block(cap[1], None)
            if (x, y) == (0, 1):
                return note_block(cap[1], None)
            if (x, y) == (2, 0):
                return inst_block(cap[2], None)
            if (x, y) == (2, 1):
                return note_block(cap[2], None)
            return None

        if local_z == 0:
            return stem_block()
        if local_z != 1:
            return None
        if self.kind == "hold":
            return hold_block(self.cap[0] or 0)
        if self.kind == "node":
            return node_block(self.cap)
        return sink_block(self.cap)

    @staticmethod
    def size() -> Tuple[int, int, int]:
        return 3, 3, 2


def _bought(coarse: int, chained: bool, closing: bool,
            wait: int) -> Optional[Tuple[int, int]]:
    """一个竹节能「买下」多少等待：返回 (stem, cap)。"""
    if 2 <= coarse <= 4:
        if not chained and wait == coarse * 3:
            return coarse, 0
        if not closing and wait > coarse * 2:
            return coarse, coarse
        if chained and wait == coarse * 2:
            return coarse, 1
        if chained and wait >= coarse:
            return coarse - 1, 0
    if 1 <= coarse <= 4 and not chained and wait > coarse:
        return coarse, 0
    if not chained and wait > 8:
        return 4, 4
    if not chained and wait > 4:
        return 4, 0
    return None


def next_joint(events: Events, state: State, coarse: Optional[int],
               closing: bool, south: bool) -> Optional[Joint]:
    """从事件流读下一个竹节，对应 ``JointTemplate::next``。"""
    coarse = coarse or MAX_TICK
    pending = events.pending()
    if pending is None:
        return None
    wait, count = pending
    bought = _bought(coarse, state.chained, closing, wait)
    feeds = closing and (bought is not None or count > 3 or events.has_next_group())
    terminal = (not feeds) and (wait > 0 or (count <= 3 and not state.terminal))
    stem, cap = bought if bought is not None else (wait, 0)
    events.take_waits(stem + cap)
    placed = count if bought is None else 0

    if cap > 0:
        joint = Joint("hold", stem, (cap, None, None), False, south)
    elif terminal or placed >= 3:
        # 3 个音必须用 Sink：中间的链块/音符盒被 stem 强充能后，
        # 下一列 stem 中继器仍能从它续链；Node 的第 3 音会被抬升粉闷掉。
        joint = Joint("sink", stem, tuple(events.take_notes(min(placed, 3))) +
                      (None,) * (3 - min(placed, 3)), state.raised, south)
    else:
        joint = Joint("node", stem, tuple(events.take_notes(min(placed, 3))) +
                      (None,) * (3 - min(placed, 3)), state.raised, south)

    state.terminal = joint.kind == "sink"
    state.chained = joint.kind == "hold" and cap == coarse
    state.raised = joint.kind == "node"
    return joint


# ── 行首转向 ────────────────────────────────────────────────

@dataclass
class Turn:
    kind: str                        # sink / node
    stem: int = 0
    cap: Tuple = (None, None)        # node 只使用 cap[0]
    raised: bool = False
    south: bool = True

    def south_bound(self) -> bool:
        return self.south


@dataclass
class TurnTemplate:
    turn: Turn
    width: int

    def width_value(self) -> int:
        return self.width

    def south_bound(self) -> bool:
        return self.turn.south

    def wire(self, local_x: int) -> str:
        is_node = self.turn.kind == "node"
        inside = "up" if is_node else "side"
        outside = "up" if self.turn.raised else "side"
        west_end = self.width - 1
        at_end = local_x == west_end
        if local_x == 2 and at_end:
            west, east, forward = "none", inside, outside
        elif local_x == 2:
            west, east, forward = "side", inside, "none"
        elif at_end:
            west, east, forward = "none", "side", outside
        else:
            west, east, forward = "side", "side", "none"
        if self.turn.south:
            north, south = "none", forward
        else:
            north, south = forward, "none"
        return wire_state(west, east, north, south, 0)

    def node_wire(self) -> str:
        if self.turn.south:
            north, south = "none", "side"
        else:
            north, south = "side", "none"
        return wire_state("side", "none", north, south, 0)

    def block_at(self, pos: Tuple[int, int, int]) -> Optional[str]:
        x, y, z = pos
        local_x = self.width - 1 - x
        if local_x >= 2:
            if y == 0:
                return chain_block()
            if y != 1:
                return None
            if self.turn.stem > 0:
                return repeater(self.turn.stem, "east")
            return self.wire(local_x)
        if local_x not in (0, 1):
            return None
        if self.turn.kind == "node":
            if local_x == 1:
                if y in (0, 1):
                    return chain_block()
                if y == 2:
                    return self.node_wire()
                return None
            if y == 0:
                return inst_block(self.turn.cap[0], None)
            if y == 1:
                return note_block(self.turn.cap[0], None)
            return None
        # sink：local_x == 1 是中间（有底座），0 是外端（悬空）
        if local_x == 1:
            if y == 0:
                return inst_block(self.turn.cap[0], chain_block())
            if y == 1:
                return note_block(self.turn.cap[0], chain_block())
            return None
        if y == 0:
            return inst_block(self.turn.cap[1], None)
        if y == 1:
            return note_block(self.turn.cap[1], None)
        return None

    def size(self) -> Tuple[int, int, int]:
        return self.width, 3, 1


def next_turn(events: Events, state: State, coarse: Optional[int],
              closing: bool, south: bool, carry=None) -> Optional[Turn]:
    """从事件流读行首转向，对应 ``Turn::next``。"""
    pending = events.pending()
    if pending is None:
        return None
    # 行首只做「接缝」：用红石粉接住上一行的抬升线，不消耗事件。
    # 等待与音符都交给行内第一个 joint（它的中继器可以捕获 turn cap
    # 被弱充能后的信号），这样跨行不会因 stem 中继器挡住粉而断链。
    raised = state.raised
    turn = Turn("sink", 0, (carry, None), raised, south)
    state.terminal = False
    state.chained = False
    state.raised = False
    return turn


# ── 一行 ────────────────────────────────────────────────────

@dataclass
class RowLayout:
    turn: TurnTemplate
    joints: List[Joint]
    columns: int
    joints_z: int
    south: bool

    @classmethod
    def build(cls, turn: TurnTemplate, joints: List[Joint],
              columns: int) -> "RowLayout":
        south = turn.south_bound()
        spare = columns - len(joints)
        joints_z = 1 if south else 2 * spare - 1
        return cls(turn, joints, columns, joints_z, south)

    def block_at(self, pos: Tuple[int, int, int]) -> Optional[str]:
        x, y, z = pos
        far_z = self.columns * 2 - 1
        if z == 0 or z == far_z:
            turn_z = 0 if self.south else far_z
            if z != turn_z:
                return None
            return self.turn.block_at((x, y, z - turn_z))
        delta = z - self.joints_z
        if delta < 0:
            return None
        step = delta // 2
        # 南向行从低 z 到高 z；北向行反向（joint 0 在高 z 端）
        index = step if self.south else len(self.joints) - 1 - step
        if index < 0 or index >= len(self.joints):
            return None
        anchor_x = self.turn.width - 3
        local_z = delta - 2 * step
        return self.joints[index].block_at(
            (x - anchor_x, y, local_z))

    def size(self) -> Tuple[int, int, int]:
        return self.turn.width, 3, self.columns * 2


def plan_rows(notes, coarse: Optional[int],
              wrap: Optional[int]) -> List[RowLayout]:
    """把音符流读成蛇形排列的行。``wrap=None`` 表示不折行。"""
    limit = wrap if wrap else 1 << 30
    events = Events(iter(notes), MAX_TICK)
    state = State()
    south = True
    rows: List[RowLayout] = []
    carry = None
    while True:
        turn = next_turn(events, state, coarse, limit == 1, south, carry)
        carry = None
        if turn is None:
            break
        joints: List[Joint] = []
        for column in range(1, limit):
            closing = column + 1 == limit
            joint = next_joint(events, state, coarse, closing, south)
            if joint is None:
                break
            if column == 1 and joint.stem == 0:
                # 行首 joint 必须有中继器，才能捕获 turn cap 的弱充能
                joint = Joint(joint.kind, 1, joint.cap, joint.raised, south)
            if closing and joint.kind in ("sink", "hold"):
                # 行末必须有抬升粉，下一行的 Turn 才接得到。Sink 直接改
                # Node；Hold 的 cap 是纯等待，改 Node 后把等待记到
                # state 里，交给下一行第一个 joint 的中继器补偿。
                lost_cap = joint.cap[0] if joint.kind == "hold" else 0
                if lost_cap:
                    state.terminal = False
                    state.chained = False
                    state.raised = True
                    state.debt = getattr(state, "debt", 0) + lost_cap
                    joint = Joint("node", joint.stem, (None, None, None),
                                  joint.raised, south)
                else:
                    extra = joint.cap[2] if len(joint.cap) > 2 else None
                    if extra is not None:
                        carry = extra
                    joint = Joint("node", joint.stem,
                                  (joint.cap[0], joint.cap[1], None),
                                  joint.raised, south)
                    state.terminal = False
                    state.raised = True
            joints.append(joint)
        columns = limit if wrap else len(joints) + 1
        rows.append(RowLayout.build(TurnTemplate(turn, 4), joints, columns))
        south = not south
        if limit == 1 << 30:
            break
    if carry is not None:
        # 最后一行末的第 3 音没有下一行可放；追加一个只有 turn cap 的行
        turn = Turn("sink", 0, (carry, None), True, south)
        rows.append(RowLayout.build(TurnTemplate(turn, 4), [], 1))
    return rows
