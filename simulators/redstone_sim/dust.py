"""红石粉：端点判定、水平连通分量与逐 tick 电平传播。

红石粉有两个容易混淆的连通概念，这里分开实现：

* :func:`dust_components` —— 只按水平四邻切分，供静态审计统计线缆段；
* :class:`DustNetwork` —— 模拟器使用，额外支持「斜上/斜下一次」的连接，
  并遵守压线规则（上方对应格是导体时爬不上去）。

端点按 AGNETS §5 的形状规则计算：

* 十字（没有连接）→ 四面都是端点；
* 直线（一个连接）→ 连接方向 + 对面方向；
* L / T / X（两到四个连接）→ 端点就是连接方向；
* 点状（方块属性 ``dot=true`` / ``shape=dot``）→ 没有端点。
"""

from collections import defaultdict, deque
from typing import Dict, Iterable, List, Optional

from .common import (DUST_POWER_DIRS, HORIZONTAL, NEIGHBORS, Coord, add,
                     dust_connects_to, is_conductor)

# 完整但不导体的方块：粉可以放在它们的顶面
_FULL_NON_CONDUCTOR_IDS = {
    "glass", "glowstone", "sea_lantern", "ice", "packed_ice", "blue_ice",
    "frosted_ice",
    # 顶面是完整正方形、但本身不导体的全方块。Wiki（Opacity/Placement）：
    # 红石粉可以放在任何「full square」支撑面上。
    "piston", "sticky_piston", "observer",
    "slime_block", "honey_block", "mud", "trapped_chest",
}

# 顶面不完整、不能承载红石粉的形状
_NO_DUST_SUPPORT_SUFFIXES = (
    "_fence", "_fence_gate", "_wall", "_door", "_trapdoor", "_leaves",
    "_pane", "_bars", "_carpet", "_sign", "_banner", "_bed", "_candle",
    "_skull", "_head", "_torch", "_lantern", "_button", "_pressure_plate",
    "_rail", "_wire", "_repeater", "_comparator", "_sapling", "_flower",
    "_mushroom", "_crop", "_stem", "_roots", "_sprouts", "_vines", "_kelp",
    "_seagrass", "_coral_fan", "_coral_wall_fan", "_dripleaf", "_pickle",
    "_cluster", "_bud",
)

# 顶面太小、不能承载红石粉的导体
_NO_DUST_SUPPORT_IDS = {"lightning_rod"}


def _is_air_or_fluid(block_id: str) -> bool:
    return block_id in ("air", "cave_air", "void_air", "water", "lava")


def supports_dust(block: dict) -> bool:
    """该方块的顶面能否承载红石粉（AGNETS §5）。

    完整方块（含盖住顶面的上半砖、倒置楼梯）、漏斗与铜灯顶面可以；
    栅栏、墙、门、活板门、树叶、玻璃板等非完整形状不可以。
    """
    block_id = block["id"]
    props = block.get("props") or {}
    if _is_air_or_fluid(block_id):
        return False
    if block_id in _NO_DUST_SUPPORT_IDS:
        return False
    # Wiki：红石粉/中继器/比较器/铁轨可以放在「上半、关闭」的活板门上。
    if block_id.endswith("_trapdoor"):
        return (props.get("half") == "top"
                and props.get("open") == "false")
    if block_id == "hopper" or block_id == "copper_bulb" \
            or block_id.endswith("_copper_bulb"):
        return True
    if block_id.endswith("_slab"):
        return props.get("type") in ("top", "double")
    if block_id.endswith("_stairs"):
        return props.get("half") == "top"
    if block_id in _FULL_NON_CONDUCTOR_IDS or block_id.endswith("_glass"):
        return True
    if block_id.endswith(_NO_DUST_SUPPORT_SUFFIXES):
        return False
    # 不认识的方块按可充能实心方块处理；已知导体顶面完整。
    return is_conductor(block_id)


