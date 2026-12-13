"""``redstone_sim`` —— 独立的 Minecraft 红石结构模拟与静态审计子项目。

设计目标：

* **零主项目依赖**：只依赖标准库；读取 ``.schem`` 时才需要 ``nbtlib``。
* **职责分层**：世界分类、红石粉、元件索引、激活谓词、主循环、比对与
  报告各自独立，主循环只负责调度。
* **双重入口**：既可作为库（``from redstone_sim import Simulator``），
  也可独立运行（``python -m redstone_sim --schem ...``）。

主项目通过 ``miaunoteblock.verifier`` 适配层使用本包；模拟器本身不认识
生成器、NBS 或网页工作台。
"""

__version__ = "1.0.0"

from .audit import (
    check_crossing,
    check_dust_endpoints,
    check_power_paths,
    check_structure,
    classify_world,
    dust_components,
    dust_power_faces,
    repeater_outputs,
)
from .blocks import (load_litematic, load_schem, parse_block,
                     world_from_commands)
from .common import (DUST_POWER_DIRS, FACING_VECTORS, HORIZONTAL, NEIGHBORS,
                     QUASI_CONNECTIVITY_IDS, Coord, is_conductor,
                     is_mechanical)
from .compare import compare
from .dust import position_supports_dust, supports_dust
from .report import format_report
from .simulator import Simulator
from .storage import storage_signal
from .validate import validate_block, validate_world
from .volume import LISTENER_EYE, SOUND_RANGE, distance_3d, volume_from_distance

__all__ = [
    "Coord",
    "DUST_POWER_DIRS",
    "FACING_VECTORS",
    "HORIZONTAL",
    "LISTENER_EYE",
    "NEIGHBORS",
    "QUASI_CONNECTIVITY_IDS",
    "SOUND_RANGE",
    "Simulator",
    "check_crossing",
    "check_dust_endpoints",
    "check_power_paths",
    "check_structure",
    "classify_world",
    "compare",
    "distance_3d",
    "dust_components",
    "dust_power_faces",
    "format_report",
    "is_conductor",
    "is_mechanical",
    "load_litematic",
    "load_schem",
    "parse_block",
    "position_supports_dust",
    "repeater_outputs",
    "storage_signal",
    "supports_dust",
    "validate_block",
    "validate_world",
    "volume_from_distance",
    "world_from_commands",
]
