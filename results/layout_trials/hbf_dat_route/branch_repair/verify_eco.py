"""Independent full-Verilog and whole guide-file comparison after reloading the modified DB."""
import itertools
import json
import re
import sys
from pathlib import Path
from cone import trace
from plan_eco import read_rows, route, audit


def canonical_lines(fp,choices):
    # The only allowed changes are these exact noninverting buffers and their
    # single-consumer nets. Reconstruct every other line, including the sink.
    drops=set()
    pattern={}
    patch={}
    for e in choices.values():
        prev=e['start']
        for name,out in zip(e['chain'],e['outputs'],strict=True):
            drops.add(f' wire {out};\n')
            pattern[f' BUFx2_ASAP7_75t_R {name} (.A({prev}),\n']=f'    .Y({out}));\n'
            prev=out
        kind='BUFx2' if e['sink'].startswith('hold') else 'INVx4'
        prefix=f" {kind}_ASAP7_75t_R {e['sink']} (.A("
        patch[prefix+prev+'),\n']=prefix+e['start']+'),\n'
    assert len(drops)==len(pattern)==sum(len(e['chain']) for e in choices.values())
    for line in fp:
        if line in drops:drops.remove(line)
        elif line in pattern:assert next(fp)==pattern.pop(line)
        elif line in patch:yield patch.pop(line)
        else:yield line
    assert not (drops or pattern or patch)


def same_netlist(old,new,choices):
    with old.open() as a,new.open() as b:
        for i,(x,y) in enumerate(itertools.zip_longest(canonical_lines(a,choices),b)):
            assert x==y,(i,x,y)
    cone=trace(new)
    for idx,v in cone.items():
        assert v['common'][0][0]==choices[str(idx)]['sink']
        assert len(v['paths'])==8
    return sum(len(v['paths']) for v in cone.values())


def same_guides(before,after,old,new):
    def rects(model):
        return sorted(f'{x} {y} {u} {v} M{l}\n' for l,m,t,c,x,y,u,v in model)
    index=audit.files(after)
    seen=set()
    count=total=changed=0
    for k,a in audit.files(before):
        if k in old:
            assert k not in seen and sorted(a)==rects(old[k]),k
            seen.add(k)
            if k not in new:continue
        h,b=next(index)
        assert h==k,(h,k)
        if k in new:
            assert sorted(b)==rects(new[k]),k
            changed+=int(a!=b)
        else:
            assert a==b,k
            count+=1
            total+=len(a)
    assert next(index,None) is None and seen==set(old) and set(new)<=seen
    return dict(other_guided_nets=count,other_rectangles=total,changed_guides=changed,
                reused_guides=len(new)-changed,removed_guides=len(old)-len(new))


def run(work,prior,db):
    src=prior/'physical'
    here=work/'physical'
    base=json.loads((prior/'resources.json').read_text())
    assert route.digest(src/'after.v')==base['saved']['verilog_sha256']
    assert route.digest(src/'after.guide')==base['saved']['trial_guide_sha256']
    choices=json.loads((work/'choices.json').read_text())
    plan=json.loads((here/'plan.json').read_text())
    n=plan['removed']
    for name,flags in [('before.log',['PATCH_SAVED '+str(n)]),('run.log',['REOPENED '+str(n),'PLACEMENT_OK'])]:
        text=(here/name).read_text()
        assert all(t in text for t in flags+['finished 0 peak'])
        assert text.count('ADDRESS_CONNECTED ')==len(choices) and '[ERROR' not in text
    endpoints=same_netlist(src/'after.v',here/'after.v',choices)
    old,new=[read_rows(here/k) for k in ('original.tsv','trial.tsv')]
    report=same_guides(src/'after.guide',here/'after.guide',old,new)
    assert endpoints==88 and report['removed_guides']==n
    report.update(verified_raddr_pins=endpoints,exact_structural_delta=True,placement_checked=True,
        original_guide_sha256=base['saved']['original_guide_sha256'],
        verilog_sha256=route.digest(here/'after.v'),trial_guide_sha256=route.digest(here/'after.guide'))
    plan.update(saved=report,baseline_odb_sha256=base['baseline_odb_sha256'],
        prior_odb_sha256=base['trial_odb_sha256'],trial_odb_sha256=route.digest(db),
        scope='Physical ECO on the isolated 73-net guided checkpoint. Global RC only. No detailed DRC or signoff.')
    (work/'resources.json').write_text(json.dumps(plan,indent=2)+'\n')
    print('VERIFIED_ECO',endpoints,report['other_guided_nets'],report['removed_guides'])


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    run(*map(Path,sys.argv[1:]))
