"""Preserve explicit DEF endpoint extensions and compare every unaltered path record."""
from collections import Counter
from pathlib import Path
import hashlib,json,sys,re,gzip,shutil
sites={'net3232':(435501,1101645),'net3976':(441765,1105695)}
def decode(l):
    raw=l.decode().strip().removesuffix(';').strip()
    if not raw:return ()
    line=re.sub(r'^(\+ ROUTED|NEW) ','',raw)
    m,x,y,start,op=re.fullmatch(r'(M[1-7]) \( (\d+) (\d+)(?: (\d+))? \) (.+)',line).groups()
    if op.startswith('RECT'):
        assert start is None
        return (m,x,y,'patch',*op.split()[2:-1])
    if op.startswith('VIA'):
        assert start is None
        return (m,x,y,'via',op)
    u,v,end=re.fullmatch(r'\( (\d+|\*) (\d+|\*)(?: (\d+))? \)',op).groups()
    return (m,x,y,'wire',x if u=='*' else u,y if v=='*' else v,start or '',end or '')
def parse(f):
    nets={}
    other=hashlib.sha256()
    with f.open('rb') as data:
        for line in data:
            other.update(line)
            if line.startswith(b'NETS '):break
        for line in data:
            other.update(line)
            if not line.startswith(b'    - '):continue
            k=line.split()[1].decode()
            if k not in sites:continue
            assert k not in nets
            nets[k]=[]
            for r in data:
                value=decode(r)
                if value:nets[k].append(value)
                if b';' in r:break
    assert nets.keys()==sites.keys()
    return nets,other.hexdigest()
def run(before,tmp,folder):
    original,keep=parse(before)
    table=tmp/'landings.tsv'
    text=''.join('\t'.join([key,*v])+'\n' for key,lines in original.items() for v in lines)
    if not (tmp/'landings.def').exists():
        table.write_text(text)
        print('LANDING_INPUTS',[(k,len(v)) for k,v in original.items()])
        return
    assert table.read_text()==text
    after,same=parse(tmp/'landings.def')
    assert keep==same
    for net,(x,y) in sites.items():
        assert Counter(after[net])==Counter(original[net]+[('M1',str(x),str(y),'patch','-9','-18','9','0')])
    log=(folder/'probe.log').read_bytes()
    size=(tmp/'landings.drc').stat().st_size
    assert b'finished 0 peak' in log and f'CHECKED_LANDINGS {size}'.encode() in log
    doc=dict(physical=True,exported_gds=False,scope='Two M1 rectangles, DRT check over the modified lane 2 region. Parasitics and timing are not re-extracted by this check.',unchanged_sha256=keep,patch_nm=[-9,-18,9,0],centres_nm=sites,local_drc_bytes=size,source_records={k:len(v) for k,v in original.items()})
    dest=Path(__file__).resolve().parents[1]/'measured/trunk'
    shutil.copyfile(table,dest/table.name)
    (dest/'landings.log.gz').write_bytes(gzip.compress(log,mtime=0))
    if size:shutil.copyfile(tmp/'landings.drc',dest/'landings.drc')
    (dest/'landings.json').write_text(json.dumps(doc,indent=2)+'\n')
    print('LANDINGS_VERIFIED',size,same)
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
