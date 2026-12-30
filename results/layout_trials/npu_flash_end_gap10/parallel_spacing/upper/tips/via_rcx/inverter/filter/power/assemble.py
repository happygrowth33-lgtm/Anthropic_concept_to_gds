"""Find every complete record on the full I126 top level and check disjoint patches."""
from pathlib import Path
import hashlib,json,mmap,re,sys
from collections import Counter
from apply import transfer,sha
from repair import edits as grid
if not __debug__:raise RuntimeError()
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[3]/'via_array'))
from change import edits
def load(p):return json.loads(p.read_text())
def save(p,data):
 with p.open('x') as f:f.write(json.dumps(data,indent=1)+'\n')
def match(src,ext,updates,sites,template):
 with src.open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as raw:
    wanted={};positions=[]
    for k,x,a,b,c,d in updates:
        if ext=='def':c,d=a.encode()+b'\n',b.encode()+b'\n'
        wanted[c]=('POWER',k+'@'+str(x),d)
    assert len(wanted)==272
    for net,site in sites.items():
        for a,b in edits(net,site,ext):
            assert a not in wanted
            wanted[a]=('AND27',net,b)
    assert len(wanted)==317
    if ext=='gds':
        pos=raw.rfind(b'\x06\x06npu_flash_end\0')
        assert pos>0 and raw.find(b'\x06\x06VIA_v7_bars_288_406\0',0,pos)>0
        both=set(wanted)|{b for _,_,b in wanted.values()}
        assert len(both)==634
        indexes={v:[] for v in both}
        lengths={tag:sorted({len(v) for v in both if v[2]==tag}) for tag in (9,10)}
        assert all(v[:2]==b'\0\4' and v[2] in lengths for v in both)
        for m in re.compile(b'\x00\x04[\x09\x0a]\x00').finditer(raw,pos):
            start=m.start()
            for n in lengths[raw[start+2]]:
                key=raw[start:start+n]
                if key in indexes:indexes[key].append(start)
        for a,(kind,net,b) in wanted.items():
            assert len(indexes[a])==1 and not indexes[b],(net,indexes[a],indexes[b])
            positions.append([indexes[a][0],kind,net,a.hex(),b.hex()])
    else:
        start=raw.find(b'\nNETS 29430 ');special=raw.find(b'\nSPECIALNETS 2 ;')
        end=raw.find(b'\n    - VSS ',special)
        assert 0<special<end<start
        for i,layer,x,ah,bh in template['changes']:
            a,b=bytes.fromhex(ah),bytes.fromhex(bh)
            assert special<=i<end and raw[i:i+len(a)]==a
            kind,key,d=wanted[a]
            assert d==b and kind=='POWER' and key==layer+'@'+str(x)
            positions.append([i,kind,key,ah,bh])
        for a,(kind,net,b) in wanted.items():
            if kind!='AND27':continue
            i=raw.find(a,start)
            assert i>start and raw.find(a,i+1)<0 and raw.find(b,start)<0
            j=raw.rfind(b'\n    - ',start,i)
            assert raw[j:j+len(net)+8]==b'\n    - '+net.encode()+b' '
            assert b'( '+sites[net]['instance'].encode()+b' Y )' in raw[j:i]
            positions.append([i,kind,net,a.hex(),b.hex()])
    assert Counter(r[1] for r in positions)=={'POWER':272,'AND27':45}
    positions.sort()
    for a,b in zip(positions,positions[1:]):assert a[0]+len(a[3])//2<=b[0]
    return positions
def main(base,ref,dest):
 trials={v:{} for v in ('AND27','POWER','AND27_POWER')}
 verified=load(here.parent/'measured/verified.json')
 source={ext:details['sha256'] for ext,details in verified['edits'].items()}
 assert source['gds']=='56937f0b329fea1962e856638376a78f0fa810aedd8d1f8439601269d83349dd'
 assert all(sha(base/('6_final.'+k))==h for k,h in source.items())
 sites=load(here.parent/'spacing/and27/measured/sites.json')
 assert len(sites)==27 and sum(v['stacked'] for v in sites.values())==9
 actions=grid(base/'6_final.def',ref/'markers.csv')
 hashes={}
 dest.mkdir(exist_ok=True)
 for ext in ['def','gds']:
    src=base/('6_final.'+ext)
    changes=match(src,ext,actions,sites,load(ref/'plan1/def.json'))
    if ext=='gds':
        for group,p,offset in [('AND27',here.parent/'spacing/and27/measured/edits.json',2),('POWER',ref/'plan1/sample.json',3)]:
            assert Counter(tuple(row[3:]) for row in changes if row[1]==group)==Counter(tuple(t[offset:]) for t in load(p)['changes'])
    data=dict(source_sha256=source[ext],changes=changes)
    outputs={variant:transfer(data,variant,src) for variant in trials}
    for v in trials:trials[v][ext]=outputs[v]
    if ext=='def':assert outputs['POWER']['sha256']==load(ref/'plan1/def.json')['after']
    data['variants']=outputs
    dst=dest/(ext+'.json')
    save(dst,data)
    hashes[ext]=sha(dst)
    print('FULL',ext,len(changes),outputs,flush=True)
 for v in trials:trials[v]['v']=dict(sha256=source['v'])
 save(dest/'manifest.json',dict(source=source,patch=hashes,trials=trials,approved=False,
   scope='Byte-verified physical edits. Refer to the separate validation record for test coverage.'))
if __name__=='__main__':main(*map(Path,sys.argv[1:]))
