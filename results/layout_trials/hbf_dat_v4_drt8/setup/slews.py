"""Join all over-limit TT input pins to the verified DEF routes and OpenRCX parasitics."""
from pathlib import Path
import collections, json, re, statistics, sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from verify import data, stats, sha


def run(src,spef,log,report,proof,dest):
    doc = json.loads(report.read_text())
    assert sha(log) == doc['sha256']['run.log'] and sha(spef)==doc['sha256']['measured.spef']
    assert sha(src)==json.loads(proof.read_text())['trial_def']
    assert doc['corner']=='TT'
    checks = {}
    for pin,limit,meas,delta in re.findall(r'^OVER slew (\S+) +([\d.]+) +([\d.]+) +([-\d.]+) \(VIOLATED\)$',log.read_text(),re.M):
        assert pin not in checks and float(delta)<0
        checks[pin] = dict(pin=pin,limit_ps=float(limit),slew_ps=float(meas),slack_ps=float(delta))
    assert len(checks)==doc['metrics']['slew_violations']
    def raw(s):
        return s.replace('\\','')
    routes={}
    with src.open('rb') as f:
        for row in f:
            if row.startswith(b'NETS '):
                break
        for row in f:
            if row.startswith(b'END NETS'):
                break
            if not row.startswith(b'    - '):
                continue
            while b'+ USE ' not in row and not row.rstrip().endswith(b';'):
                row=row.rstrip()+b' '+next(f).lstrip()
            header=raw(row.decode())
            pins=[name+'/'+pin for name,pin in re.findall(r'\( (\S+) (\S+) \)',header)]
            failed=[key for key in pins if key in checks]
            if not failed:
                continue
            net=header.split()[1]
            assert net not in routes and len(pins)>=2
            body=bytearray(row)
            while not body.rstrip().endswith(b';'):
                body.extend(next(f))
            assert b'+ USE SIGNAL' in row or b'+ USE CLOCK' in row, row[-120:]
            # Only use the signal geometry reader for ordinary routed metal.
            # A clock-qualified net may use the same syntax for its wire and via lines.
            items=data(body.decode().replace('+ USE CLOCK','+ USE SIGNAL',1))
            info=stats(items)
            r=dict(use=header.split("+ USE ")[1].split()[0],pins=len(pins),failed=failed,wire_nm=info['total_nm'],layers_nm=info['wire_nm'],vias=info['via_count'])
            ends=[(int(x),int(y)) for layer,x,y,op,a,*rest in items.elements() if op=='via' and a=='VIA12']
            if len(pins)==len(ends)==2:
                span=sum(abs(a-b) for a,b in zip(*ends))
                assert span and span<=info['total_nm']
                r.update(via12_nm=ends,span_nm=span,extra_nm=info['total_nm']-span,ratio=round(info['total_nm']/span,3))
            routes[net]=r
            for pin in failed:
                assert 'net' not in checks[pin]
                checks[pin]['net']=net
    assert all('net' in r for r in checks.values()),[k for k,v in checks.items() if 'net' not in v][:5]
    numbers, instances = {}, {}
    with spef.open() as f:
        head=''.join(next(f) for _ in range(15))
        assert '*C_UNIT 1 PF' in head and '*R_UNIT 1 OHM' in head
        current=None
        for line in f:
            if line.startswith('*D_NET '):
                _,num,cap=line.split()
                current=numbers.get(num)
                if current:
                    routes[current].update(wire_ff=round(float(cap)*1000,6),total_res_ohm=0.0)
                resistors=False
            elif line.startswith('*END'):
                current=None
            elif line[:1]=='*' and line[1:2].isdigit():
                num,name=line.split()
                name=raw(name)
                if name in routes: numbers[num]=name
                instances[num]=name
            elif current:
                r=routes[current]
                if line.startswith('*RES'):
                    resistors=True
                elif line.startswith('*I '):
                    row=line.split()
                    if row[2]=='O':
                        inst,term=row[1].split(':')
                        r['driver']=instances[inst]+'/'+term
                        r['master']=row[row.index('*D')+1]
                elif line.startswith('*P ') and line.split()[2]=='I':
                    r.update(driver=line.split()[1],master='PORT')
                elif resistors and line.strip():
                    r['total_res_ohm']+=float(line.split()[-1])
    for k,r in routes.items():
        r['total_res_ohm']=round(r['total_res_ohm'],3)
        assert r['total_res_ohm']>0 and r['wire_ff']>0 and 'driver' in r,k
    pairs=[r for r in routes.values() if 'ratio' in r]
    summary=dict(pins=len(checks),nets=len(routes),pair_nets=len(pairs),
                 median_ratio=round(statistics.median(r['ratio'] for r in pairs),3),
                 above_double=sum(r['wire_nm']>2*r['span_nm'] for r in pairs),
                 above_triple=sum(r['wire_nm']>3*r['span_nm'] for r in pairs),
                 top=next(iter(checks.values())))
    doc=dict(approved=False,corner='TT',summary=summary,
             scope='All over-limit TT pins. Two-terminal ratios use actual M1-to-M2 via centers and Manhattan span. Resistance is a sum of all SPEF branches. A short direct route may be obstructed. No inferred slack improvement.',
             sha256={p.name:sha(p) for p in (src,spef,log,report,proof)},
             pins=list(checks.values()),routes=routes)
    dest.write_text(json.dumps(doc,indent=2)+'\n')
    print('SLEW',summary)
    print('WORST',routes[summary['top']['net']])


if __name__=='__main__':
    run(*map(Path,sys.argv[1:]))
