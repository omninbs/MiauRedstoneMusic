"""中央调度：把 NBS 与模式名交给对应生成模块。"""

from __future__ import annotations

from typing import Optional

from .generators import GenerationResult, get_generator


def generate(song, layout: str = "copper",
             options: Optional[dict] = None) -> GenerationResult:
    return get_generator(layout).build(song, options)
