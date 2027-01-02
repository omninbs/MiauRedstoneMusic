"""Physical backends for :mod:`dispatch_ir` programs.

``emit_gray_dispatch`` routes finite synchronous programs through live
Gray gates. The asynchronous ``emit_dispatch_program`` below retains its
separate readout probes and tap-based playback.

The emitter deliberately stays separate from candidate discovery and the older
LR layouts.  It reuses ``program.compile_program`` for the proven note-bank
geometry, then adds a real, supported redstone control plane to the same world:

* one shared launch pulse and chronological delay trunk;
* delay decomposition materialized as real repeaters (coarse + fine);
* per-call copper-bulb T cells programmed to the call's Gray address;
* comparators directly reading every copper bulb;
* explicit falling-edge pulse cells (observer output is a 2 gt / 1 rt pulse).

The Gray readouts share the launch stone with the music program. Each call has
its own state cell. Their outputs are probes and do not drive the music taps.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Dict, Tuple

from ..bricks import comparator, repeater, wire_state
from .dispatch_ir import DispatchProgram, ModuleSpec
from .copper_scheduler import schedule_calls
from .physical import STONE, _support

Coord = Tuple[int, int, int]
World = Dict[Coord, str]


def _bulb(lit: bool = False, powered: bool = False) -> str:
    return ("minecraft:waxed_copper_bulb[lit=%s,powered=%s]" %
            (str(bool(lit)).lower(), str(bool(powered)).lower()))


def _observer(facing: str) -> str:
    return f"minecraft:observer[facing={facing},powered=false]"


def _dust(*, east="none", west="none", north="none", south="none") -> str:
    return wire_state(west, east, north, south, 0)


def _put(world: World, pos: Coord, state: str) -> None:
    if pos in world:
        raise ValueError(f"dispatch emitter overlap at {pos}")
    world[pos] = state


def _module_name(program: DispatchProgram, call) -> str:
    module = call.module
    if isinstance(module, ModuleSpec):
        return module.name
    if isinstance(module, str):
        return module
    if type(module) is int and 0 <= module < len(program.modules):
        return program.modules[module].name
    raise ValueError(f"invalid module reference {module!r}")


def _bank(program: DispatchProgram) -> dict:
    """Return note-bank payloads understood by ``compile_program``.

    A physical module payload is a tuple/list of ``(offset, instrument, key)``.
    Empty modules remain valid scheduler targets and simply contribute no note
    bank entry.
    """
    bank = {}
    for module in program.modules:
        if module.empty:
            continue
        payload = tuple(module.payload)
        events = []
        for event in payload:
            if not isinstance(event, (tuple, list)) or len(event) < 3:
                raise ValueError(
                    f"module {module.name!r} payload must contain (tick, instrument, key) events")
            tick, inst, key = event[:3]
            if type(tick) is not int or tick < 0 or type(inst) is not int or type(key) is not int:
                raise ValueError(f"invalid physical event in module {module.name!r}: {event!r}")
            events.append((tick, inst, key))
        if events and min(t for t, _, _ in events) != 0:
            raise ValueError(f"module {module.name!r} must start at offset zero")
        bank[module.name] = events
    return bank


def _delay_repeaters(delay: int, coarse_step: int):
    """Yield Minecraft repeater delays that exactly sum to ``delay`` rt."""
    if not 1 <= coarse_step <= 4:
        raise ValueError("physical coarse_step must be within Minecraft repeater delay 1..4")
    coarse, fine = divmod(delay, coarse_step)
    yield from (coarse_step for _ in range(coarse))
    if fine:
        yield fine


def _emit_control(program: DispatchProgram, world: World, source: Coord) -> dict:
    scheduled = schedule_calls(program)
    width = program.address_bits or max(1, (len(program.modules) - 1).bit_length())
    if width < 1:
        width = 1

    sx, sy, sz = source
    # Leave the music bank on +z.  The physical scheduler lives on the -z side
    # and branches from the already powered launch stone.
    # Keep the control plane well below the music lanes.  A vertical repeater
    # spine makes this an actual branch from the shared launch stone rather than
    # an unrelated metadata-only schedule.
    trunk_z = sz - 20
    _put(world, (sx, sy, sz - 1), repeater(1, "south"))
    for z in range(sz - 2, trunk_z, -1):
        _put(world, (sx, sy, z), repeater(1, "south"))
    _put(world, (sx, sy, trunk_z), STONE)

    x = sx
    previous_tick = 0
    cells = []
    coarse_repeaters = 0
    fine_repeaters = 0
    by_tick = defaultdict(list)
    for entry in scheduled:
        by_tick[entry.tick].append(entry)

    for tick in sorted(by_tick):
        gap = tick - previous_tick
        for delay in _delay_repeaters(gap, program.coarse_step):
            x -= 1
            _put(world, (x, sy, trunk_z), repeater(delay, "west"))
            if delay == program.coarse_step:
                coarse_repeaters += 1
            else:
                fine_repeaters += 1
        x -= 1
        tap = (x, sy, trunk_z)
        _put(world, tap, STONE)

        # The branch observer guarantees a finite pulse with a real falling edge
        # even when the shared trunk remains powered for a stretched repeater pulse.
        pulse = (x, sy, trunk_z - 1)
        _put(world, pulse, _observer("south"))

        for ordinal, entry in enumerate(by_tick[tick]):
            lane_x = x - 3 * ordinal
            if ordinal:
                # Same-tick calls share the same tap but receive independent cells.
                for bx in range(x - 1, lane_x - 1, -1):
                    _put(world, (bx, sy, trunk_z - 2), _dust(east="side", west="side"))
            bus_x = lane_x
            # Dust bus is fed from the observer's output-side conductor through a
            # repeater, and every bit repeater taps the bus from its north edge.
            _put(world, (bus_x, sy, trunk_z - 2), _dust(north="side", south="side"))
            for bit_index, bit in enumerate(entry.gray_bits):
                bz = trunk_z - 3 - bit_index
                _put(world, (bus_x, sy, bz), _dust(north="side", south="side", west="side"))
                rpos = (bus_x - 1, sy, bz)
                bpos = (bus_x - 2, sy, bz)
                cpos = (bus_x - 3, sy, bz)
                _put(world, rpos, repeater(1, "west"))
                # Program the desired post-pulse state: every call pulse toggles
                # the cell exactly once, so initial state is the complement.
                _put(world, bpos, _bulb(not bool(bit), False))
                # Comparator faces west: its main input is east, directly
                # against the copper bulb (bulbs are non-conductors and are
                # read as block entities, never used as a signal bridge).
                _put(world, cpos, comparator("west"))
            cells.append({
                "tick": entry.tick,
                "module": entry.call.module_name,
                "address": entry.address,
                "gray_address": entry.gray_address,
                "gray_bits": tuple(entry.gray_bits),
                "delay": entry.delay,
                "coarse": entry.coarse,
                "fine": entry.fine,
                "tap": tap,
                "pulse": pulse,
                "requires_falling_edge": entry.requires_falling_edge,
            })
        # Reserve horizontal room for the complete Gray decoder cell before
        # the next tap.  This keeps comparator/bulb lanes disjoint even when a
        # later timing gap happens to land on an earlier lane's x coordinate.
        x -= 3 * width + 4
        previous_tick = tick

    _support(world)
    return {
        "cells": cells,
        "address_bits": width,
        "coarse_repeaters": coarse_repeaters,
        "fine_repeaters": fine_repeaters,
        "control_source": source,
        "control_branch_lead_rt": 1,
    }


def emit_dispatch_program(program: DispatchProgram):
    """Compile a :class:`DispatchProgram` into a real Minecraft block world.

    Returns ``(world, stats)``.  Note modules use the existing exact tap-program
    renderer; scheduler state/timing/Gray decoding is emitted as a physical
    control plane in the same world and shares its launch pulse.
    """
    if not isinstance(program, DispatchProgram):
        raise TypeError("emit_dispatch_program expects a DispatchProgram")

    bank = _bank(program)
    schedule = []
    for call in program.calls:
        name = _module_name(program, call)
        if name in bank and bank[name]:
            schedule.append((call.tick, name))

    if schedule:
        from .program import compile_program
        world, music = compile_program(bank, schedule)
        source = (0, 0, 0)
    else:
        world = {
            (-2, 0, 0): "minecraft:lever[face=wall,facing=west,powered=false]",
            (-1, 0, 0): _observer("west"),
            (0, 0, 0): STONE,
        }
        music = {"lever": (-2, 0, 0), "lead_gt": 2, "notes": 0,
                 "blocks": len(world), "routes": []}
        source = (0, 0, 0)

    control = _emit_control(program, world, source)
    note_positions = [p for p, state in world.items()
                      if state.startswith("minecraft:note_block")]
    if any((x, y + 1, z) in world for x, y, z in note_positions):
        raise ValueError("dispatch emitter placed a block above a note block")

    stats = dict(music)
    stats.update(
        circuit="dispatch-program-physical",
        physical_scheduler=True,
        gray_drives_music=False,
        music_trigger='program taps with local pulse filters',
        scheduler_kind="shared coarse/fine trunk + copper T cells + comparator Gray readout",
        reset_tick=program.inferred_reset_tick,
        empty_branches=tuple(m.name for m in program.empty_branches),
        dispatch_cells=control["cells"],
        address_bits=control["address_bits"],
        coarse_repeaters=control["coarse_repeaters"],
        fine_repeaters=control["fine_repeaters"],
        control_source=control["control_source"],
        control_branch_lead_rt=control["control_branch_lead_rt"],
        copper_bulb_is_conductor=False,
        blocks=len(world),
        paper_validation="pending",
    )
    return world, stats


compile_dispatch_program = emit_dispatch_program

def _shared_outputs(voices, masks, *, union=True):
    """Factor simultaneous copies, retaining every launch of each attack."""
    from collections import Counter

    frames = [Counter() for _ in masks]
    grouped = defaultdict(Counter)
    for lane,voice in enumerate(voices):
        if not union:
            flags = sum(1<<j for j,mask in enumerate(masks) if mask>>lane&1)
            grouped[flags].update(voice)
            continue
        for frame,mask in zip(frames,masks):
            if mask>>lane&1:
                frame.update(voice)
    peak = Counter()
    for frame in frames:
        peak |= frame
    for event,n in sorted(peak.items()):
        for copy in range(n):
            flags = sum(1<<j for j,frame in enumerate(frames) if frame[event]>copy)
            grouped[flags][event] += 1
    outputs = [sum(1<<k for k,flags in enumerate(grouped) if flags>>j&1)
               for j in range(len(masks))]
    return list(grouped.values()),outputs


def emit_gray_dispatch(program: DispatchProgram, *, period: int, cycles: int, width=40,
                       share_outputs=True, cascade=True, fork=True, shutters=False):
    """Lower a synchronous DispatchProgram to real Gray-controlled voices.

    The physical address is the Gray-coded instruction ordinal. Module
    addresses identify output lanes. Multiple lanes can play at one address.
    The finite counter performs its own reset after the full cycle.
    With shutters=True also compare piston-muted simultaneous attacks
    against the best electronic layout, including all wiring and supports.
    """
    from collections import Counter
    from .gray_bank import GrayBank
    from .gray_shutter import GrayShutterBank
    from .multi_lr import place

    if (type(cycles) is not int or cycles not in (4,8,16,32)
            or type(period) is not int or not 43<=period<=150):
        raise ValueError('unsupported Gray clock')
    if program.reset_tick is not None and program.reset_tick!=period*cycles:
        raise ValueError('Gray dispatch only resets after the complete cycle')
    payloads = _bank(program)
    addresses = {}
    instructions = [Counter() for _ in range(cycles)]
    score = Counter()
    for entry in schedule_calls(program):
        call = entry.call
        slot,offset = divmod(call.tick,period)
        if offset or not 0<=slot<cycles or call.reset:
            raise ValueError('call outside synchronous Gray program')
        name = _module_name(program,call)
        if name not in program.module_map:
            raise ValueError('undeclared Gray module')
        if addresses.setdefault(entry.address,name)!=name:
            raise ValueError('conflicting module targets for one address')
        if name in payloads:
            instructions[slot][entry.address] += 1
            score.update((call.tick+t,i,k) for t,i,k in payloads[name])
    if not score:
        raise ValueError('no audible Gray outputs')
    # Parallel copies preserve repeated calls to one module in one slot.
    lanes = [(addr,copy) for addr in sorted(addresses)
             for copy in range(max(inst[addr] for inst in instructions))]
    masks = [sum(1<<j for j,(addr,copy) in enumerate(lanes) if inst[addr]>copy)
             for inst in instructions]
    voices = [Counter(payloads[addresses[a]]) for a,_ in lanes]
    starts = [j*period for j in range(cycles)]
    def route(parts,outputs,chain=False,split=False,mechanical=False):
        bank = (GrayShutterBank(parts,outputs) if mechanical else
                GrayBank(parts,outputs,cascade=chain,fork=split))
        if split and not bank.fork:
            return None
        if chain and not any(src for _,_,src in bank.flow):
            return None
        if bank.expand(starts)!=score:
            raise ValueError('Gray outputs differ from the address program')
        w,m = place(score,[(bank,starts)],width,0)
        count = len(m['sites'])
        costs = (count,len(w)-count,sum('repeater[' in s for s in w.values()),
                 m['volume'],m['volume']-len(w))
        m.update(physical_masks=outputs,physical_outputs=len(parts))
        return w,m,costs

    world,meta,initial = route(voices,masks)
    candidates = [(voices,masks,False)]
    best = initial
    if share_outputs and len(voices)>1:
        for union in (True,False):
            parts,outputs = _shared_outputs(voices,masks,union=union)
            if len(parts)>=len(voices) and sum(p.total() for p in parts)>=initial[0]:
                continue
            candidates.append((parts,outputs,True))
    shared = False
    for parts,outputs,merged in candidates:
        for chain,split in ((False,False),(True,False),(False,True)):
            if not (cascade if chain else fork if split else merged):
                continue
            try:
                candidate = route(parts,outputs,chain,split)
            except ValueError:
                continue  # A larger fan may have no collision-free placement.
            if candidate is None:
                continue
            w,m,costs = candidate
            if m['radius']<46 and costs<best and all(a<=b for a,b in zip(costs,initial)):
                world,meta,best,shared = w,m,costs,merged
    if shutters:
        for parts,outputs,merged in candidates:
            try:
                w,m,costs = route(parts,outputs,mechanical=True)
            except ValueError:
                continue
            if m['radius']<46 and costs<best and all(a<=b for a,b in zip(costs,best)):
                world,meta,best,shared = w,m,costs,merged
    meta.update(circuit='gray-dispatch',physical_scheduler=True,gray_drives_music=True,
                scheduler_kind='Gray program',output_lanes=lanes,
                shared_outputs=shared,
                module_addresses=addresses,output_masks=masks)
    return world,meta


__all__ = ["emit_dispatch_program", "compile_dispatch_program", "emit_gray_dispatch"]
