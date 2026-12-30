"""Compare all DEF bytes outside the bypass and the exact wire/via multiset inside."""
from pathlib import Path
import hashlib,json,sys
from collections import Counter,defaultdict
from change import operations
if not __debug__:raise RuntimeError()
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def data(body):
    return Counter(tuple(t.rstrip('\n').split('\t')[4:]) for t in operations(body))
def stats(items):
    length=Counter();via=Counter();rect=0
    for layer,x,y,k,a,b,c,d in items.elements():
        if k=='wire':length[layer]+=abs(int(a)-int(x))+abs(int(b)-int(y))
        elif k=='via':via[a]+=1
        else:rect+=1
    return dict(wire_nm=length,total_nm=sum(length.values()),vias=via,via_count=sum(via.values()),patches=rect)
def marks(path):
    items=path.read_text().splitlines()
    assert len(items)%3==0
    return Counter(tuple(items[i:i+3]) for i in range(0,len(items),3))
def run(src,test,orig,rpt,out):
    key='u_wr.u_ld.u_enc0.i_data[78]'
    old=(src/'signals'/key).read_text()
    new=(test/(key+'.route')).read_text()
    assert old.splitlines()[0]==new.splitlines()[0]
    assert (test/'changed.v').read_bytes()==(src/'original.v').read_bytes()
    before=(src/'original.def').read_bytes()
    after=(test/'changed.def').read_bytes()
    p=before.index(old.encode())
    assert before.count(old.encode())==1
    assert after[:p]==before[:p]
    end=after.index(b';\n',p)+2
    assert after[end:]==before[p+len(old):]
    actual=after[p:end].decode()
    assert actual.splitlines()[0]==old.splitlines()[0] and data(actual)==data(new)
    original=data(old);modified=data(new)
    assert original-modified and modified-original
    for delta in [original-modified,modified-original]:
        for layer,x,y,kind,a,b,c,d in delta:
            assert layer in ('M5','M6','M7')
            assert 103000<int(x)<115000 and 163000<int(y)<279000
            if kind=='wire':
                assert 103000<int(a)<115000 and 163000<int(b)<279000
    def ends(items):
        edges=defaultdict(list)
        for layer,x,y,k,a,b,c,d in items.elements():
            if k=='patch':continue
            i=(layer,x,y)
            j=(layer,a,b) if k=='wire' else ('M'+a[-1],x,y)
            edges[i].append(j);edges[j].append(i)
        return {k for k,v in edges.items() if len(v)==1}
    assert ends(original)==ends(modified)
    # The replacement is a single connected path with both original end vias retained.
    sequence=modified-original
    adjacency=defaultdict(set)
    for layer,x,y,k,a,b,c,d in sequence.elements():
        assert k!='patch'
        i=(layer,x,y);j=(layer,a,b) if k=='wire' else ('M'+a[-1],x,y)
        adjacency[i].add(j);adjacency[j].add(i)
    start=('M6','109136','189520');finish=('M6','108252','198160')
    assert {k for k,v in adjacency.items() if len(v)==1}=={start,finish}
    assert max(map(len,adjacency.values()))==2
    todo=[start];seen=set()
    while todo:
        k=todo.pop()
        if k in seen:continue
        seen.add(k);todo.extend(adjacency[k])
    assert set(adjacency)==seen
    left,right=marks(orig),marks(rpt)
    assert not right-left and left.total()==8 and right.total()==7
    removed,=(left-right).elements()
    assert removed[0]=='violation type: Short' and 'net:VDD' in removed[1] and key in removed[1].replace('\\','')
    table=dict(changed=key,cell_and_netlist_bytes_preserved=True,def_unchanged_outside_one_signal=True,route_endpoints_preserved=True,
               all_replacement_segments_connected=True,original_def=sha(src/'original.def'),trial_def=sha(test/'changed.def'),
               verilog=sha(test/'changed.v'),trial_odb=sha(test/'changed.odb'),before=stats(original),after=stats(modified),
               checked_region_nm=[103000,163000,115000,279000],removed=removed,remaining=dict(Counter(k[0].split(': ')[1] for k in right.elements())),
               full_drc=False,approved=False)
    out.write_text(json.dumps(table,indent=2)+'\n')
    print('ONE_NET_VERIFIED',table['before']['total_nm'],table['after']['total_nm'],table['remaining'])
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
