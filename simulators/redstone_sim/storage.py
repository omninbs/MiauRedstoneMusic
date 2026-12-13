"""比较器可读取的方块与容器（AGNETS §6.3 / §7）。

模拟器没有物品栏，因此这里做两件事：

1. 从方块属性 / 方块实体 NBT 里读取静态读数（蛋糕、炼药锅、堆肥桶、
   讲台、唱片机、蜂巢、重生锚、雕纹书架、命令方块成功次数、容器装载度）；
2. 允许调用方通过 ``storage`` 参数按坐标注入动态读数（矿车、幽匿频率等）。

``load_schem`` 会把方块实体 NBT 同时保存成 SNBT 字符串（``nbt``）与
解析后的标签对象（``nbt_data``）。容器内容、讲台页码、唱片机唱片等
优先走结构化标签；``setblock`` 里的 NBT 字符串作为后备。
"""

import re
from functools import lru_cache
from typing import Dict, Optional

# 注意不要把 SuccessCount 里的 Count 也算进物品数量。
_ITEM_COUNT_RE = re.compile(r"(?<![A-Za-z])[Cc]ount:\s*(\d+)")
_SUCCESS_RE = re.compile(r"(?:SuccessCount|success_count):\s*(\d+)")
_PAGE_RE = re.compile(r"(?<![A-Za-z])Page:\s*(\d+)")
_RECORD_RE = re.compile(r"music_disc_([a-z0-9_]+)")


@lru_cache(maxsize=2048)
def _parse_snbt(text: str):
    """把 ``setblock`` 里的 SNBT 字符串解析成结构化标签（可选 nbtlib）。

    结果按字符串缓存：比较器每 tick 都会读取方块，不能反复解析。
    没安装 nbtlib 时返回 ``None``，调用方退回正则/默认值。
    """
    try:
        import nbtlib
        return nbtlib.parse_nbt(text)
    except Exception:
        return None

# 容器槽位数（用于装载度换算）
CONTAINER_CAPACITY = {
    "chest": 27, "trapped_chest": 27, "barrel": 27,
    "shulker_box": 27,
    "white_shulker_box": 27, "orange_shulker_box": 27,
    "magenta_shulker_box": 27, "light_blue_shulker_box": 27,
    "yellow_shulker_box": 27, "lime_shulker_box": 27,
    "pink_shulker_box": 27, "gray_shulker_box": 27,
    "light_gray_shulker_box": 27, "cyan_shulker_box": 27,
    "purple_shulker_box": 27, "blue_shulker_box": 27,
    "brown_shulker_box": 27, "green_shulker_box": 27,
    "red_shulker_box": 27, "black_shulker_box": 27,
    "dispenser": 9, "dropper": 9, "crafter": 9,
    "hopper": 5,
    "furnace": 3, "blast_furnace": 3, "smoker": 3,
    "brewing_stand": 3,
    "decorated_pot": 1,
}

# 唱片 → 比较器输出（Wiki: Redstone Comparator → Jukebox）
_DISC_SIGNALS = {
    "13": 1,
    "cat": 2,
    "blocks": 3,
    "chirp": 4,
    "far": 5,
    "mall": 6,
    "mellohi": 7,
    "stal": 8, "bounce": 8,
    "strad": 9, "lava_chicken": 9,
    "ward": 10, "tears": 10,
    "11": 11, "creator_music_box": 11,
    "wait": 12, "creator": 12,
    "pigstep": 13, "precipice": 13,
    "otherside": 14, "relic": 14,
    "5": 15,
}

# 重生锚充能数 → 比较器输出（Wiki: 0/3/7/11/15）
_RESPAWN_ANCHOR_SIGNALS = {0: 0, 1: 3, 2: 7, 3: 11, 4: 15}


def _tag(tag, name):
    """从 nbtlib 标签或普通 dict 里取一个字段。"""
    if tag is None:
        return None
    try:
        if hasattr(tag, "get"):
            return tag.get(name)
        return tag[name]
    except (KeyError, TypeError, IndexError):
        return None


def _tag_int(tag, name, default=0) -> int:
    value = _tag(tag, name)
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _find_tag(tag, name, depth: int = 6):
    """在嵌套 NBT 里找第一个名为 ``name`` 的字段（不区分大小写）。"""
    wanted = name.lower()
    if tag is None or depth <= 0:
        return None
    try:
        if hasattr(tag, "keys"):
            for key in tag:
                if str(key).lower() == wanted:
                    return tag[key]
            children = [tag[key] for key in tag]
        elif isinstance(tag, (list, tuple)):
            children = tag
        else:
            return None
    except (TypeError, AttributeError):
        return None
    for child in children:
        found = _find_tag(child, name, depth - 1)
        if found is not None:
            return found
    return None


