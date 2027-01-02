"""Batch circuit experiments on an isolated Paper server, without a score."""
import argparse
import json
import math
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import driver, structure
from .replay import Replay


def position(p):
    if not isinstance(p, (list, tuple)) or len(p) != 3 or any(
            type(v) is not int or abs(v) >= 29999984 for v in p):
        raise ValueError(f'expected integer [x,y,z]: {p}')
    return tuple(p)


def load(path):
    path = Path(path)
    spec = json.loads(path.read_text(encoding='utf-8-sig'))
    duration = spec['duration_gt']
    if type(duration) is not int or not 0 < duration < 2**31-1:
        raise ValueError('invalid duration_gt')
    if ('schem' in spec) == ('blocks' in spec):
        raise ValueError('provide exactly one of schem / blocks')
    world = {}
    if 'schem' in spec:
        world = structure.load_structure(str(path.parent / spec['schem']))
    else:
        for item in spec['blocks']:
            pos = position(item['pos'])
            if pos in world:
                raise ValueError(f'duplicate block: {pos}')
            world[pos] = {'id': item['block']}
    if not world:
        raise ValueError('empty circuit')
    for pos, block in world.items():
        position(pos)
        if any(c in structure.block_state(block) for c in '\r\n\t'):
            raise ValueError(f'invalid state at {pos}')
    ports = spec.setdefault('ports', {})
    probes = spec.setdefault('probes', {})
    for name, pos in ports.items():
        if probes.setdefault(name, pos) != pos:
            raise ValueError(f'conflicting port and probe: {name}')
    points = list(world) + [position(p) for p in probes.values()]
    volume = 0
    for lo, hi in spec.setdefault('regions', []):
        sizes = [b-a+1 for a, b in zip(position(lo), position(hi))]
        volume += math.prod(sizes)
        if min(sizes) <= 0 or volume > 250000:
            raise ValueError('reversed region or over 250000 region cells')
        points.extend([lo, hi])
    ys = [p[1] for p in points]
    if max(ys)-min(ys) > 374:
        raise ValueError('structure too tall')
    spec['dy'] = -55-min(ys)
    spec['sites'] = sorted(world)
    for action in spec.setdefault('inputs', []):
        t = action['tick']
        if (type(t) is not int or not 0 <= t < duration or action['name'] not in ports
                or type(action['state']) is not bool):
            raise ValueError(f'invalid input: {action}')
    spec['inputs'].sort(key=lambda a: a['tick'])
    for check in spec.setdefault('assertions', []):
        if type(check['tick']) is not int or not 0 <= check['tick'] < duration:
            raise ValueError(f'invalid assertion: {check}')
    if 'cut' in spec:
        cut = {position(p) for p in spec['cut']}
        if (not cut or not cut <= world.keys() or cut.intersection(map(tuple, ports.values()))
                or any(world[p]['id'].split(':')[-1] == 'air' for p in cut)):
            raise ValueError('cut must target existing non-port blocks')
    return spec, world


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')


def capture(spec, world, log, timeout):
    # Separate world, plugin data and result for every run, including C.
    with tempfile.TemporaryDirectory(dir=driver.CACHE, prefix='lab-') as tmp:
        root = Path(tmp)
        for name in ('paper.jar', 'eula.txt'):
            shutil.copyfile(driver.SERVER / name, root / name)
        for name in ('libraries', 'versions', 'cache'):
            shutil.copytree(driver.SERVER / name, root / name)
        props = driver.SERVER_PROPERTIES.format(max_players=0, view_distance=8,
            simulation_distance=32, enable_status='false', motd='PaperLab')
        props = props.replace('server-port=25566', 'server-port=0\nserver-ip=127.0.0.1\nlevel-seed=42')
        (root/'server.properties').write_text(props, encoding='utf-8')
        (root/'bukkit.yml').write_text(driver.BUKKIT_YML, encoding='utf-8')
        folder = root/'plugins'/'PaperVerify'
        folder.mkdir(parents=True)
        shutil.copyfile(driver.PLUGIN_JAR, folder.parent/'PaperVerify.jar')
        structure.export(world, str(folder/'blocks.tsv'), str(folder/'nbt.tsv'), origin=(0,0,0))
        dump(root/'lab.json', spec)
        result = root/'trace.json'
        (folder/'task.txt').write_text(
            f"lab={root/'lab.json'}\nlab-dy={spec['dy']}\nout={result}\npaste-mode=silent\n"
            f"max-ticks={spec['duration_gt']}\n", encoding='utf-8')
        with log.open('wb') as handle:
            process = subprocess.run(['java', *driver.JVM_FLAGS, '-jar', 'paper.jar', '--nogui'],
                                     cwd=root, stdout=handle, stderr=subprocess.STDOUT, timeout=timeout)
        if process.returncode or not result.exists():
            raise RuntimeError(f'Paper failed; see {log}')
        data = json.loads(result.read_text(encoding='utf-8'))
        if data.get('error') or data.get('duration_gt') != spec['duration_gt']:
            raise RuntimeError(data.get('error') or f'incomplete trace; see {log}')
        for field in ('probes', 'ports', 'inputs', 'regions', 'assertions', 'playback_end_gt'):
            if field in spec:
                data[field] = spec[field]
        return data


def compare(runs, signals):
    """Compare all note events (incl. multiplicity), plus selected end-of-GT signals."""
    def outputs(data):
        notes = sorted((e['tick'], tuple(e['pos']), e['instrument'], e['note'])
                       for e in data['events'] if e['kind']=='note' and not e.get('cancelled'))
        rows = Replay(data).watch(signals) if signals else []
        return notes, rows
    a, b, c = map(outputs, runs)
    active = bool(a[0]) or any(row[s] for row in a[1] for s in signals)
    status = ('unstable' if a != c else 'changed' if a != b else
              'possible_bypass' if active else 'no_baseline_activity')
    return {'status': status, 'restored': a == c, 'cut_changed': a != b,
            'note_counts': [len(x[0]) for x in (a,b,c)], 'signals': signals}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('experiment', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--timeout', type=float, default=300)
    parser.add_argument('--accept-eula', action='store_true')
    args = parser.parse_args(argv)
    spec, world = load(args.experiment)
    driver.ensure_paper_jar()
    eula = driver.SERVER/'eula.txt'
    if args.accept_eula:
        eula.write_text('eula=true\n', encoding='utf-8')
    if not eula.exists() or 'eula=true' not in eula.read_text().splitlines():
        parser.error('Minecraft EULA: --accept-eula')
    driver.ensure_plugin()
    args.out.mkdir(parents=True, exist_ok=True)
    runs = []
    report = {}
    for variant in ('ABC' if 'cut' in spec else ['trace']):
        circuit = world.copy()
        if variant == 'B':
            for p in spec['cut']:
                circuit[tuple(p)] = {'id':'air'}
        data = capture(spec, circuit, args.out/f'{variant}.log', args.timeout)
        data['removed'] = spec['cut'] if variant == 'B' else []
        dump(args.out/f'{variant}.json', data)
        replay = Replay(data)
        report[variant] = {'first_divergence': replay.first_divergence(), 'events':len(data['events'])}
        dump(args.out/f'{variant}.coverage.json', replay.coverage())
        runs.append(data)
    failed = any(v['first_divergence'] is not None for k,v in report.items() if k!='B')
    if len(runs)==3:
        report['comparison'] = compare(runs, spec.get('outputs', []))
        failed |= report['comparison']['status'] != 'changed'
    dump(args.out/'report.json', report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())
