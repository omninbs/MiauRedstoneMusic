"""生成模式接口：每个模式一个模块，由中央调度统一调用。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Protocol, Tuple


@dataclass
class GenerationResult:
    """一个模式生成的结构、启动点与统计。"""

    name: str
    world: Dict[Tuple[int, int, int], str]
    launch: List[Tuple[int, int, int]] = field(default_factory=list)
    meta: Dict = field(default_factory=dict)


class Generator(Protocol):
    """生成模式必须实现的最小接口。"""

    name: str

    def build(self, song, options: Optional[dict] = None) -> GenerationResult:
        ...
