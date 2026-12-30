"""Compare all terminal shapes and macro boxes before using the two-bank alternative."""
from pathlib import Path
from collections import Counter
import json, re, sys, gzip, shutil
from east_pair import here, stage, sha, placement

base = here/'measured'
dest = base/'pair'


def compare_ports(before, after):
    def shapes(raw):
        boxes = sorted(x for x in raw.splitlines() if x.startswith('IO '))
        assert len(set(x.split()[1] for x in boxes)) == 10058
        assert len(boxes) == 10146 and 'PORTS 10058\n' in raw
        srams = {}
        for line in raw.splitlines():
            if not line.startswith('SRAM '):
                continue
            tag, key, kind, orient, *bb = line.split()
            srams[key.replace('\\','')] = (kind,orient,*map(int,bb))
        assert len(srams)==24
        return boxes,srams
    pins, mac = shapes(before)
    check, trial = shapes(after)
    assert pins == check and mac.keys() == trial.keys()
    updated = {k:(mac[k],trial[k]) for k in mac if mac[k]!=trial[k]}
    expected = {f'u_hw.ram.u_m.m.col[{n}].u_ram':dx for n,dx in [(14,432),(15,4320)]}
    assert expected.keys()==updated.keys()
    for k,(a,b) in updated.items():
        delta = expected[k]
        assert b == (a[0],a[1],a[2]-delta,a[3],a[4]-delta,a[5])
    clearance=[243648-max(u[4] for u in m.values()) for m in (mac,trial)]
    assert clearance==[2592,6912]
    return dict(external_terminals=10058, rectangles=10146, same_shapes=True, macros_changed=updated, macros_unchanged=22, clearance_nm=clearance)


def hpwl(t):
    result=Counter()
    for row in t.splitlines():
        if not row.startswith('WIRE '):continue
        east,mac,dx,dy=map(int,row.split()[1:])
        for k,on in [('all',True),('east_io',east),('macro',mac)]:
            if on:
                result[k+'_nets']+=1
                result[k+'_um']+=dx+dy
    for k in result:
        if k.endswith('_um'):result[k]/=1000
    assert result['all_nets']>10058
    return result


def review(trial):
    start=json.loads((dest/'inputs.json').read_text())
    assert sha(trial/placement)==start['placement_sha256'][1]
    before=gzip.open(base/'stagger.tsv.gz','rt').read()
    def verify(name):
        for record in (trial/(name+'.ok')).read_text().splitlines():
            digest,path=record.split('  ',1)
            assert sha(Path(path))==digest
        raw=(trial/(name+'.log')).read_text()
        assert 'finished 0 peak' in raw and '[ERROR' not in raw
        return raw
    def supply(tag):
        raw=verify(tag)
        assert 'PAIR_OK 10058 24 2' in raw
        assert all(f'All shapes on net {n} are connected.' in raw for n in ('VDD','VSS'))
        m5=re.findall(r'^CHANNEL_M5 (VDD|VSS) 1 \{(\d+) (\d+) (\d+) (\d+)\}',raw,re.M)
        assert len(m5)==2
        data=(trial/(tag+'.tsv')).read_text()
        geo=compare_ports(before,data)
        geo.update(m5_shapes_nm={k:list(map(int,b)) for k,*b in m5}, power_grid_connected=True)
        (dest/(tag+'.tsv.gz')).write_bytes(gzip.compress(data.encode(),mtime=0))
        shutil.copyfile(trial/(tag+'.log'),dest/(tag+'.log'))
        return geo
    verify('floorplan')
    geo=supply('shape')
    report=dict(floorplan=geo, floorplan_db_sha256=sha(trial/stage/'2_floorplan.odb'))
    if (trial/'clock.ok').is_file():
        verify('place')
        verify('cts')
        data=verify('clock')
        assert 'PLACEMENT_OK\n' in data and '\nDONE\n' in data
        assert compare_ports(before,data)['macros_changed']==geo['macros_changed']
        (dest/'clock.tsv.gz').write_bytes(gzip.compress(data.encode(),mtime=0))
        rp=trial/'reports/asap7/npu_hbm_end/base/4_cts_final.rpt'
        shutil.copyfile(rp,dest/rp.name)
        text=rp.read_text()
        checks={k:int(v) for k,v in re.findall(r'^(max slew|max cap|max fanout|setup|hold) violation count (\d+)',text,re.M)}
        assert len(checks)==5
        values=hpwl(data)
        ref=hpwl(before)
        report['cts']=dict(setup_ps=float(re.search(r'^worst slack max ([-\d.]+)',text,re.M)[1]),
            checks=checks,placement_pass=True,hpwl_um=values,stagger_hpwl_um=ref,
            odb_sha256=sha(trial/stage/'4_cts.odb'),sdc_sha256=sha(trial/stage/'4_cts.sdc'))
    if (trial/'grid.ok').is_file():
        from global_summary import cugr,locations
        raw=verify('grt')
        info=supply('grid')
        assert report['cts']['placement_pass'] and info['same_shapes']
        reports=trial/'reports/asap7/npu_hbm_end/base'
        lines=(reports/'5_global_route.rpt').read_text()
        checks={k:int(v) for k,v in re.findall(r'^(max slew|max cap|setup|hold) violation count (\d+)',lines,re.M)}
        assert len(checks)==4
        blobs=cugr(raw)
        assert len(blobs)>=2
        for name in ['congestion','congestion_post_repair_design','congestion_post_repair_timing']:
            f=reports/(name+'.rpt')
            (dest/('two-'+f.name+'.gz')).write_bytes(gzip.compress(f.read_bytes(),mtime=0))
        shutil.copyfile(reports/'5_global_route.rpt',dest/'5_global_route.rpt')
        report['grt']=dict(initial=blobs[0],after_repair=blobs[-1],post_repair_markers=locations('pair/two'),
            setup_ps=float(re.search(r'^worst slack max ([-\d.]+)',lines,re.M)[1]),checks=checks,
            geometry=info,odb_sha256=sha(trial/stage/'5_1_grt.odb'))
    (dest/'review.json').write_text(json.dumps(report,indent=2)+'\n')
    print('Verified',list(report),geo['external_terminals'],geo['rectangles'],geo['clearance_nm'])
    if 'cts' in report:print('CTS',report['cts']['setup_ps'],report['cts']['checks'])
    if 'grt' in report:print('CUGR',report['grt']['after_repair']['total'],report['grt']['post_repair_markers']['east_4um'])


if __name__=='__main__':
    review(Path(sys.argv[1]))
