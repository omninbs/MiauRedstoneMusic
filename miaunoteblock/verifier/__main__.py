"""命令行入口：对任意 NBS 文件跑一次完整验证。

用法::

    python -m miaunoteblock.verifier 路径/歌曲.nbs
    python -m miaunoteblock.verifier 歌曲.nbs --master 0,1 --ticks 600
    python -m miaunoteblock.verifier 歌曲.nbs --no-sim --json

退出码：0 = 通过（无 error 级问题），1 = 发现问题，2 = 参数 / 运行错误。
"""

import argparse
import json
import sys

from .songcheck import verify_nbs


def _print_report(result: dict) -> None:
    song = result.get("song") or {}
    print("=" * 72)
    print(f"{song.get('path', '')}")
    print(f"  音符 {song.get('notes', 0)} · 音轨 {song.get('layers', 0)} · "
          f"共 {song.get('maxTick', 0)} tick · 验证 {result['ticks']} tick")
    stats = result.get("stats") or {}
    if result["simulated"]:
        print(f"  模拟         : {'完整回放' if stats else '未运行'}")
        print(f"  逐 tick 一致 : {stats.get('matched', 0)} / {stats.get('ticks', 0)}")
        print(f"  发声音符     : {stats.get('noteEvents', 0)} / {stats.get('plannedNotes', 0)}")
        print(f"  缺音 / 多音  : {stats.get('missingCount', 0)} / {stats.get('extraCount', 0)}")
        print(f"  串线误触发   : {stats.get('strayEvents', 0)}")
        print(f"  音色 / 音高  : {'一致' if stats.get('timbreOk') else '不符'} / "
              f"{'一致' if stats.get('pitchOk') else '不符'}")
        print(f"  声音量误差   : 平均见统计，最大 {stats.get('heardMaxError', 0) * 100:.2f}%")
        print(f"  平滑音符     : {stats.get('volumeShifted', 0)}"
              f"（最大 {stats.get('volumeShiftMax', 0) * 100:.1f}%）")
    else:
        print("  模拟         : 已跳过（--no-sim 或超出预算）")
    audits = result.get("audits") or {}
    print(f"  静态审计     : 遮蔽 {audits.get('muted', 0)} · 悬空 {audits.get('floating', 0)}"
          f" · 无源粉 {audits.get('unpowered', 0)} · 端点 {audits.get('dust_side', 0)}"
          f" · 串线 {audits.get('crossing', 0)}")
    print(f"  结构规模     : {audits.get('notes', 0)} 音符盒 · "
          f"{audits.get('repeaters', 0)} 中继器 · {audits.get('dust', 0)} 红石粉")
    for item in result.get("issues", []):
        mark = {"error": "✕", "warn": "!", "info": "·"}[item["level"]]
        print(f"  {mark} [{item['level']}] {item['title']}")
        print(f"      {item['detail']}")
        if item.get("advice"):
            print(f"      建议：{item['advice']}")
    print(f"  结论         : {'通过' if result['ok'] else '发现问题'}")
    print("=" * 72)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m miaunoteblock.verifier",
        description="对 NBS 文件跑一次完整的红石结构验证（生成 + 模拟 + 审计）")
    parser.add_argument("song", help="NBS 文件路径")
    parser.add_argument("--ticks", type=int, default=None,
                        help="只验证前 N 个歌曲 tick（默认整首）")
    parser.add_argument("--master", default=None,
                        help="主音轨原始 id，逗号分隔，例如 0,1")
    parser.add_argument("--no-sim", action="store_true",
                        help="只做静态审计，不跑逐 tick 模拟")
    parser.add_argument("--trim", type=float, nargs="?", const=1.0, default=None,
                        metavar="秒",
                        help="启用静音裁剪，可附带阈值秒数（默认 1.0）")
    parser.add_argument("--dual", action="store_true",
                        help="启用双轨音量控制")
    parser.add_argument("--groups", default=None,
                        help="音轨分组，分号分隔，例如 0,1;2,3")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args(argv)

    master = None
    if args.master:
        try:
            master = [int(part) for part in args.master.split(",") if part.strip()]
        except ValueError:
            print("--master 必须是逗号分隔的整数", file=sys.stderr)
            return 2

    groups = None
    if args.groups:
        try:
            groups = [[int(part) for part in chunk.split(",") if part.strip()]
                      for chunk in args.groups.split(";") if chunk.strip()]
        except ValueError:
            print("--groups 必须是 '0,1;2,3' 形式", file=sys.stderr)
            return 2

    config = {}
    if args.trim is not None:
        config["curve_trim_silent"] = True
        config["curve_trim_seconds"] = float(args.trim)
    if args.dual:
        config["curve_dual_track"] = True

    try:
        result = verify_nbs(args.song, config=config or None,
                            max_tick=args.ticks,
                            master_layers=master, groups=groups,
                            simulate=not args.no_sim)
    except Exception as exc:  # noqa: BLE001 - CLI 需要把异常转成退出码
        print(f"验证失败：{exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        _print_report(result)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
