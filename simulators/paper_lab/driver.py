"""Paper 红石验证驱动：把结构交给真实服务端回放，并按 NBS 逐 tick 比对。

用法::

    python -m simulators.paper_lab --schem docs/schem/skill_chain_test.schem \
        --launch 0,64,0 --nbs song.nbs --accept-eula

    python -m simulators.paper_lab --litematic sample.litematic \
        --launch 0,64,3 --nbs song.nbs --max-ticks 3000

流程：

1. 解析结构（复用 ``redstone_sim.blocks``），导出 ``blocks.tsv`` / ``nbt.tsv``；
2. 准备 Paper 服务端目录（``paper_verify/server``），写 ``task.txt``；
3. 启动 JVM（超平坦世界、关闭无关生成），插件粘贴 → 注入 → 采集 → 停服；
4. 读 ``result.json``，用 NBS 预言机按首音符对齐后比对。
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import List, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CACHE = ROOT.parent / "cache" / "paper_verify"
SERVER = CACHE / "server"
PLUGIN_DIR = SERVER / "plugins" / "PaperVerify"
# Paper 只加载 plugins/*.jar；plugins/PaperVerify/ 是插件的 getDataFolder()，
# 把 jar 打进数据目录会导致服务端永远跑旧的 jar（此前的诊断日志全部失效）。
PLUGIN_JAR = SERVER / "plugins" / "PaperVerify.jar"
TOOLS = CACHE / ".tools"

PAPER_VERSION = "26.2"
ECJ_VERSION = "3.47.0"
ECJ_URL = ("https://repo1.maven.org/maven2/org/eclipse/jdt/ecj/"
           f"{ECJ_VERSION}/ecj-{ECJ_VERSION}.jar")
FILL_API = f"https://fill.papermc.io/v3/projects/paper/versions/{PAPER_VERSION}/builds"
USER_AGENT = "MiauRedstoneMusic-paper-verify/0.1 (local tool)"

SERVER_PROPERTIES = """\
level-name=verify
level-type=minecraft\\:flat
generate-structures=false
spawn-protection=0
max-players={max_players}
online-mode=false
allow-nether=false
allow-flight=true
view-distance={view_distance}
simulation-distance={simulation_distance}
sync-chunk-writes=false
max-tick-time=-1
spawn-monsters=false
spawn-animals=false
spawn-npcs=false
enable-command-block=true
enable-status={enable_status}
motd={motd}
server-port=25566
gamemode=creative
force-gamemode=true
enforce-secure-profile=false
white-list=false
"""

BUKKIT_YML = """\
spawn-limits:
  monsters: 0
  animals: 0
  water-animals: 0
  water-ambient: 0
  water-underground-creature: 0
  axolotls: 0
  ambient: 0
chunk-gc:
  period-in-ticks: 600
ticks-per:
  autosave: 0
