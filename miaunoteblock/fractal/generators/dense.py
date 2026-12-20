"""Full-score dense LR generator. No baseline schematic or test fixtures required."""
from collections import Counter
from dataclasses import asdict

from .base import GenerationResult


def select_dense(score, length):
    from ..logic.dense_score import Density
    from ..logic.frequent import plan, stagger
    from ..logic.infill import middle
    from ..logic.long_score import render
    from ..logic.copper_song import _nb, _base

    mined = stagger(score, plan(score, length))
    bank, audit = middle(score, mined)
    expected = Counter()
    for (tick, i, k), n in score.items():
        expected[tick, _nb((i,k)), _base((i,k))] += n
    best = None
    from dataclasses import replace
    from itertools import product
    profiles = (Density(), Density(600,90), Density(240,100), Density(320,120),
                Density(320,90,213), Density(450,90), Density(600,120), Density(600,100,400))
    # Joint X width, Y deck heights and Z timer/track packing. Keep the
    # previous arrangement as a candidate for every routing profile.
    from ..logic.lr_variants import variants, attach
    plans = [(mined, bank, [], 0)] + [(*variants(mined, bank, margin), margin) for margin in (16,24,48)]
    for width, (candidate, mid, forks, margin) in product(range(56,65), plans):
        for profile, stack in product(profiles, ((), (12,16,22))):
            density = replace(profile, stack=stack)
            try:
                world, m = render(score, length, *mined[:2], width, 21,
                                  mined=candidate, infill=mid, dense=density)
                attach(world,m,candidate[5],forks)
                m['lr_variants'] = dict(margin=margin, forks=forks, middle=mid.notes.total(),
                                        opening=candidate[5].notes.total(), late=candidate[6].notes.total())
            except ValueError:
                continue  # Candidate-specific clearance and delay budgets.
            key = (m['volume'] + 4*len(world) + 150*len(m['sites']), len(world), m['radius'], width)
            if m['radius'] >= 45.8 or (best and key >= best[0]):
                continue
            if any((x,y+1,z) in world for x,y,z,_ in m['sites']):
                continue
            actual = Counter((t, world[x,y,z], world[x,y-1,z])
                             for x,y,z,times in m['sites'] for t in times)
            if actual == expected:
                best = key, world, m, density
    if not best:
        raise ValueError('没有满足听距、时序和空间要求的密排方案')
    key, world, meta, density = best
    meta.update(width=key[-1], lead=21, mining=dict(mined[-1], middle=audit),
                density=asdict(density), circuit='dense')
    return world, meta


def compact_full(score, length):
    """One-shot complete Compact bank, independent of phrase structure."""
    from math import dist
    from ..logic.compact_main import build_main
    from ..logic.phase20 import _central_launch
    from ..logic.physical import _rep, _support
    from ..render import world_bounds
    best = None
    for width in (16, 24, 32, 40, 48, 56, 64, 80, 96, 128):
        sites = []
        try:
            w, lead, stats = build_main(score, width, sites=sites, layer_pitch=3)
        except ValueError:
            continue
        x = width//2+4
        height = min(max(p[1] for p in sites)//2, sum((u-3)%12 not in (0,11) for u in range(4,x-2)))
        lever, entry = _central_launch(w, x, height, splitter=False)
        w[1,0,0] = _rep('east')
        _support(w)
        # Mirror to place the lever before the observer on sequential paste.
        w = {(-a,b,c):state.replace('east','TMP').replace('west','east').replace('TMP','west')
             for (a,b,c),state in w.items()}
        for p in sites:
            p[0] *= -1
        ear = (-x-1,height+1.12,0)
        radius = max(dist(ear,p[:3]) for p in sites)
        bounds = world_bounds(w)
        key = (radius >= 46, radius if radius >= 46 else 0, bounds['volume']+4*len(w))
        if best is None or key < best[0]:
            best = key, w, dict(bounds, circuit='dense-compact', sites=sites, bulbs=[],
                                length=length, notes=score.total(), lever=(-x,height,0), ear=ear,
                                radius=radius, sound_lead_gt=entry+1+2*lead, width=width)
    if not best:
        raise ValueError('全曲轨道布线失败')
    return best[1:]


class DenseGenerator:
    name = 'dense'

    def build(self, song, options=None):
        from ..nbs import pynbs
        raw = pynbs.read(str(song.path))
        score = Counter((n.tick, n.instrument, n.key) for n in raw.notes)
        if not score or any(not (0 <= i < 16 and 33 <= k <= 57) for _,i,k in score):
            return GenerationResult(self.name, {}, meta={'error': '密排需要非空原谱，乐器 0–15、音高 33–57'})
        length = max(raw.header.song_length or 0, max(score)[0]+1)
        try:
            from ..logic.pair_score import select_pair
            try:
                world, meta = select_pair(score, length)
            except ValueError:
                try:
                    world, meta = select_dense(score, length)
                except ValueError:
                    world, meta = compact_full(score, length)
        except ValueError as exc:
            return GenerationResult(self.name, {}, meta={'error': f'密排不适用：{exc}；请尝试 --layout native-lr'})
        meta['tick_rate'] = 2 * float(raw.header.tempo or 10)
        return GenerationResult(self.name, world, [meta['lever']], meta)
