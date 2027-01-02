"""Compile per-call voice masks into disjoint tests on reflected Gray bits."""
from dataclasses import dataclass
from functools import lru_cache

from .dispatch_ir import gray_encode


def cover(codes, bits):
    """Minimise a disjoint decision tree, skipping irrelevant bit tests."""
    @lru_cache(None)
    def visit(values, available):
        if not values:
            return ()
        if len(values)==1<<available.bit_count():
            return ((0,0),)
        choices = []
        for k in range(available.bit_length()):
            bit = 1<<k
            if not bit & available:
                continue
            low = frozenset(c for c in values if not c&bit)
            high = frozenset(c^bit for c in values if c&bit)
            if low==high:
                return visit(low,available^bit)
            pair = tuple((mask|bit,value|flag) for group,flag in ((low,0),(high,bit))
                         for mask,value in visit(group,available^bit))
            choices.append(pair)
        return min(choices,key=lambda p:(len(p),sum(m.bit_count() for m,v in p),p))
    return visit(frozenset(codes),(1<<bits)-1)


@dataclass(frozen=True)
class GrayProgram:
    codes: tuple
    terms: tuple
    hold: int

    @classmethod
    def compile(cls, masks, outputs):
        masks = tuple(masks)
        n = len(masks)
        if n<2 or n & (n-1) or outputs<1:
            raise ValueError('a complete binary cycle and at least one output are required')
        if any(type(m) is not int or not 0<=m<1<<outputs for m in masks):
            raise ValueError('invalid output mask')
        hold = 1
        while 2*hold<n and all(masks[j]==masks[j+hold] for j in range(0,n,2*hold)):
            hold *= 2
        bits = (n//hold).bit_length()-1
        codes = tuple(gray_encode(j//hold) for j in range(n))
        terms = tuple(cover({c for c,m in zip(codes,masks) if m>>i&1},bits)
                      for i in range(outputs))
        return cls(codes,terms,hold)

    def decode(self, code):
        return sum(1<<i for i,terms in enumerate(self.terms)
                   if any(code&mask==value for mask,value in terms))

    def groups(self, calls):
        if len(calls)!=len(self.codes):
            raise ValueError('Gray program cycle mismatch')
        masks = [self.decode(c) for c in self.codes]
        return [[t for t,m in zip(calls,masks) if m>>i&1] for i in range(len(self.terms))]

    def cascades(self):
        """Connect an output's last product to a more selective first product.

        Only the product before the OR is reusable. A middle voice with
        several products must receive and send through different products.
        A single product can extend and forward the very same pulse.
        """
        options = []
        for i,source in enumerate(self.terms):
            for k,(mask,value) in enumerate(source):
                if not mask:
                    continue
                for j,target in enumerate(self.terms):
                    if i==j:
                        continue
                    for t,(other,want) in enumerate(target):
                        if mask!=other and other&mask==mask and want&mask==value:
                            options.append((-mask.bit_count(),i,k,j,t))
        incoming,outgoing = {},{}
        for _,i,k,j,t in sorted(options):
            if i in outgoing or j in incoming:
                continue
            if (len(self.terms[i])>1 and i in incoming and incoming[i][1]==k or
                    len(self.terms[j])>1 and j in outgoing and outgoing[j][1]==t):
                continue
            end = j
            while end in outgoing:
                end = outgoing[end][0]
            if end==i:
                continue
            outgoing[i] = j,k
            incoming[j] = i,t
        for i in range(len(self.terms)):
            if i in incoming:
                continue
            while True:
                order = list(range(len(self.terms[i])))
                if i in incoming:
                    parent,first = incoming[i]
                    order.insert(0,order.pop(first))
                    source = parent,outgoing[parent][1]
                else:
                    source = None
                if i in outgoing:
                    child,last = outgoing[i]
                    order.remove(last)
                    order.append(last)
                yield i,order,source
                if i not in outgoing:
                    break
                i = child

    def fork(self):
        """Choose two incomparable single products with a common polarity."""
        choices = []
        for i,left in enumerate(self.terms):
            if len(left)!=1:
                continue
            a,u = left[0]
            for j,right in enumerate(self.terms[:i]):
                if len(right)!=1:
                    continue
                b,v = right[0]
                common = a & b & ~(u ^ v)
                if not common or common in (a,b):
                    continue
                # Return the shorter private arm towards the clock input.
                first,second = (i,j) if a.bit_count()<b.bit_count() else (j,i)
                choices.append((-common.bit_count(),first,second,common,u&common))
        if choices:
            return min(choices)[1:]

    def metadata(self):
        return dict(gray_codes=list(self.codes),gray_terms=self.terms,gray_hold=self.hold)
