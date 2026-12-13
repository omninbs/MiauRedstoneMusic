"""结构导出：把 ``.schem`` / ``.litematic`` 转成 Paper 插件可读的方块表。

插件只负责“粘贴 + 触发 + 采集”，不解析 NBT——Python 侧已经能读两种格式，
这里导出成两个制表符分隔的文件：

* ``blocks.tsv``：每行 ``x<TAB>y<TAB>z<TAB>minecraft:id[k=v,...]``
* ``nbt.tsv``：每行 ``x<TAB>y<TAB>z<TAB><SNBT>``（方块实体，
  如比较器的 OutputSignal、漏斗/熔炉的 Items）

坐标已加上粘贴原点（默认 ``(0, 64, 0)``），插件直接按世界坐标放置。
"""

import os
from typing import Dict, Tuple

from simulators.redstone_sim.blocks import load_litematic, load_schem

DEFAULT_ORIGIN = (0, 64, 0)


def load_structure(path: str) -> Dict[Tuple[int, int, int], dict]:
    """按扩展名读取结构，返回 ``{坐标: 方块}``。"""
    if path.lower().endswith(".litematic"):
        return load_litematic(path)
    return load_schem(path)


def block_state(block: dict) -> str:
    """方块字典 → Bukkit 的 block data 字符串。"""
    name = block["id"]
    if not name.startswith("minecraft:"):
        name = "minecraft:" + name
    props = block.get("props") or {}
    if not props:
        return name
    body = ",".join(f"{key}={value}" for key, value in sorted(props.items()))
    return f"{name}[{body}]"


def compact_snbt(text: str) -> str:
    """去掉 SNBT 中引号外的空白。

    ``data merge block`` 是按空格切分参数的，``{z: 15, x: 0}`` 这种带空格的
    SNBT 会被截断；引号内的字符串原样保留。
    """
    out = []
    quote = False
    for char in text:
        if char == '"':
            quote = not quote
            out.append(char)
            continue
        if not quote and char.isspace():
            continue
        out.append(char)
    return "".join(out)


def export(world: Dict[Tuple[int, int, int], dict],
           blocks_path: str, nbt_path: str,
           origin: Tuple[int, int, int] = DEFAULT_ORIGIN) -> Tuple[int, int]:
    """写出 ``blocks.tsv`` / ``nbt.tsv``，返回 ``(方块数, 方块实体数)``。"""
    os.makedirs(os.path.dirname(os.path.abspath(blocks_path)), exist_ok=True)
    count = 0
    nbt_count = 0
    with open(blocks_path, "w", encoding="utf-8", newline="\n") as blocks, \
            open(nbt_path, "w", encoding="utf-8", newline="\n") as nbt:
        for (x, y, z), block in sorted(world.items()):
            ax = x + origin[0]
            ay = y + origin[1]
            az = z + origin[2]
            blocks.write(f"{ax}\t{ay}\t{az}\t{block_state(block)}\n")
            text = block.get("nbt")
            if isinstance(text, str) and text:
                nbt.write(f"{ax}\t{ay}\t{az}\t{text}\n")
                nbt_count += 1
            count += 1
    return count, nbt_count
