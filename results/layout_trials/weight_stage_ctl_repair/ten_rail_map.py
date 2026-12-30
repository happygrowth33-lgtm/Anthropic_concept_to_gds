"""Match the repaired buffers to the per-terminal voltage maps, one solved rail at a time."""
from pathlib import Path
import csv
import json
import hashlib
import sys
import re
import math

here = Path(__file__).resolve().parent
dest = here/'measured/ten'


def sha(file):
    with file.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def read_json(file):
    return json.loads(file.read_text())


def audit(parent, trial, work):
    line = read_json(dest/'lineage.json')
    assert parent.name == line['before'] and trial.name == line['trial']
    route = trial/'results/asap7/weight_stage_ctl/base'
    assert sha(route/'6_final.v') == line['netlist_sha256']
    netlist=(route/'6_final.v').read_text()
    changes = {branch:(name,net) for name,net,branch in re.findall(
        r'BUFx6f_ASAP7_75t_R\s+(eco_slew_\d+)\s*\(\.A\((\w+)\),\s*\.Y\((eco_branch_\d+)\)\);',netlist)}
    assert len(changes)==10
    buffers = {}
    with (here/'buffers.csv').open() as f:
        for b in csv.DictReader(f):
            name,src = changes[b['branch']]
            assert src == b['net']
            buffers[name] = dict(net=src,branch=b['branch'],x_nm=int(b['x_nm']),y_nm=int(b['y_nm']))
    assert len(buffers)==10
    old = read_json(parent.with_suffix('.check')/'drop.json')
    assert old['clock_ps']==1000 and old['corner']=='TT 0.70 V'
    data = {}
    for key in ('VSS','VDD'):
        manifest = work/(key+'.ok')
        if not manifest.is_file():
            continue
        for row in manifest.read_text().splitlines():
            digest,name = row.split('  ',1)
            assert sha(Path(name))==digest
        report = read_json(work/('drop_'+key+'.json'))
        for field in ('clock_ps','corner','top_metal','straps_above_every_tracks'):
            assert report[field] == old[field]
        assert not report['macros_without_power']
        text = (work/(key+'.log')).read_text()
        assert 'All shapes on net '+key+' are connected.' in text and 'finished 0 peak' in text
        v0 = .70 if key=='VDD' else 0.
        source = work/('drop_'+key+'.csv')
        results = {}
        values = []
        with source.open() as f:
            rows = csv.reader(f)
            assert next(rows)==['Instance','Terminal','Layer','X location','Y location','Voltage']
            for inst,term,layer,x,y,v in rows:
                drop = round(abs(v0 - float(v))*1000,6)
                assert math.isfinite(drop)
                values.append(drop)
                if inst in buffers:
                    assert term == key and layer == 'M1'
                    if inst not in results or results[inst]['drop_mv']<drop:
                        results[inst] = dict(x_um=float(x),y_um=float(y),drop_mv=drop)
        assert sorted(results)==sorted(buffers)
        for inst,result in results.items():
            assert abs(result['x_um']-buffers[inst]['x_nm']/1000)<2
            assert abs(result['y_um']-buffers[inst]['y_nm']/1000)<1
        values.sort()
        assert values[-1] <= report[key]['worst_mv']+.011
        data[key] = dict(terminal_samples=len(values),terminal_map_sha256=sha(source),
            p99_terminal_mv=values[math.ceil(len(values)*.99)-1],max_terminal_mv=values[-1],
            worst_grid_mv=report[key]['worst_mv'],parent_worst_grid_mv=old[key]['worst_mv'],
            max_repair_mv=max(x['drop_mv'] for x in results.values()),terminals=results)
        print(key,len(values),'worst grid',report[key]['worst_mv'],'max terminal',values[-1],'max repair',data[key]['max_repair_mv'])
    assert data
    summary = dict(scope='Worst grid values are from PDNSim. Quantiles are by terminal sample in the voltage file. Units are mV. The sum across rails requires both solves.',rails=data,
        buffers=buffers,netlist_sha256=line['netlist_sha256'],layout_sha256=line['gds_sha256'])
    if len(data)==2:
        assert read_json(work/'drop.json') == read_json(dest/'drop.json')
        summary['sum_worst_mv'] = round(sum(r['worst_grid_mv'] for r in data.values()),3)
        summary['parent_sum_worst_mv'] = round(sum(r['parent_worst_grid_mv'] for r in data.values()),3)
        summary['worst_repair_pair_mv'] = max(round(sum(r['terminals'][name]['drop_mv'] for r in data.values()),4) for name in buffers)
    (dest/'terminal_voltage.json').write_text(json.dumps(summary,indent=2)+'\n')


if __name__=='__main__':
    audit(*map(Path,sys.argv[1:]))
