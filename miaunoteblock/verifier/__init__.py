"""红石结构验证器（正式代码，与生成器隔离）。

对外 API
--------

- :func:`verify_commands` —— 输入生成器产出的 setblock 命令 + 元数据，
  跑完整红石模拟，返回结构化问题清单（Web 预览的「自动测试」走这里）。
- :func:`verify_layers` —— 直接给虚拟音轨与配置，内部调用生成器再验证。
- :func:`verify_nbs` —— 给定 NBS 路径与配置，端到端跑一遍（CLI 用）。

底层构件：

- :mod:`.blocks` —— 方块解析、世界模型、``.schem`` 读取
- :mod:`.audit` —— 静态审计（电源 / 端点 / 悬空 / 串线 / 断链）
- :mod:`.simulator` —— 逐游戏 tick 红石模拟
- :mod:`.compare` —— 计划与模拟的逐 tick 比对、文本报告
- :mod:`.songcheck` —— 端到端验证流程与问题清单生成
"""

from .audit import (
    check_crossing,
    check_dust_endpoints,
    check_power_paths,
    check_structure,
    dust_power_faces,
)
from .blocks import (
    load_schem,
    parse_block,
    world_from_commands,
)
from .compare import compare, format_report
from .simulator import Simulator
from .songcheck import (
    verify_commands,
    verify_layers,
    verify_nbs,
)

__all__ = [
    "Simulator",
    "check_crossing",
    "check_dust_endpoints",
    "check_power_paths",
    "check_structure",
    "compare",
    "dust_power_faces",
    "format_report",
    "load_schem",
    "parse_block",
    "verify_commands",
    "verify_layers",
    "verify_nbs",
    "world_from_commands",
]
