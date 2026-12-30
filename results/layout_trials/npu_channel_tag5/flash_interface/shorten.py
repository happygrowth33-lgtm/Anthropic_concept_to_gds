"""Shorten M5 runs in the channel, preserving each pivot, both endpoints and every other route.

Consider moving the two M6 tracks together within the available M7 interval.
Only accept strictly shorter M5 runs. Final checks still require DRC and RCX.
"""
from collections import Counter, defaultdict
from pathlib import Path
import argparse
import json


def load(plan):
    rows = {}
    for line in plan.read_text().splitlines():
        net, layer, *coords = line.split()
        assert net not in rows and len(coords) == 7
        rows[net] = [layer, *map(int,coords)]
    assert len(rows)==2230
    return rows


def optimize(src, target):
    rows = load(src)
    old = load(src)
    lower, upper, horizontal, pivots = {}, {}, defaultdict(list), defaultdict(list)
    for net, (layer, x, y, b, v, lo, p, hi) in rows.items():
        if layer == "M7":
            assert x not in lower and b not in upper
            lower[x] = net
            upper[b] = net
        if lo:
            assert layer == "M7"
            if p:
                assert abs(b-x)==64 and hi-lo >= 128
                pivots[p].append(net)
                horizontal[lo].append((net,min(x,p),max(x,p)))
                horizontal[hi].append((net,min(b,p),max(b,p)))
            else:
                assert lo == hi
                horizontal[lo].append((net,min(x,b),max(x,b)))

    tracks = range(6596368,6598673,128)
    assert all(t in tracks for t in horizontal)
    def free(net,t,x,p):
        a,b = sorted((x,p))
        return all(n==net or b+104<=u or a>=v+104 for n,u,v in horizontal[t])

    def options(net):
        layer,x,y,b,v,lo,p,hi = rows[net]
        # Maintain 128 nm or more between opposing tips sharing an M7 track.
        left = rows[upper[x]][7]-128 if x in upper else max(tracks)
        right = rows[lower[b]][5]+128 if b in lower else min(tracks)
        for l in tracks:
            if l>left or not free(net,l,x,p):
                continue
            for h in tracks:
                if not 128<=h-l<hi-lo or h<right or not free(net,h,b,p):
                    continue
                if any(n!=net and h+128>rows[n][5] and l-128<rows[n][7] for n in pivots[p]):
                    continue
                yield (h-l, abs(l-lo)+abs(h-hi), abs((l+h)-(lo+hi)), l, h)

    bridges = [net for net, row in rows.items() if row[6]]
    assert len(bridges)==546
    moves=0
    while True:
        count=0
        for n in sorted(bridges,key=lambda n:(rows[n][5]-rows[n][7],n)):
            _,x,y,b,v,lo,p,hi=rows[n]
            if hi-lo==128:
                continue
            pick = min(options(n),default=None)
            if pick is None:
                continue
            l,h=pick[-2:]
            for t in (lo,hi):
                horizontal[t] = [r for r in horizontal[t] if r[0]!=n]
            horizontal[l].append((n,min(x,p),max(x,p)))
            horizontal[h].append((n,min(b,p),max(b,p)))
            rows[n][5],rows[n][7]=l,h
            count+=1
        moves+=count
        if not count:
            break
    for x in lower.keys() & upper.keys():
        if lower[x]!=upper[x]:
            assert rows[lower[x]][5]+128 <= rows[upper[x]][7]
    changed=[n for n in rows if rows[n]!=old[n]]
    assert all(rows[n][:5]==old[n][:5] and rows[n][6]==old[n][6]!=0 and
               rows[n][7]-rows[n][5]<old[n][7]-old[n][5] for n in changed)
    write="\n".join(" ".join(map(str,(n,*r))) for n,r in rows.items())+"\n"
    target.write_text(write)
    def distribution(db):
        return dict(sorted(Counter(db[n][7]-db[n][5] for n in bridges).items()))
    return dict(moves=moves, changed=len(changed),unchanged=len(rows)-len(changed),
                m5_old_nm=distribution(old),m5_new_nm=distribution(rows),
                m5_replaced_by_m7_nm=sum(old[n][7]-old[n][5]-rows[n][7]+rows[n][5] for n in changed))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("source","target","report"):
        parser.add_argument(key,type=Path)
    args=parser.parse_args()
    data=optimize(args.source,args.target)
    args.report.write_text(json.dumps(data,indent=2)+"\n")
    print(data)
