"""Parse completed TritonRoute passes. The final DRT-0199 count supersedes the progress meter."""
from collections import Counter
from pathlib import Path
import csv
import json
import re
import sys

folder = {'npu_hbm_end':'npu_hbm_end_access','hbf_dat':'hbf_dat_route'}
start = re.compile(r'^\[INFO DRT-0195\] Start (\d+)(?:st|nd|rd|th) [^\n]+? iteration\.',re.M)
final = re.compile(r'^\[INFO DRT-0199\]\s*Number of violations = (\d+)\.\n',re.M)
duration = re.compile(r'cpu time = (\d+:\d+:\d+), elapsed time = (\d+:\d+:\d+), memory = ([.0-9]+) \(MB\)')


def seconds(t):
    h,m,s = map(int,t.split(':'))
    return h*3600 + 60*m + s


skipped = re.compile(r'^\[INFO DRT-0200\] Skipping iteration (\d+)\n',re.M)


def collect(raw):
    rounds, excerpts = [], []
    starts = list(start.finditer(raw))
    cursor = expected = 0
    for i,opening in enumerate(starts):
        index = int(opening[1])
        gaps = list(skipped.finditer(raw,cursor,opening.start()))
        assert index >= expected and [int(m[1]) for m in gaps] == list(range(expected,index))
        expected = index+1
        segment = raw[opening.start():starts[i+1].start() if i+1<len(starts) else None]
        # An unparsed change of phase must never fold a second result into this pass.
        assert len(final.findall(segment))<=1, f"unrecognized pass after index {i}"
        end = final.search(segment)
        vias = re.search(r'^Total number of vias = (\d+)\.\n',segment,re.M)
        if not end or not vias:
            assert i==len(starts)-1
            break
        count = int(end[1])
        meter = re.findall(r'Completing 100% with (\d+) violations',segment[:end.start()])
        block = segment[end.end():].split('[INFO DRT-0267]',1)[0].strip().splitlines()
        if block:
            assert block[0].startswith('Viol/Layer')
        else:
            assert count == 0
        header = block[0].split()[1:] if block else []
        assert len(set(header))==len(header)
        matrix, layer, rules = {}, Counter(), Counter()
        for row in block[1:]:
            k, *data = row.rsplit(None,len(header))
            assert k not in matrix and len(data)==len(header)
            matrix[k] = dict(zip(header,map(int,data)))
            layer.update(matrix[k])
            rules[k]=sum(matrix[k].values())
        assert sum(layer.values())==sum(rules.values())==count
        cost = duration.search(segment,end.end())
        wire = int(re.search(r'^Total wire length = (\d+) um\.',segment,re.M)[1])
        wire_layers = dict((k,int(v)) for k,v in re.findall(r'^Total wire length on LAYER (\w+) = (\d+) um\.',segment,re.M))
        assert 0<=wire-sum(wire_layers.values())<=len(wire_layers)
        rounds.append(dict(pass_number=index+1,index=index,completed=count,
            at_100_percent=int(meter[-1]) if meter else None,
            cpu_seconds=seconds(cost[1]),wall_seconds=seconds(cost[2]),memory_mb=float(cost[3]),
            wire_um=wire,vias=int(vias[1]),layer=layer,rule=rules,matrix=matrix,wire_um_by_layer=wire_layers))
        # Record explicit skips for reproducibility. They carry no measurements.
        excerpts.extend(m[0] for m in gaps)
        excerpts.append(segment[:vias.end()])
        cursor = opening.start()+vias.end()
    assert rounds
    return rounds,''.join(excerpts)


def snapshot(block,run):
    raw = (run/'flow.log').read_text(errors='replace')
    data,log = collect(raw)
    assert collect(log)[0]==data
    dest=Path(__file__).resolve().parent/folder[block]/'measured'
    summary=dict(run=run.name,block=block,iterations=data)
    (dest/'drt_rounds.log').write_text(log)
    (dest/'drt_rounds.json').write_text(json.dumps(summary,indent=2)+'\n')
    x=data[-1]
    print(block,x['pass_number'],x['completed'],dict(x['layer']),dict(x['rule']))
    return data


def table(results, path):
    layers=sorted({k for records in results.values() for item in records for k in item['layer']},key=lambda k:(int(k[1:]),k[0]))
    rules=sorted({k for records in results.values() for item in records for k in item['rule']})
    with path.open('w',encoding='utf-8-sig',newline='') as out:
        writer=csv.writer(out)
        writer.writerow(['블록','반복 번호','OpenROAD 인덱스','반복 종료 위반 수','100% 표시 시 임시 위반 수','CPU 시간(초)','경과 시간(초)','종료 메모리(MB)','배선 길이(µm)','비아 수',*layers,*rules])
        for name,records in results.items():
            for r in records:
                writer.writerow([name]+[r[k] for k in ['pass_number','index','completed','at_100_percent','cpu_seconds','wall_seconds','memory_mb','wire_um','vias']]+[r['layer'].get(k,0) for k in layers]+[r['rule'].get(k,0) for k in rules])


if __name__=='__main__':
    data = {block:snapshot(block,Path(path)) for block,path in zip(folder,sys.argv[1:3],strict=True)}
    table(data,Path(sys.argv[3]))
