"""端到端验证流程：从命令 / 音轨 / NBS 出发，产出可读的问题清单。

这里是验证器的对外入口。生成器只负责生成，验证器只负责检查，两者通过
「setblock 命令 + 计划元数据」这一层数据解耦；验证器不会修改生成结果。

返回结构（与网页预览的「自动测试」面板一致）::

    {
        "ok": bool,              # 没有 error 级问题
        "simulated": bool,       # 是否真的跑了逐 tick 红石模拟
        "ticks": int,            # 参与验证的歌曲 tick 数
        "issues": [{"level": "error|warn|info", "title", "detail", "advice",
                    "focus": [x, y, z]}],  # focus 可空，供预览点击定位
        "stats": {...},          # 比对统计（缺音 / 多音 / 串线 / 音量误差）
        "audits": {...},         # 静态审计计数
    }
"""

import gc
import math
from typing import Dict, List, Optional, Tuple

from .audit import (check_crossing, check_dust_endpoints, check_power_paths,
                    classify_world, dust_components, dust_power_faces,
                    _repeater_outputs)
from .blocks import world_from_commands
from .common import NEIGHBORS
from .compare import compare
from .simulator import Simulator

# 历史遗留的模拟预算常量：网页端「自动测试」已改为不限预算（必须完整回放），
# 仅保留给旧脚本引用；新代码请直接传 ``tick_budget=None``。
SELFTEST_TICK_BUDGET = 400_000_000
# 左右叠加后的音量误差验收线
HEARD_ERROR_LIMIT = 0.12
# 与生成器一致的硬上限：红石线单段最多 15 格，桥水平段最多 14 格位移
MAX_REACH = 24.0
# 可达性容差（与生成器 curve.REACH_TOLERANCE 一致）
REACH_TOLERANCE = 1.0


def _floating_parts(world: Dict[Tuple[int, int, int], dict]) -> List[Tuple[int, int, int]]:
    """红石粉 / 中继器下方没有实体方块 → 粘贴后会掉落。"""
    floating = []
    for position, block in world.items():
        if block["id"] not in ("redstone_wire", "repeater"):
            continue
        below = (position[0], position[1] - 1, position[2])
        if below not in world:
            floating.append(position)
    return floating


def _muted_notes(world: Dict[Tuple[int, int, int], dict]) -> List[Tuple[int, int, int]]:
    """音符盒正上方有方块 → 游戏里闷音（红石照常激活但不发声）。"""
    return [position for position, block in world.items()
            if block["id"] == "note_block"
            and (position[0], position[1] + 1, position[2]) in world]


def audit_world(world: Dict[Tuple[int, int, int], dict],
                parts: Optional[dict] = None) -> dict:
    """对最终世界做一遍与生成器无关的静态审计。

    整个流程只遍历世界一次（``classify_world``），后面的电源 / 端点 /
    串线 / 悬空 / 遮挡检查都复用同一份分类结果。
    """
    if parts is None:
        parts = classify_world(world)
    outputs = _repeater_outputs(world, repeaters=parts["repeaters"])
    faces = dust_power_faces(world)
    comps = dust_components(parts["dust"])
    power = check_power_paths(world, outputs=outputs, dust=parts["dust"],
                              comps=comps)
    endpoints = check_dust_endpoints(world, outputs=outputs, faces=faces,
                                     notes=parts["notes"])
    crossing = check_crossing(world, dust=parts["dust"],
                              notes=parts["notes"],
                              repeaters=parts["repeaters"], comps=comps)
    floating = parts["floating"]
    muted = parts["muted"]
    return {
        "muted": muted,
        "floating": floating,
        "unpowered": power.get("components", 0),
        "unpowered_items": [min(component)
                            for component in power.get("unpowered", [])[:8]],
        "dust_side": endpoints.get("count", 0),
        "dust_side_items": endpoints.get("items", [])[:8],
        "crossing": crossing.get("count", 0),
        "crossing_kinds": crossing.get("kinds", []),
        "crossing_items": crossing.get("items", [])[:8],
        "notes": len(parts["notes"]),
        "repeaters": len(parts["repeaters"]),
        "dust": len(parts["dust"]),
        # 供模拟器复用，避免再遍历一遍世界
        "faces": faces,
    }


