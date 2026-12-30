"""Build repeatable same-site timing trials from the R2 placement."""
from pathlib import Path
import sys,json
lanes={'lane0':[27,29,31],'lane1':[64,66],'lane2':[102,104],'lane3':[130]}
balanced={**lanes,'lane0':[27,29,31,33],'lane1':[64,66,132],
          'band0':[36,38,40],'band1':[69,71,73],'band2':[106,108,110]}
cfg={'lanes':lanes,'balanced':balanced}
if __name__=='__main__':
    sites={row['name']:row for row in json.loads(Path(sys.argv[1]).read_text())}
    plan=[]
    for branch,seq in cfg[sys.argv[2]].items():
        for k in seq:
            info=sites[f'cp_d_{branch}_{k}']
            assert info['screenable'] and info['cell'].startswith('HB4xp67') and info['replacement'].startswith('BUFx4_')
            plan.append(' '.join(str(info[k]) for k in ('name','cell','replacement','x','y')))
    out=Path(sys.argv[3])
    data='\n'.join(plan)+'\n'
    if out.exists():assert out.read_text()==data
    else:out.write_text(data)
