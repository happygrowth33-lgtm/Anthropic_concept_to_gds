"""Audit a fresh export of the five-bit GRT DB against its parent and strip LEF.
Run without -O. The original placement is the reference for incremental checks.
"""
import hashlib
import json
import re
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audit_pins import read_child, read_lef, UNUSED

SINK = {5: '_31281_', 6: '_31278_', 7: '_49815_'}
DRIVER = {5: '_31118_', 6: '_31112_', 7: '_49744_'}
TIE = 'TIELOx1_ASAP7_75t_R'
BITS = tuple(SINK)
NAMES = {f'mac_tag_tie_{k}' for k in BITS}
HIDDEN = {f'{bus}[{k}]': f'mac_hidden_{bus}_{k}' for bus in ('y_tag', 'seg_tag') for k in BITS}


def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def project_sdc(source, dest):
    lines = source.read_text().splitlines(keepends=True)
    result, skip = [], Counter()
    for line in lines:
        match = re.search(r'\[get_ports \{((?:seg|y)_tag\[[5-7]\])\}\]\s*$', line)
        if match:
            skip[match[1], line.split()[0]] += 1
        else:
            result.append(line)
    expected = Counter((p, cmd) for p in UNUSED for cmd in (
        ('set_input_transition', 'set_input_delay') if p.startswith('seg_') else ('set_output_delay',)))
    assert skip == expected and len(expected) == 9
    projected = ''.join(result)
    assert all(p not in projected for p in UNUSED)
    assert source.resolve() != dest.resolve()
    dest.write_text(projected)
    return dict(retired=skip.total(), retained_lines=len(result), sha256=digest(dest))


def entries(path, sep=None):
    out = {}
    with path.open() as f:
        for row in f:
            name, *v = row.rstrip('\n').split(sep)
            assert name not in out, name
            out[name] = v
    return out


def check_cells(base, trial):
    assert digest(base/'rows.tsv') == digest(trial/'rows.tsv')
    rows = entries(base/'rows.tsv')
    old, new = (entries(d/'cells.tsv') for d in (base, trial))
    assert len(old) == 56126 and set(new)-set(old) == NAMES
    assert all(new[k] == v for k, v in old.items())
    assert sum(v[0] == 'pe_group_fp4' for v in old.values()) == 4
    for n in sorted(NAMES):
        master, a, b, c, d, orient, status = new[n]
        x, y, x1, y1 = map(int, (a,b,c,d))
        assert (master, x1-x, y1-y, status) == (TIE, 162, 270, 'LOCKED')
        assert len([1 for o, r, rot, sites, pitch in rows.values()
                    if b == r and rot == orient and int(pitch) == 54
                    and int(o) <= x and x1 <= int(o)+int(sites)*54 and (x-int(o))%54 == 0]) == 1
        for key, vals in new.items():
            if key != n:
                l, m, h, t = map(int, vals[1:5])
                assert l >= x1 or m >= y1 or h <= x or t <= y, (n, key)
    return dict(unchanged=len(old), macros=4, new_ties=len(NAMES), total=len(new),
                rows_unchanged=len(rows), incremental_overlaps=0, incremental_off_row=0)


def check_connectivity(base, trial):
    old, new = (entries(d/'nets.tsv', '\t') for d in (base, trial))
    assert len(old) == len(new) == 50251 and set(old)-set(new) == UNUSED
    assert set(new)-set(old) == set(HIDDEN.values())
    for k in BITS:
        for bus, target, count in [('seg_tag', SINK[k]+':A1', 5), ('y_tag', DRIVER[k]+':Y', 6+(k==7))]:
            name = f'{bus}[{k}]'
            assert old[name] == ['SIGNAL', str(count), '0', target+' port:'+name]
            if bus == 'seg_tag':
                target += f' mac_tag_tie_{k}:L'
            assert new[HIDDEN[name]] == ['SIGNAL','0',str(int(bus == 'seg_tag')),target]
    for name, record in old.items():
        if name in UNUSED:
            continue
        if name in ('VDD', 'VSS'):
            added = [c+':'+name for c in NAMES]
            record[-1] = ' '.join(sorted(record[-1].split() + added))
        assert new[name] == record, name
    return dict(total=len(new), unchanged=len(new)-8, internalized=6, added_supply_terms=6,
                signal_endpoints_unexpected=0, supply_endpoints_unexpected=0)


