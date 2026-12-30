"""Compare trial CTS with the project's own corner clocks and pin assumptions."""
from pathlib import Path
import csv
import json
import hashlib
import re
import sys
import shutil

here = Path(__file__).resolve().parent
root = here.parents[2]


def emit(path, old, grt=False):
    # Preserve the timing front end up to, but excluding, the electrical checks.
    def timing(part):
        return (part/'signoff.tcl').read_text().split('# Pins over the limit of slew')[0]
    flow = root/'flow'
    prefix = timing(flow)
    assert timing(old) == prefix
    for name in ('npu_joint.sdc','npu_cores.sdc','npu_hbm_end.sdc','constraint.sdc','busy.tcl'):
        assert (old/name).read_bytes() == (flow/name).read_bytes()
    assert prefix.count('read_db $base.odb') == 1
    prefix = prefix.replace('read_db $base.odb', 'read_db /tmp/input/4_cts.odb')
    start = prefix.index('if { $node eq "asap7" || [file exists $base.spef] }')
    end = prefix.index('say check_ps', start)
    # Deliberately estimate wires on the placed block. Signoff itself requires SPEF.
    prefix = prefix[:start] + 'source $plat/setRC.tcl\nestimate_parasitics -placement\n' + prefix[end:]
    prefix = prefix.replace('puts "SIGNOFF ', 'puts "TRIAL_CTS ')
    prefix += '''puts "TRIAL_LATENCY $latency"
foreach t {max min} {
  report_worst_slack -$t -digits 4
  report_tns -$t -digits 4
  report_checks -path_delay $t -sort_by_slack -group_path_count 1 -digits 4
}
puts "COMPLETE_DYNAMIC $corner"
'''
    if grt:
        prefix = prefix.replace('4_cts.odb', '5_1_grt.odb').replace('TRIAL_CTS', 'TRIAL_GRT')
        prefix = prefix.replace('estimate_parasitics -placement', 'estimate_parasitics -global_routing')
        note = '# Global routing estimate only. No detailed wires or SPEF.'
    else:
        note = '# Pre-route trial only. Placement-estimated parasitics.'
    path.write_text(note+'\n'+prefix)


def checked(p):
    checks = {}
    for line in p.read_text().splitlines():
        digest, name = line.split('  ',1)
        with open(name,'rb') as stream:
            assert hashlib.file_digest(stream,'sha256').hexdigest()==digest
        checks[name]=digest
    return checks


def collect(work, grt=False):
    proofs = checked(work/'input.sha256')
    dest = here/'measured/pair'/('grt_by_corner' if grt else 'clock_by_corner')
    dest.mkdir(exist_ok=True)
    if grt:
        review = json.loads((dest.parent/'review.json').read_text())
        assert review['grt']['odb_sha256'] in proofs.values()
        assert (work/'dynamic.tcl').read_text().count('estimate_parasitics -global_routing')==1
        stage = '5_1_grt'
    else:
        fixed = json.loads((dest.parent/'latency/sensitivity.json').read_text())
        for label,sha in fixed['inputs'].items():
            if label.endswith('.tcl'):
                continue
            assert sha in proofs.values()
        assert (work/'dynamic.tcl').read_text().count('estimate_parasitics -placement')==1
        stage = '4_cts'
    ports = {}
    for key,path in zip(('stagger','pair'),[Path(p) for p in proofs if p.endswith('/'+stage+'.sdc')],strict=True):
        # The joint wildcards also match the opposite directions of hw_data and hd_data.
        # Verify their retained project budgets on every bit in both saved constraints.
        lines = re.findall(r'^set_(input|output)_delay (\S+) .*get_ports \{([^}]+)\}',path.read_text(),re.M)
        ports[key] = {}
        for name,kind,delays in [('hw_d','input',[-40.,500.]),('hd_d','output',[500.]),
                                 ('hw_data','output',[200.]),('hd_data','input',[200.])]:
            actual = {(pin,direction,float(delay)) for direction,delay,pin in lines if pin.split('[')[0]==name}
            expected = {(f'{name}[{bit}]',kind,delay) for bit in range(2048) for delay in delays}
            assert actual == expected
            ports[key][name] = dict(direction=kind,bits=2048,delay_ps=delays)
    rows = []
    for c in ('TT','SS','FF'):
        for layout in ('stagger','pair'):
            fn = work/layout/(c+'.log')
            assert len(checked(fn.with_suffix('.ok'))) == 2
            text = fn.read_text()
            assert 'COMPLETE_DYNAMIC '+c in text and '[ERROR' not in text and 'finished 0 peak' in text
            tag = 'TRIAL_GRT' if grt else 'TRIAL_CTS'
            info = dict(re.findall('^'+tag+r' asap7 npu_hbm_end '+c+r' (\w+) (-?[\d.]+)$',text,re.M))
            info = {k:float(v) for k,v in info.items()}
            assert info['check_ps']==1000
            clk = float(re.search(r'^TRIAL_LATENCY ([\d.]+)',text,re.M)[1])
            assert abs((info['tree_min_ps']+info['tree_max_ps'])/2-clk) < .051
            messages = set(re.findall(r'^\[WARNING ([A-Z]+-\d+)\]',text,re.M))
            assert messages <= {'STA-0440','STA-1212'}, messages
            data = dict(corner=c,layout=layout,io_ps=clk)
            for mode,kind in [('max','setup'),('min','hold')]:
                wns = float(re.search(r'^worst slack '+mode+r' (-?[\d.]+)',text,re.M)[1])
                tns = float(re.search(r'^tns '+mode+r' (-?[\d.]+)',text,re.M)[1])
                assert abs(wns-info[kind+'_wns_ps']) < .051
                assert (wns<0)==(tns<0)
                data[kind+'_ps']=wns
                data[kind+'_tns_ps']=tns
            data.update(info)
            rows.append(data)
            shutil.copyfile(fn,dest/(layout+'-'+c+'.log'))
            print(c,layout,clk,data['setup_ps'],data['hold_ps'])
    inputs = {str(i)+'/'+Path(key).name:val for i,(key,val) in enumerate(proofs.items())}
    summary = dict(scope='Pre-route trial only. Estimated RC after CTS. Project I/O clock midpoint, transitions and joint constraints recomputed per corner. No routed SPEF.',
                   inputs=inputs,measurements=rows,saved_cts_sdc=ports,
                   warnings='Original wildcard hw_d* also matches output hw_data. OpenSTA warns and skips input delay on output ports. The saved SDC keeps the intended 200 ps budget on the opposite buses. STA-1212 messages come from project cell libraries.')
    if grt:
        summary['scope']='Global-route estimated RC on both 5_1_grt databases. Project clock midpoint and joint constraints recomputed per corner. No extracted SPEF.'
        summary['saved_grt_sdc']=summary.pop('saved_cts_sdc')
    (dest/'timing.json').write_text(json.dumps(summary,indent=2)+'\n')
    with (dest/'timing.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for row in rows for k in row)),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    shutil.copyfile(work/'dynamic.tcl',dest/'dynamic.tcl')


if __name__=='__main__':
    grt = sys.argv[-1]=='--global'
    if sys.argv[1]=='emit':
        emit(Path(sys.argv[2]),Path(sys.argv[3]),grt)
    elif sys.argv[1]=='collect':
        collect(Path(sys.argv[2]),grt)
    else:
        raise ValueError('use emit or collect')
