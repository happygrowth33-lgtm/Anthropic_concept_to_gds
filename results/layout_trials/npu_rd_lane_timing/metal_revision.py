"""Check the revised M6 gap trial against the M7 baseline. Preserve missing checks as missing."""
from pathlib import Path
import gzip
import hashlib
import json
import re
import shutil
import sys
from metal_audit import timing, load, sha


def gather(original, trial, timing1):
    out = Path(__file__).resolve().parent/'measured'
    dest = out/'spacing'
    audit = load(out/'metal_audit.json')
    metal = load(dest/'metal.json')
    geom = load(dest/'geometry.json')
    route = load(dest/'shifted/report.json')
    ctrl = load(dest/'control/report.json')
    initial = load(dest/'series/report.json')
    cx,sides = (load(dest/f'{name}.json') for name in ['connect','sides'])
    assert sha(trial/'6_final.gds')==geom['sha256']['shifted']
    assert sha(trial/'6_final.def')==metal['trial_def']==load(dest/'comparison.json')['trial_def']
    assert sha(trial/'6_final.spef')==metal['trial_spef']
    assert sha(trial/'6_final.odb')==route['odb_sha256']
    assert geom['sha256']['series']==audit['gds_sha256']==sha(original/'6_final.gds')
    assert geom['control_geometry_equal'] and geom['other_records_identical']
    assert cx['clean'] and not cx['faults'] and cx['nets']==36275 and cx['pins']==385219
    assert cx['vias_without_metal']==0 and cx['pieces_vdd']==cx['pieces_vss']==1
    assert cx['of_them_without_a_wire']==0 and cx['supply_shapes_of_macros']==8
    assert cx['macros']['ram2p_4096x128']['layout']=='outline only'
    assert sides['wrong']==0 and sides['pins']==1509
    assert ctrl['checked_markers']==2 and initial['checked_markers']==153
    indices=['15','20','31','37']
    assert all(route['per_stripe'][i]==0 for i in indices)
    base = Path('results/asap7/npu_rd_lane/base')
    hashes = {}
    for fname,key in [('1_1_yosys_canonicalize.rtlil','rtlil_sha256'),('1_2_yosys.v','synthesis_sha256'),
                      ('6_final.v','routed_netlist_sha256'),('npu_rd_lane.lef','lef_sha256')]:
        hashes[fname]=sha(timing1/base/fname)
        assert hashes[fname]==audit[key]
    for fname in ['6_final.v','6_final.sdc']:
        assert sha(timing1/base/fname)==sha(original/'sta'/base/fname)==sha(trial/'sta'/base/fname)
    for name,digest in load(timing1/'sources.json').items():
        assert sha(Path(name))==digest==sha(timing1/'src'/name)
    for key in ['lec','rtl']:
        proof=load(original/'check'/f"{key}.json")
        assert proof==load(out/f"metal_{key}.json")
        assert proof['equal'] and all(x['found'] for x in proof['faults']) and len(proof['faults'])==2
    fields=['setup_reg_ps','hold_reg_wns_ps','setup_pins_rule_ps','setup_in_ps','setup_out_ps',
            'slew_violations','cap_violations','fanout_violations','clock_slew_at_macros_ps',
            'strict_setup_reg_ps','strict_hold_reg_ps','fmax_pins_mhz','power_idle_mw']
    corners={}
    for c in ['TT','SS','FF']:
        log = dest/('metal_'+c+'.log')
        if not log.is_file():
            continue
        text=log.read_text()
        assert re.search(r"^finished 0 peak MiB ",text,re.M) and "[ERROR" not in text
        assert sha(log)==sha(trial/'sta'/f'signoff_{c}.txt')
        values=timing(text,c)
        assert values['check_ps']==1000
        corners[c]={k:values[k] for k in fields}
        corners[c]['power_activity_warning']="STA-2402" in text
    details = dict(gds_sha256=geom["sha256"]["shifted"],def_sha256=metal['trial_def'],
                   spef_sha256=metal['trial_spef'],odb_sha256=route['odb_sha256'],timing_1000ps=corners,
                   existing_proofs=dict(identical_inputs=hashes,
                   scope="Same RTL, synthesis, routed netlist and constraints. Fresh GDS connectivity and timing extraction.",
                   lec=audit['checks']['lec'],rtl=audit['checks']['rtl'],directed_tests=audit['tests']),
                   inspected_ends=[initial['checked_markers'],ctrl['checked_markers'],0],
                   coverage=route["checked_stripes"],total=route['total_stripes'],checked_markers=route['checked_markers'],
                   route_drc=route['route_drc'],full_gds=None,drop_mv=None,gate_file_match=None)
    if (dest/'metal_full_drc.json').is_file():
        d=load(dest/'metal_full_drc.json')
        assert d==load(trial/'check/drc.json') and d['rules_checked']==266 and d['windows']==170
        details['full_gds']={k:sum(v.values()) for k,v in d['origin'].items()}
    if (dest/'metal_drop.json').is_file():
        d=load(dest/'metal_drop.json')
        assert d==load(trial/'check/drop.json') and d['clock_ps']==1000
        details['drop_mv']={rail:d[rail]['worst_mv'] for rail in ['VDD','VSS']}
    if (trial/'review/images.sha256').is_file():
        def gate(root):
            with gzip.open(root/'review/gates/npu_rd_lane_gl.v.gz') as f:
                return hashlib.file_digest(f,'sha256').hexdigest()
        details['gate_file_match']=gate(trial)==gate(trial.parent)
        assert details['gate_file_match']
    (dest/'summary.json').write_text(json.dumps(details,indent=2)+'\n')
    print('R2',details['coverage'],details['checked_markers'],list(corners),details['gate_file_match'])


if __name__=='__main__':
    gather(*map(Path,sys.argv[1:]))
