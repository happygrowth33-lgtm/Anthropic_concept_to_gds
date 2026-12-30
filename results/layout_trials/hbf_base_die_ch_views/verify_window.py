"""Compare reloaded ODB against the new abstract and the exact prior geometry."""
import csv, json, sys, hashlib
from pathlib import Path
from collections import defaultdict
from check_child import abstract

def reloaded(file):
    with file.open() as f:
        shapes=defaultdict(list)
        direction={}
        for r in csv.DictReader(f,delimiter='\t'):
            name=r['pin']
            direction[name]=r['dir']
            shapes[name].append((r['layer'],*[int(r[k]) for k in ('xlo','ylo','xhi','yhi')]))
        return {name:(direction[name],sorted(rows)) for name,rows in shapes.items()}

def main(folder,mode):
    windows=folder/'windows'
    metrics=json.loads((windows/'alignment.json').read_text())
    assert metrics['source']=='placed'
    assert mode in {'guarded','joint'}
    if mode=='guarded':metrics[mode]=json.loads((windows/mode/'strategy.json').read_text())
    out_dir=windows if mode=='joint' else windows/mode
    frame={row['master']:row for row in csv.DictReader((folder/'placed/blocks.tsv').open(),delimiter='\t')}
    boxes={}
    report={}
    for name,key,xpos in (('hbf_dat','moved_dat',0),('hbf_rd_core','moved_reader',430188)):
        inst=frame[name]
        assert inst['orient']=='R0' and inst['status']=='LOCKED' and int(inst['y'])==129600
        path=windows/mode/name
        original=folder/'views'/name/'results/asap7'/name/'base'
        dims,old=abstract(original/(name+'.lef'))
        newdims,new=abstract(path/(name+'.lef'))
        assert dims==newdims==[int(inst['w']),int(inst['h'])]
        source=reloaded(path/'reloaded.tsv')
        assert old.keys()==new.keys()==source.keys()
        assert new==source
        delta=set(n for n in old if old[n]!=new[n])
        assigned={}
        with (path/'pins.tsv').open() as f:
            for pin,was,y in csv.reader(f,delimiter='\t'):
                assert pin not in assigned
                was,y=int(was),int(y)
                olddir,before=old[pin]
                newdir,after=new[pin]
                assert olddir==newdir
                assert before==[('M4',xpos,was-12,xpos+84,was+12)]
                assert after==[('M4',xpos,y-12,xpos+84,y+12)]
                assigned[pin]=y,was
        expected={n for n,(y,was) in assigned.items() if was!=y}
        assert delta==expected,(name,len(delta),len(expected),sorted(delta^expected)[:5])
        assert len(delta)==metrics[mode][key] and not ({'VDD','VSS'} & delta)
        legal=set(map(int,(windows/'scan'/name/'free_nm.txt').read_text().split()))
        assert all(y in legal for y,was in assigned.values())
        report[name]=dict(terminals=len(new),changed=len(delta),unchanged=len(new)-len(delta),
                          changed_other_pins=0,changed_supplies=0,odb_lef_differences=0,
                          lef_sha256=hashlib.sha256((path/(name+'.lef')).read_bytes()).hexdigest())
        boxes[name]={p:(int(inst['x'])+xpos,129600+y) for p,(y,was) in assigned.items()}
    selected=0
    with (folder/'compare-placed/pairs.csv').open() as f,(out_dir/'routes.tsv').open('w') as out:
        print('net','pin','y_nm','left_edge_nm','right_edge_nm',sep='\t',file=out)
        for row in csv.DictReader(f):
            if (row['first'],row['second'])!=('hbf_dat','hbf_rd_core'):continue
            if row['first_pin'] not in boxes['hbf_dat']:continue
            pin=row['first_pin']
            assert pin==row['second_pin']
            r,y=boxes['hbf_dat'][pin]
            l,yy=boxes['hbf_rd_core'][pin]
            assert y==yy and r-l==1812
            print(row['net'],pin,y,l,r+84,sep='\t',file=out)
            selected+=1
    assert selected==1425
    report['direct_verified']=selected
    (out_dir/'reopened.json').write_text(json.dumps(report,indent=2)+'\n')
    print('Reloaded, verified',selected,[(k,report[k]['changed']) for k in boxes])

if __name__=='__main__':
    main(Path(sys.argv[1]),sys.argv[2] if len(sys.argv)>2 else 'joint')
