"""红石结构验证器（主项目集成层）。

模拟与静态审计的实现在独立子项目 :mod:`redstone_sim` 中；本包只保留
**与生成器耦合的端到端流程**（:mod:`.songcheck`），并把模拟器的公共 API
重新导出，保证历史调用点 ``from miaunoteblock.verifier import ...`` 不变。

对外 API
--------

- :func:`verify_commands` —— 输入生成器产出的 setblock 命令 + 元数据，
  跑完整红石模拟，返回结构化问题清单（Web 预览的「自动测试」走这里）。
- :func:`verify_layers` —— 直接给虚拟音轨与配置，内部调用生成器再验证。
- :func:`verify_nbs` —— 给定 NBS 路径与配置，端到端跑一遍（CLI 用）。

底层构件（均来自 ``redstone_sim``）：

- ``blocks`` —— 方块解析、世界模型、``.schem`` 读取
- ``audit`` —— 静态审计（电源 / 端点 / 悬空 / 串线 / 断链）
- ``simulator`` —— 逐游戏 tick 红石模拟
- ``compare`` —— 计划与模拟的逐 tick 比对、文本报告
"""

from simulators.redstone_sim import (
    LISTENER_EYE,
    SOUND_RANGE,
    Coord,
    Simulator,
    check_crossing,
    check_dust_endpoints,
    check_power_paths,
    check_structure,
    classify_world,
    compare,
    distance_3d,
    dust_components,
    dust_power_faces,
    format_report,
    load_schem,
    parse_block,
    repeater_outputs,
    volume_from_distance,
    world_from_commands,
)

from .songcheck import verify_commands, verify_layers, verify_nbs

__all__ = [
    "Coord",
    "LISTENER_EYE",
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
    "load_schem",
    "parse_block",
    "repeater_outputs",
    "verify_commands",
    "verify_layers",
    "verify_nbs",
    "volume_from_distance",
    "world_from_commands",
]
