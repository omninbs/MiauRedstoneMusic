"""静态结构审计：电源、端点、悬空、跨轨串线、断链。

全部只读：输入 ``{坐标: 方块}``，返回可读的问题清单。
世界分类、红石粉端点与连通分量分别由 :mod:`.world` / :mod:`.dust` 提供。
"""

from typing import Dict, List, Optional

from .common import (DUST_POWER_DIRS, FACING_VECTORS, FLOATING_IDS,
                     HORIZONTAL, NEIGHBORS, Coord, add,
                     is_redstone_component)
from .dust import (dust_components, dust_power_faces,
                   position_supports_dust, supports_dust)
from .world import classify_world  # noqa: F401  兼容旧调用方

__all__ = [
    "classify_world",
    "dust_components",
    "dust_power_faces",
    "check_crossing",
    "check_dust_endpoints",
    "check_power_paths",
    "check_structure",
    "repeater_outputs",
]


def _four_neighbors(position: Coord):
    x, y, z = position
    return ((x + 1, y, z), (x - 1, y, z), (x, y, z + 1), (x, y, z - 1))


def check_dust_endpoints(world: Dict[Coord, dict],
                         outputs: Optional[set] = None,
                         faces: Optional[dict] = None,
                         notes: Optional[set] = None) -> dict:
    """找出「红石粉侧面对准音符盒」这类不会生效的接触。

    音符盒如果只靠红石粉供能，粉必须把端点正对它。若音符盒周围
    只有非端点方向的粉，并且没有中继器/红石块直接供电，就是错误结构。
    ``outputs`` / ``faces`` 可由调用方预先算好复用，避免重复遍历。
    """
    if outputs is None:
        outputs = repeater_outputs(world)
    if faces is None:
        faces = dust_power_faces(world)
    issues: List[dict] = []
    candidates = notes if notes is not None else [
        position for position, block in world.items()
        if block["id"] == "note_block"]
    for position in candidates:
        # 音符盒本身就在中继器输出格里：被直接强充能，不需要红石粉端点
        if position in outputs:
            continue
        direct = False
        for delta in NEIGHBORS:
            neighbor = add(position, delta)
            other = world.get(neighbor)
            if other is None:
                continue
            if other["id"] == "redstone_block" or neighbor in outputs:
                direct = True
                break
        if direct:
            continue
        dust_contact = False
        endpoint_contact = False
        for delta in HORIZONTAL:
            neighbor = add(position, delta)
            other = world.get(neighbor)
            if other is None or other["id"] != "redstone_wire":
                continue
            dust_contact = True
            back = (-delta[0], -delta[1], -delta[2])
            if back in faces.get(neighbor, set()):
                endpoint_contact = True
                break
        if dust_contact and not endpoint_contact:
            issues.append({
                "kind": "dust-side-note",
                "pos": position,
                "detail": "音符盒只贴着红石粉的侧面，端点没有朝向它",
            })
    return {"count": len(issues), "items": issues[:20]}


def repeater_outputs(world: Dict[Coord, dict],
                     repeaters: Optional[Dict[Coord, dict]] = None) -> set:
    """所有中继器的「强充能输出格」。"""
    outputs = set()
    items = repeaters.items() if repeaters is not None else (
        (position, block) for position, block in world.items()
        if block["id"] == "repeater")
    for position, block in items:
        facing = block["props"].get("facing", "north")
        vector = FACING_VECTORS.get(facing, (0, 0, 1))
        outputs.add((position[0] - vector[0], position[1] - vector[1],
                     position[2] - vector[2]))
    return outputs


# 历史内部名称，保持兼容
_repeater_outputs = repeater_outputs


def check_power_paths(world: Dict[Coord, dict],
                      outputs: Optional[set] = None,
                      dust: Optional[set] = None,
                      comps: Optional[List[List[Coord]]] = None) -> dict:
    """静态检查每条红石粉是否真的有合法电源。

    合法电源只有两种：

    * 红石粉本身就在中继器的输出格里（中继器直接向粉输出）；
    * 粉的水平相邻或正下方是「被中继器强充能的方块」，或红石块。

    **弱充能方块不能给红石粉供电**，所以如果一条粉连通分量
    完全找不到上述电源，就是必然不亮的错误结构。
    """
    if outputs is None:
        outputs = repeater_outputs(world)
    if dust is None:
        dust = {pos for pos, block in world.items() if block["id"] == "redstone_wire"}
    if comps is None:
        comps = dust_components(dust)
    unpowered: List[List[Coord]] = []
    for component in comps:
        has_power = False
        for cell in component:
            if cell in outputs:
                has_power = True
                break
            for delta in DUST_POWER_DIRS:
                neighbor = add(cell, delta)
                block = world.get(neighbor)
                if block is not None and block["id"] == "redstone_block":
                    has_power = True
                    break
                if neighbor in outputs and block is not None and block["id"] not in (
                        "air", "cave_air", "void_air", "repeater", "redstone_wire"):
                    has_power = True
                    break
            if has_power:
                break
        if not has_power:
            unpowered.append(component)
    return {
        "unpowered": unpowered,
        "dust": len(dust),
        "components": len(unpowered),
    }


