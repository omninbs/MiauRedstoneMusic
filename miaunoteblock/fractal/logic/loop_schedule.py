"""Expand the recorded, ordered loop tails of a physical voice."""
def loops(voice):
    if 'loops' in voice:
        return voice['loops']
    if voice.get('loop_sites'):
        return [dict(boxes=voice['loop_sites'],length=voice['loop_strikes'],offsets=[0])]
    return []


def execution_groups(voice):
    """Yield physical counts, then offsets from each site's first attack."""
    entries = loops(voice)
    plain = voice['boxes']-sum(e['boxes'] for e in entries)
    if plain<0:
        raise ValueError('loop sites exceed voice')
    if plain:
        yield plain,[0]
    for e in entries:
        n,length,starts = e['boxes'],e['length'],e['offsets']
        if (n<=0 or n%2 or length<5 or not starts or starts[0]!=0 or
                any(b-a<length+6 for a,b in zip(starts,starts[1:]))):
            raise ValueError('invalid sustain schedule')
        for phase in (0,1):
            yield n//2,[t+k for t in starts for k in range(0,length-phase,2)]


def event_count(voice):
    return len(voice['calls'])*sum(n*len(offsets) for n,offsets in execution_groups(voice))
