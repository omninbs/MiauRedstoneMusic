"""LR width-two folds. Ports at z=0 are free for external drivers/readers."""
from .loop import _dust
from .physical import _rep, _comp, _support


def _turn(w, z):
    w[1, 0, z] = _dust(north='side', west='side')
    w[0, 0, z] = _dust(north='side', east='side')


def folded_transmission(delay_rt, *, stages=None):
    """East lane goes south; west lane returns north. Read at (0,0,0)."""
    if type(delay_rt) is not int or delay_rt < 2:
        raise ValueError('fold requires an integer delay >= 2 rt')
    if stages is None:
        stages = (delay_rt + 7) // 8
    if type(stages) is not int or not 2 * stages <= delay_rt <= 8 * stages:
        raise ValueError('delay must fit both lanes')
    base, extra = divmod(delay_rt, 2 * stages)
    w = {}
    for i in range(2 * stages):
        x = int(i < stages)
        z = i + 1 if x else 2 * stages - i
        w[x, 0, z] = _rep('north' if x else 'south', base + int(i < extra))
    _turn(w, stages + 1)
    return _support(w), dict(input=(1, 0, 0), output=(0, 0, 0), delay_rt=delay_rt,
                             stages=stages, pulse_floor_rt=base + bool(extra))


def comparator_decay(stages=4):
    """Analog recirculation, not an isolated delay. Sample the falling edge.

    Drive right near dust via (1,0,0); read left via a northbound diode at
    (0,0,0). Near dust couples immediately. Each lap through both columns
    takes 2*stages rt and loses two levels at the two dust crossings.
    Use a sustained input when a continuous rather than pulsed tail is wanted.
    """
    if type(stages) is not int or stages < 1:
        raise ValueError('expected positive comparator column length')
    w = {(1, 0, 1): _dust(north='side', south='side', west='side'),
         (0, 0, 1): _dust(north='side', south='side', east='side')}
    for z in range(2, stages + 2):
        w[1, 0, z] = _comp('north')
        w[0, 0, z] = _comp('south')
    _turn(w, stages + 2)
    return _support(w), dict(input=(1, 0, 0), output=(0, 0, 0), stages=stages,
                             lap_rt=2 * stages, loss_per_lap=2)
