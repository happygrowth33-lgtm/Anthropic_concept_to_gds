"""Evaluate the proposed 32+1 shift policy. This is not a physical via count or repair RTL."""
from itertools import combinations
from math import ceil


def mapping(width, defective):
    if len(defective)>1:
        return None
    start=min(defective,default=width)
    return [i+int(i>=start) for i in range(width)]


def reference():
    # hbf_base_die.sv:88-107, split even/odd np_* between the two core paths.
    outgoing={'nc':1+3+7+17+3,'nd':1+7+5+1,'ni':1+7+5+1152}
    incoming={'nc_ready':1,'nr_ready':1,'np':3*64,'nq':1+1152}
    directions=[sum(outgoing.values()),sum(incoming.values())]
    g=32
    paths=16*2
    sizes={g}|{n%g for n in directions if n%g}
    single=double=0
    for width in sorted(sizes):
        physical=set(range(width+1))
        assert mapping(width,set())==list(range(width))
        for n in physical:
            table=mapping(width,{n})
            assert table==sorted(physical-{n}) and len(set(table))==width
            single+=1
        for a,b in combinations(physical,2):
            assert mapping(width,{a,b}) is None
            double+=1
    return {'outgoing':outgoing,'incoming':incoming,'per_path':directions,'paths':paths,
            'logical_bits':paths*sum(directions),'spares':paths*sum(ceil(n/g) for n in directions),
            'group_sizes':sorted(sizes),'single_positions':single,'double_pairs':double}


if __name__=='__main__':
    print(reference())
