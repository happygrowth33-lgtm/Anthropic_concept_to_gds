"""Verify local placement, SAT logs, connection summaries and all three paired STA runs."""
import csv
import hashlib
import json
from pathlib import Path
import re
import sys

if not __debug__:
    raise RuntimeError("Use Python without -O")

src = Path(__file__).resolve().parent
data = src / 'measured'
corners = ['SS', 'TT', 'FF']


def read(p):
    return json.loads(p.read_text())


def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def physical():
    p = read(data / 'physical.json')
    links = read(data / 'connect.json')
    orig = read(data / 'original/connect.json')
    assert links['clean'] and not links['faults'] and links['pins'] == 786781
    assert orig['layout'] == p['parent_layout'] == 'a513e062a30b3038'
    assert links['layout'] == '9561d0e43185faa8'
    for k in ('nets', 'wires', 'ports', 'macros', 'pieces_vdd', 'pieces_vss', 'crumbs_at',
              'vias_without_metal', 'wires_with_another_name', 'of_them_without_a_wire'):
        assert links[k] == orig[k], k
    assert links['pieces_vdd'] == links['pieces_vss'] == links['crumbs'] == 1
    assert links['instances'] == p['site_checks'] + p['macros'] == 358802
    assert links['nets'] == 29585 and p['signals'] == 29428
    assert p['additional_power_terms_per_supply'] == 7
    delta = read(src / 'delta.json')
    for ext in ('gds','def'):
        assert delta[ext]['result'] == p[ext + '_sha256']
    design = read(data / 'screen.json')
    changes = [r.split() for r in (data / 'plan.txt').read_text().splitlines()]
    assert [r[0] for r in changes] == p['swaps']
    assert len(changes) == 4 and len(design) == 6
    for name, entry in design.items():
        lost = sum(i['lost_nm2'] for i in entry['overlap'].values())
        assert (name in p['swaps']) == entry['selected'] == (lost == 0)
        assert lost in (0,162)
    logs = {'placement.log':'DRIVE_PLACED 358802', 'connect.log':'"clean": true',
            'extract.log':'RETURN_EXTRACTED', 'physical.log':'29428 non-power DEF nets byte identical'}
    for name, marker in logs.items():
        text = (data / name).read_text()
        assert marker in text and 'finished 0 peak' in text and '[ERROR' not in text, name
    sat = read(data / 'sat/summary.json')
    for c in corners:
        test = data / 'sat' / (c + '.log')
        assert sat[c]['log_sha256'] == sha(test)
        assert sat[c]['inputs'] == sat[c]['changes'] == 4
        assert 'SAT proof finished - no model found: SUCCESS!' in test.read_text()
    return links


def analyze(base, corner):
    path = base / (corner + '.log')
    raw = path.read_text()
    checks = {s:float(v) for s, v in re.findall(
        r'^SIGNOFF asap7 npu_flash_end ' + corner + r' (\w+) ([-0-9.]+)$', raw, re.M)}
    assert checks['check_ps'] == 1000
    assert 'finished 0 peak' in raw and '[ERROR' not in raw and 'stopping only this trial' not in raw
    for name in ('WINDOW_COMPLETE', 'TRUNK_TIMING','C3_TIMING'):
        assert raw.count(name + ' ' + corner + '\n') == 1
    samples = {(a,b,c,d):float(x) for a,b,x,c,d in re.findall(
        r'^PAIR (outbound|inbound) (max|min) (\S+) (\S+) (\S+)$',raw,re.M)}
    assert len(samples) == 6064
    worst = {}
    for mode in ('max','min'):
        paths = re.findall(r'^NEAREST ' + mode + r' (\d+) (\S+) (\S+) (\S+)$', raw, re.M)
        assert len(paths) == 10 and paths[0][0] == '1'
        _, s, a, b = paths[0]
        worst[mode] = dict(slack_ps=float(s), src=a, dst=b)
        checks['negative_' + mode] = int(re.search(r'^NEG_TOTAL ' + mode + r' (\d+)$',raw,re.M)[1])
        assert len(re.findall(r'^NEG ' + mode + ' ',raw,re.M)) == checks['negative_' + mode]
    neg = {b:(a,float(s)) for s,a,b in re.findall(r'^NEG max (\S+) (\S+) (\S+)$',raw,re.M)}
    assert len(neg) == checks['negative_max']
    inputs = (base / (corner + '.inputs')).read_text().splitlines()
    capture = read(base / (corner + '.mounts.json'))
    assert capture['tag'] == capture['corner'] == corner
    assert inputs[:5] == capture['views'] and '/valid/views/npu_rd_lane_' + corner + '.lib' in inputs[0]
    assert inputs[6].endswith('  ' + capture['model'])
    assert Path(capture['odb']).with_suffix('.spef') == Path(capture['model'])
    return (dict(metrics=checks, worst=worst, sha256=sha(path),
                 inputs=[v.split()[0] for v in inputs]), samples, neg)


