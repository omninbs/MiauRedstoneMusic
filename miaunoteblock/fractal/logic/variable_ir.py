"""Logical IR for variable-length LR calls.

This is deliberately geometry-free: it records shared content, side-specific
prefix/tail content, arbitrary absolute call ticks, and explicit empty tails.
The emitter can later map these nodes to T-trigger/decoder/branch templates.
"""
from collections import Counter


def _events(columns, start, length):
    return [
        (start + offset, tone, tuple(attrs))
        for offset in range(length)
        for tone, copies in sorted(columns[start + offset].items())
        for attrs in copies
    ]


def build_variable_branch_ir(columns, candidate):
    """Build a two-call branch IR from ``discover_candidate_window`` output."""
    if not candidate or 'shared' not in candidate:
        raise ValueError('variable candidate is required')
    starts = tuple(candidate['starts'])
    lengths = tuple(candidate['lengths'])
    shared = candidate['shared']
    if len(starts) != 2 or len(lengths) != 2:
        raise ValueError('variable candidate must have two calls')
    sa, sb = starts
    la, lb = lengths
    oa, ob, common = shared['offset_a'], shared['offset_b'], shared['length']
    if min(sa, sb, la, lb, oa, ob, common) < 0 or common < 1:
        raise ValueError('invalid shared variable window')
    nodes = []
    for index, (start, length, offset) in enumerate(((sa, la, oa), (sb, lb, ob))):
        prefix_len = offset
        tail_start = offset + common
        tail_len = max(0, length - tail_start)
        nodes.append({
            'kind': 'branch-call', 'call_index': index, 'activation_tick': start,
            'prefix': {'start': start, 'length': prefix_len,
                       'events': _events(columns, start, prefix_len)},
            'shared': {'start': start + offset, 'length': common,
                       'events': _events(columns, start + offset, common)},
            'tail': {'start': start + tail_start, 'length': tail_len,
                     'empty': tail_len == 0,
                     'events': _events(columns, start + tail_start, tail_len)},
        })
    from .t_state import TStatePlan
    t_plan = TStatePlan(tuple(sorted((sa, sb))), states=2, reset_at_end=True)
    return {
        'kind': 'variable-lr-branch',
        'activations': [sa, sb],
        'shared': {'offset_a': oa, 'offset_b': ob, 'length': common},
        'branches': nodes,
        'empty_branch_count': sum(node['tail']['empty'] for node in nodes),
        'trigger': {'kind': 'T-cycle', 'states': 2,
                    'activation_ticks': [sa, sb], 'decoder': 'shared-window+tail',
                    'state_at_activation': [t_plan.state_at(sa), t_plan.state_at(sb)],
                    'reset_edges': list(t_plan.reset_edges())},
        'estimate_kind': 'logical-ir',
    }


def expand_variable_branch_ir(ir):
    """Expand IR into absolute detailed event tuples, preserving multiplicity."""
    result = Counter()
    for branch in ir.get('branches', ()):
        for section in ('prefix', 'shared', 'tail'):
            for tick, tone, attrs in branch[section]['events']:
                result[(tick, *tone, *attrs)] += 1
    return result


def _section_columns(branch, section):
    """Return timing-preserving columns for one IR section.

    Empty leading/trailing ticks are intentionally retained from the IR length;
    otherwise a physical branch could play early when a prefix/tail starts or
    ends with rests.
    """
    data = branch[section]
    length = int(data.get('length', 0))
    if length <= 0:
        return []
    start = int(data['start'])
    columns = [[] for _ in range(length)]
    for tick, tone, _attrs in data['events']:
        offset = tick - start
        if not 0 <= offset < length:
            raise ValueError('section event falls outside declared IR length')
        columns[offset].append(tuple(tone[:2]))
    return columns


def _merge_world(target, source, conflicts):
    for pos, block in source.items():
        old = target.get(pos)
        if old is not None and old != block:
            conflicts.append({'pos': pos, 'old': old, 'new': block})
        else:
            target[pos] = block


