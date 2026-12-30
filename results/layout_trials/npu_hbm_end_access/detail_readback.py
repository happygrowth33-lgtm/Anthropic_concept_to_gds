"""Reconcile the final two-bank routing database with OpenROAD's reports."""
from pathlib import Path
from hashlib import file_digest
import sys,gzip,re,json,csv,io
from east_detail import atomic,out,collect

def sha(p):
    with p.open('rb') as f:return file_digest(f,'sha256').hexdigest()

def check(path):
    lines=path.read_text().splitlines()
    assert lines
    for line in lines:
        h,p=line.split('  ',1)
        item=Path(p)
        if path.name=='stream.ok' and not item.is_file() and item.name=='npu_hbm_end-pair-trial.gds.gz':
            item=path.parent/'prepins'/item.name
        assert sha(item)==h,p

def verify_sta(folder,corner,scope):
    check(folder/(corner+'.ok'))
    check(folder/(corner+'.inputs'))
    path=folder/(corner+'.log')
    txt=path.read_text()
    assert '[ERROR' not in txt and 'finished 0 peak' in txt
    assert 'FINAL_PAIR 24' in txt and 'PAIR_CORNER_DONE '+corner in txt
    vals=re.findall(r'^SIGNOFF asap7 npu_hbm_end '+corner+r' (\S+) ([-.\d]+)$',txt,re.M)
    d={k:float(v) if '.' in v else int(v) for k,v in vals}
    assert len(d)==len(vals) and d['check_ps']==1000
    assert all(k in d for k in ('setup_in_ps','setup_out_ps','setup_reg_ps','hold_reg_wns_ps',
        'setup_pins_rule_ps','setup_wns_ps','hold_wns_ps','slew_violations','cap_violations','clock_slew_at_macros_ps'))
    for kind in ['min','max']:
        bad=int(re.search(r'^NEG_TOTAL '+kind+r' (\d+)$',txt,re.M)[1])
        assert len(re.findall(r'^NEG '+kind+r' ',txt,re.M))==bad
        d[kind+'_negative_internal']=bad
    d['io_direction_warnings']='STA-0440' in txt
    if scope=='directed':
        assert 'DIRECTED_IO_OK 2048 2048 328 136 4 1' in txt and not d['io_direction_warnings']
    d['sha256']=sha(path)
    atomic(out/(scope+'_'+corner+'.log.gz'),gzip.compress(txt.encode(),mtime=0))
    return d

def write_table(dest,report):
    buf=io.StringIO()
    table=csv.writer(buf,lineterminator='\n')
    table.writerow(['코너','주기 (ps)','자체 전체 셋업 (ps)','자체 전체 홀드 (ps)','내부 셋업 (ps)','내부 홀드 (ps)',
                    '공통 핀 셋업 (ps)','내부 셋업 위반 (개)','내부 홀드 위반 (개)','전이 위반 (개)','부하 위반 (개)',
                    '매크로 클록 전이 (ps)','포트 방향 필터 적용 후 수치 일치','승인'])
    for c,m in report['corners'].items():
        table.writerow([c,m['check_ps'],m['setup_wns_ps'],m['hold_wns_ps'],m['setup_reg_ps'],m['hold_reg_wns_ps'],
                        m['setup_pins_rule_ps'],m['max_negative_internal'],m['min_negative_internal'],m['slew_violations'],
                        m['cap_violations'],m['clock_slew_at_macros_ps'],'일치' if c in report.get('direction_check',{}) else '미확인','미승인'])
    atomic(dest,buf.getvalue().encode('utf-8-sig'))

