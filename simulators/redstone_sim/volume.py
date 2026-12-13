"""音符盒音量模型（模拟器独立副本）。

音符盒可听半径 48 格并线性衰减：

    单个音符盒的听感音量 ≈ 1 − d / 48

其中 d 是声源方块中心与听者眼睛之间的三维距离。主项目的
``miaunoteblock.volume`` 使用同一组公式；子项目保留独立实现以便单独安装。
"""

import math

SOUND_RANGE = 48.0          # 音符盒可听半径（格）
LISTENER_EYE = 1.62         # 玩家眼睛相对脚底的高度（格，Java 版 1.62）


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def volume_from_distance(distance: float,
                         sound_range: float = SOUND_RANGE) -> float:
    """三维距离 → 单个音符盒的相对音量（0~1），线性衰减。"""
    if sound_range <= 0:
        return 0.0
    return clamp(1.0 - distance / sound_range, 0.0, 1.0)


def distance_3d(ax: float, ay: float, az: float,
                bx: float, by: float, bz: float) -> float:
    return math.sqrt((ax - bx) ** 2 + (ay - by) ** 2 + (az - bz) ** 2)
