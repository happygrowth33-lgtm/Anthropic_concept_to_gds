"""Compare completed data and clock buffer experiments at the R2 read-lane boundary."""
import csv
import json
import re
import sys
import shutil
from pathlib import Path
from lane_compare import check_file


def compare(root):
    out=Path(__file__).resolve().parent
    ref=json.loads((out/'lane_slack.json').read_text())
    rows=[]
    completed={}
    common=check_file(root/'paths/inputs.sha256')
    for config,view in [('original','baseline'),('r2','r2')]:
        info=ref[view]
        d=dict(trial=config,extra_buffers=0,setup_ps=info['setup_ps'],hold_ps=info['hold_ps'],tns_ps=info['setup_tns_ps'])
        for l in info['lanes']:
            for v in ['setup','hold']:d[f"lane{l['lane']}_{v}_ps"]=l[v+'_ps']
        rows.append(d)
    names=sorted(d for d in root.iterdir() if d.name.startswith(('BUFx','clock-','fine-')) and (d/'r2.ok').is_file())
    for folder in names:
        log=folder/'r2.log'
        assert log in check_file(folder/'r2.ok')
        inputs=check_file(folder/'inputs.sha256')
        assert all(inputs[f]==h for f,h in common.items() if f.name!='lane_paths.tcl')
        txt=log.read_text()
        assert 'END_STA_COMPLETE r2' in txt and 'finished 0 peak MiB' in txt and '[ERROR' not in txt
        if folder.name.startswith(('clock-','fine-')):
            n0,n3=map(int,re.search(r'^END_DELAY (\d+) (\d+)$',txt,re.M).groups())
            n=n0+n3
            assert f'END_DELAY {n0} {n3}' in txt and f'FLASH_SITES_OK {n} ' in txt
            instances=re.findall('^FLASH_DELAY (.+)',txt,re.M)
        else:
            assert 'END_DRIVER '+folder.name in txt
            n=2
            instances=re.findall('^FLASH_BUFFER (.+)',txt,re.M)
        assert len(instances)==n
        completed[folder.name]=instances
        whole=lambda field:float(re.search('^'+field+r' (-?[\d.]+)',txt,re.M)[1])
        d=dict(trial=folder.name,extra_buffers=n,setup_ps=whole('worst slack max'),hold_ps=whole('worst slack min'),tns_ps=whole('tns max'))
        assert d['hold_ps']<0 or whole('tns min')==0
        for group,typ,part in re.findall(r'END_GROUP (\S+) (max|min)\n(.+?)(?=END_GROUP |END_STA_COMPLETE)',txt,re.S):
            if group=='whole':continue
            i=int(re.search(r'lane\[(\d+)\]',group.replace('\\',''))[1])
            k={'max':'setup','min':'hold'}[typ]
            d[f'lane{i}_{k}_ps']=float(re.search(r'(-?[\d.]+) +slack \(',part)[1])
        assert d.keys()==rows[0].keys()
        rows.append(d)
        shutil.copyfile(log,out/(folder.name+'.log'))
    print([(r['trial'],r['setup_ps'],r['hold_ps'],r['tns_ps']) for r in rows])
    with (out/'lane_sweep.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    (out/'lane_sweep.json').write_text(json.dumps(dict(units='ps',scope='Balanced CTS, unchanged SDC, estimated placement parasitics, TT at 1 GHz. No route or full signoff.',trials=rows,added=completed),indent=2)+'\n')


if __name__=='__main__':
    compare(Path(sys.argv[1]).resolve())
