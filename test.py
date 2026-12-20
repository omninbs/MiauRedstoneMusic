from collections import Counter
from pathlib import Path

from miaunoteblock.fractal.nbs import pynbs
from miaunoteblock.fractal.logic.phrase_tree import decompose
from miaunoteblock.fractal.logic.tree_select import compile_forest
from miaunoteblock.fractal.render import save_schem

song = Path(r"C:\Users\MSI\Desktop\Big制作\Nbs\圣诞快乐劳伦斯先生.nbs")
out = Path(r"D:\MC游戏目录\MC\versions\26.2红石音乐\config\worldedit\schematics\tree.schem")
raw = pynbs.read(str(song))
score = Counter((n.tick, n.instrument, n.key) for n in raw.notes)
length = max(max(score)[0] + 1, raw.header.song_length)

tree = decompose(score, length, depth=1, siblings=2)

best = None
for width in range(36, 67, 2):
    for layout in ("compact", "conveyor"):
        try:
            w, m = compile_forest(tree, width=width, layout=layout)
        except ValueError:
            continue

        if m["size"][2] >= 126:
            continue

        key = (
            m["size"][0] * m["size"][1] * m["size"][2] + 8 * len(w),
            len(w),
        )
        if best is None or key < best[0]:
            best = (key, w, m)

if best is None:
    raise SystemExit("没有满足听距/宽度约束的布局")

_, w, m = best
save_schem(w, str(out))

print("输出:", out)
print("尺寸:", m["size"])
print("最远听距:", m["radius"])
print("拉杆:", m["lever"])
print("建议刻速: /tick rate", raw.header.tempo * 2)