"""生成模式注册表：新增模式时只在这里登记。"""

from __future__ import annotations

from typing import Dict, List, Optional

from .base import GenerationResult, Generator
from .copper import CopperGenerator
from .logic import LogicGenerator
from .song import SongGenerator
from .native_lr import NativeLRGenerator
from .dense import DenseGenerator

# 铜灯模式 + 逻辑分支模式；以后新增模式只需 import 并加一行
GENERATORS: Dict[str, Generator] = {
    generator.name: generator
    for generator in (CopperGenerator(), LogicGenerator(), SongGenerator(), NativeLRGenerator(), DenseGenerator())
}


def get_generator(name: str) -> Generator:
    try:
        return GENERATORS[name]
    except KeyError:
        raise ValueError(
            f"unknown generator '{name}', available: {', '.join(sorted(GENERATORS))}"
        ) from None


def generator_names() -> List[str]:
    return sorted(GENERATORS)


__all__ = ["GENERATORS", "GenerationResult", "Generator",
           "get_generator", "generator_names"]
