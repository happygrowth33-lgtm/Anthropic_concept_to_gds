"""Audit completed OpenROAD iterations and reconcile spatial DRC reports with DRT-0199.

Usage: python3 east_detail.py STAGGER_RUN PAIR_RUN [CSV_OUTPUT]
Neither input is modified. Only identical iteration numbers enter the paired table.
"""
from collections import Counter
import csv
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root.parent))
from route_rounds import collect, final, table

out = root / 'measured/pair/detail'
rules = {'Lef58CutSpacingTable': 'CutSpcTbl', 'Lef58SpacingEndOfLine': 'EOL',
         'Lef58EolKeepOut': 'eolKeepOut', 'Cut Short': 'Short'}
coord = re.compile(r'bbox = \(([-\d.]+), ([-\d.]+)\) - \(([-\d.]+), ([-\d.]+)\) on Layer (\S+)')
origin_nm = 243648
east_nm = origin_nm - 4000


def atomic(path, raw):
    tmp = path.with_suffix(path.suffix+'.tmp')
    tmp.write_bytes(raw)
    tmp.replace(path)


def marker_report(raw, record):
    # Match each type/layer count. Avoid inferring change from truncated progress meters.
    matrix, layers, east_rules, bits = Counter(), Counter(), Counter(), Counter()
    c = Counter()
    sites = Counter()
    for part in raw.decode().split('violation type: ')[1:]:
        t = part.splitlines()[0]
        t = rules.get(t,t)
        x1,y1,x2,y2,ly = coord.search(part).groups()
        x,y = (float(x1)+float(x2))*500, (float(y1)+float(y2))*500
        matrix[t,ly] += 1
        c['total'] += 1
        sites[int(x//1000),int(y//2000)*2] += 1
        if ly=='M4' and 140000 <= x < 180000:
            c['central_M4'] += 1
        if x < east_nm:
            c['other'] += 1
            continue
        c['east'] += 1
        layers[ly] += 1
        east_rules[t] += 1
        if 32000 <= y < 40000:
            c['east_y32_40'] += 1
        tagged = set(map(int,re.findall(r'net:pw_data\[(\d+)\]',part)))
        if tagged:
            assert 0 <= min(tagged) and max(tagged) < 512
            bits.update(tagged)
            c['pw_data'] += 1
            c['upper128'] += max(tagged)>=384
            c['lower384'] += min(tagged)<384
            c['both'] += min(tagged)<384<=max(tagged)
    assert c['pw_data']==c['upper128']+c['lower384']-c['both']
    c['total'] += 0
    assert c['east']+c['other']==c['total']==record['completed']
    expect = Counter({(k,ly):v for k,row in record['matrix'].items() for ly,v in row.items() if v})
    assert matrix == expect, (matrix-expect,expect-matrix)
    return dict(pass_number=record['pass_number'], source_sha256=hashlib.sha256(raw).hexdigest(),
                counts=dict(c), east_rules=east_rules, east_layers=layers, east_bits=len(bits),
                top_east_bits=bits.most_common(12), peak_1_by_2_um=[[*k,v] for k,v in sites.most_common(8)])


def read_run(folder, name):
    raw = (folder / ('flow.log' if name=='stagger' else 'detail.log')).read_text(errors='replace')
    cmd = re.findall(r'^detailed_route .*$',raw,re.M)
    assert len(cmd)==1 and '-drc_report_iter_step 5' in cmd[0]
    if not final.search(raw):
        return cmd[0], [], []
    data, excerpt = collect(raw)
    assert data==collect(excerpt)[0]
    if name=='pair':
        atomic(out/'drt_rounds.log', excerpt.encode())
        atomic(out/'drt_rounds.json', (json.dumps(dict(run='east_pair',block='npu_hbm_end',iterations=data),indent=2)+'\n').encode())
    report_dir=folder/'reports/asap7/npu_hbm_end/base'
    results=[]
    for step in data:
        if not step['index'] or step['index']%5:
            continue
        source=report_dir/('5_route_drc.rpt-%d.rpt'%step['index'])
        if not source.is_file():
            continue
        markers=source.read_bytes()
        detail=marker_report(markers,step)
        results.append(detail)
        dest = out if name=='pair' else root/'measured'
        filename=dest/(source.name+'.gz')
        if filename.is_file():
            assert gzip.decompress(filename.read_bytes())==markers
        else:
            atomic(filename,gzip.compress(markers,mtime=0))
    return cmd[0], data, results


def run(a,b,path=None):
    out.mkdir(exist_ok=True)
    config=json.loads((out.parent/'review.json').read_text())['grt']['geometry']
    assert config['external_terminals']==10058 and config['same_shapes'] and config['power_grid_connected']
    assert config['macros_unchanged']==22 and len(config['macros_changed'])==2
    cmd,base,s0=read_run(a,'stagger')
    new_cmd,pair,s1=read_run(b,'pair')
    assert cmd==new_cmd
    assert len(s0)>=3 and s0[1]['counts']['pw_data']==1235
    paired=[]
    candidate={r['index']:r for r in pair}
    for l in base:
        if l['index'] not in candidate:
            continue
        r=candidate[l['index']]
        assert l['pass_number']==r['pass_number']
        delta={k:r[k]-l[k] for k in ('completed','wire_um','vias')}
        paired.append(dict(pass_number=l['pass_number'], stagger=l['completed'], pair=r['completed'],
                           delta=delta, short_delta=r['rule'].get('Short',0)-l['rule'].get('Short',0)))
    data=dict(scope='Equal-index detailed route only. Marker files have an independent rule and layer count check. '
              'East = marker midpoint x >= 239.648 um. Net mentions can overlap. No project approval implied.',
              command=cmd,completed_passes={'stagger':len(base),'pair':len(pair)},paired=paired,
              skipped_indices={k:sorted(set(range(v[-1]['index']+1))-{r['index'] for r in v}) if v else []
                               for k,v in [('stagger',base),('pair',pair)]},
              stagger=s0,pair=s1)
    atomic(out/'comparison.json',(json.dumps(data,indent=2)+'\n').encode())
    with (out/'spatial.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        counts=['total','other','east','pw_data','upper128','lower384','both','east_y32_40','central_M4']
        w.writerow(['variant','pass_number',*counts,'east_short','east_eol_keepout','east_M5','east_M6'])
        for variant,rows in [('stagger',s0),('pair',s1)]:
            for row in rows:
                w.writerow([variant,row['pass_number'],*[row['counts'].get(k,0) for k in counts],
                            *[row['east_rules'].get(k,0) for k in ('Short','eolKeepOut')],
                            *[row['east_layers'].get(k,0) for k in ('M5','M6')]])
    if path:
        table({'npu_hbm_end (stagger)':base,'npu_hbm_end (pair)':pair},path)
    print('DRT',data['completed_passes'], 'equal-index',paired[-1:], 'last map',s0[-1]['counts'])


if __name__=='__main__':
    run(*map(Path,sys.argv[1:]))
