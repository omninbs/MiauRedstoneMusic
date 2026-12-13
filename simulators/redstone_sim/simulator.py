"""逐游戏 tick 的红石模拟器（AGNETS.md 语义）。

模拟器本身只负责「调度」：元件索引、粉网络与激活谓词分别位于
:mod:`.components` / :mod:`.dust` / :mod:`.mechanics`。主循环是全量重算
（结构规模与元件数同阶），粉的连通分量在构造时一次算好，之后每 tick
只需按电源做 BFS 传播；对几千 tick 的歌曲足够快。
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from .common import FACING_VECTORS, NEIGHBORS, Coord, add, sides
from .components import ComponentIndex
from .containers import load_containers
from .dust import DustNetwork, dust_power_faces
from .mechanics import Mechanics, SimState
from .world import classify_world, muted_notes, note_instrument


def _as_int(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _clamp_signal(value) -> int:
    return max(0, min(15, value))


def _input_value(raw, block_id: str, props: Optional[dict] = None) -> int:
    """把外部输入解析成 0–15 的红石强度。

    支持：

    * 数字：直接作为强度；
    * ``{"power": n}`` / ``{"signal": n}``：标靶/测重板等；
    * ``{"light": n}``：阳光探测器（结合 ``inverted``）；
    * ``{"vibration_distance": d}``：幽匿感测体，``max(1, 15−⌊d×1.875⌋)``；
    * ``{"open": bool}``：陷阱箱；
    * ``{"powered": bool}``：按钮/压力板/绊线钩/探测铁轨。
    """
    props = props or {}
    if raw is None:
        return 0
    if isinstance(raw, dict):
        if "light" in raw:
            light = _clamp_signal(_as_int(raw["light"]))
            inverted = raw.get("inverted", props.get("inverted") == "true")
            return 15 - light if inverted else light
        if "vibration_distance" in raw:
            try:
                distance = float(raw["vibration_distance"])
            except (TypeError, ValueError):
                distance = 0.0
            return max(1, 15 - int(distance * 1.875))
        if "open" in raw:
            return 14 if raw["open"] else 0
        if "powered" in raw:
            return 15 if raw["powered"] else 0
        if "power" in raw:
            return _clamp_signal(_as_int(raw["power"]))
        if "signal" in raw:
            return _clamp_signal(_as_int(raw["signal"]))
        return 0
    return _clamp_signal(_as_int(raw))


_PISTON_UNPUSHABLE_IDS = {
    "bedrock", "obsidian", "crying_obsidian", "enchanting_table", "ender_chest",
    "respawn_anchor", "reinforced_deepslate", "barrier", "light",
    "structure_block", "jigsaw", "command_block", "chain_command_block",
    "repeating_command_block", "chest", "trapped_chest", "copper_chest",
    "waxed_copper_chest", "barrel", "furnace", "blast_furnace", "smoker",
    "hopper", "dispenser", "dropper", "crafter", "jukebox", "lectern",
    "beacon", "spawner", "brewing_stand", "chiseled_bookshelf",
    "beehive", "bee_nest", "conduit", "decorated_pot", "shelf",
    "daylight_detector", "creaking_heart", "vault", "trial_spawner",
    "sculk_catalyst", "sculk_sensor", "calibrated_sculk_sensor",
    "sculk_shrieker", "end_portal_frame", "grindstone", "lodestone",
    "end_gateway", "end_portal", "nether_portal",
    "piston", "sticky_piston", "piston_head", "moving_piston",
}
_PISTON_UNPUSHABLE_SUFFIXES = (
    "_shulker_box", "_bed", "_skull", "_head", "_door", "_trapdoor",
    "_fence_gate",
)
# 活塞可以推动，但被推动时会直接掉落/破坏的方块（Wiki: Piston → Limitations）。
_PISTON_BREAK_IDS = {
    "redstone_wire", "repeater", "comparator", "redstone_torch",
    "redstone_wall_torch", "lever", "tripwire_hook", "tripwire",
    "torch", "soul_torch", "copper_torch", "lantern", "soul_lantern",
}
_PISTON_BREAK_SUFFIXES = (
    "_torch", "_button", "_pressure_plate", "_repeater", "_comparator",
    "_wire", "_sign", "_banner", "_carpet", "_candle", "_lantern",
)


def _is_air(block: dict) -> bool:
    return block["id"] in ("air", "cave_air", "void_air")


def _is_pushable(block: dict) -> bool:
    """活塞能否推动该方块（AGNETS §6.4 / Wiki Piston）。"""
    block_id = block["id"]
    if _is_air(block) or block_id in ("water", "lava"):
        return False
    if block_id in _PISTON_UNPUSHABLE_IDS:
        return False
    if _is_breakable(block):
        return False
    return not block_id.endswith(_PISTON_UNPUSHABLE_SUFFIXES)


def _is_breakable(block: dict) -> bool:
    """活塞推入该方块时会直接破坏它（不是推动）。"""
    block_id = block["id"]
    return (block_id in _PISTON_BREAK_IDS
            or block_id.endswith(_PISTON_BREAK_SUFFIXES))


def _piston_path(world: Dict[Coord, dict], position: Coord, facing: tuple,
                 max_blocks: int = 12):
    """返回 ``(能否推动, 被推动方块链, 会被破坏的方块链)``。

    活塞最多推动 12 个方块；路径中的粉/中继器/火把等会被破坏而不是阻挡
    活塞（Wiki: Piston → Limitations）。被破坏方块之后的方块不参与本次推动。
    """
    cells: List[Coord] = []
    breaks: List[Coord] = []
    current = position
    for _ in range(max_blocks):
        current = add(current, facing)
        block = world.get(current)
        if block is None or _is_air(block):
            return True, cells, breaks
        if _is_breakable(block):
            breaks.append(current)
            return True, cells, breaks
        if not _is_pushable(block):
            return False, cells, breaks
        cells.append(current)
    beyond = world.get(add(current, facing))
    if beyond is not None and not _is_air(beyond):
        if _is_breakable(beyond):
            breaks.append(add(current, facing))
        else:
            return False, cells, breaks
    return True, cells, breaks


class Simulator:
    def __init__(self, world: Dict[Coord, dict], limit_ticks: int = 20000,
                 dust_faces: Optional[Dict[Coord, set]] = None,
                 parts: Optional[dict] = None,
                 storage: Optional[dict] = None,
                 inputs: Optional[dict] = None,
                 dot_dust: Optional[set] = None):
        self.world = dict(world)
        self.limit_ticks = limit_ticks
        self.storage = storage
        self.inputs = inputs or {}
        self.dot_dust = dot_dust
        parts = parts if parts is not None else classify_world(self.world)
        for key in ("repeaters", "comparators", "torches", "bulbs", "levers",
                    "observers", "mechanicals"):
            parts.setdefault(key, {})

        self.notes: Dict[Coord, dict] = parts["notes"]
        self.commands: Dict[Coord, str] = dict(parts["commands"])
        self.redstone_blocks = set(parts["redstone_blocks"])
        self.dust = set(parts["dust"])
        self.solids = set(parts["solids"])
        self.conductors = set(parts.get("conductors") or set())
        self.muted = set(parts["muted"])

        index = ComponentIndex(parts)
        self.repeaters = index.repeaters
        self.comparators = index.comparators
        self.torches = index.torches
        self.bulbs = index.bulbs
        self.levers = index.levers
        self.observers = index.observers
        self.mechanicals = index.mechanicals
        self.index = index

        self.dust_faces = (dust_faces if dust_faces is not None
                           else dust_power_faces(self.world,
                                                 dot_dust=dot_dust))
        self.network = DustNetwork(self.world, self.dust, self.dust_faces,
                                   self.conductors, dot_dust=dot_dust)
        self.containers = load_containers(self.world)
        self.mechanics = Mechanics(index, self.network, self.redstone_blocks,
                                   world=self.world, storage=storage,
                                   containers=self.containers)

        # 传感器 / 接触式电源索引：压力板、绊线钩、探测铁轨、阳光探测器、
        # 标靶、幽匿感测体、避雷针、陷阱箱、讲台。
        self.sensors: Dict[Coord, dict] = {}
        for position, block in self.world.items():
            block_id = block["id"]
            props = block["props"]
            if block_id.endswith("_pressure_plate") or block_id == "detector_rail":
                attach = (position[0], position[1] - 1, position[2])
            elif block_id == "tripwire_hook":
                facing = FACING_VECTORS.get(props.get("facing", "north"),
                                            (0, 0, 1))
                attach = (position[0] - facing[0], position[1] - facing[1],
                          position[2] - facing[2])
            elif block_id in ("sculk_sensor", "calibrated_sculk_sensor",
                              "trapped_chest", "lectern"):
                attach = (position[0], position[1] - 1, position[2])
            elif block_id in ("daylight_detector", "target",
                              "lightning_rod"):
                attach = None
            else:
                continue
            self.sensors[position] = {
                "id": block_id,
                "props": props,
                "attach": attach,
            }

    # ── 主循环 ─────────────────────────────────────────────
    def _refresh_dust(self) -> None:
        """世界方块变化后重建粉端点与连通网络（目前用于 launch 注入）。"""
        self.dust_faces = dust_power_faces(self.world, dot_dust=self.dot_dust)
        self.network = DustNetwork(self.world, self.dust, self.dust_faces,
                                   self.conductors, dot_dust=self.dot_dust)
        self.mechanics.dust = self.network

    def _rebuild_indexes(self) -> None:
        """活塞移动方块后重建分类、元件索引与粉网络。

        推动/拉回会改变粉的端点、导体集合与电源位置（例如被抱走的红石块），
        因此不能只刷新粉网络，必须整套重建；调用方负责把 ``self.*`` 重新
        绑定到主循环的局部变量，并按坐标补齐动态状态。
        """
        parts = classify_world(self.world)
        for key in ("repeaters", "comparators", "torches", "bulbs", "levers",
                    "observers", "mechanicals", "conductors"):
            parts.setdefault(key, {})
        self.notes = parts["notes"]
        self.commands = dict(parts["commands"])
        self.redstone_blocks = set(parts["redstone_blocks"])
        self.dust = set(parts["dust"])
        self.solids = set(parts["solids"])
        self.conductors = set(parts["conductors"])
        self.muted = set(parts["muted"])
        self.index = ComponentIndex(parts)
        self.repeaters = self.index.repeaters
        self.comparators = self.index.comparators
        self.torches = self.index.torches
        self.bulbs = self.index.bulbs
        self.levers = self.index.levers
        self.observers = self.index.observers
        self.mechanicals = self.index.mechanicals
        self.dust_faces = dust_power_faces(self.world, dot_dust=self.dot_dust)
        self.network = DustNetwork(self.world, self.dust, self.dust_faces,
                                   self.conductors, dot_dust=self.dot_dust)
        self.mechanics = Mechanics(self.index, self.network,
                                   self.redstone_blocks, world=self.world,
                                   storage=self.storage,
                                   containers=self.containers)

    def _apply_piston_move(self, position: Coord, info: dict,
                           cells: List[Coord], breaks: List[Coord],
                           retract: bool = False) -> bool:
        """把活塞动作真正写回世界（Wiki: Piston → Extension/Retraction）。

        * 伸出：把路径上的方块由远到近各前移一格，活塞头占据
          ``position + facing``，路径末端被“破坏”的方块直接移除；
        * 收回：移除活塞头；黏性活塞把 ``position + 2×facing`` 处可拉动的
          方块拉回 ``position + facing``，不可拉动的方块留在原地。

        返回世界是否被改动（改动后需要重建索引）。
        """
        facing = info["facing"]
        head = add(position, facing)
        updates: Dict[Coord, Optional[dict]] = {}
        if retract:
            updates[head] = None
            if info["id"] == "sticky_piston":
                beyond = add(head, facing)
                block = self.world.get(beyond)
                if block is not None and _is_pushable(block):
                    updates[head] = block
                    updates[beyond] = None
        else:
            for cell in breaks:
                updates[cell] = None
            for cell in reversed(cells):
                updates[add(cell, facing)] = self.world.get(cell)
            updates[head] = {
                "id": "piston_head",
                "props": {
                    "facing": info["facing_name"],
                    "type": ("sticky" if info["id"] == "sticky_piston"
                             else "normal"),
                    "short": "false",
                },
                "nbt": None,
            }
        changed = False
        for cell, block in updates.items():
            if block is None:
                if self.world.pop(cell, None) is not None:
                    changed = True
            else:
                self.world[cell] = block
                changed = True
        if changed:
            self._rebuild_indexes()
        return changed

    def run(self, launch: List[Coord], max_ticks: Optional[int] = None,
            initial_player: Optional[Tuple[float, float, float]] = None,
            tick_inputs: Optional[Dict[int, Dict[Coord, object]]] = None) -> dict:
        limit = max_ticks if max_ticks is not None else self.limit_ticks
        tick_inputs = tick_inputs or {}

        for position in launch:
            self.world[position] = {"id": "redstone_block", "props": {}, "nbt": None}
            self.redstone_blocks.add(position)
            # 启动红石块会改变相邻粉的形状/端点（电源会吸引粉）。
            # 旧实现只改了 world 与 redstone_blocks，粉网络仍按注入前
            # 的几何计算，导致端点方向错误。
            self.dust.discard(position)
            self.conductors.discard(position)
            self.solids.discard(position)
        if launch:
            self._refresh_dust()

        repeaters = self.repeaters
        comparators = self.comparators
        torches = self.torches
        bulbs = self.bulbs
        levers = self.levers
        notes = self.notes
        muted = self.muted
        world = self.world
        mechanics = self.mechanics
        network = self.network

        state = SimState()
        state.rep_out = {
            position: world[position]["props"].get("powered", "false") == "true"
            for position in repeaters}
        state.comp_out = {
            position: _clamp_signal(_as_int(
                world[position].get("output_signal", 0)))
            for position in comparators}
        state.torch_lit = {position: info["lit"] for position, info in torches.items()}
        state.level = {
            cell: _clamp_signal(_as_int(
                world[cell]["props"].get("power", 0)))
            for cell in self.dust}
        state.strong = {}
        state.weak = {}
        state.observer_pulse = {
            position: (world[position]["props"].get("powered", "false")
                       == "true")
            for position in self.observers}

        # 静态外部输入（拉杆/压力板/阳光探测器等）在世界初始状态里就已经
        # 生效；用它们初始化外部源，避免侦测器把“本来就有电”误判成
        # tick 0 的状态变化。tick_inputs 属于运行时变化，不放进初始值。
        initial_external: Dict[Coord, int] = {}
        for position, info in self.levers.items():
            value = 15 if info["on"] else 0
            raw = self.inputs.get(position)
            if raw is not None:
                value = _input_value(raw, "lever")
            if value:
                initial_external[position] = value
        for position, info in self.sensors.items():
            props = info["props"]
            block_id = info["id"]
            value = 0
            if (block_id.endswith("_pressure_plate")
                    or block_id in ("tripwire_hook", "detector_rail")):
                value = 15 if props.get("powered", "false") == "true" else 0
            elif block_id == "daylight_detector":
                value = _clamp_signal(_as_int(props.get("power", 0)))
                if props.get("inverted") == "true":
                    value = 15 - value
            raw = self.inputs.get(position)
            if raw is not None:
                value = _input_value(raw, block_id, props)
            if value:
                initial_external[position] = value
        state.external_sources = initial_external

        bulb_lit = {position: info["lit"] for position, info in bulbs.items()}
        bulb_prev = {position: False for position in bulbs}
        note_state = {
            position: (world[position]["props"].get("powered", "false")
                       == "true")
            for position in notes}
        command_state = {position: False for position in self.commands}
        # 红石火把：熄灭时间窗口、烧毁、红石块上的永久熄灭、复燃冷却
        torch_off_times = {position: [] for position in torches}
        torch_burned = set()
        torch_permanent = set()
        torch_redo_at: Dict[Coord, int] = {}

        # 机械元件状态
        mech_prev = {position: False for position in self.mechanicals}
        mech_lit: Dict[Coord, bool] = {}
        mech_open: Dict[Coord, bool] = {}
        mech_locked: Dict[Coord, bool] = {}
        mech_powered: Dict[Coord, bool] = {}
        mech_extended: Dict[Coord, bool] = {}
        lamp_off_at: Dict[Coord, int] = {}
        mech_events: List[dict] = []
        mech_triggered: Dict[Coord, bool] = {}
        mech_trigger_until: Dict[Coord, int] = {}
        mech_snapshot: Dict[Coord, tuple] = {}
        # 漏斗冷却：每次成功转移后 8 gt（Wiki: Hopper → Cooldown）。
        hopper_cooldown: Dict[Coord, int] = {}
        # 按钮按下后的自动弹起时刻：石头 20 gt、木质 30 gt
        # （Wiki: Button → Activation）。
        button_until: Dict[Coord, int] = {}
        for position, info in self.mechanicals.items():
            kind = info["id"]
            props = info["props"]
            if kind == "redstone_lamp":
                mech_lit[position] = props.get("lit", "false") == "true"
            elif kind == "hopper":
                mech_locked[position] = props.get("enabled", "true") == "false"
            elif (kind.endswith("_door") or kind.endswith("_trapdoor")
                  or kind.endswith("_fence_gate")):
                mech_open[position] = props.get("open", "false") == "true"
            elif kind in ("powered_rail", "activator_rail", "detector_rail"):
                mech_powered[position] = props.get("powered", "false") == "true"
            elif kind in ("piston", "sticky_piston"):
                mech_extended[position] = props.get("extended", "false") == "true"
            elif kind in ("dispenser", "dropper"):
                triggered = props.get("triggered", "false") == "true"
                mech_triggered[position] = triggered
                if triggered:
                    mech_trigger_until[position] = 4
        for position, info in self.mechanicals.items():
            if info["id"] in ("bell", "dragon_head", "piglin_head"):
                mech_prev[position] = (
                    info["props"].get("powered", "false") == "true")

        scheduled: Dict[tuple, int] = {}
        scheduled_value: Dict[tuple, object] = {}
        pending: List[List[tuple]] = [[] for _ in range(limit + 16)]
        sequence = 0
        events: List[dict] = []
        player_track: List[dict] = []
        player = initial_player
        start_player = initial_player
        ever_on = {position for position, value in state.rep_out.items()
                   if value}

        # Litematica 可能保存了正在输出的侦测器（powered=true）；
        # 给它补一个 2 gt 的脉冲结束，避免永久保持高电平。
        for position, active in state.observer_pulse.items():
            if not active:
                continue
            scheduled[("observer_end", position)] = sequence
            pending[2].append(("observer_end", position, False, sequence))
            sequence += 1

        def snapshot_mechanical(position: Coord) -> tuple:
            info = self.mechanicals[position]
            kind = info["id"]
            # mech_prev 只是模拟器内部的“是否被激活”，不是方块状态；
            # 只对没有专门状态字段的钟/头/垂滴叶作为代理。
            proxy = kind in ("bell", "dragon_head", "piglin_head",
                             "big_dripleaf")
            return (
                mech_lit.get(position), mech_open.get(position),
                mech_locked.get(position), mech_powered.get(position),
                mech_extended.get(position), mech_triggered.get(position),
                mech_prev.get(position) if proxy else None,
            )

        mech_snapshot = {position: snapshot_mechanical(position)
                         for position in self.mechanicals}

        def observer_signature(position: Coord) -> tuple:
            target = self.observers[position]["target"]
            block = world.get(target)
            return (
                block["id"] if block is not None else None,
                tuple(sorted((block["props"] or {}).items()))
                if block is not None else (),
                state.level.get(target, 0),
                state.rep_out.get(target, False),
                state.comp_out.get(target, 0),
                state.torch_lit.get(target, False),
                bulb_lit.get(target, False),
                state.observer_pulse.get(target, False),
                state.external_sources.get(target, 0),
                mech_snapshot.get(target),
                note_state.get(target, False) if target in notes else None,
            )

        observer_prev = {position: observer_signature(position)
                         for position in self.observers}

        for tick in range(0, limit):
            # ① 到期事件
            for kind, position, value, seq in pending[tick]:
                key = (kind, position)
                if scheduled.get(key) != seq:
                    continue
                scheduled.pop(key, None)
                scheduled_value.pop(key, None)
                if kind == "repeater":
                    state.rep_out[position] = value
                    if value:
                        ever_on.add(position)
                elif kind == "comparator":
                    state.comp_out[position] = value
                elif kind == "torch":
                    if position in torch_permanent:
                        state.torch_lit[position] = False
                    elif value is False:
                        attach = torches[position]["attach"]
                        if attach in self.redstone_blocks:
                            # 红石块上的火把亮 2 gt 后永久熄灭（AGNETS §6.2）
                            torch_permanent.add(position)
                        elif state.torch_lit[position]:
                            times = torch_off_times[position]
                            times.append(tick)
                            times[:] = [item for item in times if tick - item <= 60]
                            if len(times) >= 8:
                                torch_burned.add(position)
                                torch_redo_at[position] = tick + 60
                        state.torch_lit[position] = False
                    elif position not in torch_burned:
                        state.torch_lit[position] = value
                elif kind == "bulb":
                    bulb_lit[position] = not bulb_lit[position]
                elif kind == "observer_start":
                    state.observer_pulse[position] = True
                elif kind == "observer_end":
                    state.observer_pulse[position] = False

            # ①.5 漏斗物品转移（Wiki: Hopper → 先 push 后 pull，8 gt 冷却）
            for position, container in self.containers.items():
                if container.id != "hopper":
                    continue
                # 锁定要实时判定：上 tick 的 mech_locked 会晚一格，
                # 让已通电的漏斗在首 tick 抢先转移一次物品。
                if mechanics.activates_mech(position, state,
                                            block_id="hopper"):
                    continue
                if tick < hopper_cooldown.get(position, 0):
                    continue
                info = self.mechanicals.get(position)
                facing = info["facing"] if info is not None else (0, -1, 0)
                moved = 0
                target = self.containers.get(add(position, facing))
                if target is not None:
                    # 朝下推送时物品从目标上方进入（熔炉只进输入槽）。
                    moved = container.push_into(
                        target, from_top=facing == (0, -1, 0))
                source = self.containers.get(
                    (position[0], position[1] + 1, position[2]))
                if source is not None:
                    moved += container.pull_from(source, from_top=True)
                if moved:
                    hopper_cooldown[position] = tick + 8

            # 侦测器在每 tick 末尾检测（见 ⑬）；这里不再提前采样。
            # ② 传感器/外部输入 + 电源格 → 强度
            per_tick = tick_inputs.get(tick, {})
            external_sources: Dict[Coord, int] = {}
            for position, info in levers.items():
                raw = per_tick.get(position, self.inputs.get(position))
                if info["id"].endswith("_button"):
                    # 按钮不需要一直按住：注入一次按下后按 Wiki 的保持
                    # 时长自动弹起（石头 20 gt、木质 30 gt），松开后再按
                    # 才会产生新的上升沿。
                    if raw is not None:
                        if _input_value(raw, "lever") > 0:
                            # 只有石头/抛光黑石按钮是 20 gt，其余
                            # （橡木、云杉、绯红木…）都是木质按钮 30 gt。
                            hold = (20 if info["id"] in (
                                "stone_button",
                                "polished_blackstone_button") else 30)
                            button_until[position] = tick + hold
                        else:
                            button_until.pop(position, None)
                    value = 15 if tick < button_until.get(position, 0) else 0
                else:
                    value = 15 if info["on"] else 0
                    if raw is not None:
                        value = _input_value(raw, "lever")
                if value:
                    external_sources[position] = value
            for position, info in self.sensors.items():
                props = info["props"]
                block_id = info["id"]
                value = 0
                if (block_id.endswith("_pressure_plate")
                        or block_id in ("tripwire_hook", "detector_rail")):
                    value = 15 if props.get("powered", "false") == "true" else 0
                elif block_id == "daylight_detector":
                    value = _clamp_signal(_as_int(props.get("power", 0)))
                    if props.get("inverted") == "true":
                        value = 15 - value
                raw = per_tick.get(position, self.inputs.get(position))
                if raw is not None:
                    value = _input_value(raw, block_id, props)
                if value:
                    external_sources[position] = value
            # 外部输入也可以直接作用于任意坐标（便于测试/脚本驱动）
            for position, raw in per_tick.items():
                if position in external_sources:
                    continue
                block = world.get(position)
                block_id = block["id"] if block is not None else "unknown"
                props = block["props"] if block is not None else {}
                value = _input_value(raw, block_id, props)
                if value:
                    external_sources[position] = value
            state.external_sources = external_sources
            sources: Dict[Coord, int] = dict(external_sources)
            # 能直接给相邻粉供电的电源（不含中继器/比较器/侦测器输出格）
            dust_sources: Dict[Coord, int] = dict(external_sources)
            for position in self.redstone_blocks:
                sources[position] = 15
                dust_sources[position] = 15
            for position, lit in state.torch_lit.items():
                if lit:
                    for delta in NEIGHBORS:
                        cell = add(position, delta)
                        if cell != torches[position]["attach"]:
                            sources[cell] = 15
                            dust_sources[cell] = 15
            for cell, positions in self.index.rep_front.items():
                if any(state.rep_out[pos] for pos in positions):
                    sources[cell] = 15
            for cell, positions in self.index.comp_front.items():
                value = max((state.comp_out[pos] for pos in positions), default=0)
                if value:
                    sources[cell] = max(sources.get(cell, 0), value)
            for position, active in state.observer_pulse.items():
                if active:
                    sources[self.observers[position]["front"]] = 15
            state.sources = sources

            # ③ 强充能（导体）
            strong: Dict[Coord, int] = {}
            for cell in self.index.rep_front:
                if (cell in self.conductors
                        and any(state.rep_out[pos] for pos in self.index.rep_front[cell])):
                    strong[cell] = 15
            for cell in self.index.comp_front:
                value = max((state.comp_out[pos]
                             for pos in self.index.comp_front[cell]), default=0)
                if value and cell in self.conductors:
                    strong[cell] = max(strong.get(cell, 0), value)
            for cell in self.index.torch_above:
                if (cell in self.conductors
                        and any(state.torch_lit[pos]
                                for pos in self.index.torch_above[cell])):
                    strong[cell] = 15
            for position, active in state.observer_pulse.items():
                if active:
                    front = self.observers[position]["front"]
                    if front in self.conductors:
                        strong[front] = 15
            # 电源元件给附着方块 / 下方方块强充能
            for position, value in external_sources.items():
                sensor = self.sensors.get(position)
                attach = sensor["attach"] if sensor is not None else None
                lever = levers.get(position)
                if lever is not None:
                    attach = lever.get("attach")
                if attach is not None and attach in self.conductors:
                    strong[attach] = max(strong.get(attach, 0), value)
            state.strong = strong

            # ④ 粉电平（每个分量 BFS）
            network.solve(sources, strong, self.redstone_blocks, levers,
                          level=state.level, dust_sources=dust_sources)

            # ⑤ 弱充能
            # AGNETS §2：只有红石粉能给方块弱充能；被充能的方块不能再
            # 充能其他方块，所以这里不再把强充能方块的水平邻居转为弱充能。
            weak: Dict[Coord, int] = {}
            for cell, value in state.level.items():
                if value <= 0:
                    continue
                below = (cell[0], cell[1] - 1, cell[2])
                if below in self.conductors:
                    weak[below] = max(weak.get(below, 0), value)
                for target in network.targets.get(cell, ()):
                    if target in self.conductors:
                        weak[target] = max(weak.get(target, 0), value)
            state.weak = weak

            # ⑥ 中继器
            for position, info in repeaters.items():
                key = ("repeater", position)
                locked = False
                for side in sides(info["facing"]):
                    side_pos = add(position, side)
                    other = repeaters.get(side_pos)
                    if (other is not None and state.rep_out[side_pos]
                            and other["front"] == position):
                        locked = True
                        break
                    other_comp = comparators.get(side_pos)
                    if (other_comp is not None and state.comp_out[side_pos] > 0
                            and other_comp["front"] == position):
                        locked = True
                        break
                if locked:
                    # 锁存时保持输出，并取消未到期的变化
                    scheduled.pop(key, None)
                    scheduled_value.pop(key, None)
                    continue
                value = mechanics.input_level(info["back"], state,
                                              below=info.get("below"),
                                              position=position) > 0
                current = state.rep_out[position]
                if value != current:
                    if key not in scheduled:
                        when = tick + info["delay"] * 2
                        if when < len(pending):
                            scheduled[key] = sequence
                            scheduled_value[key] = value
                            pending[when].append(("repeater", position, value,
                                                  sequence))
                            sequence += 1
                elif key in scheduled and scheduled_value.get(key) is False:
                    # AGNETS §6.3：短负脉冲不传；短正脉冲会被延迟拉长，
                    # 所以只撤销“计划输出低”的下降沿。
                    scheduled.pop(key, None)
                    scheduled_value.pop(key, None)

            # ⑦ 比较器
            for position, info in comparators.items():
                main = mechanics.input_level(info["back"], state,
                                             below=info.get("below"),
                                             position=position)
                stored = mechanics.read_storage(info, bulb_lit, state.strong)
                if stored is not None:
                    main = stored
                side = 0
                for side_pos in info["sides"]:
                    # AGNETS §3.2：侧输入只接受红石块、激活粉、指向它的
                    # 中继器/比较器/侦测器；普通充能方块与拉杆/火把无效。
                    if side_pos in self.redstone_blocks:
                        side = 15
                    side = max(side, state.level.get(side_pos, 0))
                    other = repeaters.get(side_pos)
                    if (other is not None and state.rep_out[side_pos]
                            and other["front"] == position):
                        side = 15
                    other_comp = comparators.get(side_pos)
                    if (other_comp is not None and state.comp_out[side_pos] > 0
                            and other_comp["front"] == position):
                        side = max(side, state.comp_out[side_pos])
                    observer = self.observers.get(side_pos)
                    if (observer is not None and state.observer_pulse.get(side_pos)
                            and observer["front"] == position):
                        side = 15
                result = (max(0, main - side) if info["mode"] == "subtract"
                          else (main if main >= side else 0))
                key = ("comparator", position)
                if result != state.comp_out[position]:
                    if key not in scheduled:
                        when = tick + 2
                        if when < len(pending):
                            scheduled[key] = sequence
                            scheduled_value[key] = result
                            pending[when].append(("comparator", position, result,
                                                  sequence))
                            sequence += 1
                elif key in scheduled:
                    # 短脉冲过滤：输入回到原值就撤销计划刻
                    scheduled.pop(key, None)
                    scheduled_value.pop(key, None)

            # ⑧ 红石火把
            for position, info in torches.items():
                key = ("torch", position)
                attach = info["attach"]
                if position in torch_permanent:
                    state.torch_lit[position] = False
                    scheduled.pop(key, None)
                    scheduled_value.pop(key, None)
                    continue
                if position in torch_burned:
                    state.torch_lit[position] = False
                    scheduled.pop(key, None)
                    scheduled_value.pop(key, None)
                    powered = (strong.get(attach, 0) > 0
                               or weak.get(attach, 0) > 0)
                    # 冷却结束且附着方块不再充能：视为收到相邻更新而复燃
                    if tick >= torch_redo_at.get(position, 0) and not powered:
                        torch_burned.discard(position)
                        state.torch_lit[position] = True
                    continue
                powered = (strong.get(attach, 0) > 0
                           or weak.get(attach, 0) > 0)
                want = False if attach in self.redstone_blocks else not powered
                if want != state.torch_lit[position]:
                    if key not in scheduled:
                        when = tick + 2
                        if when < len(pending):
                            scheduled[key] = sequence
                            scheduled_value[key] = want
                            pending[when].append(("torch", position, want,
                                                  sequence))
                            sequence += 1
                elif key in scheduled:
                    # AGNETS §6.2：≤1 rt 的短脉冲不响应，输入回到原状态即撤销
                    scheduled.pop(key, None)
                    scheduled_value.pop(key, None)

            # ⑨ 机械元件（红石灯、活塞、发射器、门、铁轨、TNT…）
            for position, info in self.mechanicals.items():
                kind = info["id"]
                # 只有活塞有“面向侧电源无效”的例外
                piston_facing = (info.get("facing")
                                 if kind in ("piston", "sticky_piston") else None)
                active = mechanics.activates_mech(
                    position, state, block_id=kind,
                    piston_facing=piston_facing)
                if (kind.endswith("_door")
                        and not active):
                    # 门的两半共享 open 状态：任意一半被激活，整扇门打开。
                    pair = self.index.door_pairs.get(position)
                    if pair is not None:
                        active = mechanics.activates_mech(
                            pair, state, block_id=kind,
                            piston_facing=None)
                previous = mech_prev[position]
                rising = active and not previous
                if kind == "redstone_lamp":
                    # 立即亮、无信号 4 gt 后灭（AGNETS §6.4）
                    if active:
                        mech_lit[position] = True
                        lamp_off_at.pop(position, None)
                    elif mech_lit.get(position):
                        deadline = lamp_off_at.get(position)
                        if deadline is None:
                            lamp_off_at[position] = tick + 4
                        elif tick >= deadline:
                            mech_lit[position] = False
                            lamp_off_at.pop(position, None)
                elif kind in ("dispenser", "dropper"):
                    if rising:
                        mech_events.append({
                            "game_tick": tick + 4, "pos": position,
                            "kind": "dispense" if kind == "dispenser" else "drop",
                        })
                        mech_triggered[position] = True
                        mech_trigger_until[position] = tick + 4
                elif kind == "crafter":
                    if rising:
                        mech_events.append({"game_tick": tick + 1,
                                            "pos": position, "kind": "craft"})
                elif kind in ("powered_rail", "activator_rail", "detector_rail"):
                    if (kind == "detector_rail"
                            and state.external_sources.get(position, 0) > 0):
                        # 探测铁轨既是机械也是传感器：矿车/外部供电
                        # 与红石激活取并集，不能被机械循环覆写。
                        mech_powered[position] = True
                    else:
                        mech_powered[position] = active
                elif kind == "hopper":
                    # 漏斗行为相反：激活 = 锁定（只锁输出）
                    mech_locked[position] = active
                elif kind in ("piston", "sticky_piston"):
                    # 状态机 + 可推动性检查；推动/拉回会真实改写世界，
                    # 并重建粉/元件索引（被抱走的红石块会改变电源位置）。
                    # 只在上升沿尝试伸出：被阻挡的活塞不应每 tick 重复
                    # 报告 piston_blocked。
                    if (active and not previous
                            and not mech_extended.get(position)):
                        movable, cells, breaks = _piston_path(
                            world, position, info["facing"])
                        if movable:
                            mech_extended[position] = True
                            moved_world = self._apply_piston_move(
                                position, info, cells, breaks)
                            mech_events.append({
                                "game_tick": tick + 2, "pos": position,
                                "kind": "piston_extend",
                                "moved": [list(cell) for cell in cells],
                                "broken": [list(cell) for cell in breaks],
                            })
                        else:
                            mech_extended[position] = False
                            moved_world = False
                            mech_events.append({"game_tick": tick,
                                                "pos": position,
                                                "kind": "piston_blocked"})
                    elif not active and mech_extended.get(position):
                        mech_extended[position] = False
                        moved_world = self._apply_piston_move(
                            position, info, [], [], retract=True)
                        mech_events.append({
                            "game_tick": tick + 2, "pos": position,
                            "kind": "piston_retract",
                            "sticky": kind == "sticky_piston",
                        })
                    else:
                        moved_world = False
                    if moved_world:
                        # 世界变了：重绑局部别名并给新出现的元件补状态。
                        # 被活塞覆盖/破坏的粉与元件必须从状态表里移除，
                        # 否则残留电平会继续给相邻方块弱充能（等于“被删掉
                        # 的方块还在供电”）。
                        for pos in list(state.level):
                            if pos not in self.dust:
                                del state.level[pos]
                        for table, live in (
                                (state.rep_out, self.repeaters),
                                (state.comp_out, self.comparators),
                                (state.torch_lit, self.torches),
                                (state.observer_pulse, self.observers),
                                (state.external_sources,
                                 set(self.levers) | set(self.sensors))):
                            for pos in list(table):
                                if pos not in live:
                                    del table[pos]
                        repeaters = self.repeaters
                        comparators = self.comparators
                        torches = self.torches
                        bulbs = self.bulbs
                        levers = self.levers
                        notes = self.notes
                        mechanicals = self.mechanicals
                        mechanics = self.mechanics
                        network = self.network
                        for pos in repeaters:
                            state.rep_out.setdefault(
                                pos,
                                world[pos]["props"].get("powered", "false")
                                == "true")
                        for pos in comparators:
                            state.comp_out.setdefault(
                                pos, _clamp_signal(_as_int(
                                    world[pos].get("output_signal", 0))))
                        for pos in torches:
                            state.torch_lit.setdefault(pos,
                                                       torches[pos]["lit"])
                        for pos in self.observers:
                            state.observer_pulse.setdefault(
                                pos,
                                world[pos]["props"].get("powered", "false")
                                == "true")
                        for pos in bulbs:
                            bulb_lit.setdefault(pos, bulbs[pos]["lit"])
                            bulb_prev.setdefault(pos, False)
                        for pos in notes:
                            note_state.setdefault(
                                pos,
                                world[pos]["props"].get("powered", "false")
                                == "true")
                        for pos in mechanicals:
                            mech_prev.setdefault(pos, False)
                            mech_extended.setdefault(
                                pos,
                                mechanicals[pos]["props"].get(
                                    "extended", "false") == "true")
                elif kind == "tnt":
                    if rising:
                        mech_events.append({"game_tick": tick + 80,
                                            "pos": position, "kind": "tnt_ignite"})
                elif (kind.endswith("_door") or kind.endswith("_trapdoor")
                      or kind.endswith("_fence_gate")):
                    mech_open[position] = active
                elif kind in ("bell", "dragon_head", "piglin_head",
                              "big_dripleaf"):
                    if rising:
                        mech_events.append({"game_tick": tick, "pos": position,
                                            "kind": kind})
                mech_prev[position] = active

            # 发射器/投掷器的 triggered 方块状态只保持 4 gt
            for position, deadline in list(mech_trigger_until.items()):
                if tick >= deadline:
                    mech_triggered[position] = False
                    mech_trigger_until.pop(position, None)

            # 机械状态快照，供侦测器在本 tick 末尾检测方块状态变化
            for position in self.mechanicals:
                mech_snapshot[position] = snapshot_mechanical(position)

            # ⑩ 铜灯：上升沿翻转，1 gt 后生效（Wiki: Copper Bulb）
            for position in bulbs:
                active = mechanics.activates_mech(position, state,
                                                  block_id="copper_bulb")
                if active and not bulb_prev[position]:
                    start = tick + 1
                    if start < len(pending):
                        scheduled[("bulb", position)] = sequence
                        pending[start].append(("bulb", position, None,
                                               sequence))
                        sequence += 1
                bulb_prev[position] = active

            # ⑪ 音符盒
            for position, info in notes.items():
                active = mechanics.activates_mech(position, state,
                                                  block_id="note_block")
                if active and not note_state[position]:
                    if position not in muted:
                        events.append({
                            "game_tick": tick,
                            "pos": position,
                            "pitch": info["pitch"],
                            "instrument": info["instrument"],
                        })
                note_state[position] = active

            # ⑫ 命令方块
            for position, text in self.commands.items():
                active = mechanics.activates_mech(position, state,
                                                  block_id="command_block")
                if active and not command_state[position]:
                    if text.startswith("tp "):
                        target = self._parse_tp_target(position, text)
                        if target:
                            player = target
                            player_track.append({"game_tick": tick, "pos": target})
                command_state[position] = active

            # ⑬ 侦测器：比较本 tick 末尾状态与上一 tick 末尾状态，
            # 变化后 2 gt 输出、持续 2 gt。放在最后采样，避免把
            # 同一 tick 内的方块状态变化推迟 1 gt。
            for position in self.observers:
                signature = observer_signature(position)
                previous = observer_prev.get(position)
                observer_prev[position] = signature
                if previous is None or previous == signature:
                    continue
                if (state.observer_pulse[position]
                        or ("observer_start", position) in scheduled):
                    continue
                start = tick + 2
                if start < len(pending):
                    scheduled[("observer_start", position)] = sequence
                    pending[start].append(("observer_start", position, True,
                                           sequence))
                    sequence += 1
                    if start + 2 < len(pending):
                        scheduled[("observer_end", position)] = sequence
                        pending[start + 2].append(("observer_end", position,
                                                   False, sequence))
                        sequence += 1

        return {
            "final_state": state,
            "events": events,
            "mechanical_events": mech_events,
            "player_track": player_track,
            "player": player,
            "initial_player": start_player,
            "powered_repeaters": ever_on,
            # 便于测试/调试：传输元件的最终状态
            "final_repeaters": dict(state.rep_out),
            "final_comparators": dict(state.comp_out),
            # 便于测试/调试：火把、铜灯与机械元件的最终状态
            "final_torches": dict(state.torch_lit),
            # 便于调试：粉电平（Litematica 保存的是运行中状态，靠它定位断点）
            "final_dust": {position: level for position, level
                           in state.level.items() if level},
            "final_bulbs": dict(bulb_lit),
            "final_mechanicals": {
                "lamps": dict(mech_lit),
                "doors": dict(mech_open),
                "pistons": dict(mech_extended),
                "rails": dict(mech_powered),
                "locked_hoppers": dict(mech_locked),
            },
        }

    # ── 命令方块 ───────────────────────────────────────────
    @staticmethod
    def _parse_tp_target(position: Coord, text: str):
        parts = text.split()
        if len(parts) < 2:
            return None
        result = []
        for axis, part in zip(position, parts[-3:]):
            try:
                if part.startswith("~"):
                    offset = float(part[1:]) if len(part) > 1 else 0.0
                    result.append(axis + offset)
                elif part.startswith("^"):
                    return None
                else:
                    result.append(float(part))
            except ValueError:
                return None
        return tuple(result)

