"""Rebuild evidence for npu_act_seg from one original layout and isolated experiments."""
from pathlib import Path
import json,sys,re,hashlib,csv
ar,trial,out=map(Path,sys.argv[1:4])
check=Path(str(ar)+'.check')
def load(p):return json.loads(p.read_text())
def fields(log,c):
 lines=[l.split() for l in log.read_text().splitlines() if l.startswith('SIGNOFF asap7 npu_act_seg '+c+' ')]
 return {r[4]:float(r[5]) for r in lines if len(r)==6 and re.fullmatch(r'-?[\d.eE+-]+',r[5])}
def digest(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
stream=load(out/'stream.json')
assert stream['sha256']==digest(ar/'results/asap7/npu_act_seg/base/6_final.gds')
assert stream['direct_sram_count']==32 and stream['sram_views'][0]['layer_shape_counts']=={}
m=load(ar/'logs/asap7/npu_act_seg/base/5_2_route.json')
assert m['detailedroute__route__drc_errors']==0
iterations=[m[k] for k in sorted(m) if 'drc_errors__iter:' in k]
assert iterations==[18134,2796,1408,33,1,1,0]
t={c:fields(ar/f'signoff_{c}.txt',c) for c in ['TT','SS','FF']}
keys=['setup_wns_ps','setup_reg_ps','hold_wns_ps','hold_reg_wns_ps','slew_violations','cap_violations','fanout_violations','strict_setup_wns_ps','strict_hold_wns_ps']
corners={c:{k:v[k] for k in keys} for c,v in t.items()}
base=load(check/'connect.json')
assert base['clean'] and base['pieces_vdd']==base['pieces_vss']==1 and load(check/'sides.json')['wrong']==0
checks={'connect_clean':True,'wrong_side':0}
for name in ['lec','rtl']:
 r=load(check/(name+'.json'))
 assert r['equal']
 checks[name]={k:r[k] for k in ['equal','compared_functions']}
 controls=r.get('faults',[])
 checks[name]['faults_detected']=sum(i.get('found',False) for i in controls)
 checks[name]['controls_recorded']=len(controls)
assert 'DRIVE_DONE TT' in (trial/'act_drive/TT.log').read_text()
dr=fields(trial/'act_drive/TT.log','TT')
assert dr['slew_violations']==2383 and dr['setup_wns_ps']==t['TT']['setup_wns_ps']
phys=(trial/'act_insert/done').read_text().strip()
assert 'PHYSICAL_OK cells=2763 supplies=5526 reroute=5526' in phys
assert load(out/'repeaters.json')['unique_sites']==2763
assert len(list(csv.DictReader((out/'endpoint_wires.csv').open())))==4096
result={'detailed_route':{'drc_errors_by_iteration':iterations,'runtime':'3:43:44.20','vias':m['detailedroute__route__vias'],'wirelength_um':m['detailedroute__route__wirelength']},
        'corners':corners,'checks':checks,
        'drive_trial_original_spef':{'changed':1462,**{k:dr[k] for k in keys[:7]}},
        'repeater_trial_placement':phys,'scope':'Only the original design has extracted TT/SS/FF. The independent trials do not modify the GDS or inherit its verification results.'}
(out/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
print('verified original, both equivalence results and two separate trials')
