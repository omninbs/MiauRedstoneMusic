"""Synchronous copper chain. Indices start at 1; state is physical light, not logical data."""


def period(i):
    if type(i) is not int or i < 1:
        raise ValueError('positive bit index required')
    return 1 << i.bit_length()


def state(i, t):
    period(i)
    if type(t) is not int or t < 0:
        raise ValueError('nonnegative clock required')
    return int(((t-1) & i) != i)


def edges(i):
    return [t for t in range(1, period(i)+1) if state(i,t) > state(i,t-1)]


def intervals(i):
    e = edges(i)
    return [b-a for a,b in zip(e, e[1:]+[e[0]+period(i)])]


def vector_period(n):
    """Cycle of the synchronous n-cell state vector.

    The physical LR cell chain advances all bulbs from one common clock edge;
    unlike a ripple counter, its complete state vector repeats after 2**n
    edges.  Individual-bit ``period(i)`` remains available for compatibility.
    """
    if type(n) is not int or n < 1:
        raise ValueError('positive cell count required')
    return 1 << n


def simulate_counter(n, ticks):
    vector_period(n)
    if type(ticks) is not int or ticks < 0:
        raise ValueError('nonnegative clock required')
    return [[(t >> bit) & 1 for bit in range(n)] for t in range(ticks + 1)]


def simulate(n, ticks):
    period(n)
    if type(ticks) is not int or ticks < 0:
        raise ValueError('nonnegative clock required')
    row = [0]*n
    rows = [row]
    for _ in range(ticks):
        row = [1 ^ a ^ b for a,b in zip(row, [0]+row)]
        rows.append(row)
    return rows


def transitions(n, ticks):
    """(clock, bit, lit) at each simultaneous bus rise, including falling light."""
    period(n)
    for t in range(1,ticks+1):
        for i in range(1,n+1):
            if state(i,t) != state(i,t-1):
                yield t,i,state(i,t)
