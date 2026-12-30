"""Verify all DEF bytes against the expected route and move exactly six GDS coordinates."""
from pathlib import Path
import json, hashlib,sys
from bridge import shift

if not __debug__:raise RuntimeError()
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def run(old,new,gds,output):
    assert sha(gds)=='70824626ff2c6a11a7608be704c136989af72d133a0559310fec29f3dfec2bc4'
    assert sha(new/'6_final.v')==sha(old/'6_final.v')=='290b8ed22371de59dc4288ab92f51af4fccaf43e7db5c66b5fa8b477c02500f6'
    raw=(old/'6_final.def').read_bytes()
    target=b'    - r_pl_data[90] ( PIN r_pl_data[90] ) ( u_adapter r_pl_data[90] ) + USE SIGNAL\n'
    assert raw.count(target)==1
    start=raw.index(target)
    end=raw.index(b';',start)+1
    lines=raw[start:end]
    assert lines.count(b'1344592')==5 and lines.count(b'VIA56')==2
    expect=lines.replace(b'1344592',b'1344656')
    test=(new/'6_final.def').read_bytes()
    if raw[:start]+expect+raw[end:]!=test:
        pos=test.index(target);print(test[pos:test.index(b';',pos)+1]);raise ValueError('DEF changed outside bridge')
    del raw,test
    changed,edits=shift(gds.read_bytes())
    assert len(changed)==gds.stat().st_size and len(edits)==6
    dest=output/'6_final.gds'
    if not dest.exists():
        with dest.open('xb') as f:f.write(changed)
    assert sha(dest)==hashlib.sha256(changed).hexdigest()
    del changed
    back,reverse=shift(dest.read_bytes(),True)
    assert hashlib.sha256(back).hexdigest()==sha(gds) and reverse==edits
    del back
    report=dict(version='R4',source=sha(gds),layout=sha(dest),files={e:sha(new/('6_final.'+e)) for e in ('v','odb','def')},
        edits=edits,before=lines.decode(),after=expect.decode(),net='r_pl_data[90]',move_nm=64,
        tracks=1,remaining_tip_gap_nm=84,opposite_edge_nm=1344545,via_M5_enclosure_nm=27,
        changed_def_nets=1,changed_gds_elements=5,changed_gds_coordinates=6,netlist_identical=True,approved=False)
    (output/'r4.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ROUNDTRIP_OK',report['layout'],edits,flush=True)

if __name__=='__main__':run(*map(Path,sys.argv[1:]))
