"""布局工具：绕 Y 轴旋转与平移，保持方块朝向语义。

旋转 90° 的坐标变换是 ``(x, z) -> (-z, x)``（逆时针），FACING 同步旋转：
``north -> west -> south -> east -> north``；红石粉的
``east/north/south/west`` 连接属性也一起旋转。
"""

from __future__ import annotations

from typing import Dict, Tuple

Coord = Tuple[int, int, int]

# 逆时针 90°：方向名 -> 新方向名
_FACING_CCW = {"north": "east", "east": "south",
               "south": "west", "west": "north"}
# 红石粉连接方向属性名 -> 旋转后的属性名
_WIRE_KEYS = ("east", "north", "south", "west")


def _rotate_facing(value: str, turns: int) -> str:
    for _ in range(turns % 4):
        value = _FACING_CCW.get(value, value)
    return value


def rotate_world(world: Dict[Coord, str], turns: int = 1) -> Dict[Coord, str]:
    """把整个世界绕原点逆时针旋转 ``turns`` 个 90°。"""
    turns %= 4
    if turns == 0:
        return dict(world)
    result: Dict[Coord, str] = {}
    for (x, y, z), text in world.items():
        nx, nz = x, z
        for _ in range(turns):
            nx, nz = -nz, nx
        result[(nx, y, nz)] = _rotate_block(text, turns)
    return result


def _rotate_block(text: str, turns: int) -> str:
    if "[" not in text:
        return text
    head, body = text.split("[", 1)
    body = body.rstrip("]")
    parts = []
    for item in body.split(","):
        if "=" not in item:
            parts.append(item)
            continue
        key, value = item.split("=", 1)
        key = key.strip()
        value = value.strip()
        if key == "facing":
            value = _rotate_facing(value, turns)
        elif key in _WIRE_KEYS:
            # 粉的连接方向：属性名本身旋转
            new_key = _rotate_facing(key, turns)
            parts.append(f"{new_key}={value}")
            continue
        parts.append(f"{key}={value}")
    return head + "[" + ",".join(parts) + "]"


def translate(world: Dict[Coord, str], dx: int, dy: int, dz: int
              ) -> Dict[Coord, str]:
    return {(x + dx, y + dy, z + dz): text
            for (x, y, z), text in world.items()}


def rotate_point(pos: Coord, turns: int = 1) -> Coord:
    x, y, z = pos
    for _ in range(turns % 4):
        x, z = -z, x
    return (x, y, z)
