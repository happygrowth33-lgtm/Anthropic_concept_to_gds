"""Audit the five saved DRT marker reports through log iteration 25 (26 passes).
Find an exact minimum set of named signal nets incident on every marker. An
incident net is a review candidate. This does not establish routability.
"""
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from decimal import Decimal
from functools import lru_cache
from pathlib import Path


def parse(text):
    rows = Counter()
    for block in text.split('violation type: ')[1:]:
        fields = block.splitlines()
        rule = fields[0].strip()
        src = tuple(sorted(fields[1].strip().split('srcs: ')[1].split()))
        geom = re.fullmatch(r'bbox = \(([\d.]+), ([\d.]+)\) - \(([\d.]+), ([\d.]+)\) on Layer (\S+)', fields[2].strip())
        assert geom and src
        box = tuple(Decimal(n)*1000 for n in geom.groups()[:4])
        assert all(x==int(x) for x in box)
        rows[rule,geom[5],tuple(map(int,box)),src]+=1
    assert rows.total() == text.count('violation type:')
    return rows


def signals(row):
    return tuple(s[4:] for s in row[3] if s.startswith('net:'))


def min_cover(rows):
    edges = frozenset(signals(r) for r in rows)
    assert all(1<=len(e)<=2 and set(e).isdisjoint({'VDD','VSS','clk','rst_n'}) for e in edges)
    @lru_cache(None)
    def solve(remaining):
        if not remaining:
            return ()
        edge = min(remaining, key=lambda e:(len(e),e))
        best = []
        for n in edge:
            rest = frozenset(e for e in remaining if n not in e)
            best.append(tuple(sorted((n,)+solve(rest))))
        return min(best,key=lambda a:(len(a),a))
    picked = solve(edges)
    assert all(set(picked).intersection(e) for e in edges)
    assert all(any(set(picked).intersection(e)=={n} for e in edges) for n in picked)
    return picked


def short_distances(guide, rows):
    """Minimum L-infinity gap to the original same-layer guide of each shorted net."""
    wanted = {net for row in rows for net in signals(row)}
    guides = {}
    with guide.open() as src:
        for line in src:
            name = line.strip()
            if name not in wanted:
                continue
            assert name not in guides and next(src).strip() == '('
            guides[name] = []
            for item in src:
                if item.strip()==')':
                    break
                l,b,r,t,layer = item.split()
                guides[name].append((tuple(map(int,(l,b,r,t))),layer))
    assert wanted==guides.keys()

    def gap(one, other):
        a,b,c,d = one
        x,y,u,v = other
        return max(0,a-u,b-v,x-c,y-d)

    def distance(key, row):
        return min((gap(row[2],rect) for rect,z in guides[key] if z==row[1]),default=None)

    return {row:[distance(n,row) for n in signals(row)] for row in rows if row[0]=='Short'}


def audit(run, dest):
    base = run/'reports/asap7/hbf_dat/base'
    parts = re.split(r'\[INFO DRT-0195\] Start (\d+)\w\w [^\n]*iteration\.',(run/'flow.log').read_text())[1:]
    counts = {}
    for i, txt in zip(parts[::2],parts[1::2]):
        m = re.search(r'DRT-0199\]\s+Number of violations = (\d+)\.',txt)
        if m:
            counts[int(i)] = int(m[1])
    history = {}
    hashes = {}
    for n in (5,10,15,20,25):
        f = base/f'5_route_drc.rpt-{n}.rpt'
        history[n] = parse(f.read_text())
        assert history[n].total()==counts[n]
        hashes[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()
    last = history[25]
    assert last.total()==34 and counts[19]==109 and counts[26]==34
    ref = Path(__file__).parent/'measured/verify.log'
    macro = r'u_wr.bank\[1\].u_data.m.col\[0\].u_ram'
    p, = [r for r in ref.read_text().splitlines() if r.startswith('MACRO ') and r.split()[2]==macro]
    x,y,x1,y1 = map(int,p.split()[3:7])
    assert (x,y,x1,y1)==(108432,110160,209088,276048)
    cover = min_cover(last)
    nets = Counter(n for row in last.elements() for n in signals(row))
    low,bot = (min(row[2][i] for row in last) for i in (0,1))
    hi,top = (max(row[2][i] for row in last) for i in (2,3))
    assert x-1000<low<hi<x+1000 and y<bot<top<y1
    per_rule = Counter(r[0] for r in last.elements())
    per_layer = Counter(r[1] for r in last.elements())
    assert per_rule['Short']==14 and all(r[1]=='M6' for r in last if r[0]=='Short')
    guide = run/'results/asap7/hbf_dat/base/route.guide'
    offsets = short_distances(guide,last)
    overlap = Counter(offsets[r].count(0) for r in last.elements() if r[0]=='Short')
    assert overlap=={0:11,1:3}
    assert sum(v.count(None) for v in offsets.values())==2
    shared = {n:len(set(nets) & {k for r in v for k in signals(r)}) for n,v in history.items() if n<25}
    result = dict(source='hbf_dat_asap7_1000_cg_v4', snapshot_zero_based=25, completed_passes=26,
                  history_zero_based={n:counts[n] for n in range(27)}, rules=per_rule, layers=per_layer,
                  exact_predecessor_matches={n:(last & h).total() for n,h in history.items() if n!=25},
                  pin_edge=macro,edge_nm=x, marker_bounds_nm=[low,bot,hi,top], distinct_signals=len(nets),
                  guide_sha256=hashlib.sha256(guide.read_bytes()).hexdigest(),
                  M6_shorts_by_count_of_touching_guides=overlap, shared_signal_names=shared,
                  minimum_cover_size=len(cover), review_candidates=cover,
                  scope='Marker incidence only. No routing, timing or legality guarantee.', reports=hashes)
    dest.mkdir(exist_ok=True)
    (dest/'iteration25.json').write_text(json.dumps(result,indent=2)+'\n')
    with (dest/'iteration25.csv').open('w',newline='') as f:
        out = csv.writer(f,lineterminator='\n')
        out.writerow(['rule','layer','x1_nm','y1_nm','x2_nm','y2_nm','sources','review_nets','same_at_20','same_at_15','short_M6_gap1_nm','short_M6_gap2_nm'])
        for row in sorted(last.elements(),key=lambda r:(r[2][1],r[2][0],r[0],r[3])):
            typ,layer,rect,src = row
            out.writerow([typ,layer,*rect,' '.join(src),' '.join(n for n in signals(row) if n in cover),
                          int(row in history[20]),int(row in history[15]),
                          *['no M6 guide' if d is None else d for d in offsets.get(row,('',''))]])
    print({k:v for k,v in result.items() if k not in ('reports','history_zero_based','review_candidates')})
    return result


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('requires Python assertions')
    audit(*(Path(x) for x in sys.argv[1:]))
