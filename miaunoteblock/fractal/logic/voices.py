"""从整列 LR 计划未占用的音符中，提取可独立调度的公共声部。

搜索以音高事件为单位，输出以实际音符为单位。层号只影响还原，不决定音色。
"""
from collections import defaultdict

# NoteBlockWeb nbs_client.js _INSTRUMENT_OFFSET，单位为半音。
_OFFSETS = {1: -24, 5: -12, 6: 12, 7: 24, 8: 24, 9: 24, 11: 12, 12: -24, 19: -12}


def _bundles(column):
    """拟合槽可能共用原 key，也可能经音域替代后共用实际音高。仅作候选聚类。"""
    groups = defaultdict(list)
    pitched = [n for n in column if n[0] not in (2, 3, 4)]
    keys = defaultdict(set)
    for inst, key, *_ in pitched:
        keys[key].add(inst)
    for n in column:
        inst, key = n[:2]
        if inst in (2, 3, 4):
            group = ('drum', inst, key)
        elif len(keys[key]) > 1:
            group = ('key', key)
        else:
            group = ('pitch', key + _OFFSETS.get(inst, 0))
        groups[group].append(n)
    return groups


def _periods(columns, tempo, rate, minimum):
    # 转换器通常每拍 4/8/12/16 原生 tick；TPS 不是 BPM。
    # 小节只是先验，另保留全曲实测得分高的非整小节距离。
    if rate <= 0:
        raise ValueError('tick_rate 必须为正')
    # 先按未取整的小节长度算倍数，否则 21.33 × 4 会错过 85 tick。
    periods = [4 * beat * rate / tempo for beat in range(4, 25, 4)
               if 0.9 <= tempo / beat <= 3.6]
    bars = sorted({max(1, round(p)) for p in periods})
    masks = defaultdict(int)
    raw_keys = defaultdict(int)
    active = 0
    fitted = 0
    for t, col in enumerate(columns):
        if not col:
            continue
        active |= 1 << t
        # 某次播放少一个拟合槽时，仍允许用原 key 找到共同旋律。
        for inst, key, *_ in col:
            raw_keys[inst if inst in (2, 3, 4) else None, key] |= 1 << t
        for group, notes in _bundles(col).items():
            masks[group] |= 1 << t
            fitted += int(len({n[0] for n in notes}) > 1)
    # 用位集做音高自相关。空拍不投票，拟合槽和同音叠层只投一票。
    ranked = []
    for d in range(minimum, len(columns) - minimum + 1):
        hits = (active & (active >> d)).bit_count()
        if hits < 3:
            continue
        pitch = max(sum((m & (m >> d)).bit_count() for m in index.values())
                    for index in (masks, raw_keys))
        if pitch < 3:
            continue
        aligned = any(d >= p - 1 and abs(d - round(d / p) * p) <= 1 for p in periods)
        ranked.append((pitch * (1.15 if aligned else 1), d))
    ranked.sort(reverse=True)
    return bars, [d for _, d in ranked[:64]], fitted


def _pair(left, right):
    """同 tick 同音色、键、力度、声像按重数配对，额外槽位留在原位。"""
    available = defaultdict(list)
    for note in reversed(right):
        available[note[:-1]].append(note[-1])
    return [(n, available[n[:-1]].pop()) for n in left if available.get(n[:-1])]


