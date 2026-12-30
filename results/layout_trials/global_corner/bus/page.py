"""Generate an offline, self-contained Korean view of the per-input measurements."""
from pathlib import Path
import csv,json,sys
from collections import defaultdict

def build(out,combined=False):
    d=Path(__file__).resolve().parent/'measured'
    summary=json.loads((d/('combined.json' if combined else 'timing.json')).read_text())
    ref=summary['latest']
    cases=['before',ref]
    block={c:[next(r['block'] for r in summary['checks'] if (r['corner'],r['variant'])==(c,m)) for m in cases] for c in ('TT','FF','SS')}
    data=defaultdict(list)
    with (out/'NPU-edge-A-paths-KO.csv').open(encoding='utf-8-sig') as f:
        for row in list(csv.reader(f))[1:]:
            c=row[0]
            i=len(data[c])
            assert row[1]==f'f_d[{i}]' and row[2]==f'lane[{i//512}].u_f.m.col[{i%512//128}].u_ram/wdata[{i%128}]'
            data[c].append([float(row[j]) for j in (5,6,8,9,10,11,3,4)])
    for c,paths in data.items():
        assert len(paths)==2048
        for k,m in enumerate(cases):
            t=next(r['bus'] for r in summary['checks'] if (r['corner'],r['variant'])==(c,m))
            assert [sum(p[j+k]<0 for p in paths) for j in (0,2,4)]==[t[i] for i in ('common_fail','own_fail','hold_fail')]
    p=summary['physical'][ref]
    assert all(sum(v[7] for v in x)==p['removed'] for x in data.values())
    payload=json.dumps(dict(block=block,data=data),separators=(',',':'))
    page=Path(__file__).with_name('view.html').read_text()
    for key,value in [('PAYLOAD',payload),('EDITED',f"{p['affected']:,}"),('REMOVED',f"{p['removed']:,}"),
                      ('CELLS',f"{p['after']:,}"),('EXTRA','쓰기 제어 경로에서도 버퍼 10개를 추가로 줄였습니다. ' if combined else ''),
                      ('PHASE','제어 경로 포함' if combined else ('홀드 여유 보완' if ref=='hold' else '2차 조정'))]:
        page=page.replace('@@'+key+'@@',value)
    assert '@@' not in page
    (out/'NPU-edge-A-timing-KO.html').write_text(page)
    print('OK',ref,len(page),len(data)*2048)
if __name__=='__main__':build(Path(sys.argv[1]),'--combined' in sys.argv)