def export(src,dst,work=None,table=None):
    check(src/'detail.ok')
    check(src/'grid.ok')
    check(src/'grt.ok')
    file=Path('asap7/npu_hbm_end/base')
    db=src/'results'/file
    rpt=src/'reports'/file
    read=src/'logs'/file/'5_2_route.json'
    stats=json.loads(read.read_text())
    raw=(src/'detail.log').read_text()
    assert '[ERROR' not in raw and 'finished 0 peak' in raw
    assert 'Found 0 net violations.' in raw and 'Found 0 pin violations.' in raw
    assert not (rpt/'5_route_drc.rpt').stat().st_size and not (rpt/'drt_antennas.log').stat().st_size
    records,_=collect(raw)
    assert records==json.loads((out/'drt_rounds.json').read_text())['iterations']
    skips=sorted(set(range(54))-{z['index'] for z in records})
    assert skips==[36,47,48]
    for z in records:
        assert stats['detailedroute__route__drc_errors__iter:'+str(z['index'])]==z['completed']
    last=records[-1]
    assert last['index']==53 and last['pass_number']==54 and last['completed']==0
    assert last['wire_um']==stats['detailedroute__route__wirelength']
    assert last['vias']==stats['detailedroute__route__vias']
    for name in ['route__drc_errors','antenna__violating__nets','antenna__violating__pins','flow__errors__count']:
        assert stats['detailedroute__'+name]==0
    report=dict(block='npu_hbm_end',version='pair',approved=False,pass_number=54,iterations=len(records),
                skipped_indices=skips,detailed_route_violations=0,antenna_nets=0,antenna_pins=0,
                routed_um=last['wire_um'],vias=last['vias'],last_pass=last,
                stage_seconds=int(re.search(r'^5_2_route\s+.odb\s+(\d+)',raw,re.M)[1]),
                detailed_route_seconds=float(re.search(r'\[INFO DRT-0501\] Runtime: ([\d.]+)s',raw)[1]),
                warnings=stats['detailedroute__flow__warnings__count'],placement_checked=False,
                extracted=False,streamed=False,abstract_srams=True,
                digest={p.name:sha(p) for p in [db/'5_2_route.odb',db/'5_2_route.sdc',rpt/'5_route_drc.rpt',
                        rpt/'drt_antennas.log',read,src/'detail.log']})
    for p in [read,src/'detail.log',rpt/'5_route_drc.rpt',rpt/'drt_antennas.log']:
        atomic(out/(p.name+'.gz'),gzip.compress(p.read_bytes(),mtime=0))
    if (dst/'complete').is_file():
        check(dst/'complete')
        check(dst/'inputs')
        log=(dst/'read.log').read_text()
        assert '[ERROR' not in log and 'PAIR_OK 10058 24 2' in log and 'finished 0 peak' in log
        assert 'PAIR_WIRES_READ_BACK' in log and 'PAIR_GAP_DONE' in log
        for net in ['VDD','VSS']:assert f'All shapes on net {net} are connected.' in log
        assert sorted((src/'grid.tsv').read_text().splitlines())==sorted((dst/'grid.tsv').read_text().splitlines())
        assert sorted((dst/'gap.tsv').read_text().splitlines())==sorted((out/'supply.tsv').read_text().splitlines())
        route=dst/'route.def'
        text=route.read_text()
        assert 'DESIGN npu_hbm_end ;' in text and 'UNITS DISTANCE MICRONS 1000 ;' in text
        gap=json.loads((out/'clock_gap.json').read_text())
        start=text.index('    - '+gap['clock']+' ',text.index('\nNETS '))
        record=text[start:text.index(';',start)+1]
        assert '+ NONDEFAULTRULE '+gap['rule'] in record
        terminals=sorted([list(x) for x in re.findall(r'\( (\S+) ([AY]) \)',record)])
        assert terminals==sorted(gap['terminals'])
        assert 'NEW M2 ( 173385 32481 ) ( 173817 * )' in record
        for x in (173385,173817):
            assert f'NEW M3 ( {x} 32460 ) VIA34' in record
            assert f'NEW M2 ( {x} 32481 ) VIA23' in record
        report['clock_detour_m2_nm']=173817-173385
        report.update(placement_checked=True,same_external_terminals=10058,srams=24,
                      sram_moves=2,power_connected=True,complete_wiring=True)
        for p in [route,dst/'grid.tsv',dst/'read.log',dst/'gap.tsv']:report['digest'][p.name]=sha(p)
        atomic(out/'readback.log.gz',gzip.compress(log.encode(),mtime=0))
        atomic(out/'final_clock.def.txt',(record+'\n').encode())
        atomic(out/'final_grid.tsv.gz',gzip.compress((dst/'grid.tsv').read_bytes(),mtime=0))
    if work:
        final=work/'work/results'/file
        for phase in ('fill','rcx','gds'):
            if not (work/(phase+'.ok')).is_file():break
            check(work/(phase+'.ok'))
            log=(work/(phase+'.log')).read_text()
            assert '[ERROR' not in log and 'finished 0 peak' in log
            atomic(out/('post_'+phase+'.log.gz'),gzip.compress(log.encode(),mtime=0))
            if phase=='fill':
                report['filled']=True
                report['filler_instances']=int(re.search(r'Placed (\d+) filler instances',log)[1])
                assert report['filler_instances']==38888
                report['digest']['6_1_fill.odb']=sha(final/'6_1_fill.odb')
            if phase=='rcx':
                report['extracted']=True
                for ext in ('v','def','sdc','spef','odb'):
                    name='6_final.'+ext
                    report['digest'][name]=sha(final/name)
                report['extracted_nets']=int(re.search(r'Extract (\d+) nets',log)[1])
            if phase=='gds':
                report['streamed']=True
                report['digest']['6_final.gds']=sha(final/'6_final.gds')
        if (work/'stream.ok').is_file():
            check(work/'stream.ok')
            check(work/'stream.inputs')
            path=Path((work/'stream.ok').read_text().splitlines()[0].split('  ',1)[1])
            if not path.is_file():path=work/'prepins'/path.name
            with gzip.open(path,'rb') as f:
                assert file_digest(f,'sha256').hexdigest()==report['digest']['6_final.gds']
            report['digest'][path.name]=sha(path)
            geometry=json.loads((work/'geometry.json').read_text())
            assert geometry['top']==report['block'] and geometry['srams']==report['srams']==24
            assert geometry['mirrored']==4 and geometry['gds_components']==geometry['def_components']==65916
            assert geometry['gds_via_references']==geometry['def_via_references']==327510
            assert geometry['bbox_um']==[0,0,243.648,64.8]
            report.update(stream_checked=True,gds_instances=geometry['gds_components'],via_references=geometry['gds_via_references'])
            atomic(out/'geometry.json',(work/'geometry.json').read_bytes())
            atomic(out/'geometry.log.gz',gzip.compress((work/'geometry.log').read_bytes(),mtime=0))
        checked=work/'verified'
        if (checked/'connect.ok').is_file():
            for item in ['pins.inputs','pins.ok','drawn.ok','connect.ok','geometry.ok','gap.ok']:
                check(checked/item)
            check(work/'physical/abstract.ok')
            check(work/'physical/sides.ok')
            before=json.loads((work/'physical/connect.json').read_text())
            assert not before['clean'] and before['faults']==dict(pins_of_lef_without_drawn_metal=10056,ports_without_metal=2615)
            pins=json.loads((out/'pin_windows.json').read_text())
            assert pins['wrong']==0 and pins['windows']==18 and pins['pins']==10056
            assert sha(work/'physical/npu_hbm_end.lef')==pins['digests']['npu_hbm_end.lef']
            assert pins['by_side']==json.loads((work/'physical/sides.json').read_text())['by_side']
            assert 'pins drawn as metal: 10146, elements that stood there twice: 344' in (checked/'pins1.log').read_text()
            assert 'pins drawn as metal: 0, elements that stood there twice: 0' in (checked/'pins2.log').read_text()
            assert '0 without complete metal' in (checked/'gap.log').read_text()
            assert json.loads((checked/'geometry.json').read_text())==geometry
            wiring=json.loads((checked/'connect.json').read_text())
            assert wiring['clean'] and not wiring['faults'] and not wiring['vias_without_metal']
            assert wiring['pieces_vdd']==wiring['pieces_vss']==1 and wiring['of_them_without_a_wire']==0
            assert (wiring['nets'],wiring['pins'],wiring['ports'],wiring['own_pins_in_lef'])==(29280,197740,10056,10146)
            assert sum(m['placed'] for m in wiring['macros'].values())==24
            assert all(m['layout']=='outline only' for m in wiring['macros'].values())
            zipped=Path((checked/'pins.ok').read_text().splitlines()[-1].split('  ',1)[1])
            drawn=(checked/'drawn.ok').read_text().split('  ',1)[0]
            with gzip.open(zipped,'rb') as f:assert file_digest(f,'sha256').hexdigest()==drawn
            hashes=report['digest']
            report['prepins']={'raw':hashes.pop('6_final.gds'),'compressed':hashes.pop(path.name),
                               'status':'Incomplete pin metal in pre-finish merge. Do not use.', 'faults':before['faults']}
            hashes['6_final.gds']=drawn
            hashes[zipped.name]=sha(zipped)
            hashes['npu_hbm_end.lef']=pins['digests']['npu_hbm_end.lef']
            report['connectivity']=dict(nets=wiring['nets'],pins=wiring['pins'],port_shapes=10146,
                    layout=wiring['layout'],clean=True,windows=18,ports_checked=10056)
            atomic(out/'connect_before_pins.json',(work/'physical/connect.json').read_bytes())
            for name in ['pins1.log','pins2.log','connect.json','gap.log','geometry.json']:
                atomic(out/name,(checked/name).read_bytes())
            for name in ['geometry.log','connect.log']:
                atomic(out/(name+'.gz'),gzip.compress((checked/name).read_bytes(),mtime=0))
        for c in ['TT','FF','SS']:
            if not (work/'sta'/(c+'.ok')).is_file():continue
            d=verify_sta(work/'sta',c,'final')
            report.setdefault('corners',{})[c]=d
            if (work/'directed'/(c+'.ok')).is_file():
                alt=verify_sta(work/'directed',c,'directed')
                assert d['io_direction_warnings']
                metrics=lambda m:{k:v for k,v in m.items() if k not in ('sha256','io_direction_warnings')}
                assert metrics(alt)==metrics(d),(c,metrics(alt),metrics(d))
                report.setdefault('direction_check',{})[c]=dict(matches=True,sha256=alt['sha256'])
        if table and report.get('corners'):write_table(table,report)
    atomic(out/'final_route.json',(json.dumps(report,indent=2)+'\n').encode())
    print('ROUTE_CHECK',report['pass_number'],report['detailed_route_violations'],report['stage_seconds'],
          report['placement_checked'],report['extracted'],report['streamed'])
if __name__=='__main__':export(*map(Path,sys.argv[1:]))
