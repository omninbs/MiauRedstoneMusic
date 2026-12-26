"""Logical T-flip-flop state planning shared by LR branch and schedulers."""
from dataclasses import dataclass


@dataclass(frozen=True)
class TStatePlan:
    activations: tuple
    initial: int = 0
    states: int = 2
    reset_at_end: bool = True

    def __post_init__(self):
        if self.states < 2 or not 0 <= self.initial < self.states:
            raise ValueError('invalid T-state range')
        if any(type(t) is not int or t < 0 for t in self.activations):
            raise ValueError('activation ticks must be nonnegative integers')
        if tuple(sorted(self.activations)) != self.activations:
            raise ValueError('activation ticks must be sorted')

    def state_at(self, tick):
        edges = sum(t <= tick for t in self.activations)
        return (self.initial + edges) % self.states

    def outputs(self, tick):
        return tuple(i for i in range(self.states) if self.state_at(tick) == i)

    def reset_edges(self):
        if not self.reset_at_end or not self.activations:
            return ()
        if self.state_at(self.activations[-1]) == self.initial:
            return ()
        return (self.activations[-1],)


def branch_state(activation_index, variants=2):
    """State selected by the nth activation for a multi-variant LR branch."""
    if activation_index < 0 or variants < 2:
        raise ValueError('invalid branch index or variant count')
    return activation_index % variants


def scheduler_state(activation_index, cells):
    """Ideal synchronous counter state, least-significant bulb first."""
    if activation_index < 0 or cells < 1:
        raise ValueError('invalid scheduler state')
    return tuple((activation_index >> bit) & 1 for bit in range(cells))
