"""Check all guides, not only the two modified nets, after a separate OpenROAD reload."""
from bypass import *
from marker_review import inspect,parse,signals
def validate(t,summary,guide,report,out):
    before,after=map(read_rows,[t/'original.tsv',t/'trial.tsv'])
    assert sha(t/'before.guide')==sha(guide)
    assert sha(t/'before.v')==sha(t/'after.v')
    checked=audit.check_saved(t,before,after)
    assert checked['changed_nets']==2 and checked['placement_checked']
    rec=json.loads(summary.read_text())
    assert rec['after']==[955,1028] and rec['before']==[969,1043] and not rec["overflow_increases"]
    raw=parse(report.read_text())
    _,g0=inspect(guide,raw)
    _,g1=inspect(t/'after.guide',raw)
    moves=[]
    for row in raw.elements():
        for net,old,new in zip(signals(row),g0[row],g1[row],strict=True):
            if net in after:
                assert row[1]=='M6' and old==0 and new>0
                moves.append(dict(net=net,box=row[2],gap_nm=new))
            else:assert old==new
    assert len(moves)==2
    for v in rec['nets']:
        n=v['net']
        a,b=[audit.trace(rows[n],True) for rows in [before,after]]
        assert a[2]==b[2] and len(b[2])==2
        assert [len(a[0]),len(a[1]),len(b[0]),len(b[1])]==[v['old_edges'],v['old_vias'],v['edges'],v['vias']]
        assert any(r['net']==n and r['gap_nm']==v['trial_nm'] for r in moves)
    result=dict(summary=rec,validation=checked,distances=moves,trial_odb_sha256=sha(t/'trial.odb'),
                detail_route=False,timing_checked=False,reference_report=sha(report))
    (out/'checked.json').write_text(json.dumps(result,indent=2)+'\n')
    print('Matched',checked['unchanged_nets'],checked['unchanged_rectangles'],moves)
if __name__=='__main__':validate(*map(Path,sys.argv[1:]))