def _item_id(item) -> Optional[str]:
    value = _tag(item, "id")
    if value is None:
        return None
    return str(value)


def _item_count(item) -> int:
    for name in ("Count", "count"):
        value = _tag(item, name)
        if value is not None:
            try:
                return int(value)
            except (TypeError, ValueError):
                continue
    return 0


def _int_prop(props: dict, key: str, default: int = 0) -> int:
    try:
        return int(props.get(key, default))
    except (TypeError, ValueError):
        return default


# 物品最大堆叠数。比较器装载度必须按“每个槽位的 count / maxStack”
# 求和，不能把木铲之类不可堆叠物品也按 64 计。
_STACK_1_IDS = {
    "bow", "crossbow", "trident", "shield", "elytra", "fishing_rod",
    "flint_and_steel", "shears", "compass", "recovery_compass", "clock",
    "spyglass", "brush", "carrot_on_a_stick", "warped_fungus_on_a_stick",
    "lead", "name_tag", "saddle", "totem_of_undying", "bundle",
    "cake", "mushroom_stew", "rabbit_stew", "beetroot_soup",
    "suspicious_stew", "written_book", "writable_book", "enchanted_book",
    "knowledge_book", "minecart", "chest_minecart", "hopper_minecart",
    "furnace_minecart", "tnt_minecart", "command_block_minecart",
    "oak_boat", "spruce_boat", "birch_boat", "jungle_boat", "acacia_boat",
    "dark_oak_boat", "mangrove_boat", "cherry_boat", "bamboo_raft",
    "filled_map",
}
_STACK_1_SUFFIXES = (
    "_shovel", "_pickaxe", "_axe", "_hoe", "_sword",
    "_helmet", "_chestplate", "_leggings", "_boots",
    "_horse_armor", "_bucket", "_potion", "_boat", "_minecart",
    "_shulker_box", "_bed", "_disc", "_banner_pattern", "_goat_horn",
)
_STACK_16_IDS = {
    "egg", "snowball", "ender_pearl", "armor_stand", "honey_bottle",
}
_STACK_16_SUFFIXES = ("_sign", "_banner")


def _item_max_stack(item_id: Optional[str]) -> int:
    if not item_id:
        return 64
    name = item_id.split(":")[-1]
    if name in _STACK_1_IDS or name.endswith(_STACK_1_SUFFIXES):
        return 1
    if name in _STACK_16_IDS or name.endswith(_STACK_16_SUFFIXES):
        return 16
    return 64


def _container_signal(block_id: str, nbt: Optional[str],
                      tag=None) -> Optional[int]:
    capacity = CONTAINER_CAPACITY.get(block_id)
    if capacity is None:
        for suffix in ("_shulker_box", "_chest", "_barrel"):
            if block_id.endswith(suffix):
                capacity = 27
                break
    if capacity is None:
        return None

    # 优先使用结构化 Items：按每格 count / maxStack 计算装载度。
    items = _find_tag(tag, "Items") if tag is not None else None
    if items is not None:
        fullness = 0.0
        try:
            for item in items:
                count = _item_count(item)
                if count <= 0:
                    continue
                stack = _item_max_stack(_item_id(item))
                fullness += min(count, stack) / stack
        except TypeError:
            fullness = 0.0
        if fullness <= 0:
            return 0
        ratio = min(1.0, fullness / capacity)
        return max(1, min(15, 1 + int(ratio * 14)))

    if not nbt:
        return 0
    total = sum(int(value) for value in _ITEM_COUNT_RE.findall(nbt))
    if total <= 0:
        return 0
    # 没有物品 id 的 SNBT 后备路径只能按 64 堆叠近似。
    ratio = min(1.0, total / (capacity * 64.0))
    return max(1, min(15, 1 + int(ratio * 14)))


