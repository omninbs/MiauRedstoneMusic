"""Cost-aware selection of legacy and new LR strategies."""
from dataclasses import dataclass
from math import ceil, log2
from pathlib import Path


@dataclass(frozen=True)
class Strategy:
    name: str
    kind: str
    fixed_blocks: int
    per_event: float
    per_tick: float
    state_bits: int = 0
    requires_measurement: bool = False

    def estimate(self, *, events=0, ticks=0, modules=1):
        state = (1 << self.state_bits) if self.state_bits else 0
        return round(self.fixed_blocks + self.per_event * events
                     + self.per_tick * ticks + state + max(0, modules-1) * self.fixed_blocks)


STRATEGIES = (
    Strategy('compact-linear', 'linear', 0, 2.0, 1.0),
    Strategy('lr-loop', 'loop', 8, 0.5, 0.0, requires_measurement=True),
    Strategy('lr-branch', 'branch', 4, 1.0, 0.0),
    Strategy('lr-delayed-binary', 'counter', 12, 0.25, 0.0, 2, True),
    Strategy('lr-sync-cell', 'counter', 10, 0.25, 0.0, 3, True),
    Strategy('lr-shared-clock', 'clock', 14, 0.15, 0.0, 4, True),
)

METRICS = ('blocks', 'repeaters', 'supports', 'volume', 'radius', 'reset_blocks')
DEFAULT_WEIGHTS = dict(blocks=1.0, repeaters=0.25, supports=0.15,
                       volume=0.0001, radius=0.2, reset_blocks=0.5)


def rank(*, events, ticks, modules=1, measured=()):
    measured = set(measured)
    rows=[]
    for s in STRATEGIES:
        rows.append(dict(name=s.name, kind=s.kind,
                         estimated_blocks=s.estimate(events=events, ticks=ticks,
                                                    modules=modules),
                         measured=(not s.requires_measurement or s.name in measured),
                         state_bits=s.state_bits, estimate_kind='heuristic'))
    return sorted(rows, key=lambda r: (not r['measured'], r['estimated_blocks']))


def choose(*, events, ticks, modules=1, measured=(), preferred=()):
    rows = rank(events=events, ticks=ticks, modules=modules, measured=measured)
    preferred = set(preferred)
    if preferred:
        p = [r for r in rows if r['name'] in preferred and r['measured']]
        if p:
            return p[0]
    return next(r for r in rows if r['measured'])


def score_layouts(layouts, *, weights=None, required_capabilities=(), required_family=None,
                  max_radius=None, max_volume=None):
    weights = {**DEFAULT_WEIGHTS, **(weights or {})}
    if any(k not in METRICS for k in weights):
        raise ValueError('unknown layout score metric')
    result=[]
    required_capabilities=set(required_capabilities)
    for layout in layouts:
        if not layout.get('measured') or layout.get('compatible') is False:
            continue
        if required_family and layout.get('family') != required_family:
            continue
        if not required_capabilities.issubset(set(layout.get('capabilities',()))):
            continue
        if max_radius is not None and layout.get('radius',float('inf')) > max_radius:
            continue
        if max_volume is not None and layout.get('volume',float('inf')) > max_volume:
            continue
        if not layout.get('name') or 'blocks' not in layout or 'repeaters' not in layout:
            raise ValueError('measured layout needs name, blocks and repeaters')
        score=sum(float(weights.get(k,0))*float(layout.get(k,0)) for k in METRICS)
        result.append({**layout,'score':score,'score_weights':weights.copy()})
    return sorted(result,key=lambda r:(r['score'],r['blocks'],r['name']))


def schem_profile(path, name=None):
    """Read an LR .schem and return actual block/material/volume metrics."""
    from simulators.paper_verify.structure import load_structure, block_state
    path=Path(path)
    world={p:block_state(b) for p,b in load_structure(str(path)).items()}
    counts={}
    for state in world.values():
        bid=state.split(':',1)[-1].split('[',1)[0]
        counts[bid]=counts.get(bid,0)+1
    xs=[p[0] for p in world];ys=[p[1] for p in world];zs=[p[2] for p in world]
    size=(max(xs)-min(xs)+1,max(ys)-min(ys)+1,max(zs)-min(zs)+1)
    title=name or path.stem
    if '递增器' in title or '调度器' in title:
        family='counter'
    elif '循环' in title or '自闭链' in title:
        family='loop'
    elif '分支' in title:
        family='branch'
    elif '并轨' in title:
        family='parallel'
    elif '延迟器' in title:
        family='delay'
    else:
        family='other'
    capabilities=set()
    if family=='counter': capabilities.add('stateful')
    if '元胞自动机' in title: capabilities.add('synchronous')
    if '递增器' in title: capabilities.add('delayed-carry')
    if family=='loop': capabilities.add('cyclic')
    if family=='branch': capabilities.add('branching')
    if family=='parallel': capabilities.add('merge')
    return dict(name=title, family=family, capabilities=sorted(capabilities),
                measured=True, compatible=False, measurement_scope='standalone-template', source=str(path),
                blocks=len(world), repeaters=counts.get('repeater',0),
                supports=counts.get('smooth_stone',0), volume=size[0]*size[1]*size[2],
                size=size, bulbs=counts.get('waxed_copper_bulb',0),
                comparators=counts.get('comparator',0), palette=counts)


