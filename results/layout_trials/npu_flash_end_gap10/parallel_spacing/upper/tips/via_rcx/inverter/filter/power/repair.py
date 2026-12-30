"""North VDD only. Match complete routed records in DEF and GDS on a 1 nm design grid."""
from pathlib import Path
from collections import Counter
from contextlib import ExitStack
import csv,hashlib,json,mmap,os,re,struct,sys
if not __debug__:raise RuntimeError('Run with assertions enabled')
OLD=1345716
NEW=1346325
OLD_W=480
WIDTH=406
LOW=NEW-WIDTH//2
HIGH=NEW+WIDTH//2
M5=1345088
GROUND=1344870
assert LOW-(GROUND+240)==1012 and 1346544-HIGH==16
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def save(p,data):
 with p.open('x') as f:f.write(json.dumps(data,indent=1)+'\n')
def path(layer,width,x,y,u,v):
 assert (x==u)!=(y==v)
 return (bytes.fromhex('0004090000060d02')+struct.pack('>H',layer)+bytes.fromhex('00060e02000000062102000000080f03')+
    struct.pack('>i',4*width)+bytes.fromhex('00141003')+struct.pack('>iiii',4*x,4*y,4*u,4*v)+bytes.fromhex('00062b02000100082c065644440000041100'))
def via(width,x,y):
 ident=('VIA_v7_bars_288_'+str(width)).encode()+b'\0'
 assert len(ident)==20
 return bytes.fromhex('00040a0000181206')+ident+bytes.fromhex('000c1003')+struct.pack('>ii',4*x,4*y)+bytes.fromhex('00041100')
def text(t,layer,width,x,y,u=None,v=None):
 if layer=='V7':return f'NEW M7 0 + SHAPE STRIPE ( {x} {y} ) v7_bars_288_{width}'
 return f'NEW {layer} {width} + SHAPE STRIPE ( {x} {y} ) ( {u} {v} )'
