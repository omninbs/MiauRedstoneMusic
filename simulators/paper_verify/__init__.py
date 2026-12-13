"""Paper 红石验证：用真实服务端回放结构，并按 NBS 逐 tick 比对音符。

分两层（与用户的“简单验证 / 红石验证”对应）：

* ``redstone_sim``：纯 Python 快速预检；
* ``paper_verify``：Paper 服务端真值回放（本包）。

用法见 :mod:`paper_verify.driver`。
"""

__all__ = ["oracle", "structure", "driver"]
