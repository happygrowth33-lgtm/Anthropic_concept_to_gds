"""Audit the paired OpenROAD trials at the two observed I/O latencies."""
from pathlib import Path
import csv, json, re, shutil, sys
from east_pair import sha, here


def confirm(manifest):
    lines=manifest.read_text().splitlines()
    for line in lines:
        digest,key=line.split('  ',1)
        assert sha(Path(key))==digest
    return lines


def collect(src):
    root=here/'measured/pair'
    txt=confirm(src/'input.sha256')
    assert len(txt)==17
    files=[Path(line.split('  ',1)[1]) for line in txt]
    a,b=[p.read_text() for p in files if p.suffix=='.sdc']
    assert a.replace('set_clock_latency 226.8000','set_clock_latency 237.7000')==b and a!=b
    assert 'set_propagated_clock [get_clocks {clk}]' in a
    rows=[]
    out=root/'latency'
    out.mkdir(exist_ok=True)
    manifest={('stagger/' if i<2 else 'pair/' if i<4 else '')+p.name:line[:64] for i,(p,line) in enumerate(zip(files,txt))}
    for corner in ['TT','FF','SS']:
        if not all((src/key/(corner+'.ok')).is_file() for key in ('pair','stagger')):
            continue
        for key in ('stagger','pair'):
            folder=src/key
            log=folder/(corner+'.log')
            assert len(confirm(folder/(corner+'.ok')))==2
            raw=log.read_text()
            assert f'COMPLETE_PAIR {corner}' in raw and 'finished 0 peak' in raw and '[ERROR' not in raw
            reports=re.findall(r'^PAIR_REPORT (\w+) ([\d.]+)\n(.+?)^END_REPORT \1 \2$',raw,re.S|re.M)
            assert len(reports)==2
            assert sorted(float(r[1]) for r in reports)==[226.8,237.7]
            for name,delay,body in reports:
                assert name==corner
                values={k:float(v) for k,v in re.findall(r'^((?:worst slack|tns) (?:max|min)) (-?[\d.]+)$',body,re.M)}
                groups={'max':[],'min':[]}
                for part in body.split('Startpoint: ')[1:]:
                    t=re.search(r'^Path Type: (max|min)',part,re.M)[1]
                    endpoint=re.search(r'^Endpoint: (\S+)',part,re.M)[1]
                    value=float(re.search(r'(-?\d+\.\d+)\s+slack \((?:MET|VIOLATED)',part)[1])
                    groups[t].append((value,part.split()[0],endpoint))
                assert len(values)==4 and all(groups.values())
                late,early=min(groups['max']),min(groups['min'])
                assert abs(late[0]-values['worst slack max'])<0.001
                assert abs(early[0]-values['worst slack min'])<0.001
                setup,hold=values['worst slack max'],values['worst slack min']
                assert (setup<0)==(values['tns max']<0)
                assert (hold<0)==(values['tns min']<0)
                rows.append(dict(corner=corner,layout=key,io_ps=float(delay),setup_ps=setup,hold_ps=hold,
                    setup_tns_ps=values['tns max'],hold_tns_ps=values['tns min'],
                    setup_from=late[1],setup_to=late[2],hold_from=early[1],hold_to=early[2]))
            shutil.copyfile(log,out/(key+'-'+corner+'.log'))
    assert len(rows)>=4
    lookup={(x['corner'],x['layout'],x['io_ps']):x for x in rows}
    delta=[]
    for c in ['TT','FF','SS']:
        for latency in [226.8,237.7]:
            if (c,'pair',latency) not in lookup:continue
            p,q=(lookup[c,b,latency] for b in ['stagger','pair'])
            delta.append(dict(corner=c,io_ps=latency,setup_change_ps=round(q['setup_ps']-p['setup_ps'],4),hold_change_ps=round(q['hold_ps']-p['hold_ps'],4)))
    report=dict(scope='1 ns propagated clock, placement estimates with the same I/O latency in each pair. No routed parasitics. FF and SS use fixed virtual I/O latency for sensitivity only.',inputs=manifest,measurements=rows,paired_delta=delta)
    (out/'sensitivity.json').write_text(json.dumps(report,indent=2)+'\n')
    with (out/'sensitivity.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0],lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    for key in rows:
        print(key['corner'],key['layout'],key['io_ps'],key['setup_ps'],key['hold_ps'])


if __name__=='__main__':
    collect(Path(sys.argv[1]))
