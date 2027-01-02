# 项目最高规则

本文件适用于整个仓库。

## 项目总目标与推进原则

- 当前项目的总目标是使用 LR 逻辑或多重 LR 逻辑组合、铜灯调度、铜灯编码、延迟器等结构，结合相似片段和重复片段的分解，减少结构体积、材料成本和实际音符盒方块数量，提高结构密度。按下方验收口径，空气与非空气方块的比值越低，结构越紧凑。
- 始终围绕这一总目标推进任务，不得随意更改总目标。
- 遇到难以快速解决的问题时，应停下来询问用户的建议，同时说明遇到的困难和自己认为正确的推进方向。

## 每轮迭代的交付与验收

- 每轮完成任务后，逐个样本报告实际生成结构的包围盒（X × Y × Z）、体积、非空气方块总数、音符盒数量、中继器数量、空气方块数量和密度（空气方块数 ÷ 非空气方块总数）。体积按含边界的包围盒计算，空气方块数为体积减非空气方块数。多样本还要汇总可相加的数量，合计密度按总数计算。
- 与上一次迭代的相同样本、相同口径逐项对照，包括包围盒各轴。给出上次值、本次值、绝对增减、相对变化百分比。注明基线来源和验证状态。上次值为零时说明变化情况，无法计算的比值或缺少基线时如实标注。未生成或未验证的结果不得冒充实测数据。
- 同时列出已完成和仍未完成的任务，明确部分完成的范围、验证结果和已知限制。
- 遇到疑惑或影响结果的歧义可以询问用户。避免死循环和无意义的重复工作，尝试无进展时应检查原因、调整方法或说明阻塞点。

<!-- CODEGRAPH_START -->
## CodeGraph

In repositories indexed by CodeGraph (a `.codegraph/` directory exists at the repo root), reach for it BEFORE grep/find or reading files when you need to understand or locate code:

- **MCP tool** (when available): `codegraph_explore` answers most code questions in one call — the relevant symbols' verbatim source plus the call paths between them, including dynamic-dispatch hops grep can't follow. Name a file or symbol in the query to read its current line-numbered source. If it's listed but deferred, load it by name via tool search.
- **Shell** (always works): `codegraph explore "<symbol names or question>"` prints the same output.

If there is no `.codegraph/` directory, skip CodeGraph entirely — indexing is the user's decision.
<!-- CODEGRAPH_END -->
