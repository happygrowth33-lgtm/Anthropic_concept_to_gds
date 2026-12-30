"""Compare CUGR overflow at equal routing stages. Keep 2D marker locations separate."""
from pathlib import Path
import sys,json,gzip,re,collections
root=Path(__file__).resolve().parent/'measured'
def cugr(log):
    sections=log.split('[INFO GRT-0130] CUGR congestion report:')[1:]
    stats=[]
    for sec in sections:
        t={}
        for line in sec.splitlines():
            vals=line.split()
            if len(vals)==10 and re.fullmatch('M[1-7]',vals[0]):
                t[vals[0]]=dict(direction=vals[1],wire=float(vals[7]),via=float(vals[8]),peak=float(vals[9]),total=round(float(vals[7])+float(vals[8]),2))
            if vals and vals[0]=='Total' and len(vals)==9:
                assert len(t)==7
                record=dict(layers=t,wire=float(vals[6]),via=float(vals[7]),peak=float(vals[8]),total=round(float(vals[6])+float(vals[7]),2))
                for direction in ['H','V']:
                    record[direction]=round(sum(v['total'] for v in t.values() if v['direction']==direction),2)
                assert abs(record['H']+record['V']-record['total'])<.06
                stats.append(record)
                break
    assert stats
    return stats
def locations(tag):
    text=gzip.open(root/(tag+'-congestion_post_repair_timing.rpt.gz'),'rt').read()
    boxes=re.findall(r'bbox = \(([-\d.]+), ([-\d.]+)\) - \(([-\d.]+), ([-\d.]+)\) on Layer (M[1-7])',text)
    assert len(boxes)==text.count('violation type: ')
    hits=collections.Counter();east=collections.Counter();rows=collections.Counter()
    for x1,y1,x2,y2,ly in boxes:
        x=(float(x1)+float(x2))*.5
        hits[ly]+=1
        if x>=239.648:east[ly]+=1
        if ly=='M4':rows[int(x//20)*20]+=1
    return dict(positions=len(boxes),east_4um=sum(east.values()),by_layer=dict(hits),east_by_layer=dict(east),m4_x_20um=dict(sorted(rows.items())))
def run(ref,trial):
    result={}
    for k,d in [('stagger',ref),('inset',trial)]:
        file=d/'logs/asap7/npu_hbm_end/base/5_1_grt.log'
        if not file.exists():file=d/'flow.log'
        raw=file.read_text()
        c=cugr(raw)
        entry={'initial':c[0],'initial_wire_um':int(re.search(r'Total wirelength: (\d+) um',raw)[1]),'post_repair_markers':locations(k)}
        if len(c)>1:entry['after_repair']=c[-1]
        path=d/'reports/asap7/npu_hbm_end/base/5_global_route.rpt'
        if path.is_file():
            timing=path.read_text()
            if 'hold violation count' in timing:
                entry['post_repair_setup_ps']=float(re.search('worst slack max ([-0-9.]+)',timing)[1])
                entry['checks']={kind:int(ct) for kind,ct in re.findall(r'^(max slew|max cap|setup|hold) violation count (\d+)',timing,re.M)}
                (root/(k+'-final-rpt.txt')).write_text('\n'.join(t for t in timing.splitlines() if t.startswith('worst slack') or 'violation count' in t)+'\n')
        result[k]=entry
        (root/(k+'-cugr.txt')).write_text('\n'.join(line for line in raw.splitlines() if re.match(r'^(\[INFO GRT-0130\]|Layer +Dir|M[1-7] +[HV] |Total +\d|Total congestion|\[INFO GRT-0018\])',line))+'\n')
    assert result['stagger']['initial']['total']==1274.90 and result['inset']['initial']['total']==1471.22
    for phase in ['initial','after_repair']:
        if phase in result['inset']:
            a,b=(result[k][phase] for k in ['stagger','inset'])
            result[phase+'_pct_change']={key:round((b[key]/a[key]-1)*100,2) for key in ['total','wire','via','H','V','peak']}
    result['scope']='CUGR wire and via overflow are fractional. Coordinate reports round each violation independently. Mixed wiring and via markers are distinct. No inset detailed routing results.'
    (root/'cugr.json').write_text(json.dumps(result,indent=2)+'\n')
    for k in ['stagger','inset']:
        x=result[k];print(k,x.get('post_repair_setup_ps'),x.get('checks'),x.get('after_repair',{}).get('total'),x['post_repair_markers'])
    print(result.get('after_repair_pct_change'))
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
