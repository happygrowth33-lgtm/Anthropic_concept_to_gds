"""Verify the routed trial against its parent and independent checks.
No rerouting, stream writing or approved inputs are modified by this review.
"""
from collections import Counter,defaultdict
from pathlib import Path
from trial import TRIMS,cap
from fixed_clock import changed as changed_names,uses
from overlay import shape
import sys,re,json,hashlib

if not __debug__:raise ValueError('Enable assertions')
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def stream(before,after,edits):
    assert after.stat().st_size-before.stat().st_size==sum(len(shape(e)) for e in edits)
    i=0
    trims=[(390725968,TRIMS[0]),(390739168,TRIMS[1])]
    with before.open('rb') as src,after.open('rb') as result:
        for addr,trim in trims+[(before.stat().st_size-8,None)]:
            while i<addr:
                chunk=src.read(min(addr-i,1048576))
                assert chunk and chunk==result.read(len(chunk)),('unexpected stream change',i)
                i+=len(chunk)
            if trim:
                old=cap(*trim,53)
                assert src.read(len(old))==old and result.read(len(old))==cap(*trim,52)
                i+=len(old)
        for item in edits:
            expected=shape(item)
            assert result.read(len(expected))==expected
        assert src.read()==result.read()==b'\x00\x04\x07\x00\x00\x04\x04\x00'

def routes(path):
    items={}
    for m in re.finditer(r'^    - (n\d+) \+ USE SIGNAL\n(.*?);',path.read_text(),re.M|re.S):
        assert m[1] not in items
        items[m[1]]=' '.join(m[2].split())
    return items

