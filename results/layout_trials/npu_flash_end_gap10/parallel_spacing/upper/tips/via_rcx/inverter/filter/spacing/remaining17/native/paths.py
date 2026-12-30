"""Index actual OpenSTA paths at the original block constraints, before the pin-budget replay."""
from pathlib import Path
import csv,json,re,sys
if not __debug__:raise ValueError('Assertions must be enabled')
def extract(stage,out):
    doc=json.loads((out/'timing.json').read_text())
    rows=[]
    for c in ('TT','SS','FF'):
        metrics=doc['corners'][c]['metrics']
        log=(stage/c/f'signoff_{c}.txt').read_text()
        found=[]
        for m in re.finditer(r'^Startpoint: (\S+)[\s\S]*?^Endpoint: (\S+)[\s\S]*?^Path Group: (\S+)\nPath Type: (\w+)[\s\S]*?^\s*([0-9.-]+)\s+slack \((VIOLATED|MET)\)',log,re.M):
            start,end,group,mode,v,status=m.groups()
            assert (float(v)<0)==(status=='VIOLATED')
            found.append([c,mode,group,start,end,v,status,log.count('\n',0,m.start())+1,log.count('\n',0,m.end())+1])
        assert len(found)==6 and len({tuple(p[1:3]) for p in found})==6
        for mode,key in [('max','setup_wns_ps'),('min','hold_wns_ps')]:
            assert min(float(p[5]) for p in found if p[1]==mode)==metrics[key]
        rows.extend(found)
    with (out/'paths.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow('corner mode group start end slack_ps status log_first_line log_last_line'.split())
        w.writerows(rows)
    print(len(rows),'reported paths')
if __name__=='__main__':extract(*map(Path,sys.argv[1:]))
