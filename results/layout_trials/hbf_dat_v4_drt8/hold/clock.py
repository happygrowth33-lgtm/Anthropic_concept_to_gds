"""Identify where the reported change in the SRAM address hold margin enters the clock path."""
from collections import Counter
from pathlib import Path
import hashlib
import json
import re
import subprocess
import sys

NET = 'clknet_1_0_4_clk_regs'


def extract(file, digest):
    h=hashlib.sha256()
    source = file.with_suffix('.spef.zst')
    proc=None
    if file.exists():
        f=file.open('rb')
    else:
        proc=subprocess.Popen(['zstd','-qdc',str(source)],stdout=subprocess.PIPE)
        f=proc.stdout
    with f:
        data=bytearray()
        while b'*D_NET ' not in data:
            part=f.read(1<<20)
            assert part and len(data)<24<<20
            h.update(part)
            data.extend(part)
        assert b'*C_UNIT 1 PF' in data and b'*DESIGN "hbf_dat"' in data
        names={idx:text.replace(b'\\',b'').decode() for idx,text in re.findall(rb'^\*(\d+) (\S+)$',data,re.M)}
        n,=[i for i,s in names.items() if s==NET]
        match=b'*D_NET *'+n+b' '
        while match not in data:
            part=f.read(2<<20)
            assert part
            h.update(part)
            data=data[-40:]+part
        data=data[data.index(match):]
        while b'*END' not in data:
            part=f.read(65536)
            assert part
            h.update(part)
            data.extend(part)
        raw=data.split(b'*END')[0]
        for block in iter(lambda:f.read(1<<20),b''):
            h.update(block)
    if proc is not None:
        assert proc.wait()==0
    assert h.hexdigest()==digest
    lines=raw.split(b'*CAP\n')[1].split(b'*RES\n')[0].splitlines()
    local={n,*[bytes(line.split()[1].split(b':')[0].lstrip(b'*')) for line in raw.splitlines() if line.startswith(b'*I ')]}
    ground=0
    couplings=Counter()
    for line in lines:
        fields=line.split()
        if not fields:
            continue
        if len(fields)==3:
            ground+=float(fields[-1])*1000
        else:
            assert len(fields)==4,fields
            pair=[bytes(item.split(b':')[0].lstrip(b'*')) for item in fields[1:3]]
            other,=[item for item in pair if item not in local]
            couplings[names.get(other,other.decode())]+=float(fields[-1])*1000
    return dict(spef_total_ff=round(float(raw.splitlines()[0].split()[-1])*1000,7),
                ground_ff=round(ground,7),couplings_ff={k:round(v,7) for k,v in couplings.items()})


def check(path):
    text=path.read_text()
    p,=[p for p in text.split('Startpoint: ') if p.startswith('u_wr.u_fw.fr_waddr[0]') and 'Endpoint: u_wr.u_flist.m.col[0].u_ram' in p]
    def cell(tag):
        t,=[x.split() for x in p.split('data arrival')[0].splitlines() if tag in x]
        return float(t[0]),float(t[1])
    _,launch=cell('fr_waddr[0]$_DFFE_PN0P_/CLK ')
    buffer,_=cell('clkbuf_1_0_4_clk_regs/Y ')
    arrival=float(re.search(r'([\d.]+)\s+data arrival time',p)[1])
    return dict(launch_ps=launch, launch_stage_increment_ps=buffer, arrival_ps=arrival,
                launch_to_data_ps=round(arrival-launch,4),required_ps=float(re.search(r'([\d.]+)\s+data required time',p)[1]),
                slack_ps=float(re.search(r'([-\d.]+)\s+slack \(',p)[1]))


def main(before, after, measured, dest):
    stages={}
    for key,d in [('basis',before),('seventh',after)]:
        expected=json.loads((measured/(key+'-tt.json')).read_text())
        log=d/'timing.log'
        assert hashlib.sha256(log.read_bytes()).hexdigest()==expected['files']['timing.log']
        sta=check(log)
        assert sta['slack_ps']==expected['hold_ps']
        stages[key]=dict(path=sta,wire=extract(d/'measured.spef',expected['files']['measured.spef']))
    a,b=stages.values()
    delta={k:round(v-a['path'][k],4) for k,v in b['path'].items()}
    assert delta['required_ps']==0 and abs(delta['launch_to_data_ps'])<0.001
    assert abs(delta['launch_ps']-delta['slack_ps'])<0.001
    changes=Counter(b['wire']['couplings_ff'])
    changes.subtract(a['wire']['couplings_ff'])
    edits=json.loads((measured/'seventh.json').read_text())['nets']
    diffs={k:round(v,7) for k,v in sorted(changes.items(),key=lambda t:-abs(t[1])) if abs(v)>.00001}
    result=dict(clock_net=NET,stages=stages,delta_ps=delta,changed_couplings_ff=diffs,
                on_modified_nets={k:v for k,v in diffs.items() if k in edits},
                scope='Reported min path to free-list RAM waddr[0]. SPEF values are from the re-extractions. This comparison does not isolate the causal contribution of each coupling.')
    dest.write_text(json.dumps(result,indent=2)+'\n')
    print('CLOCK',delta,a['wire']['spef_total_ff'],b['wire']['spef_total_ff'],list(diffs.items())[:6])


if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))
