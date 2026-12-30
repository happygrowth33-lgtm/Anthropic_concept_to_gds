"""Restore the three I129 sites whose input pins fail at TT, preserving all other edits."""
from pathlib import Path
import csv
import json
import re
import sys
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent))
from choose import components,gate,strong,long,short,digest
from patch import apply,reference,defline,locate
from prove import untouched
from audit_timing import read_case,slow
if not __debug__:raise RuntimeError('Enable checks')


def load(p):return json.loads(p.read_text())


def dump(p,d):p.write_text(json.dumps(d,indent=2)+'\n')


def select(logs,folder,original):
    metrics,inputs,text=read_case(logs,'TT')
    assert inputs['/work/results/asap7/npu_flash_end/base/6_final.spef']==load(original/'rc.json')['spef_sha256'][1]
    pins=slow(text,metrics['metrics'])
    assert len(pins)==3 and all(pin.endswith('/A') for pin in pins)
    omit={p[:-2] for p in pins}
    assert omit=={'_11638_','_11634_','_11688_'}
    prior=load(original/'plan.json')
    assert len(prior['sites'])==129 and omit<=prior['sites'].keys()
    reset={k:prior['sites'].pop(k) for k in sorted(omit)}
    assert all(x['spacer'][1]==long and x['remain'][1]==short for x in reset.values())
    prior['reasons']['replace_long']-=3
    prior['reasons']['tt_revert']=3
    assert len(prior['sites'])==126
    dump(folder/'plan.json',prior)
    rows=[dict(instance=k,net=x['net'],def_x_nm=x['old'][2],def_y_nm=x['old'][3],
              input_slew_ps=pins[k+'/A'][1],limit_ps=pins[k+'/A'][0],cell_restored=gate,
              filler_restored=x['spacer'][0]) for k,x in reset.items()]
    with (folder/'reverted.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    with (original/'sites.csv').open() as src,(folder/'sites.csv').open('w',newline='') as dst:
        r=csv.DictReader(src)
        w=csv.DictWriter(dst,fieldnames=r.fieldnames,lineterminator='\n')
        w.writeheader()
        kept=[p for p in r if p['instance'] not in omit]
        assert len(kept)==126 and {row['instance'] for row in kept}==set(prior['sites'])
        w.writerows(kept)
    decision=dict(based_on_layout='0c4eb2b9f30244d0',layout_parent='29dfae2e076c7240',tt_log_sha256=metrics['log_sha256'],
                  sites=126,restore=rows,post_change_timing=False,approved=False)
    dump(folder/'selection.json',decision)
    return prior['sites'],reset


def build(logs,base,odb,where,folder):
    original=here.parent/'measured'
    sites,reset=select(logs,folder,original)
    print('Selected',len(sites),'excluded',sorted(reset),flush=True)
    meta=load(original/'edits.json')
    pre={};post={};restore={}
    for block,chosen in [(sites,True),(reset,False)]:
        for name,item in block.items():
            assert item['old'][0]==name and item['old'][1]==gate and item['new'][1]==strong
            for a,b in [('old','new'),('spacer','remain')]:
                key=item[a][0]
                if chosen:
                    assert key not in pre
                    pre[key]=item[a];post[key]=item[b]
                else:restore[key]=item[a]
    assert len(restore)==6 and len(pre)==len(post)==252 and len(set(pre)&set(restore))==0
    assert sum(v is None for v in post.values())==41
    result=dict(parent='29dfae2e076c7240',sites=126,removed_spacers=41,shifted_spacers=85,
                components=358761,decap_change_nm=0,top_routing_changed=False,edits={},
                full_drc=False,ir=False,approved=False,post_change_sta=False)
    selected={}
    for ext in ('v','def','gds'):
        src=(odb if ext=='v' else base)/('6_final.'+ext)
        dest=where/src.name
        info=meta['edits'][ext]
        assert digest(src)==info['before']
        if ext=='v':
            rtl=src.read_bytes()
            expected={rtl.index((' '+gate+' '+name+' (.A(').encode())+1 for name in sites}
            excluded={rtl.index((' '+gate+' '+name+' (.A(').encode())+1 for name in reset}
            assert len(expected)==126 and len(excluded)==3 and not(expected&excluded)
        else:
            encode=reference if ext=='gds' else defline
            expected={encode(pre[k]):encode(post[k]) for k in pre}
            excluded={encode(v) for v in restore.values()}
            if ext=='def':expected[b'COMPONENTS 358802 ;\n']=b'COMPONENTS 358761 ;\n'
            assert len(expected)==252+(ext=='def') and len(excluded)==6
        edits=[]
        for pos,a,b in info['records']:
            old,new=bytes.fromhex(a),bytes.fromhex(b)
            key=pos if ext=='v' else old
            if key in excluded:
                excluded.remove(key)
                continue
            if ext=='v':
                assert old==gate.encode() and new==strong.encode()
                expected.remove(key)
            else:assert expected.pop(key)==new
            edits.append((pos,old,new))
        assert not excluded and not expected
        if not dest.exists():apply(src,dest,edits)
        data=dict(before=info['before'],after=digest(dest),records=[[p,a.hex(),b.hex()] for p,a,b in edits])
        untouched(src,data)
        selected[ext]=data
        result['edits'][ext]=dict(sha256=data['after'],records=len(edits),bytes=dest.stat().st_size)
        print('EXACT',ext,len(edits),data['after'],flush=True)
    changes={**post,**restore}
    ref=locate(where/'6_final.gds',changes)
    placed={};count=0
    for row in components(where/'6_final.def'):
        count+=1
        if row[0] in changes:
            assert row[0] not in placed and list(row)==changes[row[0]]
            placed[row[0]]=row
    assert count==358761 and ref.keys()==placed.keys()=={k for k,v in changes.items() if v}
    assert len(ref)==217
    dump(folder/'edits.json',selected)
    dump(folder/'verified.json',result)
    print('GDS and DEF checked',len(placed),count,flush=True)


if __name__=='__main__':build(*map(Path,sys.argv[1:]))
