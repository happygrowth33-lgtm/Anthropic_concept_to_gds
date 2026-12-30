"""Reconcile full DRC snapshots and partition the two layouts at matching passes."""
from collections import Counter
import csv,gzip,json,re,hashlib,sys
from pathlib import Path
from east_detail import coord,rules,east_nm,out

def zones(x,y,layer):
    if x>=east_nm:return 'east'
    if layer!='M4' or not 140000<=x<180000:return 'other'
    if 30240<=y<34560:return 'channel'
    if y>=62208:return 'north'
    return 'rest'

def parse(directory,item):
    i=item['pass_number']
    data=gzip.decompress((directory/f'5_route_drc.rpt-{i-1}.rpt.gz').read_bytes())
    assert hashlib.sha256(data).hexdigest()==item['source_sha256']
    z=Counter();types=Counter();nets=Counter();locations=Counter()
    for chunk in data.decode().split('violation type: ')[1:]:
        a,b,c,d,metal=coord.search(chunk).groups()
        x,y=round(500*(float(a)+float(c)),3),round(500*(float(b)+float(d)),3)
        k=zones(x,y,metal)
        z[k]+=1
        if k in ['other','east']:continue
        t=chunk.splitlines()[0]
        types[rules.get(t,t)]+=1
        tags={tag.split('[')[0] for tag in re.findall(r'net:(\S+)',chunk.replace('\\',''))}
        nets.update(t for t in tags if t in {'p_d','pw_data','o_data','pd_data','pr_addr','hw_d','hw_data','VDD','VSS'})
        locations[int(x//2000)*2,int(y//2000)*2]+=1
    counts=item['counts']
    mid=z['channel']+z['north']+z['rest']
    assert sum(z.values())==counts['total'] and z['east']==counts.get('east',0)
    assert mid==sum(types.values())==counts.get('central_M4',0)
    return dict(total=sum(z.values()),east=z['east'],other=z['other'],central_M4=mid,channel=z['channel'],
                north=z['north'],rest=z['rest'],rules=types,signals=nets,
                peak_2um=[[x,y,v] for (x,y),v in locations.most_common(8)],sha256=item['source_sha256'])

def run(path):
    d=json.loads((out/'comparison.json').read_text())
    snapshots={k:{r['pass_number']:r for r in d[k]} for k in ['stagger','pair']}
    rows=[]
    for i in sorted(snapshots['stagger'].keys()&snapshots['pair'].keys()):
        both={}
        for name,src in [('stagger',out.parents[1]),('pair',out)]:
            vals=parse(src,snapshots[name][i]);both[name]=vals
            rows.append(dict(pass_number=i,variant=name,**vals))
        delta=lambda k:both['pair'][k]-both['stagger'][k]
        assert sum(delta(k) for k in ['east','central_M4','other'])==delta('total')
    assert rows
    report=dict(units='um',scope='Full reports at equal pass indices only. Signal families may overlap.',
                x=[140,180],channel_y=[30.24,34.56],north_y_min=62.208,east_x_min=east_nm/1000,rows=rows)
    (out/'central_m4.json').write_text(json.dumps(report,indent=2)+'\n')
    with path.open('w',encoding='utf-8-sig') as f:
        w=csv.writer(f)
        w.writerow(['완료 차수','배치','전체','동쪽 끝 4µm','중앙 M4','나머지','중앙 M4 중 SRAM 사이','중앙 M4 중 상단','중앙 M4 중 기타','M4 EOL Keepout','M4 단락','M4 금속 간격','M4 EOL','가장 많은 2µm 구역 X','같은 구역 Y','해당 건수','원본 SHA256'])
        for r in rows:
            w.writerow([r['pass_number'],'2개 뱅크 이동' if r['variant']=='pair' else '기존 배치',
                *[r[k] for k in ('total','east','central_M4','other','channel','north','rest')],
                *[r['rules'][k] for k in ('eolKeepOut','Short','Metal Spacing','EOL')],
                *(r['peak_2um'][0] if r['peak_2um'] else ['','',0]),r['sha256']])
    for r in rows[-2:]:
        print(r['variant'],r['pass_number'],*[r[k] for k in ('total','east','central_M4','other','channel','north','rest')],r['peak_2um'][:1])
if __name__=='__main__':run(Path(sys.argv[1]))
