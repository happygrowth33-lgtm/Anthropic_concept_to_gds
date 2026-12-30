"""Select whole polarity-preserving pairs only, and skip the ineligible CSR site."""
from pathlib import Path
import json,sys
def select(info, out):
    d=json.loads(info.read_text())
    assert len(d['changes'])==29
    denied=[x['name'] for x in d['changes'] if not x['centre_hit']]
    assert denied==['cp_d_csr_26']
    entries={x['name']:x for x in d['changes'] if x['centre_hit']}
    flips={k for k,v in entries.items() if v['function_before']!=v['function_after']}
    assert len(entries)==28 and len(flips)==8
    assert flips=={k for group in d['chains'].values() for k in group}
    for seq in d['chains'].values():
        assert len(seq)==len(set(seq))==4
        for a,b in zip(seq,seq[1:]):
            n=entries[a]['pins']['Y']['net']
            assert n==entries[b]['pins']['A']['net']
            assert sorted(d['intermediate_nets'][n])==sorted([[a,'Y'],[b,'A']])
    plan=''.join(' '.join(str(q[k]) for k in ('name','old','new','x','y'))+'\n' for q in entries.values())
    if out.exists():assert out.read_text()==plan
    else:out.write_text(plan)
if __name__=='__main__':
    select(*map(Path,sys.argv[1:]))
