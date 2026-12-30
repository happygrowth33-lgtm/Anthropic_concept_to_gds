"""Chain a checked pair of equivalence reports to exact drive-strength substitutions.

For every netlist byte, permit only the master token of one approved site to differ.
Check input and output terminals and the combinational functions in each library.
The timing of the changed cells and the insides of hard macros are outside this check.
"""
import csv
import gzip
import hashlib
import json
import re
from pathlib import Path
import sys

if not __debug__:
    raise ValueError('Enable assertions')


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def obj(path):
    return json.loads(path.read_text())


def previous(folder,name,final_hash,synthesis_hash,rtl_hash):
    proof=folder/(name+'.json')
    proofhash=sha(proof)
    manifest=folder/(name+'.inputs')
    checks=[s.split('  ',1) for s in (folder/(name+'.ok')).read_text().splitlines()]
    assert [proofhash,str(proof)] in checks and [sha(manifest),str(manifest)] in checks
    inputs={Path(p).name:h for h,p in (s.split('  ',1) for s in manifest.read_text().splitlines())}
    assert inputs['1_1_yosys_canonicalize.rtlil']==rtl_hash
    assert inputs['1_2_yosys.v']==synthesis_hash
    assert inputs['6_final.v']==final_hash
    result=obj(proof)
    assert result['equal'] and not result['difference']
    assert not result['decided_by'].startswith('alumacc')
    assert all(f['neutral'] or f['found'] for f in result['faults'])
    found=sum(bool(f['found']) for f in result['faults'])
    assert found>0
    return dict(proof_sha256=proofhash,functions=result['compared_functions'],
                injected=len(result['faults']),detected=found)


def logic(pdk,corner,pairs):
    lib=pdk/('asap7sc7p5t_INVBUF_RVT_'+corner+'_nldm_220122.lib.gz')
    with gzip.open(lib,'rt') as f:
        cells=dict(re.findall(r'^  cell \((\w+)\) \{\n(.*?)^  \}',f.read(),re.M|re.S))
    results={}
    for a,b,expected in pairs:
        for cell in [a,b]:
            entry=cells[cell]
            assert not re.search(r'^\s*(?:ff|latch|statetable|bus) ?\(',entry,re.M)
            pins=dict(re.findall(r'^    pin \((\w+)\) \{\n(.*?)^    \}',entry,re.M|re.S))
            assert set(pins)=={'A','Y'}
            for name,direction in [('A','input'),('Y','output')]:
                assert re.findall(r'^\s*direction\s*:\s*(\w+);',pins[name],re.M)==[direction]
            assert re.findall(r'^\s*function\s*:\s*"([^"]+)";',entry,re.M)==[expected]
            assert not re.search(r'^\s*three_state\s*:',entry,re.M)
            assert re.findall(r'^\s*power_down_function\s*:\s*"([^"]+)";',entry,re.M)==['(!VDD) + (VSS)']
            results[cell]=expected
    return dict(sha256=sha(lib),functions=results)


def run(proofs,syn,original,trial,pdk,dest):
    local=Path(__file__).resolve().parent
    buffers=local.parents[1]/'enable/measured/plan.txt'
    names={row.split()[0] for row in buffers.read_text().splitlines()}
    with (local/'measured/sites.csv').open() as f:
        inv={r['instance'] for r in csv.DictReader(f)}
    assert len(names)==4 and len(inv)==129 and not names&inv
    pairs=[('BUFx2_ASAP7_75t_R','BUFx4_ASAP7_75t_R','A'),
           ('INVx1_ASAP7_75t_R','INVx2_ASAP7_75t_R','!A')]
    sha0,sha1=sha(original),sha(trial)
    sysha=sha(syn/'1_2_yosys.v')
    rtlsha=sha(syn/'1_1_yosys_canonicalize.rtlil')
    rtl=previous(proofs/'prove4','rtl',sha0,sysha,rtlsha)
    lec=previous(proofs/'prove2','lec',sha0,sysha,rtlsha)
    assert sha1==obj(local/'measured/verified.json')['edits']['v']['sha256']
    sites=set()
    with original.open('rb') as a,trial.open('rb') as b:
        for num,(x,y) in enumerate(zip(a,b,strict=True),1):
            if x==y:continue
            master,k=x.decode().split()[:2]
            assert k in names|inv and k not in sites,(num,x)
            left,right,_=pairs[int(k in inv)]
            assert master==left and x==b' '+left.encode()+b' '+k.encode()+b' (.A('+x.split(b' (.A(',1)[1]
            assert x.replace(left.encode(),right.encode(),1)==y
            sites.add(k)
    assert sites==names|inv
    corners={key:logic(pdk,key,pairs) for key in ('TT','SS','FF')}
    report=dict(scope='top-level combinational logic with the same hard macro cut points',
        original=sha0,trial=sha1,synthesis=sysha,rtlil=rtlsha,prior_rtl=rtl,prior_lec=lec,
        layout='0c4eb2b9f30244d0',lines=num,buffers=len(names),inverters=len(inv),
        corners=corners,logical_substitution_verified=True,approved=False)
    dest.write_text(json.dumps(report,indent=2)+'\n')
    print('verified',num,len(sites),rtl['functions'],lec['functions'],list(corners))


if __name__=='__main__':
    run(*map(Path,sys.argv[1:]))
