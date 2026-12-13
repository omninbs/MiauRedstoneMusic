"""红石元件索引：把分类后的方块表变成按坐标 O(1) 查询的运行时结构。

这里只负责「静态属性」（朝向、延迟、附着面、输出格）。逐 tick 变化的
输出电平由模拟器主循环维护，激活判定见 :mod:`.mechanics`。
"""

from collections import defaultdict

from .common import (FACING_VECTORS, NEIGHBORS, Coord, add, sides)


class ComponentIndex:
    """中继器 / 比较器 / 火把 / 铜灯 / 拉杆 / 侦测器的运行期索引。"""

    def __init__(self, parts: dict):
        self.repeaters = {}
        for position, block in parts["repeaters"].items():
            facing = FACING_VECTORS.get(block["props"].get("facing", "north"),
                                        (0, 0, 1))
            out = (-facing[0], -facing[1], -facing[2])
            self.repeaters[position] = {
                "out": False,
                "delay": int(block["props"].get("delay", 1) or 1),
                "facing": facing,
                "back": add(position, (-out[0], -out[1], -out[2])),
                "front": add(position, out),
                "below": (position[0], position[1] - 1, position[2]),
                "dir": out,
            }

        self.comparators = {}
        for position, block in parts["comparators"].items():
            facing = FACING_VECTORS.get(block["props"].get("facing", "north"),
                                        (0, 0, 1))
            out = (-facing[0], -facing[1], -facing[2])
            self.comparators[position] = {
                "out": 0,
                "mode": block["props"].get("mode", "compare"),
                "back": add(position, facing),
                "far": add(position, (facing[0] * 2, facing[1] * 2, facing[2] * 2)),
                "front": add(position, (-facing[0], -facing[1], -facing[2])),
                "below": (position[0], position[1] - 1, position[2]),
                "sides": [add(position, side) for side in sides(facing)],
                "dir": out,
            }

        self.torches = {}
        for position, block in parts["torches"].items():
            block_id = block["id"]
            facing = block["props"].get("facing")
            if block_id == "redstone_wall_torch" and facing:
                vector = FACING_VECTORS.get(facing, (0, 0, 1))
                # facing 是火把朝向，附着方块在反方向
                attach = (position[0] - vector[0], position[1] - vector[1],
                          position[2] - vector[2])
            else:
                attach = (position[0], position[1] - 1, position[2])
            self.torches[position] = {
                "lit": block["props"].get("lit", "true") == "true",
                "attach": attach,
            }

        self.bulbs = {}
        for position, block in parts["bulbs"].items():
            self.bulbs[position] = {
                "lit": block["props"].get("lit", "false") == "true",
                "prev": False,
            }

        self.levers = {}
        for position, block in parts["levers"].items():
            props = block["props"]
            face = props.get("face", "floor")
            facing = FACING_VECTORS.get(props.get("facing", "north"),
                                        (0, 0, 1))
            if face == "ceiling":
                attach = (position[0], position[1] + 1, position[2])
            elif face == "wall":
                # facing 是拉杆/按钮朝向，附着方块在反方向
                attach = (position[0] - facing[0], position[1] - facing[1],
                          position[2] - facing[2])
            else:
                attach = (position[0], position[1] - 1, position[2])
            self.levers[position] = {
                "on": props.get("powered", "false") == "true",
                "attach": attach,
                "face": face,
                # 按钮与拉杆共用索引；按钮需要按方块类型决定保持时长。
                "id": block["id"],
            }

        self.observers = {}
        for position, block in parts["observers"].items():
            facing = FACING_VECTORS.get(block["props"].get("facing", "north"),
                                        (0, 0, 1))
            out = (-facing[0], -facing[1], -facing[2])
            self.observers[position] = {
                "facing": facing,
                "out": out,
                "target": add(position, facing),
                "front": add(position, out),
            }

        # 红石灯 / 活塞 / 发射器 / 门 / 铁轨 / TNT 等机械元件
        self.mechanicals = {}
        for position, block in (parts.get("mechanicals") or {}).items():
            facing_name = block["props"].get("facing", "north")
            self.mechanicals[position] = {
                "id": block["id"],
                "props": block["props"],
                "facing": FACING_VECTORS.get(facing_name, (0, 0, 1)),
                "facing_name": facing_name,
            }

        # 门是两格高：上/下两半共享开关状态。记录配对，模拟器在
        # 判定激活时取两半的并集。
        self.door_pairs = {}
        for position, info in self.mechanicals.items():
            if not info["id"].endswith("_door"):
                continue
            for delta in ((0, 1, 0), (0, -1, 0)):
                other_pos = add(position, delta)
                other = self.mechanicals.get(other_pos)
                if other is None or other["id"] != info["id"]:
                    continue
                if other["props"].get("half") == info["props"].get("half"):
                    continue
                self.door_pairs[position] = other_pos
                break

        # 输出格 → 元件，供 O(1) 查询
        self.rep_front = defaultdict(list)
        for position, info in self.repeaters.items():
            self.rep_front[info["front"]].append(position)
        self.comp_front = defaultdict(list)
        for position, info in self.comparators.items():
            self.comp_front[info["front"]].append(position)

        self.torch_above = defaultdict(list)
        self.torch_around = defaultdict(list)
        for position, info in self.torches.items():
            self.torch_above[(position[0], position[1] + 1, position[2])].append(position)
            for delta in NEIGHBORS:
                neighbor = add(position, delta)
                if neighbor != info["attach"]:
                    self.torch_around[neighbor].append(position)