def guides(path):
    result = {}
    with path.open() as f:
        for line in f:
            key = line.strip()
            assert key not in result and next(f).strip() == '('
            records = []
            for row in f:
                if row.strip() == ')':
                    break
                records.append(row.strip())
            else:
                raise ValueError('incomplete guide section')
            assert records
            result[key] = len(records), hashlib.sha256(('\n'.join(sorted(records))+'\n').encode()).digest()
    return result


def check_guides(base, trial):
    a, b = (guides(d/'guides.txt') for d in (base, trial))
    assert set(a)-set(b) == UNUSED and set(b) <= set(a)
    assert all(a[k] == v for k, v in b.items())
    before, after = (sum(v[0] for v in group.values()) for group in (a, b))
    assert (before, after) == (458461, 458427)
    return dict(before=before, retained=after, unchanged_nets=len(b), obsolete=before-after)


def check_logic(original, patched):
    expected = original
    for bus, kind in [('seg_tag', 'input'), ('y_tag', 'output')]:
        token = kind+' [7:0] '+bus+';'
        assert expected.count(token) == 1
        expected = expected.replace(token, token.replace('7:0', '4:0'))
    for old, new in HIDDEN.items():
        assert expected.count(old) == 1
        expected = expected.replace(old, new)
        wire = f' wire {new};\n'
        assert patched.count(wire) == 1
        patched = patched.replace(wire, '')
    for k in BITS:
        cell = f' {TIE} mac_tag_tie_{k} (.L(mac_hidden_seg_tag_{k}));\n'
        assert patched.count(cell) == 1
        patched = patched.replace(cell, '')
    assert patched == expected, 'unexpected Verilog change'


def normalized(path):
    # Preserve LEF token order, exact decimal precision and all shapes including OBS and power.
    return [Decimal(s) if re.fullmatch(r'-?\d+(\.\d+)?', s) else s for s in path.read_text().split()]


def check_boundary(base, trial, ref):
    size, before = read_child(base/'ports.txt')
    assert (size, before) == read_lef(base/'mac.lef')
    assert len(before) == 6701 and size == (398736,3011472)
    for key in UNUSED:
        del before[key]
    assert (size, before) == read_child(trial/'ports.txt') == read_lef(trial/'mac.lef') == read_lef(ref)
    assert normalized(trial/'mac.lef') == normalized(ref)
    a, b = ((d/'mac.v').read_text() for d in (base, trial))
    check_logic(a,b)
    try:
        check_logic(a,b.replace('mac_hidden_seg_tag_6));','mac_hidden_seg_tag_5));'))
    except AssertionError:
        pass
    else:
        raise ValueError('tie output fault escaped check')
    return dict(signal_pins=len(before), unchanged_pins=len(before), pg_pins=2,
                size_nm=size, strip_abstract_match=True, unexpected_verilog_edits=0,
                wrong_tie_detected=True, reference_lef_sha256=digest(ref))


def coord(s):
    value = Decimal(s)*1000
    assert value == int(value)
    return int(value)


def translated(rect, x, y, orient='R0'):
    l,b,r,t = rect
    assert orient in ('MX', 'R0')
    if orient == 'MX':
        b,t = 270-t, 270-b
    return x+l, y+b, x+r, y+t


def contains(a,b):
    return a[0] <= b[0] and a[1] <= b[1] and a[2] >= b[2] and a[3] >= b[3]


