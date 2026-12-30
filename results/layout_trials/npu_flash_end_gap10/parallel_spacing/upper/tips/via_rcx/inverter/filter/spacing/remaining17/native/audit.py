"""Audit a fresh 266-rule, 990-window report. It does not declare approval."""
import ast
import hashlib
import json
from pathlib import Path
import sys
if not __debug__:
    raise RuntimeError('Enable assertions')


def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def load(p):return json.loads(p.read_text())


def audit(work,gds,checks,project):
    cache=work/'cache'
    at=work/'outputs'
    con=load(checks/'connect.json')
    m=load(checks/'verified-layout.json')
    assert con['layout']==m['layout']=='98eed34a9e024020' and con['clean'] and not con['faults']
    assert m['full_connectivity'] and m['connect_sha256']==sha(checks/'connect.json') and not m['approved']
    assert len(list(cache.glob('*.gz')))==991
    assert [p.stem for p in sorted(cache.glob('*.gz'))]==[f'{n:06d}' for n in range(991)]
    report=load(at/'drc.json')
    done=load(cache/'audit.json')
    cfg=load(cache/'inputs.json')
    assert done['report']==sha(at/'drc.json') and done['database']==sha(at/'drc.lyrdb.gz')
    assert done['gds_sha256']==cfg['gds']==m['hashes']['gds']==sha(gds)
    assert report['windows']==done['windows']==990 and report['rules_checked']==266
    assert cfg['db_window']==30.0 and cfg['halo']==2.0
    assert cfg['macros'].split()==list(con['macros'])
    assert report['top']==con['top']=='npu_flash_end'
    assert report['inside']=={k:{'placed':v['placed'],'layout':v['layout']} for k,v in con['macros'].items()}
    if done['cached_calls']:assert done['boundary_confirmed']
    assert sum(report['by_rule'].values())==done['markers']==report['violations']
    origin=report['origin']
    assert sum(sum(m.values()) for m in origin.values())==done['markers']
    assert sum(origin.get('wires',{}).values())==report['wires']
    [known]=[ast.literal_eval(t.value) for t in ast.parse(project.read_text()).body if isinstance(t,ast.Assign)
             and any(getattr(v,'id','')=='ROUTER' for v in t.targets)]
    outside={k:v for k,v in origin.get('wires',{}).items() if k not in known}
    out=dict(layout=con['layout'],gds_sha256=cfg['gds'],rules=266,windows=990,
             origin=origin,violations=done['markers'],unexpected_wire_rules=outside,
             power=origin.get('power',{}),approved=False)
    (at/'checked.json').write_text(json.dumps(out,indent=2)+'\n')
    print(con['layout'], report['wires'], outside, out['power'])


if __name__=='__main__':audit(*map(Path,sys.argv[1:]))
