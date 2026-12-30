"""Replace only the u_end placeholder. Preserve both libraries and prove reversible edits."""
from collections import Counter
from pathlib import Path
import json, re, struct, sys
from join import index, record, sha

if not __debug__: raise RuntimeError('checks required')
END='npu_hbm_end'
PINS=END+'_pins'
STRIP='npu_strip_parent_trial'
R4='npu_channel_r4_trial'
SRAMS={'ram2p_16x128':16,'ram2p_16x74':2,'ram2p_16x73':2,'ram2p_32x128':4}
HASH={STRIP:'2427b2a118eafe358f9703bef5c760a5bdc5698e91d251bb82648b4859f49f6b',
      R4:'8936005dea8c5ae6ae47326fecbb359b7628c4e389bd63ab8ff91ac947d2b744',
      END:'7ae9c68551d957e80467d994719517a9ba0ebf6658b05ffb190f0916678c7866'}
LABELS={R4:'npu_channel_r4_hbm_trial',STRIP:'npu_strip_hbm_trial'}

def stream(src,dst,n,verify=False):
    while n:
        b=src.read(min(1048576,n))
        assert b
        if verify: assert dst.read(len(b))==b
        else: dst.write(b)
        n-=len(b)

def translator(info,changes):
    table={record(tag,k):record(tag,v) for k,v in changes.items() for tag in (6,18)
           if not (k==PINS and tag==6)}
    back={v:k for k,v in table.items()}
    assert len(table)==len(back) and set(table).isdisjoint(back)
    counts=Counter()
    forward=re.compile(b'|'.join(map(re.escape,table)))
    reverse=re.compile(b'|'.join(map(re.escape,back)))
    def substitution(m):
        key=m[0]
        counts[key]+=1
        return table[key]
    def apply(b):
        return forward.sub(substitution,b)
    def restore(b):
        return reverse.sub(lambda m:back[m[0]],b)
    def verify():
        for name in changes:
            assert counts[record(6,name)]==int(name!=PINS)
            assert counts[record(18,name)]==sum(v for (_,to),v in info['refs'].items() if to==name)
    return apply,restore,verify

def assemble(exe,src,child,d,is_channel):
    d.mkdir(parents=True,exist_ok=True)
    top=R4 if is_channel else STRIP
    assert sha(src)==HASH[top] and sha(child)==HASH[END]
    a=index(src,exe,d/'source.tsv')
    h=index(child,exe,d/'child.tsv')
    assert a['top']==top and h['top']==END and h['external']==set(SRAMS)
    assert a['refs'][STRIP,PINS]==1 and a['cells'][PINS][2]==10146
    assert a['paths'][PINS]==1 and a['paths'][STRIP]==1
    assert {k:h['paths'][k] for k in h['external']}==SRAMS
    assert set(a['external'])==({'ram2p_4096x128','ram2p_64x127'} if is_channel else set())
    collision=set(a['cells'])&set(h['cells'])
    assert len(collision)==(78 if is_channel else 2)
    rename={k:('VIA_H_'+k[4:] if k.startswith('VIA_') else 'H_'+k) for k in sorted(collision)}
    parent={STRIP:LABELS[STRIP],PINS:END}
    if is_channel: parent[R4]=LABELS[R4]
    assert len(set(parent.values()))==len(parent) and len(set(rename.values()))==len(rename)
    assert set(rename.values()).isdisjoint(set(a['paths'])|set(h['paths'])|set(parent.values()))
    assert (set(parent.values())&(set(a['paths'])|set(h['paths'])))=={END}
    patch_h,restore_h,check_h=translator(h,rename)
    patch_a,restore_a,check_a=translator(a,parent)
    out=d/'layout.gds'
    with src.open('rb') as old,child.open('rb') as macro,out.open('xb') as dst:
        head=old.read(62)
        assert head[-20:]==macro.read(62)[-20:]
        dst.write(head)
        for k,(l,r,_) in a['cells'].items():
            assert old.tell()==l
            if k==PINS:
                old.seek(r)
                for m,(x,y,_) in h['cells'].items():
                    assert macro.tell()==x
                    raw=macro.read(y-x)
                    dst.write(patch_h(raw))
                assert macro.read()==b'\x00\x04\x04\x00'
            elif k in parent:dst.write(patch_a(old.read(r-l)))
            else:stream(old,dst,r-l)
        assert old.read()==b'\x00\x04\x04\x00'
        dst.write(b'\x00\x04\x04\x00')
    check_h();check_a()
    j=index(out,exe,d/'merged.tsv')
    assert j['top']==LABELS[top] and set(j['external'])==a['external']|h['external']
    assert len(j['cells'])==len(a['cells'])-1+len(h['cells'])
    for name in ['refs','arrays','expanded']:
        want={}
        for info,mapping in [(a,parent),(h,rename)]:
            for (u,v),n in info[name].items():
                key=(mapping.get(u,u),mapping.get(v,v))
                assert key not in want
                want[key]=n
        assert want==j[name]
    # Independent read at the parser's offsets. Verify every retained byte after reversing names.
    with out.open('rb') as merged,src.open('rb') as old,child.open('rb') as macro:
        assert merged.read(62)==old.read(62)
        for f,info,table,restore in [(old,a,parent,restore_a),(macro,h,rename,restore_h)]:
            for key,(l,r,n) in info['cells'].items():
                if key==PINS: continue
                x,y,z=j['cells'][table.get(key,key)]
                merged.seek(x);f.seek(l)
                assert z==n
                if f is old and key not in parent:
                    assert r-l==y-x
                    stream(f,merged,r-l,True)
                else:assert restore(merged.read(y-x))==f.read(r-l)
    assert PINS not in j['paths'] and j['paths'][END]==1 and j['paths'][LABELS[STRIP]]==1
    pin_nodes={k:n for k,n in j['paths'].items() if k.endswith('_pins')}
    assert sum(pin_nodes.values())==14
    external={k:j['paths'][k] for k in sorted(j['external'])}
    assert sum(external.values())==(56 if is_channel else 24)
    if is_channel:
        assert j['paths']['npu_flash_end']==1
        assert sum(n for k,n in j['paths'].items() if k.startswith('VIA_via8_9_'))==397008
    report=dict(top=j['top'],dbu_nm=0.25,sha256=sha(out),source=HASH[top],hbm=HASH[END],
                size_bytes=out.stat().st_size,structures=len(j['cells']),records=j['records'],
                retained_parent_structures=len(a['cells'])-1,hbm_structures=len(h['cells']),
                renamed_hbm=rename,renamed_parent=parent,old_pin_shapes=10146,
                remaining_placeholders=pin_nodes,external_sram_instances=external,
                other_geometry_edits=0,full_drc=False,approved=False)
    (d/'proof.json').write_text(json.dumps(report,indent=2)+'\n')
    print('VERIFIED',j['top'],report['sha256'],report['size_bytes'],report['structures'],report['records'],flush=True)

if __name__=='__main__':
    assert len(sys.argv)==6 and sys.argv[5] in ['strip','channel']
    assemble(*map(Path,sys.argv[1:5]),sys.argv[5]=='channel')
