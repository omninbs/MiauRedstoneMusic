# 生成模式插件与中央调度

## 目录

```
miaunoteblock/fractal/
  dispatch.py               # 中央调度：generate(song, layout, options)
  generators/
    __init__.py             # 注册表 GENERATORS / get_generator / generator_names
    base.py                 # Generator 协议 + GenerationResult
    copper.py               # 铜灯模式（当前唯一注册的模式）
  nbs.py                    # NBS 读取与重采样
  tec.py                    # TEC 分解
  controller.py             # 铜灯控制器与播放头
  tap.py                    # 抽头延迟线（chain + bus）
  copper_head.py            # 铜灯抽象头世界生成
  compacted.py / compact.py / bamboo.py  # 内部 compact 组件（铜灯残余使用）
  render.py                 # world → .schem
```

## 中央调度

```python
from miaunoteblock.fractal import generate
result = generate(song, layout="copper", options={"per_tick": 3})
# result.world / result.launch
```

或直接：

```bash
python -m miaunoteblock.fractal 歌曲.nbs --layout copper
```

## 新增模式

1. 在 `generators/` 新建模块，实现 `build(song, options) -> GenerationResult`；
2. 在 `generators/__init__.py` 的 `GENERATORS` 元组里登记；
3. CLI 的 `--layout` 自动出现该模式，调度层不需要改。

当前只注册铜灯模式；`linear.py` 等非铜灯模式已移除，`compact`/`bamboo`/
`tap` 仅作为铜灯模式的内部组件保留。
