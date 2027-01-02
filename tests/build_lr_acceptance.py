"""Build a fresh, source-identified dense acceptance set using native NBS ticks."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from miaunoteblock.fractal import generate, load_song
from miaunoteblock.fractal.render import save_schem, world_bounds


def build(source, folder):
    song = load_song(str(source), native_ticks=True)
    out = folder / (source.stem + '_denseLR.schem')
    info = dict(song=str(source.resolve()), source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                notes=len(song.notes), ticks=max(song.length, song.redstone_ticks),
                tempo=song.tempo, warnings=song.warnings)
    result = generate(song, 'dense', {'dense_strategy':'lr-only'})
    w, m = result.world, result.meta
    if not w or m.get('radius', float('inf')) >= 46:
        info.update(error=m.get('error','outside listening range'))
        (folder/(source.stem+'.failed.json')).write_text(json.dumps(info,ensure_ascii=False), encoding='utf8')
        print(source.name, info['error'], flush=True)
        return False
    bounds = world_bounds(w)
    info.update(blocks=len(w), size=bounds['size'], volume=bounds['volume'],
                note_blocks=sum('note_block[' in s for s in w.values()),
                repeaters=sum('repeater[' in s for s in w.values()), meta=m)
    summary = json.dumps(info, ensure_ascii=False)
    save_schem(w, str(out))
    out.with_suffix('.json').write_text(summary, encoding='utf8')
    print(source.name, m['circuit'], info['notes'], info['note_blocks'], info['blocks'],
          bounds['size'], m['radius'], m.get('bank_pack_kind'),flush=True)
    return True


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    parser.add_argument('sources', nargs='+', type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    raise SystemExit(int(not all([build(source,args.out) for source in args.sources])))
