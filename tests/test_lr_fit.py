"""LR 可利用片段检测 + 优化 NBS 输出的回归测试。"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from miaunoteblock.fractal.logic.lr_fit import (  # noqa: E402
    LOOP_MIN_NOTES, analyze_lr, find_branch_plans, find_loop_runs,
    find_similar_branch_plans, loop_capacity, loop_plan_for, optimize_song)
from miaunoteblock.fractal.nbs import NotePoint, Song  # noqa: E402

PASSED = 0


def check(condition: bool, message: str) -> None:
    global PASSED
    if not condition:
        raise AssertionError(message)
    PASSED += 1


def make_song(notes) -> Song:
    return Song(path="<memory>", tempo=10.0, length=0, loop=False,
                notes=list(notes))


def test_loop_notes() -> None:
    print("测试 1：Loop 按「连续音长度 + 实测表」判定")
    # 连续 10 tick → 11gt 的 (4,4)，不做扩展
    dense = [NotePoint(tick=t, instrument=0, key=40) for t in range(10)]
    runs = find_loop_runs(make_song(dense))
    check(len(runs) == 1, f"应检出 1 段，实际 {len(runs)}")
    check(runs[0].notes == 10, f"环音数应为 10，实际 {runs[0].notes}")
    check(runs[0].template == "LR-Loop-11gt", "10 音应走 11gt 版")
    check(list(runs[0].delays) == [4, 4], "10 音对应 (4,4)")
    check(runs[0].extra_pairs == 0, "10 音不需要扩展")
    check(runs[0].saved_notes == 9, "10 音应省 9 个音符盒")
    # 连续 7 tick → 14gt 的 (1,1)
    seven = [NotePoint(tick=t, instrument=0, key=41) for t in range(7)]
    run7 = find_loop_runs(make_song(seven))
    check(run7 and run7[0].template == "LR-Loop-14gt", "7 音应走 14gt 版")
    # 连续 5 tick：没有模板能精确覆盖
    five = [NotePoint(tick=t, instrument=0, key=42) for t in range(5)]
    check(find_loop_runs(make_song(five)) == [], "5 音不应检出")
    # 间隔重复（每 7 tick 一个音）不是 Loop
    spaced = [NotePoint(tick=7 * t, instrument=0, key=43) for t in range(5)]
    check(find_loop_runs(make_song(spaced)) == [], "间隔重复不应检出")
    # 可覆盖长度表
    caps = [item["notes"] for item in loop_capacity(16)]
    check(caps[:7] == [4, 6, 7, 8, 9, 10, 11], f"容量表异常：{caps[:7]}")
    check(loop_plan_for(5) is None, "5 音应返回 None")
    check(loop_plan_for(14)[3] == 1, "14 音应需要 1 对扩展")


def test_branch_plans() -> None:
    print("测试 3：共享前缀 + 两个不同尾部 → LR1 分支")
    notes = []
    for t in range(8):
        notes.append(NotePoint(tick=t, instrument=0, key=33 + t))
        notes.append(NotePoint(tick=40 + t, instrument=0, key=33 + t))
    notes.append(NotePoint(tick=8, instrument=0, key=60))
    notes.append(NotePoint(tick=48, instrument=0, key=62))
    plans = find_branch_plans(make_song(notes), min_prefix=8)
    check(len(plans) == 1, f"应检出 1 个分支，实际 {len(plans)}")
    check(plans[0].prefix_length == 8, "前缀长度应为 8")
    check(plans[0].saved_notes == 8, "共享前缀 8 音应被省掉")
    check(plans[0].report()["template"] == "LR1", "模板应标记 LR1")


def test_no_fit() -> None:
    print("测试 4：无重复 → 无可利用片段")
    notes = [NotePoint(tick=t * 3, instrument=0, key=33 + t) for t in range(12)]
    report = analyze_lr(make_song(notes), min_loop=3, min_prefix=4)
    check(report["loop_runs"] == 0, "间隔 3 tick 不应算 Loop")
    check(report["branch_plans"] == 0, "不应有分支")
    check(report["saved_notes"] == 0, "节省应为 0")


def test_optimize_outputs(tmp: str) -> None:
    print("测试 5：优化 NBS 可读回且音符数按 Loop 减少")
    import pynbs
    source = os.path.join(tmp, "song.nbs")
    out = pynbs.new_file(song_name="probe", song_author="t", tempo=10.0)
    rows = [(20 + t, 45) for t in range(10)]
    rows += [(t, 33 + t) for t in range(8)]
    rows += [(60 + t, 33 + t) for t in range(8)]
    # 分支检测要求两侧「尾部有内容且不同」
    rows += [(8, 60), (68, 62)]
    # pynbs 写文件要求 note 按 tick 升序（tick 增量必须 >= 0）
    for tick, key in sorted(rows):
        out.notes.append(pynbs.Note(tick=tick, layer=0, instrument=0, key=key))
    out.save(source, version=5)
    report = optimize_song(source, out_dir=tmp, min_loop=3, min_prefix=8)
    check(os.path.exists(report["optimized_nbs"]), "优化 NBS 应存在")
    check(os.path.exists(report["decompose_json"]), "分解 JSON 应存在")
    back = pynbs.read(report["optimized_nbs"])
    check(len(back.notes) == report["written_notes"], "读回音符数应一致")
    check(len(back.notes) == report["notes"] - report["saved_notes"],
          "减少量应等于 Loop + 分支折叠数")
    check(report["loop_runs"] >= 1, "应检出至少一个 Loop 段")
    check(report["branch_plans"] >= 1, "应检出至少一个分支")


def test_similar_branch() -> None:
    print("测试 6：相似段（1 tick 不同）→ LR1-similar 分支")
    notes = []
    for t in range(12):
        notes.append(NotePoint(tick=t, instrument=0, key=33 + t))
    for t in range(12):
        key = 33 + t if t != 6 else 70
        notes.append(NotePoint(tick=100 + t, instrument=0, key=key))
    plans = find_similar_branch_plans(make_song(notes), min_len=10,
                                      tolerance=0.25)
    hit = [p for p in plans if p.a_start == 0 and p.b_start == 100]
    check(bool(hit), "应检出相似分支 (0, 100)")
    check(hit[0].kind == "similar", "kind 应为 similar")
    check(hit[0].splits == 1, f"分歧数应为 1，实际 {hit[0].splits}")
    check(hit[0].shared_offsets and len(hit[0].shared_offsets) == 11,
          "共享 tick 应为 11")
    check(hit[0].net_blocks > 0, "净收益应为正（11×2 − 10）")
    report = analyze_lr(make_song(notes), min_loop=3, min_prefix=8,
                        min_similar=10)
    check(report["similar_branch_plans"] >= 1, "汇总里应计入相似分支")


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        test_loop_notes()
        test_branch_plans()
        test_no_fit()
        test_similar_branch()
        test_optimize_outputs(tmp)
    print(f"全部测试通过（{PASSED} 条断言）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
