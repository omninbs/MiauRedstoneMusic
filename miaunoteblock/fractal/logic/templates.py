"""LR 参考模板 + 自有结构的统一封装（方便直接改模板）。

两类东西放在一起，拼装器只认这里的接口：

1. **LR 参考件**（`docs/schem/LR/LR*.schem`）—— 以文件名为准，旧名按用途兼容。
   运行时从 schem 读取并缓存，``place()`` 时可按坐标覆盖
   （delay / facing / note 等），不必改 schem 本身。
2. **自有结构**（`note_column` / `choice` / `sustain` / `timeline` / `folded`）
   —— 已经在项目里验证过的单元，``build_structure()`` 统一分发。

用法::

    from miaunoteblock.fractal.logic.templates import LR, place, get

    world = {}
    place(world, LR["LR-Loop-11gt"], origin=(0, 0, 0),
          overrides={(2, 0, 3): {"delay": "3"}})

``overrides`` 是「坐标 → 属性补丁」，坐标是模板归一化后的局部坐标；
拼装器改 delay、换音高都走这一条路，不用复制一份模板。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from simulators.redstone_sim.blocks import load_schem

Coord = Tuple[int, int, int]

#: 仓库根下的参考件目录
SCHEM_DIR = Path(__file__).resolve().parents[3] / "docs" / "schem" / "LR"

# 旧名按电路用途匹配，不承诺旧版局部坐标或档位。详见 docs/LR-modules.md。
LR_ALIASES = {
    'LR1': 'LR-逻辑分支-后端分支-并列3',
    'LR2': 'LR-选择触发分支-并列3',
    'LR3': 'LR-自闭链-前端分支-并列3',
    'LR4': 'LR-逻辑分支-中端分支-插入替换-并列2',
    'LR5': 'LR-逻辑分支-多重中端分支-插入替换-并列1',
    'LR6': 'LR-并轨附加-并列3-2',
    'LR7': 'LR-并轨附加-并列2',
    'LR8': 'LR-并轨附加-并列3-1',
    'LR9': 'LR-逻辑分支-中端分支-并列3-2',
    'LR10': 'LR-循环触发-双循环衔接',
    'LR-Loop-11gt': 'LR-循环触发-奇数时长',
    'LR-Loop-14gt': 'LR-循环触发-偶数时长',
    'LR-2jz': 'LR-调度器-带延迟的二进制递增器',
    '成品2': 'LR-成品',
}


def _resolve(directory: Path, name: str) -> Path:
    # 自定义目录可能仍使用老文件；精确文件名始终优先。
    path = directory / f'{name}.schem'
    if path.is_file():
        return path
    alternate = LR_ALIASES.get(name) or next(
        (old for old, new in LR_ALIASES.items() if new == name), None)
    if alternate:
        return directory / f'{alternate}.schem'
    return path


def parallel_capacity(name: str) -> Optional[int]:
    """文件名「并列N」是最窄位一次触发容量；尾部变体号与容量无关。"""
    stem = Path(name).stem
    match = re.search(r'(?:^|-)并列([1-9][0-9]*)(?:-|$)', LR_ALIASES.get(stem, stem))
    return int(match[1]) if match else None


@dataclass(frozen=True)
class Template:
    """一个可放置的模板：归一化到 (0,0,0) 起点的方块表。"""

    name: str
    blocks: Dict[Coord, str]
    size: Coord
    notes: Tuple[Coord, ...] = ()      # 音符盒局部坐标（按 x,y,z 排序）

    @property
    def parallel_capacity(self) -> Optional[int]:
        return parallel_capacity(self.name)

    def report(self) -> dict:
        return {"name": self.name, "parallel_capacity": self.parallel_capacity,
                "blocks": len(self.blocks),
                "size": list(self.size), "notes": len(self.notes)}


def _block_string(block: dict) -> str:
    block_id = block["id"]
    if not block_id.startswith("minecraft:"):
        block_id = f"minecraft:{block_id}"
    props = block.get("props") or {}
    if not props:
        return block_id
    body = ",".join(f"{key}={value}" for key, value in sorted(props.items()))
    return f"{block_id}[{body}]"


def _normalize(blocks: Dict[Coord, str]) -> Tuple[Dict[Coord, str], Coord]:
    min_x = min(x for x, _, _ in blocks)
    min_y = min(y for _, y, _ in blocks)
    min_z = min(z for _, _, z in blocks)
    shifted = {
        (x - min_x, y - min_y, z - min_z): value
        for (x, y, z), value in blocks.items()
    }
    max_x = max(x for x, _, _ in shifted)
    max_y = max(y for _, y, _ in shifted)
    max_z = max(z for _, _, z in shifted)
    return shifted, (max_x + 1, max_y + 1, max_z + 1)


@lru_cache(maxsize=32)
def load_template(name: str, schem_dir: Optional[str] = None
                  ) -> Template:
    """读取并缓存一个 schem 模板（归一化到原点）。"""
    directory = Path(schem_dir) if schem_dir else SCHEM_DIR
    path = _resolve(directory, name)
    if not path.is_file():
        raise FileNotFoundError(f"模板不存在: {path}")
    raw = load_schem(str(path))
    blocks = {pos: _block_string(block) for pos, block in raw.items()}
    blocks, size = _normalize(blocks)
    notes = tuple(sorted(pos for pos, value in blocks.items()
                         if value.startswith("minecraft:note_block")))
    return Template(name=name, blocks=blocks, size=size, notes=notes)


def available(schem_dir: Optional[str] = None) -> List[str]:
    """列出目录内实际 LR 文件名（不含后缀），不重复枚举虚拟别名。"""
    directory = Path(schem_dir) if schem_dir else SCHEM_DIR
    return sorted(p.stem for p in directory.glob('*.schem')
                  if p.is_file() and (p.stem.startswith('LR') or p.stem in LR_ALIASES))


LR_NAMES = tuple(available())


def get(name: str, schem_dir: Optional[str] = None) -> Template:
    return load_template(name, schem_dir)


def place(world: Dict[Coord, str], template: Template,
          origin: Coord = (0, 0, 0),
          overrides: Optional[Dict[Coord, Dict[str, str]]] = None,
          notes: Optional[Sequence[int]] = None,
          extra_support: bool = False) -> Dict[Coord, str]:
    """把模板贴到 ``world``，返回被写入的坐标集合（便于统计）。

    * ``overrides``：局部坐标 → 属性补丁（例如 ``{(0,0,2): {"delay": "3"}}``），
      只改属性，不改方块种类；
    * ``notes``：按 ``template.notes`` 顺序替换 ``note`` 值（换音高用）；
    * ``extra_support``：给缺底座的元件补 ``smooth_stone``。
    """
    ox, oy, oz = origin
    overrides = overrides or {}
    # 音符替换必须按模板坐标序（template.notes 已排序），否则换音高会错位
    note_order = {pos: index for index, pos in enumerate(template.notes)}
    written: Dict[Coord, str] = {}
    for (x, y, z), value in template.blocks.items():
        pos = (x + ox, y + oy, z + oz)
        block = value
        patch = overrides.get((x, y, z))
        if patch:
            block = _apply_props(block, patch)
        if notes and block.startswith("minecraft:note_block"):
            index = note_order.get((x, y, z))
            if index is not None:
                key = notes[index] if index < len(notes) else notes[-1]
                block = _apply_props(block, {"note": str(key)})
        world[pos] = block
        written[pos] = block
    if extra_support:
        for (x, y, z), block in list(written.items()):
            base = block.split("[", 1)[0]
            if base in ("minecraft:repeater", "minecraft:comparator",
                        "minecraft:redstone_wire"):
                if (x, y - 1, z) not in world:
                    world[(x, y - 1, z)] = "minecraft:smooth_stone"
    return written


def _apply_props(block: str, patch: Dict[str, str]) -> str:
    """把 ``{key: value}`` 合进方块状态字符串。"""
    if "[" in block:
        head, rest = block.split("[", 1)
        body = rest.rstrip("]")
        props = dict(item.split("=", 1) for item in body.split(",") if "=" in item)
    else:
        head, props = block, {}
    props.update({key: str(value) for key, value in patch.items()})
    body = ",".join(f"{key}={props[key]}" for key in sorted(props))
    return f"{head}[{body}]"


# ── 自有结构：统一分发 ─────────────────────────────────────────

def build_structure(name: str, **kwargs) -> Dict[Coord, str]:
    """调用项目里已验证的结构单元，返回 ``{坐标: 方块}``。

    支持的名字与必须参数：

    | name | 参数 | 来源 |
    | :-- | :-- | :-- |
    | ``note_column`` | ``x, y, z, tones`` | `patterns.note_column` |
    | ``choice`` | ``prefix, tone_a, lamp_lit`` | `patterns.build_choice` |
    | ``sustain`` | ``tone, length`` | `sustain.build_sustain_section` |
    | ``timeline`` | ``ticks, ticks_per_row`` | `timeline.build_timeline` |
    | ``folded`` | ``song, ticks_per_row`` | `folded.build_folded_song` |
    """
    if name == "note_column":
        from .patterns import note_column
        return note_column(kwargs["x"], kwargs.get("y", 0), kwargs.get("z", 0),
                           kwargs["tones"])
    if name == "choice":
        from .patterns import build_choice
        world = build_choice(kwargs["prefix"], kwargs["tone_a"],
                             lamp_lit=kwargs.get("lamp_lit", False))
        return dict(world.world)
    if name == "sustain":
        from .sustain import build_sustain_section
        section = build_sustain_section(kwargs["tone"], kwargs["length"])
        return dict(section["world"])
    if name == "timeline":
        from .timeline import build_timeline
        world, _launch, _stats = build_timeline(
            kwargs["ticks"], ticks_per_row=kwargs.get("ticks_per_row", 48),
            lanes=kwargs.get("lanes", 1))
        return world
    if name == "folded":
        from .folded import build_folded_song
        world, _launch, _stats = build_folded_song(
            kwargs["song"], ticks_per_row=kwargs.get("ticks_per_row", 32),
            lane_gap=kwargs.get("lane_gap", 4))
        return world
    raise ValueError(f"未知结构: {name}（可选 note_column / choice / "
                     f"sustain / timeline / folded）")


#: 常用模板的惰性访问（`LR["LR1"]` 等价于 `get("LR1")`）
class _LazyRegistry:
    def __getitem__(self, name: str) -> Template:
        return get(name)

    def __contains__(self, name: str) -> bool:
        if not isinstance(name, str) or Path(name).name != name:
            return False
        return _resolve(SCHEM_DIR, name).stem in available()

    def keys(self) -> Iterable[str]:
        return available()


LR = _LazyRegistry()