def profile_lr_directory(directory):
    """Profile existing LR schematics; preserves examples as measured options."""
    return [schem_profile(p) for p in sorted(Path(directory).glob('*.schem'))]


def trigger_candidates(starts, *, base_clock_blocks=0, per_state_blocks=4,
                       decode_per_output=2, independent_trigger_blocks=8,
                       measured=(), period_limit=None, tick_to_rt=2,
                       clock_periods_rt=(2, 4, 8, 16, 32), max_cells=8,
                       measured_costs=None, allow_irregular=True):
    """Compare legacy chain and clock candidates; estimates stay labelled."""
    starts=tuple(starts)
    if not starts:
        return []
    if any(type(t) is not int or t < 0 for t in starts):
        raise ValueError('activation ticks must be nonnegative integers')
    if tuple(sorted(set(starts))) != starts:
        raise ValueError('activation ticks must be sorted and unique')
    if any(type(v) is not int or v < 0 for v in
           (base_clock_blocks,per_state_blocks,decode_per_output,independent_trigger_blocks)):
        raise ValueError('block estimates must be nonnegative integers')
    if type(tick_to_rt) is not int or tick_to_rt < 1 or type(max_cells) is not int or max_cells < 1:
        raise ValueError('tick conversion and max cell count must be positive integers')
    if not clock_periods_rt or any(type(p) is not int or p < 1 for p in clock_periods_rt):
        raise ValueError('clock periods must be positive integers')
    rows=[dict(name='independent-lr-triggers',measured=False,estimate_kind='heuristic',
               blocks=independent_trigger_blocks*len(starts),state_bits=0)]
    periods=tuple(b-a for a,b in zip(starts,starts[1:]))
    regular=len(starts)>1 and len(set(periods))==1 and periods[0]>0
    needed_ticks=max(0,starts[-1]-starts[0])*tick_to_rt
    if allow_irregular and not regular and len(starts) > 1:
        gaps = tuple(p * tick_to_rt for p in periods)
        # A sparse decoder can address arbitrary ticks. It is deliberately
        # reported as a heuristic until a physical encoder/decoder is measured.
        rows.append(dict(name='lr-sparse-decoder', measured=False,
                         estimate_kind='heuristic', blocks=base_clock_blocks +
                         independent_trigger_blocks * len(starts) +
                         decode_per_output * len(set(gaps)), state_bits=0,
                         irregular=True, gaps_rt=list(gaps)))
    if regular and not (period_limit is not None and len(starts)>period_limit):
        names=set(measured);measured_costs=measured_costs or {}
        for cells in range(1,max_cells+1):
            for clock_rt in clock_periods_rt:
                state_period=1<<cells
                required=max(1,ceil((needed_ticks+1)/(state_period*clock_rt)))
                for name,cell_cost in (('lr-sync-cell',per_state_blocks),
                                       ('lr-delayed-binary',per_state_blocks+2)):
                    estimate=base_clock_blocks+12+cell_cost*cells+decode_per_output*len(starts)+3*(required-1)
                    info=measured_costs.get((name,cells,clock_rt))
                    if isinstance(info,dict):
                        measured_flag=info.get('measured') is True
                        blocks=info.get('blocks',estimate)
                    elif isinstance(info,int) and not isinstance(info,bool):
                        measured_flag=True;blocks=info
                    else:
                        measured_flag=name in names and cells==1 and clock_rt==clock_periods_rt[0]
                        blocks=estimate
                    rows.append(dict(name=name,measured=measured_flag,
                        estimate_kind='measured' if measured_flag else 'heuristic',blocks=int(blocks),
                        cells=cells,clock_period_rt=clock_rt,state_period=state_period,
                        required_cycles=required,period=periods[0]))
    return sorted(rows,key=lambda r:(not r['measured'],r['blocks'],r.get('cells',0),r.get('clock_period_rt',0)))