def measure(c):
    x,p,m = analyze(data / 'original',c)
    y,q,n = analyze(data,c)
    assert x['inputs'][:5] == y['inputs'][:5] and x['inputs'][7:] == y['inputs'][7:]
    assert x['inputs'][5] != y['inputs'][5] and p.keys() == q.keys()
    rc = read(data / 'rc.json')
    assert rc['d_net'] == 29402 and len(rc['model_changes']) == 8
    assert rc['spef_sha256'] == [x['inputs'][6], y['inputs'][6]]
    def warnings(folder):
        return [ln for ln in (folder / (c + '.log')).read_text().splitlines() if ln.startswith('[WARNING')]
    assert warnings(data) == warnings(data / 'original')
    shared = {k for k in m.keys() & n.keys() if m[k][0] == n[k][0]}
    changed = {k:dict(start=m[k][0], before=m[k][1], after=n[k][1],
                      delta=round(n[k][1]-m[k][1],5)) for k in sorted(shared) if m[k] != n[k]}
    result = dict(before=x, after=y, pairs=len(p), pair_differences=sum(p[k] != q[k] for k in q),
                  new_negative=sorted(n.keys()-m.keys()), closed=sorted(m.keys()-n.keys()),
                  changed_launch=sorted((n.keys() & m.keys())-shared), same_launch_changes=changed)
    if c == 'SS':
        focus = '_14340_/ENA'
        assert focus in shared and m[focus][0] == 'u_link/xs[37]'
        result['first_enable'] = changed[focus]
        assert m[focus][1] == -440.76852
    return result



def stages(dst):
    def path(source):
        raw=(source/'SS.log').read_text().split('NEAREST max 10 ')[1].split('data arrival time')[0]
        rows={}
        active=False
        for line in raw.splitlines():
            if 'u_link/xs[37] (npu_link_host)' in line:
                active=True
            if not active or ' (' not in line:
                continue
            parts = line.split()
            pin,cell=parts[-2:]
            assert pin not in rows
            rows[pin]=(cell.strip('()'),float(parts[-6]),float(parts[-5]),float(parts[-4]))
        assert len(rows) == 11 and list(rows)[-1]=='_14340_/ENA'
        return rows
    before=path(data/'original')
    after=path(data)
    assert list(before)==list(after)
    with (dst/'stages.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['핀','이전 셀','변경 셀','이전 전이(ps)','변경 전이(ps)','이전 지연(ps)','변경 지연(ps)',
                         '절감 시간(ps)','누적 절감 시간(ps)'])
        for pin in before:
            a, b=before[pin],after[pin]
            writer.writerow([pin,a[0],b[0],a[1],b[1],a[2],b[2],round(a[2]-b[2],5),round(a[3]-b[3],5)])
    assert abs(before[pin][3]-after[pin][3]-12.63818)<0.0001
    return True


def write(dst):
    stages(dst)
    summary = dict(layout=physical()['layout'], approved=False, corners={})
    rows = []
    for c in corners:
        result = measure(c)
        summary['corners'][c] = result
        for label,n in [('before','C3-U3'),('after','C3-U3-E4')]:
            r = result[label]
            m,w = r['metrics'],r['worst']
            rows.append([c,n,w['max']['slack_ps'],w['min']['slack_ps'],m['negative_max'],m['negative_min'],
                         m['setup_in_ps'],m['hold_in_ps'],int(m['slew_violations']),w['max']['src'],w['max']['dst']])
        print(c, rows[-1][2:9], result['pair_differences'], 'changed interface comparisons')
    (dst / 'summary.json').write_text(json.dumps(summary,indent=2) + '\n')
    with (dst / 'timing.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['코너','시험안','내부 셋업(ps)','내부 홀드(ps)','내부 셋업 위반','내부 홀드 위반',
                         '입력 셋업(ps)','입력 홀드(ps)','전이 위반','최저 셋업 출발점','최저 셋업 도착점'])
        writer.writerows(rows)


if __name__ == '__main__':
    dst = Path(sys.argv[1])
    dst.mkdir(exist_ok=True, parents=True)
    write(dst)
