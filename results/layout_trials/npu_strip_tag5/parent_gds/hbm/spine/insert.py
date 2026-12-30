"""Preserve parent and HBM geometries, replace the approved spine interface by rst3."""
from pathlib import Path
import json,sys
from join import index,sha,record
from assemble import stream,translator
if not __debug__:raise RuntimeError('checks required')
SP='npu_spine'
PINS=SP+'_pins'
STRIP='npu_strip_hbm_trial'
CH='npu_channel_r4_hbm_trial'
BASE={STRIP:'13e1859bf10322e3e299a60854cdf65639e2049f9e544a635d5710ac37e84951',
      CH:'010dc6cdfe97d78c377e91a4e5863bf2337c57ebb75ddd62f1e02b1149546f1d'}
LEAF='aad532c4e8bfba33e3a82b8c01b09fa230e99af22f1b922a2beafb91814ad0c9'

def run(exe,src,leaf,d):
    info=json.loads(src.with_name('proof.json').read_text())
    root=info['top'];wide=root==CH
    assert sha(src)==BASE[root]==info['sha256'] and sha(leaf)==LEAF
    a=index(src,exe,d/'source.tsv');b=index(leaf,exe,d/'spine.tsv')
    assert a['top']==root and b['top']==SP and not b['external']
    assert a['refs'][STRIP,PINS]==a['paths'][PINS]==a['paths'][STRIP]==1
    assert a['cells'][PINS][2]==48 and len(b['cells'])==29
    collision=set(a['cells'])&set(b['cells'])
    assert len(collision)==(28 if wide else 26)
    label={k:('VIA_S_'+k[4:] if k.startswith('VIA_') else 'S_'+k) for k in sorted(collision)}
    names={k:k.replace('_hbm_trial','_hbm_spine_trial') for k in {STRIP,root}}
    names[PINS]=SP
    assert len(set(names.values())|set(label.values()))==len(names)+len(label)
    assert (set(names.values())|set(label.values()))&(set(a['paths'])|set(b['paths']))=={SP}
    # The HBM translator skips STRNAME of its removed placeholder. Here we omit the
    # spine placeholder entirely and count the changed parent records separately.
    change,undo,check=translator(b,label)
    before={record(6,k):record(6,v) for k,v in names.items() if k!=PINS}
    before.update({record(18,k):record(18,v) for k,v in names.items() if k!=root})
    seen={k:0 for k in before}
    def patch(blob):
        for k,v in before.items():
            seen[k]+=blob.count(k)
            blob=blob.replace(k,v)
        return blob
    out=d/'layout.gds'
    with src.open('rb') as f,leaf.open('rb') as h,out.open('xb') as o:
        header=f.read(62);o.write(header)
        assert header[-20:]==h.read(62)[-20:]
        for k,(l,r,n) in a['cells'].items():
            assert f.tell()==l
            if k==PINS:
                f.seek(r)
                for x,y,_ in b['cells'].values():
                    assert h.tell()==x
                    o.write(change(h.read(y-x)))
                assert h.read()==b'\x00\x04\x04\x00'
            elif k in names:o.write(patch(f.read(r-l)))
            else:stream(f,o,r-l)
        assert f.read()==b'\x00\x04\x04\x00'
        o.write(b'\x00\x04\x04\x00')
    check();assert all(x==1 for x in seen.values())
    m=index(out,exe,d/'merged.tsv')
    assert m['top']==names[root] and m['external']==a['external']
    assert len(m['cells'])==len(a['cells'])+len(b['cells'])-1
    for section in ('refs','expanded','arrays'):
        result={}
        for source,mapping in ((a,names),(b,label)):
            for (u,v),count in source[section].items():
                key=(mapping.get(u,u),mapping.get(v,v))
                assert key not in result
                result[key]=count
        assert result==m[section]
    with out.open('rb') as g,src.open('rb') as f,leaf.open('rb') as h:
        assert g.read(62)==f.read(62)
        for k,(l,r,n) in a['cells'].items():
            if k==PINS:continue
            x,y,z=m['cells'][names.get(k,k)]
            assert n==z
            f.seek(l);g.seek(x)
            if k in names:
                raw=g.read(y-x)
                for old,new in before.items():raw=raw.replace(new,old)
                assert raw==f.read(r-l)
            else:
                assert r-l==y-x
                stream(f,g,r-l,True)
        for k,(l,r,n) in b['cells'].items():
            x,y,z=m['cells'][label.get(k,k)]
            assert n==z
            g.seek(x);h.seek(l)
            assert undo(g.read(y-x))==h.read(r-l)
    assert PINS not in m['paths'] and m['paths'][SP]==m['paths']['npu_hbm_end']==m['paths'][names[STRIP]]==1
    outlines={k:n for k,n in m['paths'].items() if k.endswith('_pins')}
    assert sum(outlines.values())==13
    rams={k:m['paths'][k] for k in sorted(m['external'])}
    assert rams==info['external_sram_instances']
    sites=sum(n for k,n in m['paths'].items() if k.startswith('VIA_via8_9_'))
    if wide:assert m['paths']['npu_flash_end']==1 and sites==397008
    result=dict(top=m['top'],dbu_nm=.25,sha256=sha(out),source=BASE[root],hbm=info['hbm'],spine=LEAF,
                records=m['records'],structures=len(m['cells']),size_bytes=out.stat().st_size,renamed_spine=label,
                renamed_parent=names,old_spine_shapes=48,remaining_placeholders=outlines,external_sram_instances=rams,
                V8_locations=sites,other_geometry_edits=0,full_drc=False,approved=False)
    (d/'proof.json').write_text(json.dumps(result,indent=2)+'\n')
    print('SPINE_VERIFIED',m['top'],result['sha256'],result['size_bytes'],result['structures'],result['records'],flush=True)

if __name__=='__main__':run(*map(Path,sys.argv[1:]))
