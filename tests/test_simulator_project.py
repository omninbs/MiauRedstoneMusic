"""红石模拟器子项目与主项目的契约自检。

不依赖 pytest，直接运行：

    python tests/test_simulator_project.py

``redstone_sim/`` 是可独立安装的子项目，因此会复制少量主项目数据
（乐器方块映射、音量公式）。本测试确保两份数据没有漂移，并确认
``miaunoteblock.verifier`` 适配层仍然导出模拟器的公共 API。
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import miaunoteblock.constants as constants  # noqa: E402
import miaunoteblock.volume as project_volume  # noqa: E402
import miaunoteblock.verifier as verifier  # noqa: E402
import simulators.redstone_sim as redstone_sim  # noqa: E402
import simulators.redstone_sim.common as sim_common  # noqa: E402
import simulators.redstone_sim.volume as sim_volume  # noqa: E402


class Checks:
    def __init__(self, name):
        self.name = name
        self.count = 0

    def check(self, condition, message, detail=""):
        self.count += 1
        if not condition:
            raise AssertionError(f"{message} {detail}".strip())
        print(f"  OK  {message}")


def test_instrument_map():
    checks = Checks("instrument-map")
    checks.check(
        sim_common.INSTRUMENT_BLOCK_MAP == constants.INSTRUMENT_BLOCK_MAP,
        "模拟器与生成器的乐器方块映射一致",
        f"{len(sim_common.INSTRUMENT_BLOCK_MAP)} 项")
    checks.check(
        sim_common.REVERSE_INSTRUMENT ==
        {value: key for key, value in constants.INSTRUMENT_BLOCK_MAP.items()},
        "反向映射一致")


def test_volume_model():
    checks = Checks("volume-model")
    checks.check(sim_volume.SOUND_RANGE == project_volume.SOUND_RANGE
                 == 48.0, "可听半径一致")
    checks.check(sim_volume.LISTENER_EYE == project_volume.LISTENER_EYE,
                 "听者眼高一致")
    for distance in (0.0, 3.0, 12.5, 24.0, 47.9, 48.0):
        expected = project_volume.volume_from_distance(distance)
        actual = sim_volume.volume_from_distance(distance)
        checks.check(abs(expected - actual) < 1e-12,
                     f"距离 {distance} 的音量一致", (expected, actual))


def test_facade_exports():
    checks = Checks("facade-exports")
    for name in ("Simulator", "parse_block", "world_from_commands",
                 "load_schem", "compare", "format_report", "check_crossing",
                 "check_dust_endpoints", "check_power_paths",
                 "check_structure", "dust_power_faces"):
        checks.check(hasattr(verifier, name), f"verifier 导出 {name}")
        checks.check(hasattr(redstone_sim, name), f"redstone_sim 导出 {name}")
    checks.check(hasattr(verifier, "verify_commands"),
                 "verifier 保留端到端入口 verify_commands")
    checks.check(verifier.Simulator is redstone_sim.Simulator,
                 "适配层复用同一个 Simulator")


def main():
    tests = [test_instrument_map, test_volume_model, test_facade_exports]
    for test in tests:
        print(f"测试：{test.__name__}")
        test()
    print("\n全部通过")


if __name__ == "__main__":
    main()
