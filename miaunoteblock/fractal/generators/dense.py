"""Full-score dense LR generator. No baseline schematic or test fixtures required."""
from collections import Counter
from dataclasses import asdict

from .base import GenerationResult


def _omit_harp_glass(world):
    """An unsupported harp plays its default instrument over air.

    Only remove the glass directly under the harp after routing. In particular
    keep glass under hats, dust climbs and other circuit components intact.
    """
    bases = [(x,y-1,z) for (x,y,z),state in world.items()
             if state.startswith('minecraft:note_block[instrument=harp,')
             and world.get((x,y-1,z)) == 'minecraft:glass']
    for p in bases:
        del world[p]
    return len(bases)


def select_dense(score, length, *, allow_over_radius=False):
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
    from ..logic.lr_variants import variants, attach, content_variant, exchange_variant
    plans = [(mined, bank, [], 0)] + [(*variants(mined, bank, margin), margin) for margin in (16,24,48)]
    def standard_layouts():
        # Leave room for a longer late replay and route the residual by delay.
        for margin in (480,320,160,96,64,48):
            variant = (*variants(mined, bank, margin), margin)
            for width, threshold in product(range(60,66), (80,120)):
                yield width, variant, Density(threshold=threshold, stack=(12,16,26), pack_delays=True)
        for width, variant, profile, stack in product(range(56,65), plans, profiles, ((), (12,16,22))):
            yield width, variant, replace(profile, stack=stack)
        for price in (1,2):
            variant = (*content_variant(mined,bank,price),None)
            for width, threshold in product(range(60,73), (0,120,200)):
                yield width, variant, Density(threshold=threshold,stack=(12,16,26),
                                              pack_delays=True,trim_ends=True)
        for price in (1,2):
            candidate,mid,forks = content_variant(mined,bank,price)
            options = [(candidate,mid)]
            for reverse in (False,True):
                updated = exchange_variant(candidate,mid,reverse)
                if updated not in options:
                    options.append(updated)
            for (banks,centre),width,take in product(options,range(60,73), (3,2,1)):
                yield width,(banks,centre,forks,None),Density(threshold=0,stack=(12,16,26),
                    pack_delays=True,trim_ends=True,delayed_lane=take)

    chosen = None
    def layouts():
        yield from standard_layouts()
        if chosen and chosen[1].delayed_lane:
            variant,profile = chosen
            for width in range(60,73):
                yield width,variant,replace(profile,sparse_clock=True)
            if best[3].sparse_clock:
                from ..logic.lr_variants import reassign_staggered
                previous = best[0]
                candidate,mid,forks,margin = variant
                variants = list(reassign_staggered(candidate,mid))
                for updated,centre in variants:
                    for width in range(previous[-1]-1,previous[-1]+3):
                        yield width,(updated,centre,forks,margin),replace(
                            profile,sparse_clock=True,late_fork=True)
                if best[3].late_fork:
                    span = best[0][-1]
                    for updated,centre in variants:
                        for width in (span-1,span-2,span):
                            yield width,(updated,centre,forks,margin),replace(
                                profile,sparse_clock=True,late_fork=True,shared_deck=True)
                    if best[3].shared_deck:
                        span = best[0][-1]
                        for updated,centre in variants:
                            for width in (span-1,span-2,span):
                                for share in (False,True):
                                    yield width,(updated,centre,forks,margin),replace(
                                        profile,sparse_clock=True,late_fork=True,shared_deck=True,
                                        replay_clock=True,shared_clock=share)
                        # The earlier replay can use the first quarter of
                        # the same counter. Check one layer lower to retain
                        # the air saving as well as the material saving.
                        if best[3].shared_clock:
                            span=best[0][-1]
                            for updated,centre in variants:
                                for width in (span,span-1):
                                    yield width,(updated,centre,forks,margin),replace(
                                        profile,sparse_clock=True,late_fork=True,shared_deck=True,
                                        replay_clock=True,shared_clock=True,quarter_clock=True,
                                        stack=(*profile.stack[:2],25))
                            if best[3].quarter_clock:
                                span = best[0][-1]
                                inset = replace(best[3],inset_launch=True)
                                for source in (score,None):
                                    for updated,centre in reassign_staggered(
                                            candidate,mid,close_outer=True,source_score=source):
                                        yield span,(updated,centre,forks,margin),inset

    ceiling = None
    regular = None
    for width, (candidate, mid, forks, margin), density in layouts():
        if density.delayed_lane and regular is None and best:
            prior,old_world,old_meta,_ = best
            regular = dict(boxes=prior[2],blocks=len(old_world),repeaters=prior[4],
                           radius=old_meta['radius'],volume=old_meta['volume'])
        if density.trim_ends and ceiling is None and best:
            ceiling = best[0][2:5]
        try:
            world, m = render(score, length, *mined[:2], width, 21,
                              mined=candidate, infill=mid, dense=density)
            attach(world,m,candidate[5],forks)
            m['lr_variants'] = dict(margin=margin, forks=forks, middle=mid.notes.total(),
                                    approach=candidate[7].notes.total(), content_fill=density.trim_ends,
                                    opening=candidate[5].notes.total(), late=candidate[6].notes.total())
        except ValueError:
            continue  # Candidate-specific clearance and delay budgets.
        if m['radius'] >= 45.8 and not allow_over_radius:
            continue
        note_blocks = sum(state.startswith('minecraft:note_block') for state in world.values())
        repeaters = sum(state.startswith('minecraft:repeater') for state in world.values())
        if any((x,y+1,z) in world for x,y,z,_ in m['sites']):
            continue
        if density.inset_launch and any(
                'repeater[' in state and 'repeater[' in world.get((x,y-1,z),'')
                for (x,y,z),state in world.items()):
            continue
        # Dust over a conductive neighbour can trigger a note from another
        # track even though the note's own top face is clear.
        if any('smooth_stone' in world.get((x+dx,y,z+dz),'') and
               'redstone_wire' in world.get((x+dx,y+1,z+dz),'')
               for x,y,z,_ in m['sites'] for dx,dz in ((1,0),(-1,0),(0,1),(0,-1))):
            continue
        actual = Counter((t, world[x,y,z], world[x,y-1,z])
                         for x,y,z,times in m['sites'] for t in times)
        if actual == expected:
            m['omitted_harp_bases'] = _omit_harp_glass(world)
            m['blocks'] = len(world)
            if density.delayed_lane and regular:
                if (m['radius']>regular['radius'] or note_blocks>regular['boxes'] or
                    len(world)-note_blocks>regular['blocks']-regular['boxes'] or
                    repeaters>regular['repeaters'] or
                    m['volume']-len(world)>regular['volume']-regular['blocks']):
                    continue
                m.update(before_repack=regular,exchanged_boxes=regular['boxes']-note_blocks)
            if density.trim_ends and ceiling and any(a>b for a,b in zip(
                    (note_blocks,len(world),repeaters),ceiling)):
                continue
            key = (m['radius'] >= 46, note_blocks*len(world), note_blocks, len(world),
                   repeaters, m['volume'], m['radius'], width)
            if density.sparse_clock:
                if density.late_fork:
                    last = best[0]
                    if (note_blocks>last[2] or len(world)>last[3] or repeaters>last[4]
                            or len(world)-note_blocks>last[3]-last[2]
                            or m['volume']-len(world)>last[5]-last[3] or m['radius']>=46):
                        continue
                    m['before_late_fork'] = dict(boxes=last[2],blocks=last[3],repeaters=last[4],
                                                 volume=last[5],radius=last[6])
                prior = sparse_limit
                if (note_blocks>prior[2] or len(world)-note_blocks>prior[3]-prior[2]
                        or repeaters>prior[4] or m['volume']-len(world)>prior[5]-prior[3]
                        or m['radius']>prior[6]):
                    continue
                m['before_sparse_clock'] = dict(boxes=prior[2],blocks=prior[3],repeaters=prior[4],
                                                volume=prior[5],radius=prior[6])
            if not best or key < best[0]:
                if not density.sparse_clock:
                    chosen = (candidate,mid,forks,margin),density
                    sparse_limit = key
                best = key, world, m, density
    if not best:
        qualifier = '试听半径内、时序和空间要求' if not allow_over_radius else '时序和空间要求'
        raise ValueError(f'没有满足{qualifier}的密排方案')
    key, world, meta, density = best
    from ..logic.shutter import optimize_tail
    optimize_tail(world,meta)
    meta.update(width=key[-1], lead=21, mining=dict(mined[-1], middle=audit),
                density=asdict(density), circuit='dense')
    return world, meta


