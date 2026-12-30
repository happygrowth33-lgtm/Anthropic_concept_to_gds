"""Compare physical connectivity at every strip endpoint, applying only proven leaf aliases."""
from collections import Counter,defaultdict
import ctypes as c
from pathlib import Path
import json,sys,hashlib,struct
import mdrc
if not __debug__:raise RuntimeError('checks required')
I=c.c_int32
E=mdrc.E
def sha(f):
    with f.open('rb') as handle:return hashlib.file_digest(handle,'sha256').hexdigest()
def extract(file,probes,after,d):
    pins=json.loads((probes.parent/'pins.json').read_text())
    assert sha(file)==pins['strip' if after else 'source'] and sha(probes)==pins['probes']
    assert mdrc.open_gds(str(file))==.00025
    top=E.gds_top().decode()
    assert top==('npu_strip_hbm_trial' if after else 'npu_strip_parent_trial')
    metals=(19,20,30,40,50,60,70,80)
    vias=(21,25,35,45,55,65,75)
    bad=(I*7)()
    polygons=E.net_extract((I*8)(*metals),(I*7)(*vias),8,None,0,bad)
    print('EXTRACTED',top,polygons,list(bad),flush=True)
    points=[];power=defaultdict(set);leaf={};absent=[]
    with probes.open() as f:
        for row in f:
            owner,pin,layer,x,y=row.rstrip('\n').split('\t')
            component=E.net_at(metals.index(int(layer)),int(x),int(y))
            if component<0:absent.append(row.strip())
            if pin in ('VDD','VSS'):power[pin].add(component)
            elif owner=='u_end':
                assert pin not in leaf
                leaf[pin]=component
            points.append(component)
    assert len(points)==162077 and len(leaf)==10056
    status=dict(gds=sha(file),top=top,probe_sha256=sha(probes),engine=sha(Path(E._name)),
                metal_layers=metals,via_layers=vias,metal_polygons=polygons,unsupported_cuts=list(bad),
                probes=len(points),missing=len(absent),absent=absent[:5],contacted_components=len(set(points)),
                supplies={k:len(v) for k,v in power.items()},supply_short=bool(power['VDD']&power['VSS']),
                leaf_signal_islands=len(set(leaf.values())))
    print('PROBES',status,flush=True)
    where=d/('updated' if after else 'original')
    where.with_suffix('.bin').write_bytes(struct.pack('<162077i',*points))
    where.with_suffix('.json').write_text(json.dumps(status,indent=2)+'\n')
def compare(probes,d,ref):
    reference=json.loads(ref.read_text())
    pins=json.loads((probes.parent/'pins.json').read_text())
    assert reference['gds_sha256']==pins['source'] and reference['logical_nets']==78988
    assert not any(reference[k] for k in ('opens','shorts','missing_metal','isolated_islands'))
    ids={};diagnostic={}
    for k in ['original','updated']:
        ids[k]=struct.unpack('<162077i',(d/(k+'.bin')).read_bytes())
        obj=json.loads((d/(k+'.json')).read_text())
        diagnostic[k]=obj
        assert obj['probe_sha256']==sha(probes)==pins['probes']
        assert obj['gds']==pins['source' if k=='original' else 'strip']
    before=ids['original'];after=ids['updated']
    assert len(set(before))==reference['components']==78992
    assert diagnostic['original']['engine']==diagnostic['updated']['engine']
    leaf={};groups=defaultdict(set);by_id={}
    with probes.open() as f:
        for k,row in enumerate(f):
            owner,pin,*_=row.strip().split('\t')
            by_id.setdefault(before[k],(owner,pin))
            if owner=='u_end' and pin not in ('VDD','VSS'):
                leaf[pin]=before[k]
                groups[pins['aliases'].get(pin,pin)].add(before[k])
    assert len(leaf)==len(set(leaf.values()))==10056
    aliases={item:min(group) for group in groups.values() for item in group if item!=min(group)}
    assert len(aliases)==21
    expected=[aliases.get(n,n) for n in before]
    mapping=defaultdict(set);inverse=defaultdict(set)
    for e,a in zip(expected,after):
        mapping[e].add(a);inverse[a].add(e)
    split=[(by_id[n],sorted(q)) for n,q in mapping.items() if len(q)!=1 or -1 in q]
    short=[[by_id[n] for n in group] for group in inverse.values() if len(group)!=1]
    print('DELTA',len(set(before)),len(mapping),len(inverse),len(split),len(short),split[:2],short[:2],flush=True)
    info=dict(reference_sha256=sha(ref),reference_logical_nets=reference['logical_nets'],synthesis=reference['synthesized_sha256'],
        measurement=diagnostic,expected_port_merges=len(aliases),individual_port_aliases=len(pins['aliases']),
        expected_fewer_signal_components=len(set(before))-len(mapping),compared_probes=len(after),
        unexpected_splits=len(split),unexpected_merges=len(short),split_examples=split[:8],merge_examples=short[:8],
        full_lvs=False,approved=False)
    (d/'electrical.json').write_text(json.dumps(info,indent=2)+'\n')
    assert all(obj['supplies']=={'VDD':1,'VSS':1} and not obj['supply_short'] and not obj['missing'] for obj in diagnostic.values())
    assert not split and not short and len(mapping)==len(inverse)==78971
    print('PARTITION_MATCH',len(mapping),flush=True)
if __name__=='__main__':
    mode=sys.argv[1];source,probes,d=map(Path,sys.argv[2:])
    if mode=='compare':compare(probes,d,source)
    else:
        assert mode in ('original','updated')
        extract(source,probes,mode=='updated',d)