def position_supports_dust(world: Dict[Coord, dict], position: Coord) -> bool:
    """``position`` 上的红石粉是否有合法垫底方块。"""
    below = (position[0], position[1] - 1, position[2])
    block = world.get(below)
    return block is not None and supports_dust(block)


def _diagonal_dust_direction(world: Dict[Coord, dict], cell: Coord,
                             delta: Coord) -> bool:
    """``cell`` 的 ``delta`` 方向是否连着斜上/斜下 1 格的粉。

    与 :meth:`DustNetwork._links` 使用同一套压线规则：水平中间格是导体时
    斜向连接被切断。
    """
    neighbor = (cell[0] + delta[0], cell[1], cell[2] + delta[2])
    mid = world.get(neighbor)
    if mid is not None and is_conductor(mid["id"]):
        return False
    for dy in (1, -1):
        target = (neighbor[0], neighbor[1] + dy, neighbor[2])
        other = world.get(target)
        if other is not None and other["id"] == "redstone_wire":
            return True
    return False


def dust_power_faces(world: Dict[Coord, dict],
                     dot_dust: Optional[set] = None) -> Dict[Coord, set]:
    """每条红石粉的端点方向（用于弱充能与激活相邻元件）。

    端点方向是「粉指向的格子」相对粉的偏移。红石粉会主动连接相邻粉、
    中继器/比较器、红石火把、标靶、电源与铁轨；这些连接会占用端点。
    斜上/斜下 1 格的粉同样会占用水平端点（即使没有同层水平邻粉）。

    点状粉在游戏里不是方块状态（右键切换），因此由调用方通过
    ``dot_dust`` 坐标集合传入，而不是解析无效的 ``dot=true`` 属性。
    """
    dot_dust = dot_dust or set()
    faces: Dict[Coord, set] = {}
    for cell, block in world.items():
        if block["id"] != "redstone_wire":
            continue
        if cell in dot_dust:
            faces[cell] = set()          # 点状粉没有端点，只充能脚下
            continue
        connections: List[Coord] = []
        for delta in HORIZONTAL:
            neighbor = add(cell, delta)
            other = world.get(neighbor)
            connected = False
            if other is not None:
                other_id = other["id"]
                if not _is_air_or_fluid(other_id):
                    connected = (other_id == "redstone_wire"
                                 or dust_connects_to(other, cell, neighbor))
            if not connected:
                # 斜上/斜下 1 格的粉也会占用这个水平端点。
                connected = _diagonal_dust_direction(world, cell, delta)
            if connected:
                connections.append(delta)

        if not connections:
            # 十字：四面都是端点（普通方块会被弱充能）
            faces[cell] = set(HORIZONTAL)
        elif len(connections) == 1:
            # 直线：连接方向 + 对面方向
            delta = connections[0]
            faces[cell] = {delta, (-delta[0], -delta[1], -delta[2])}
        else:
            # L / T / X：所有连接方向都是端点
            faces[cell] = set(connections)
    return faces


def dust_components(dust: Iterable[Coord]) -> List[List[Coord]]:
    """把红石粉按水平四邻切成若干段（静态审计用）。"""
    dust = set(dust)
    comps: List[List[Coord]] = []
    seen: set = set()
    for start in dust:
        if start in seen:
            continue
        bucket: List[Coord] = []
        queue = deque([start])
        seen.add(start)
        while queue:
            cell = queue.popleft()
            bucket.append(cell)
            for neighbor in _four_neighbors(cell):
                if neighbor in dust and neighbor not in seen:
                    seen.add(neighbor)
                    queue.append(neighbor)
        comps.append(bucket)
    return comps


def _four_neighbors(position: Coord):
    x, y, z = position
    return ((x + 1, y, z), (x - 1, y, z), (x, y, z + 1), (x, y, z - 1))