def _player_tuple(player) -> Optional[Tuple[float, float, float]]:
    """把生成器 / 调用方给的玩家位置统一成「听者脚下坐标」。

    生成器给的是 ``{"x0": 列起点, "y": 脚底, "z": 走廊中心}``，玩家实际站在
    那一格的中心，所以 x 要再加 0.5；其它形式直接按 x / y / z 读。
    """
    if player is None:
        return None
    if isinstance(player, dict):
        if "x0" in player:
            return (float(player["x0"]) + 0.5, float(player.get("y", 0.0)),
                    float(player.get("z", 0.0)))
        return (float(player.get("x", 0.0)), float(player.get("y", 0.0)),
                float(player.get("z", 0.0)))
    return tuple(float(value) for value in player)


# 每条问题最多保留多少个可跳转位置（网页上点「定位」逐个轮换）
MAX_FOCUSES = 20


def _issue(level: str, title: str, detail: str, advice: str = "",
           focus=None, focuses=None) -> dict:
    """构造一条问题；``focuses`` 是坐标列表，网页端可逐个跳转。

    输出里 ``focus`` 保留第一个位置（兼容旧调用），``focuses`` 是完整列表。
    """
    item = {"level": level, "title": title, "detail": detail, "advice": advice}
    positions = list(focuses or [])
    if not positions and focus is not None:
        positions = [focus]
    cleaned: List[List[int]] = []
    for position in positions:
        if position is None or len(position) < 3:
            continue
        value = [int(position[0]), int(position[1]), int(position[2])]
        if value not in cleaned:
            cleaned.append(value)
    if cleaned:
        item["focus"] = cleaned[0]
        item["focuses"] = cleaned[:MAX_FOCUSES]
    return item


def _tick_positions(plan: dict) -> Dict[int, tuple]:
    """``tick → 该 tick 第一个音符盒坐标``，用于把模拟问题定位到具体位置。"""
    positions: Dict[int, tuple] = {}
    for entry in plan.get("notes") or []:
        tick = entry.get("tick")
        position = entry.get("pos")
        if tick is None or not position:
            continue
        positions.setdefault(int(tick), tuple(position))
    return positions


def _tick_focuses(ticks, positions: Dict[int, tuple]) -> List[tuple]:
    """把若干 tick 映射为对应的音符盒坐标（可跳转的位置列表）。"""
    result: List[tuple] = []
    for tick in ticks or []:
        position = positions.get(int(tick))
        if position and position not in result:
            result.append(position)
    return result


def _note_focuses(plan: dict, predicate,
                  limit: int = MAX_FOCUSES) -> List[tuple]:
    """返回计划音符中所有满足条件的位置（最多 ``limit`` 个）。"""
    result: List[tuple] = []
    for entry in plan.get("notes") or []:
        position = entry.get("pos")
        if position and predicate(entry):
            result.append(tuple(position))
            if len(result) >= limit:
                break
    return result


# 这些问题的 focus 故意指向「应该有方块但实际没有」的位置，
# 不能吸附到别的方块上（否则会掩盖缺块事实）。
_UNFILLED_TITLES = {"轨道整段缺失", "音符盒缺失", "横向红石线缺失", "链路断点"}


def _snap_focus(world: Dict[Tuple[int, int, int], dict], position,
                radius: int = 8):
    """把 focus 坐标吸附到最近的实体方块，避免在预览里高亮空气。

    计划坐标可能因静音裁剪 / 主动省略在最终结构中不存在；跳转目标若
    指向空位置，用户看到的就是「高亮了一块空气」。这里从原坐标按
    切比雪夫半径逐层外扩，优先找音符盒，其次红石粉，再次任意方块。
    找不到就返回 ``None``（调用方会去掉 focus，不再显示定位按钮）。
    """
    if not position:
        return None
    position = (int(position[0]), int(position[1]), int(position[2]))
    if position in world:
        return position
    for step in range(1, radius + 1):
        fallback = None
        for dx in range(-step, step + 1):
            for dy in range(-step, step + 1):
                for dz in range(-step, step + 1):
                    if max(abs(dx), abs(dy), abs(dz)) != step:
                        continue  # 只看当前这一层的壳
                    candidate = (position[0] + dx, position[1] + dy,
                                 position[2] + dz)
                    block = world.get(candidate)
                    if block is None:
                        continue
                    if block["id"] == "note_block":
                        return candidate
                    if block["id"] == "redstone_wire":
                        return candidate
                    if fallback is None:
                        fallback = candidate
        if fallback is not None:
            return fallback
    return None


