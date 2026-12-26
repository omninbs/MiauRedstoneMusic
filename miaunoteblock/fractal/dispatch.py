"""中央调度：把 NBS 与模式名交给对应生成模块。"""

from __future__ import annotations

from typing import Optional

from .generators import GenerationResult, get_generator


def generate(song, layout: str = "copper",
             options: Optional[dict] = None) -> GenerationResult:
    result = get_generator(layout).build(song, options)
    if getattr(song, 'warnings', None):
        existing = list(result.meta.get('warnings') or [])
        result.meta['warnings'] = existing + [w for w in song.warnings if w not in existing]
    return result
