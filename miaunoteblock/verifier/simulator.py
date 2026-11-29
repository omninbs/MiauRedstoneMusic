"""逐游戏 tick 的红石模拟器。

按 Java 版语义模拟中继器延迟、红石线衰减、强弱充能、音符盒上升沿触发，
输出可直接与曲谱比对的音符事件。
"""

from collections import defaultdict, deque
from typing import Dict, List, Optional, Tuple

from .audit import dust_power_faces
from .blocks import _command_text
from .common import (DUST_POWER_DIRS, FACING_VECTORS, HORIZONTAL, NEIGHBORS,
                     REVERSE_INSTRUMENT, Coord)


class Simulator:
    """逐游戏 tick 的红石模拟。"""

    def __init__(self, world: Dict[Coord, dict], limit_ticks: int = 20000,
                 dust_faces: Optional[Dict[Coord, set]] = None,
                 parts: Optional[dict] = None):
        self.world = dict(world)
        self.limit_ticks = limit_ticks
        self.repeaters: Dict[Coord, dict] = {}
        self.notes: Dict[Coord, dict] = {}
        self.commands: Dict[Coord, str] = {}
        self.redstone_blocks = set()
        self.dust = set()
        self.solids = set()

        if parts is not None:
            # 与静态审计共用同一份分类结果，省掉再次遍历百万方块
            self.notes = parts["notes"]
            self.commands = dict(parts["commands"])
            self.redstone_blocks = set(parts["redstone_blocks"])
            self.dust = set(parts["dust"])
            self.solids = set(parts["solids"])
            for position, block in parts["repeaters"].items():
                facing = block["props"].get("facing", "north")
                vector = FACING_VECTORS.get(facing, (0, 0, 1))
                # facing 是「输出侧 → 输入侧」，所以输出方向取反
                out_dir = (-vector[0], -vector[1], -vector[2])
                delay = int(block["props"].get("delay", 1) or 1)
                self.repeaters[position] = {"out": out_dir, "delay": delay}
        else:
            for position, block in self.world.items():
                block_id = block["id"]
                if block_id == "repeater":
                    facing = block["props"].get("facing", "north")
                    vector = FACING_VECTORS.get(facing, (0, 0, 1))
                    out_dir = (-vector[0], -vector[1], -vector[2])
                    delay = int(block["props"].get("delay", 1) or 1)
                    self.repeaters[position] = {"out": out_dir, "delay": delay}
                elif block_id == "note_block":
                    self.solids.add(position)
                    pitch = int(block["props"].get("note", 0) or 0)
                    below = self.world.get((position[0], position[1] - 1, position[2]))
                    instrument = 0
                    if below is not None:
                        instrument = REVERSE_INSTRUMENT.get("minecraft:" + below["id"], 0)
                    self.notes[position] = {"pitch": pitch, "instrument": instrument}
                elif block_id in ("command_block", "chain_command_block",
                                  "repeating_command_block"):
                    self.solids.add(position)
                    text = _command_text(block.get("nbt"))
                    if text:
                        self.commands[position] = text
                elif block_id == "redstone_block":
                    self.redstone_blocks.add(position)
                elif block_id == "redstone_wire":
                    self.dust.add(position)
                elif block_id not in ("air", "water", "lava"):
                    self.solids.add(position)

        # 可被强充能并继续激活相邻元件的「导体方块」
        # 音符盒会导电（参考结构里中继器正是靠被强充能的音符盒续链），
        # 中继器/红石线自身不作为导体
        non_conductors = set(self.repeaters) | self.dust
        # parts 路径下 solids 已经排除了中继器与红石粉，本身就是导体集合
        self.conductors = (self.solids if (parts is not None)
                           else self.solids - non_conductors)
        # 红石粉的端点方向（静态结构决定，与是否通电无关）
        self.dust_faces = (dust_faces if dust_faces is not None
                           else dust_power_faces(self.world))
        # 音符盒正上方有任何方块时，Java 版会把声音「闷掉」（muted）：
        # 红石仍然激活它，但听不到声音。生成器必须保证上方是空气，
        # 模拟器也必须按「不发声」处理，否则会把遮挡误判成正常音符。
        self.muted = (set(parts["muted"]) if parts is not None else {
            position for position in self.notes
            if (position[0], position[1] + 1, position[2]) in self.world
        })
        # 「以某格为背面的中继器」：中继器翻转时只需重采样这些下游中继器。
        self.repeaters_by_back = defaultdict(list)
        for position, info in self.repeaters.items():
            out = info["out"]
            info["back"] = (position[0] - out[0], position[1] - out[1],
                            position[2] - out[2])
            info["front"] = (position[0] + out[0], position[1] + out[1],
                             position[2] + out[2])
            self.repeaters_by_back[info["back"]].append(position)
        # 音符盒的邻接索引：只覆盖「与音符盒相邻的格子」，规模与音符数同量级，
        # 构建很快；运行时按格 O(1) 取出受影响的音符盒，避免每 tick 反复
        # 做 6 次坐标加法 + dict 查询。
        self.notes_near: Dict[Coord, List[Coord]] = {}
        self.note_dust: Dict[Coord, list] = {}
        self.dust_notes: Dict[Coord, List[Coord]] = {}
        for note in self.notes:
            nx, ny, nz = note
            for delta in NEIGHBORS:
                cell = (nx + delta[0], ny + delta[1], nz + delta[2])
                bucket = self.notes_near.get(cell)
                if bucket is None:
                    bucket = self.notes_near[cell] = []
                bucket.append(note)
            links = []
            for delta in HORIZONTAL:
                cell = (nx + delta[0], ny + delta[1], nz + delta[2])
                if cell in self.dust:
                    links.append((cell, (-delta[0], -delta[1], -delta[2])))
                    bucket = self.dust_notes.get(cell)
                    if bucket is None:
                        bucket = self.dust_notes[cell] = []
                    bucket.append(note)
            if links:
                self.note_dust[note] = links

    # ── 红石线连通分量 ─────────────────────────────────────
    def _components(self):
        comp_id: Dict[Coord, int] = {}
        comps: List[List[Coord]] = []
        for cell in self.dust:
            if cell in comp_id:
                continue
            index = len(comps)
            bucket: List[Coord] = []
            queue = deque([cell])
            comp_id[cell] = index
            while queue:
                current = queue.popleft()
                bucket.append(current)
                for delta in ((1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1)):
                    neighbor = (current[0] + delta[0], current[1] + delta[1], current[2] + delta[2])
                    if neighbor in self.dust and neighbor not in comp_id:
                        comp_id[neighbor] = index
                        queue.append(neighbor)
            comps.append(bucket)
        return comp_id, comps

    # ── 主循环 ──────────────────────────────────────────────
    def run(self, launch: List[Coord], max_ticks: Optional[int] = None,
            initial_player: Optional[Tuple[float, float, float]] = None) -> dict:
        """逐游戏 tick 模拟。

        为了能整首跑完，主循环是**增量式**的：不再每 tick 全量扫描所有中继器 /
        红石粉 / 音符盒，而是维护「脏集合」，只重算受本 tick 信号变化影响的
        元件。语义与全量扫描完全一致，只是把无关元件跳过。
        """
        comp_id, comps = self._components()
        level: Dict[Coord, int] = {cell: 0 for cell in self.dust}

        for position in launch:
            self.world[position] = {"id": "redstone_block", "props": {}, "nbt": None}
            self.redstone_blocks.add(position)

        # 与红石块相邻的音符盒：静态恒激活，只在开头算一次
        block_notes = set()
        for block in self.redstone_blocks:
            for delta in NEIGHBORS:
                cell = (block[0] + delta[0], block[1] + delta[1], block[2] + delta[2])
                if cell in self.notes:
                    block_notes.add(cell)

        world = self.world
        repeaters = self.repeaters
        notes = self.notes
        conductors = self.conductors
        dust_faces = self.dust_faces
        by_back = self.repeaters_by_back
        notes_near = self.notes_near
        note_dust = self.note_dust
        dust_notes = self.dust_notes
        dust = self.dust
        muted = self.muted
        command_map = self.commands
        command_set = set(command_map)

        rep_out = {position: False for position in repeaters}
        ever_on: set = set()
        scheduled: Dict[Coord, Tuple[int, bool]] = {}
        limit = max_ticks if max_ticks is not None else self.limit_ticks
        # 按 tick 索引的队列（比每 tick 查 dict 快），多留 9 个槽给最大延迟
        pending: List[List[Tuple[Coord, bool]]] = [[] for _ in range(limit + 10)]
        note_state = {position: False for position in notes}
        command_state = {position: False for position in self.commands}
        events: List[dict] = []
        player_track: List[dict] = []
        player = initial_player
        start_player = initial_player

        # 充能计数：同一格可能被多个中继器 / 多条红石粉同时作用
        powered_count: Dict[Coord, int] = {}
        weak_count: Dict[Coord, int] = {}
        powered: set = set()
        weak: set = set()
        dirty_notes = set(notes)
        dirty_repeaters = set(repeaters)
        dirty_components = set(range(len(comps)))
        dirty_commands = set()

        def touch_notes(cell):
            """把「自身是音符盒 / 六向相邻音符盒」加入待重算集合。"""
            if cell in notes:
                dirty_notes.add(cell)
            for item in notes_near.get(cell, ()):
                dirty_notes.add(item)

        def add_weak(cell, delta):
            count = weak_count.get(cell, 0) + delta
            if count > 0:
                weak_count[cell] = count
                if count == 1:
                    weak.add(cell)
                    touch_notes(cell)
                    for rep in by_back.get(cell, ()):
                        dirty_repeaters.add(rep)
            else:
                weak_count.pop(cell, None)
                if cell in weak:
                    weak.discard(cell)
                    touch_notes(cell)
                    for rep in by_back.get(cell, ()):
                        dirty_repeaters.add(rep)

        def add_powered(cell, delta):
            count = powered_count.get(cell, 0) + delta
            if count > 0:
                powered_count[cell] = count
                if count == 1:
                    powered.add(cell)
                    touch_notes(cell)
                    if cell in command_set:
                        dirty_commands.add(cell)
                    for rep in by_back.get(cell, ()):
                        dirty_repeaters.add(rep)
                    # 强充能方块把**水平相邻**的导体变成弱充能方块
                    if cell in conductors:
                        cx, cy, cz = cell
                        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                            neighbor = (cx + dx, cy, cz + dz)
                            if neighbor in conductors:
                                add_weak(neighbor, 1)
            else:
                powered_count.pop(cell, None)
                if cell in powered:
                    powered.discard(cell)
                    touch_notes(cell)
                    if cell in command_set:
                        dirty_commands.add(cell)
                    for rep in by_back.get(cell, ()):
                        dirty_repeaters.add(rep)
                    if cell in conductors:
                        cx, cy, cz = cell
                        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                            neighbor = (cx + dx, cy, cz + dz)
                            if neighbor in conductors:
                                add_weak(neighbor, -1)

        def dust_level(cell, old):
            """红石粉电平变化；只有 0↔>0 的跨越才影响弱充能与输入。"""
            new = level[cell]
            if old == new or (old > 0) == (new > 0):
                return
            cx, cy, cz = cell
            for neighbor in dust_notes.get(cell, ()):
                dirty_notes.add(neighbor)
            for rep in by_back.get(cell, ()):
                dirty_repeaters.add(rep)
            change = 1 if new > 0 else -1
            for delta in dust_faces.get(cell, ()):
                neighbor = (cx + delta[0], cy + delta[1], cz + delta[2])
                if neighbor in conductors:
                    add_weak(neighbor, change)

        limit = max_ticks if max_ticks is not None else self.limit_ticks
        for tick in range(0, limit):
            # ① 应用到期的中继器翻转：增量维护强充能集合
            for position, value in pending[tick]:
                rep_out[position] = value
                scheduled.pop(position, None)
                front = repeaters[position]["front"]
                for delta in NEIGHBORS:
                    index = comp_id.get((position[0] + delta[0],
                                         position[1] + delta[1],
                                         position[2] + delta[2]))
                    if index is not None:
                        dirty_components.add(index)
                for delta in NEIGHBORS:
                    index = comp_id.get((front[0] + delta[0],
                                         front[1] + delta[1],
                                         front[2] + delta[2]))
                    if index is not None:
                        dirty_components.add(index)
                if value:
                    ever_on.add(position)
                    add_powered(front, 1)
                else:
                    add_powered(front, -1)
                # 后方中继器直连：它的输出变化会影响下游中继器的输入
                for rep in by_back.get(front, ()):
                    dirty_repeaters.add(rep)

            # ② 只重算变脏的红石粉分量（每条线路通常只有局部在变化）
            if dirty_components:
                for index in dirty_components:
                    bucket = comps[index]
                    seeds = {}
                    for cell in bucket:
                        best = 15 if cell in powered else 0
                        if not best:
                            for delta in DUST_POWER_DIRS:
                                neighbor = (cell[0] + delta[0], cell[1] + delta[1],
                                            cell[2] + delta[2])
                                block = world.get(neighbor)
                                if block is None:
                                    continue
                                if block["id"] == "redstone_block":
                                    best = 15
                                    break
                                if neighbor in powered and neighbor in conductors:
                                    best = 15
                                    break
                        if best:
                            seeds[cell] = best
                    previous = {cell: level[cell] for cell in bucket if level[cell]}
                    for cell in bucket:
                        level[cell] = 0
                    for cell, value in seeds.items():
                        level[cell] = value
                    queue = deque(seeds)
                    while queue:
                        cell = queue.popleft()
                        current = level[cell]
                        if current <= 1:
                            continue
                        for delta in HORIZONTAL:
                            neighbor = (cell[0] + delta[0], cell[1] + delta[1],
                                        cell[2] + delta[2])
                            if neighbor in dust and level.get(neighbor, 0) < current - 1:
                                level[neighbor] = current - 1
                                queue.append(neighbor)
                    for cell in bucket:
                        old = previous.get(cell, 0)
                        if old != level[cell]:
                            dust_level(cell, old)
                dirty_components.clear()

            # ③ 只重算受影响的音符盒
            for note in dirty_notes:
                now = note in powered or note in block_notes
                nx, ny, nz = note
                if not now:
                    # 红石粉只有「端点正对音符盒」时才能给它供能
                    for cell, back in note_dust.get(note, ()):
                        if level.get(cell, 0) > 0 and back in dust_faces.get(cell, ()):
                            now = True
                            break
                if not now:
                    for delta in NEIGHBORS:
                        neighbor = (nx + delta[0], ny + delta[1], nz + delta[2])
                        if neighbor in weak:
                            now = True
                            break
                        if neighbor in powered and neighbor in conductors:
                            now = True
                            break
                if now and not note_state[note]:
                    # 上方被方块遮挡：红石激活了，但游戏里是闷音、不会发声
                    if note not in muted:
                        info = notes[note]
                        events.append({
                            "game_tick": tick,
                            "pos": note,
                            "pitch": info["pitch"],
                            "instrument": info["instrument"],
                        })
                note_state[note] = now
            dirty_notes.clear()

            # ④ 命令方块（矿车跟随）——只处理充能状态发生变化的
            for position in dirty_commands:
                text = command_map.get(position)
                if text is None:
                    continue
                now = position in powered
                if now and not command_state[position]:
                    command_state[position] = True
                    if text.startswith("tp "):
                        target = self._parse_tp_target(position, text)
                        if target:
                            player = target
                            player_track.append({"game_tick": tick, "pos": target})
                else:
                    command_state[position] = now
            dirty_commands.clear()

            # ⑤ 只重采样受影响的「中继器输入」（内联 _input_on，减少函数调用）
            for position in dirty_repeaters:
                info = repeaters[position]
                back = info["back"]
                block = world.get(back)
                if block is None:
                    value = False
                else:
                    block_id = block["id"]
                    if block_id == "redstone_block":
                        value = True
                    elif block_id == "redstone_wire":
                        value = level.get(back, 0) > 0
                    elif back in weak:
                        value = True
                    elif back in powered and back in conductors:
                        value = True
                    elif block_id == "repeater" and rep_out.get(back):
                        out = repeaters[back]["out"]
                        value = ((back[0] + out[0], back[1] + out[1],
                                  back[2] + out[2]) == position)
                    else:
                        value = False
                if value != rep_out[position]:
                    previous = scheduled.get(position)
                    if previous is None or previous[1] != value:
                        when = tick + info["delay"] * 2
                        if when < len(pending):
                            scheduled[position] = (when, value)
                            pending[when].append((position, value))
            dirty_repeaters.clear()

        return {
            "events": events,
            "player_track": player_track,
            "player": player,
            "initial_player": start_player,
            "powered_repeaters": ever_on,
        }

    def _input_on(self, back: Coord, position: Coord, powered: set, weak: set,
                  level: Dict[Coord, int],
                  rep_out: Dict[Coord, bool]) -> bool:
        block = self.world.get(back)
        if block is None:
            return False
        block_id = block["id"]
        if block_id == "redstone_block":
            return True
        if block_id == "redstone_wire":
            return level.get(back, 0) > 0
        # 中继器输入端接受「弱充能方块」：被红石粉或强充能方块弱充能的导体
        # 同样能给紧贴它的中继器背面供能。
        if back in weak:
            return True
        # 直接被强充能的导体方块也会给中继器供能；
        # 中继器自身被充能（等待输出）时不会向后供能。
        # 音符盒被强充能时属于导体，正对中继器背面即可续链。
        if back in powered and back in self.conductors:
            return True
        # 中继器直连：后方中继器若已激活且输出正对本中继器
        if block_id == "repeater" and rep_out.get(back):
            out = self.repeaters[back]["out"]
            if (back[0] + out[0], back[1] + out[1], back[2] + out[2]) == position:
                return True
        return False

    def _parse_tp_target(self, position: Coord, text: str) -> Optional[Tuple[float, float, float]]:
        parts = text.split()
        if len(parts) < 2:
            return None
        coords = parts[-3:]
        result = []
        for axis, part in zip(position, coords):
            try:
                if part.startswith("~"):
                    offset = float(part[1:]) if len(part) > 1 else 0.0
                    result.append(axis + offset)
                elif part.startswith("^"):
                    return None          # 不支持局部坐标
                else:
                    result.append(float(part))
            except ValueError:
                return None
        return tuple(result)


# ── 验收比对 ────────────────────────────────────────────────

