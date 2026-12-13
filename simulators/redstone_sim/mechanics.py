"""红石谓词：中继器/比较器输入、比较器读取与机械元件激活。

这些规则直接对应 AGNETS.md §3 / §5 / §6，和生成器共享同一套语义。
"""

from typing import Dict, Optional

from .common import NEIGHBORS, QUASI_CONNECTIVITY_IDS, Coord, add, is_conductor
from .components import ComponentIndex
from .dust import DustNetwork
from .storage import storage_signal


class SimState:
    """一个游戏 tick 内的动态红石状态（主循环每 tick 原地更新）。"""

    __slots__ = ("rep_out", "comp_out", "torch_lit", "level", "strong", "weak",
                 "observer_pulse", "sources", "external_sources")

    def __init__(self):
        self.rep_out: Dict[Coord, bool] = {}
        self.comp_out: Dict[Coord, int] = {}
        self.torch_lit: Dict[Coord, bool] = {}
        self.level: Dict[Coord, int] = {}
        self.strong: Dict[Coord, int] = {}
        self.weak: Dict[Coord, int] = {}
        self.observer_pulse: Dict[Coord, bool] = {}
        # 本 tick 所有“电源格 → 强度”，用于统一电源判定
        self.sources: Dict[Coord, int] = {}
        # 传感器/按钮/压力板等外部输入格 → 强度
        self.external_sources: Dict[Coord, int] = {}