def design(source,trial,edits):
    added=0
    anchor=json.loads((trial.parent/'anchors.json').read_text())
    assert Counter((e['net'],e['layer'],*e['box']) for e in edits)==Counter((e['net'],e['layer'],*e['box']) for e in anchor)
    commands=defaultdict(list)
    for rec in anchor:
        a,b=rec['anchor']
        x,y,r,t=rec['box']
        commands[rec['net']].append('      NEW M%d ( %d %d ) RECT ( %d %d %d %d ) '%(rec['layer']//10,a,b,x-a,y-b,r-a,t-b))
    touched=set()
    clipped=set()
    started=False
    net=None
    with source.open() as old,trial.open() as new:
        for line in old:
            if line.startswith('NETS '):started=True
            if not started:
                assert new.readline()==line
                continue
            if line.startswith('    - '):net=line.split()[1].replace('\\','')
            if line.startswith('END NETS'):started=False
            if ' RECT ( 20 -12 53 12 )' in line:
                for key,x,y in TRIMS:
                    if f'( {x} {y} )' in line:
                        assert net==key and key not in clipped
                        line=line.replace(' 53 12 )',' 52 12 )')
                        clipped.add(net)
            if line.endswith(' ;\n') and net in commands:
                lines=commands.pop(net)
                assert new.readline()==line[:-3]+'\n'
                touched.add(net)
                for j,expected in enumerate(lines):
                    assert new.readline()==expected+(' ;\n' if j==len(lines)-1 else '\n')
                    added+=1
            else:assert new.readline()==line
        assert new.read()==''
    assert added==len(edits) and not commands and len(clipped)==2 and touched|clipped==changed_names(edits)
    return len(touched|clipped)

def report(root,source,folder):
    limited=root.name=='c3'
    full=root/'full'
    band=(root.parent if limited else root)/'band'
    output=folder/'measured'/('limited' if limited else '.')
    filename='limited.json' if limited else 'v3.json'
    final='trial6' if limited else 'trial4'
    totals=[('lower',1044),('trial2',58),('trial5',6),('trial6',0)] if limited else [('lower',1044),('trial2',58),('trial3',4),('trial4',0)]
    expected_nets,clock_count,clock_length=(453,3,92) if limited else (454,6,171)
    output.mkdir(parents=True,exist_ok=True)
    plan=json.loads((band/filename).read_text())
    assert len(plan)==(511 if limited else 510)
    assert sha(source/'6_final.gds')=='62f095c39d04e8af9440309a000ba152028472183f59dac4c15b1940d13c15b1'
    expected='6d88dba02496c2835ae658bfd96d6cde4cc52b7aa96a6faf3ac22935f5bd66d6' if limited else '8f3757389a103ae8604ab784a6163a5fda882921f4205b277913f70b8554826d'
    assert sha(full/'6_final.gds')==expected
    stream(source/'6_final.gds',full/'6_final.gds',plan)
    changed=design(source/'6_final.def',full/'6_final.def',plan)
    q=routes(full/'sample.def')
    assert q==routes(root/'readback/reloaded.def') and len(q)==changed
    assert changed==expected_nets
    assert f'DEF_READBACK {expected_nets}' in (root/'readback/run.log').read_text()
    assert sha(root/'reload/lower.gds')==sha(band/(final+'.gds'))
    check=json.loads((root/'test/connect.json').read_text())
    prior=json.loads((source/'connect.json').read_text())
    for field in ['top','instances','pins','nets','ports','pieces_vdd','pieces_vss','vias_without_metal',
                  'wires_with_another_name','crumbs','longest_crumb_um','crumbs_at','macros','clean']:
        assert check[field]==prior[field]
    assert check['clean'] and not check['faults'] and check['wires']==prior['wires']+len(plan)
    stages=[]
    for s,n in totals:
        data=json.loads((band/(s+'.json')).read_text())
        assert data['windows']==66 and data['max_y_nm']==77640 and len(data['rules'])==20
        markers=Counter(map(tuple,data['markers']))
        if not stages:base=markers
        assert not (markers-base) and markers.total()==n
        stages.append(dict(stage=s,total=n,counts=dict(Counter(m[0] for m in data['markers']))))
    use=uses(source/'6_final.def')
    types=Counter(use[n] for n in changed_names(plan))
    assert types=={'CLOCK':clock_count,'SIGNAL':expected_nets-clock_count}
    clocks=[m for m in plan if use[m['net']]=='CLOCK']
    assert len(clocks)==clock_count and sum(m['extension'] for m in clocks)==clock_length
    (output/'clock_edits.json').write_text(json.dumps(clocks,indent=2)+'\n')
    stats=dict(scope='Parent metal geometry below 77.640 um, excluding macro interiors. Full connectivity. Trial only.',
          parent_gds=sha(source/'6_final.gds'),parent_def=sha(source/'6_final.def'),trial_gds=sha(full/'6_final.gds'),
          trial_def=sha(full/'6_final.def'),slice_gds=sha(band/(final+'.gds')),rectangles_added=len(plan),
          extensions_nm=sum(p['extension'] for p in plan),by_layer=dict(Counter(p['layer'] for p in plan)),
          shortest_nm=min(p['extension'] for p in plan),longest_nm=max(p['extension'] for p in plan),
          changed_nets=changed,trims_nm=2,clock_changes=clock_count,clock_extension_nm=clock_length,net_use=dict(types),macro_changes=0,via_changes=0,pg_changes=0,
          markers=stages,rules=data['rules'],windows=66,readback_nets=len(q),readback_rectangles=sum(v.count('RECT') for v in q.values()),
          terminal_count=check['pins'],nets=check['nets'],connectivity=check['clean'],crumbs=check['crumbs'],
          full_design_drc=None,post_change_sta=None,post_change_power=None,accepted=False)
    for name,obj in [('summary',stats),('parent_connect',prior),('trial_connect',check)]:
        (output/(name+'.json')).write_text(json.dumps(obj,indent=2)+'\n')
    print('DEF_STREAM_AUDIT',changed,stats['readback_rectangles'],stats['by_layer'],stats['shortest_nm'],stats['longest_nm'])
if __name__=='__main__':report(*map(Path,sys.argv[1:]))
