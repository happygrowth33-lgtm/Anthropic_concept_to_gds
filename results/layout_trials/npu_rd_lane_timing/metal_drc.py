"""Compare the two routed corridors. Report every added and removed marker."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys


def inspect(layout, result):
    import drc_asap7 as drc
    drc.start(str(layout))
    assert drc.DBU == 0.00025
    zones = {}
    for label, box in [('gate',(750,330000,6400,431000)), ('data',(2100,672750,16200,800250))]:
        counts = []
        windows = []
        left,bottom,right,top = box
        for start in range(bottom,top,26000):
            core = (left,start,right,min(start+26000,top))
            items, rules, area, partial = drc.window(tuple(x*4 for x in core))
            assert not partial
            print(label,core,len(rules),len(items),flush=True)
            windows.append(dict(core_nm=core, rules=len(rules), areas=area, markers=len(items)))
            counts.extend((origin, key, geometry) for key, origin, _, geometry in items)
        zones[label] = dict(windows=windows, markers=sorted(counts))
    with layout.open('rb') as stream:
        h=hashlib.sha256()
        for data in iter(lambda:stream.read(1 << 20), b''):
            h.update(data)
    result.write_text(json.dumps(dict(gds_sha256=h.hexdigest(),zones=zones))+'\n')


def compare(before, after, outfile):
    old, new = (json.loads(p.read_text()) for p in (before, after))
    assert old['gds_sha256'] != new['gds_sha256']
    result = dict(before=old['gds_sha256'], after=new['gds_sha256'],
                  scope='Two corridors only. Includes a 2 um halo at each window and excludes the separate latch-up check.')
    for label in ('gate','data'):
        a,b = old['zones'][label],new['zones'][label]
        assert [(w['core_nm'],w['rules']) for w in a['windows']] == [(w['core_nm'],w['rules']) for w in b['windows']]
        assert all(w['rules'] >= 260 for w in a['windows'])
        c,d = [Counter(map(tuple,z['markers'])) for z in (a,b)]
        result[label]=dict(windows=len(a['windows']),cores_nm=[w['core_nm'] for w in a['windows']],
                           rules=a['windows'][0]['rules'], before=sum(c.values()), after=sum(d.values()),
                           unchanged=sum((c&d).values()), added=sorted((d-c).elements()), removed=sorted((c-d).elements()))
        print(label, 'common', sum((c&d).values()), 'removed',sum((c-d).values()),'added',sum((d-c).values()))
    outfile.write_text(json.dumps(result,indent=2)+'\n')


if __name__ == '__main__':
    if sys.argv[1] == 'compare':
        compare(*map(Path,sys.argv[2:]))
    else:
        inspect(*map(Path,sys.argv[1:]))
