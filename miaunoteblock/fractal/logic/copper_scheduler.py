"""Offline copper dispatch scheduler and T-trigger simulator.

This module models only the timing contract from ``docs/RSSKILL.md``: a copper
bulb toggles on a 0→1 edge, ignores a sustained high signal, and therefore must
see a low tick before the next pulse.  Copper bulbs are stateful endpoints, not
conductors; no wiring or signal propagation is inferred here.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence, Tuple

from .dispatch_ir import DispatchCall, DispatchProgram, gray_bits, gray_encode, ordered_calls


# RSSKILL §6.5: a copper bulb is a stateful endpoint, never a conductor.
COPPER_BULB_IS_CONDUCTOR = False


class DelaySplit(tuple):
    """Tuple-compatible ``(coarse, fine)`` delay decomposition."""

    __slots__ = ()

    def __new__(cls, coarse: int, fine: int):
        return tuple.__new__(cls, (coarse, fine))

    coarse = property(lambda self: self[0])
    fine = property(lambda self: self[1])


def decompose_delay(delay: int, coarse_step: int = 4) -> DelaySplit:
    """Split a non-negative delay into coarse chunks and a fine remainder."""
    if type(delay) is not int or delay < 0:
        raise ValueError("delay must be a non-negative integer")
    if type(coarse_step) is not int or coarse_step < 1:
        raise ValueError("coarse_step must be a positive integer")
    return DelaySplit(*divmod(delay, coarse_step))


# Names used by older callers and by the paper tests.
split_delay = decompose_delay
coarse_fine_delay = decompose_delay


@dataclass(frozen=True)
class ScheduledCall:
    """A call annotated with decoder address and physical delay pieces."""

    call: DispatchCall
    address: int
    gray_address: int
    gray_bits: Tuple[int, ...]
    delay: int
    coarse: int
    fine: int
    previous_tick: Optional[int] = None
    requires_falling_edge: bool = False

    @property
    def tick(self) -> int:
        return self.call.tick

    @property
    def module(self):
        return self.call.module


@dataclass(frozen=True)
class TTriggerResult:
    """Trace produced by :func:`simulate_t_trigger`."""

    states: Tuple[int, ...]
    rising_edges: Tuple[int, ...]
    falling_edges: Tuple[int, ...]
    final_state: int
    valid_pulses: bool

    def __iter__(self):
        # Convenient ``states, edges = result`` style without losing metadata.
        return iter(self.states)


def schedule_calls(program: DispatchProgram) -> Tuple[ScheduledCall, ...]:
    """Sort calls and attach Gray addresses plus coarse/fine delay parts."""
    if not isinstance(program, DispatchProgram):
        raise TypeError("schedule_calls expects a DispatchProgram")
    calls = ordered_calls(program)
    width = program.address_bits or max(1, (len(program.modules) - 1).bit_length())
    result: List[ScheduledCall] = []
    previous: Optional[int] = None
    for call in calls:
        delay = call.tick if previous is None else call.tick - previous
        # Calls were sorted, so a negative delay indicates a malformed custom
        # iterable only; retaining the check makes the contract explicit.
        if delay < 0:
            raise ValueError("calls must be chronological")
        address = call.address if call.address is not None else program.address_for(call.module)
        if address >= (1 << width):
            raise ValueError("module address does not fit address_bits")
        coarse, fine = decompose_delay(delay, program.coarse_step)
        result.append(ScheduledCall(
            call=call,
            address=address,
            gray_address=gray_encode(address),
            gray_bits=gray_bits(address, width),
            delay=delay,
            coarse=coarse,
            fine=fine,
            previous_tick=previous,
            # A one-tick pulse occupies [tick, tick+1).  The next rising edge
            # is legal only after at least one low tick.
            requires_falling_edge=previous is not None and call.tick - previous < 2,
        ))
        previous = call.tick
    return tuple(result)


build_schedule = schedule_calls
compile_schedule = schedule_calls


def pulse_signal(activation_ticks: Iterable[int], *, end_tick: Optional[int] = None) -> Tuple[bool, ...]:
    """Build a one-tick-high signal from absolute activation ticks.

    Overlapping activations intentionally remain high only once.  Consequently
    adjacent activations have no intervening falling edge, exactly as a copper
    bulb experiences in-game.
    """
    ticks = tuple(activation_ticks)
    if any(type(t) is not int or t < 0 for t in ticks):
        raise ValueError("activation ticks must be non-negative integers")
    stop = (max(ticks) + 1) if ticks else 0
    if end_tick is not None:
        if type(end_tick) is not int or end_tick < 0:
            raise ValueError("end_tick must be a non-negative integer")
        stop = max(stop, end_tick)
    signal = [False] * stop
    for tick in ticks:
        signal[tick] = True
    return tuple(signal)


def simulate_t_trigger(
    signal: Sequence[bool], *, initial: int = 0, states: int = 2,
    reset_ticks: Iterable[int] = (),
) -> TTriggerResult:
    """Simulate a copper-bulb T trigger from a sampled signal.

    State is recorded after each tick.  Only a false→true transition toggles;
    high→high is deliberately ignored.  ``reset_ticks`` restore state zero at
    the beginning of those ticks and do not themselves count as a rising edge.
    """
    if states < 2 or type(states) is not int:
        raise ValueError("states must be an integer >= 2")
    if type(initial) is not int or not 0 <= initial < states:
        raise ValueError("initial state outside state range")
    reset = set(reset_ticks)
    if any(type(t) is not int or t < 0 for t in reset):
        raise ValueError("reset ticks must be non-negative integers")
    values = tuple(bool(v) for v in signal)
    current = initial
    previous = False
    trace: List[int] = []
    rising: List[int] = []
    falling: List[int] = []
    for tick, active in enumerate(values):
        if tick in reset:
            current = initial
        if active and not previous:
            current = (current + 1) % states
            rising.append(tick)
        elif previous and not active:
            falling.append(tick)
        trace.append(current)
        previous = active
    return TTriggerResult(tuple(trace), tuple(rising), tuple(falling), current,
                          all(r < f for r, f in zip(rising[1:], falling[1:])))


def simulate_t_state(
    activation_ticks: Iterable[int], *, initial: int = 0, states: int = 2,
    reset_tick: Optional[int] = None, end_tick: Optional[int] = None,
) -> TTriggerResult:
    """Offline state transition simulation for scheduled activations."""
    ticks = tuple(activation_ticks)
    signal = pulse_signal(ticks, end_tick=(
        end_tick if end_tick is not None else
        (max(max(ticks, default=-1) + 2, reset_tick + 1) if reset_tick is not None else None)
    ))
    resets = () if reset_tick is None else (reset_tick,)
    return simulate_t_trigger(signal, initial=initial, states=states, reset_ticks=resets)


simulate_t_flip_flop = simulate_t_trigger
simulate_t_transitions = simulate_t_state


def schedule_program(program: DispatchProgram) -> dict:
    """Return a serializable schedule report for a dispatch program."""
    entries = schedule_calls(program)
    reset_tick = program.inferred_reset_tick
    return {
        "calls": entries,
        "reset_tick": reset_tick,
        "empty_branches": tuple(m.name for m in program.empty_branches),
        "falling_edge_required": tuple(e.tick for e in entries if e.requires_falling_edge),
        "copper_bulb_is_conductor": COPPER_BULB_IS_CONDUCTOR,
    }


def simulate_program(program: DispatchProgram, *, end_tick: Optional[int] = None) -> TTriggerResult:
    """Simulate the program's launch pulses and its declared reset tick."""
    if not isinstance(program, DispatchProgram):
        raise TypeError("simulate_program expects a DispatchProgram")
    report = schedule_program(program)
    ticks = tuple(entry.tick for entry in report["calls"])
    stop = end_tick
    if stop is None:
        stop = max(report["reset_tick"] + 1, max(ticks, default=-1) + 2)
    return simulate_t_state(ticks, reset_tick=report["reset_tick"], end_tick=stop)


__all__ = [
    "COPPER_BULB_IS_CONDUCTOR", "DelaySplit", "ScheduledCall", "TTriggerResult", "decompose_delay",
    "split_delay", "coarse_fine_delay", "schedule_calls", "build_schedule",
    "compile_schedule", "pulse_signal", "simulate_t_trigger", "simulate_t_state",
    "simulate_t_flip_flop", "simulate_t_transitions", "schedule_program",
    "simulate_program",
]
