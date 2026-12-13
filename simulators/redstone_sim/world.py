"""世界分类：一次遍历把方块按类型分桶，供审计与模拟器共用。

旧实现里各个检查各自把百万方块扫一遍；这里合并成一次，并把音符盒的
音高/音色、中继器的朝向与延迟、命令方块文本一并提取。
"""

from typing import Dict

from .blocks import AIR_IDS, command_text
from .common import (NOTE_INSTRUMENT_IDS, REVERSE_INSTRUMENT, Coord,
                     is_conductor, is_mechanical)


def _occupied(world: Dict[Coord, dict], position: Coord) -> bool:
    """该格是否有真正占据空间的方块（空气/洞穴空气不算）。"""
    block = world.get(position)
    return block is not None and block["id"] not in AIR_IDS


def note_instrument(world: Dict[Coord, dict], position: Coord,
                    block: dict) -> int:
    """音符盒的 NBS 乐器 id：由正下方方块决定。"""
    below = world.get((position[0], position[1] - 1, position[2]))
    instrument = None
    if below is not None:
        instrument = REVERSE_INSTRUMENT.get("minecraft:" + below["id"])
        if instrument is None and below["id"].endswith("_wool"):
            # 所有羊毛颜色都使用吉他音色（NBS 5），不只有白羊毛。
            instrument = 5
    if instrument is None:
        # 未知材质/悬空时退回方块自带的 instrument 状态
        # （Litematica 会保存该状态）。
        instrument = NOTE_INSTRUMENT_IDS.get(
            block["props"].get("instrument", ""), 0)
    return instrument


def muted_notes(world: Dict[Coord, dict], notes) -> list:
    """正上方被任何方块占据的音符盒（会闷音）。"""
    return [position for position in notes
            if _occupied(world, (position[0], position[1] + 1, position[2]))]


def classify_world(world: Dict[Coord, dict]) -> dict:
    """把 ``{坐标: 方块}`` 分成模拟器需要的若干集合。

    返回的 ``notes`` 是 ``{坐标: {pitch, instrument}}``；
    ``repeaters`` / ``comparators`` / ``torches`` / ``bulbs`` / ``levers`` /
    ``observers`` 保留原始方块字典，由 :mod:`.components` 再建索引。
    """
    dust: set = set()
    notes: Dict[Coord, dict] = {}
    repeaters: Dict[Coord, dict] = {}
    comparators: Dict[Coord, dict] = {}
    torches: Dict[Coord, dict] = {}
    bulbs: Dict[Coord, dict] = {}
    levers: Dict[Coord, dict] = {}
    observers: Dict[Coord, dict] = {}
    redstone_blocks: set = set()
    solids: set = set()
    conductors: set = set()
    commands: Dict[Coord, str] = {}
    mechanicals: Dict[Coord, dict] = {}
    for position, block in world.items():
        block_id = block["id"]
        if block_id == "redstone_wire":
            dust.add(position)
        elif block_id == "note_block":
            notes[position] = {
                "pitch": int(block["props"].get("note", 0) or 0),
                "instrument": note_instrument(world, position, block),
            }
            solids.add(position)
        elif block_id == "repeater":
            repeaters[position] = block
        elif block_id == "comparator":
            comparators[position] = block
        elif block_id in ("redstone_torch", "redstone_wall_torch"):
            torches[position] = block
        elif block_id.endswith("copper_bulb"):
            bulbs[position] = block
        elif block_id == "lever" or block_id.endswith("_button"):
            levers[position] = block
        elif block_id == "observer":
            observers[position] = block
        elif block_id == "redstone_block":
            redstone_blocks.add(position)
        elif block_id in ("command_block", "chain_command_block",
                          "repeating_command_block"):
            solids.add(position)
            text = command_text(block.get("nbt"))
            if text:
                commands[position] = text
        elif block_id not in ("air", "water", "lava"):
            solids.add(position)
            # 红石灯/活塞/发射器/门/铁轨/TNT 等机械元件统一索引；
            # 音符盒、命令方块、铜灯已有专门索引，不重复登记。
            if is_mechanical(block_id):
                mechanicals[position] = block
        if is_conductor(block_id):
            conductors.add(position)
    floating = [position for position in dust
                if not _occupied(world, (position[0], position[1] - 1,
                                         position[2]))]
    floating.extend(position for position in repeaters
                    if not _occupied(world, (position[0], position[1] - 1,
                                             position[2])))
    muted = muted_notes(world, notes)
    return {
        "dust": dust,
        "notes": notes,
        "repeaters": repeaters,
        "comparators": comparators,
        "torches": torches,
        "bulbs": bulbs,
        "levers": levers,
        "observers": observers,
        "redstone_blocks": redstone_blocks,
        "solids": solids,
        "conductors": conductors,
        "commands": commands,
        "mechanicals": mechanicals,
        "floating": floating,
        "muted": muted,
    }