def _snap_issue_focuses(world: Dict[Tuple[int, int, int], dict],
                        issues: List[dict]) -> None:
    """就地修正问题清单里的 focus 列表；缺块类问题保持原坐标。"""
    for item in issues:
        focuses = item.get("focuses")
        if not focuses or item.get("title") in _UNFILLED_TITLES:
            continue
        snapped: List[List[int]] = []
        for position in focuses:
            result = _snap_focus(world, position)
            if result is not None:
                value = [result[0], result[1], result[2]]
                if value not in snapped:
                    snapped.append(value)
        if snapped:
            item["focuses"] = snapped
            item["focus"] = snapped[0]
        else:
            item.pop("focuses", None)
            item.pop("focus", None)


def _plan_placement_problems(world: Dict[Tuple[int, int, int], dict],
                             plan: dict,
                             omitted: Optional[List[tuple]] = None) -> dict:
    """独立复核「计划里应该有的方块」是否真的落地。

    这一步不依赖生成器的自检结果：直接拿计划坐标去世界里找。任何
    「有音符却没有音符盒 / 缺中继器 / 缺横向红石线」都会被抓到，用来发现
    「无遮挡处整段线路连同桥一起消失」这类生成遗漏。
    """
    missing_relay: List[dict] = []
    missing_note: List[dict] = []
    missing_dust: List[dict] = []
    lanes = plan.get("lanes") or {}

    for key, nodes in lanes.items():
        for tick, node in enumerate(nodes):
            if node is None or not node.get("entries"):
                continue
            position = (node["x"], node["y"], node["z"])
            relay = world.get(position)
            if not relay or relay["id"] != "repeater":
                missing_relay.append({"lane": str(key), "tick": tick, "pos": position})
            pad = (node["x"] + 1, node["y"], node["z"])
            if not world.get(pad):
                missing_note.append({"lane": str(key), "tick": tick, "pos": pad})
        for tick in range(1, len(nodes)):
            prev, cur = nodes[tick - 1], nodes[tick]
            if prev is None or cur is None or prev["z"] == cur["z"]:
                continue
            # 只在两端节点都真的生成时，才要求中间的红石线存在
            if not world.get((prev["x"], prev["y"], prev["z"])):
                continue
            if not world.get((cur["x"], cur["y"], cur["z"])):
                continue
            step = 1 if cur["z"] > prev["z"] else -1
            for wire_z in range(prev["z"] + step, cur["z"] + step, step):
                position = (cur["x"] - 1, cur["y"], wire_z)
                block = world.get(position)
                if not block or block["id"] != "redstone_wire":
                    missing_dust.append({"lane": str(key), "tick": tick,
                                         "pos": position})

    for entry in plan.get("notes") or []:
        position = entry.get("pos")
        if not position:
            continue
        if omitted and tuple(position) in omitted:
            # 生成器明确记录「因串线风险主动省略」，不算缺块
            continue
        block = world.get(position)
        if not block or block["id"] != "note_block":
            missing_note.append({"lane": str(entry.get("vid")),
                                 "tick": entry.get("tick"), "pos": position})

    return {"relay": missing_relay, "note": missing_note, "dust": missing_dust}


def verify_commands(commands: List[str], *, world: Optional[dict] = None,
                    activations: Optional[dict] = None,
                    plan: Optional[dict] = None,
                    meta: Optional[dict] = None,
                    max_tick: Optional[int] = None,
                    player=None, sound_range: float = 48.0,
                    simulate: bool = True,
                    tick_budget: Optional[int] = None) -> dict:
    """验证一份已生成的结构。

    百万方块 + 数千 tick 的验证过程会产生大量临时小对象，循环 GC 在这里
    纯属浪费；验证期间暂停 GC，结束后恢复（内存峰值不变，因为对象本来
    就要在本次验证中存活）。
    """
    enabled = gc.isenabled()
    if enabled:
        gc.disable()
    try:
        return _verify_commands(
            commands, world=world, activations=activations, plan=plan,
            meta=meta, max_tick=max_tick, player=player,
            sound_range=sound_range, simulate=simulate,
            tick_budget=tick_budget)
    finally:
        if enabled:
            gc.enable()


