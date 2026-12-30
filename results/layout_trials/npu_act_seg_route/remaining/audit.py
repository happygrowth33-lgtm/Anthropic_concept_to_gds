"""Verify exact set coverage, unique slots and TT screening for recovered sites."""
from collections import Counter,defaultdict
from pathlib import Path
import csv,sys,re,json,gzip
root=Path(__file__).resolve().parent
def estimate(cells,truth):
    file=root/('estimate-%d.log.gz'%cells)
    if not file.exists():return None
    raw=gzip.open(file,'rt').read()
    assert ('MODEL placement TT cells=%d'%cells) in raw and raw.rstrip().endswith('ESTIMATE_DONE %d'%cells)
    slew=raw.split('max slew\n')[-1].split('max capacitance\n')[0] if 'max slew\n' in raw else ''
    viol={pin:float(value) for pin,value in re.findall(r'^\s*(\S+)\s+320\.0\s+([0-9.]+)\s+-[0-9.]+ \(VIOLATED\)',slew,re.M)}
    assert len(viol)==slew.count('(VIOLATED)')
    return dict(violations=len(viol),matching_original=len(truth.keys()&viol.keys()),worst_ps=max(viol.values(),default=None),
      setup_ps=float(re.search('worst slack max ([-0-9.]+)',raw)[1]),hold_ps=float(re.search('worst slack min ([-0-9.]+)',raw)[1]))
def main(tt):
    expected={v[2]:float(v[4]) for v in map(str.split,tt.read_text().splitlines()) if v[:2]==['OVER','slew']}
    prior=list(csv.reader((root.parent/'measured/expanded.tsv').open(),delimiter='\t'))
    extra=list(csv.DictReader((root/'candidate.tsv').open(),delimiter='\t'))
    uncovered=list(csv.DictReader((root/'uncovered.tsv').open(),delimiter='\t'))
    assert len(expected)==3133 and max(expected.values())==829.6 and len(prior)==2786 and len(extra)==321
    assert {v['pin'] for v in uncovered}==expected.keys()-{v[1] for v in prior}
    covered=Counter([v[1] for v in prior]+[p for v in extra for p in v['loads'].split(',')])
    assert all(n==1 for n in covered.values()) and set(covered)==set(expected)
    widths={'BUFx6f':540,'BUFx5':432,'BUFx4':378}
    byrow=defaultdict(list)
    def add(x,y,w):
        assert x%54==0 and y%270==0 and x>=0 and y>=0 and x+w<=243648 and y+270<=743040
        byrow[y].append((x,x+w))
    for row in prior:add(int(row[5]),int(row[6]),540)
    for row in extra:add(int(row['x']),int(row['y']),widths[row['master'].split('_')[0]])
    for y,seg in byrow.items():
        seg.sort()
        assert all(r<=l for (_,r),(l,_) in zip(seg,seg[1:]))
    area=sum((r-l)*270 for line in byrow.values() for l,r in line)/1e6
    detached=len(set([v[2] for v in prior]+[v['net'] for v in extra]))
    assert detached==3098 and 'COVERAGE_OK cells=3107 supplies=6214 loads=3133 reroute=6205 detached=3098 native_check=passed' in (root/'placement.log').read_text()
    info={'tt_original_slew_pins':len(expected),'mapped_exactly_once':len(covered),'without_candidate':0,
        'original_two_terminal_plans':len(prior),'new_buffers':len(extra),'total_buffers':len(prior)+len(extra),
        'shared_by_two_loads':sum(',' in v['loads'] for v in extra),'ports':sum(v['driver']=='PIN' for v in extra),
        'clock_enable_loads':sum(v['loads'].endswith('/ENA') for v in extra),
        'original_nets_detached':detached,'reroute_nets':detached+len(prior)+len(extra),
        'area_reused_from_fillers_um2':round(area,5),'additional_detour_over_12um':sum(int(v['extra_nm'])>12000 for v in extra),
        'max_origin_detour_um':max(int(v['extra_nm']) for v in extra)/1000,
        'placement_estimates':{str(n):estimate(n,expected) for n in [0,2763,3107]},
        'warning':'Coverage is a placement and wiring target count. Neither coverage nor the placement RC model measures final slew. Require detailed route, extraction, signoff and renewed power checks.'}
    assert info['shared_by_two_loads']==26 and info['clock_enable_loads']==11 and info['ports']==1
    route=(root/'guide.log').read_text()
    assert 'ECO_GROUP 6205' in route and 'GUIDED 6205' in route and 'GUIDE_READY' in route and '[ERROR' not in route
    lines=route.split('Final congestion report:')[-1]
    overflow={k:int(v) for k,v in re.findall(r'^(M[1-7]|Total)\s+.*?/\s+\d+\s+/\s+(\d+)\s*$',lines,re.M)}
    assert len(overflow)==8 and not any(overflow.values())
    signals=int(re.search(r'Routed nets: (\d+)',lines)[1])
    assert signals==6205
    info['partial_global_route']=dict(routed_nets=signals,overflow=overflow,
        wire_um=int(re.search(r'Total wirelength: (\d+)',lines)[1]),
        final_vias=int(re.search(r'Final number of vias: (\d+)',route)[1]),
        extra_iterations=len(re.findall(r'Start extra iteration \d+',route)))
    (root/'audit.json').write_text(json.dumps(info,indent=2)+'\n')
    print(info['area_reused_from_fillers_um2'],info['placement_estimates'])
if __name__=='__main__':main(Path(sys.argv[1]))
