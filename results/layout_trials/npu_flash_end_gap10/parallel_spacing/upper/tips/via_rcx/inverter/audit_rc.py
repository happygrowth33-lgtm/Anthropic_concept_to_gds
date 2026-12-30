"""Compare the two complete SPEFs, including names, terminals and RC records."""
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
if not __debug__:raise ValueError('Assertions required')


def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def compare(before,after,sites,output):
    with sites.open() as f:
        rows=list(csv.DictReader(f))
    wanted={r['instance'].encode() for r in rows}
    removed={r['filler'].encode() for r in rows if r['to_cell']=='removed'}
    assert len(wanted)==len(rows)==129 and len(removed)==41
    missing=set()
    ids={}
    changes=Counter()
    n=dates=rc_bytes=0
    payload=hashlib.sha256()
    state='header'
    counts=Counter()
    with before.open('rb') as parent, after.open('rb') as child:
        for i,old in enumerate(parent,1):
            if old.startswith(b'*D_NET '):
                state='net'
                n+=1
            if state=='map':
                parts=old.split()
                if len(parts)==2 and parts[0].startswith(b'*') and parts[0][1:].isdigit():
                    ident,value=parts
                    if value in removed:
                        assert value not in missing
                        missing.add(value)
                        continue
                    if value in wanted:
                        assert ident not in ids
                        ids[ident]=value
            if old.strip()==b'*NAME_MAP':
                assert state=='header'
                state='map'
            new=next(child)
            if old.startswith(b'*DATE '):
                assert state=='header' and new.startswith(b'*DATE ')
                dates+=1
                continue
            if old!=new:
                pat=rb'^\*I (\*\d+):(A I|Y O) \*D INVx1_ASAP7_75t_R\n$'
                m=re.match(pat,old)
                assert state=='net' and m and m[1] in ids,(i,old,new)
                assert old.replace(b'INVx1_',b'INVx2_')==new, (i,old,new)
                changes[ids[m[1]],m[2]]+=1
                continue
            if state=='net':
                if old.startswith(b'*'):counts[old.split()[0]]+=1
                payload.update(old)
                rc_bytes+=len(old)
        assert child.read()==b''
    assert dates==1 and missing==removed and set(ids.values())==wanted
    assert changes==Counter((k,port) for k in wanted for port in (b'A I',b'Y O'))
    assert n==counts[b'*D_NET']==29402
    result=dict(reference='29dfae2e076c7240',layout='0c4eb2b9f30244d0',nets=n,
                spef_sha256=[sha(before),sha(after)],sites_sha256=sha(sites),
                changed_terminal_types=sum(changes.values()),removed_filler_names=len(missing),
                identical_payload_sha256=payload.hexdigest(),identical_payload_bytes=rc_bytes,
                ignored_dates=dates,cap_sections=counts[b'*CAP'],res_sections=counts[b'*RES'],
                different_rc_records=0)
    output.write_text(json.dumps(result,indent=2)+'\n')
    print(n, result['changed_terminal_types'],len(missing),counts[b'*CAP'],counts[b'*RES'])


if __name__=='__main__':
    compare(*map(Path,sys.argv[1:]))
