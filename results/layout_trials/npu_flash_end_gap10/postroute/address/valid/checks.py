"""Reconcile extracted timing and independent physical checks for the four-net lane."""
import gzip, json, re, sys
from pathlib import Path
here = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(here))
import measure, physical

saved = here / 'measured'
evidence = saved / 'valid'
corners = ('TT', 'FF', 'SS')

def load(p):
    return json.loads(p.read_text())

def timings(base, corner, screen=False):
    folder = base / ('clock/balanced' if screen else 'parent')
    view = base / 'views' / f'npu_rd_lane_{corner}.lib'
    result = measure.parent(folder, corner)
    dep = (folder/f'{corner}.inputs').read_text().splitlines()
    assert dep[0] == f'{measure.sha(view)}  {view}'
    log = (folder/f'{corner}.log').read_bytes()
    if screen:
        assert b'SAME_BOUNDING_BOXES 19\n' in log and b'CLOCK_EVALUATED' in log
        assert dep[:6] == (base/f'parent/{corner}.inputs').read_text().splitlines()
    matches = re.findall(rb'^PAIR (\w+) (\w+) ([-0-9.]+) (\S+) (\S+)$', log, re.M)
    points = {(d.decode(), m.decode(), a.decode(), b.decode()):float(t) for d,m,t,a,b in matches}
    assert len(points) == len(matches) == 6064
    return result, dep, points, log

def corner_pair(q, v, c, screen):
    a, left, old, logged = timings(q, c, screen)
    b, right, new, log = timings(v, c, screen)
    assert left[1:6] == right[1:6] and left[0] != right[0]
    assert old.keys() == new.keys()
    if screen:
        assert len(left) == len(right) == 8 and [k.split()[0] for k in left[6:]] == [k.split()[0] for k in right[6:]]
        assert re.findall(rb'^TRIAL_MASTER (.+)$', log, re.M) == re.findall(rb'^TRIAL_MASTER (.+)$', logged, re.M)
        assert len(re.findall(rb'^TRIAL_MASTER ', log, re.M)) == 19
    else:
        assert len(left) == len(right) == 6
    (evidence / (('screen_' if screen else 'parent_')+c+'.log.gz')).write_bytes(gzip.compress(log,mtime=0))
    deltas = [dict(mode=k[1], start=k[2], end=k[3], before_ps=old[k], after_ps=new[k],
                   change_ps=round(new[k]-old[k],5)) for k in sorted(old)
              if k[0]=='outbound' and k[2].split('/')[-1] in ('wr_v_o','wr_o[128]')]
    assert len(deltas) == 16
    print(c, 'screen' if screen else 'parent', b['setup_ps'], b['hold_ps'], b['max']['all_negative'], b['min']['all_negative'])
    return b, deltas

def collect(case, reference, out):
    q, v = case/'spaced', case/'valid'
    tt = load(saved/'valid.json')
    assert not tt['approved'] and tt['checks']['connect']['clean'] and not tt['checks']['sides']['wrong']
    base = Path((v/'stage').read_text().strip())/'results/asap7/npu_rd_lane/base'
    for f in ['route.ok','rcx.ok','merge.ok','stream.ok','inputs.sha','check/valid.ok','check/inputs.sha']:
        measure.verify(v/f)
    for name, sha in tt['digests'].items():
        folder = out if name.endswith('.gz') else v/'views' if name.endswith('.lib') else base
        assert sha == measure.sha(folder/name), name
    report = dict(approved=False, parent_gds_changed=False,
                  method='Extracted child views at 1000 ps. Four instances. Original parent SPEF for both parent cases. Screen changes only the in-memory clock cells.',
                  digests=tt['digests'].copy(), checks=tt['checks'].copy(), corners={})
    if (v/'check/drc.ok').exists():
        previous = load(saved/'drc_delta.json')
        assert previous['baseline']['sha256'] == measure.sha(reference/'drc.lyrdb.gz')
        assert measure.sha(base/'6_final.gds') == (v/'check/drc.inputs').read_text().split()[0]
        physical.diff_gds(v, reference, evidence)
        delta = load(evidence/'drc_delta.json')
        assert delta['baseline'] == previous['baseline']
        check = load(evidence/'drc.json')
        assert check['violations'] == delta['candidate']['count']
        report['checks']['drc'] = check
    if (v/'check/bands/complete.sha').exists():
        physical.check_bands(v, evidence, tt['digests']['6_final.odb'])
        route = load(evidence/'route_checks.json')
        report['checks']['route'] = {k:v for k,v in route.items() if k!='regions'}
        report['checks']['route']['count'] = len(route['regions'])
    summaries, changes = [], []
    for c in corners:
        if not (v/'parent'/f'{c}.ok').exists():
            continue
        measure.verify(v/f'{c}.ok')
        measure.verify(v/f'{c}.inputs')
        text = (v/f'{c}.log').read_text()
        assert f'VALID_MODEL_DONE {c}' in text
        stats = measure.slim(measure.stats(text,'npu_rd_lane',c))
        lib = v/'views'/f'npu_rd_lane_{c}.lib'
        report['digests'][lib.name] = measure.sha(lib)
        (evidence/f'lane_{c}.log.gz').write_bytes(gzip.compress(text.encode(),mtime=0))
        data = report['corners'][c] = dict(child=stats)
        if c == 'TT':
            assert stats == tt['child']
        for flag, label, title in ((False,'parent','기존 상위 클록'),(True,'screen','상위 클록 셀 19개 교체 가정')):
            if flag and not (v/'clock/balanced'/f'{c}.ok').exists():
                continue
            parent, paths = corner_pair(q, v, c, flag)
            if c == 'TT':
                assert parent == tt[label]
            data[label] = parent
            data[label+'_paths'] = paths
            summaries.append([c, title, stats['setup_reg_ps'],stats['hold_reg_wns_ps'],stats['setup_pins_rule_ps'],
                              parent['setup_ps'],parent['hold_ps'],parent['max']['all_negative'],parent['min']['all_negative'],
                              *[parent['min']['by_interface'].get(t,0) for t in ['inbound','outbound','other']]])
            changes.extend([c,title,*rec.values()] for rec in paths)
    assert 'TT' in report['corners']
    (evidence/'summary.json').write_text(json.dumps(report,indent=2)+'\n')
    measure.writecsv(out/'NPU-valid-corners-KO.csv',['코너','상위 블록 조건','레인 내부 셋업 (ps)','레인 내부 홀드 (ps)','레인 핀 셋업 (ps)',
                     '상위 내부 셋업 (ps)','상위 내부 홀드 (ps)','셋업 위반 단자','홀드 위반 단자','홀드 중 링크→레인','홀드 중 레인→링크','홀드 중 그 외'],summaries)
    measure.writecsv(out/'NPU-valid-paths-KO.csv',['코너','상위 블록 조건','분석 유형','송신 단자','수신 단자','주소 수정 (ps)','추가 수정 (ps)','여유 변화 (ps)'],changes)

if __name__=='__main__':
    collect(*map(Path, sys.argv[1:]))