def _parallel_lanes(columns, capacity=3):
    """Split arbitrarily dense columns into aligned physical lanes.

    ``patterns.note_column`` has a hard capacity of three simultaneous notes.
    This helper preserves every note and every tick by distributing each chord
    across deterministic lane copies rather than silently truncating it.
    """
    from .concurrency import split_chord
    peak = max((len(column) for column in columns), default=0)
    lane_count = max(1, (peak + capacity - 1) // capacity)
    lanes = [[[] for _ in columns] for _ in range(lane_count)]
    for tick, column in enumerate(columns):
        groups = split_chord(tuple(column), capacity)
        for lane, group in enumerate(groups):
            lanes[lane][tick] = list(group)
    return lanes


def build_shared_branch_blueprint(ir, z_gap=4):
    """Build a geometry blueprint that places shared hardware once.

    The shared prefix is emitted once at z=0. Each non-empty tail gets a
    branch-cell slice on its own z lane; the final T-trigger/decoder connection
    remains an explicit pending edge in the blueprint. No duplicated shared
    note blocks are counted as shared hardware.
    """
    if type(z_gap) is not int or z_gap < 2:
        raise ValueError('z_gap must be an integer >= 2')
    branches = ir.get('branches', ())
    if not branches or not branches[0]['shared']['events']:
        raise ValueError('IR has no shared section')
    from .patterns import build_branch
    shared_columns = _section_columns(branches[0], 'shared')
    shared_lanes = _parallel_lanes(shared_columns)
    lane_gap = max(4, z_gap)
    world = {}
    shared_results = []
    conflicts = []
    for lane, columns in enumerate(shared_lanes):
        result = build_branch(columns, None, z0=lane * lane_gap)
        _merge_world(world, result.world, conflicts)
        shared_results.append(result)
    tails = []
    for index, branch in enumerate(branches):
        tail_columns = _section_columns(branch, 'tail')
        if not tail_columns:
            tails.append({'call_index': branch['call_index'], 'empty': True,
                          'activation_tick': branch['activation_tick'], 'world': {},
                          'note_blocks': 0, 'lanes': len(shared_lanes)})
            continue
        tail_lanes = _parallel_lanes(tail_columns)
        tail_world = {}
        for lane, tail in enumerate(tail_lanes):
            prefix = shared_lanes[min(lane, len(shared_lanes)-1)]
            shell = build_branch(prefix, tail, z0=(lane * lane_gap) + (index + 1) * lane_gap * 2)
            tail_x = shell.tail_start[0] if shell.tail_start else -10**9
            # Keep only the branch tail cell and its supporting gate pieces;
            # the shared phrase remains emitted once above.
            selected = {pos: block for pos, block in shell.world.items()
                        if pos[0] <= tail_x}
            _merge_world(tail_world, selected, conflicts)
        _merge_world(world, tail_world, conflicts)
        tails.append({'call_index': branch['call_index'], 'empty': False,
                      'activation_tick': branch['activation_tick'],
                      'world': tail_world,
                      'note_blocks': sum(v.startswith('minecraft:note_block')
                                         for v in tail_world.values()),
                      'lanes': len(tail_lanes)})
    collisions = len(world) != len(set(world))
    shared_blocks = sum(len(result.world) for result in shared_results)
    shared_notes = sum(sum(v.startswith('minecraft:note_block')
                           for v in result.world.values()) for result in shared_results)
    return {
        'kind': 'shared-variable-branch-blueprint',
        'world': world,
        'shared': {'columns': len(shared_columns), 'blocks': shared_blocks,
                   'note_blocks': shared_notes, 'lanes': len(shared_lanes)},
        'tails': tails,
        'z_gap': z_gap,
        'collisions': collisions or bool(conflicts),
        'collision_details': conflicts[:32],
        'trigger_edges_pending': len(branches),
        'shared_hardware': True,
        'estimate_kind': 'physical-blueprint; trigger wiring pending',
    }


def compile_variable_candidate(song, ir):
    """Compile an exact variable-LR candidate through the tap-program emitter.

    Shared content is one bank entry called at each absolute occurrence. Unique
    prefixes/tails and residual events receive separate addresses. Calls use the
    existing arbitrary-time tap + copper-lamp conditioner implementation.
    """
    from collections import Counter
    from .dispatch_ir import DispatchCall, DispatchProgram, ModuleSpec
    from .dispatch_emitter import emit_dispatch_program

    branches = ir.get('branches', ())
    if len(branches) != 2:
        raise ValueError('variable LR compiler currently expects two calls')
    source_tones = Counter((n.tick, n.instrument, n.key) for n in song.notes)
    branches_expected = Counter()
    for branch in branches:
        for section in ('prefix', 'shared', 'tail'):
            for tick, tone, _attrs in branch[section]['events']:
                branches_expected[(tick, tone[0], tone[1])] += 1
    if any(branches_expected[event] > source_tones[event]
           for event in branches_expected):
        raise ValueError('variable IR branches overlap beyond source multiplicity')

    bank, schedule = {}, []
    def add_section(name, section, start_tick):
        events = section.get('events', ())
        if not events:
            return
        first = min(event[0] for event in events)
        phrase = [(tick-first, tone[0], tone[1]) for tick,tone,_attrs in events]
        bank[name] = phrase
        schedule.append((start_tick + first - section['start'], name))

    for branch in branches:
        add_section(f"prefix-{branch['call_index']}", branch['prefix'],
                    branch['prefix']['start'])
    shared = branches[0]['shared']
    def signature(section):
        return sorted((tick-section['start'], tuple(tone))
                      for tick,tone,_attrs in section.get('events', ()))
    if any(signature(branch['shared']) != signature(shared) for branch in branches[1:]):
        raise ValueError('shared section differs between calls')
    add_section('shared', shared, shared['start'])
    if 'shared' in bank:
        for branch in branches[1:]:
            schedule.append((branch['shared']['start'], 'shared'))
    for branch in branches:
        add_section(f"tail-{branch['call_index']}", branch['tail'],
                    branch['tail']['start'])

    residual = source_tones - branches_expected
    if residual:
        first = min(event[0] for event in residual)
        bank['residual'] = [(tick-first, inst, key)
                            for (tick,inst,key),count
                            in sorted(residual.items()) for _ in range(count)]
        schedule.append((first, 'residual'))
    if not schedule:
        raise ValueError('variable LR candidate has no executable calls')
    schedule.sort()
    # Verify the address schedule's exact absolute tone multiset before placing
    # any blocks; count-only checks would miss duplicate or mistimed calls.
    from collections import Counter as _Counter
    scheduled_events = _Counter()
    for call_tick, address in schedule:
        for offset, inst, key in bank[address]:
            scheduled_events[(call_tick + offset, inst, key)] += 1
    expected_events = _Counter((n.tick, n.instrument, n.key) for n in song.notes)
    if scheduled_events != expected_events:
        raise ValueError('compiled LR schedule differs from source event multiset')
    modules = tuple(ModuleSpec(name, payload=tuple(events),
                               duration=max((event[0] for event in events), default=0) + 1)
                    for name, events in bank.items())
    program = DispatchProgram(
        modules=modules,
        calls=tuple(DispatchCall(tick, name) for tick, name in schedule),
        address_bits=max(1, (len(modules) - 1).bit_length()),
        coarse_step=4,
    )
    world, stats = emit_dispatch_program(program)
    expected = sum(source_tones.values())
    if stats['notes'] != expected:
        raise ValueError('compiled LR schedule event count differs from source')
    shared_event_count = sum(len(branch['shared']['events'])
                             for branch in branches) // len(branches)
    unique_address_events = sum(len(events) for events in bank.values())
    stats.update(circuit='dense-lr-variable-program', variable_lr=True,
                 activations=list(ir['activations']), shared_length=shared['length'],
                 shared_event_count=shared_event_count,
                 source_events=expected, event_count_exact=True,
                 empty_branch_count=ir['empty_branch_count'],
                 unique_address_events=unique_address_events,
                 scheduler_kind='finite tapped delay + copper-lamp pulse conditioning',
                 state_clock='arbitrary-tick static schedule; no free-running counter',
                 physical_validation='Paper replay pending')
    return world, stats


def build_physical_branch_candidates(ir):
    """Create geometry candidates using the existing copper-lamp branch cell.

    This intentionally emits one candidate per call instead of claiming that
    shared prefix hardware has already been merged. It is a concrete physical
    starting point for the later T-trigger/decoder placer and reports the
    empty-tail branch explicitly.
    """
    from .patterns import build_branch
    candidates = []
    for branch in ir.get('branches', ()):
        prefix = _section_columns(branch, 'prefix') + _section_columns(branch, 'shared')
        if not prefix:
            continue
        tail = _section_columns(branch, 'tail')
        prefix_lanes = _parallel_lanes(prefix)
        tail_lanes = _parallel_lanes(tail) if tail else []
        lane_count = max(len(prefix_lanes), len(tail_lanes), 1)
        world = {}
        launches = []
        reports = []
        for lane in range(lane_count):
            prefix_lane = (prefix_lanes[lane] if lane < len(prefix_lanes)
                           else [[] for _ in prefix])
            tail_lane = tail_lanes[lane] if lane < len(tail_lanes) else None
            result = build_branch(prefix_lane, tail_lane, z0=lane * 4)
            overlap = set(world).intersection(result.world)
            if overlap:
                raise ValueError('parallel LR branch lanes collide')
            world.update(result.world)
            launches.extend(result.launch)
            reports.append(result.report())
        candidates.append({
            'call_index': branch['call_index'],
            'activation_tick': branch['activation_tick'],
            'world': world,
            'launch': launches,
            'report': {'lanes': lane_count, 'lane_reports': reports,
                       'blocks': len(world),
                       'note_blocks': sum(v.startswith('minecraft:note_block')
                                          for v in world.values())},
            'empty_tail': not bool(tail),
            'estimate_kind': 'physical-template-candidate',
            'shared_hardware': False,
        })
    return candidates