def check_routes(db, deffile, platform):
    cells = entries(db/'cells.tsv')
    library = (platform/'lef/asap7sc7p5t_28_R_1x_220121a.lef').read_text()
    tech = (platform/'lef/asap7_tech_1x_201209.lef').read_text()
    via = tech.split('VIA VIA12 Default\n',1)[1].split('END VIA12',1)[0]
    boxes = {layer:tuple(map(coord,rect.split())) for layer,rect in
             re.findall(r'LAYER (\w+) ;\s+RECT ([-\d. ]+) ;', via)}
    assert boxes == {'M1':(-9,-11,9,11),'V1':(-9,-9,9,9),'M2':(-14,-9,14,9)}
    layer = tech.split('\nLAYER M2\n',1)[1].split('END M2',1)[0]
    assert coord(re.search(r'\bWIDTH\s+([\d.]+)',layer)[1]) == 18

    def pin(name, key):
        master, x, y, x1, y1, rot, _ = cells[name]
        macro = library.split('MACRO '+master+'\n',1)[1].split('\nEND '+master,1)[0]
        text = macro.split('  PIN '+key+'\n',1)[1].split('  END '+key+'\n',1)[0]
        assert re.findall(r'LAYER (\S+) ;', text) == ['M1']
        return [translated(tuple(map(coord,rect.split())),int(x),int(y),rot)
                for rect in re.findall(r'RECT ([-\d. ]+) ;', text)]

    routes, rails, terms = {}, {'VDD':[], 'VSS':[]}, []
    with deffile.open() as stream:
        for line in stream:
            if line.startswith('SPECIALNETS '):
                break
        net = None
        for line in stream:
            if line.startswith('END SPECIALNETS'):
                break
            if line.startswith('    - '):
                net = line.split()[1]
                assert net in rails
            if 'mac_tag_tie_' in line:
                terms += [(net,*p) for p in re.findall(r'\( (mac_tag_tie_\d) (\w+) \)',line)]
            if ' M1 18 + SHAPE FOLLOWPIN ' in line:
                x,y,x1,y1 = map(int,re.findall(r'\d+',line.split('FOLLOWPIN')[1]))
                assert y == y1 and x1 > x
                if 2990000 <= y <= 2992000:
                    rails[net].append((x,y-9,x1,y+9))
        for line in stream:
            if ' mac_hidden_seg_tag_' in line:
                k = int(line.split()[1][-1])
                assert k not in routes
                routes[k] = line+next(stream)+next(stream)+next(stream)
            else:
                assert 'mac_tag_tie_' not in line
    assert sorted(terms) == sorted((net,name,net) for name in NAMES for net in rails)
    assert routes.keys() == SINK.keys()
    result = []
    for k in BITS:
        name = f'mac_tag_tie_{k}'
        pg = {}
        for net in rails:
            pad, = pin(name,net)
            cover, = [r for r in rails[net] if contains(r,pad)]
            assert not any(contains(r,pad) for r in rails['VDD' if net == 'VSS' else 'VSS'])
            pg[net] = (cover[1]+cover[3])//2
        segment = re.fullmatch(
            r'    - mac_hidden_seg_tag_%d \( mac_tag_tie_%d L \) \( %s A1 \) \+ USE SIGNAL\n'
            r'      \+ FIXED M2 \( (\d+) (\d+) \) \( (\d+) \* \)\n'
            r'      NEW M1 \( \1 \2 \) VIA12\n      NEW M1 \( \3 \2 \) VIA12 ;\n'
            % (k,k,SINK[k]),routes[k])
        assert segment, routes[k]
        a,y,b = map(int,segment.groups())
        assert y%270 in (45,81,117,153,189,225) and abs(b-a) > 28
        for device, port, x in [(name,'L',a),(SINK[k],'A1',b)]:
            assert any(contains(r,translated(boxes['M1'],x,y)) for r in pin(device,port))
            assert contains(boxes['M2'],boxes['V1']) and contains(boxes['M1'],boxes['V1'])
        result.append(dict(bit=k,tie=name,sink=SINK[k],rail_y_nm=pg,x_from_nm=a,x_to_nm=b,
                           y_nm=y,length_nm=abs(b-a),vias=2))
    assert sum(s['length_nm'] for s in result) == 1674
    return dict(segments=result,wire_length_nm=1674,vias=6,signal_landings=6,power_landings=6)


