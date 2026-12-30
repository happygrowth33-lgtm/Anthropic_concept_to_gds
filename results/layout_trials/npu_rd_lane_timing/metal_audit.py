"""Audit experiment provenance, completed checks and available timing reports without issuing a judgement."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

out = Path(__file__).resolve().parent / "measured"


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def load(path):
    return json.loads(path.read_text())


def timing(text, corner):
    fields = {}
    for key, val in re.findall(rf"^SIGNOFF asap7 npu_rd_lane {corner} (\w+) ([-.0-9]+)$", text, re.M):
        assert key not in fields
        fields[key] = float(val)
    return fields


def audit(reference, job, experiment):
    rel = Path("results/asap7/npu_rd_lane/base")
    base = job / rel
    assert (job / 'sources.json').read_bytes() == (reference / 'sources.json').read_bytes()
    rtl = load(job / "sources.json")
    assert rtl and all(sha(Path(name)) == h == sha(job / 'src' / name) for name, h in rtl.items())
    canonical = "1_1_yosys_canonicalize.rtlil"
    synth = "1_2_yosys.v"
    for name in (canonical, synth):
        assert sha(reference / rel / name) == sha(base / name)
    source = sha(base / canonical)
    read = load(reference.with_name(reference.name + ".read") / "read.json")
    assert read['read'][reference.name] == source[:12] and read['equal'] is True
    assert read['tests'] == read['passed'] and not read['skipped'] and not read['failed']
    assert not read['differences'] and not read['random']['differences'] and not read['x_read_at']
    trial = load(out / 'metal.json')
    markers = load(out / 'metal_drc.json')
    assert sha(experiment / '6_final.spef') == trial['trial_spef']
    assert sha(experiment / '6_final.def') == trial['trial_def']
    assert sha(experiment / '6_final.gds') == markers['after']
    assert sha(base / '6_final.v') == sha(experiment / 'sta' / rel / '6_final.v')
    assert sha(base / 'npu_rd_lane.lef') == sha(experiment / 'models/npu_rd_lane.lef')
    assert sum(markers[k]['windows'] for k in ['gate','data']) == 9
    assert all(not markers[k]['added'] and markers[k]['rules']==266 for k in ['gate','data'])
    removed = Counter(x[1] for k in ['gate','data'] for x in markers[k]['removed'])
    assert removed == {'M4.S.5':14}
    results = dict(source_job=job.name, reused_read_job=reference.name+'.read',
                   rtl_files_verified=len(rtl), rtlil_sha256=source, tests=read['passed'],
                   directed_clocks=read['clocks'], random_clocks=read['random']['clocks'],
                   simulation_mismatches=0, synthesis_sha256=sha(base / synth),
                   routed_netlist_sha256=sha(base/'6_final.v'), gds_sha256=markers['after'],
                   lef_sha256=sha(base/'npu_rd_lane.lef'), spef_sha256=trial['trial_spef'],
                   timing={}, checks={}, local_removed=dict(removed), local_added={},
                   scope="Experimental M7 stream. Reused read comparison covers the matching RTLIL only. "
                         "Partial timing logs are labelled. This summary does not grant layout acceptance.")
    for c in ('TT','FF','SS'):
        file = experiment / 'sta' / ('signoff_'+c+'.txt')
        if not file.is_file():
            continue
        text = file.read_text(errors='replace')
        f = timing(text,c)
        if 'slew_violations' not in f:
            continue
        assert f['check_ps'] == 1000
        groups = ['setup_reg_ps', 'hold_reg_wns_ps', 'setup_in_ps', 'setup_out_ps', 'slew_violations',
                  'cap_violations', 'fanout_violations', 'setup_pins_rule_ps', 'fmax_mhz',
                  'clock_slew_at_macros_ps','out_edge_worst_ps','strict_setup_reg_ps',
                  'strict_hold_reg_ps', 'power_busy_mw','power_idle_mw']
        prev = timing((reference / ('signoff_'+c+'.txt')).read_text(), c)
        results['timing'][c] = dict(complete=(out/('metal_'+c+'.log')).exists(),
                                    power_propagation_warning='STA-2402' in text,
                                    tree_midpoint_ps=round((f['tree_min_ps'] + f['tree_max_ps'])/2,1),
                                    measured={k:{'original':prev.get(k),'trial':f[k]} for k in groups if k in f})
    for check in ('sides','lec','connect','rtl','full_drc','drop'):
        file = out/('metal_'+check+'.json')
        if not file.exists():
            continue
        r = load(file)
        keys = ('wrong','clean','equal','faults','compared_functions','pins','nets','ports','instances',
                'pieces_vdd','pieces_vss','macros','of_them_without_a_wire','rules_checked','windows','wires',
                'supply_shapes_of_macros','vias_without_metal','origin','violations')
        if check in ('lec','rtl'):
            results['checks'][check] = dict(equal=r['equal'], compared_functions=r['compared_functions'],
                                            detected=sum(x['found'] for x in r['faults']),injected=len(r['faults']))
        elif check=='drop':
            results['checks'][check] = {s:r[s]['worst_mv'] for s in ('VDD','VSS')}
        else:
            results['checks'][check] = {k:r[k] for k in keys if k in r}
    target=out / 'metal_audit.json'
    target.write_text(json.dumps(results,indent=2)+'\n')
    print('checks', list(results['checks']), 'timing', list(results['timing']), 'source', source[:12])


if __name__ == '__main__':
    audit(*map(Path,sys.argv[1:]))
