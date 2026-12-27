"""Physical compiler candidate for mutually-exclusive generic exact LR modules."""
from __future__ import annotations

from collections import Counter
from math import dist

from .dispatch_emitter import emit_dispatch_program
from .dispatch_ir import DispatchCall, DispatchProgram, ModuleSpec
from .generic_lr import candidate_events, columns_from_events, expand_candidate, find_candidates, select_candidates
from ..render import world_bounds


def _expanded_absolute(columns, candidate):
    origin = columns[0].tick
    return Counter({(origin + tick, inst, key): count
                    for (tick, inst, key), count in expand_candidate(columns, candidate).items()})


def _normalise_body(body):
    """Return emitter-ready duplicate tuples plus the removed leading offset."""
    if not body:
        return (), 0, 0
    first = min(t for t, _i, _k in body)
    payload = []
    last = 0
    for (tick, inst, key), count in sorted(body.items()):
        rel = tick - first
        last = max(last, rel)
        payload.extend((rel, inst, key) for _ in range(count))
    return tuple(payload), first, last + 1


def _expand_program_counter(program):
    modules = program.module_map
    out = Counter()
    for call in program.calls:
        module = modules[call.module_name]
        for tick, inst, key in module.payload:
            out[call.tick + tick, inst, key] += 1
    return out


def compile_generic_exact_candidate(score, *, max_length=128, max_candidates=512, beam_width=64):
    """Compile exact whole-column LR reuse through the physical DispatchProgram emitter.

    Selected windows are mutually exclusive.  Each shared body is stored once with
    relative note offsets and called at every occurrence.  All uncovered source
    events are lowered as one independent residual module/call.  The compiler
    rejects any logical lowering whose scheduled absolute Counter differs from the
    source before touching physical placement.
    """
    source = Counter({tuple(map(int, key)): int(count)
                      for key, count in score.items() if int(count) > 0})
    if not source:
        raise ValueError('generic exact dispatch requires a nonempty score')

    start = min(t for t, _i, _k in source)
    stop = max(t for t, _i, _k in source) + 1
    columns = columns_from_events(source, start=start, stop=stop)
    candidates = find_candidates(
        columns, min_length=2, max_length=min(max_length, len(columns)),
        min_repetitions=2, kinds=('exact',), max_candidates=max_candidates)
    selected = select_candidates(candidates, beam_width=beam_width)

    rest = source.copy()
    modules = []
    calls = []
    shared = []
    used_ticks = set()
    for candidate in selected:
        occupied = {tick for call in candidate.calls
                    for tick in range(call, call + candidate.length)}
        if used_ticks & occupied:
            continue
        absolute = _expanded_absolute(columns, candidate)
        if any(absolute[event] > rest[event] for event in absolute):
            continue
        body = candidate_events(columns, candidate)
        payload, trim, duration = _normalise_body(body)
        if not payload:
            continue
        name = f'exact_{len(shared)}'
        modules.append(ModuleSpec(
            name, payload=payload, duration=duration,
            metadata={'kind': 'exact', 'window_start': candidate.start,
                      'window_length': candidate.length, 'calls': candidate.calls,
                      'trim_leading': trim}))
        absolute_calls = tuple(columns[0].tick + call + trim for call in candidate.calls)
        calls.extend(DispatchCall(tick, name, duration=duration) for tick in absolute_calls)
        rest -= absolute
        used_ticks |= occupied
        shared.append({'name': name, 'start': candidate.start, 'length': candidate.length,
                       'calls': candidate.calls, 'absolute_calls': absolute_calls,
                       'covered_events': candidate.covered_events,
                       'unique_events': candidate.unique_events,
                       'saved_events': candidate.saved_events})

    if not shared:
        raise ValueError('no reusable generic exact modules selected')

    residual_counter = +rest
    residual_events = residual_counter.total()
    if residual_counter:
        first = min(t for t, _i, _k in residual_counter)
        body = Counter({(t - first, inst, key): count
                        for (t, inst, key), count in residual_counter.items()})
        payload, trim, duration = _normalise_body(body)
        modules.append(ModuleSpec('residual', payload=payload, duration=duration,
                                  metadata={'kind': 'residual', 'events': residual_events}))
        calls.append(DispatchCall(first + trim, 'residual', duration=duration))

    program = DispatchProgram(
        modules=tuple(modules), calls=tuple(calls),
        address_bits=max(1, (len(modules) - 1).bit_length()), coarse_step=4)
    scheduled = _expand_program_counter(program)
    if scheduled != source:
        missing = source - scheduled
        extra = scheduled - source
        raise ValueError(f'generic exact dispatch Counter mismatch: missing={missing} extra={extra}')

    world, stats = emit_dispatch_program(program)
    bounds = world_bounds(world)
    note_positions = [p for p, state in world.items()
                      if state.startswith('minecraft:note_block')]
    note_blocks = len(note_positions)
    repeaters = sum(state.startswith('minecraft:repeater') for state in world.values())
    if note_positions:
        ear = tuple((min(axis) + max(axis)) / 2 for axis in zip(*note_positions))
        radius = max(dist(ear, p) for p in note_positions)
    else:
        ear = (0.0, 0.0, 0.0)
        radius = 0.0

    stats.update(
        bounds,
        circuit='dense-lr-generic-dispatch-program',
        generic_exact=True,
        event_count_exact=True,
        source_events=source.total(),
        notes=source.total(),
        scheduled_counter=scheduled,
        residual_counter=residual_counter,
        residual_events=residual_events,
        shared_modules=len(shared),
        shared_events=sum(row['covered_events'] for row in shared),
        generic_modules=tuple(shared),
        note_blocks=note_blocks,
        repeaters=repeaters,
        ear=ear,
        radius=radius,
        volume=bounds['volume'],
    )
    return world, stats, program


__all__ = ['compile_generic_exact_candidate']