def lr_logical_fallback(song, length, score=None, *, allow_over_radius=False):
    """Keep only single-launch layouts with a complete score."""
    from math import dist
    from ..logic.lr_variants import branch_candidates
    from ..logic.multi_lr import compile_multi
    from ..logic.module_plan import build_variable_module_ir
    from ..logic.variable_ir import compile_variable_candidate
    from ..logic.copper_song import build_copper_song
    errors = []
    if score is None:
        score = Counter((n.tick,n.instrument,n.key) for n in song.notes)
    world, meta = compile_multi(score, errors)

    def physical_rank(candidate_world, candidate_meta):
        note_blocks = sum(state.startswith('minecraft:note_block') for state in candidate_world.values())
        repeaters = sum(state.startswith('minecraft:repeater') for state in candidate_world.values())
        volume = candidate_meta.get('volume')
        if volume is None:
            from ..render import world_bounds
            volume = world_bounds(candidate_world)['volume']
        radius = candidate_meta.get('radius', float('inf'))
        # Audible layouts are the default objective. Inside that bucket, preserve
        # LR reuse first; explicit --force at the CLI remains the escape hatch when
        # every complete candidate exceeds the listener radius.
        return (radius >= 46, note_blocks, len(candidate_world), repeaters, volume, radius)

    best_rank = physical_rank(world, meta)
    generic_report = {}
    generic_compiled = 0
    try:
        from ..logic.generic_dispatch import compile_generic_exact_candidate
        trial, stats, program = compile_generic_exact_candidate(score)
        generic_compiled = 1
        rank = physical_rank(trial, stats)
        generic_report = {
            'compiled': True,
            'selected_count': stats['shared_modules'],
            'residual_events': stats['residual_events'],
            'scheduled_counter_exact': stats['scheduled_counter'] == score,
            'dispatch_cells': len(stats['dispatch_cells']),
            'address_bits': stats['address_bits'],
            'rank': rank,
            'generic_modules': stats['generic_modules'],
        }
        if (allow_over_radius or stats.get('radius', float('inf')) < 46) and rank < best_rank:
            world, meta, best_rank = trial, stats, rank
    except (ValueError, TypeError, IndexError, KeyError) as exc:
        generic_report = {'compiled': False, 'error': str(exc), 'selected_count': 0}

    generic_analysis = {}
    try:
        from ..logic.generic_lr import columns_from_events, find_candidates, select_candidates
        from ..logic.dispatch_ir import DispatchCall, DispatchProgram, ModuleSpec
        from ..logic.copper_scheduler import schedule_program
        columns = columns_from_events(score)
        candidates = find_candidates(columns, min_length=2, max_length=min(128, len(columns)),
                                     min_repetitions=2, kinds=('exact','interval','rhythm'), max_candidates=256)
        selected = select_candidates(candidates, beam_width=32)
        modules = tuple(ModuleSpec(f'lr_{i}', payload=c.signature, duration=c.length,
                                   metadata={'kind': c.signature_kind, 'calls': c.calls})
                        for i, c in enumerate(selected))
        calls = tuple(DispatchCall(columns[0].tick + call, f'lr_{i}', duration=c.length)
                      for i, c in enumerate(selected) for call in c.calls)
        program = DispatchProgram(modules=modules, calls=calls,
                                  address_bits=max(1, (len(modules)-1).bit_length()) if modules else 1,
                                  coarse_step=4)
        dispatch = schedule_program(program)
        generic_analysis = dict(candidate_count=len(candidates), selected_count=len(selected),
                                selected=[dict(kind=c.signature_kind, start=c.start, length=c.length,
                                               calls=c.calls, transposes=c.transposes,
                                               covered_events=c.covered_events, score=c.score) for c in selected],
                                dispatch=dict(reset_tick=dispatch['reset_tick'],
                                              empty_branches=dispatch['empty_branches'],
                                              falling_edge_required=dispatch['falling_edge_required'],
                                              copper_bulb_is_conductor=dispatch['copper_bulb_is_conductor']))
    except (ValueError, TypeError, IndexError, KeyError) as exc:
        generic_analysis = {'error': str(exc), 'candidate_count': 0, 'selected_count': 0}
    generic_report['analysis'] = generic_analysis

    if not allow_over_radius and meta.get('radius', float('inf')) >= 46:
        # Keep searching only candidates whose complete note schedule is audible.
        world, meta, best_rank = {}, {'radius': float('inf'), 'circuit': 'unselected'}, (True,)
    kind = meta.get('circuit') or ('dense-lr-multi-program' if meta.get('shared_modules') else 'dense-lr-residual-fallback')
    candidates = {}
    compiled = 0
    try:
        candidates = branch_candidates(song)
    except (ValueError, TypeError, AttributeError) as exc:
        errors.append(str(exc))
    for candidate in candidates.get('variable', ())[:8]:
        try:
            a,b = candidate.get('activations', ())
            u,v = candidate.get('lengths', ())
            ir = build_variable_module_ir(song,a,u,b,v,min_shared=1)
            if ir is None:
                continue
            trial, stats = compile_variable_candidate(song,ir)
            if not stats['event_count_exact'] or Counter((n.tick,n.instrument,n.key) for n in song.notes)!=score:
                continue
            compiled += 1
            sites = [p for p,s in trial.items() if 'note_block[' in s]
            if len(sites) >= score.total():
                continue
            ear = tuple((min(c)+max(c))/2 for c in zip(*sites))
            stats.update(ear=ear,radius=max(dist(ear,p) for p in sites),
                         sound_lead_gt=stats['lead_gt']-1,selected_variable_candidate=candidate)
            rank = physical_rank(trial, stats)
            if rank >= best_rank:
                continue
            world, meta, best_rank, kind = trial, stats, rank, 'dense-lr-variable-program'
        except (ValueError, TypeError, IndexError, KeyError) as exc:
            errors.append(str(exc))
    if compiled and kind=='dense-lr-variable-program':
        meta['baseline_residual_blocks'] = len(build_copper_song(song)[0])
    kind = meta.get('circuit', kind)
    if not allow_over_radius and meta.get('radius', float('inf')) >= 46:
        raise ValueError('LR 候选全部超过 46 格试听半径')
    meta.update(length=length, circuit=kind, lr_branch_candidates=candidates,
                candidate_only=False, compiled_variable_candidates=compiled,
                compiled_generic_exact_candidates=generic_compiled, rejected=errors,
                generic_lr=generic_report, physical_candidate_rank=best_rank)
    if not allow_over_radius and meta.get('radius', float('inf')) >= 46:
        raise ValueError('LR 候选全部超过 46 格试听半径')
    return world, meta


