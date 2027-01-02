"""Offline Paper trace replay. A GT sample is the state after its last change.

Only step/reset move the cursor. Ranges are inclusive; tick -1 is the initial
snapshot. Raw events, including intermediate changes, remain available via trace.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from bisect import bisect_right
from collections import Counter, defaultdict
from itertools import chain, pairwise
from pathlib import Path


def _pos(value):
    if isinstance(value, str):
        value = [int(part) for part in value.split(',')]
    if (not isinstance(value, (list, tuple)) or len(value) != 3
            or any(type(n) is not int for n in value)):
        raise ValueError(f'Expected x,y,z: {value!r}')
    return tuple(value)


def _same(a, b):
    # JSON booleans and analog levels must not compare equal (True == 1).
    return type(a) is type(b) and a == b


class Replay:
    """Sparse index over a read-only trace; never resimulates Paper physics."""

    def __init__(self, data: dict):
        self.duration_gt = data['duration_gt']
        if type(self.duration_gt) is not int or self.duration_gt <= 0:
            raise ValueError('duration_gt must be a positive integer')
        self.playback_end_gt = data.get('playback_end_gt')
        self.probes = {name: _pos(pos) for name, pos in data['probes'].items()}
        self._initial = {_pos(s['pos']): s['state'] for s in data['initial']}
        self._events = sorted(data['events'], key=lambda e: (e['tick'], e.get('seq', 0)))
        self._changes = defaultdict(list)
        self._notes = defaultdict(list)
        for event in self._events:
            self._check_tick(event['tick'])
            if event['kind'] == 'note' and event.get('pos') is not None:
                self._notes[_pos(event['pos']), event['tick']].append(event)
            if event['kind'] == 'change':
                pos = _pos(event['pos'])
                self._initial.setdefault(pos, event['before'])
                self._changes[pos].append(event)
        self.assertions = sorted(data.get('assertions', []), key=lambda a: a['tick'])
        for assertion in self.assertions:
            self._check_tick(assertion['tick'])
        self.reset()

    def _check_tick(self, tick, minimum=0):
        if type(tick) is not int or not minimum <= tick < self.duration_gt:
            raise ValueError(f'GT {tick} outside {minimum}..{self.duration_gt - 1}')

    def _range(self, start, end):
        self._check_tick(start)
        end = self.duration_gt - 1 if end is None else end
        self._check_tick(end, start)
        return range(start, end + 1)

    def _target(self, target):
        if isinstance(target, str) and target in self.probes:
            return self.probes[target]
        return _pos(target)

    def reset(self):
        self.tick = -1

    def step(self, n=1):
        """Advance n GT (clamped at EOF), returning all crossed events."""
        if type(n) is not int or n < 0:
            raise ValueError('step requires a nonnegative integer')
        start = self.tick + 1
        self.tick = min(self.tick + n, self.duration_gt - 1)
        return self.trace(start=start, end=self.tick) if start <= self.tick else []

    def _state(self, pos, tick):
        changes = self._changes.get(pos, ())
        i = bisect_right(changes, tick, key=lambda e: e['tick'])
        return changes[i-1]['after'] if i else self._initial.get(pos, {})

    def inspect(self, target, tick=None) -> dict:
        tick = self.tick if tick is None else tick
        self._check_tick(tick, -1)
        return dict(self._state(self._target(target), tick))

    def trace(self, target=None, start=0, end=None, kind=None) -> list:
        ticks = self._range(start, end)
        pos = self._target(target) if target is not None else None
        i = bisect_right(self._events, start - 1, key=lambda e: e['tick'])
        j = bisect_right(self._events, ticks[-1], key=lambda e: e['tick'])
        return [e for e in self._events[i:j]
                if (kind is None or e['kind'] == kind)
                and (pos is None or tuple(e.get('pos') or ()) == pos)]

    def _signal(self, signal):
        target, _, field = signal.rpartition('.')
        if not target or not field:
            raise ValueError(f'Expected name.field: {signal}')
        return self._target(target), field

    def _value(self, pos, field, tick):
        if field == 'notes':
            return len(self._notes.get((pos, tick), ()))
        return self._state(pos, tick).get(field)

    def _rows(self, signals, start, end):
        columns = {s: self._signal(s) for s in signals}
        for tick in self._range(start, end):
            yield {'tick': tick, **{s: self._value(pos, field, tick)
                                    for s, (pos, field) in columns.items()}}

    def watch(self, signals, start=0, end=None) -> list:
        if isinstance(signals, str):
            signals = [signals]
        return list(self._rows(signals, start, end))

    def waveform(self, path, signals, start=0, end=None):
        """Stream CSV in GT order, with lowercase booleans and blank missing fields."""
        if isinstance(signals, str):
            signals = [signals]
        rows = self._rows(signals, start, end)
        first = next(rows)
        with Path(path).open('w', encoding='utf-8', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(first)
            for row in chain([first], rows):
                writer.writerow(str(v).lower() if isinstance(v, bool) else v
                                for v in row.values())

    def _evidence(self, signal, tick):
        pos, field = self._signal(signal)
        if field == 'notes':
            events = self._notes.get((pos, tick), [])
            return {'signal': signal, 'pos': list(pos), 'actual': len(events),
                    'missing': False, 'events': events}
        state = self._state(pos, tick)
        changes = self._changes.get(pos, ())
        stop = bisect_right(changes, tick, key=lambda e: e['tick'])
        for i in range(stop - 1, -1, -1):
            e = changes[i]
            if not _same(e['before'].get(field), e['after'].get(field)):
                last = e
                break
        else:
            last = None
        return {'signal': signal, 'pos': list(pos), 'actual': state.get(field),
                'missing': field not in state, 'last_change': last}

    def first_divergence(self) -> dict | None:
        """Return first failed assertion plus declared upstream evidence, not inferred causality."""
        for assertion in self.assertions:
            tick, signal = assertion['tick'], assertion['signal']
            pos, field = self._signal(signal)
            actual = self._value(pos, field, tick)
            expected = assertion['equals']
            if actual is None or not _same(actual, expected):
                return {'tick': tick, 'expected': expected, **self._evidence(signal, tick),
                        'upstream': [self._evidence(s, tick)
                                     for s in assertion.get('upstream', [])]}
        return None

    def coverage(self) -> dict:
        """Summarize raw activity and sampled levels without expanding quiet GTs."""
        probes, clocks, addresses = {}, {}, {}
        cutoff = self.playback_end_gt
        hints = {'unpowered_repeaters': [], 'unchanged_bulbs': [],
                 'silent_comparators': [], 'untriggered_branches': [],
                 'clocks_after_playback': []}
        # Include captured but unnamed components; do not assume an unobserved
        # block was inactive. Use raw changes so short pulses count as activity.
        names = {pos: name for name, pos in self.probes.items()}
        for pos, state in self._initial.items():
            block = state.get('block', '').split(':')[-1]
            ref = names.get(pos, ','.join(map(str, pos)))
            changes = self._changes.get(pos, ())
            if block == 'repeater' and state.get('powered') is False:
                if not any(e['after'].get('powered') for e in changes):
                    hints['unpowered_repeaters'].append(ref)
            elif block == 'comparator' and state.get('power') == 0:
                if not any(e['after'].get('power') for e in changes):
                    hints['silent_comparators'].append(ref)
            elif block.endswith('copper_bulb') and 'lit' in state:
                if not any(e['after'].get('lit') != state['lit'] for e in changes):
                    hints['unchanged_bulbs'].append(ref)
        for name, pos in self.probes.items():
            changes = self._changes.get(pos, ())
            ticks = sorted({0, *(e['tick'] for e in changes)})
            initial = self._initial.get(pos, {})
            samples = [self._state(pos, t) for t in ticks]
            field = next((key for key in ('power', 'powered', 'lit', 'triggered')
                          if key in initial or any(key in s for s in samples)), None)
            levels = [s.get(field) for s in samples]
            prev = initial.get(field)
            rises, falls = [], []
            for t, level in zip(ticks, levels):
                if prev is not None and level is not None:
                    if level and not prev:
                        rises.append(t)
                    if not level and prev:
                        falls.append(t)
                prev = level
            values = sorted({v for v in levels if v is not None})
            probes[name] = {'pos': list(pos), 'changes': len(changes), 'field': field,
                            'values': values, 'rising_gt': rises, 'falling_gt': falls,
                            'last_change_gt': changes[-1]['tick'] if changes else None}
            if re.search('clock|clk|时钟', name, re.I):
                periods = [b-a for a, b in pairwise(rises)]
                late_rises = [t for t in rises if cutoff is not None and t >= cutoff]
                if late_rises:
                    hints['clocks_after_playback'].append(name)
                clocks[name] = {'post_playback_rising_gt': late_rises,
                                 'periods_gt': periods, 'pulses': len(rises),
                                'regular': len(set(periods)) == 1 if len(periods) >= 2 else None}
            if re.search('branch|addr|分支|地址', name, re.I):
                addresses[name] = values
                if field and not initial.get(field) and not any(
                        e['after'].get(field) for e in changes):
                    hints['untriggered_branches'].append(name)
        late = [e for e in self._events if cutoff is not None and e['tick'] >= cutoff]
        return {'duration_gt': self.duration_gt, 'playback_end_gt': cutoff,
                'event_counts': dict(Counter(e['kind'] for e in self._events)),
                'assertions': len(self.assertions), 'probes': probes, 'hints': hints,
                'unchanged': [n for n, p in probes.items() if not p['changes']],
                'clocks': clocks, 'branch_addresses': addresses,
                'post_playback_counts': dict(Counter(e['kind'] for e in late))}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', type=Path)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('step').add_argument('n', type=int, nargs='?', default=1)
    commands.add_parser('reset')
    inspect = commands.add_parser('inspect')
    inspect.add_argument('target', help='probe name or x,y,z')
    inspect.add_argument('--tick', type=int, default=-1)
    trace = commands.add_parser('trace')
    trace.add_argument('target', nargs='?')
    trace.add_argument('--kind')
    watch = commands.add_parser('watch')
    waveform = commands.add_parser('waveform')
    waveform.add_argument('output', type=Path)
    for cmd in (watch, waveform):
        cmd.add_argument('signals', nargs='+', help='name.field')
    for cmd in (watch, waveform, trace):
        cmd.add_argument('--start', type=int, default=0)
        cmd.add_argument('--end', type=int)
    commands.add_parser('coverage')
    commands.add_parser('first-divergence')
    args = parser.parse_args(argv)
    try:
        replay = Replay(json.loads(args.file.read_text(encoding='utf-8-sig')))
        if args.command in ('step', 'reset'):
            events = replay.step(args.n) if args.command == 'step' else []
            result = {'tick': replay.tick, 'events': events,
                      'probes': {n: replay.inspect(n) for n in replay.probes}}
        elif args.command == 'inspect':
            result = replay.inspect(args.target, args.tick)
        elif args.command == 'trace':
            result = replay.trace(args.target, args.start, args.end, args.kind)
        elif args.command == 'watch':
            result = replay.watch(args.signals, args.start, args.end)
        elif args.command == 'waveform':
            if args.file.resolve() == args.output.resolve():
                parser.error('CSV output would overwrite trace')
            replay.waveform(args.output, args.signals, args.start, args.end)
            return 0
        elif args.command == 'coverage':
            result = replay.coverage()
        else:
            result = replay.first_divergence()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return int(args.command == 'first-divergence' and result is not None)
    except (ValueError, KeyError, OSError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    raise SystemExit(main())
