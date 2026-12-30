"""Compare exact marker multisets from local trials and, when available, a full stream."""
import gzip
import hashlib
import json
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path
import xml.etree.ElementTree as ET

output = Path(__file__).resolve().parent / 'measured'


def digest(path):
    archive=path.with_name(path.name+'.zst')
    if not path.exists() and archive.exists():
        with subprocess.Popen(['zstd','-qdc',str(archive)],stdout=subprocess.PIPE) as z:
            value=hashlib.file_digest(z.stdout,'sha256').hexdigest()
            assert z.wait()==0
            return value
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def compare(ref, candidate):
    def stats(delta):
        return dict(sorted(Counter(rule for origin, rule, geom in delta.elements()).items()))
    before, after = ref - candidate, candidate - ref
    return dict(total=marker_count(candidate), removed=stats(before), added=stats(after),
                unchanged=sum((ref & candidate).values()))


def marker_count(markers):
    return sum(markers.values())


def on_clip(work):
    output.mkdir(exist_ok=True)
    reference = None
    summary = {}
    for case in ('clip', 'end_29', 'end_62', 'direct'):
        path = work / (case+'.rules.json')
        doc = json.loads(path.read_text())
        assert doc['core_nm'] == [19000,63000,27000,71000]
        assert doc['rules_loaded'] == 266
        assert doc['file'] == case+'.gds'
        data = Counter((m['origin'],m['rule'],m['geometry']) for m in doc['markers'])
        if reference is None:
            reference = data
        result = compare(reference,data)
        result['non_exempt_M4_S1'] = sum(1 for _,k,_ in data.elements() if k=='M4.S.1')
        result['gds_sha256'] = digest(work / doc['file'])
        if case != 'clip':
            result['geometry'] = json.loads((work / (case+'.json')).read_text())
        summary[case] = result
        shutil.copy2(path,output/path.name)
    assert summary['clip']['non_exempt_M4_S1']==2
    assert summary['direct']['removed']=={'M4.S.1':2,'M4.S.5':4}
    assert not summary['direct']['added']
    assert all(summary[k]['added'] for k in ('end_29','end_62'))
    report = dict(scope='12 by 12 um GDS cutout, 8 by 8 um core, project deck excluding latch-up',
                  core_nm=doc['core_nm'], rules=doc['rules_loaded'], results=summary)
    (output/'local.json').write_text(json.dumps(report,indent=2)+'\n')
    print({k:(v['total'],v['removed'],v['added']) for k,v in summary.items()})
    return summary


def full(folder):
    doc = json.loads((folder/'drc.json').read_text())
    assert doc['top']=='weight_stage_ctl'
    markers = Counter()
    with gzip.open(folder/'drc.lyrdb.gz','rb') as stream:
        for _,item in ET.iterparse(stream):
            if item.tag != 'item':
                continue
            key = (item.findtext('comment'), item.findtext('category').strip("'"),
                   tuple(v.text for v in item.findall('values/value')))
            assert item.findtext('cell') == doc['top']
            markers[key] += 1
            item.clear()
    assert marker_count(markers)==doc['violations']
    assert Counter(k for _,k,_ in markers.elements())==doc['by_rule']
    assert Counter((o,k) for o,k,_ in markers.elements())=={(o,k):v for o,r in doc['origin'].items() for k,v in r.items()}
    return doc,markers


def whole(work,parent,summary):
    new = work/'stream'
    before = Path(str(parent)+'.check')
    folder = Path('results/asap7/weight_stage_ctl/base')
    a,b = [json.loads((f/'connect.json').read_text()) for f in [before,new]]
    for k in ('top','instances','of_them_in_netlist','pins','nets','ports','pieces_vdd','pieces_vss',
              'vias_without_metal','wires_with_another_name','pins_on_constants','crumbs_at','clean'):
        assert a[k]==b[k], k
    assert b['clean'] and a['layout']!=b['layout'] and not b['faults']
    for n in ('6_final.v','weight_stage_ctl.lef'):
        assert digest(parent/folder/n)==digest(new/folder/n)
    changes = json.loads((new/folder/'6_final.json').read_text())
    assert digest(parent/folder/'6_final.def') == changes['sha256_before']
    assert digest(new/folder/'6_final.def') == changes['sha256_after']
    q,x=full(before)
    r,y=full(new)
    for k in ('windows','rules_checked','upper_metals_only','latchup','inside'):
        assert q[k]==r[k]
    delta=compare(x,y)
    print('Full',delta)
    assert delta['removed']==summary['direct']['removed'] and not delta['added']
    assert not r['origin']['wires'].get('M4.S.1')
    assert all(o=='wires' for o,k,g in (x-y).elements())
    result=dict(scope='Separate net326 trial on original extraction geometry. No slew buffers.',
                full_gds_sha256=digest(new/folder/'6_final.gds'), netlist_sha256=digest(new/folder/'6_final.v'),
                original_layout=a['layout'], trial_layout=b['layout'], before_wires=q['wires'],
                after_wires=r['wires'], full_delta=delta, def_change=changes)
    for f in ('connect.json','drc.json','drc.lyrdb.gz'):
        shutil.copy2(new/f,output/('direct_'+f))
    (output/'full.json').write_text(json.dumps(result,indent=2)+'\n')


if __name__=='__main__':
    work=Path(sys.argv[1])
    local=on_clip(work)
    if len(sys.argv)==3:
        whole(work,Path(sys.argv[2]),local)