def compact_full(score, length, *, allow_over_radius=False):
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
        if radius >= 46 and not allow_over_radius:
            continue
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
        options = options or {}
        from ..nbs import normalize_note_key
        score = Counter((n.tick, n.instrument, n.key) for n in raw.notes)
        if not score:
            return GenerationResult(self.name, {}, meta={'error': 'dense 需要非空原谱'})
        normalized = Counter()
        range_warnings = []
        for (tick, instrument, key), count in score.items():
            if instrument < 0 or instrument > 19:
                range_warnings.append(dict(kind='unsupported-instrument', instrument=instrument,
                                           tick=tick, count=count))
                continue
            # Note-block octave wraps to [33,57] with matching pitch class.
            fitted, folded = normalize_note_key(key)
            if folded:
                range_warnings.append(dict(kind='pitch-folded', instrument=instrument,
                                           tick=tick, original=key, normalized=fitted,
                                           count=count))
            normalized[tick, instrument, fitted] += count
        score = normalized
        if not score:
            return GenerationResult(self.name, {}, meta={'error':'dense 输入没有可映射音符',
                                                          'warnings':range_warnings})
        length = max(raw.header.song_length or 0, max(score)[0]+1)
        strategy = options.get('dense_strategy', 'lr-only')
        if strategy not in ('auto','lr-only','pair-only','compact-only'):
            return GenerationResult(self.name, {}, meta={'error':f'未知 dense_strategy: {strategy}'})
        try:
            world = meta = None
            failures = []
            if strategy in ('auto','lr-only','pair-only'):
                try:
                    from ..logic.pair_score import select_pair
                    world, meta = select_pair(score, length)
                except ValueError as exc:
                    failures.append(f'pair-lr: {exc}')
                if world is None and strategy != 'pair-only':
                    try:
                        world, meta = select_dense(score, length,
                                                   allow_over_radius=options.get('allow_over_radius', False))
                    except ValueError as exc:
                        failures.append(f'dense-lr: {exc}')
                if world is None and strategy != 'pair-only':
                    try:
                        world, meta = lr_logical_fallback(
                            song, length, score,
                            allow_over_radius=options.get('allow_over_radius', False))
                        if meta.get('candidate_only'):
                            failures.append('dense-lr-folds: strict candidates rejected; retained verified branch candidates')
                        else:
                            failures.append('dense-lr-folds: '+meta['circuit'])
                    except ValueError as exc:
                        failures.append(f'lr-branch-fallback: {exc}')
                if world is None and meta and meta.get('candidate_only'):
                    # Candidate integration is a successful LR planning result,
                    # not a Compact layout and not a fabricated runnable world.
                    world = {}
                elif world is None and strategy != 'auto':
                    raise ValueError('; '.join(failures) or '指定的 LR 布局不适用')
            if world is None:
                world, meta = compact_full(
                    score, length, allow_over_radius=options.get('allow_over_radius', False))
            meta['selection_strategy'] = strategy
            meta['fallbacks'] = failures
        except ValueError as exc:
            return GenerationResult(self.name, {}, meta={'error':
                f'dense 生成失败（strategy={strategy}）：{exc}；如需 Compact 请使用 --dense-strategy compact-only',
                'warnings':range_warnings})
        meta['warnings'] = range_warnings
        meta['tick_rate'] = 2 * float(raw.header.tempo or 10)
        launch = [meta['lever']] if 'lever' in meta else []
        return GenerationResult(self.name, world, launch, meta)
