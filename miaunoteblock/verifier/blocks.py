"""方块解析与世界模型：setblock 命令 / .schem 文件 → {坐标: 方块}。"""

import json
import re
from functools import lru_cache
from typing import Dict, List, Optional

from .common import Coord

SETBLOCK_RE = re.compile(r"^setblock\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(.+)$")
DELAY_RE = re.compile(r"delay=(\d+)")
FACING_RE = re.compile(r"facing=([a-z]+)")
NOTE_RE = re.compile(r"note=(\d+)")

@lru_cache(maxsize=131072)
def parse_block(text: str) -> dict:
    """``minecraft:repeater[facing=west,delay=2]{...}`` → {id, props, nbt}。

    百万方块里同一种方块串会反复出现（支撑方块、同音高音符盒等），
    解析结果按方块串缓存并共享，把整表解析从数秒降到零点几秒。
    返回值是只读共享对象，调用方不得就地修改。
    """
    text = text.strip()
    nbt = None
    brace = text.find("{")
    if brace != -1:
        nbt = text[brace:]
        text = text[:brace]
    props: Dict[str, str] = {}
    bracket = text.find("[")
    if bracket != -1:
        end = text.rfind("]")
        body = text[bracket + 1:end] if end > bracket else ""
        for part in body.split(","):
            if "=" in part:
                key, value = part.split("=", 1)
                props[key.strip()] = value.strip()
        text = text[:bracket]
    block_id = text.strip()
    if block_id.startswith("minecraft:"):
        block_id = block_id[len("minecraft:"):]
    return {"id": block_id, "props": props, "nbt": nbt}



def _command_text(nbt: Optional[str]) -> Optional[str]:
    if not nbt:
        return None
    match = re.search(r'Command:("(?:[^"\\]|\\.)*")', nbt)
    if not match:
        return None
    try:
        return json.loads(match.group(1))
    except (ValueError, TypeError):
        return None



def world_from_commands(commands: List[str]) -> Dict[Coord, dict]:
    world: Dict[Coord, dict] = {}
    for raw in commands:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = SETBLOCK_RE.match(line)
        if not match:
            continue
        coord = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
        world[coord] = parse_block(match.group(4))
    return world


def _varints(data: bytes):
    index = 0
    total = len(data)
    while index < total:
        value = 0
        shift = 0
        while True:
            if index >= total:
                return
            byte = data[index]
            index += 1
            value |= (byte & 0x7F) << shift
            if not byte & 0x80:
                break
            shift += 7
        yield value



def load_schem(path: str) -> Dict[Coord, dict]:
    """读取 ``.schem``：兼容 WorldEdit v3 与 Sponge v2。"""
    import nbtlib

    root = nbtlib.load(path)
    if "Schematic" in root and "Blocks" in root["Schematic"]:
        return _load_worldedit(root["Schematic"])

    width = int(root["Width"])
    height = int(root["Height"])
    length = int(root["Length"])
    palette = {int(value): str(key) for key, value in root["Palette"].items()}
    block_data = bytes(root["BlockData"])
    metadata = root.get("Metadata") or {}
    offset = (int(metadata.get("WEOffsetX", 0)),
              int(metadata.get("WEOffsetY", 0)),
              int(metadata.get("WEOffsetZ", 0)))

    world: Dict[Coord, dict] = {}
    ids = _varints(block_data)
    for y in range(height):
        for z in range(length):
            for x in range(width):
                try:
                    palette_id = next(ids)
                except StopIteration:
                    break
                if palette_id <= 0:
                    continue
                text = palette.get(palette_id, "minecraft:air")
                block = parse_block(text)
                if block["id"] in ("air", "cave_air", "void_air"):
                    continue
                world[(x + offset[0], y + offset[1], z + offset[2])] = block

    for entity in root.get("BlockEntities") or []:
        try:
            position = entity["Pos"]
            coord = (int(position[0]) + offset[0],
                     int(position[1]) + offset[1],
                     int(position[2]) + offset[2])
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        block = world.get(coord)
        if block is None:
            continue
        command = entity.get("Command")
        if command is not None:
            block = dict(block)
            block["nbt"] = "{Command:" + json.dumps(str(command)) + "}"
            world[coord] = block
    return world



def _load_worldedit(schematic) -> Dict[Coord, dict]:
    """WorldEdit ``.schem``（根键 Schematic，方块在 Blocks 复合里）。"""
    width = int(schematic["Width"])
    height = int(schematic["Height"])
    length = int(schematic["Length"])
    blocks_tag = schematic["Blocks"]
    palette = {int(value): str(key) for key, value in blocks_tag["Palette"].items()}
    data = bytes(blocks_tag["Data"])
    offset_tag = schematic.get("Offset") or (0, 0, 0)
    offset = (int(offset_tag[0]), int(offset_tag[1]), int(offset_tag[2]))

    world: Dict[Coord, dict] = {}
    ids = _varints(data)
    for y in range(height):
        for z in range(length):
            for x in range(width):
                try:
                    palette_id = next(ids)
                except StopIteration:
                    break
                text = palette.get(palette_id, "minecraft:air")
                block = parse_block(text)
                if block["id"] in ("air", "cave_air", "void_air"):
                    continue
                world[(x + offset[0], y + offset[1], z + offset[2])] = block

    for entity in blocks_tag.get("BlockEntities") or []:
        try:
            position = entity["Pos"]
            coord = (int(position[0]) + offset[0],
                     int(position[1]) + offset[1],
                     int(position[2]) + offset[2])
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        block = world.get(coord)
        if block is None:
            continue
        command = entity.get("Command")
        if command is not None:
            block = dict(block)
            block["nbt"] = "{Command:" + json.dumps(str(command)) + "}"
            world[coord] = block
    return world


# ── 模拟器 ──────────────────────────────────────────────────

