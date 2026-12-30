"""Match extracted timing, path-by-path reports and asynchronous checks."""
import argparse
import json
import re
from pathlib import Path


def check(run, path):
    metrics={}
    for corner in ['TT','SS','FF']:
        raw=(run/('signoff_'+corner+'.txt')).read_text()
        rows=dict(re.findall(r'^SIGNOFF asap7 npu_spine '+corner+r' (\S+) (\S+)',raw,re.M))
        keep=('setup_wns_ps','hold_wns_ps','strict_setup_wns_ps','strict_hold_wns_ps','out_edges_over_100_ps',
              'out_edge_worst_ps','slew_violations','cap_violations','fanout_violations')
        result={k:float(rows[k]) for k in keep}
        hold=(path/('hold_'+corner+'.txt')).read_text()
        assert hold.strip().endswith('DONE_STRICT '+corner)
        paths={k:float(v) for k,v in re.findall(r'^HOLD_PATH (\S+) (\S+)',hold,re.M)}
        assert set(paths)=={'strict_in','strict_out','strict_internal'}
        assert min(paths.values())==result['strict_hold_wns_ps']
        result['strict_hold_by_group_ps']=paths
        report=(path/('async_'+corner+'.txt')).read_text()
        assert report.strip().endswith('ASYNC_DONE '+corner) and '(VIOLATED)' not in report
        assert report.count('recovery check against')==report.count('removal check against')==2
        for check,count in [('recovery',1),('removal',1),('min_pulse_width',4)]:
            part=report.split('CHECK '+check+'\n')[1].split('CHECK ')[0]
            vals=[float(v) for v in re.findall(r'(-?\d+\.\d+) \(MET\)',part)]
            assert len(vals)==count and min(vals)>0
            result['strict_'+check+'_ps']=min(vals)
        assert abs(result['strict_removal_ps']-paths['strict_in'])<=0.051
        assert all(result[k]>0 for k in keep[:4])
        metrics[corner]=result
    assert json.loads((path/'route.json').read_text())['detailedroute__route__drc_errors']==0
    assert (path/'gds_readback.txt').read_text().startswith('GDS_KLAYOUT_OK')
    summary=dict(run=run.name,corner_ps=metrics,route_drc=0,tt_span_model_ps=json.loads(
        (path/'comparison.json').read_text())['trial']['estimated_TT_span_ps'],
        remaining='Re-measure the child clocks and loads after routing. No separate min_period row was reported.')
    checks=path/'checks'
    def read(name):
        return json.loads((checks/(name+'.json')).read_text())
    rail=read('drop')
    audit=read('map_audit')
    assert round(sum(rail[x]['worst_mv'] for x in ['VDD','VSS']),2)==audit['summed_drop_mv']
    assert audit['summed_drop_mv']<=audit['limit_mv']==35 and not rail['macros_without_power']
    summary['power_drop_mV']=audit['summed_drop_mv']
    summary['supply_margin_mV']=audit['margin_mv']
    geom=read('connect')
    assert geom['clean'] and geom['pieces_vdd']==geom['pieces_vss']==1 and not geom['faults']
    assert read('sides')['wrong']==0 and read('sides')['pins']==geom['ports']
    summary['connected_nets']=geom['nets']
    for proof in ['rtl','lec']:
        result=read(proof)
        assert result['equal'] and result['faults'] and all(x['found'] for x in result['faults'])
    inherited=json.loads((path/'synthesis_lineage.json').read_text())
    assert inherited['run']==run.name and inherited['source_read']['equal']
    summary['read_test_inherited_from']=inherited['source_run']
    if (checks/'drc.json').is_file():
        drc=read('drc')
        assert drc['top']=='npu_spine' and sum(sum(x.values()) for x in drc['origin'].values())==drc['violations']
        summary['gds_markers']=drc['origin']
        summary['rules_checked']=drc['rules_checked']
    else:
        summary['remaining']='Full GDS rule check. '+summary['remaining']
    (path/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    for c,r in metrics.items():
        print(c,*[r[k] for k in ['strict_setup_wns_ps','strict_hold_wns_ps','strict_recovery_ps','strict_removal_ps','strict_min_pulse_width_ps']])


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('run',type=Path)
    ap.add_argument('--path',type=Path,default=Path(__file__).resolve().parent/'rst3')
    args=ap.parse_args()
    check(args.run,args.path)