class DustNetwork:
    """模拟器使用的红石粉网络：连通关系、端点与电平求解。"""

    def __init__(self, world: Dict[Coord, dict], dust: Iterable[Coord],
                 faces: Optional[Dict[Coord, set]] = None,
                 conductors: Optional[set] = None,
                 dot_dust: Optional[set] = None):
        self.world = world
        self.dust = set(dust)
        self.faces = (faces if faces is not None
                      else dust_power_faces(world, dot_dust=dot_dust))
        self.conductors = (conductors if conductors is not None
                           else {position for position, block in world.items()
                                 if is_conductor(block["id"])})

        self.near: Dict[Coord, List[Coord]] = {}
        for cell in self.dust:
            self.near[cell] = self._links(cell)
        self.comp_id, self.components = self._components()

        # 端点 → 被弱充能/激活的格子（每 tick 只查一次，不遍历所有粉）
        self.targets: Dict[Coord, List[Coord]] = {}
        self.endpoint: Dict[Coord, List[Coord]] = defaultdict(list)
        for cell in self.dust:
            deltas = self.faces.get(cell, ())
            self.targets[cell] = [add(cell, delta) for delta in deltas]
            for target in self.targets[cell]:
                self.endpoint[target].append(cell)

    def _links(self, cell: Coord) -> List[Coord]:
        """粉可以直接连通的粉：水平四向 + 不压线的斜上/斜下。"""
        links = []
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            flat = (cell[0] + dx, cell[1], cell[2] + dz)
            if flat in self.dust:
                links.append(flat)
            for dy in (1, -1):
                target = (flat[0], flat[1] + dy, flat[2])
                if target not in self.dust:
                    continue
                mid = self.world.get(flat)
                if mid is not None and is_conductor(mid["id"]):
                    continue        # 压线，爬不上去 / 下不来
                links.append(target)
        return links

    def _components(self):
        comp_id: Dict[Coord, int] = {}
        comps: List[List[Coord]] = []
        for cell in self.dust:
            if cell in comp_id:
                continue
            index = len(comps)
            bucket = []
            queue = deque([cell])
            comp_id[cell] = index
            while queue:
                current = queue.popleft()
                bucket.append(current)
                for neighbor in self.near[current]:
                    if neighbor not in comp_id:
                        comp_id[neighbor] = index
                        queue.append(neighbor)
            comps.append(bucket)
        return comp_id, comps

    def solve(self, sources: Dict[Coord, int], strong: Dict[Coord, int],
              redstone_blocks: set, levers: dict,
              level: Optional[Dict[Coord, int]] = None,
              dust_sources: Optional[Dict[Coord, int]] = None) -> Dict[Coord, int]:
        """按当前电源/强充能求解每条粉的电平。

        ``sources`` 是所有“元件输入格”的强度（含中继器/比较器/侦测器
        输出格）；``dust_sources`` 只包含能直接给**相邻**粉供电的电源
        （红石块、拉杆/按钮、火把输出、传感器/外部输入）。中继器/比较器
        的输出格只能给同格的粉供电，或先强充能导体再由 ``strong`` 供电，
        不能直接点亮旁边的粉。
        """
        if dust_sources is None:
            dust_sources = sources
        if level is None:
            level = {cell: 0 for cell in self.dust}
        else:
            for cell in self.dust:
                level[cell] = 0
        for bucket in self.components:
            seeds: Dict[Coord, int] = {}
            for cell in bucket:
                best = sources.get(cell, 0)
                if best < 15:
                    # 粉紧邻直接电源格即可取电
                    for delta in NEIGHBORS:
                        neighbor = add(cell, delta)
                        power = dust_sources.get(neighbor, 0)
                        if power > best:
                            best = power
                if best < 15:
                    for delta in DUST_POWER_DIRS:
                        neighbor = add(cell, delta)
                        if neighbor in strong:
                            best = max(best, strong[neighbor])
                if best:
                    seeds[cell] = best
            for cell, value in seeds.items():
                level[cell] = value
            queue = deque(seeds)
            while queue:
                cell = queue.popleft()
                current = level[cell]
                if current <= 1:
                    continue
                for neighbor in self.near[cell]:
                    if level.get(neighbor, 0) < current - 1:
                        level[neighbor] = current - 1
                        queue.append(neighbor)
        return level
