"""Build a 49-contact trial from the VDD revision 2 full design. Python 3.11+."""
from pathlib import Path
from collections import Counter
import hashlib,json,mmap,re,shutil,sys
if not __debug__:raise RuntimeError('Enable assertions')
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def load(p):return json.loads(p.read_text())
def index(src,ext,sites):
    from move_y import edits
    wanted={}
    for net,s in sites.items():
        for a,b in edits(net,s,ext):
            assert a not in wanted and a!=b
            wanted[a]=(net,b)
    assert len(wanted)==87
    results=[]
    with src.open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as raw:
        if ext=='gds':
            start=raw.rfind(b'\x06\x06npu_flash_end\0')
            assert start>0
            both=set(wanted)|{b for _,b in wanted.values()}
            assert len(both)==174
            ptrs={p:[] for p in both}
            sizes={code:sorted({len(p) for p in both if p[2]==code}) for code in (9,10)}
            for hit in re.compile(b'\x00\x04[\x09\x0a]\x00').finditer(raw,start):
                i=hit.start()
                for n in sizes[raw[i+2]]:
                    p=raw[i:i+n]
                    if p in ptrs:ptrs[p].append(i)
            for a,(net,b) in wanted.items():
                assert len(ptrs[a])==1 and not ptrs[b],net
                results.append([ptrs[a][0],net,a.hex(),b.hex()])
        else:
            start=raw.find(b'\nNETS 29430 ')
            assert start>0
            for a,(net,b) in wanted.items():
                i=raw.find(a,start)
                assert i>start and raw.find(a,i+1)<0 and raw.find(b,start)<0
                head=raw.rfind(b'\n    - ',start,i)
                assert head>start and raw[head:head+8+len(net)]==b'\n    - '+net.encode()+b' '
                assert b'( '+sites[net]['instance'].encode()+b' '+sites[net].get('pin','Y').encode()+b' )' in raw[head:i]
                results.append([i,net,a.hex(),b.hex()])
    return sorted(results)
def project(source,changes,output=None):
    old=hashlib.sha256();new=hashlib.sha256();pos=0
    def write(a,b):
        old.update(a);new.update(b)
        if output is not None:output.write(b)
    with source.open('rb') as f:
        for i,net,a,b in changes:
            assert i>=pos
            while f.tell()<i:
                block=f.read(min(262144,i-f.tell()))
                if not block:raise EOFError()
                write(block,block)
            a,b=bytes.fromhex(a),bytes.fromhex(b)
            assert a!=b and f.read(len(a))==a
            write(a,b);pos=f.tell()
        while rest:=f.read(262144):write(rest,rest)
    return {'source':old.hexdigest(),'result':new.hexdigest(),'changes':changes}
def plan(base,folder,dest,meta):
    first=folder/'output33/measured'
    second=folder/'remaining17/measured'
    sys.path.insert(0,str(first.parent))
    a=load(first/'sites.json');b=load(second/'sites.json')
    assert len(a)==33 and len(b)==16 and set(a).isdisjoint(b)
    sites={**a,**b}
    assert len(sites)==49 and sum(s['stacked'] for s in sites.values())==11
    s1=load(first/'result.json');s2=load(second/'summary.json')
    assert s1['all_added']==0 and s1['all_removed']==36
    assert s1['before']==meta['merged_low_crop'] and s2['before']==s1['after']
    assert not s2['all_new'] and s2['all_removed']>0 and not s2['global_drc']
    assert sum(s2['after_by_rule'].values())==17-s2['all_removed']
    data={'base':'I126-AND27-Power-R2','approved':False,'low_crop':s2['after'],'full_drc':False,'post_edit_timing':False,
          'full_connectivity':False,'remaining_low_markers':s2['after_by_rule']}
    for ext in ('def','gds','v'):
        src=base/('6_final.'+ext)
        assert sha(src)==meta['trial'][ext]['sha256']
        changes=index(src,ext,sites) if ext!='v' else []
        if ext=='gds':
            prior=load(first/'edits.json')['changes']+load(second/'edits.json')['changes']
            assert Counter(tuple(v[1:]) for v in changes)==Counter(tuple(v[1:]) for v in prior)
        data[ext]=project(src,changes)
        print(ext,len(changes),data[ext]['result'],flush=True)
    assert data['v']['source']==data['v']['result']
    with dest.open('x') as f:f.write(json.dumps(data,indent=1)+'\n')
def apply(source,dest,patch,prefix='npu_flash_end'):
    data=load(patch)
    assert data['base']=='I126-AND27-Power-R2' and not data['approved']
    for ext in ('def','gds','v'):
        if sha(source/(prefix+'.'+ext))!=data[ext]['source']:raise ValueError('Use the R2 archive as input')
        assert len(data[ext]['changes'])==(0 if ext=='v' else 87)
    dest.mkdir()
    for ext in ('def','gds','v'):
        src=source/(prefix+'.'+ext);path=dest/src.name
        with path.open('xb') as output:
            stat=project(src,data[ext]['changes'],output)
        assert stat==data[ext] and sha(path)==stat['result']
        print(path.name,stat['result'])
if __name__=='__main__':
    if len(sys.argv)!=3:raise SystemExit('python3 -B extend.py BASE_R2 NEW_DIRECTORY')
    apply(Path(sys.argv[1]),Path(sys.argv[2]),Path(__file__).with_name('changes.json'))
