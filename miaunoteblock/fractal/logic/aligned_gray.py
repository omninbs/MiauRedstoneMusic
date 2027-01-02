"""Build complete physical Gray programs starting with edited tone copies."""
from collections import Counter, defaultdict

from .aligned_lr import edited_links
from .gray_bank import GrayBank


def program_for_links(score, links, period, cycles, outputs=4):
    """Map confirmed copies to clock phases, then attach matching unisons.

    A selective mask needs an edited seed. Additional lanes join that voice
    only if every occurrence of the tone copy agrees with the entire mask.
    """
    if cycles not in (4,8,16,32) or not 43<=period<=150:
        raise ValueError('unsupported Gray clock')
    seeds = set()
    for (a,b,i,k),n in links.items():
        if (b-a)%period==0 and 0<=a<b<period*cycles:
            seeds.update((a%period,i,k,c) for c in range(n))
    if not seeds:
        return None
    lanes = defaultdict(int)
    for (t,i,k),n in sorted(score.items()):
        j,phase = divmod(t,period)
        if not 0<=j<cycles:
            continue
        for copy in range(n):
            lane = phase,i,k,copy
            lanes[lane] |= 1<<j
    confirmed = {lanes[lane] for lane in seeds if lane in lanes}
    # An exact, always-on voice needs no address literals. Sharing the
    # clock also avoids a separate linear bank for unchanged attacks.
    confirmed.add((1<<cycles)-1)
    groups = defaultdict(Counter)
    for (phase,i,k,copy),mask in lanes.items():
        if mask in confirmed and mask.bit_count()>1:
            groups[mask][phase,i,k] += 1
    chosen = sorted(groups,key=lambda m:-(m.bit_count()-1)*groups[m].total())[:outputs]
    if not chosen:
        return None
    calls = [j*period for j in range(cycles)]
    masks = [sum(1<<i for i,m in enumerate(chosen) if m>>j&1) for j in range(cycles)]
    bank = GrayBank([groups[m] for m in chosen],masks)
    played = bank.expand(calls)
    rest = score-played
    if played+rest!=score:
        raise ValueError('overdrawn Gray copy')
    return [(bank,calls)]+([(rest,[0])] if rest else [])


def clock_candidates(links,last):
    """Recover a synchronous clock even when no adjacent calls share a tone.

    Only already aligned copies vote. The multiplier counts physical
    instructions crossed by one such copy, including silent addresses.
    """
    gaps = Counter()
    for (a,b,i,k),copies in links.items():
        if b>a:
            gaps[b-a] += copies
    direct = Counter({gap:n for gap,n in gaps.items() if 43<=gap<=150})
    spanning = Counter()
    for gap,copies in gaps.items():
        for steps in range(2,min(31,gap//43)+1):
            period,rem = divmod(gap,steps)
            if rem==0 and period<=150 and last<32*period:
                spanning[period] += copies
    for period in dict.fromkeys(p for votes in (direct,spanning) for p,_ in votes.most_common(3)):
        yield period,direct[period],spanning[period]


def refine_gray(score, incumbent, errors, *, links=None):
    """Price a complete decoder and the unshared residual against the winner."""
    from .multi_lr import place

    links = edited_links(score) if links is None else links
    if not score:
        return incumbent
    best = incumbent
    for period,direct,spanning in clock_candidates(links,max(score)[0]):
        for cycles in (4,8,16,32):
            if max(score)[0]>=cycles*period or (cycles>4 and max(score)[0]<cycles*period//2):
                continue
            parts = program_for_links(score,links,period,cycles)
            if not parts:
                continue
            count = sum(b.total() for b,_ in parts)
            if best and count>best[0][0]:
                continue
            bank,starts = parts[0]
            chained = GrayBank(bank.voices,[bank.program.decode(c) for c in bank.program.codes],
                               cascade=True)
            options = [parts]
            if any(src for _,_,src in chained.flow):
                options.append([(chained,starts),*parts[1:]])
            if bank.program.fork():
                masks = [bank.program.decode(c) for c in bank.program.codes]
                fork = GrayBank(bank.voices,masks,fork=True)
                options.append([(fork,starts),*parts[1:]])
            widths = dict.fromkeys((40,best[0][-1] if best else 56,32,56))
            for layout,width in ((plan,w) for plan in options for w in widths):
                try:
                    world,meta = place(score,layout,width,0)
                except ValueError as exc:
                    errors.append(f'Gray decoder {cycles} x {period}: {exc}')
                    continue
                if meta['radius']>=46:
                    continue
                size = len(world)
                reps = sum('repeater[' in state for state in world.values())
                rank = (count,size,reps,meta['radius'],meta['volume'],0,width)
                if best:
                    n,total,rp,_,vol,*_ = best[0]
                    if (rank>=best[0] or size-count>total-n or reps>rp or
                            meta['volume']>vol or meta['volume']-size>vol-total):
                        continue
                meta.update(width=width,clearance_pad=0,pack_delays=True,
                            scheduler_kind='Gray program',gray_drives_music=True,
                            gray_alignment=dict(period=period,cycles=cycles,
                                                candidates=links.total(),votes=direct,
                                                spanning_votes=spanning))
                best = rank,world,meta
    return best