def check_drc(d):
    clean, fault = [d/s/'tags.drc' for s in ('window','neg')]
    for f in (clean, fault):
        log = (f.parent/'run.log').read_text()
        assert 'TAG_DRC_DONE 0 2989710 5400 2992140 '+str(f.stat().st_size)+'\n' in log
        assert ('INJECTED_BRIDGE' in log) == (f == fault)
    assert not clean.read_text()
    short = fault.read_text()
    assert short.count('violation type:') == short.count('violation type: Short') == 2
    for k in (5,6):
        assert f'net:mac_hidden_seg_tag_{k} net:mac_hidden_y_tag_7' in short
    return dict(check='drt::check_drc',window_nm=[0,2989710,5400,2992140],markers=0,
                intentional_shorts_detected=2)


def check_strip(d, repo):
    rtl = (repo/'rtl/npu/npu_strip.sv').read_text()
    cfg = (repo/'rtl/engine/eng_pkg.sv').read_text()
    assert '.x_req(), .x_gnt(t_gnt[t])' in rtl and 'assign y_side[t] = {y_tag[Q_W:0], y_grp, y_row[ROW_W-1:0]};' in rtl
    assert re.search(r'localparam int ROW_W\s*=\s*5;',cfg) and re.search(r'localparam int Q_W\s*=\s*3;',cfg)
    log = (d/'strip/run.log').read_text()
    assert 'STRIP_EXPORTED' in log
    loc = {'R0':(1,250128,63024),'MX':(0,250128,3583392)}
    (w,h), pins = read_child(d/'trial/ports.txt')
    pg = []
    lef = (d/'trial/mac.lef').read_text()
    for key in ('VDD','VSS'):
        section = lef.split('\n  PIN '+key+'\n',1)[1].split('\n  END '+key+'\n',1)[0]
        assert re.findall(r'LAYER (\w+)',section) == ['M7']
        pg.extend((key,'M7',*map(coord,s.split())) for s in re.findall(r'RECT +([.\d ]+) ;',section))
    assert len(pg)==184
    expected = {}
    for rot,(index,x,y) in loc.items():
        mark = f'MAC_COPY tile\\[{index}\\].u_mac {rot} {x} {y} {x+w} {y+h} 6695 4 184'
        assert mark in log
        for name,(kind,layer,l,b,r,t) in pins.items():
            y0,y1 = (h-t,h-b) if rot=='MX' else (b,t)
            expected[rot,name] = (kind,layer,x+l,y+y0,x+r,y+y1)
    got = {}
    unused = {'x_req':0, 'y_row[5]':1, 'y_row[6]':1, 'y_tag[4]':1}
    wires, skips, tag_inputs = 0, 0, 0
    for line in (d/'strip/placed.tsv').read_text().splitlines():
        rot,key,kind,layer,l,b,r,t,n,wire,ext,net = line.split()
        assert (rot,key) not in got and ext == '0'
        got[rot,key] = (kind,layer,*map(int,(l,b,r,t)))
        net = net.replace('\\','')
        index = loc[rot][0]
        if key in unused:
            assert kind=='OUTPUT' and int(n)==unused[key] and wire=='0'
            assert net == ('OPEN' if key=='x_req' else f'tile[{index}].{key}')
            skips += 1
        else:
            assert n=='2' and wire=='1' and net!='OPEN'
            wires += 1
        if key.startswith('seg_tag['):
            assert net == f'sd[{32+index*37+int(key[8])}]' and wire=='1' and kind=='INPUT'
            tag_inputs += 1
        if key.startswith('y_tag['):
            assert net==f'tile[{index}].{key}'
    assert got == expected and (wires,skips,tag_inputs)==(13382,8,10)
    actual_pg = []
    for line in (d/'strip/pg.tsv').read_text().splitlines():
        rot,key,layer,*xy = line.split()
        actual_pg.append((rot,key,layer,*map(int,xy)))
    assert sorted(actual_pg) == sorted((rot,*box) for rot in loc for box in pg)
    return dict(copies=2, orient=['MX','R0'], signal_geometry_matches=len(got), paired_wired_terminals=wires,
                unused_outputs=skips, unused_per_tile=sorted(unused), matched_tag_inputs=tag_inputs,
                matching_M7_local_rectangles=len(actual_pg), prior_strip_zst_sha256=(d/'strip.sha').read_text().split()[0])


