"""方块解析与世界模型：setblock 命令 / ``.schem`` 文件 → ``{坐标: 方块}``。"""

import json
import re
from functools import lru_cache
from typing import Dict, List, Optional

from .common import Coord

SETBLOCK_RE = re.compile(r"^setblock\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(.+)$")
FILL_RE = re.compile(
    r"^fill\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+"
    r"(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(.+)$")
DELAY_RE = re.compile(r"delay=(\d+)")
FACING_RE = re.compile(r"facing=([a-z]+)")
NOTE_RE = re.compile(r"note=(\d+)")

# 空气不是方块。``world`` 只保存真正占据格子的方块，这样
# ``setblock … air`` / ``fill … air`` 才会真正删除格子（否则音符盒
# 上方、红石粉支撑、悬空判定都会把空气当成实体方块）。
AIR_IDS = {"air", "cave_air", "void_air"}


@lru_cache(maxsize=131072)
def parse_block(text: str) -> dict:
    """``minecraft:repeater[facing=west,delay=2]{...}`` → ``{id, props, nbt}``。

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


def command_text(nbt: Optional[str]) -> Optional[str]:
    """从命令方块 NBT 里取出 ``Command`` 字符串。"""
    if not nbt:
        return None
    # serialize_tag 输出 ``Command: "…"``（冒号后有空格），而 setblock
    # 里的 NBT 通常写成 ``Command:"…"``；两种都要接受。
    match = re.search(r'Command:\s*("(?:[^"\\]|\\.)*")', nbt)
    if not match:
        return None
    try:
        return json.loads(match.group(1))
    except (ValueError, TypeError):
        return None


# 旧内部名称，保持与历史代码的兼容
_command_text = command_text


def world_from_commands(commands: List[str]) -> Dict[Coord, dict]:
    world: Dict[Coord, dict] = {}
    for raw in commands:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = SETBLOCK_RE.match(line)
        if match:
            coord = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
            block = parse_block(match.group(4))
            if block["id"] in AIR_IDS:
                world.pop(coord, None)
            else:
                world[coord] = block
            continue
        fill = FILL_RE.match(line)
        if fill:
            x1, y1, z1 = (int(fill.group(1)), int(fill.group(2)),
                          int(fill.group(3)))
            x2, y2, z2 = (int(fill.group(4)), int(fill.group(5)),
                          int(fill.group(6)))
            block = parse_block(fill.group(7))
            for x in range(min(x1, x2), max(x1, x2) + 1):
                for y in range(min(y1, y2), max(y1, y2) + 1):
                    for z in range(min(z1, z2), max(z1, z2) + 1):
                        coord = (x, y, z)
                        if block["id"] in AIR_IDS:
                            world.pop(coord, None)
                        else:
                            world[coord] = block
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
                # Palette index zero can be a conductor; only the block ID defines air.
                text = palette.get(palette_id, "minecraft:air")
                block = parse_block(text)
                if block["id"] in AIR_IDS:
                    continue
                world[(x + offset[0], y + offset[1], z + offset[2])] = block

    for entity in root.get("BlockEntities") or []:
        _apply_block_entity(world, entity, offset)
    return world


def _apply_block_entity(world: Dict[Coord, dict], entity, offset) -> None:
    try:
        position = entity["Pos"]
        coord = (int(position[0]) + offset[0],
                 int(position[1]) + offset[1],
                 int(position[2]) + offset[2])
    except (KeyError, IndexError, TypeError, ValueError):
        return
    block = world.get(coord)
    if block is None:
        return
    # 整个方块实体 NBT 都保留：命令方块需要 Command/SuccessCount，
    # 容器需要 Items，讲台需要 Book/Page，唱片机需要 RecordItem。
    # 旧实现只把 Command 拼成字符串，导致 .schem 里的容器内容、成功
    # 次数等全部丢失。
    try:
        from nbtlib import serialize_tag
        text = serialize_tag(entity)
    except Exception:
        return
    block = dict(block)
    block["nbt"] = text
    block["nbt_data"] = entity
    output = entity.get("OutputSignal")
    if output is not None:
        try:
            block["output_signal"] = int(output)
        except (TypeError, ValueError):
            pass
    world[coord] = block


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
                # Palette index zero can be a conductor; only the block ID defines air.
                text = palette.get(palette_id, "minecraft:air")
                block = parse_block(text)
                if block["id"] in AIR_IDS:
                    continue
                world[(x + offset[0], y + offset[1], z + offset[2])] = block

    for entity in blocks_tag.get("BlockEntities") or []:
        _apply_block_entity(world, entity, offset)
    return world


def _litematic_palette(region) -> list:
    palette = []
    for entry in region["BlockStatePalette"]:
        name = str(entry["Name"])
        if name.startswith("minecraft:"):
            name = name[len("minecraft:"):]
        props = {}
        properties = entry.get("Properties")
        if properties is not None:
            props = {str(key): str(value) for key, value in properties.items()}
        palette.append({"id": name, "props": props, "nbt": None})
    return palette


def _litematic_entity_pos(entity) -> Optional[Coord]:
    if "x" in entity and "y" in entity and "z" in entity:
        return (int(entity["x"]), int(entity["y"]), int(entity["z"]))
    position = entity.get("Pos")
    if position is None:
        return None
    try:
        if hasattr(position, "get"):
            return (int(position["x"]), int(position["y"]),
                    int(position["z"]))
        return (int(position[0]), int(position[1]), int(position[2]))
    except (KeyError, IndexError, TypeError, ValueError):
        return None


def load_litematic(path: str) -> Dict[Coord, dict]:
    """读取 Litematica ``.litematic``（版本 6/7）。

    Litematica 的方块调色板与位压缩长数组（每个 long 内不跨条目）与
    ``.schem`` 不同；区域 ``Size`` 可以为负，这里统一归一化到最小角。
    方块实体（比较器 ``OutputSignal``、漏斗/熔炉 ``Items`` 等）会附加到
    对应方块上，供比较器读取。
    """
    import nbtlib

    root = nbtlib.load(path)
    regions = root.get("Regions") or {}
    parsed = []
    for name in regions:
        region = regions[name]
        position = region["Position"]
        size = region["Size"]
        px, py, pz = int(position["x"]), int(position["y"]), int(position["z"])
        sx, sy, sz = int(size["x"]), int(size["y"]), int(size["z"])
        dims = (abs(sx), abs(sy), abs(sz))
        if 0 in dims:
            continue
        min_corner = (
            px if sx >= 0 else px + sx + 1,
            py if sy >= 0 else py + sy + 1,
            pz if sz >= 0 else pz + sz + 1,
        )
        parsed.append((region, min_corner, dims))
    if not parsed:
        return {}

    global_min = tuple(
        min(item[1][axis] for item in parsed) for axis in range(3))

    world: Dict[Coord, dict] = {}
    for region, min_corner, dims in parsed:
        offset = tuple(min_corner[axis] - global_min[axis]
                       for axis in range(3))
        palette = _litematic_palette(region)
        if not palette:
            continue
        bits = max(1, (len(palette) - 1).bit_length())
        per_long = 64 // bits
        mask = (1 << bits) - 1
        data = [int(value) for value in region["BlockStates"]]
        sx, sy, sz = dims
        for y in range(sy):
            layer = y * sx * sz
            for z in range(sz):
                base = layer + z * sx
                for x in range(sx):
                    index = base + x
                    long_index = index // per_long
                    if long_index >= len(data):
                        continue
                    palette_id = ((data[long_index]
                                   >> ((index % per_long) * bits)) & mask)
                    if palette_id >= len(palette):
                        continue
                    block = palette[palette_id]
                    if block["id"] in AIR_IDS:
                        continue
                    world[(x + offset[0], y + offset[1],
                           z + offset[2])] = block

        for entity in region.get("TileEntities") or []:
            local = _litematic_entity_pos(entity)
            if local is None:
                continue
            coord = (local[0] + offset[0], local[1] + offset[1],
                     local[2] + offset[2])
            block = world.get(coord)
            if block is None:
                continue
            block = dict(block)
            try:
                from nbtlib import serialize_tag
                block["nbt"] = serialize_tag(entity)
            except Exception:
                pass
            block["nbt_data"] = entity
            output = entity.get("OutputSignal")
            if output is not None:
                try:
                    block["output_signal"] = int(output)
                except (TypeError, ValueError):
                    pass
            world[coord] = block
    return world

