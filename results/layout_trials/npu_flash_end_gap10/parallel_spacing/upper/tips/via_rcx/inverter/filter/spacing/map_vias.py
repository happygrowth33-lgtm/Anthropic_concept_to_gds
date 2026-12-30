"""Locate M1/M2 via centers and cell pins near remaining low-metal checks in an I126 DEF."""
import re,json,csv,sys,hashlib
from pathlib import Path
from collections import Counter,defaultdict
if not __debug__:raise RuntimeError('Enable checks')
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def analyze(folder,layout,lef,dest):
    plan=json.loads((folder/'plan.json').read_text())
    assert digest(layout)==json.loads((Path(__file__).resolve().parents[1]/'measured/verified.json').read_text())['edits']['def']['sha256']
    with (folder/'sites.csv').open() as f:
        keys=[(r['rule'],*(int(r[k]) for k in ['xmin_dbu','ymin_dbu','xmax_dbu','ymax_dbu'])) for r in csv.DictReader(f) if r['I126']!='0' and r['origin']=='wires']
    assert len(keys)==len(set(keys)) and keys
    candidates=defaultdict(list)
    for t,x,y,u,v in keys:
        for a in range((x//4-60)//128,(u//4+60)//128+1):
            for b in range((y//4-60)//128,(v//4+60)//128+1):candidates[a,b].append((t,x,y,u,v))
    pins=defaultdict(list);sizes={}
    cell=p=layer=None
    for line in lef.open():
        s=line.split()
        if not s:continue
        if s[0]=='MACRO':cell=s[1];p=layer=None
        elif cell is None:continue
        elif s[0]=='END' and len(s)>1 and s[1]==cell:cell=p=layer=None
        elif s[0]=='SIZE':sizes[cell]=(round(float(s[1])*1000),round(float(s[3])*1000))
        elif s[0]=='PIN':p=s[1]
        elif s[0]=='LAYER':layer=s[1]
        elif s[0]=='END' and len(s)==2:p=None
        elif s[0]=='RECT' and p and layer=='M1':
            pins[cell,p].append(tuple(round(float(x)*1000) for x in s[1:5]))
    cells={}
    hits=defaultdict(list)
    with layout.open() as f:
        for line in f:
            if line.startswith('NETS '):
                assert line=='NETS 29430 ;\n'
                break
            if not line.startswith('    - ') or ' PLACED ' not in line or 'FILLER' in line:continue
            fields=line.split()
            if len(fields)<10 or fields[2] not in sizes:continue
            _,name,cell=fields[:3]
            x,y=map(int,fields[-5:-3]);o=fields[-2]
            if y<1261000 or x<540000:continue
            assert o in ('N','FS') and name not in cells
            cells[name]=(cell,x,y,o)
        assert cells
        for line in f:
            if line.startswith('END NETS'):break
            if not line.startswith('    - '):continue
            n=line.split()[1]
            chunk=[line]
            while not chunk[-1].endswith(';\n'):chunk.append(next(f))
            s=''.join(chunk)
            for xx,yy in re.findall(r'M1 \( (\d+) (\d+) \) VIA12\b',s):
                x,y=int(xx),int(yy)
                if (x//128,y//128) not in candidates:continue
                near=[]
                for key in candidates[x//128,y//128]:
                    rule,left,bottom,right,top=key
                    dx=max(0,left-4*x,4*x-right);dy=max(0,bottom-4*y,4*y-top)
                    if dx*dx+dy*dy<=(36*4)**2:near.append((key,round((dx*dx+dy*dy)**.5/4,3)))
                if not near:continue
                matched=[]
                for inst,pin in re.findall(r'\( (\S+) (\S+) \)',s):
                    if inst not in cells:continue
                    cell,a,b,o=cells[inst];w,h=sizes[cell]
                    ix=x-a;iy=y-b if o=='N' else h-y+b
                    if any(l<=ix<=r and d<=iy<=t for l,d,r,t in pins[cell,pin]):
                        matched.append((inst,cell.split('_ASAP7')[0],pin,o,ix,iy))
                for key,d in near:
                    for row in matched or [('',)*6]:
                        hits[key].append([d,n,x,y,*row])
    counts=Counter();closest=Counter()
    with (dest/'via_neighbors.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow('rule xmin_dbu ymin_dbu xmax_dbu ymax_dbu edge_distance_nm net via_x_nm via_y_nm instance cell pin orientation local_x_nm local_y_nm'.split())
        for key in sorted(keys):
            rows=sorted(hits[key])
            counts[len(rows)]+=1
            if rows:
                closest[(key[0],rows[0][5],rows[0][6])]+=1
                for row in rows:w.writerow([*key,*row])
            else:w.writerow([*key,*['']*10])
    out=dict(meaning='VIA12 center within 36 nm of a retained marker rectangle, candidate geometry only',layout='00aa9fada5fa2697',def_sha256=digest(layout),lef_sha256=digest(lef),total=len(keys),neighbors=counts,nearest=[[*k,c] for k,c in closest.most_common()],unverified_cause=True)
    (dest/'via_neighbors.json').write_text(json.dumps(out,indent=1)+'\n')
    print('NEIGHBORS',len(keys),counts,closest.most_common(6))
if __name__=='__main__':analyze(*map(Path,sys.argv[1:]))