def timing(d,mode):
    reports = {}
    for version,count in [('base',6703), ('trial',6697)]:
        folder = d/(mode+'_'+('model' if mode=='grt' and version=='trial' else version))
        s = (folder/'run.log').read_text()
        assert 'TT_DONE' in s and '[ERROR' not in s and '[WARNING' not in s
        assert f'TT_LOADED mac_tile_fp4_core {count} 2' in s
        assert ('PARASITICS -'+('global_routing' if mode=='grt' else 'placement')) in s
        data = {k+'_'+j:float(v) for k,j,v in re.findall(r'^(worst slack|tns) (min|max) (-?[0-9.]+)$',s,re.M)}
        assert len(data)==4
        for kind in ('max','min'):
            data[kind+'_sha256'] = digest(folder/(kind+'.rpt'))
        txt = (folder/'max.rpt').read_text()
        assert 'Startpoint: w_valid (input port clocked by io)\nEndpoint: x_re[0]' in txt
        reports[version] = data
    orig, revised = reports['base'], reports['trial']
    same_paths = all(orig[k] == revised[k] for k in ('min_sha256','max_sha256'))
    delta = round(revised['tns_max']-orig['tns_max'],4)
    return dict(corner='TT',mode=mode,period_ps=1000,units='ps',**reports,
                identical_reports=same_paths, identical_metrics=orig==revised,
                setup_tns_delta_ps=delta)


def audit(work, repo, ref, platform, original_sdc, dest, grt=False):
    base, trial = work/'base', work/'trial'
    proof = json.loads((Path(__file__).resolve().parents[1]/'verified.json').read_text())
    assert proof['passed'] and proof['swapped_output_tag_detected']
    for name,h in proof['sources'].items():
        assert digest(repo/name)==h,name
    assert digest(original_sdc)=='b0bc03cc8980b9675937daeeaccce1c8bf5dd9b54cd2e02a333064a9e4a1dd35'
    assert digest(work/'tag5.odb.zst') == (work/'tag5.ok').read_text().split()[0]
    info = {
        'stage':'GRT with three fixed signal paths. No detailed-route or GDS approval.',
        'source_db_sha256':'e049a3b3d75d39cb146495ffcc745648165a8f38b502cb149e3082d0bea92812',
        'source_sdc_sha256':digest(original_sdc),
        'trial_db_sha256':(work/'saved.sha').read_text().split()[0],
        'trial_db_zst_sha256':digest(work/'tag5.odb.zst'),
        'terminal_check':check_boundary(base,trial,ref),
        'placement':check_cells(base,trial),
        'nets':check_connectivity(base,trial),
        'guides':check_guides(base,trial),
        'physical':check_routes(trial,work/'def/stream.def',platform),
        'local_drc':check_drc(work),
        'parent_strip':check_strip(work,repo),
        'constraints':project_sdc(original_sdc,work/'sta/checked.sdc'),
        'tt_placement':timing(work,'placement'),
        'trial_files':{name:digest(trial/name) for name in
                       ('cells.tsv','nets.tsv','rows.tsv','mac.lef','mac.v','ports.txt','guides.txt')},
        'trial_def_sha256':digest(work/'def/stream.def'),
        'rtl_proof':'../verified.json (source files rechecked, no new full-chip equivalence claim)'
    }
    assert info['constraints']['sha256'] == digest(work/'sta/mac.sdc')
    assert info['tt_placement']['identical_reports']
    if grt:
        assert 'GUIDE_MODEL_READY' in (work/'model/run.log').read_text()
        assert 'GRT_MODEL 458436' in (work/'grt_model/run.log').read_text()
        info['tt_guide_model']=timing(work,'grt')
        info['tt_guide_model']['scope']='The three fixed tie paths use nine local guides only in this estimate.'
    dest.parent.mkdir(exist_ok=True,parents=True)
    dest.write_text(json.dumps(info,indent=2)+'\n')
    print('MAC_BOUNDARY_AUDIT_OK',info['trial_db_sha256'],grt)


if __name__ == '__main__':
    import argparse
    if not __debug__:
        raise RuntimeError('requires Python assertions')
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('work','repo','ref','platform','original_sdc','dest'):
        parser.add_argument(name,type=Path)
    parser.add_argument('--grt',action='store_true')
    args=parser.parse_args()
    audit(**vars(args))
