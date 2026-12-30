"""Run the unmodified project decision logic in a private view of the verified ten-buffer files."""
from pathlib import Path
import sys
import json
import hashlib
import gzip
import os
import tempfile


def sha(f):
    with f.open('rb') as fd:
        return hashlib.file_digest(fd,'sha256').hexdigest()


def load(f):
    return json.loads(f.read_text())


def review(run,check):
    repo=Path(__file__).resolve().parents[3]
    here=Path(__file__).resolve().parent
    dest=here/'measured/ten'
    out=load(dest/'lineage.json')
    home=run.parents[1]
    assert run.name==out['trial'] and run.parent==home/'runs'
    os.environ['LAY_HOME']=str(home)
    sys.path.insert(0,str(repo/'flow'))
    import judge
    lay=judge.lay
    job=load(home/'jobs'/(run.name+'.json'))
    key=job['block']
    parent=run.parent/out['before']
    src=Path('results/asap7')/key/'base'
    assert key=='weight_stage_ctl' and job['eco_of']==parent.name
    assert (run/'state').read_text().startswith('done ')
    assert (parent/'sources.json').read_bytes()==(run/'sources.json').read_bytes()
    assert all(sha(run/'src'/k)==v for k,v in load(run/'sources.json').items())
    for name,digest in out['common'].items():
        assert sha(parent/src/name)==sha(run/src/name)==digest
    for f,h in [('6_final.gds','gds_sha256'),('6_final.v','netlist_sha256'),(key+'.lef','lef_sha256')]:
        assert sha(run/src/f)==out[h]
    assert sha(dest/'rtl_parent.json')==out['rtl_proof_from_parent']
    assert sha(parent.with_suffix('.check')/'rtl.json')==out['rtl_proof_from_parent']
    with gzip.open(run/(key+'.gds.gz'),'rb') as g:
        assert hashlib.file_digest(g,'sha256').hexdigest()==out['gds_sha256']
    visual=load(dest/'visual_review.json')
    assert visual['gds_sha256']==out['gds_sha256'] and sha(run/(key+'.png'))==visual['image_sha256']
    with tempfile.TemporaryDirectory(prefix='weight-stage-audit-') as q:
        root=Path(q)
        runs,jobs=root/'runs',root/'jobs'
        target=runs/(run.name+'.check')
        target.mkdir(parents=True)
        jobs.mkdir()
        (runs/run.name).symlink_to(run)
        (jobs/(run.name+'.json')).symlink_to(home/'jobs'/(run.name+'.json'))
        (target/'rtl.json').symlink_to(dest/'rtl_parent.json')
        read_dir=parent.with_suffix('.read')
        read_state=(read_dir/'state').read_text().split()[0]
        if read_state=='done':
            (runs/read_dir.name).symlink_to(read_dir)
        for step in ['connect','sides','lec','drc','drop']:
            proof=dest/(step+'.json')
            if step in ('drc','drop') and not proof.exists():continue
            assert proof.read_bytes()==(check/proof.name).read_bytes()
            (target/proof.name).symlink_to(proof)
        old=lay.RUNS,lay.JOBS
        try:
            lay.RUNS,lay.JOBS=runs,jobs
            assert lay.layout_of(job).samefile(run/src/'6_final.gds')
            line,clean,closed=judge.judge(job,{run.name:{'picture':visual['picture']}})
            read=lay.read_of(run.name,key)
            if read_state=='done':
                assert read and read['read'][parent.name]==out['common']['1_1_yosys_canonicalize.rtlil'][:12]
        finally:
            lay.RUNS,lay.JOBS=old
    results=dict(candidate=run.name,scope='Private review of the isolated ten-buffer layout with the original project judge. No project registration.',
                 judge_line=line,judge_no_failure=clean,judge_closed=closed,judge_sha256=sha(repo/'flow/judge.py'),
                 gds_sha256=out['gds_sha256'],read_state=read_state)
    (dest/'precheck.json').write_text(json.dumps(results,indent=2)+'\n')
    print(line[:330])


if __name__ == '__main__':
    review(*[Path(f).resolve() for f in sys.argv[1:]])
