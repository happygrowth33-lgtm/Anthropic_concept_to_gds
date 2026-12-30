"""Embed R3 in the repaired strip/channel stream. Verify all structures, references and replaced records."""
from pathlib import Path
from collections import Counter,defaultdict
from functools import lru_cache
import hashlib,json,os,struct,subprocess,sys
if not __debug__:raise RuntimeError('Checks required')
TOP='npu_channel_r3_trial'
ORIG='npu_channel_with_strip_trial'
CHILD='npu_flash_end'
PINS=CHILD+'_pins'
HOLES={'ram2p_4096x128','ram2p_64x127'}
def sha(f):
    d=hashlib.sha256()
    with f.open('rb') as fh:
        while block:=fh.read(1048576):d.update(block)
    return d.hexdigest()
def index(path,exe,dest):
    with dest.open('xb') as log:subprocess.run([str(exe.resolve()),str(path)],stdout=log,check=True)
    cells={};outside=set();refs={};arrays={};expanded={}
    lines=dest.read_text().splitlines()
    unit=lines[0];records=int(lines[-1].split()[1])
    assert unit=='U3e10624dd2f1a9fc39112e0be826d695'
    for line in lines[1:-1]:
        kind,k,a,b,c,*rest=line.split('\t')
        if kind=='C':
            assert k not in cells and k not in outside
            if int(a)==0:outside.add(k);continue
            cells[k]=(int(a),int(b),int(c))
        else:
            assert kind=='R' and (k,a) not in refs
            refs[k,a]=int(b)
            expanded[k,a]=int(rest[0]);assert expanded[k,a]>=refs[k,a]
            if int(c):arrays[k,a]=int(c)
    pos=62
    for l,r,_ in sorted(cells.values()):
        assert pos==l and r>l
        pos=r
    assert pos==path.stat().st_size-4 and {c for p,c in refs}-set(cells)==outside
    root,=set(cells)-{c for p,c in refs}
    for p,c in refs:
        assert p in cells and (c in outside or cells[c][1]<=cells[p][0]),(p,c)
    @lru_cache(maxsize=None)
    def count(p):
        result=Counter({p:1})
        for (src,child),n in expanded.items():
            if src!=p:continue
            assert (src,child) not in arrays or child.startswith('VIA_')
            for key,v in count(child).items():result[key]+=n*v
        return result
    paths=count(root)
    assert set(paths)==set(cells)|outside
    return dict(top=root,cells=cells,external=outside,refs=refs,arrays=arrays,expanded=expanded,records=records,paths=paths)
def record(tag,n):
    t=n.encode('ascii');t+=b'\x00'*(len(t)%2)
    return struct.pack('>HBB',len(t)+4,tag,6)+t
