"""Exact-match changes to selected routed nets, keep all pin and cell definitions."""
from pathlib import Path
import re,sys,hashlib,json
if not __debug__:raise RuntimeError()
LINE=re.compile(r'\s*(?:NEW|\+ ROUTED) (M[1-7]) \( (\d+) (\d+)(?: (\d+))? \) (?:\( (\*|\d+) (\*|\d+)(?: (\d+))? \)|(VIA\d\d)|RECT \( (-?\d+) (-?\d+) (-?\d+) (-?\d+) \))\s*;?\s*')
def operations(data):
    lines=data.splitlines()
    raw=lines[0].split()[1]
    key=raw.replace('\\','')
    assert '+ USE SIGNAL' in lines[0] and lines[-1].strip().endswith(';')
    for line in lines[1:]:
        m=LINE.fullmatch(line);assert m,line
        l,x,y,w,a,b,z,via,*extra=m.groups()
        if via:op=['via',via,'','','']
        elif a:op=['wire',x if a=='*' else a,y if b=='*' else b,w or '',z or '']
        else:op=['patch']+extra
        yield '\t'.join([raw,key,'SIGNAL','replace',l,x,y,*op])+'\n'
def first(net,body):
    if net=='net30675':
        assert body.count('201084')==5
        rows=[]
        for l in body.splitlines(True):
            if '201084' in l:
                if 'M4 ' in l:
                    if 'VIA45' in l:l=l.replace('M4 ','M5 ').replace('VIA45','VIA56')
                    else:l=l.replace('M4 ','M6 ')
                l=l.replace('201084','201360')
            rows.append(l)
        return ''.join(rows)
    if net=='u_wr.u_ld.u_enc0.i_data[78]':
        assert body.count('192656')==5
        return body.replace('192656','192720')
    return body
def create(src,d,transform):
    ops=[];sha={}
    for f in sorted(src.iterdir()):
        text=f.read_text()
        b=transform(f.name,text)
        if b==text:continue
        assert text.splitlines()[0]==b.splitlines()[0]
        list(operations(text));ops.extend(operations(b))
        (d/(f.name+'.route')).write_text(b)
        sha[f.name]=[hashlib.sha256(t.encode()).hexdigest() for t in (text,b)]
    assert len(sha)>0
    (d/'changes.json').write_text(json.dumps(sha,indent=2)+'\n')
    (d/'ops.tsv').write_text(''.join(ops));print('EDIT_PLAN',list(sha),len(ops),flush=True)
if __name__=='__main__':create(*map(Path,sys.argv[1:]),first)
