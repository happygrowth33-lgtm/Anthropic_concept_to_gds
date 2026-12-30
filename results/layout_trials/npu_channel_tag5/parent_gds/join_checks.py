"""Audit and combine complete DRC core records. Reject holes, conflicting cores, and area loss."""
import csv
import json
from pathlib import Path
import sys
from arrays import sha

NX, NY = 22, 265
W, H = 2598912, 31781568
HEADER = ['window','x1','y1','x2','y2','markers','rules','upper_only'] + [f'M{i}_dbu2' for i in range(1,10)]


def expected(k):
    j, i = divmod(k-1,NX)
    def edge(pos, n, limit):
        return pos * limit // n + int(pos == n)
    return (edge(i,NX,W), edge(j,NY,H), edge(i+1,NX,W), edge(j+1,NY,H))


def combine(folder, parts):
    assert parts[0]=='windows' and len(parts)==len(set(parts))
    gds = sha(folder/'npu_channel_parent.gds')
    read = json.loads((folder/'readback.json').read_text())
    assert read['gds_sha256']==gds==json.loads((folder/'stream.json').read_text())['sha256']
    assert read['dbu_nm']==0.25 and read['dimensions_nm']==[W//4,H//4]
    records, runs = {}, []
    for part in parts:
        path = folder/(part+'.csv')
        first, prev, matched, hits = None, None, 0, 0
        with path.open(newline='') as src:
            rows=csv.reader(src)
            assert next(rows)==HEADER
            for row in rows:
                vals=tuple(map(int,row))
                assert len(vals)==len(HEADER)
                k=vals[0]
                if first is None:first=k
                assert 1<=k<=NX*NY and (prev is None or k==prev+1), (part,k)
                prev=k
                assert vals[1:5]==expected(k) and vals[6:8]==(266,0), (part,k)
                assert vals[5]>=0 and min(vals[8:])>=0
                if k in records:
                    assert records[k]==vals, ('conflicting core',part,k)
                    matched+=1
                else:
                    assert k==len(records)+1, ('gap before',part,k)
                    records[k]=vals
                hits+=vals[5]
        assert first is not None and (matched>=NX if runs else first==1)
        runs.append(dict(part=part,first=first,last=prev,duplicates=matched,markers=hits,sha256=sha(path)))
    assert len(records)==NX*NY
    end=json.loads((folder/(parts[-1]+'.json')).read_text())
    assert end['gds_sha256']==gds and len(set(end['rule_ids']))==266
    assert end['window_sha256']==runs[-1]['sha256'] and end['markers']==runs[-1]['markers']
    assert end['first']==runs[-1]['first'] and end['last']==NX*NY
    assert all(v['devices']==0 for v in end['latchup'].values())
    assert end['marker_sha256']==sha(folder/(parts[-1]+'.jsonl'))
    area=sum((r[3]-r[1])*(r[4]-r[2]) for r in records.values())
    assert area==(W+1)*(H+1)
    totals=[sum(r[i] for r in records.values()) for i in range(8,17)]
    assert totals==read['merged_M1_to_M9_area_dbu2'], (totals,read['merged_M1_to_M9_area_dbu2'])
    markers=sum(r[5] for r in records.values())
    dst=folder/'coverage.csv'
    with dst.open('w',newline='') as out:
        writer=csv.writer(out,lineterminator='\n')
        writer.writerow(HEADER)
        writer.writerows(records.values())
    result=dict(scope='Trial parent routing and child pin metal only. No child interiors or transistors.',
                gds_sha256=gds,top=read['top'],windows=len(records),grid=[NX,NY],margin_um=2,
                rules_checked=266,upper_metals_only=0,markers=markers,
                repeated_cores_checked=sum(r['duplicates'] for r in runs),segments=runs,
                audited_core_area_dbu2=area,merged_M1_to_M9_area_dbu2=totals,
                independent_layer_area_match=True,coverage_sha256=sha(dst))
    (folder/'coverage.json').write_text(json.dumps(result,indent=2)+'\n')
    print('PARENT_CORES',len(records),'MATCHED',result['repeated_cores_checked'],'MARKERS',markers)
    return result


if __name__=='__main__':
    if not __debug__:raise RuntimeError('requires assertions')
    combine(Path(sys.argv[1]),sys.argv[2:])
