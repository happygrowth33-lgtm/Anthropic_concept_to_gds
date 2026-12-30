"""Keep the original SPEF records for wires outside each placement experiment."""
from pathlib import Path
import json, hashlib, re, sys, csv

here=Path(__file__).resolve().parent
stage=here.parent/'measured'

def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def cut(spef,out):
    a=list(csv.reader((stage/'repeaters.tsv').open(),delimiter='\t'))
    b=list(csv.reader((stage/'expanded.tsv').open(),delimiter='\t'))
    c=list(csv.DictReader((here/'candidate.tsv').open(),delimiter='\t'))
    assert b[:len(a)]==a and len(a)==2763 and len(b)==2786 and len(c)==321
    groups={2763:{p[2] for p in a},3107:{p[2] for p in b}|{p['net'] for p in c}}
    assert len(groups[3107])==3098 and groups[2763] < groups[3107]
    sizes={str(count):len(group) for count,group in groups.items()}
    done={count:set() for count in groups}
    handles={count:(out/(str(count)+'.spef')).open('xb') for count in groups}
    names={}
    entries=0
    label=''
    copying=list(handles)
    with spef.open('rb') as data:
        # Preserve exact records, including the name map. The projection does not
        # synthesize a capacitance for any new or detached branch.
        for line in data:
            if line.startswith(b'*D_NET '):
                label=names[line.split()[1]]
                entries+=1
                copying=[]
                for count,group in groups.items():
                    if label in group:
                        assert label not in done[count]
                        done[count].add(label)
                    else:
                        copying.append(count)
            elif entries==0 and line.startswith(b'*') and line[1:2].isdigit():
                id_,name=line.split(maxsplit=1)
                names[id_]=name.strip().decode().replace('\\','')
            for count in copying: handles[count].write(line)
    for h in handles.values():h.close()
    assert entries==47480
    print('SPEF',entries,'omitted', {n:len(x) for n,x in done.items()},flush=True)
    for n in groups:
        if done[n]!=groups[n]:print('Unmatched',n,sorted(groups[n]-done[n])[:8])
    assert done==groups
    report=dict(source=sha(spef),records=entries,omitted=sizes,
                subset_sha256={key:sha(out/(key+'.spef')) for key in sizes},
                scope='Preserve the original records outside the changed nets. Omit each changed net. The changed and new branches have no routed parasitics in this screen.')
    (out/'subset.json').write_text(json.dumps(report,indent=2)+'\n')

if __name__=='__main__':
    cut(*map(Path,sys.argv[1:]))
