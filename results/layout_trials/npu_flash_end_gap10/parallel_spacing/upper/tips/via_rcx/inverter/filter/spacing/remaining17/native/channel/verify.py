"""Close the R3 terminal geometry cross-check and exercise perturbations in memory."""
from collections import Counter,defaultdict
from pathlib import Path
import csv,hashlib,json,sys
if not __debug__:raise RuntimeError('Assertions required')
def read(src):return json.loads(src.read_text())
def audit(folder):
    readings=read(folder/'landings.json');geometry=read(folder/'geometry.json')
    signals=read(folder/'signals.json')
    assert signals['verified_signals']==6593 and signals['missing']==signals['different_names']==0
    assert signals['lef_sha256']==readings['lef_sha256'] and signals['gds_sha256']==geometry['gds_sha256']
    parents=[readings[k] for k in ['abstract_parent','with_strip']]
    assert parents[0]['sha256']!=parents[1]['sha256']
    for p in parents:
        assert p['rails']==623 and p['per_rail']==108 and p['M9_straps']==216 and p['signal_pin_shapes']==6593
        assert p['V8_sites']==dict(VDD=33588,VSS=33696) and p['overhang']==p['missing_V8']==p['extra_V8']==0
        assert sum(p['V8_cuts_from_templates'].values())==5717580
    assert geometry['dbu_nm']==0.25 and geometry['unused_layers']==['V8','M9']
    with (folder/'rails.csv').open() as f:rails=list(csv.DictReader(f))
    assert len(rails)==623
    expected=Counter()
    for row in rails:
        rect=tuple(4*int(row[k]) for k in ['left_nm','low_nm','right_nm','high_nm'])
        assert row['net'] in ('VDD','VSS') and rect[3]-rect[1]==1920
        assert int(row['y_local_nm'])*8==rect[1]+rect[3] and int(row['V8_sites'])==108
        expected[row['net'],rect]+=1
    assert len(expected)==623
    def match(contacts):
        g=Counter((net,tuple(box)) for net,box in contacts)
        assert g.total()==1247
        assert g==expected+expected+Counter({('VDD',(418672,5384488,2191024,5386112)):1})
    match(geometry['M8'])
    # Fault controls on a copy, never written to either GDS.
    faults={}
    for name in ['shift_both_1nm','remove_one_record','wrong_supply']:
        contacts=[[net,box.copy()] for net,box in geometry['M8']]
        inds=[i for i,(_,b) in enumerate(contacts) if b[-1]==1345110*4]
        assert len(inds)==2
        if name=='shift_both_1nm':
            for i in inds:
                contacts[i][1][1]+=4;contacts[i][1][3]+=4
        elif name=='remove_one_record':del contacts[inds[-1]]
        else:contacts[inds[-1]][0]='VDD'
        try:match(contacts)
        except AssertionError:faults[name]=True
        else:raise AssertionError(name)
    track,=[box for net,box in geometry['M8'] if box[3]-box[1]==406*4]
    assert track==[418672,5384488,2191024,5386112]
    v7=[(x,y) for _,x,y in geometry['north_v7'] if y*2==track[1]+track[3]]
    moved={142612,148012,191212,288412}
    assert len(v7)==len(set(v7))==83 and {x for x,y in v7}=={4*(x+480 if x in moved else x) for x in range(104812,547613,5400)}
    assert geometry['via_top']==[[-576,-812,576,812]]
    cuts=geometry['via_cuts']
    assert len(cuts)==4 and sorted(cuts)==[[x,-812,x+128,812] for x in (-524,-216,92,400)]
    for x,y in v7:
        for a,b,c,d in geometry['via_top']+cuts:
            assert track[0]<=x+a<x+c<=track[2] and track[1]==y+b<y+d==track[3]
    upper=max(rect[3] for net,rect in expected if net=='VSS')
    gap=(track[1]-upper)//4;top=(1346544*4-track[3])//4
    assert gap==1012 and top==16
    result=dict(version='R3',flash_gds_sha256=signals['gds_sha256'],channel_gds_sha256=[p['sha256'] for p in parents],
        exact_named_signal_shapes=signals['verified_signals'],exact_M8_terminal_rows=len(expected),
        V8_arrays_per_design=sum(parents[0]['V8_sites'].values()),V8_cuts_per_design=5717580,
        missing_V8_sites=0,extra_V8_sites=0,V8_metal_overhangs=0,
        north_internal_rail=dict(net='VDD',box_nm=[x//4 for x in track],width_nm=406,upper_clearance_nm=top,
           VSS_gap_nm=gap,direct_parent_V8_sites=0,local_V7_sites=len(v7),local_V7_cuts=len(cuts)*len(v7)),
        negative_controls=faults,full_parent_child_drc=False,upper_timing=False,ir_drop=False,approved=False)
    print('BOUNDARY_OK',len(expected),result['V8_arrays_per_design'],len(v7),gap,top)
    (folder/'interface.json').write_text(json.dumps(result,indent=1)+'\n')
if __name__=='__main__':audit(Path(sys.argv[1]))