def _verify_commands(commands: List[str], *, world: Optional[dict] = None,
                     activations: Optional[dict] = None,
                     plan: Optional[dict] = None,
                     meta: Optional[dict] = None,
                     max_tick: Optional[int] = None,
                     player=None, sound_range: float = 48.0,
                     simulate: bool = True,
                     tick_budget: Optional[int] = None) -> dict:
    """验证一份已生成的结构。

    ``plan`` 是生成器给出的每 tick 计划（含 ``sound_range`` / ``lanes`` /
    ``notes``）；``meta`` 用于获取启动点、玩家位置与生成期自报的断点。
    ``activations`` 是 ``{标签: (x, y, z)}`` 的启动红石块位置。
    """
    plan = plan or (meta or {}).get("plan") or {}
    meta = meta or {}
    if world is None:
        world = world_from_commands(commands)
    parts = classify_world(world)
    audits = audit_world(world, parts=parts)
    placement = _plan_placement_problems(
        world, plan, [tuple(pos) for pos in (meta.get("omitted_notes") or [])])

    if max_tick is None:
        max_tick = int(meta.get("max_tick") or plan.get("ticks") or 0)
    if activations is None:
        activations = meta.get("activations") or {}
    if player is None:
        player = meta.get("player")
    point = _player_tuple(player)

    stats: dict = {}
    simulated = False
    if simulate and point is not None and activations:
        estimate = max(1, len(world)) * (2 * (max_tick + 2) + 8)
        if tick_budget is None or estimate <= tick_budget:
            simulation = Simulator(world, dust_faces=audits.get("faces"),
                                   parts=parts).run(
                list(activations.values()),
                max_ticks=2 * (max_tick + 2) + 8,
                initial_player=point)
            result = compare(plan, simulation, sound_range=sound_range)
            raw = result["stats"]
            stats = {
                "ticks": raw["ticks"],
                "matched": raw["matched_ticks"],
                "noteEvents": raw["note_events"],
                "plannedNotes": raw["planned_notes"],
                "missingTicks": raw["missing_ticks"][:MAX_FOCUSES],
                "missingCount": len(raw["missing_ticks"]),
                "extraTicks": raw["extra_ticks"][:MAX_FOCUSES],
                "extraCount": len(raw["extra_ticks"]),
                "strayEvents": raw["stray_events"],
                "strayTicks": raw["stray_ticks"][:MAX_FOCUSES],
                "timbreOk": raw["timbre_ok"],
                "pitchOk": raw["pitch_ok"],
                "timbreMismatch": raw["timbre_mismatch_ticks"],
                "pitchMismatch": raw["pitch_mismatch_ticks"],
                "heardMaxError": raw["heard_max_error"],
                "volumeMaxError": raw["volume_max_error"],
                "volumeShifted": raw.get("volume_shifted_notes", 0),
                "volumeShiftMax": raw.get("volume_shift_max", 0.0),
                "passed": raw["passed"],
            }
            simulated = True

    issues: List[dict] = []
    tick_positions = _tick_positions(plan)
    eye_y = plan.get("eye_y")

    # 自动测试必须完整模拟；缺少必要条件时明确报错，而不是静默降级成静态审计
    if simulate and not simulated:
        issues.append(_issue(
            "error", "未能完成完整回放测试",
            "缺少启动点或玩家位置，无法逐 tick 模拟红石回放。",
            "这属于程序的未解决 BUG，请反馈这组配置。"))

    if simulated:
        if stats["missingCount"]:
            issues.append(_issue(
                "error", "有音符没有发声",
                f"{stats['missingCount']} 个歌曲 tick 的模拟结果比曲谱少音符"
                f"（前几个 tick：{stats['missingTicks'][:8]}）。",
                "这可能与静音裁剪或线路桥有关。可先关闭「静音裁剪」重新测试；"
                "如果仍然缺音，这可能是程序的未解决 BUG。",
                focuses=_tick_focuses(stats["missingTicks"], tick_positions)))
        if stats["extraCount"]:
            issues.append(_issue(
                "error", "有多余音符",
                f"{stats['extraCount']} 个 tick 出现曲谱里没有的音符"
                f"（前几个：{stats['extraTicks'][:8]}）。",
                "通常是红石串线。可调大车道间距 / 主音轨间距后重试。",
                focuses=_tick_focuses(stats["extraTicks"], tick_positions)))
        if stats["strayEvents"]:
            issues.append(_issue(
                "error", "串线误触发",
                f"有 {stats['strayEvents']} 个音符落在计划之外的位置"
                f"（前几个 tick：{stats['strayTicks'][:8]}）。",
                "请调大车道间距，或减少同一 tick 的音符数量后重试。",
                focuses=_tick_focuses(stats["strayTicks"], tick_positions)))
        if not stats["timbreOk"]:
            issues.append(_issue(
                "error", "音色不符",
                f"有 {stats['timbreMismatch']} 个 tick 的乐器（音符盒下方方块）"
                "与 NBS 不一致。",
                "这属于程序的未解决 BUG，请反馈这组配置。"))
        if not stats["pitchOk"]:
            issues.append(_issue(
                "error", "音高不符",
                f"有 {stats['pitchMismatch']} 个 tick 的 note 值与 NBS 不一致。",
                "这属于程序的未解决 BUG，请反馈这组配置。"))
        if stats["heardMaxError"] > HEARD_ERROR_LIMIT:
            issues.append(_issue(
                "warn", "音量偏差较大",
                f"左右叠加后的最大音量误差 {stats['heardMaxError'] * 100:.1f}%，"
                f"超过 {HEARD_ERROR_LIMIT * 100:.0f}% 的验收线。",
                "可减少同时发声的轨道层数，或启用「双轨音量」。"))

    if placement["relay"]:
        issues.append(_issue(
            "error", "轨道整段缺失",
            f"{len(placement['relay'])} 个「计划里有音符」的位置缺少中继器"
            f"（例：{[(item['lane'], item['tick']) for item in placement['relay'][:4]]}），"
            "对应音符必然不发声。",
            "这通常意味着静音裁剪 / 桥接把整段线路漏掉了。"
            "可先关闭「静音裁剪」重新测试；仍出现请反馈这组配置。",
            focuses=[item["pos"] for item in placement["relay"]]))
    if placement["note"]:
        issues.append(_issue(
            "error", "音符盒缺失",
            f"{len(placement['note'])} 个计划中的音符盒或占位方块没有落地"
            f"（例：{[(item['lane'], item['tick']) for item in placement['note'][:4]]}）。",
            "这属于程序的未解决 BUG，请反馈这组配置。",
            focuses=[item["pos"] for item in placement["note"]]))
    if placement["dust"]:
        issues.append(_issue(
            "error", "横向红石线缺失",
            f"{len(placement['dust'])} 处相邻 tick 之间缺少红石线"
            f"（例：{[(item['lane'], item['tick']) for item in placement['dust'][:4]]}），"
            "信号会在此断掉。",
            "这属于程序的未解决 BUG，请反馈这组配置。",
            focuses=[item["pos"] for item in placement["dust"]]))

    if audits["muted"]:
        issues.append(_issue(
            "error", "音符盒被遮挡",
            f"{len(audits['muted'])} 个音符盒正上方有方块，游戏里会被闷音、不发声"
            f"（例：{audits['muted'][:3]}）。",
            "这属于程序的未解决 BUG，请调大轨道层间距后重试并反馈。",
            focuses=list(audits["muted"])))
    if audits["floating"]:
        issues.append(_issue(
            "error", "红石元件悬空",
            f"{len(audits['floating'])} 个红石粉 / 中继器缺少垫底方块，粘贴后会掉落"
            f"（例：{audits['floating'][:3]}）。",
            "这属于程序的未解决 BUG，请反馈这组配置。",
            focuses=list(audits["floating"])))
    if audits["unpowered"]:
        issues.append(_issue(
            "error", "红石粉没有电源",
            f"{audits['unpowered']} 段红石粉找不到合法电源，必然不亮"
            f"（例：{audits['unpowered_items'][:3]}）。",
            "这属于程序的未解决 BUG，请反馈这组配置。",
            focuses=list(audits["unpowered_items"])))
    if audits["dust_side"]:
        issues.append(_issue(
            "error", "红石粉端点没对准音符盒",
            f"{audits['dust_side']} 个音符盒只贴着红石粉的侧面，不会发声。",
            "这属于程序的未解决 BUG，请反馈这组配置。",
            focuses=[item.get("pos") for item in audits["dust_side_items"]]))
    if audits["crossing"]:
        issues.append(_issue(
            "warn", "存在跨轨道接触",
            f"几何复核发现 {audits['crossing']} 处可能的串线 / 误接触"
            f"（类型：{audits['crossing_kinds']}）。",
            "可调大车道间距或减少分组数量后重试。",
            focuses=[item.get("pos") for item in audits["crossing_items"]]))

    if meta.get("chain_gaps"):
        gaps = meta.get("chain_gap_items") or []
        focuses = []
        for gap in gaps:
            nodes = (plan.get("lanes") or {}).get(gap.get("lane")) or []
            tick = gap.get("tick")
            if isinstance(tick, int) and 0 <= tick < len(nodes) and nodes[tick]:
                focuses.append((nodes[tick]["x"], nodes[tick]["y"],
                                nodes[tick]["z"]))
            if len(focuses) >= MAX_FOCUSES:
                break
        issues.append(_issue(
            "error", "链路断点",
            f"链路复核发现 {meta['chain_gaps']} 处缺失"
            f"（缺中继器 / 占位 / 横向粉 / 桥接入口）："
            f"{[(item.get('lane'), item.get('tick'), item.get('missing')) for item in gaps[:4]]}",
            "可先关闭「静音裁剪」重新测试，能绕过线路桥。"
            "如果关闭后仍断链，这可能是程序的未解决 BUG。",
            focuses=focuses))
    def _unreachable(entry):
        """该音符的轨道层垂直差是否已超过它目标音量所需的距离。"""
        position = entry.get("pos")
        volume = entry.get("volume_original")
        if eye_y is None or not position or volume is None:
            return False
        target = sound_range * (1.0 - min(1.0, max(0.0, float(volume))) / 2.0)
        return abs(position[1] + 0.5 - eye_y) > target + REACH_TOLERANCE

    unreachable_notes = [entry for entry in (plan.get("notes") or [])
                         if _unreachable(entry)]
    if unreachable_notes:
        master_notes = [entry for entry in unreachable_notes
                        if entry.get("master")]
        normal_notes = [entry for entry in unreachable_notes
                        if not entry.get("master")]
        if master_notes:
            issues.append(_issue(
                "warn", "主音轨无法达到 100% 音量",
                f"{len(master_notes)} 个主音轨音符所在的层离走廊太远"
                f"（垂直差已超过满音量所需的 {MAX_REACH:.0f} 格），"
                "横向再靠近也还原不了。",
                "主音轨固定满音量，只能减少主音轨数量，让轨道层更靠近走廊，"
                "从而缩小与走廊的高度差。",
                focuses=[entry["pos"] for entry in master_notes[:MAX_FOCUSES]]))
        if normal_notes:
            issues.append(_issue(
                "warn", "普通音轨无法达到目标音量",
                f"{len(normal_notes)} 个普通音轨音符的垂直差已超过目标距离，"
                "这些层被挤到离走廊较远的位置。",
                "开启「双轨音量」：把同一音量拆到内外两条轨道，"
                "单盒需要的垂直距离减半，更容易还原目标音量。",
                focuses=[entry["pos"] for entry in normal_notes[:MAX_FOCUSES]]))
    if plan.get("volume_shifted"):
        issues.append(_issue(
            "info", "为线路限制平滑了音量",
            f"{plan['volume_shifted']} 个音符为满足红石线 15 格限制调整了音量"
            f"（最大 {plan['volume_shift_max'] * 100:.1f}%）。"
            "程序已优先用空音符摆渡，只有连续音符之间来不及才改动。",
            "如果这段旋律对音量很敏感，可启用「双轨音量」减少大幅移动。",
            focuses=_note_focuses(
                plan,
                lambda entry: abs(float(entry.get("volume_nbs") or 0.0)
                                  - float(entry.get("volume_original") or 0.0)) > 0.06)))
    if meta.get("bridge_skipped") or meta.get("trim_aborted"):
        issues.append(_issue(
            "info", "静音裁剪未能全部搭桥",
            f"有 {meta.get('bridge_skipped', 0) + meta.get('trim_aborted', 0)} 条轨道"
            "找不到可用的唤醒桥，已自动恢复完整空轨（不影响发声）。",
            "这是正常回退，不需要处理；关闭「静音裁剪」可得到更短的结构。"))

    errors = sum(1 for item in issues if item["level"] == "error")
    # focus 坐标吸附到真实方块，避免「点击定位 → 高亮空气」
    _snap_issue_focuses(world, issues)
    return {
        "ok": errors == 0,
        "simulated": simulated,
        "ticks": int(max_tick),
        "issues": issues,
        "stats": stats,
        "audits": {
            key: (len(value) if isinstance(value, list) else value)
            for key, value in audits.items() if key != "faces"
        },
        "placement": {key: len(value) for key, value in placement.items()},
        "warnings": [item["title"] for item in issues if item["level"] != "info"],
    }


