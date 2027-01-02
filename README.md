# MiauRedstoneMusic

把 Note Block Studio 的 `.nbs` 乐谱做成 Minecraft Java 版 1.21.11 里的红石音乐。你可以在浏览器里给音轨分组、摆放音符盒，预览满意后导出 `.schem`，再用支持这个格式的工具把结构贴进游戏。

第一次用，先[打开网页工作台](#安装和启动)。想试试让两段副歌共用一组音符盒，可以看看[逻辑红石音乐](#lr)。

## 安装和启动

先装好 Python 3。Windows 下打开 PowerShell，运行下面的命令。如果已经下载了项目，直接在项目文件夹里从安装依赖那一步开始。

```powershell
git clone https://github.com/omninbs/MiauRedstoneMusic.git
cd MiauRedstoneMusic
python -m pip install pynbs mcschematic
python -m miaunoteblock
```

浏览器会自动打开工作台。用完后回到终端按 `Ctrl+C` 退出。下次在项目目录运行 `python -m miaunoteblock` 就行，Windows 下也可以双击 `pm.bat`。

1. 在「歌曲」里选一个有音符的 `.nbs` 文件，或者粘贴文件路径。
2. 在「音轨」里按乐器自动分组，再选哪些音轨需要立体声。立体声会把同一轨复制一份，左右对称摆放。
3. 在「排版」里选好形状。第一次可以先用平铺，在「方块」里保留默认的橡木木板和白色羊毛。
4. 在「预览」里转动视角，看看各组的位置。要挪动某一组，就到「编辑」里拖它的起点，每次移动一格。
5. 在「导出」里确认设置，保存 `.schem` 文件。

工作台按歌曲的完整路径保存设置。下次打开同一路径，分组和排版都会保留。移动或重命名歌曲后，程序会把它当成另一首歌。想恢复默认设置，可以删除 `configs/` 里对应的 JSON 文件。

<details>
<summary>启动参数</summary>

参数加在 `python -m miaunoteblock` 后面，例如 `python -m miaunoteblock --port 8080`。

| 参数 | 用途 |
| --- | --- |
| `--port <端口>` | 指定端口，默认自动选择 |
| `--mc-assets <路径>` | 指定 Minecraft 的 assets 目录，供预览读取方块纹理 |
| `--no-browser` | 启动工作台时不自动打开浏览器 |
| `--console` | 使用原来的终端菜单 |

</details>

## 排版和音量

平铺会把各组排成直线。想站在中间听，可以让音轨围成圆形或方形，也可以只围半圈。组数多时，选嵌套圆或嵌套方就能排成好几圈。

两段音之间如果空了 4 tick，默认会用一个调到 4 档的中继器。切到「均匀」模式就会摆四个 1 档的中继器。两种摆法停顿一样长，合并后更省地方。

### 曲线音量和矿车跟随

音符盒离你越远，听起来就越轻。曲线排版利用这一点，让响的音靠近中间的走廊，轻的音往外摆。按下「启动」，隐形矿车会带你沿走廊跟着音乐走。想从头再听一遍，先按「清除」复位。

普通音轨在走廊两侧各放一个音符盒。主音轨放在头顶或脚下，始终按满音量处理。如果想保留旋律的强弱变化，就别把这条轨设为主音轨。

相邻两个 tick的音量差太大时，红石线可能够不到下一处。生成器会提示并平滑这段变化。曲线排版的位置由音量决定，暂时不能手动拖动，也不支持歌词和粒子特效。

<a id="lr"></a>

## 逻辑红石音乐（LR）

假设一首歌的副歌唱了两遍，只有最后一个音不同。前面相同的音符盒可以摆一份，第二遍再触发一次。到了结尾，用铜灯记住现在是第几遍，让信号轮流走两条路（交替分支，[`AlternatingBank`](miaunoteblock/fractal/logic/alternating_bank.py)），就能分别奏出两个尾音。

**LR 生成器还在开发中。** 多接一段回路也要占地方，重复的部分太短，可能还没省下几个音符盒，就多用了一排中继器。用下面的密排命令可以试跑整首歌，实际能复用多少要看乐谱。找不到合适的重复段时，生成器会尝试直接布线（`dense-compact`）。

```powershell
python -m miaunoteblock.fractal "歌曲.nbs" --layout dense --out "Dense.schem"
```

密排目前支持乐器编号 0–15、音高 33–57。只想看尺寸和听音距离，可以把 `--out "Dense.schem"` 换成 `--no-save --json`。最远的音符盒离听音位置达到 46 格时，默认不保存。加上 `--force` 可以保存超出范围的结构，但站在原地可能听不清远处的音。

<details>
<summary>LR 电路设计和游戏内测试记录</summary>

- [公共音分配、嵌套调用与四曲实体复用验收](docs/LR_MOTIF.md)
- [共用延音环、多并列与活塞遮挡实测](docs/LR_SUSTAIN.md)
- [自动 LR 活塞分支、普通活塞头与四曲验收](docs/LR_SHUTTER.md)
- [Gray 地址驱动的同拍活塞遮挡与末端延时优化](docs/LR_GRAY_SHUTTER.md)
- [Gray 分岔双音延音复用与共享等待实测](docs/LR_FORK_SUSTAIN.md)
- [延音与等待的联合选择、玻璃折返和四曲验收](docs/LR_JOINT_LAYOUT.md)
- [线性密堆、14 音传送带与四向折返验收](docs/LR_LINEAR_BELT.md)
- [铜灯时钟三路输出、细调与四曲断线验收](docs/LR_QUARTER.md)
- [共用铜灯时钟、粗细延迟与双路断线验收](docs/LR_CLOCKWORK.md)
- [跨地址时钟、Gray 公共条件分叉与四曲验收](docs/LR_FANOUT.md)
- [相似片段改接实体分支、Gray 条件级联与四曲验收](docs/LR_CASCADE.md)
- [公共音换线、Gray 读头共用与四曲验收](docs/LR_BUS.md)
- [相似片段公共音布线、Gray 地址程序与四曲验收](docs/LR_PROGRAM.md)
- [铜灯延迟后分支、公共音重排与四曲验收](docs/LR_PULSE.md)
- [三轨共线与 Gray 短轨分配 · 四曲 Paper 验收和换谱对照](docs/LR_RAISED.md)
- [跨层共线、Gray 分支收束和四曲迭代对照](docs/LR_FORK.md)
- [上版公共音复用与 Gray 地址](docs/LR_GRAY.md)
- [联合复用与铜灯延迟](docs/LR_JOINT.md)
- [分层布局](docs/LR_REPACK.md)
- [历史回归](docs/LR_CONTENT.md)

</details>

## 歌词和粒子特效

想让歌词逐字出现，或让弹力球跟着音符跳动，需要在客户端和服务端安装 MiauParticleEffects。游戏环境用 Java 21、Fabric Loader 0.16.0 或更高版本，以及对应 Minecraft 1.21.11 的 Fabric API。

用 `python -m miaunoteblock --console` 打开终端菜单。

- 在 `[5] → [1]` 导入歌词编辑器导出的 JSON。每个字占一条记录，空格也算，`duration` 至少为 1。
- 在 `[5] → [3]` 调整字幕。默认每句最多 18 个字，遇到超过 4 tick 的长音就从下一个字另起一句。如果字幕出得太早，可以把默认的 4 tick 提前量调小。
- 在 `[6]` 选择哪些音轨显示弹力球。

导出时，程序会把命令写进结构里的命令方块。更多设置见 [MiauParticleEffects 命令说明](mpe_docs.md)。

## 反馈和贡献

如果生成后有漏音、错拍或方块重叠，请在 Issue 里写上排版方式、生成参数和出问题的位置。能用几小节复现的话，附上自己编写的短谱就很方便排查。提交 PR 时请说明改动和测试方法，避免提交密钥、生成文件或未经授权的曲谱。

项目使用 `pynbs` 读取乐谱，用 `mcschematic` 保存结构。约 70% 的代码由 AI 协助编写。项目采用 [Apache License 2.0](LICENSE)。
