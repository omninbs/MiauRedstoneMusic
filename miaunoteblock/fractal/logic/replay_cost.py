"""Bound chord fan-out and compare the cost of replaying the remaining voices."""
from collections import Counter

from .dense_score import delay_tracks


def capped_plan(score, calls, limits):
    """Re-mine each call pattern after the previous bank returns its overflow.

    At most three voices fit on one row on the same tick. A rejected voice
    remains available at *all* its original times, including duplicate notes.
    """
    if len(calls) != len(limits) or any(n < 1 for n in limits):
        raise ValueError('one positive row budget per replay bank required')
    rest = score.copy()
    modules = []
    for starts, rows in zip(calls, limits):
        used = Counter()
        body = Counter()
        for t,i,k in sorted(rest):
            room = 3*rows - used[t]
            if not room or not rest[t,i,k]:
                continue
            count = min(room, *(rest[t+u,i,k] for u in starts))
            if count:
                body[t,i,k] = count
                used[t] += count
                for u in starts:
                    rest[t+u,i,k] -= count
        if body:
            modules.append((body, starts))
            rest = +rest
    if rest:
        modules.append((rest, [0]))
    return modules


def estimate(modules):
    """Screen layouts cheaply. Only the final placed blocks decide the winner."""
    boxes = sum(body.total() for body,_ in modules)
    repeaters = 0
    for body,starts in modules:
        repeaters += (starts[-1]+3)//4
        for track in delay_tracks(body):
            last = 0
            for t,_ in track:
                repeaters += (t-last+3)//4
                last = t
    # Each repeater needs support. Ignore turns and control ramps here.
    return boxes*(2*boxes+2*repeaters), boxes


def economy_plans(score, seed):
    """Try a range of fan-out limits, including trimming sparse outer lanes."""
    banks = [(body,s) for body,s in seed if len(s)>1]
    if not banks:
        return
    # Count how many chords actually need each outer row in each bank.
    demand = []
    for body,_ in banks:
        chords = Counter(t for t,_,_ in body.elements())
        demand.append([sum(size>offset for size in chords.values())
                       for offset in range(0,max(chords.values()),3)])
    calls = [s for _,s in banks]
    seen = set()
    for end in range(len(calls), max(0,len(calls)-3), -1):
        profiles = [tuple(min(cap,len(d)) for d in demand[:end]) for cap in (1,2,3,4)]
        if end >= 3:
            profiles.append((1, *profiles[1][1:-1], 1))
        for minimum in (2, 6, 10, 16):
            limits = tuple(max(1,sum(f>=minimum for f in d)) for d in demand[:end])
            profiles.append(limits)
            # Favor the high-use inner banks while keeping the first and
            # last sparse playback groups on just one row each.
            if end >= 3:
                profiles.append((1, *limits[1:-1], 1))
        for limits in profiles:
            if limits in seen:
                continue
            seen.add(limits)
            group = capped_plan(score, calls[:end], limits)
            yield estimate(group), limits, group
