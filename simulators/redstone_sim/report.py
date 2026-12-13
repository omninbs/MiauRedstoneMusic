"""比对结果的文本报告（供命令行使用）。"""


def format_report(result: dict) -> str:
    stats = result["stats"]
    lines = [
        f"  歌曲 tick 数      : {stats['ticks']}",
        f"  逐 tick 完全一致  : {stats['matched_ticks']}/{stats['ticks']}",
        f"  模拟音符事件      : {stats['note_events']}（计划 {stats['planned_notes']}）",
        f"  左右声道音符      : 左 {stats['left_notes']} / 右 {stats['right_notes']}",
        f"  音量误差(单盒)    : 平均 {stats['volume_mean_error']:.4f}，最大 {stats['volume_max_error']:.4f}",
        f"  音量误差(左右叠加): 平均 {stats['heard_mean_error']:.4f}，最大 {stats['heard_max_error']:.4f}",
    ]
    crossing_text = ("无" if stats.get("stray_events", 0) == 0
                     else f"{stats['stray_events']} 个音符落在非计划位置（串线）")
    lines.append(f"  串线 / 误触发      : {crossing_text}")
    timbre_text = ("一致" if stats.get("timbre_ok") else
                   f"{stats['timbre_mismatch_ticks']} 个 tick 音色不符")
    lines.append(f"  音色复核          : {timbre_text}")
    pitch_text = ("一致" if stats.get("pitch_ok") else
                  f"{stats['pitch_mismatch_ticks']} 个 tick 音高不符")
    lines.append(f"  音高复核          : {pitch_text}")
    if stats.get("volume_shifted_notes"):
        lines.append(
            f"  音量平滑          : {stats['volume_shifted_notes']} 个音符为满足 15 格线路限制"
            f"调整了音量（最大 {stats['volume_shift_max'] * 100:.1f}%）")
    if stats.get("stray_ticks"):
        lines.append(f"  串线所在 tick     : {stats['stray_ticks'][:10]}")
    if stats["missing_ticks"]:
        lines.append(f"  有缺失的 tick     : {stats['missing_ticks'][:10]}")
    if stats["extra_ticks"]:
        lines.append(f"  有多余的 tick     : {stats['extra_ticks'][:10]}")
    lines.append(f"  结论              : {'通过' if stats['passed'] else '未通过'}")
    return "\n".join(lines)
