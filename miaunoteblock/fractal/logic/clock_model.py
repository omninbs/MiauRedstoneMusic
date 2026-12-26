"""Cost and timing model for shared LR clock candidates.

The model is deliberately separate from block emission: a physical clock is
accepted only after Paper confirms the candidate's edge timing and reset.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class ClockCandidate:
    cells: int
    period_rt: int
    clock_blocks: int
    state_blocks: int
    decode_blocks: int
    reset_blocks: int = 0
    fanout_blocks: int = 0
    name: str = 'lr-loop-sync-cell'

    @property
    def state_period(self):
        if self.cells < 1:
            raise ValueError('cells must be positive')
        return 1 << self.cells

    @property
    def period_ticks(self):
        return self.state_period * self.period_rt

    @property
    def blocks(self):
        return (self.clock_blocks + self.state_blocks + self.decode_blocks
                + self.reset_blocks + self.fanout_blocks)

    def supports(self, ticks, *, margin=0):
        return ticks + margin <= self.period_ticks


def candidates(max_cells=8, periods=(2, 4, 8, 16)):
    """Enumerate logical candidates; physical block counts are estimates.

    A loop clock is charged once, the synchronous cells once, and each output
    state tap separately.  Callers should replace these estimates with counts
    from a Paper-verified schematic before accepting a layout.
    """
    if max_cells < 1:
        raise ValueError('max_cells must be positive')
    out = []
    for cells in range(1, max_cells + 1):
        for period_rt in periods:
            if period_rt < 1:
                raise ValueError('period must be positive')
            out.append(ClockCandidate(
                cells=cells,
                period_rt=period_rt,
                clock_blocks=4 + 2 * period_rt,
                state_blocks=4 * cells,
                decode_blocks=2 * cells,
                reset_blocks=2,
                name='lr-loop-sync-cell'))
    return out


def choose(ticks, *, max_cells=8, periods=(2, 4, 8, 16), margin=0):
    """Return the smallest estimated candidate covering ``ticks``."""
    options = [c for c in candidates(max_cells, periods)
               if c.supports(ticks, margin=margin)]
    if not options:
        raise ValueError('clock state period too short')
    return min(options, key=lambda c: (c.blocks, c.cells, c.period_rt))