def verify_layers(virtual_layers: List[dict], layer_to_group: Dict[int, int],
                  config: dict, max_tick: int, song=None,
                  simulate: bool = True,
                  tick_budget: Optional[int] = None) -> dict:
    """从虚拟音轨 + 配置出发：先生成，再验证。

    生成时关闭「生成期自检」并直接拿到结构化世界，验证器只解析/审计一次，
    避免百万方块被重复解析两遍。
    """
    from ..curve import build_curve_commands

    meta: dict = {}
    enabled = gc.isenabled()
    if enabled:
        gc.disable()
    try:
        _, activations, meta = build_curve_commands(
            virtual_layers, layer_to_group, (0, 0, 0), max_tick, config,
            song=song, run_audit=False)
        plan = meta.get("plan") or {}
        return verify_commands(
            [],
            world=meta.get("world"),
            activations=activations,
            plan=plan,
            meta=meta,
            max_tick=max_tick,
            player=meta.get("player"),
            sound_range=float(plan.get("sound_range", 48.0)),
            simulate=simulate,
            tick_budget=tick_budget,
        )
    finally:
        if enabled:
            gc.enable()


def verify_nbs(path: str, config: Optional[dict] = None,
               max_tick: Optional[int] = None,
               master_layers: Optional[List[int]] = None,
               groups: Optional[List[List[int]]] = None,
               simulate: bool = True,
               tick_budget: Optional[int] = None) -> dict:
    """给定 NBS 文件路径，端到端验证一次（不做任何硬编码）。

    ``config`` 提供时整体覆盖默认配置；``master_layers`` / ``groups`` 是
    便捷参数，等价于写入 ``curve_master_layers`` / ``layer_groups``。
    """
    from ..app import build_virtual_layers, nbs_read
    from ..config import DEFAULT_CONFIG

    song = nbs_read(path)
    merged = dict(DEFAULT_CONFIG)
    if config:
        merged.update(config)
    merged["layout_style"] = "curve"
    if master_layers is not None:
        merged["curve_master_layers"] = list(master_layers)

    stereo = [int(value) for value in (merged.get("stereo_layers") or [])]
    layers = build_virtual_layers(song, stereo)

    if groups:
        mapping = {vid: index for index, members in enumerate(groups)
                   for vid in members if vid in {layer["vid"] for layer in layers}}
        fallback = len(groups)
        for layer in layers:
            if layer["vid"] not in mapping:
                mapping[layer["vid"]] = fallback
                fallback += 1
    else:
        mapping = {layer["vid"]: index for index, layer in enumerate(layers)}

    full = max(note.tick for note in song.notes) if song.notes else 0
    limit = full if max_tick is None else min(full, int(max_tick))
    result = verify_layers(layers, mapping, merged, limit, song=song,
                           simulate=simulate, tick_budget=tick_budget)
    result["song"] = {
        "path": path,
        "notes": len(song.notes),
        "layers": len(layers),
        "maxTick": full,
    }
    return result
