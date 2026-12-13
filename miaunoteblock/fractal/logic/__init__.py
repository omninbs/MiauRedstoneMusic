"""逻辑红石音乐：把 NBS 片段编译成铜灯分支/并列/Loop 结构。

本包只做「决策 → 方块」这一层，所有模板都来自 ``docs/schem/LR*.schem``
的实测结构（见 ``docs/logic-plan.md``）：

* :mod:`patterns` —— 分支、空分支、并列 2/3 音、伪延音 Loop 的方块模板；
* :mod:`analyze`  —— 周期 / 变体 / 差异分析（后续）；
* :mod:`optimize` —— 变体前缀树上的精确 DP（后续）；
* :mod:`similar`  —— 重复 / 相似片段检测与复用覆盖统计（复用路线第一步）；
* :mod:`lr_fit`   —— 找出可被 LR 模板完整利用的片段 + 输出优化后 NBS；
* :mod:`build`    —— 把方案铺成世界并交给验证器（后续）。
"""

from .assemble import assemble
from .layered_z import build_layered_z
from .layers import bounds as layer_bounds
from .layers import build_layered, muted_notes
from .patterns import LoopKind, build_branch, build_loop, note_column
from .templates import (LR, available, build_structure, get as get_template,
                        place)
from .lr_fit import (analyze_lr, compare_lr_segments, find_branch_plans, find_loop_runs,
                     find_similar_branch_plans, optimize_song, replay_lr)
from .similar import (Segment, analyze_similar, find_exact_segments,
                      find_similar_segments, song_columns)

__all__ = ["LR", "LoopKind", "Segment", "analyze_lr", "assemble",
           "available", "build_layered", "build_layered_z",
           "build_structure", "compare_lr_segments",
           "get_template", "layer_bounds", "muted_notes", "place", "analyze_similar",
           "build_branch", "build_loop", "find_branch_plans",
           "find_exact_segments", "find_loop_runs",
           "find_similar_branch_plans", "find_similar_segments",
           "note_column", "optimize_song", "replay_lr", "song_columns"]
