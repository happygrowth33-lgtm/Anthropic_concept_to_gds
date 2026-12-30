"""Review exact trial footprints as extracted from the two full GDS files."""
import csv,json,hashlib,sys
from collections import Counter,defaultdict
from pathlib import Path
here=Path(__file__).resolve().parent
if not __debug__:raise ValueError('Enable assertions')
def load(f):return json.loads(f.read_text())
def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def report(north,u3,q,dst):
    u2=north/'combined'
    j=u3/'upper-joint'
    dst.mkdir(exist_ok=True)
    st=load(j/'test/connect.json');ref=load(u2/'test/connect.json')
    assert st['layout']=='a513e062a30b3038' and ref['layout']=='6838c1aa9f5ea0f8'
    assert st['clean'] and not st['faults'] and st['pins']==786775 and st['nets']==29585
    for tag in ('macros','crumbs_at','longest_crumb_um','pins','nets','instances','ports','crumbs','pieces_vdd','pieces_vss','vias_without_metal','wires_with_another_name','of_them_without_a_wire'):
        assert st[tag]==ref[tag]
    assert sha(j/'odb/6_final.v')==sha(u2/'odb/6_final.v')
    assert sha(j/'odb/6_final.def')==sha(j/'full/6_final.def')
    gg=sha(j/'full/6_final.gds')
    assert gg==load(j/'reload/source.json')['sha']
    assert sha(j/'reload/upper.gds')==sha(u3/'joint.gds')
    names={y:x for _,y,x,*_ in csv.reader((j/'full/ops.tsv').open(),delimiter='\t')}
    assert Counter(names.values())=={'CLOCK':11,'SIGNAL':18}
    ops=load(j/'full/anchors.json')
    assert len(ops)==31 and {o['net'] for o in ops}==set(names)
    deltas=[(o['net'],o['layer'],o['delta'],o.get('extension',0)-o.get('trim',0)) for o in ops]
    assert sum(d for n,k,r,d in deltas if names[n]=='CLOCK')==54 and sum(d for n,k,r,d in deltas)==150
    with (dst/'changes.csv').open('w',encoding='utf-8-sig',newline='') as fp:
        rows=csv.writer(fp,lineterminator='\n')
        rows.writerow(['배선','종류','층','동작','순변화(nm)','X1(nm)','Y1(nm)','X2(nm)','Y2(nm)','기준점 X(nm)','기준점 Y(nm)'])
        for (n,k,r,d),op in zip(deltas,ops):
            rows.writerow([n,names[n],'M'+str(k//10),'연장' if d>0 else '단축' if d<0 else '중복 사각형 제거',d,*(r if d else op['box']),*op['anchor']])
    variants=[load(p) for p in (north/'upper.json',north/'u1.json',north/'u2.json',u3/'fixed.json',u3/'joint.json')]
    sets=[]
    for elem in variants:
        assert elem['windows']==198 and len(elem['rules'])==20 and elem['rules']==variants[0]['rules']
        assert elem['min_y_nm']==1096000 and elem['max_y_nm']==1346544
        sets.append([[int(k[1])*10,x/4,y/4,r/4,t/4,k] for k,x,y,r,t in elem['markers']])
    assert [len(a) for a in sets]==[8802,398,62,24,0]
    sites=[]
    for p in csv.DictReader((here.parent/'measured/remaining.csv').open()):
        l=int(p['layer'][1])*10
        a=(int(p['track_a_nm'])+int(p['track_b_nm']))/2
        b=(int(p['tip_a_nm'])+int(p['tip_b_nm']))/2
        x,y=(b,a) if l==40 else (a,b)
        site=dict(x=x,y=y,layer=l,a=p['net_a'],b=p['net_b'],g='power' if p['use_b']=='GROUND' else 'clock' if p['use_a']=='CLOCK' else 'signal')
        def close(k,r,limit=400):
            return k==l and abs((r[0]+r[2])/2-x)<limit and abs((r[1]+r[3])/2-y)<limit
        site['local']=[[v[1:] for v in flags if close(v[0],v[1:])] for flags in sets[2::2]]
        site['mod']=[[n,*r,d] for n,k,r,d in deltas if d and close(k,r)]
        assert site['mod'] and len(site['local'][0])>=2 and not site['local'][1],site
        site['geo']=[[],[]]
        sites.append(site)
    view=defaultdict(list)
    for s in sites:
        track=int(s['y'] if s['layer']==40 else s['x'])
        for i in range(track-416,track+417):view[s['layer'],i].append(s)
    for stage,p in enumerate([u2,j]):
        with (p/'reload/upper.tsv').open() as f:
            for line in f:
                k,x,y,r,t,n,kind=line.split()
                k,x,y,r,t=map(int,[k,x,y,r,t])
                for s in view.get((k,y+12 if k==40 else x+12),[]):
                    if x>s['x']+401 or r<s['x']-401 or y>s['y']+401 or t<s['y']-401:continue
                    color=3 if n in {'VDD','VSS'} else 1 if n==s['a'] else 2 if n==s['b'] else 5 if kind!='route' else 0
                    s['geo'][stage].append([x,y,r,t,color])
    assert len(sites)==31 and all(s['geo'][0]!=s['geo'][1] for s in sites)
    groups=Counter(s['g'] for s in sites)
    assert groups=={'signal':19,'clock':11,'power':1}
    before=Counter((l,x,y,r,t,k) for l,x,y,r,t,k in sets[2])
    for mark in sets[2]:
        assert any(s['layer']==mark[0] and mark[1:] in s['local'][0] for s in sites)
    data=dict(id=st['layout'],sites=sites,maps=[[[l,(x+r)/2,(y+t)/2] for l,x,y,r,t,_ in variant] for variant in sets])
    (dst/'review.json').write_text(json.dumps(data,separators=(',',':'))+'\n')
    recap=dict(approved=False,layout=st['layout'],parent=ref['layout'],sha256=gg,gate_netlist=sha(j/'odb/6_final.v'),odb=sha(j/'odb/6_final.odb'),target_def=sha(j/'full/6_final.def'),
         clean=st['clean'],nets=st['nets'],pins=st['pins'],parent_markers=[len(x) for x in sets],pairs=groups,per_rule=[Counter(f[-1] for f in x) for x in sets],
         upper_revision=dict(nets_by_kind=Counter(names.values()),net_increase_nm=150,clock_increase_nm=54,records=len(ops),unique_ends=30),
         scope='Upper parent M4/M5 outside child interiors, y >= 1096 um. 198 windows, 20 rules. Connectivity checked on complete GDS.',
         combined=load(q/'rcx/edits.json')['meta'])
    (dst/'summary.json').write_text(json.dumps(recap,indent=2)+'\n')
    print(st['layout'],groups,recap['parent_markers'],recap['per_rule'][-2])
if __name__=='__main__':report(*map(Path,sys.argv[1:]))

