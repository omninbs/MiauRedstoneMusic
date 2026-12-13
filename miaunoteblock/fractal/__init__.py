"""红石生成器：中央调度 + 模式插件。

当前只注册铜灯模式（``generators/copper.py``）。新增模式时在
``generators/`` 写一个模块并在 ``generators/__init__.py`` 登记，
CLI 与调度层不需要改。
"""

from .dispatch import generate
from .generators import (GENERATORS, GenerationResult, Generator,
                         generator_names, get_generator)
from .nbs import NotePoint, Song, load_song, split_lines
from .render import (commands_from_world, count_blocks, render, save_schem,
                     world_bounds)

__all__ = [
    "GENERATORS",
    "GenerationResult",
    "Generator",
    "NotePoint",
    "Song",
    "generate",
    "generator_names",
    "get_generator",
    "commands_from_world",
    "count_blocks",
    "load_song",
    "render",
    "save_schem",
    "split_lines",
    "world_bounds",
]
