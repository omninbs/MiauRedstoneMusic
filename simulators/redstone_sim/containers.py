"""容器物品栏模拟：漏斗传输与比较器装载度读数。

模拟器原本把容器内容当成静态 NBT，只供比较器读一次；但漏斗会以 8 gt
的节奏改变装载度，红石音乐样本正是靠“漏斗/熔炉物品位移 → 比较器读数
变化”来循环换音。这里维护可变的槽位数组：

* :func:`load_containers` 从方块实体 NBT 读出初始 ``Items``；
* 漏斗按 Wiki 规则先 push 后 pull，每次成功转移后冷却 8 gt
  （Wiki: Hopper → Cooldown）；
* 比较器读数 = ``1 + floor(装载度 / 容量 × 14)``，空容器为 0，
  装载度按「每格 count / maxStack」求和（Wiki: Redstone Comparator →
  Fullness of containers）。

槽位用 ``(item_id, count)`` 或 ``None`` 表示，转移时最左槽位优先
（Wiki: Hopper → Pulling/Pushing 的槽位顺序）。
"""

from typing import Dict, List, Optional, Tuple

from .common import Coord
from .storage import (CONTAINER_CAPACITY, _find_tag, _item_count, _item_id,
                      _item_max_stack)

Slot = Optional[Tuple[str, int]]

# 熔炉类：从上往下推只进输入/燃料槽，从下往上拉只取出输出槽。
_FURNACE_IDS = {"furnace", "blast_furnace", "smoker"}
_FURNACE_INPUT_SLOTS = (0, 1)
_FURNACE_OUTPUT_SLOTS = (2,)


def container_capacity(block_id: str) -> Optional[int]:
    """容器容量（槽位数）；不是容器返回 ``None``。"""
    capacity = CONTAINER_CAPACITY.get(block_id)
    if capacity is not None:
        return capacity
    for suffix in ("_shulker_box", "_chest", "_barrel"):
        if block_id.endswith(suffix):
            return 27
    return None


def _initial_slots(block: dict, capacity: int) -> List[Slot]:
    """从方块实体 NBT 读取初始槽位。"""
    slots: List[Slot] = [None] * capacity
    tag = block.get("nbt_data")
    if tag is None:
        nbt = block.get("nbt")
        if isinstance(nbt, str) and nbt:
            from .storage import _parse_snbt
            tag = _parse_snbt(nbt)
    items = _find_tag(tag, "Items") if tag is not None else None
    if items is None:
        return slots
    try:
        for item in items:
            slot = _find_tag(item, "Slot")
            try:
                index = int(slot)
            except (TypeError, ValueError):
                continue
            if not 0 <= index < capacity:
                continue
            item_id = _item_id(item)
            count = _item_count(item)
            if item_id is None or count <= 0:
                continue
            slots[index] = (item_id, count)
    except TypeError:
        return slots
    return slots


class Container:
    """一个可变容器：容量、槽位与装载度读数。"""

    __slots__ = ("id", "capacity", "slots")

    def __init__(self, block_id: str, capacity: int,
                 slots: Optional[List[Slot]] = None):
        self.id = block_id
        self.capacity = capacity
        self.slots: List[Slot] = (list(slots) if slots is not None
                                  else [None] * capacity)
        if len(self.slots) < capacity:
            self.slots.extend([None] * (capacity - len(self.slots)))

    # ── 读数 ───────────────────────────────────────────────
    def fullness(self) -> float:
        total = 0.0
        for slot in self.slots:
            if slot is None:
                continue
            item_id, count = slot
            stack = _item_max_stack(item_id)
            total += min(count, stack) / stack
        return total

    def signal(self) -> int:
        """比较器读数（Wiki: 1 + floor(装载度/容量×14)，空为 0）。"""
        fullness = self.fullness()
        if fullness <= 0:
            return 0
        ratio = min(1.0, fullness / self.capacity)
        return max(1, min(15, 1 + int(ratio * 14)))

    # ── 转移 ───────────────────────────────────────────────
    def _writable_slots(self, towards: "Container",
                        from_top: bool) -> List[int]:
        if towards.id in _FURNACE_IDS:
            return (list(_FURNACE_INPUT_SLOTS) if from_top
                    else list(_FURNACE_OUTPUT_SLOTS))
        return list(range(towards.capacity))

    def _source_slots(self, towards: "Container", from_top: bool) -> List[int]:
        if self.id in _FURNACE_IDS:
            return (list(_FURNACE_OUTPUT_SLOTS) if not from_top
                    else list(range(self.capacity)))
        return list(range(self.capacity))

    def push_into(self, target: "Container", from_top: bool = True) -> int:
        """把本容器最左非空槽里的 **1 个**物品推进目标容器。

        漏斗每次操作只移动 1 个物品（Wiki: Hopper → 2.5 items/s，
        即每 8 gt 一个）。``from_top`` 表示物品从目标容器上方进入，
        决定熔炉的可用槽位。
        """
        source = None
        for index in self._source_slots(target, from_top):
            slot = self.slots[index]
            if slot is not None:
                source = index
                break
        if source is None:
            return 0
        item_id, count = self.slots[source]
        stack = _item_max_stack(item_id)
        candidates = self._writable_slots(target, from_top)
        # 先堆叠到同物品未满的槽，再找空槽（Wiki: 最左可用槽）。
        for index in candidates:
            slot = target.slots[index]
            if slot is not None and slot[0] == item_id and slot[1] < stack:
                target.slots[index] = (item_id, slot[1] + 1)
                self._consume(source, 1)
                return 1
        for index in candidates:
            if target.slots[index] is None:
                target.slots[index] = (item_id, 1)
                self._consume(source, 1)
                return 1
        return 0

    def pull_from(self, source: "Container", from_top: bool = True) -> int:
        """从 ``source`` 拉取 **1 个**物品到本容器最左可容纳的槽位。"""
        for index in source._source_slots(self, from_top):
            slot = source.slots[index]
            if slot is None:
                continue
            item_id, count = slot
            stack = _item_max_stack(item_id)
            target = self._first_target(item_id, stack)
            if target is None:
                # 本容器放不下这种物品：按 Wiki 尝试源容器下一个槽位。
                continue
            source._consume(index, 1)
            if self.slots[target] is None:
                self.slots[target] = (item_id, 1)
            else:
                self.slots[target] = (item_id, self.slots[target][1] + 1)
            return 1
        return 0

    def _first_target(self, item_id: str, stack: int) -> Optional[int]:
        for index, slot in enumerate(self.slots):
            if slot is None or (slot[0] == item_id and slot[1] < stack):
                return index
        return None

    def _consume(self, index: int, moved: int) -> None:
        item_id, count = self.slots[index]
        left = count - moved
        self.slots[index] = (item_id, left) if left > 0 else None


def load_containers(world: Dict[Coord, dict]) -> Dict[Coord, Container]:
    """从世界方块里找出所有容器并读出初始物品。"""
    containers: Dict[Coord, Container] = {}
    for position, block in world.items():
        capacity = container_capacity(block["id"])
        if capacity is None:
            continue
        containers[position] = Container(
            block["id"], capacity, _initial_slots(block, capacity))
    return containers
