"""整曲生成模式：NBS → 完整线性结构（可截断到 N tick）。"""

from __future__ import annotations

from typing import Optional

from .base import GenerationResult


class SongGenerator:
    name = "song"
    title = "整曲线性（多 lane，每 tick 2 格）"

    def build(self, song, options: Optional[dict] = None) -> GenerationResult:
        from ..logic.song import build_linear_song

        options = options or {}
        max_ticks = int(options.get("max_ticks", 1200))
        per_tick = int(options.get("per_tick", 3))
        world, launch, stats = build_linear_song(
            song, max_ticks=max_ticks, per_tick=per_tick)
        return GenerationResult(self.name, world, launch, stats)