def _lectern_signal(props: dict, nbt: Optional[str], tag) -> int:
    has_book = props.get("has_book") == "true"
    book = _find_tag(tag, "Book") if tag is not None else None
    if book is not None:
        has_book = True
    if not has_book:
        return 0

    page_tag = _find_tag(tag, "Page")
    if page_tag is not None:
        try:
            page = int(page_tag)
        except (TypeError, ValueError):
            page = 0
    else:
        match = _PAGE_RE.search(nbt or "")
        page = int(match.group(1)) if match else 0
    page = max(0, page)

    pages_tag = _find_tag(book, "pages") if book is not None else None
    try:
        pages = len(pages_tag) if pages_tag is not None else None
    except TypeError:
        pages = None

    if pages is None:
        # 没有书页数据时按 15 页的常见情况处理：page 0 → 1。
        return max(1, min(15, page + 1))
    if pages <= 1:
        return 15
    # Wiki: floor(1 + (current_page − 1) / (pages − 1) × 14)，
    # 其中 current_page 从 1 开始，方块实体的 Page 从 0 开始。
    return max(1, min(15, 1 + (page * 14) // (pages - 1)))


def _jukebox_signal(nbt: Optional[str], tag) -> int:
    record = _find_tag(tag, "RecordItem") if tag is not None else None
    disc_id = _item_id(record) if record is not None else None
    if disc_id is None and nbt:
        match = _RECORD_RE.search(nbt)
        disc_id = match.group(1) if match else None
    if disc_id is None:
        return 0
    name = disc_id.split(":")[-1]
    if name.startswith("music_disc_"):
        name = name[len("music_disc_"):]
    return _DISC_SIGNALS.get(name, 0)


def _chiseled_bookshelf_signal(props: dict) -> int:
    slot = _int_prop(props, "last_interacted_slot", -1)
    if slot < 0:
        return 0
    return max(1, min(15, slot + 1))


def _crafter_signal(tag) -> int:
    if tag is None:
        return 0
    items = _find_tag(tag, "Items")
    occupied = len(items) if items is not None else 0
    disabled = _find_tag(tag, "disabled_slots")
    disabled_count = len(disabled) if disabled is not None else 0
    count = occupied + disabled_count
    return max(0, min(15, count))


def _command_signal(nbt: Optional[str], tag) -> int:
    if tag is not None:
        value = _tag(tag, "SuccessCount")
        if value is None:
            value = _tag(tag, "success_count")
        if value is not None:
            try:
                return max(0, min(15, int(value)))
            except (TypeError, ValueError):
                return 0
    if nbt:
        match = _SUCCESS_RE.search(nbt)
        if match:
            return max(0, min(15, int(match.group(1))))
    return 0


def storage_signal(block: Optional[dict], coord,
                   external: Optional[Dict] = None) -> Optional[int]:
    """返回比较器从该方块读到的强度；不可读返回 ``None``。

    ``external`` 可以按坐标覆盖读数（用于矿车、幽匿频率等模拟器无法
    从方块状态直接得到的数据）。
    """
    if external is not None and coord in external:
        value = external[coord]
        if isinstance(value, dict):
            value = value.get("power", value.get("signal", 0))
        try:
            return max(0, min(15, int(value)))
        except (TypeError, ValueError):
            return 0
    if block is None:
        return None
    block_id = block["id"]
    props = block.get("props") or {}
    nbt = block.get("nbt")
    tag = block.get("nbt_data")
    if tag is None and isinstance(nbt, str) and nbt:
        tag = _parse_snbt(nbt)

    # 这些方块不是普通容器，不能先走容量表（否则空 NBT 会直接读到 0）。
    if block_id == "lectern":
        return _lectern_signal(props, nbt, tag)
    if block_id == "jukebox":
        return _jukebox_signal(nbt, tag)
    if block_id == "chiseled_bookshelf":
        return _chiseled_bookshelf_signal(props)
    if block_id == "crafter":
        return _crafter_signal(tag)
    if block_id in ("command_block", "chain_command_block",
                    "repeating_command_block"):
        return _command_signal(nbt, tag)

    signal = _container_signal(block_id, nbt, tag)
    if signal is not None:
        return signal

    if block_id == "cake":
        bites = _int_prop(props, "bites")
        return max(0, 14 - 2 * bites)
    if block_id == "lava_cauldron":
        return 3
    if block_id in ("water_cauldron", "powder_snow_cauldron",
                    "cauldron"):
        return max(0, min(3, _int_prop(props, "level")))
    if block_id == "composter":
        return max(0, min(8, _int_prop(props, "level")))
    if block_id in ("beehive", "bee_nest"):
        return max(0, min(5, _int_prop(props, "honey_level")))
    if block_id == "respawn_anchor":
        charges = max(0, min(4, _int_prop(props, "charges")))
        return _RESPAWN_ANCHOR_SIGNALS[charges]
    if block_id in ("target", "sculk_sensor", "calibrated_sculk_sensor",
                    "detector_rail", "daylight_detector"):
        # 动态读数只能由调用方通过 external 注入
        return None
    return None
