"""Concurrent-note decomposition for LR candidates.

This layer does not place blocks. It gives the LR compiler a deterministic way
of splitting a large chord into several equivalent logical branches or a
Conveyor-style fan-out candidate. The event order and multiplicity are kept
exactly; physical capacities remain explicit estimates until Paper-tested.
"""
from dataclasses import dataclass
from math import ceil
from typing import Iterable, Sequence


@dataclass(frozen=True)
class ParallelGroup:
    tick: int
    index: int
    notes: tuple


def split_chord(notes: Sequence, capacity: int = 3) -> tuple[tuple, ...]:
    """Split one chord into stable capacity-sized groups without deduplication."""
    if type(capacity) is not int or capacity < 1:
        raise ValueError('parallel capacity must be a positive integer')
    ordered = tuple(notes)
    return tuple(ordered[i:i + capacity] for i in range(0, len(ordered), capacity))


def split_parallel_events(events: Iterable[tuple[int, Sequence]], capacity: int = 3) -> tuple[ParallelGroup, ...]:
    """Split ``(tick, chord)`` events while preserving tick and note multiplicity."""
    result = []
    for tick, notes in events:
        if type(tick) is not int or tick < 0:
            raise ValueError('event ticks must be nonnegative integers')
        for index, group in enumerate(split_chord(notes, capacity)):
            result.append(ParallelGroup(tick, index, group))
    return tuple(result)


def expand_parallel_events(groups: Iterable[ParallelGroup]) -> tuple[tuple[int, object], ...]:
    """Flatten groups back to ``(tick, note)`` tuples, preserving duplicates."""
    result = []
    for group in groups:
        result.extend((group.tick, note) for note in group.notes)
    return tuple(result)


def concurrency_plan(peak: int, *, branch_capacity: int = 3,
                     conveyor_capacity: int = 30,
                     branch_fixed_blocks: int = 4,
                     conveyor_fixed_blocks: int = 24) -> dict:
    """Compare logical copies with a Conveyor-style fan-out estimate.

    ``conveyor_capacity`` is an explicit research target, not a validated
    production promise. The returned plan is safe to consume in reports and
    can only enter production after a measured candidate is supplied.
    """
    if type(peak) is not int or peak < 0:
        raise ValueError('peak chord size must be a nonnegative integer')
    for value in (branch_capacity, conveyor_capacity, branch_fixed_blocks, conveyor_fixed_blocks):
        if type(value) is not int or value < 1:
            raise ValueError('concurrency costs and capacities must be positive integers')
    branches = ceil(peak / branch_capacity) if peak else 0
    branch_blocks = branches * branch_fixed_blocks
    conveyor_blocks = conveyor_fixed_blocks + ceil(peak / conveyor_capacity) if peak else 0
    return {
        'peak_notes': peak,
        'branch_capacity': branch_capacity,
        'branch_copies': branches,
        'branch_estimated_blocks': branch_blocks,
        'conveyor_capacity_target': conveyor_capacity,
        'conveyor_estimated_blocks': conveyor_blocks,
        'conveyor_measured': False,
        'recommended': 'branch-copies' if branch_blocks <= conveyor_blocks else 'conveyor-candidate',
        'estimate_kind': 'heuristic',
    }
