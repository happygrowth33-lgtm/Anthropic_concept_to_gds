"""Identify one-site expansions for slew-limited inverters. Keep signal shapes unchanged."""
from pathlib import Path
from collections import Counter
import csv,re,sys,json
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import measure
dest=root/'measured/trunk'

def make(t,lib,out):
    orig=json.loads((dest/'summary.json').read_text())
    board=Path((t/'stage').read_text().strip())/'results/asap7/npu_flash_end/base'
    assert measure.sha(board/'6_final.def')==orig['digests']['6_final.def']
    assert measure.sha(lib)==json.loads((root/'measured/clock/landing.json').read_text())['lef_sha256']
    data=lib.read_text()
    masters={}
    for name,body in re.findall(r'^MACRO ((?:INVx[12]|DECAP\w+|FILLER\w*)_ASAP7_75t_R)\s*(.*?)^END \1\b',data,re.M|re.S):
        w,h=[round(float(x)*1000) for x in re.search(r'SIZE ([\d.]+) BY ([\d.]+)',body).groups()]
        assert w%54==0 and h==270
        pins={p:txt for p,txt in re.findall(r'^  PIN (\w+)\n(.*?)^  END \1',body,re.M|re.S)}
        masters[name.split('_')[0]]=w,pins
    assert masters['INVx1'][0]==162 and masters['INVx2'][0]==216
    for pin in ['A','Y']:
        assert masters['INVx1'][1][pin]==masters['INVx2'][1][pin]
    rows=list(csv.reader((out/'NPU-flash-slew-detail-KO.csv').open(encoding='utf-8-sig')))[1:]
    needed={r[3].split('/')[0] for r in rows if r[4]=='INVx1'}
    assert len(needed)==85
    targets={}
    with (board/'6_final.def').open() as f:
        for line in f:
            if line.startswith("COMPONENTS "):break
        for line in f:
            if line.startswith('END COMPONENTS'):break
            if not line.startswith('    - '):continue
            name,kind=line.split()[1:3]
            if name not in needed:continue
            assert kind=='INVx1_ASAP7_75t_R'
            x,y,ori=re.search(r'\+ PLACED \( (\d+) (\d+) \) (N|FS) ;',line).groups()
            targets[int(x)+162,int(y)]=[name,int(x),int(y),ori]
    assert len(targets)==85
    choices=[]
    blocked=[]
    with (board/'6_final.def').open() as f:
        for line in f:
            if line.startswith("COMPONENTS "):break
        for line in f:
            if line.startswith('END COMPONENTS'):break
            if not line.startswith('    - ') or '+ PLACED' not in line:continue
            x,y,ori=line.split('+ PLACED ( ')[1].replace(')','').split()[:3]
            if (int(x),int(y)) not in targets:continue
            cell=targets.pop((int(x),int(y)))
            name,kind=line.split()[1:3]
            if not kind.startswith(('DECAP','FILLER')):
                blocked.append([*cell,name,kind])
                continue
            assert ori==cell[-1]
            old=masters[kind.split('_')[0]][0]
            rem=old-54
            parts=[]
            for m in ['DECAPx6','DECAPx4','DECAPx2','DECAPx1','FILLER','FILLERxp5']:
                w=masters[m][0]
                for i in range(rem//w):
                    parts.append(m)
                    rem-=w
            assert rem==0
            choices.append([*cell,name,kind,old,','.join(parts) if parts else '-'])
    # A gap may contain a fixed cell. Leave it alone.
    blocked.extend([*c,'unknown','missing'] for c in targets.values())
    assert len(choices)+len(blocked)==85
    doc=dict(scope='Only the right neighbour may shrink. Data pins keep identical LEF shapes.',lef_sha256=measure.sha(lib),
        planned=len(choices),blocked=blocked,right_neighbours=Counter(row[5] for row in choices),
        decap_cells_removed=sum(row[5].startswith('DECAP') for row in choices),
        decap_cells_added=sum(row[-1].count('DECAP') for row in choices),
        new_instance_count=orig['components']-len(choices)+sum(len(row[-1].split(',')) for row in choices if row[-1]!='-'))
    (dest/'drive_plan.json').write_text(json.dumps(doc,indent=2)+'\n')
    (dest/'drive_plan.txt').write_text(''.join(' '.join(map(str,r))+'\n' for r in sorted(choices)))
    print(len(choices),len(blocked),doc['new_instance_count'],doc['right_neighbours'])
if __name__=='__main__':make(*map(Path,sys.argv[1:]))