"""

JVM_FLAGS = [
    "-Xms512M", "-Xmx1G",
    "-XX:+UseSerialGC",
    "-XX:TieredStopAtLevel=1",
    "-Djava.awt.headless=true",
]


def _http_json(url: str):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def ensure_paper_jar() -> Path:
    """确保服务端 jar 存在；缺失时从 PaperMC 下载稳定构建。"""
    jar = SERVER / "paper.jar"
    if jar.exists():
        return jar
    SERVER.mkdir(parents=True, exist_ok=True)
    builds = _http_json(FILL_API)
    stable = [build for build in builds if build.get("channel") == "STABLE"]
    if not stable:
        raise SystemExit(f"Paper {PAPER_VERSION} 没有稳定构建")
    url = stable[0]["downloads"]["server:default"]["url"]
    print(f"下载 Paper {PAPER_VERSION}：{url}")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=600) as response, \
            open(jar, "wb") as output:
        shutil.copyfileobj(response, output)
    return jar


def write_server_configs(accept_eula: bool, serve: bool = False) -> None:
    """写服务端配置。

    ``serve=False``：自动化回放，不对外开放（max-players=0、关闭状态 ping）。
    ``serve=True``：允许玩家连接（max-players=20、MOTD/状态可见、视距 8）。
    """
    SERVER.mkdir(parents=True, exist_ok=True)
    properties = SERVER_PROPERTIES.format(
        max_players=20 if serve else 0,
        view_distance=8 if serve else 8,
        simulation_distance=32 if serve else 32,
        enable_status="true" if serve else "false",
        motd="PaperVerify 26.2 - redstone test" if serve else "PaperVerify",
    )
    (SERVER / "server.properties").write_text(properties,
                                              encoding="utf-8")
    (SERVER / "bukkit.yml").write_text(BUKKIT_YML, encoding="utf-8")
    eula = SERVER / "eula.txt"
    if accept_eula:
        eula.write_text("eula=true\n", encoding="utf-8")
    elif not eula.exists():
        raise SystemExit(
            "首次运行需要同意 Minecraft EULA：加 --accept-eula 重新执行"
            "（等同于把 eula.txt 写成 eula=true）。")


def _classpath() -> str:
    """编译插件用的 classpath：paper-api + adventure + guava。"""
    libraries = SERVER / "libraries"
    jars: List[Path] = []
    api = list(libraries.glob("io/papermc/paper/paper-api/*/paper-api-*.jar"))
    if not api:
        raise SystemExit("缺少 paper-api：请先运行一次 paper.jar 生成 libraries/")
    jars.extend(api)
    for pattern in ("net/kyori/**/*.jar", "com/google/**/*.jar"):
        jars.extend(libraries.glob(pattern))
    # NMS 类（BlockState/CraftBlockData/BlockPos…）不在 paper-api 里：
    # Paper 的 paperclip 把服务端本体解到 versions/<ver>/paper-<ver>.jar，
    # 首次启动前则只有 cache/mojang_*.jar。两者都加进来。
    jars.extend(SERVER.glob("versions/*/*.jar"))
    jars.extend(SERVER.glob("cache/*.jar"))
    return ";".join(str(jar) for jar in jars)


def rebuild_plugin() -> None:
    """用 ECJ 重新编译插件（JDK 25 自带的 javac 在部分代码上会崩溃）。"""
    TOOLS.mkdir(parents=True, exist_ok=True)
    ecj = TOOLS / f"ecj-{ECJ_VERSION}.jar"
    if not ecj.exists():
        print(f"下载 ECJ 编译器：{ECJ_URL}")
        request = urllib.request.Request(ECJ_URL,
                                         headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=300) as response, \
                open(ecj, "wb") as output:
            shutil.copyfileobj(response, output)
    build = CACHE / "build"
    build.mkdir(parents=True, exist_ok=True)
    command = [
        "java", "-jar", str(ecj),
        "-source", "25", "-target", "25",
        "-cp", _classpath(), "-d", str(build),
        *map(str, sorted((HERE / 'plugin').glob('*.java'))),
    ]
    subprocess.run(command, check=True)
    (build / "plugin.yml").write_text(
        "name: PaperVerify\nversion: 0.1\nmain: PaperVerify\n"
        "api-version: '1.21'\n", encoding="utf-8")
    PLUGIN_DIR.mkdir(parents=True, exist_ok=True)
    import zipfile
    jar = PLUGIN_JAR
    with zipfile.ZipFile(jar, "w") as archive:
        for cls in sorted(build.glob('*.class')):
            archive.write(cls, cls.name)
        archive.write(build / "plugin.yml", "plugin.yml")
    print(f"插件已重新编译并打包：{jar}")


def ensure_plugin() -> None:
    jar = PLUGIN_JAR
    sources = (HERE / 'plugin').glob('*.java')
    if not jar.exists() or any(s.stat().st_mtime_ns > jar.stat().st_mtime_ns for s in sources):
        rebuild_plugin()


def write_task(blocks: Path, nbt: Path, launches: List[str],
               max_ticks: int, out: Path, pulse_ticks: int = 0,
               levers: Optional[List[str]] = None,
               lever_cycle: int = 0,
               lever_repeat: int = 1,
               lever_interval: int = 10,
               buttons: Optional[List[str]] = None,
               button_hold: int = 20,
               reload_chunks: bool = True,
               clear_region: bool = True,
               paste_mode: str = "reload",
               sprint: bool = True,
               interactive: bool = False,
               probes: Optional[List[str]] = None,
               origin: tuple = (0, 0, 0), lever_delay: int = 20) -> None:
    PLUGIN_DIR.mkdir(parents=True, exist_ok=True)
    # 插件会读取下面每一个 key；漏写会让对应 CLI 参数静默失效
    # （此前 buttons / paste-mode / origin 等参数就是这样被丢掉的）。
    task = (
        "world=verify\n"
        f"blocks={blocks}\n"
        f"nbt={nbt}\n"
        f"launch={';'.join(launches)}\n"
        f"max-ticks={max_ticks}\n"
        f"pulse-ticks={pulse_ticks}\n"
        f"levers={';'.join(levers or [])}\n"
        f"lever-cycle={lever_cycle}\n"
        f"lever-delay={lever_delay}\n"
        f"lever-repeat={lever_repeat}\n"
        f"lever-interval={lever_interval}\n"
        f"buttons={';'.join(buttons or [])}\n"
        f"button-hold={button_hold}\n"
        f"reload-chunks={1 if reload_chunks else 0}\n"
        f"clear-region={1 if clear_region else 0}\n"
        f"paste-mode={paste_mode}\n"
        f"sprint={1 if sprint else 0}\n"
        f"probes={';'.join(probes or [])}\n"
        f"interactive={1 if interactive else 0}\n"
        f"origin={origin[0]},{origin[1]},{origin[2]}\n"
        f"out={out}\n"
    )
    (PLUGIN_DIR / "task.txt").write_text(task, encoding="utf-8")


def run_server(timeout: float) -> int:
    """启动 Paper，等待插件写出 result.json 后返回。"""
    log = SERVER / "last_run.log"
    with open(log, "w", encoding="utf-8", errors="replace") as handle:
        process = subprocess.Popen(
            ["java", *JVM_FLAGS, "-jar", "paper.jar", "--nogui"],
            cwd=str(SERVER), stdout=handle, stderr=subprocess.STDOUT)
    try:
        deadline = time.time() + timeout
        result = SERVER / "result.json"
        while time.time() < deadline:
            if process.poll() is not None:
                return process.returncode or 0
            if result.exists() and result.stat().st_size > 2:
                # 插件写完文件后会自行停服，最多再等 10 秒。
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                return process.returncode or 0
            time.sleep(0.2)
        process.kill()
        raise SystemExit(f"Paper 超时（{timeout:.0f}s），见 {log}")
    finally:
        if process.poll() is None:
            process.kill()


def _parse_coord(text: str):
    parts = [part.strip() for part in text.split(",")]
    if len(parts) != 3:
        raise argparse.ArgumentTypeError(f"坐标必须是 x,y,z：{text!r}")
    return tuple(int(part) for part in parts)


def print_sound_report(notes: List[dict], raw: dict, elapsed: float,
                       limit: int = 500) -> None:
    """没有 NBS 时，直接打印采集到的音符触发信号（相当于“听到”的音符）。"""
    print(f"回放用时 {elapsed:.1f}s · 采集 {len(notes)} 个音符"
          f"（起始 tick {raw.get('start_tick')}，"
          f"结束 tick {raw.get('last_tick')}）")
    if not notes:
        print("没有采集到任何音符：检查启动方式（拉杆/按钮/红石块）。")
        return
    from collections import Counter
    by_pos = Counter(tuple(note["pos"]) for note in notes)
    print(f"触发过的音符盒：{len(by_pos)} 个")
    for pos, count in by_pos.most_common():
        print(f"  {pos} 触发 {count} 次")
    print("逐音符：")
    for note in notes[:limit]:
        print(f"  tick {note['tick']:6d}  pos {tuple(note['pos'])}  "
              f"{note['instrument']}  note={note['note']}")
    if len(notes) > limit:
        print(f"  …… 其余 {len(notes) - limit} 个已省略")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m simulators.paper_lab",
        description="用 Paper 服务端回放红石结构，并按 NBS 逐 tick 比对音符",
        epilog="注意：Paper 只验证红石逻辑；音量/矿车距离排版（curve 音量）"
               "只能用 Python 模拟器（redstone_sim / 主项目 verifier）验证。")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--schem", help=".schem 结构文件")
    source.add_argument("--litematic", help=".litematic 结构文件")
    parser.add_argument("--launch", action="append", default=[],
                        help="启动红石块坐标 x,y,z，可重复")
    parser.add_argument("--nbs", default=None,
                        help="用于比对的 NBS 文件（可选；不传则只打印采集到的音符）")
    parser.add_argument('--sound-lead-gt', type=int,
                        help='单拉杆到谱面零点的固定原生事件延迟')
    parser.add_argument('--native-ticks', action='store_true',
                        help='配合 --sound-lead-gt，按原谱 1 tick = 2 gt 验收')
    parser.add_argument("--origin", type=_parse_coord, default=(0, 64, 0),
                        help="粘贴原点（默认 0,64,0）")
    parser.add_argument("--max-ticks", type=int, default=None,
                        help="回放的游戏 tick 数（默认按 NBS 长度推算）")
    parser.add_argument("--button", action="append", default=[],
                        help="要点击的按钮坐标 x,y,z，可重复")
    parser.add_argument("--button-hold", type=int, default=20,
                        help="按钮按住的 tick 数（默认 20）")
    parser.add_argument("--lever-cycle", type=int, default=0,
                        help="先打开拉杆再关闭（下降沿启动），参数为间隔 tick")
    parser.add_argument("--lever-delay", type=int, default=20,
                        help="粘贴后等待多少游戏刻再拨动拉杆")
    parser.add_argument("--lever-repeat", type=int, default=1,
                        help="拉杆开/关交替次数（模拟多次点击）")
    parser.add_argument("--lever-interval", type=int, default=10,
                        help="每次拉杆切换的间隔 tick")
    parser.add_argument("--lever", action="append", default=[],
                        help="要打开的拉杆坐标 x,y,z，可重复")
    parser.add_argument("--fresh-world", action="store_true",
                        help="启动前删除 verify 世界（清掉残留方块/掉落物）")
    parser.add_argument("--serve", action="store_true",
                        help="允许玩家连接（开启 MOTD/状态、max-players=20、视距 8）")
    parser.add_argument("--interactive", action="store_true",
                        help="交互模式：启动服务端后不自动停服，"
                             "用 26.2 客户端连接操作，输入 /verifystop 结束")
    parser.add_argument("--no-sprint", action="store_true",
                        help="不启用 tick sprint，按 20 TPS 实时回放")
    parser.add_argument("--paste-mode", default="silent",
                        choices=["reload", "physics", "worldedit",
                                 "remove-place", "observer-first", "silent"],
                        help="粘贴方式：reload=批量放置+区块重载；"
                             "physics/worldedit=逐个 physics=true（模拟 //paste）")
    parser.add_argument("--no-clear", action="store_true",
                        help="不预先清空结构范围（用于对比 //paste 不清空的语义）")
    parser.add_argument("--no-reload", action="store_true",
                        help="粘贴后不重载区块（保留保存时的红石状态）")
    parser.add_argument("--probe", action="append", default=[],
                        help="诊断用：采集该坐标每 tick 的方块/电平变化，"
                             "格式 x,y,z，可重复")
    parser.add_argument("--pulse-ticks", type=int, default=0,
                        help="注入红石块后多少 tick 移除（模拟按钮按一下）")
    parser.add_argument("--timeout", type=float, default=300.0,
                        help="等待服务端完成的最长秒数")
    parser.add_argument("--accept-eula", action="store_true",
                        help="同意 Minecraft EULA（首次运行需要）")
    parser.add_argument("--rebuild", action="store_true",
                        help="重新编译插件")
    parser.add_argument("--keep-server", action="store_true",
                        help="保留服务端目录与日志（默认保留）")
    parser.add_argument("--json", action="store_true", help="输出 JSON 报告")
    args = parser.parse_args(argv)

    from . import oracle, structure

    path = args.schem or args.litematic
    world = structure.load_structure(path)
    if not world:
        raise SystemExit(f"结构为空或无法读取：{path}")

    blocks = SERVER / "blocks.tsv"
    nbt = SERVER / "nbt.tsv"
    count, nbt_count = structure.export(world, str(blocks), str(nbt),
                                        origin=(0, 0, 0))
    print(f"结构 {path}：{count} 个方块，{nbt_count} 个方块实体")

    expected = []
    if args.native_ticks and args.sound_lead_gt is None:
        parser.error('--native-ticks requires --sound-lead-gt')
    if args.sound_lead_gt is not None:
        from .score20 import expected20, expected_native, compare20, source_loss
        if (not args.nbs or len(args.lever) != 1 or args.lever_cycle or args.lever_repeat < 1
                or args.sound_lead_gt < 0 or args.lever_delay < 1):
            parser.error('--sound-lead-gt requires --nbs, one lever and a positive launch delay')
        target = expected_native(args.nbs) if args.native_ticks else expected20(args.nbs)
        if not target:
            parser.error('empty score')
        if args.max_ticks is None:
            args.max_ticks = (args.lever_delay + (args.lever_repeat-1)*args.lever_interval
                              + args.sound_lead_gt + max(target)[0] + 100)
    elif args.nbs:
        expected = oracle.load_expected(args.nbs)
        if not expected:
            raise SystemExit("NBS 里没有音符")
    max_ticks = args.max_ticks
    if max_ticks is None:
        max_ticks = (expected[-1]["tick"] + 200) if expected else 2000
    if args.interactive:
        max_ticks = max(max_ticks, 200000)

    ensure_paper_jar()
    serve = args.serve or args.interactive
    write_server_configs(args.accept_eula, serve=serve)
    ensure_plugin()
    if args.rebuild:
        rebuild_plugin()

    # 默认不注入启动红石块：靠 //paste 的方块更新启动的结构，
    # 额外的红石块反而会覆盖结构方块、破坏更新链。
    launches = args.launch
    out = SERVER / "result.json"
    if out.exists():
        out.unlink()
    write_task(blocks, nbt, launches, max_ticks, out,
               args.pulse_ticks, args.lever, args.lever_cycle,
               buttons=args.button, button_hold=args.button_hold,
               lever_delay=args.lever_delay,
               lever_repeat=args.lever_repeat,
               lever_interval=args.lever_interval,
               reload_chunks=not args.no_reload,
               clear_region=not args.no_clear,
               paste_mode=args.paste_mode,
               sprint=not args.no_sprint and not serve,
               interactive=args.interactive,
               probes=args.probe,
               origin=args.origin)

    if args.interactive:
        print("交互模式：服务端启动后，用 26.2 客户端连接 localhost:25566，")
        print("手动打开拉杆/点击按钮，操作完成后在游戏内输入 /verifystop。")
    if args.fresh_world:
        for name in ("verify", "verify_nether", "verify_the_end"):
            world_dir = SERVER / name
            if world_dir.exists():
                shutil.rmtree(world_dir, ignore_errors=True)
        print("已删除旧世界，使用全新世界回放")

    started = time.time()
    run_server(args.timeout)
    elapsed = time.time() - started
    if not out.exists():
        log = SERVER / "last_run.log"
        tail = "\n".join(log.read_text(encoding="utf-8", errors="replace")
                         .splitlines()[-20:]) if log.exists() else "(无日志)"
        raise SystemExit(f"服务端没有产出 result.json，日志尾部：\n{tail}")

    raw = json.loads(out.read_text(encoding="utf-8"))
    if args.sound_lead_gt is not None:
        from collections import Counter
        starts = [a['tick'] for a in raw['lever_actions'] if a['changed']]
        if len(starts) != args.lever_repeat:
            raise SystemExit('实际拨杆次数与计划不符')
        observed = oracle.actual_events(raw['note_events'])
        actual = Counter((e['tick'], e['nbs_instrument'], e['pitch']+33) for e in observed)
        strict = compare20(target, actual, starts, args.sound_lead_gt)
        strict['clock'] = 'native-2gt' if args.native_ticks else '20tps'
        if not args.native_ticks:
            strict['source_loss'] = source_loss(args.nbs)
        strict['unmapped'] = len(raw['note_events']) - len(observed)
        strict['cancelled'] = raw['cancelled_note_events']
        strict['custom_heads'] = raw['custom_head_events']
        print(json.dumps(strict, ensure_ascii=False, indent=2))
        return int(any(strict[k] for k in ('missing', 'extra', 'unmapped', 'cancelled', 'custom_heads'))
                   or (not args.native_ticks and bool(strict['source_loss']['tps20']['merged_onsets'])))
    notes = raw.get("notes", [])
    if not args.nbs:
        if args.json:
            print(json.dumps({
                "elapsed_seconds": round(elapsed, 2),
                "notes": notes,
                "start_tick": raw.get("start_tick"),
                "last_tick": raw.get("last_tick"),
                "repeaters": raw.get("repeaters", []),
                "rep_trace": raw.get("rep_trace", []),
                "bulb_trace": raw.get("bulb_trace", []),
            }, ensure_ascii=False, indent=2))
        else:
            print_sound_report(notes, raw, elapsed)
        return 0
    actual = oracle.actual_events(notes)
    offset, note = oracle.align(actual, expected)
    if offset is None:
        raise SystemExit(note)
    report = oracle.compare(actual, expected, offset)
    report["elapsed_seconds"] = round(elapsed, 2)
    report["structure"] = {
        "path": str(path), "blocks": count, "nbt": nbt_count,
        "launch": launches, "max_ticks": max_ticks,
    }
    report["paper"] = {
        "notes": len(actual), "start_tick": raw.get("start_tick"),
        "last_tick": raw.get("last_tick"),
    }

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"回放用时 {elapsed:.1f}s · 采集 {len(actual)} 个音符 · "
              f"首音符对齐偏移 {offset} tick")
        print(f"NBS 期望 {report['total_expected']} 个音符，"
              f"匹配 {report['matched']} 个 "
              f"（{report['match_rate'] * 100:.1f}%）")
        for label, key in (("漏音", "missing"), ("多音", "extra"),
                           ("音高不符", "wrong")):
            items = report[key]
            if not items:
                continue
            print(f"{label} {len(items)} 处：")
            for item in items[:8]:
                print("  ", item)
        if not any(report[k] for k in ('missing','extra','wrong')):
            print('旧版诊断：首音对齐后通电采样匹配；原谱首拍和原生事件需用 --sound-lead-gt 验收')
        else:
            print('旧版诊断：首音对齐后通电采样仍有差异')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
