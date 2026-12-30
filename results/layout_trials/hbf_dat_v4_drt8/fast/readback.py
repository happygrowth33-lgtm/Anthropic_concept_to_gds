"""Verify a multi-net routed ECO against Short2 after OpenDB serialize / reload."""
from pathlib import Path
import sys, json, gzip, hashlib
from cluster import data, graph, stats, sha


def split(path, names):
    ext = hashlib.sha256()
    full = hashlib.sha256()
    nets = {}
    with (gzip.open(path, 'rb') if path.suffix == '.gz' else path.open('rb')) as stream:
        for line in stream:
            full.update(line)
            if line.startswith(b'    - ') and line.split()[1] in names:
                name = line.split()[1].decode()
                assert name not in nets
                ext.update(line)
                rows = [line]
                while not rows[-1].rstrip().endswith(b';'):
                    rows.append(next(stream))
                    full.update(rows[-1])
                nets[name] = b''.join(rows).decode()
            else:
                ext.update(line)
    assert set(k.encode() for k in nets) == names
    return nets, ext.hexdigest(), full.hexdigest()


def run(src, verilog, plan_dir, wd, dest):
    plan = json.loads((plan_dir/'plan.json').read_text())
    names = {n.encode() for n in plan['selected']}
    assert len(names)==len(plan['selected'])>0
    assert b'net30864' not in names
    assert plan['files']['ops.tsv']==sha(plan_dir/'ops.tsv')
    before, keep, parent = split(src, names)
    after, intact, altered = split(wd/'changed.def', names)
    assert parent!=altered and keep==intact
    assert sha(verilog)==sha(wd/'changed.v')
    pts = []
    nets = {}
    for n in plan['selected']:
        expected = plan_dir/(n+'.route')
        record=plan['nets'][n]
        assert sha(expected)==record['sha256']
        old, new = data(before[n]),data(after[n])
        assert old!=new and new==data(expected.read_text())
        contacts=graph(old)
        assert contacts==graph(new) and len(contacts)==2
        assert stats(old)==record['original'] and stats(new)==record['proposal']
        nets[n]=dict(original=stats(old),modified=stats(new),terminals=contacts,route_sha256=sha(expected))
        for layer,x,y,typ,a,b,*_ in new:
            pts.append((int(x),int(y)))
            if typ=='wire':pts.append((int(a),int(b)))
    xs,ys=zip(*pts)
    bbox=[min(xs),min(ys),max(xs),max(ys)]
    totals={k:{t:sum(v[k][t] for v in nets.values()) for t in ('total_nm','via_count')} for k in ('original','modified')}
    summary=dict(approved=False,scope='Pre-fill on top of Short2. All other DEF bytes including terminal declarations unchanged. Verilog matches the source. No DRC or timing credit.',parent_def=parent,trial_def=altered,netlist=sha(verilog),other_bytes=keep,trial_odb=sha(wd/'changed.odb'),bbox_nm=bbox,totals=totals,nets=nets)
    dest.write_text(json.dumps(summary,indent=2)+'\n')
    print('MATCHED',len(names),bbox,totals)


if __name__=='__main__':
    run(*map(Path,sys.argv[1:]))
