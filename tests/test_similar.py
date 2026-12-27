"""重复 / 相似片段检测的回归测试（脚本式，与 test_curve_volume.py 一致）。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from miaunoteblock.fractal.logic.similar import (  # noqa: E402
    analyze_similar, coverage, discover_candidate_window, find_exact_segments,
    find_similar_segments, find_variable_segments, song_columns)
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


def test_exact_repeat() -> None:
    print("测试 1：完全相同两段 → 精确重复")
    notes = []
    for t in range(16):
        notes.append(NotePoint(tick=t, instrument=0, key=33 + t))
        notes.append(NotePoint(tick=32 + t, instrument=0, key=33 + t))
    columns = song_columns(make_song(notes))
    segments = find_exact_segments(columns, min_len=6)
    hit = [s for s in segments if s.start_a == 0 and s.start_b == 32]
    check(bool(hit), "应检出 (0, 32) 的精确重复")
    check(hit[0].length == 16, f"长度应为 16，实际 {hit[0].length}")
    check(hit[0].similarity == 1.0, "精确重复相似度应为 1")
    check(hit[0].kind == "repeat", "非重叠段应标记 repeat")


def test_similar_segment() -> None:
    print("测试 2：一段只有 1 tick 不同 → 相似段")
    notes = []
    for t in range(16):
        notes.append(NotePoint(tick=t, instrument=0, key=33 + t))
    for t in range(16):
        key = 33 + t if t != 7 else 60
        notes.append(NotePoint(tick=64 + t, instrument=0, key=key))
    columns = song_columns(make_song(notes))
    exact = find_exact_segments(columns, min_len=6)
    similar = find_similar_segments(columns, min_len=6, tolerance=0.25,
                                    exclude=exact)
    hit = [s for s in similar if s.start_a == 0 and s.start_b == 64]
    check(bool(hit), "应检出 (0, 64) 的相似段")
    check(abs(hit[0].length - 16) <= 1, f"长度应≈16，实际 {hit[0].length}")
    check(0.8 <= hit[0].similarity < 1.0,
          f"相似度应在 0.8–1 之间，实际 {hit[0].similarity}")


def test_variable_length_segment() -> None:
    print("测试 3：任意起点、长度不同 → 可变长度相似段")
    notes = []
    for t in range(12):
        notes.append(NotePoint(tick=3+t, instrument=0, key=33+(t % 5)))
    for t in range(8):
        notes.append(NotePoint(tick=40+t, instrument=0, key=33+(t % 5)))
    notes.extend([NotePoint(tick=48, instrument=0, key=45),
                  NotePoint(tick=49, instrument=0, key=46)])
    columns = song_columns(make_song(notes))
    segments = find_variable_segments(columns, min_len=6, max_tail=4)
    hit = [s for s in segments if s.start_a == 3 and s.start_b == 40]
    check(bool(hit), "应允许不同起点的可变长度相似段")
    check(hit[0].len_a != hit[0].len_b, "两侧有效长度应不同")
    check(hit[0].empty_branch_ticks > 0, "短侧应带空分支尾长")


def test_sustain_overlap() -> None:
    print("测试 3：每 2 tick 重复的持续音 → overlap")
    notes = [NotePoint(tick=t, instrument=0, key=33) for t in range(0, 20, 2)]
    columns = song_columns(make_song(notes))
    segments = find_exact_segments(columns, min_len=4)
    overlap = [s for s in segments if s.kind == "overlap"]
    check(bool(overlap), "持续音应被标记为 overlap")
    check(all(s.distance < s.length for s in overlap), "overlap 段必须满足 d < length")


def test_no_repeat() -> None:
    print("测试 4：无重复 → 空结果")
    notes = [NotePoint(tick=t, instrument=0, key=33 + t) for t in range(20)]
    columns = song_columns(make_song(notes))
    check(find_exact_segments(columns, min_len=4) == [], "不应有精确重复")
    similar = find_similar_segments(columns, min_len=6, tolerance=0.05)
    check(similar == [], "低容差下不应有相似段")


def test_coverage() -> None:
    print("测试 5：覆盖率只统计被复用的一侧且不重叠")
    notes = []
    for t in range(10):
        notes.append(NotePoint(tick=t, instrument=0, key=33 + t))
        notes.append(NotePoint(tick=20 + t, instrument=0, key=33 + t))
    song = make_song(notes)
    report = analyze_similar(song, min_len=4)
    cov = report["total_coverage"]
    check(cov["covered_ticks"] == 10, f"应覆盖 10 tick，实际 {cov['covered_ticks']}")
    check(cov["covered_notes"] == 10, f"应覆盖 10 音，实际 {cov['covered_notes']}")
    check(0 < cov["tick_ratio"] <= 1, "覆盖率应在 (0,1] 内")


def test_candidate_window_unequal_lengths() -> None:
    print("测试 6：任意起点、不同长度 → 共享窗口 + 可变尾部/空分支")
    columns = [
        ((9,),), ((8,),), ((1,),), ((2,),), ((3,),), ((4,),), ((7,),),
        (), (), (),
        ((6,),), ((1,),), ((2,),), ((3,),), ((4,),),
    ]
    candidate = discover_candidate_window(columns, 0, 7, 10, 5, min_shared=4)
    check(candidate is not None, "应发现共享窗口")
    check(candidate["shared"] == {
        "start_a": 2, "start_b": 11, "offset_a": 2, "offset_b": 1, "length": 4,
    }, f"共享窗口错误：{candidate['shared']}")
    check(candidate["prefix_a"]["length"] == 2 and candidate["prefix_b"]["length"] == 1,
          "应保留两侧不同长度前缀")
    check(candidate["tail_a"]["length"] == 1 and not candidate["tail_a"]["empty"],
          "A 应保留 1 tick 可变尾部")
    check(candidate["tail_b"]["length"] == 0 and candidate["tail_b"]["empty"],
          "B 应显式表示空尾分支")


def main() -> int:
    for case in (test_exact_repeat, test_similar_segment, test_sustain_overlap,
                 test_no_repeat, test_coverage, test_candidate_window_unequal_lengths):
        case()
    print(f"全部测试通过（{PASSED} 条断言）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