def _residual_phrases(free, used, minimum, window):
    """用剩余声部的倒排表补搜低频乐句，不依赖全曲前 64 个距离或小节相位。

    同一 (乐器,键,声像,副本号) 的相邻出现都可作锚点；高频音限制
    每个位置向后看 64 次，避免长延音制造平方数量的候选。
    """
    by_note = defaultdict(list)
    for tick, col in free.items():
        for note in col:
            if (tick, note) not in used:
                by_note[note].append(tick)
    distances = defaultdict(lambda: defaultdict(list))
    for note, ticks in by_note.items():
        for i, t in enumerate(ticks):
            for other in ticks[i+1:i+65]:
                if other - t >= minimum:
                    distances[other-t][t].append(note)
    candidates = []
    for d, matches in distances.items():
        if len(matches) < 3:
            continue
        span = min(window, d)
        ticks = sorted(matches)
        i = 0
        while i + 2 < len(ticks):
            j = i + 1
            while j < len(ticks) and ticks[j] - ticks[i] < span:
                j += 1
            if j - i >= 3 and ticks[j-1] - ticks[i] + 1 >= minimum:
                rows = [(t, n) for t in ticks[i:j] for n in matches[t]]
                candidates.append((d, rows))
            i += max(1, (j-i)//2)
    candidates.sort(key=lambda x: (-len(x[1]), x[0]))
    for d, rows in candidates:
        pairs = [(t, n) for t, n in rows if (t, n) not in used and (t+d, n) not in used]
        if len({t for t, _ in pairs}) < 3:
            continue
        a = pairs[0][0]
        length = pairs[-1][0] - a + 1
        if length < minimum:
            continue
        used.update((t+shift, n) for t, n in pairs for shift in (0, d))
        yield {'activation_ticks': [a, a+d], 'length': length, 'control': 'scheduler',
               'saved_notes': len(pairs), 'net_blocks': 2 * len(pairs) - 4,
               'events': [[t-a, list(n), [n[-1]]] for t, n in pairs]}


def voice_plans(song, columns, used, minimum, rate):
    """候选窗口可从任意拍开始；仅复用公共声部，其他伴奏不占用。"""
    bars, periods, fitted = _periods(columns, song.tempo or rate, rate, minimum)
    free = {t: [n for n in col if (t, n) not in used] for t, col in enumerate(columns)}
    free = {t: col for t, col in free.items() if col}
    window = max(minimum, max(bars, default=24))
    candidates = []
    for d in periods:
        width = min(d, window)
        # 两种窗口相位，避免弱起或开头有静音时把乐句截断。
        windows = defaultdict(list)
        for t, col in free.items():
            if t + d not in free:
                continue
            pairs = _pair(col, free[t + d])
            if pairs:
                for phase in (0, width // 2):
                    windows[phase, (t + phase) // width].append((t, pairs))
        for rows in windows.values():
            if len(rows) >= 3 and rows[-1][0] - rows[0][0] + 1 >= minimum:
                candidates.append((sum(len(ps) for _, ps in rows), d, rows))
    candidates.sort(key=lambda x: (-x[0], -len(x[2]), x[1]))
    plans = []
    for _, d, rows in candidates:
        pairs = [(t, n, layer) for t, ps in rows for n, layer in ps
                 if (t, n) not in used and (t + d, (*n[:-1], layer)) not in used]
        # 至少三个发音时刻；按一组四格触发开销过滤碎片。
        if len({t for t, _, _ in pairs}) < 3:
            continue
        a, end = pairs[0][0], pairs[-1][0] + 1
        if end - a < minimum:
            continue
        for t, n, layer in pairs:
            used.add((t, n))
            used.add((t + d, (*n[:-1], layer)))
        starts = [a, a + d]
        events = [[t - a, list(n), [layer]] for t, n, layer in pairs]
        # 第三次及以后只接受整个公共声部都匹配的激活，不能复制缺失的槽。
        for delta in sorted(periods):
            if a + delta < starts[-1] + end - a or end + delta > len(columns):
                continue
            targets = defaultdict(list)
            for t, n, _ in pairs:
                slot = (t + delta, n[:-1])
                if slot not in targets:
                    targets[slot] = [v for v in free.get(t + delta, ())
                                     if v[:-1] == n[:-1] and (t + delta, v) not in used]
            extra = []
            for t, n, _ in pairs:
                choices = targets[t + delta, n[:-1]]
                if not choices:
                    break
                extra.append((t + delta, choices.pop()))
            else:
                starts.append(a + delta)
                used.update(extra)
                for event, (_, note) in zip(events, extra):
                    event[2].append(note[-1])
        saved = len(pairs) * (len(starts) - 1)
        plans.append({'activation_ticks': starts, 'length': end - a,
                      'control': 'scheduler', 'saved_notes': saved,
                      'net_blocks': 2 * saved - 4 * (len(starts) - 1),
                      'events': events})
    plans.extend(_residual_phrases(free, used, minimum, window))
    return plans, {'bar_candidates': bars, 'top_distances': periods[:12],
                   'fitted_groups': fitted, 'tick_rate': rate}


def voice_copies(plans):
    """返回 (源槽, 目标槽)，供折叠和从已保留音符还原使用。"""
    for plan in plans:
        a, *starts = plan['activation_ticks']
        for offset, source, layers in plan['events']:
            for b, layer in zip(starts, layers, strict=True):
                yield (a + offset, tuple(source)), (b + offset, (*source[:-1], layer))
