# paper_verify —— Paper 服务端红石验证（真值层）

这是「红石验证」层：把结构交给真实 Paper 26.2 服务端回放，采集音符盒发声，
再按 NBS 逐 tick 比对。它与仓库里的 `redstone_sim`（「简单验证」层，纯 Python
快速预检）互补。

## 适用范围（重要）

Paper 只验证**红石逻辑**（音符盒是否按谱触发）。

**音量/矿车距离排版（curve 音量）不能用 Paper 验证**：它依赖矿车位置随时间的变化，
服务端里的矿车/位置没有统一性，Paper 回放无法复现。音量排版请使用 Python 模拟器
（`redstone_sim` / 主项目 verifier 的简单验证）。

## 用法

```bash
# 首次需要同意 Minecraft EULA
python -m paper_verify --schem docs/schem/song.schem \
    --origin 0,64,0 --launch 0,64,0 --nbs song.nbs --accept-eula

# 结构原点与方块坐标一致时（如 docs/schem/*.schem）
python -m paper_verify --schem docs/schem/sim_compact_regression.schem \
    --origin 0,0,0 --launch 0,64,0 --nbs song.nbs --accept-eula

# .litematic 同样支持
python -m paper_verify --litematic sample.litematic \
    --launch 0,64,3 --nbs song.nbs --accept-eula
```

常用参数：

| 参数 | 说明 |
| :-- | :-- |
| `--schem` / `--litematic` | 二选一，结构文件 |
| `--origin x,y,z` | 粘贴原点（默认 `0,64,0`） |
| `--launch x,y,z` | 启动红石块坐标，可重复；默认等于 `--origin` |
| `--nbs` | 用于比对的 NBS |
| `--max-ticks` | 回放 tick 数（默认按 NBS 长度 +200） |
| `--rebuild` | 重新编译插件 |
| `--json` | 输出 JSON 报告 |

比对规则：

* NBS 的 1 tick = 2 game tick（与生成器的“2 格/事件”一致）；
* **以实际回放的第一个音符对齐** NBS 的第一个音符，之后统一平移；
* 按 `(game tick, 乐器, 音高)` 多重集比较，输出匹配率、漏音、多音、错音；
* 位置不参与比较（同一首歌可有多种合法布局）。

### 只打印音符（没有 NBS 时）

```bash
python -m paper_verify --litematic sample.litematic --origin 0,0,0 \
    --interactive --no-reload --no-sprint --timeout 900 --accept-eula
```

不传 `--nbs` 时不做比对，回放结束后直接打印采集到的“声音”信息：

* 采集到的音符总数、起始/结束 tick；
* 每个被触发的音符盒坐标与触发次数；
* 逐音符的 `tick / 坐标 / 乐器 / 音高`。

## 最快启动做了什么

* `server.properties`：超平坦、`generate-structures=false`、关刷怪、视距 2、
  模拟距离 2、`max-tick-time=-1`、离线模式、端口 25566；
* `bukkit.yml`：`spawn-limits` 全 0、关闭自动保存；
* 世界缓存：首次生成 `verify` 世界后复用，后续启动约 3–5s；
* JVM：`-XX:+UseSerialGC -XX:TieredStopAtLevel=1 -Djava.awt.headless=true`；
* tick 加速：`ServerTickManager.requestGameToSprint(maxTicks+1)`，
  每个 tick 仍按正常顺序执行，红石行为不变；
* 空载无玩家、无实体、无网络连接。

## 回放流程

1. Python 侧解析结构，导出 `blocks.tsv`（坐标 + blockstate）与 `nbt.tsv`
   （方块实体 SNBT，已压缩引号外空白以适配 `data merge block`）；
2. 插件先 `physics=false` 批量放置，避免红石粉在同伴未就位时掉电；
3. 放置完成后对涉及区域做 **chunk unload/load**，让 MC 按“世界加载”语义
   重新调度红石粉/中继器（这是目前实测能让电路真正启动的方式）；
4. 在 `--launch` 坐标注入红石块（先清空再放置，保证产生方块更新）；
5. 逐 tick 采样音符盒的 `powered` 上升沿（Paper 26.2 的 `NotePlayEvent`
   在红石激活时不可靠，因此直接读方块状态）；
6. 达到 `--max-ticks` 后写 `result.json`（音符的 tick/坐标/乐器/音高）并停服。

## PoC 结果（2026-12-12）

用 `docs/schem/sim_compact_regression.schem` + 由 `redstone_sim` 回放生成的
NBS 做链路自检：

* 服务端启动约 9–13s，粘贴 3408 方块约 1.2s，采集 300 tick；
* 能采集到 49–57 个音符（清理调试代码后 49 个），说明音符采集与停服链路正常；
* 与 NBS 的匹配率低：NBS 期望乐器是 `BASS_DRUM`（Python 模拟器按“石质垫底”
  判定），Paper 实际是 `HARP`（真实垫底方块不是鼓类），时序也整体偏移。
  这正说明真值层能暴露 `redstone_sim` 的乐器/时序近似。

## 交互模式（用真实 26.2 客户端操作）

当自动化路径无法复现“打开拉杆 / 点击按钮”的启动时序时，可以直接起服务端，
用 26.2 客户端连上去手动操作：

```bash
python -m paper_verify --litematic sample.litematic --origin 0,0,0 \
    --interactive --no-reload --no-sprint \
    --nbs song.nbs --accept-eula --timeout 900
```

1. 服务端在 `localhost:25566` 启动（离线模式，任意用户名）；
2. 结构已粘贴在 `--origin` 处；
3. 用 26.2 客户端连接，手动打开拉杆 / 点击按钮；
4. 操作完成后在游戏内输入 `/verifystop`，插件导出 `result.json` 并停服；
5. 驱动自动按首音符对齐并与 NBS 比对。

## 已知限制

* 结构在服务端内的“启动语义”仍取决于粘贴方式；chunk 重载是目前实测有效的
  折中，但极端依赖更新顺序的结构可能仍与手动粘贴不同。
* NBS 比对需要真实的歌曲 NBS；用模拟器回放生成的 NBS 只能做链路自检，
  乐器映射会与真实世界不同。
* 单结构单次启动约 10s；批量验证需要排队或改为常驻服务端多任务模式。
* 需要 Java 25（Paper 26.2 的 class 版本）；插件用 ECJ 编译（JDK 25 自带
  javac 在部分代码上会崩溃）。
* 首次运行需 `--accept-eula`（等同写入 `eula=true`）。
