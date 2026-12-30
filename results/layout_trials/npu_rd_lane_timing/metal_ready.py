"""Use the project judge on a private, read-only view of the R2 artifacts.

Usage: metal_ready.py M7_DIR R2_DIR TIMING1_RUN_DIR
Run the band and revision reports first. This never edits a run, the queue,
the plan, the review notes or the judge. It records missing evidence even
where the project judge by itself would not flag an absent file.
"""
import json
import os
from pathlib import Path
import sys
import tempfile

from metal_audit import load, sha


def check(original, trial, timing1):
    repo = Path.cwd().resolve()
    source = Path(__file__).resolve().parent/'measured'/'spacing'
    home = timing1.parents[1]
    parent = load(home/'jobs'/(timing1.name+'.json'))
    assert parent['block'] == 'npu_rd_lane' and parent['ps'] == 1000
    root = parent['eco_of']
    name = root+'_m7r2'
    base = Path('results/asap7/npu_rd_lane/base')
    logs = Path('logs/asap7/npu_rd_lane/base')
    assert (repo/'flow/judge.py').samefile(home/'flow/judge.py')
    current = load(source/'summary.json')
    interface = load(source/'metal_interface.json')
    route = load(source/'shifted/report.json')
    timing = current['timing_1000ps']
    assert current['gate_file_match']
    assert current['gds_sha256'] == sha(trial/'6_final.gds')
    assert current['def_sha256'] == sha(trial/'6_final.def')
    assert current['spef_sha256'] == sha(trial/'6_final.spef')
    assert current['odb_sha256'] == sha(trial/'6_final.odb') == route['odb_sha256']
    assert current['route_drc'] == route['route_drc']
    assert route['check_placement'] and route['design_is_routed']
    assert sha(trial/'models/npu_rd_lane.lef') == interface['sha256_lef']
    assert sha(trial/'models/npu_rd_lane.lef') == sha(timing1/base/'npu_rd_lane.lef')
    assert interface['pins']==1509 and interface['parent_lef_identical']
    assert current['existing_proofs']['lec']['equal'] and current['existing_proofs']['rtl']['equal']
    assert all(sha(timing1/base/f)==sha(home/'runs'/root/base/f) for f in
               ['1_1_yosys_canonicalize.rtlil','1_2_yosys.v'])
    assert sha(timing1/base/'6_final.v') == sha(trial/'sta'/base/'6_final.v')
    for ext in ['def','gds','spef','odb']:
        assert (trial/'sta'/base/('6_final.'+ext)).samefile(trial/('6_final.'+ext))
    for key,value in load(timing1/'sources.json').items():
        assert sha(repo/key) == sha(timing1/'src'/key) == value
    missed = []
    if not route['full_coverage']:
        missed.append("OpenROAD full area")
    if not current['full_gds']:
        missed.append("GDS rule check")
    if not current['drop_mv']:
        missed.append("voltage drop")
    for c in ['TT','FF','SS']:
        if c not in timing or c not in interface['corners']:
            missed.append('timing and Liberty '+c)
        else:
            assert sha(trial/'sta/views'/('npu_rd_lane_'+c+'.lib')) == interface['corners'][c]['sha256']
            assert sha(trial/'sta'/('signoff_'+c+'.txt')) == sha(source/('metal_'+c+'.log'))
    os.environ['LAY_HOME'] = str(home)
    sys.path.insert(0, str(repo/'flow'))
    import judge
    lay = judge.lay
    assert lay.HOME.samefile(home)
    job = dict(parent, run=name, src=str(repo))
    with tempfile.TemporaryDirectory(prefix='rd-lane-review-') as td:
        private = Path(td)
        runs, jobs = private/'runs', private/'jobs'
        run = runs/name
        checks = runs/(name+'.check')
        for folder in (run/base,run/logs,checks,jobs):
            folder.mkdir(exist_ok=True,parents=True)
        (jobs/(name+'.json')).write_text(json.dumps(job))
        (runs/(root+'.read')).symlink_to(home/'runs'/(root+'.read'))
        for f in ['sources.json','src']:
            (run/f).symlink_to(timing1/f)
        for f in ['1_1_yosys_canonicalize.rtlil','1_2_yosys.v']:
            (run/base/f).symlink_to(timing1/base/f)
        for f in (trial/'sta'/base).iterdir():
            (run/base/f.name).symlink_to(f)
        (run/'gates').symlink_to(trial/'review/gates')
        for c in timing:
            f='signoff_'+c+'.txt'
            (run/f).symlink_to(trial/'sta'/f)
        for key in ('connect','sides','lec','rtl'):
            path=(original if key in ('lec','rtl') else trial)/'check'/(key+'.json')
            exact=source.parent/('metal_'+key+'.json') if key in ('lec','rtl') else source/(key+'.json')
            assert load(path)==load(exact)
            (checks/path.name).symlink_to(path)
        for status,k in [('full_gds','drc'),('drop_mv','drop')]:
            if current[status] is not None:
                path=trial/'check'/(k+'.json')
                (checks/path.name).symlink_to(path)
        if route['full_coverage']:
            assert not route['missing'] and route['checked_stripes']==route['total_stripes']==48
            assert isinstance(route['route_drc'],int) and route['route_drc']==route['checked_markers']
            # Only routing changed. Keep the existing cell/area report, and express
            # the two new, independently measured routing metrics in lay.rows format.
            (run/logs/'6_report.json').symlink_to(timing1/logs/'6_report.json')
            metrics={'detailedroute__route__drc_errors':route['route_drc'],
                     'detailedroute__route__wirelength':route['wirelength_um']}
            (run/logs/'5_2_route.json').write_text(json.dumps(metrics))
        old_runs,old_jobs = lay.RUNS,lay.JOBS
        try:
            lay.RUNS, lay.JOBS = runs,jobs
            q=lay.read_of(name,'npu_rd_lane')
            assert q and q['equal'] and q['passed']==1 and q['failed']==0 and q['clocks']==1945216
            assert lay.layout_of(job).samefile(trial/'6_final.gds')
            review=load(source/'visual_review.json')
            assert review['gds_sha256']==current['gds_sha256']
            assert len(review['images'])==7 and all(sha(trial/'review'/f)==h for f,h in review['images'].items())
            line,clean,closed=judge.judge(job,{name:{'picture':review['picture']}})
            read={k:q[k] for k in ('equal','passed','failed','tests','registers','clocks')}
        finally:
            lay.RUNS, lay.JOBS = old_runs,old_jobs
    # The formatter defaults the macro count to zero before the full
    # routing file exists. Retain only the real decision and wait reasons.
    verdict = line.split(" | 158.976 x ",1)[0] if not route['full_coverage'] else line
    result=dict(candidate=name,official_record_changed=False,
                scope="Isolated project judge with a visual review tied to the exact GDS and seven image hashes. A missing routing metric is never a pass.",
                judge_sha256=sha(repo/'flow/judge.py'),gds_sha256=current['gds_sha256'],
                read_from=root,read=read,area_checked=route['checked_stripes'],wait_for=missed,
                judge_line=verdict,judge_no_failure=clean,judge_closed=closed)
    (source/'precheck.json').write_text(json.dumps(result,indent=2)+'\n')
    print(verdict[:210],missed)


if __name__ == '__main__':
    check(*(Path(x).resolve() for x in sys.argv[1:]))