def check_crossing(world: Dict[Coord, dict],
                   dust: Optional[set] = None,
                   notes: Optional[set] = None,
                   repeaters: Optional[Dict[Coord, dict]] = None,
                   comps: Optional[List[List[Coord]]] = None) -> dict:
    """检测不同轨道之间是否串线 / 误接触。

    本项目的轨道有两条硬性几何约束：

    1. 每条轨道固定在同一 Y 层，红石粉只在**单一 X 列**沿 Z 方向延伸；
    2. 多音符单元是同一 X、同一 Y、Z 相差 1 的两个/三个音符盒。

    因此可以用几何特征判断串线：

    * 一个红石粉连通分量里出现不同 X 或不同 Y → 两条轨道被接在一起；
    * 红石粉正交相邻音符盒 → 红石粉会直接激活它（生成器不应这样接）；
    * 红石粉接在中继器的非输入端（输入端是 facing 指向的背面）→ 误触发；
    * 两个音符盒正交相邻但不是「同 X、同 Y、Z 相邻」→ 跨轨道串音。

    返回 ``{count, items, kinds}``，``items`` 只保留前 20 条便于打印。
    """
    if dust is None:
        dust = {pos for pos, block in world.items() if block["id"] == "redstone_wire"}
    if notes is None:
        notes = {pos for pos, block in world.items() if block["id"] == "note_block"}
    if repeaters is None:
        repeaters = {pos: block for pos, block in world.items()
                     if block["id"] == "repeater"}

    found: List[dict] = []

    def add_issue(kind: str, position: Coord, detail: str) -> None:
        found.append({"kind": kind, "pos": position, "detail": detail})

    # ── 红石粉连通分量（可复用调用方预先算好的结果）─────────
    if comps is None:
        comps = dust_components(dust)
    for bucket in comps:
        xs = {cell[0] for cell in bucket}
        ys = {cell[1] for cell in bucket}
        if len(xs) > 1 or len(ys) > 1:
            add_issue("dust-component", min(bucket),
                      f"红石粉分量跨了 {len(xs)} 个 X / {len(ys)} 个 Y（疑似连到另一条轨道）")
        attached = set()
        for cell in bucket:
            for neighbor in _four_neighbors(cell):
                if neighbor in repeaters:
                    attached.add(neighbor)
        if len(attached) > 2:
            add_issue("dust-branch", min(bucket),
                      f"红石粉分量连接了 {len(attached)} 个中继器（可能旁路/串线）")
        for cell in bucket:
            for neighbor in _four_neighbors(cell):
                if neighbor in notes:
                    # 横向移动的红石线在上一 tick 的音符盒列内沿 Z 走，
                    # 与上一 tick 的音符盒同 X、同 Y、Z 相邻，这是设计允许的；
                    # 跨轨道的红石粉一定在别的 Y 层（或别的 X 列）。
                    same_layer = cell[0] == neighbor[0] and cell[1] == neighbor[1]
                    if not same_layer:
                        add_issue("dust-note", cell, f"红石粉贴住音符盒 {neighbor}")
                block = repeaters.get(neighbor)
                if block is not None:
                    facing = block["props"].get("facing", "north")
                    vector = FACING_VECTORS.get(facing, (0, 0, 1))
                    back = add(neighbor, vector)
                    front = (neighbor[0] - vector[0], neighbor[1] - vector[1],
                             neighbor[2] - vector[2])
                    # 输入端 / 输出端接红石粉都是正常接线；只有接在侧面才是误接线
                    if cell != back and cell != front:
                        add_issue("dust-repeater", cell,
                                  f"红石粉接在中继器 {neighbor} 的侧面")

    # ── 音符盒之间 ────────────────────────────────────────
    pairs: set = set()
    for position in notes:
        for neighbor in _four_neighbors(position):
            if neighbor not in notes:
                continue
            pair = tuple(sorted((position, neighbor)))
            if pair in pairs:
                continue
            pairs.add(pair)
            dx = abs(position[0] - neighbor[0])
            dy = abs(position[1] - neighbor[1])
            dz = abs(position[2] - neighbor[2])
            if dx == 0 and dy == 0 and dz == 1:
                continue          # 同一 tick 的并排音符盒（强充能传播路径）
            add_issue("note-note", position,
                      f"音符盒 {position} 与 {neighbor} 跨轨道相邻，会互相触发")

    return {
        "count": len(found),
        "items": found[:20],
        "kinds": sorted({item["kind"] for item in found}),
    }


def check_structure(world: Dict[Coord, dict]) -> List[str]:
    """检查进游戏会出问题的方块：支撑、悬空与火把附着。"""
    issues: List[str] = []
    for position, block in world.items():
        block_id = block["id"]
        if block_id == "redstone_wire":
            if not position_supports_dust(world, position):
                issues.append(f"红石线缺少合法支撑 @ {position}")
        elif block_id in ("repeater", "comparator"):
            below = world.get((position[0], position[1] - 1, position[2]))
            if below is None or not supports_dust(below):
                issues.append(f"{block_id} 缺少合法支撑 @ {position}")
        elif block_id in ("redstone_torch", "redstone_wall_torch"):
            facing = block["props"].get("facing")
            if block_id == "redstone_wall_torch" and facing:
                vector = FACING_VECTORS.get(facing, (0, 0, 1))
                attach = (position[0] - vector[0],
                          position[1] - vector[1],
                          position[2] - vector[2])
            else:
                attach = (position[0], position[1] - 1, position[2])
            other = world.get(attach)
            if other is None or other["id"] in ("air", "cave_air", "void_air"):
                issues.append(f"红石火把附着方块不存在 @ {position}")
    return issues