def straight(source,markers):
 with markers.open() as f:items=list(csv.DictReader(f))
 assert Counter(r['rule'] for r in items)=={'M8.S.8':16,'V5.M5.EN.1':101}
 expected={int(r['x0'])//4+12 for r in items if r['rule']=='V5.M5.EN.1'}
 assert len(expected)==101
 assert all((int(r['y0']),int(r['y1']))==(4*M5,4*(M5+288)) and int(r['x1'])-int(r['x0'])==96 for r in items if r['rule']=='V5.M5.EN.1')
 assert all((int(r['y0']),int(r['y1']))==(4*(GROUND+240),4*(OLD-240)) for r in items if r['rule']=='M8.S.8')
 operations=[];sets={k:set() for k in ['M5','M7','M8','V7']};pin=m8=0;net=None;special=False
 def add(kind,a,b,c,d,x):
    assert s==a and a!=b and c!=d and len(a)==len(b) and len(c)==len(d)
    assert x not in sets[kind]
    sets[kind].add(x)
    operations.append([kind,x,a,b,c,d])
 with source.open() as f:
    for t in f:
        s=t.strip()
        if s=='END SPECIALNETS':break
        if s=='SPECIALNETS 2 ;':special=True
        if not special:
            if s=='+ FIXED ( 324864 1344870 ) N ;':pin+=1
            continue
        if s.startswith('- '):net=s.split()[1]
        if net=='VSS' and s==text(None,'M8',480,270,GROUND,649458,GROUND):m8+=1
        if net!='VDD' or '1345' not in s:continue
        v=re.fullmatch(r'NEW M7 0 \+ SHAPE STRIPE \( (\d+) 1345716 \) v7_bars_288_480',s)
        if v:
            x=int(v[1])
            add('V7',text(None,'V7',OLD_W,x,OLD),text(None,'V7',WIDTH,x,NEW),via(OLD_W,x,OLD),via(WIDTH,x,NEW),x)
            continue
        m=re.fullmatch(r'NEW (M[578]) (\d+) \+ SHAPE STRIPE \( (\d+) (\d+) \) \( (\d+) (\d+) \)',s)
        if not m:continue
        l=m[1];w,x,y,u,v=map(int,m.groups()[1:])
        if l=='M5' and y==M5 and x in expected:
            assert w==24 and x==u and v==1346243
            nw,a,b=w,y-12,v
        elif l=='M7' and v==OLD+240:
            assert w==288 and x==u and y in (M5,1247504)
            nw,a,b=w,y,HIGH
        elif l=='M8' and y==OLD:
            assert (w,x,u,v)==(OLD_W,104668,547756,OLD)
            nw,a,b=WIDTH,NEW,NEW
        else:continue
        k=int(l[1:])*10
        add(l,text(None,l,w,x,y,u,v),text(None,l,nw,x,a,u,b),path(k,w,x,y,u,v),path(k,nw,x,a,u,b),x)
    else:raise AssertionError('special nets section missing')
 assert pin==m8==1,(pin,m8)
 assert sets['M5']==expected and sets['M7']==sets['V7']==set(range(104812,547613,5400))
 assert len(sets['M8'])==1 and len(operations)==268
 assert len({c for _,_,_,_,c,d in operations})==len({d for _,_,_,_,c,d in operations})==268
 return operations
# The unshifted vertical extensions intersected five pre-existing signal tracks.
# Move these four complete columns, including their via arrays on both ends.
SHIFT={142612:143092,148012:148492,191212:191692,288412:288892}
def via6(x):
 return bytes.fromhex('00040a0000201206')+b'VIA_via6_7_288_288_4_1_80_80'+bytes.fromhex('000c1003')+struct.pack('>ii',4*x,4*1345232)+bytes.fromhex('00041100')
def edits(source,markers):
 out=[];found=set()
 for t,x,a,b,c,d in straight(source,markers):
    if x in SHIFT and t in ('M7','V7'):
        tx=SHIFT[x]
        if t=='M7':
            assert b==text(None,'M7',288,x,M5,x,HIGH)
            b=text(None,'M7',288,tx,M5,tx,HIGH)
            d=path(70,288,tx,M5,tx,HIGH)
        else:
            b=text(None,'V7',WIDTH,tx,NEW)
            d=via(WIDTH,tx,NEW)
        found.add((t,x))
    out.append((t,x,a,b,c,d))
 assert found=={(t,x) for t in ['M7','V7'] for x in SHIFT}
 with source.open() as f:
    start=track=False;seen=set()
    for s in f:
        if s.startswith('SPECIALNETS 2'):start=True
        if not start:continue
        if s.startswith('    - VSS '):break
        if s.strip()=='NEW M6 288 + SHAPE STRIPE ( 105408 1345232 ) ( 546072 1345232 )':track=True
        m=re.fullmatch(r'NEW M6 0 \+ SHAPE STRIPE \( (\d+) 1345232 \) via6_7_288_288_4_1_80_80',s.strip())
        if not m or int(m[1]) not in SHIFT:continue
        x=int(m[1]);tx=SHIFT[x]
        assert x not in seen and 105408<tx-144<tx+144<546072
        seen.add(x)
        out.append(('V6',x,s.strip(),s.strip().replace(str(x),str(tx)),via6(x),via6(tx)))
 assert track and seen==set(SHIFT) and len(out)==272
 assert all(len(a)==len(b) and len(c)==len(d) for _,_,a,b,c,d in out)
 return out
def locate(src,ops,fmt):
 assert fmt in ('gds','def')
 with src.open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as raw:
    if fmt=='gds':
        top=raw.rfind(b'\x06\x06npu_flash_end\0'); assert top>0
        assert raw.find(b'\x06\x06VIA_v7_bars_288_406\0',0,top)>0
        end=len(raw)
    else:
        top=raw.find(b'\nSPECIALNETS 2 ;');end=raw.find(b'\n    - VSS ',top)
        assert 0<top<end
        assert raw.find(b'    - v7_bars_288_406 + RECT V7 ',0,top)>0
    changes=[]
    for k,x,a,b,c,d in ops:
        if fmt=='def':c,d=a.encode()+b'\n',b.encode()+b'\n'
        i=raw.find(c,top,end)
        assert i>top and raw.find(c,i+1,end)==-1 and raw.find(d,top,end)==-1,(k,x,i,fmt)
        changes.append((i,k,x,c.hex(),d.hex()))
    changes.sort()
    for a,b in zip(changes,changes[1:]):assert a[0]+len(a[3])//2<=b[0]
 return changes
def stream(src,dst,changes,check=False):
 h=hashlib.sha256();j=hashlib.sha256()
 with ExitStack() as stack:
    f=stack.enter_context(src.open('rb'))
    if dst:g=stack.enter_context(dst.open('rb' if check else 'xb'))
    def emit(a,b):
        h.update(a);j.update(b)
        if dst:
            if check:assert b==g.read(len(b))
            else:g.write(b)
    def unchanged(n):
        while n>0:
            t=f.read(min(n,131072));assert t
            emit(t,t);n-=len(t)
        assert n==0
    for i,k,x,b,c in changes:
        unchanged(i-f.tell())
        bb,cc=bytes.fromhex(b),bytes.fromhex(c)
        assert len(bb)==len(cc) and f.read(len(bb))==bb
        emit(bb,cc)
    unchanged(src.stat().st_size-f.tell())
    assert f.read(1)==b''
    if dst and check:assert g.read(1)==b''
 return dict(before=h.hexdigest(),after=j.hexdigest(),size=src.stat().st_size,changes=changes)
def plan(base,markers,clip,directory):
 ops=edits(base,markers)
 print('VDD',dict(Counter(p[0] for p in ops)),flush=True)
 save(directory/'actions.json',[[k,x,a,b,c.hex(),d.hex()] for k,x,a,b,c,d in ops])
 for fmt,source,tag in [('gds',clip,'sample'),('def',base,'def')]:
    changes=locate(source,ops,fmt)
    data=stream(source,None,changes)
    save(directory/(tag+'.json'),data)
    print(tag,len(changes),data['before'],data['after'],flush=True)
if __name__=='__main__':plan(*map(Path,sys.argv[1:]))
