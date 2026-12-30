"""Audit the buffer substitution and materialize exact reference edits on the C3-U3 stream."""
from pathlib import Path
import json,sys,hashlib,mmap,struct,re,itertools
from collections import Counter,defaultdict
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'extracted'))
from paths import nets,digest
if not __debug__:raise ValueError('enable assertions')
def render(before,after,items):
    rec=lambda k,b=b'':struct.pack('>HH',len(b)+4,k)+b
    def string(k,s):
        a=s.encode()
        return rec(k,a+(b'\0' if len(a)%2 else b''))
    def ref(t):
        n,k,x,y,o=t
        assert o in ['N','FS']
        flip=rec(0x1a01,b'\x80\0') if o=='FS' else b''
        xy=struct.pack('>ii',4*x,4*(y+270*(o=='FS')))
        return rec(0x0a00)+string(0x1206,k)+flip+rec(0x1003,xy)+rec(0x2b02,b'\0\x01')+string(0x2c06,n)+rec(0x1100)
    with before.open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as m:
        first=m.rfind(b'\x06\x06npu_flash_end\0')
        assert first>0
        idx=[]
        for old,new in items:
            b=ref(old)
            start=m.find(b,first)
            assert start>first and m.find(b,start+1)<0,old
            for t in new:assert m.find(string(0x606,t[1]),0,first)>0,t
            idx.append((start,start+len(b),b''.join(map(ref,new))))
        with after.open('xb') as out:
            prev=0
            for a,b,r in sorted(idx):
                assert a>prev
                out.write(memoryview(m)[prev:a]);out.write(r);prev=b
            out.write(memoryview(m)[prev:])
    with after.open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as m:
        for old,new in items:
            assert m.find(ref(old),first)<0
            for t in new:
                a=m.find(ref(t),first)
                assert a>first and m.find(ref(t),a+1)<0
    return digest(after)
def verify(base,d,lef):
    w={}
    symmetric={n for n,body in re.findall(r'^MACRO (\S+)\s*(.*?)^END \1\b',lef.read_text(),re.M|re.S) if 'SYMMETRY X Y ;' in body}
    for k,n,h in re.findall(r'^MACRO (\S+)\s*.*?SIZE ([0-9.]+) BY ([0-9.]+)',lef.read_text(),re.M|re.S):
        w[k]=round(float(n)*1000),round(float(h)*1000)
    old,new=[],[]
    repl=[]
    seq=0
    for row in (d/'plan.txt').read_text().splitlines():
        inst,s,t,o,nbr,k,width,parts=row.split()
        x,y=int(s),int(t)
        origin=(inst,'BUFx2_ASAP7_75t_R',x,y,o); buf=(inst,'BUFx4_ASAP7_75t_R',x,y,o)
        dec=(nbr,k,x+270,y,o)
        block=[]
        pos=x+378
        for item in parts.split(','):
            seq+=1
            name=item+'_ASAP7_75t_R'
            block.append(('u3_ecofill_'+str(seq),name,pos,y,o));pos+=w[name][0]
        assert pos==x+270+int(width)
        old.extend([origin,dec]);new.extend([buf,*block])
        repl+=[(origin,[buf]),(dec,block)]
    assert len(old)==8 and len(new)==11
    src=base/'6_final.def';dst=d/'6_final.def'
    macros={'npu_link_host':1,'npu_rd_lane':4,'ucie_adapter_wrap':1}
    def components(path,exceptions,count,scan):
        rows=defaultdict(list)
        allowed={t[0]:t for t in exceptions}
        rest=hashlib.sha256()
        static=hashlib.sha256()
        cells=Counter()
        occupied={}
        with path.open() as fp:
            for s in fp:
                if s.startswith('COMPONENTS '):
                    assert s==f'COMPONENTS {count} ;\n';break
                static.update(s.encode())
                if s.startswith('ROW '):
                    a=s.split();x,y=int(a[3]),int(a[4])
                    assert int(a[11])==54 and a[6]=='DO'
                    rows[y].append((x,x+54*int(a[7]),a[5]))
            for line in fp:
                if line=='END COMPONENTS\n':break
                assert line.startswith('    - ')
                a=line.split()
                assert a[0]=='-' and a[-1]==';'
                n,k=a[1:3];j=a.index('(');x,y=map(int,a[j+1:j+3]);o=a[j+4]
                cells[k]+=1
                if n in allowed:assert allowed.pop(n)==(n,k,x,y,o)
                else:rest.update(line.encode())
                if not scan or k in macros:continue
                width,h=w[k]
                assert h==270 and width%54==0
                assert any(x>=l and x+width<=r and (x-l)%54==0 and (side==o or (k in symmetric and (side,o) in (('N','FN'),('FS','S')))) for l,r,side in rows[y]),(n,x,y,o,k)
                bit=((1<<(width//54))-1)<<(x//54)
                assert not occupied.get(y,0)&bit,(n,x,y)
                occupied[y]=occupied.get(y,0)|bit
            for line in fp:
                if line.startswith('NETS '):break
                static.update(line.encode())
        assert not allowed and sum(cells.values())==count
        assert all(cells[k]==m for k,m in macros.items())
        return rest.hexdigest(),static.hexdigest()
    assert components(src,old,358799,False)==components(dst,new,358802,True)
    print('All 358796 standard-cell positions fit their rows, six macros unchanged, complete footprint preserved',flush=True)
    checked=0
    for (k,u),(l,v) in zip(nets(src),nets(dst),strict=True):
        assert k==l
        if k in ['VDD','VSS']:
            assert ' + ROUTED' not in u+v
            extra={f'u3_ecofill_{i}' for i in range(1,8)}
            pat=r'\( (\S+) '+k+r' \)'
            a,b=[Counter(re.findall(pat,s)) for s in (u,v)]
            assert b==a+Counter(extra) and len(a)==478
        else:assert u==v,k
        checked+=1
    assert checked==29430
    changes=set()
    with (base/'6_final.v').open() as f,(d/'6_final.v').open() as g:
        for a,b in zip(f,g,strict=True):
            if a==b:continue
            n=a.split()[1]
            assert n not in changes and a.startswith(' BUFx2_ASAP7_75t_R ')
            assert b==a.replace(' BUFx2_',' BUFx4_',1)
            changes.add(n)
    assert changes=={t[0] for t in old if t[1].startswith('BUFx2_')}
    print('29428 non-power DEF nets byte identical, all seven new supply taps and four cell strength changes checked',flush=True)
    gds=render(base.parent/'full/6_final.gds',d/'6_final.gds',repl)
    obj=dict(parent_layout='a513e062a30b3038',signals=29428,additional_power_terms_per_supply=7,
        site_checks=358796,macros=6,swaps=sorted(changes),gds_sha256=gds,def_sha256=digest(dst),odb_sha256=digest(d/'6_final.odb'),netlist_sha256=digest(d/'6_final.v'))
    (d/'physical.json').write_text(json.dumps(obj,indent=2)+'\n')
    print(gds)
if __name__=='__main__':verify(*map(Path,sys.argv[1:]))

