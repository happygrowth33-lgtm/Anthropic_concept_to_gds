"""Materialize the exact joint upper trial in both full layout formats."""
from tips import *
from pick import write
from def_patch import points
from fixed_clock import uses
sys.path.insert(0,str(HERE.parents[1]/'extracted'))
from paths import primitive,digest

def render(item,rect,point):
    a,b=point
    x,y,r,t=rect
    return '      NEW M%d ( %d %d ) RECT ( %d %d %d %d ) '%(item['layer']//10,a,b,x-a,y-b,r-a,t-b)
def edit(name,lines,ops):
    body=''.join(lines)
    assert body.endswith(' ;\n')
    body=body[:-3]
    tips=points(lines)
    for item in ops:
        if 'trim' in item:
            a,b=item['anchor']
            assert (item['layer'],a,b) in tips
            old=render(item,item['box'],(a,b))
            assert body.count(old)==1,(name,old,body[-300:])
            if item['reduced']:
                body=body.replace(old,render(item,item['reduced'],(a,b)))
            else:
                body=body.replace('\n'+old,'')
        else:
            k=item['layer'];t=item['track']
            matches=[]
            for layer,x,y in tips:
                if layer!=k:continue
                a,b=(x,y) if k==40 else (y,x)
                if b!=t or not (item['old'][0]<=a<=item['old'][1]):continue
                matches.append((abs(a-item['old_end']),x,y))
            assert matches,(name,item)
            dist,x,y=min(matches)
            assert dist<=130
            item['anchor']=[x,y]
            body+='\n'+render(item,item['box'],item['anchor'])
    return body+' ;\n'
def main(base,ops,folder):
    folder.mkdir(exist_ok=True)
    output=folder/'6_final.def'
    original=base/'6_final.def'
    use=uses(original)
    raw=json.loads(ops.read_text())
    per=defaultdict(list)
    for op in raw:
        assert use[op['net']] in {'SIGNAL','CLOCK'}
        per[op['net']].append(op)
    group=Counter(use[n] for n in per)
    state=False
    seen=set()
    key=None
    records=[]
    with original.open() as f,output.with_suffix('.part').open('w') as out:
        for line in f:
            if line.startswith('NETS '):
                assert line=='NETS 29430 ;\n'
                state=True
            if line.startswith('END NETS'):state=False
            if state and line.startswith('    - '):
                label=line.split()[1]
                cand=label.replace('\\','')
                if cand in per:
                    assert key is None and cand not in seen
                    key=cand
                    body=[]
            if key is not None:
                body.append(line)
                if line.rstrip().endswith(';'):
                    text=edit(key,body,per[key])
                    out.write(text)
                    route=text[text.index('      + ROUTED '):-3].splitlines()
                    for elem in route:
                        records.append('\t'.join(map(str,(label,key,use[key],'replace',*primitive(elem)))))
                    seen.add(key)
                    key=None
            else:out.write(line)
    assert key is None and seen==set(per)
    assert len(raw)==31 and group=={'CLOCK':11,'SIGNAL':18},group
    output.with_suffix('.part').rename(output)
    (folder/'ops.tsv').write_text('\n'.join(records)+'\n')
    (folder/'anchors.json').write_text(json.dumps(raw,indent=1)+'\n')
    print('Updated',len(raw),'edits',group,'primitives',len(records),digest(output),flush=True)
    write(base/'6_final.gds',folder/'6_final.gds',raw)
if __name__=='__main__':main(*map(Path,sys.argv[1:]))
