"""Compare source signoff and TT checks of the two repeater proposals."""
from pathlib import Path
import json, csv, hashlib, gzip, re, sys

here=Path(__file__).resolve().parent
meas=here.parent/'measured'

def verify(file):
    info={}
    for line in file.read_text().splitlines():
        digest,name=line.split('  ',1)
        with Path(name).open('rb') as f:
            assert hashlib.file_digest(f,'sha256').hexdigest()==digest
        info[Path(name).name]=digest
    return info

def summarize(folder,tt):
    meta=json.loads((folder/'subset.json').read_text())
    truth={v[2]:float(v[4]) for v in map(str.split,tt.read_text().splitlines()) if v[:2]==['OVER','slew']}
    assert len(truth)==3133 and max(truth.values())==829.6
    original=list(csv.reader((meas/'repeaters.tsv').open(),delimiter='\t'))
    chosen={v[1] for v in original}
    assert chosen<=truth.keys() and len(chosen)==2763
    trials={}
    for n in [0,2763,3107]:
        if not (folder/f'{n}.ok').is_file():continue
        assert len(verify(folder/f'{n}.ok'))==2
        proofs=verify(folder/f'{n}.sha256')
        assert proofs['6_final.spef']==meta['source'] and proofs['signoff_TT.txt']==hashlib.sha256(tt.read_bytes()).hexdigest()
        if n:
            assert proofs[str(n)+'.spef']==meta['subset_sha256'][str(n)]
        log=(folder/f'{n}.log').read_text()
        assert f'COMPLETE_SCREEN_TT {n}' in log and '[ERROR' not in log and 'finished 0 peak' in log
        missing=int(re.search(r'Found (\d+) unannotated drivers\.',log)[1])
        partial=int(re.search(r'Found (\d+) partially unannotated drivers\.',log)[1])
        assert missing==207+{0:0,2763:5526,3107:6205}[n] and partial==0
        vals={k:float(v) for k,v in re.findall(r'^(\S+)\s+320\.0\s+([\d.]+)\s+-[\d.]+\s+\(VIOLATED\)',log,re.M)}
        assert len(vals)==log.count('(VIOLATED)')
        if not n:assert vals==truth
        print(n,'violations',len(vals),'original',len(vals.keys()&truth.keys()),'remaining outside 2763',len(vals.keys()-chosen),'worst',max(vals.values(),default=None),flush=True)
        trials[n]=dict(buffers=n,sha256=proofs,missing=missing,partial=partial,over_limit=len(vals),
                       original_still_over=len(vals.keys()&truth.keys()),above_352ps=sum(v>352 for v in vals.values()),
                       worst_ps=max(vals.values(),default=None),violations=vals)
        (here/f'preserved-{n}.log.gz').write_bytes(gzip.compress(log.encode(),mtime=0))
    if len(trials)==3:
        summary=dict(scope='TT diagnostic. Each changed or newly split net intentionally has no interconnect RC. Other nets keep parent SPEF sections. Only trial 0 is fully routed. These are not compliance results or estimates of final counts.',
                     original_spef=meta,trials=trials,limit_ps=320,uncovered_first=len(truth.keys()-chosen))
        (here/'preserved.json').write_text(json.dumps(summary,indent=2)+'\n')
        with (here/'preserved.csv').open('w',newline='') as out:
            w=csv.writer(out,lineterminator='\n')
            w.writerow(['pin','source_ps','covered_first','first_if_over_ps','all_if_over_ps'])
            for pin in sorted(set().union(*(q['violations'] for q in trials.values()))):
                w.writerow([pin,truth.get(pin),int(pin in chosen),trials[2763]['violations'].get(pin),trials[3107]['violations'].get(pin)])

if __name__=='__main__':
    summarize(*map(Path,sys.argv[1:]))
