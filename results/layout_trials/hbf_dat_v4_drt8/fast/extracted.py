"""Direct SPEF totals. Summed branch resistance is not an STA calculation."""
from pathlib import Path
import hashlib, json, sys, mmap
from decimal import Decimal


def extract(file,net):
    with file.open('rb') as f, mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as m:
        assert b'*C_UNIT 1 PF' in m[:512] and b'*R_UNIT 1 OHM' in m[:512]
        k=m.find(b' '+net.encode()+b'\n')
        assert k>=0
        ident=m[m.rfind(b'\n',0,k)+1:k]
        assert ident.startswith(b'*') and ident[1:].isdigit()
        start=m.find(b'*D_NET '+ident+b' ')
        assert start>=0
        stop=m.find(b'\n*END',start)
        assert stop>start
        record=m[start:stop].decode()
        terminals=record.split('*CONN\n')[1].split('*CAP\n')[0].splitlines()
        assert len(terminals)==2
        cap=Decimal(record.splitlines()[0].split()[-1])*1000
        resistors=[Decimal(s.split()[-1]) for s in record.split('*RES\n')[1].splitlines() if s.strip()]
        assert resistors and min(resistors)>=0
        return dict(file_sha256=hashlib.sha256(m).hexdigest(),net_id=ident.decode(),terminals=terminals,
                    total_ff=float(cap),sum_res_ohm=float(sum(resistors)),resistor_count=len(resistors))


if __name__=='__main__':
    old,new,out=map(Path,sys.argv[1:])
    name='net30864'
    orig=extract(old,name)
    trial=extract(new,name)
    assert orig['terminals']==trial['terminals'] and orig['total_ff']==78.7433
    totals=dict(approved=False,net=name,reference=orig,trial=trial,
                scope='OpenRCX pre-fill D_NET total (without cell pin capacitance) and sum of RES entries. Compare with independently computed STA.')
    out.write_text(json.dumps(totals,indent=2)+'\n')
    print([(d['total_ff'],d['sum_res_ohm']) for d in (orig,trial)])
