"""LR 全曲模块分解，输入为原谱网格 Song 或 pynbs.File，不生成调度或方块。

模块内事件：[相对 tick, 乐器, 键, 启用轮次, 每轮的 [力度, 声像, 层, 微调]]。
同拍同音按出现次数独立配对。未选中的区间以相同格式的绝对事件留在 residual。
区间一律左闭右开；成本只比较局部模块，不计调度干线及跨模块走线。
"""
from collections import Counter, defaultdict
from itertools import groupby

from .templates import LR_NAMES, parallel_capacity


# 仅将声明了容量的同族模板纳入选择，后缀 -1/-2 是变体号。
_CAPACITIES = defaultdict(list)
for _name in LR_NAMES:
    if _capacity := parallel_capacity(_name):
        _CAPACITIES[_name.removeprefix('LR-').split('-并列')[0]].append((_capacity, _name))


def _assign_template(region, peak):
    family = region['family']
    choices = _CAPACITIES.get(family)
    if not choices:
        # 多重普通分支按每个独立差异区分别使用单中端分支。
        choices = _CAPACITIES.get(family.replace('多重中端分支', '中端分支'))
    if not choices:
        region.update(template=None, peak_notes=peak, parallel_capacity=None, parallel_copies=0)
        return
    copies, cap, name = min(((peak+c-1)//c, c, n) for c,n in choices)
    region.update(template=name, peak_notes=peak, parallel_capacity=cap, parallel_copies=copies)

# JE 上升沿 → 铜灯当刻翻转 → 比较器 2 gt → 侦测器 2 gt。
# 这里从铜灯输入算；上游隔离中继器另计，脉冲宽度不是延迟。
FILTER_GT = 4


def _source(song):
    columns = defaultdict(lambda: defaultdict(list))
    for n in song.notes:
        if type(n.tick) is not int or n.tick < 0:
            raise ValueError('原谱 tick 应为非负整数')
        columns[n.tick][n.instrument, n.key].append(
            [n.velocity, n.panning, n.layer, getattr(n, 'pitch', 0)])
    for column in columns.values():
        for copies in column.values():
            copies.sort()
    header = getattr(song, 'header', None)
    length = getattr(header, 'song_length', getattr(song, 'length', 0))
    return dict(columns), max(length or 0, max(columns, default=-1) + 1)


def _region(start, end, length, masks, width):
    position = ('whole' if start == 0 and end == length else 'front' if start == 0
                else 'back' if end == length else 'middle')
    enabled = set().union(*masks)
    if len(enabled) < width:
        kind = 'supplement'
    elif end - start == 1 and all(sum(i in m for m in masks) == 1 for i in enabled):
        kind = 'replace'
    else:
        kind = 'branch'
    family = {'front': '自闭链-前端分支', 'middle': '逻辑分支-中端分支',
              'back': '逻辑分支-后端分支', 'whole': '选择触发分支'}[position]
    if kind == 'supplement':
        family = '并轨附加'
    elif kind == 'replace' and position == 'middle':
        family += '-插入替换'
    return dict(start=start, end=end, position=position, kind=kind, family=family,
                routes=[list(m) for m in sorted(set(masks))])


def _cost(events, count, regions):
    # 同一路按同拍声部序号铺并行链，1 个中继器最多吸收 4 rt。
    def timing(rows):
        ends = []
        total = 0
        for tick, chord in groupby(sorted(rows)):
            for lane, _ in enumerate(chord):
                if lane == len(ends):
                    ends.append(-1)
                total += (tick - ends[lane] + 3) // 4
                ends[lane] = tick
        return total

    copies = [[] for _ in range(count)]
    paths = defaultdict(list)
    for offset, _, _, mask, _ in events:
        paths[tuple(mask)].append(offset)
        for i in mask:
            copies[i].append(offset)
    notes = sum(map(len, copies))
    straight = 2 * (notes + sum(map(timing, copies)))
    boxes = 2 * len(events)
    delays = 2 * sum(map(timing, paths.values()))
    copies_needed = sum(max(1, r['parallel_copies']) for r in regions)
    extra = copies_needed - len(regions)
    gates = 4 * copies_needed
    filters = 3 * (len(paths) + extra)
    total = boxes + delays + gates + filters
    return dict(straight_blocks=straight, note_blocks_with_bases=boxes,
                timing_with_supports=delays, gates=gates, filters=filters,
                extra_parallel_copies=extra, capacity_overhead=7*extra,
                capacity_known=all(r['parallel_capacity'] is not None for r in regions),
                estimated_blocks=total, net_blocks=straight-total,
                saved_notes=notes-len(events), source_notes=notes)


def _compare(columns, ticks, starts, length, strategy_costs=None):
    if (len(starts) < 2 or type(length) is not int or length <= 0
            or any(type(t) is not int or t < 0 or t+length > ticks for t in starts)
            or any(a+length > b for a, b in zip(starts, starts[1:]))):
        raise ValueError('需要至少两个按时间排序、互不重叠的原谱区间')
    events, regions, masks = [], [], []
    count = len(starts)
    for k in range(length + 1):
        row = []
        if k < length:
            chords = [columns.get(t+k, {}) for t in starts]
            for inst, key in sorted(set().union(*chords)):
                groups = [c.get((inst, key), ()) for c in chords]
                for j in range(max(map(len, groups))):
                    active = [i for i, group in enumerate(groups) if j < len(group)]
                    events.append([k, inst, key, active, [groups[i][j] for i in active]])
                    if len(active) < count:
                        row.append(tuple(active))
        if row:
            if not masks:
                begin = k
            masks.extend(row)
        elif masks:
            regions.append(_region(begin, k, length, masks, count))
            masks = []
    middle = [r for r in regions if r['position'] == 'middle']
    multi = len(middle) > 1
    if multi:
        for region in middle:
            if region['kind'] != 'supplement':
                region['family'] = region['family'].replace('中端分支', '多重中端分支')
    # 各轮互斥。最窄位一次触发同时承载公共声部及该轮差异音，计入同音重数。
    for r in regions:
        peak = max(sum(map(len, columns.get(t+k, {}).values()))
                   for t in starts for k in range(r['start'], r['end']))
        _assign_template(r, peak)
    cost = _cost(events, count, regions)
    from .concurrency import concurrency_plan
    peak = max((r.get('peak_notes', 0) for r in regions), default=0)
    cost['concurrency'] = concurrency_plan(peak)
    if strategy_costs:
        trigger_options = strategy_costs.get('trigger_costs', {})
        legacy_trigger = cost['gates'] + cost['filters']
        measured_triggers = [(name, int(info['blocks'])) for name, info in trigger_options.items()
                             if info.get('measured') is True and isinstance(info.get('blocks'), int)
                             and not isinstance(info.get('blocks'), bool) and info['blocks'] >= 0]
        if measured_triggers:
            name, blocks = min(measured_triggers, key=lambda item: item[1])
            cost['trigger_baseline_blocks'] = legacy_trigger
            cost['trigger_strategy'] = name
            cost['trigger_strategy_blocks'] = blocks
            cost['estimated_blocks'] += blocks - legacy_trigger
            cost['net_blocks'] = cost['straight_blocks'] - cost['estimated_blocks']
        else:
            cost['trigger_strategy'] = 'legacy-LR-region-gates'
            cost['trigger_strategy_blocks'] = legacy_trigger
            cost['trigger_candidates_unmeasured'] = sorted(trigger_options)
        if isinstance(strategy_costs.get('weights'), dict):
            from .strategy import score_layouts
            candidate_row = dict(name='module-plan', measured=True,
                blocks=cost['estimated_blocks'], repeaters=cost.get('repeaters',0),
                supports=cost.get('supports',0), volume=cost.get('volume',0),
                radius=cost.get('radius',0), reset_blocks=cost.get('reset_blocks',0))
            cost['weighted_score'] = score_layouts([candidate_row],
                weights=strategy_costs['weights'])[0]['score']
        physical = strategy_costs.get('module', strategy_costs.get('fixed', 0))
        by_region = strategy_costs.get('by_region', {})
        chosen = []
        for region in regions:
            key = region.get('family', region['kind'])
            options = by_region.get(key, by_region.get(region['kind'], {}))
            if options:
                # Values are complete measured marginal costs; retain chosen
                # family in the report for later emission / debugging.
                valid = [(family, info) for family, info in options.items()
                         if isinstance(info, dict) and info.get('measured') is True
                         and isinstance(info.get('blocks'), int)
                         and not isinstance(info.get('blocks'), bool) and info['blocks'] >= 0]
                if valid:
                    family, info = min(valid, key=lambda item: item[1]['blocks'])
                    blocks = info['blocks']
                    physical += blocks
                    chosen.append(dict(position=region['position'], family=family,
                                       blocks=blocks, measured=True))
                else:
                    chosen.append(dict(position=region['position'],
                                       family='legacy-LR-region-gates', blocks=0,
                                       measured=False))
            else:
                physical += strategy_costs.get(key, strategy_costs.get(region['kind'], 0))
        cost['strategy_cost_blocks'] = physical
        cost['chosen_physical_strategies'] = chosen
        cost['estimated_blocks'] += physical
        cost['net_blocks'] = cost['straight_blocks'] - cost['estimated_blocks']
    return dict(activation_ticks=list(starts), length=length, regions=regions,
                multiple_middle=multi, events=events, cost=cost,
                filter_delay_gt=FILTER_GT, filter_inputs_gt=[2*t-FILTER_GT for t in starts])


def compare_module(song, starts, length, *, strategy_costs=None):
    """按乐句边界分解；可注入经测量的策略物理成本。"""
    return _compare(*_source(song), list(starts), length, strategy_costs)


def discover_module_candidate(song, start_a, length_a, start_b, length_b, *, min_shared=1):
    """发现两个任意片段的共享窗口，并保留两侧可变前后缀信息。

    这是候选发现层，不改变 ``compare_module`` 的等长模块输入契约。返回值中的
    ``window`` 可直接作为旧接口的 ``(starts, length)`` 候选；prefix/tail 则供
    后续可变尾部或空分支模板选择使用。
    """
    columns, ticks = _source(song)
    discovery = [tuple(sorted(tone for tone, copies in columns.get(t, {}).items()
                              for _ in copies)) for t in range(ticks)]
    from .similar import discover_candidate_window
    candidate = discover_candidate_window(discovery, start_a, length_a,
                                          start_b, length_b,
                                          min_shared=min_shared)
    if candidate is None:
        return None
    shared = candidate['shared']
    candidate['window'] = ([shared['start_a'], shared['start_b']], shared['length'])
    return candidate


def build_variable_module_ir(song, start_a, length_a, start_b, length_b, *, min_shared=1,
                             physical=False, shared_blueprint=False):
    """Build variable LR IR; optionally attach branch-template candidates."""
    candidate = discover_module_candidate(song, start_a, length_a, start_b, length_b,
                                          min_shared=min_shared)
    if candidate is None:
        return None
    columns, ticks = _source(song)
    detailed = [dict((tone, copies) for tone, copies in columns.get(t, {}).items())
                for t in range(ticks)]
    from .variable_ir import build_variable_branch_ir
    ir = build_variable_branch_ir(detailed, candidate)
    if physical:
        from .variable_ir import build_physical_branch_candidates
        ir['physical_candidates'] = build_physical_branch_candidates(ir)
    if shared_blueprint:
        from .variable_ir import build_shared_branch_blueprint
        ir['shared_blueprint'] = build_shared_branch_blueprint(ir)
    return ir


def _windows(columns, ticks, seeds):
    """Find repeated local phrases from pairwise time offsets, not bar grids.

    Pitch anchors discover candidate starts; candidate acceptance still compares
    complete per-tick tone multisets, metadata and physical module cost below.
    """
    seen = set()
    for starts, length in seeds:
        key = tuple(starts), length
        if key not in seen:
            seen.add(key)
            yield key
    positions = defaultdict(list)
    for t in sorted(columns):
        for tone in columns[t]:
            positions[tone].append(t)
    anchors = defaultdict(set)
    for times in positions.values():
        # 限制高频单音的组合数，远距离另有旧分解的整列种子。
        for i, a in enumerate(times):
            for b in times[i+1:i+33]:
                if b-a >= 4:
                    anchors[b-a].add(a)
    for d, hits in sorted(anchors.items()):
        if len(hits) < 3:
            continue
        run = []
        for t in [*sorted(hits), ticks+16]:
            if run and (t-run[-1] > 8 or t-run[0] >= min(d, 128)):
                if len(run) >= 3:
                    a, end = run[0], run[-1]+1
                    # 共同列以外也尝试接纳有内容的首尾差异。
                    left, right = a, end
                    while left > max(0, a-4, end-d) and left-1 in columns and left+d-1 in columns:
                        left -= 1
                    while right < min(ticks-d, end+4, left+d) and right in columns and right+d in columns:
                        right += 1
                    for x, y in ((left, right), (a, end)):
                        key = (x, x+d), y-x
                        if key not in seen:
                            seen.add(key)
                            yield key
                run = []
            run.append(t)


def expand_module_plan(plan, *, detailed=False):
    """从 JSON 模块和残余独立展开；详细键为 (t,i,k,velocity,panning,layer,pitch)。"""
    result = Counter()
    for m in plan['modules']:
        starts = m['activation_ticks']
        if (m['filter_delay_gt'] != FILTER_GT or
                m['filter_inputs_gt'] != [2*t-FILTER_GT for t in starts]):
            raise ValueError('滤波补偿与原谱起点不符')
        for k, inst, key, active, metadata in m['events']:
            if not 0 <= k < m['length'] or not active or active != sorted(set(active)):
                raise ValueError('模块事件偏移或轮次错误')
            for i, attrs in zip(active, metadata, strict=True):
                if not 0 <= i < len(starts):
                    raise ValueError('模块轮次越界')
                event = (starts[i]+k, inst, key)
                result[event+tuple(attrs) if detailed else event] += 1
    for event in plan['residual']:
        result[tuple(event if detailed else event[:3])] += 1
    return result


def plan_modules(song, *, seeds=(), strategy_costs=None):
    """Select non-overlapping reusable phrases using full strategy costs.

    ``strategy_costs`` optionally maps region kind/family to measured per-module
    physical costs. Legacy formula estimates remain the fallback so old callers
    and measured LR capacity tables continue to work.
    """
    columns, ticks = _source(song)
    candidates = []
    seeds = tuple(seeds)
    windows = list(_windows(columns, ticks, seeds))
    # Merge exact/similar scanners into the same physical-cost comparison.
    # Each proposal is still rechecked against detailed event multiplicity.
    from .similar import find_exact_segments, find_similar_segments
    cols = [tuple(sorted(tone for tone, copies in columns.get(t, {}).items()
                         for _ in copies)) for t in range(ticks)]
    seen_windows = set(windows)
    def trim_segment(seg):
        active = [k for k in range(seg.length)
                  if cols[seg.start_a+k] or cols[seg.start_b+k]]
        if not active:
            return None
        first, last = active[0], active[-1]
        return ((seg.start_a+first, seg.start_b+first), last-first+1)

    exact_segments = find_exact_segments(cols, min_len=4)
    seed_pairs = {(tuple(starts), length) for starts, length in seeds}
    for seg in exact_segments:
        if ((seg.start_a,seg.start_b),seg.length) in seed_pairs:
            continue
        if seg.distance < seg.length:
            continue  # overlapping self-repeats are reserved for LR Loop.
        key = trim_segment(seg)
        if key is None or key[1] < 4:
            continue
        if any(any(a <= start < a+size for a in seed_starts)
               for start in key[0] for seed_starts,size in seeds):
            continue
        if any(other.start_a <= key[0][0] and other.start_b <= key[0][1]
               and other.length >= key[1]
               and (other.start_a, other.start_b) != (seg.start_a, seg.start_b)
               for other in exact_segments):
            continue
        if key not in seen_windows:
            windows.append(key); seen_windows.add(key)
    for seg in find_similar_segments(cols, min_len=6, tolerance=0.2,
                                     min_similarity=0.8, max_len=128,
                                     max_splits=4):
        if ((seg.start_a,seg.start_b),seg.length) in seed_pairs:
            continue
        if seg.distance < seg.length:
            continue
        key = trim_segment(seg)
        if key is None or key[1] < 6:
            continue
        if any(any(a <= start < a+size for a in seed_starts)
               for start in key[0] for seed_starts,size in seeds):
            continue
        if key not in seen_windows:
            windows.append(key); seen_windows.add(key)
    # Variable-length candidates are reported separately. They are not selected
    # into the legacy equal-window emitter until the empty-branch physical node
    # is available, so discovery cannot silently lose source events.
    from .similar import find_variable_segments
    variable_segments = find_variable_segments(cols, min_len=4, max_len=64,
                                               max_tail=16, max_pairs=4096)
    variable_candidates = [segment.report() for segment in variable_segments[:128]]
    for starts, length in windows:
        try:
            m = _compare(columns, ticks, starts, length, strategy_costs)
        except ValueError:
            continue  # overlapping self-repeats remain loop candidates, not modules
        if m['cost']['saved_notes'] < 2:
            m['cost']['net_blocks'] = min(0, m['cost']['net_blocks'])
        candidates.append({k: m[k] for k in ('activation_ticks', 'length', 'cost', 'multiple_middle')} |
                          {'regions': [[r['position'], r['kind']] for r in m['regions']]})
    candidates.sort(key=lambda c: (-c['cost']['net_blocks'], -c['cost']['saved_notes'],
                                   -c['length'], c['activation_ticks']))
    modules, occupied = [], set()
    for candidate in candidates:
        starts, length = candidate['activation_ticks'], candidate['length']
        if not candidate['cost']['capacity_known']:
            candidate['status'] = 'unknown_capacity'
        elif candidate['cost']['net_blocks'] <= 0:
            candidate['status'] = 'not_profitable'
        elif any(t in occupied for a in starts for t in range(a, a+length)):
            candidate['status'] = 'overlap'
        else:
            candidate['status'] = 'selected'
            module = _compare(columns, ticks, starts, length, strategy_costs)
            module['state_model'] = dict(kind='T-cycle', states=2,
                activation_states=[i % 2 for i in range(len(starts))],
                reset_at_final_activation=bool(len(starts) % 2),
                reset_tick=starts[-1] if len(starts) % 2 else None,
                period=starts[1]-starts[0] if len(starts)>1 and
                       len({b-a for a,b in zip(starts,starts[1:])})==1 else None)
            modules.append(module)
            for a in starts:
                occupied.update(range(a, a+length))
    modules.sort(key=lambda m: m['activation_ticks'][0])
    residual = [[t, *tone, *attrs] for t in sorted(columns) if t not in occupied
                for tone, copies in sorted(columns[t].items()) for attrs in copies]
    # 输入时刻相对谱面零点，负数表示全局前摇，绝不裁掉首音。
    lead = max([0] + [-m['filter_inputs_gt'][0] for m in modules])
    # 保留全部选中项和前 64 个备选；避免把数千个重叠窗口写入 JSON。
    rejected = [c for c in candidates if c['status'] != 'selected']
    summary = [c for c in candidates if c['status'] == 'selected'] + rejected[:64]
    from .strategy import trigger_candidates
    for module in modules:
        activation = module['activation_ticks']
        trigger_opts = trigger_candidates(activation, measured=())
        for option in trigger_opts:
            option['estimator'] = 'heuristic; not a measured block count'
        module['trigger_candidates'] = trigger_opts
    plan = dict(clock='native-2gt', ticks=ticks, notes=len(song.notes), modules=modules,
                filter_delay_gt=FILTER_GT, minimum_lead_gt=lead, residual=residual,
                candidate_count=len(candidates), candidates=summary,
                 variable_candidates=variable_candidates,
                candidate_status=dict(Counter(c['status'] for c in candidates)),
                saved_notes=sum(m['cost']['saved_notes'] for m in modules),
                estimated_net_blocks=sum(m['cost']['net_blocks'] for m in modules))
    source = Counter((n.tick, n.instrument, n.key, n.velocity, n.panning, n.layer,
                      getattr(n, 'pitch', 0)) for n in song.notes)
    expanded = expand_module_plan(plan, detailed=True)
    if expanded != source:
        raise ValueError('LR 模块展开与原谱不符')
    plan['verification'] = dict(matched=expanded.total(), missing=0, extra=0, exact=True)
    return plan
