"""Reconcile the two project droop reports with their per-instance rail maps."""
from pathlib import Path
import argparse,csv,json,hashlib,sys

def audit(folder,flow):
    sys.path.insert(0,str(flow))
    from drop_rails import combine
    def read(n):
        return json.loads((folder/n).read_text())
    result=read('drop.json')
    assert result==combine(read('drop_VDD.json'),read('drop_VSS.json'))
    assert result['clock_ps']==1000 and result['corner']=='TT 0.70 V'
    assert not result['macros_without_power'] and result['top_metal']=='M7'
    names=None
    rails={}
    for k,target in [('VDD',0.70),('VSS',0.0)]:
        path=folder/('drop_'+k+'.csv')
        seen=set()
        worst=-1
        with path.open() as f:
            for row in csv.DictReader(f):
                assert row['Terminal']==k and row['Instance'] not in seen
                seen.add(row['Instance'])
                delta=abs(float(row['Voltage'])-target)*1000
                if delta>worst:
                    worst,where=delta,row
        assert len(seen)==49408 and (names is None or names==seen)
        names=seen
        assert abs(worst-result[k]['worst_mv'])<0.006,(worst,result[k])
        rails[k]=dict(instance_count=len(seen),measured_max_mv=round(worst,4),
                      worst_at=where,map_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    total=sum(result[k]['worst_mv'] for k in rails)
    assert total<=35
    summary=dict(corner=result['corner'],power_mw=result['power_mw'],summed_drop_mv=round(total,3),
                 limit_mv=35,margin_mv=round(35-total,3),rails=rails,
                 inputs='6_final.odb and extracted 6_final.spef from the rst3 build',
                 scope='Local M7 feed, M8 straps at 54-track pitch. Package and parent drop excluded.')
    (folder/'map_audit.json').write_text(json.dumps(summary,indent=2)+'\n')
    print('TT_DROP_VERIFIED',round(total,3),'mV on',len(names),'instances')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory',type=Path)
    p.add_argument('--flow',type=Path,default=Path('flow'))
    o=p.parse_args()
    audit(o.directory,o.flow)