def run(parent,flash,evidence,exe,folder):
    folder.mkdir(parents=True,exist_ok=True)
    doc=json.loads(evidence.read_text())
    assert sha(parent)==doc['channel_gds_sha256'][1]=='90e1e847b024de8fae62ace2cc7f4fc77ac751b742e7fc7d8be8f248586d5003'
    assert sha(flash)==doc['flash_gds_sha256']=='70824626ff2c6a11a7608be704c136989af72d133a0559310fec29f3dfec2bc4'
    assert doc['exact_named_signal_shapes']==6593 and doc['exact_M8_terminal_rows']==623
    a=index(parent,exe,folder/'parent.tsv');b=index(flash,exe,folder/'r3.tsv')
    assert a['top']==ORIG and not a['external'] and b['top']==CHILD and b['external']==HOLES
    assert a['refs'][ORIG,PINS]==1 and a['cells'][PINS][2]==7216
    assert b['paths']['ram2p_4096x128']==16 and b['paths']['ram2p_64x127']==16
    shared=set(a['cells'])&set(b['cells'])
    assert shared=={'VIA_VIA45','VIA_VIA56','VIA_VIA67','VIA_v7_bars_288_480'}
    rename={k:k.replace('VIA_','VIA_CH_',1) for k in sorted(shared)}
    rename.update({ORIG:TOP,PINS:CHILD})
    def name(k):return rename.get(k,k)
    assert len(set(rename.values()))==len(rename)
    assert not (set(rename.values())&set(a['cells']))
    assert (set(rename.values())&set(b['cells']))=={CHILD}
    patches=Counter()
    def translate(data,back=False):
        for old,new in rename.items():
            for tag in [6,18]:
                if old==PINS and tag==6:continue
                x,y=record(tag,old),record(tag,new)
                if back:x,y=y,x
                if not back:patches[(tag,old)]+=data.count(x)
                data=data.replace(x,y)
        return data
    orig=parent.read_bytes()
    def parent_blocks():
        for key,(l,r,_) in sorted(a['cells'].items(),key=lambda k:k[1][0]):
            if key==PINS:continue
            raw=orig[l:r]
            modified=translate(raw)
            assert translate(modified,True)==raw
            yield key,modified
    dst=folder/'npu_channel_r3_trial.gds'
    with dst.open('xb') as combined,flash.open('rb') as f:
        combined.write(orig[:62])
        f.seek(62)
        remain=flash.stat().st_size-66
        while remain:
            part=f.read(min(1048576,remain))
            assert part
            combined.write(part);remain-=len(part)
        assert f.read()==orig[-4:]==bytes.fromhex('00040400')
        for key,part in parent_blocks():combined.write(part)
        combined.write(orig[-4:])
    for k in rename:
        assert patches[6,k]==int(k!=PINS)
        assert patches[18,k]==sum(n for (fr,to),n in a['refs'].items() if to==k)
    print('ASSEMBLED',dst.stat().st_size,rename,flush=True)
    c=index(dst,exe,folder/'joined.tsv')
    assert c['top']==TOP and c['external']==HOLES
    expected_cells=set(b['cells'])|{name(k) for k in a['cells'] if k!=PINS}
    assert set(c['cells'])==expected_cells and len(expected_cells)==len(b['cells'])+len(a['cells'])-1
    for section in ['refs','arrays','expanded']:
        want={(name(u),name(v)):n for (u,v),n in a[section].items()}
        assert not set(want)&set(b[section])
        assert c[section]==want|b[section]
    assert c['paths'][CHILD]==1 and c['paths']['npu_strip_parent_trial']==1
    assert c['paths']['npu_rd_lane']==4 and c['paths']['ucie_adapter_wrap']==c['paths']['npu_link_host']==1
    pin_nodes={k:n for k,n in c['paths'].items() if k.endswith('_pins')}
    assert PINS not in c['cells'] and sum(pin_nodes.values())==15
    with dst.open('rb') as h,flash.open('rb') as f:
        h.seek(62);f.seek(62)
        remain=flash.stat().st_size-66
        while remain:
            n=min(1048576,remain)
            assert h.read(n)==f.read(n);remain-=n
        for key,(l,r,m) in a['cells'].items():
            if key==PINS:continue
            start,end,num=c['cells'][name(key)]
            h.seek(start);assert num==m and translate(h.read(end-start),True)==orig[l:r]
    for k in b['cells']:assert b['cells'][k]==c['cells'][k]
    report=dict(top=TOP,sha256=sha(dst),source_flash=sha(flash),source_parent=sha(parent),size_bytes=dst.stat().st_size,
      database_unit_nm=0.25,records=c['records'],cells=len(c['cells']),array_records=sum(c['arrays'].values()),
      names=rename,V8_locations=sum(n for k,n in c['paths'].items() if k.startswith('VIA_via8_9_')),reference_records=sum(c['refs'].values()),flash_definitions_preserved=len(b['cells']),
      parent_definitions_preserved_except_names=len(a['cells'])-1,removed_pin_shapes=a['cells'][PINS][2],
      moved_or_modified_element_geometry=0,flash_instances=c['paths'][CHILD],strip_outlines=pin_nodes,
      external_sram_instances={k:c['paths'][k] for k in sorted(HOLES)},full_drc=False,approved=False)
    (folder/'joined.json').write_text(json.dumps(report,indent=1)+'\n')
    print('JOIN_VERIFIED',report['sha256'],report['cells'],report['records'],flush=True)
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
