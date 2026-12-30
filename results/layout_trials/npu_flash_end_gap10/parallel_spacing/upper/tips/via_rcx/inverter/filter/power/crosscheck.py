"""Compare the two local trials against projections of the physically merged GDS.
Confirm that the single extended M7 path differs outside every low-metal rule halo.
"""
from pathlib import Path
from collections import Counter
import mmap,sys,json,re,hashlib,struct
if not __debug__:raise RuntimeError('Enable Python checks')
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def get(f):
    return json.loads(f.read_text())
def metal_boundaries(defile):
    specials={}
    cut_defs={}
    def bars(size):
        a=size//2
        return [('V7',x,-a,x+32,a) for x in (100,23,-54,-131)]+[(metal,-144,-a,144,a) for metal in ('M8','M7')]
    with defile.open() as f:
        for t in f:
            if t.strip()=='END VIAS':break
            for height in [406,480]:
                if t.strip().startswith(f'- v7_bars_288_{height} '):
                    rects=re.findall(r'\+ RECT (V7|M8|M7) \( (-?\d+) (-?\d+) \) \( (-?\d+) (-?\d+) \)',t)
                    assert [(l,*map(int,co)) for l,*co in rects]==bars(height)
                    assert height not in cut_defs
                    cut_defs[height]=4*32*height
        assert len(cut_defs)==2
        mode=net=None
        pin=hashlib.sha256()
        for t in f:
            s=t.strip()
            if s=='PINS 6595 ;':mode='pins'
            if s=='SPECIALNETS 2 ;':mode='special'
            if s=='END SPECIALNETS':break
            if mode=='pins':pin.update(t.encode())
            if mode!='special':continue
            if s.startswith('- '):net=s.split()[1]
            if net=='VSS' and s=='NEW M8 480 + SHAPE STRIPE ( 270 1344870 ) ( 649458 1344870 )':specials['VSS']=1
            if net!='VDD':continue
            if s=='NEW M8 406 + SHAPE STRIPE ( 104668 1346325 ) ( 547756 1346325 )':specials['VDD']=1
            v=re.fullmatch(r'NEW M7 0 \+ SHAPE STRIPE \( (\d+) 1346325 \) v7_bars_288_406',s)
            if v:specials.setdefault('cuts',[]).append(int(v[1]))
            m=re.fullmatch(r'NEW M7 288 \+ SHAPE STRIPE \( (\d+) (\d+) \) \( (\d+) 1346528 \)',s)
            if m:
                assert int(m[2])<=1346122 and int(m[1])==int(m[3])
                specials.setdefault('M7',[]).append(int(m[1]))
    assert specials['VDD']==specials['VSS']==1
    cols=specials['cuts']
    assert len(cols)==len(set(cols))==83 and sorted(cols)==sorted(specials['M7'])
    shifted={x+480 for x in (142612,148012,191212,288412)}
    assert set(cols)==(set(range(104812,547613,5400))-{x-480 for x in shifted})|shifted
    v6=set()
    with defile.open() as fp:
        start=False; track=False
        for s in fp:
            if s.startswith('SPECIALNETS 2'):start=True
            if not start:continue
            if s.startswith('    - VSS '):break
            if s.strip()=='NEW M6 288 + SHAPE STRIPE ( 105408 1345232 ) ( 546072 1345232 )':track=True
            mt=re.fullmatch(r'NEW M6 0 \+ SHAPE STRIPE \( (\d+) 1345232 \) via6_7_288_288_4_1_80_80',s.strip())
            if mt:v6.add(int(mt[1]))
    assert track and shifted<=v6 and not ({x-480 for x in shifted} & v6)
    assert all(105408<=u-144 and u+144<=546072 for u in shifted)
    assert all(x-144>=104668 and x+144<=547756 for x in cols)
    return dict(shifted_V6_M7_V7_x_nm=sorted(shifted),transitions=len(cols),cuts_per_transition=4,V7_cut_area_nm2_per_transition=cut_defs,
                full_M7_M8_landing=True,terminal_section_sha256=pin.hexdigest())
def main(work,aux,records,target):
    manifest=get(records/'patch-one/manifest.json')
    trial=manifest['trials']['AND27_POWER']
    for ext in ('gds','def','v'):assert sha(work/'combined'/('6_final.'+ext))==trial[ext]['sha256']
    plan=get(aux/'local-full/plan.json')
    result=get(aux/'and27/result.json')
    assert len(plan['cores_nm'])==result['windows']==126 and plan['halo_nm']==result['halo_nm']==2000
    assert sha(work/'recheck-power.gds')==sha(work/'power/after.gds')==get(work/'power/sample.json')['after']
    base=aux/'and27/probe.gds'
    test=work/'recheck-low.gds'
    assert base.stat().st_size==test.stat().st_size and sha(base)==result['after']
    items=get(records/'plan1/actions.json')
    assert Counter(row[0] for row in items)==dict(M5=101,M7=83,V7=83,M8=1,V6=4)
    [line]=[a for a in items if a[:2]==['M7',547612]]
    old,new=map(bytes.fromhex,line[4:6])
    assert len(old)==len(new) and old[:-22]==new[:-22] and old[-18:]==new[-18:]
    start=old.index(bytes.fromhex('00141003'))+4
    before,after=[struct.unpack('>iiii',v[start:start+16]) for v in (old,new)]
    assert before==(547612*4,1247504*4,547612*4,1345956*4) and after==(*before[:3],1346528*4)
    assert old[:start+12]==new[:start+12] and old[start+16:]==new[start+16:]
    upper=max(box[3] for box in plan['cores_nm'])+plan['halo_nm']
    assert upper<before[3]//4-144
    with base.open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as data:
        i=data.find(old)
        assert i>0 and data.find(old,i+1)<0
        with test.open('rb') as g:
            for lo,hi in [(0,i),(i+len(old),len(data))]:
                if lo:assert g.read(len(new))==new
                for p in range(lo,hi,65536):
                    n=min(65536,hi-p)
                    assert g.read(n)==data[p:p+n]
            assert not g.read(1)
    land=metal_boundaries(work/'combined/6_final.def')
    with (aux/'filter/full/6_final.def').open() as f:
        h=hashlib.sha256();seen=False
        for row in f:
            if row.strip()=='PINS 6595 ;':seen=True
            if row.strip()=='SPECIALNETS 2 ;':break
            if seen:h.update(row.encode())
        assert h.hexdigest()==land['terminal_section_sha256']
    diff=dict(layer='M7',net='VDD',horizontal_nm=547612,start_nm=1247504,
              end_nm=[1345956,1346528],max_halo_y_nm=upper,extension_above_halo_nm=1345956-upper,
              offset=i,all_other_bytes_equal=True)
    record=dict(trial=trial,replayed=True,terminal_section_unchanged=True,
                power_crop_identical=True,power_crop=sha(work/'recheck-power.gds'),
                low_crop=sha(base),merged_low_crop=sha(test),low_crop_single_change=diff,
                V7=land,global_drc=False,full_connectivity=False,approved=False)
    with target.open('x') as f:f.write(json.dumps(record,indent=1)+'\n')
    print('North projection identical. Low projection changed at',i,'above halo by',1345956-upper,'nm.')
    print('Reviewed V7',land)
if __name__=='__main__':main(*map(Path,sys.argv[1:]))