class Mechanics:
    """把元件索引 + 粉网络包装成无状态的判定器。"""

    def __init__(self, index: ComponentIndex, dust: DustNetwork,
                 redstone_blocks: set, world: Optional[dict] = None,
                 storage: Optional[dict] = None,
                 containers: Optional[dict] = None):
        self.index = index
        self.dust = dust
        self.redstone_blocks = redstone_blocks
        self.world = world or {}
        self.storage = storage
        # 动态容器（漏斗传输会改变装载度）；静态 NBT 读数只是初始值。
        self.containers = containers

    # ── 中继器 / 比较器输入 ────────────────────────────────
    def input_level(self, cell: Coord, state: SimState,
                    below: Optional[Coord] = None,
                    position: Optional[Coord] = None) -> int:
        """输入端（后侧格）收到的强度。

        AGNETS §3.2：后侧格本身是电源/强或弱充能方块/激活粉/指向它的
        中继器/比较器/侦测器/未熄灭火把；此外**紧贴元件下方的充能方块**
        也算输入。

        注意“指向它的元件”必须位于**后侧格本身**（直接相邻），而不是
        隔一格空气的元件。元件输出到它正前方那一格：如果正前方是空气，
        空气不会保存信号，也就不可能再给后面的中继器供电。
        """
        index = self.index
        best = 0
        if cell in self.redstone_blocks:
            best = 15
        if cell in index.levers and index.levers[cell]["on"]:
            best = 15
        external = state.external_sources.get(cell, 0)
        if external > best:
            best = external
        if state.torch_lit.get(cell, False):
            best = 15

        if position is not None:
            # 后侧格里的元件输出端正对本元件：直接相邻连接。
            other = index.repeaters.get(cell)
            if (other is not None and other["front"] == position
                    and state.rep_out.get(cell, False)):
                best = 15
            other = index.comparators.get(cell)
            if (other is not None and other["front"] == position
                    and state.comp_out.get(cell, 0) > 0):
                best = max(best, state.comp_out[cell])
            other = index.observers.get(cell)
            if (other is not None and other["front"] == position
                    and state.observer_pulse.get(cell, False)):
                best = 15

        best = max(best, state.level.get(cell, 0))
        best = max(best, state.strong.get(cell, 0))
        best = max(best, state.weak.get(cell, 0))
        if below is not None:
            best = max(best, state.strong.get(below, 0))
            best = max(best, state.weak.get(below, 0))
        return best

    def read_storage(self, info: dict,
                     bulb_lit: Dict[Coord, bool],
                     strong: Optional[Dict[Coord, int]] = None) -> Optional[int]:
        """比较器读取后方方块（AGNETS §6.3 / §7）。

        * 正后方直接可读；
        * 隔一个红石导体后的一格也可读；若中间导体被强充能到 15，
          比较器输出 15（Wiki: MC-64394，JE）；
        * 铜灯读亮/灭（15/0），其它方块按属性 / NBT / 外部注入读取。
        """
        back = info["back"]
        far = info["far"]
        for index, position in enumerate((back, far)):
            if index == 1:
                middle = self.world.get(back)
                if middle is None or not is_conductor(middle["id"]):
                    break
                if strong is not None and strong.get(back, 0) >= 15:
                    return 15
            if position in self.index.bulbs:
                return 15 if bulb_lit.get(position) else 0
            if self.containers is not None:
                container = self.containers.get(position)
                if container is not None:
                    return container.signal()
            value = storage_signal(self.world.get(position), position,
                                   self.storage)
            if value is not None:
                return value
        return None

    # ── 机械元件激活（AGNETS §3.1）─────────────────────────
    def activates_mech(self, cell: Coord, state: SimState,
                       block_id: Optional[str] = None,
                       piston_facing: Optional[tuple] = None) -> bool:
        if self._active_at(cell, state, piston_facing):
            return True
        # JE 半连接性：活塞/投掷器/发射器正上方那格满足规则 1–4 即激活。
        if block_id in QUASI_CONNECTIVITY_IDS:
            above = (cell[0], cell[1] + 1, cell[2])
            if self._active_at(above, state, piston_facing):
                return True
        return False

    def _active_at(self, cell: Coord, state: SimState,
                   piston_facing: Optional[tuple] = None) -> bool:
        index = self.index
        facing_cell = (None if piston_facing is None
                       else add(cell, piston_facing))
        # 1. 毗邻开启电源（活塞面向那一侧的电源无效）
        for delta in NEIGHBORS:
            if piston_facing is not None and delta == piston_facing:
                continue
            neighbor = add(cell, delta)
            if neighbor in self.redstone_blocks:
                return True
            if neighbor in index.levers and index.levers[neighbor]["on"]:
                return True
            if neighbor in state.external_sources:
                return True
        # 红石火把：torch_around[cell] 是“输出到本格”的火把（已排除附着面）
        for position in index.torch_around.get(cell, ()):
            if not state.torch_lit[position]:
                continue
            delta = (position[0] - cell[0], position[1] - cell[1],
                     position[2] - cell[2])
            if piston_facing is not None and delta == piston_facing:
                continue
            return True
        for position, active in state.observer_pulse.items():
            if not active or index.observers[position]["front"] != cell:
                continue
            if facing_cell is not None and position == facing_cell:
                continue
            return True
        # 2. 毗邻充能导体（强弱皆可；只被激活的方块不算）
        for delta in NEIGHBORS:
            neighbor = add(cell, delta)
            if state.strong.get(neighbor, 0) > 0 or state.weak.get(neighbor, 0) > 0:
                return True
        # 3. 指向它的中继器/比较器（位于活塞面向侧的不算）
        if cell in index.rep_front:
            for position in index.rep_front[cell]:
                if facing_cell is not None and position == facing_cell:
                    continue
                if state.rep_out[position] and index.repeaters[position]["front"] == cell:
                    return True
        if cell in index.comp_front:
            for position in index.comp_front[cell]:
                if facing_cell is not None and position == facing_cell:
                    continue
                if (state.comp_out[position] > 0
                        and index.comparators[position]["front"] == cell):
                    return True
        # 4. 上方粉 / 端点粉
        above = (cell[0], cell[1] + 1, cell[2])
        if state.level.get(above, 0) > 0:
            return True
        for dust_cell in self.dust.endpoint.get(cell, ()):
            if state.level.get(dust_cell, 0) > 0:
                return True
        return False
