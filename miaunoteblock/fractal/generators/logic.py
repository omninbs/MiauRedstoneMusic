"""逻辑红石音乐生成模式：分析 NBS 的循环/变体，输出铜灯分支结构。"""

from __future__ import annotations

from typing import Optional

from .base import GenerationResult


class LogicGenerator:
    name = "logic"
    title = "铜灯逻辑分支（单分歧点垂直切片）"

    def build(self, song, options: Optional[dict] = None) -> GenerationResult:
        from ..logic.build import build_song

        options = options or {}
        generated, analysis = build_song(song)
        if generated is None:
            return GenerationResult(self.name, {}, [], {
                "error": analysis.get("error", "没有可用的方案"),
                "analysis": analysis,
            })
        meta = generated.report()
        meta["analysis"] = {
            key: value for key, value in analysis.items()
            if key not in ("plan", "seqs")
        }
        return GenerationResult(self.name, generated.world,
                                generated.launch, meta)
