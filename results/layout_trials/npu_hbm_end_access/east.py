"""Physical pin fanout and guide coverage for the existing 512-bit write bus.

Guide areas are rectangle unions per net per layer, summed over nets. They
measure the routing search space on this grid, not detailed wire length.
"""
from collections import Counter,defaultdict
from pathlib import Path
import csv,gzip,json,sys,re,hashlib

d=Path(__file__).resolve().parent/'measured'
def endpoints(key):
    pins=defaultdict(list)
    outs={}
    east=[]
    for row in gzip.open(d/(key+'-east.tsv.gz'),'rt'):
        kind,name,*values=row.strip().split('\t')
        if kind=='PORT':east.append((name,*values[:-1]))
        if not name.startswith('pw_data['):continue
        i=int(name[8:-1])
        if kind=='PORT':
            assert values[:2]==['OUTPUT','M6'] and values[-1]==name
            outs[i]=tuple(map(int,values[2:4]))
        else:
            pins[i].append(values)
    assert len(east)==1340 and len(outs)==len(pins)==512
    result={}
    for i,pt in outs.items():
        legs=pins[i]
        if i<384:
            assert len(legs)==1 and legs[0][2]=='INVx1_ASAP7_75t_R'
        else:
            assert len(legs)==4
            ram=[x for x in legs if x[0]=='OUTPUT']
            assert len(ram)==1 and ram[0][2]=='ram2p_16x74'
            indices=[int(re.search(r'pw_data\[(\d+)\]',x[1].replace('\\',''))[1]) for x in legs if x[0]=='INPUT']
            assert sorted(indices)==[i-384,i-256,i-128]
        pts=[pt]+[tuple(map(int,x[-2:])) for x in legs]
        x,y=zip(*pts)
        result[i]=dict(hpwl_um=(max(x)-min(x)+max(y)-min(y))/1000, vertical_span_um=(max(y)-min(y))/1000,
                       port_y_nm=pt[1],terminal_count=len(pts))
    return sorted(east),result

def union_area(boxes):
    edges=sorted({x for x0,y0,x1,y1 in boxes for x in (x0,x1)})
    area=0
    for a,b in zip(edges,edges[1:]):
        last=-1
        for y,z in sorted((y0,y1) for x0,y0,x1,y1 in boxes if x0<=a and b<=x1):
            area+=(b-a)*max(0,z-max(y,last))
            last=max(z,last)
    return area

def guides(key,path):
    text=path.read_text()
    matches=re.findall(r'^pw_data\[(\d+)\]\n\(\n([^)]*)\)',text,re.M)
    assert len(matches)==512
    dest=d/(key+'-pw-guides.txt.gz')
    with dest.open('wb') as stream:
        stream.write(gzip.compress(''.join('pw_data['+i+']\n(\n'+text+')\n' for i,text in matches).encode(),mtime=0))
    area={}
    for i,content in matches:
        by_layer=defaultdict(list)
        for row in content.splitlines():
            l,b,r,t,ly=row.split()
            l,b,r,t=map(int,(l,b,r,t))
            if r>239648:by_layer[ly].append((max(239648,l),b,r,t))
        area[int(i)]={ly:union_area(boxes) for ly,boxes in by_layer.items()}
    return area

def snapshot(n):
    path=d/f'5_route_drc.rpt-{n-1}.rpt.gz'
    text=gzip.open(path,'rt').read()
    counters=Counter();bits=Counter();families=Counter();layers=Counter()
    for part in text.split('violation type: ')[1:]:
        x1,y1,x2,y2,layer=re.search(r'bbox = \(([-\d.]+), ([-\d.]+)\) - \(([-\d.]+), ([-\d.]+)\) on Layer (\S+)',part).groups()
        counters['total']+=1
        if (float(x1)+float(x2))/2<239.648:continue
        counters['east']+=1
        layers[layer]+=1
        families.update(set(re.findall(r'net:([a-z_]+)(?=\[)',part)))
        tagged={int(i) for i in re.findall(r'net:pw_data\[(\d+)\]',part)}
        bits.update(tagged)
        if not tagged:continue
        counters['pw_data']+=1
        hi=any(i>=384 for i in tagged);lo=any(i<384 for i in tagged)
        if hi:counters['upper128']+=1
        if lo:counters['lower384']+=1
        if hi and lo:counters['both']+=1
    assert counters['pw_data']==counters['upper128']+counters['lower384']-counters['both']==families['pw_data']
    return dict(counts=counters,layers=layers,families_with_bus_index=families),bits

def main(ref,trial):
    original,first=endpoints('stagger')
    alternative,other=endpoints('inset')
    assert original==alternative
    a=guides('stagger',ref);b=guides('inset',trial)
    marks6,bits6=snapshot(6)
    marks11,bits11=snapshot(11)
    assert marks11['counts']['pw_data']==1235
    rows=[]
    for i in range(512):
        row=dict(bit=i,port_y_nm=first[i]['port_y_nm'],terminal_count=first[i]['terminal_count'],
                 drt6_east=bits6[i],drt11_east=bits11[i])
        for k,g,p in [('stagger',a,first),('inset',b,other)]:
            row[k+'_hpwl_um']=p[i]['hpwl_um']
            row[k+'_vertical_um']=p[i]['vertical_span_um']
            row[k+'_east_guides_um2']=sum(g[i].values())/1e6
        rows.append(row)
    agg={}
    for name,subset in [('upper128',rows[384:]),('lower384',rows[:384]),('all512',rows)]:
        agg[name]={k:round(sum(x[k] for x in subset),4) for k in rows[0] if k.startswith(('stagger','inset'))}
    result=dict(east_width_um=4,east_pins_unchanged=len(original),pass6=marks6,pass11=marks11,
                most_frequent_bits=bits11.most_common(10),sums=agg,
                note='A marker can name multiple signals. Group totals count each marker once per group. Only stagger has detailed markers. Coverage sums are guide areas, not wire lengths.')
    (d/'east.json').write_text(json.dumps(result,indent=2)+'\n')
    with (d/'east.csv').open('w') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0],lineterminator='\n')
        writer.writeheader();writer.writerows(rows)
    print(result['pass11']['counts'],agg)

if __name__=='__main__':main(*map(Path,sys.argv[1:]))
