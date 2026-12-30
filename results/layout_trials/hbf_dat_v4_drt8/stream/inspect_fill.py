"""Reconcile the isolated ORFS fill stage with the routed DEF and Verilog."""
import json, hashlib, re, sys
from collections import Counter
from pathlib import Path

if not __debug__:
    raise RuntimeError("Checks must be enabled")


def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def through(f, marker):
    value = bytearray()
    while True:
        line = f.readline()
        assert line
        value.extend(line)
        if line == marker:
            return bytes(value)


def supplies(blob, names, wildcard):
    result = {}
    for net in blob.split(b'    - ')[1:]:
        terms, geom = net.split(b'+ USE ', 1)
        label = terms.split()[0]
        assert label in (b'VDD',b'VSS') and label not in result
        assert geom.startswith(b'POWER' if label==b'VDD' else b'GROUND')
        assert terms.startswith(label + b' ( PIN ' + label + b' ) ')
        ports = re.findall(rb'\( (\S+) (\S+) \)', terms)
        assert all(p == label for _,p in ports) and ports[0][0] == b'PIN'
        ids = {name for name, _ in ports[1:]}
        assert len(ids) == len(ports)-1
        if wildcard:
            assert ids == {b'*'}
        else:
            assert ids <= names and len(ids)==95594
        result[label] = ids, hashlib.sha256(geom).hexdigest()
    assert set(result) == {b'VDD',b'VSS'}
    assert result[b'VDD'][0] == result[b'VSS'][0]
    return result


def audit(src, stage, receipt, dest):
    proof = json.loads(receipt.read_text())
    assert proof['trial_odb'] == sha(src/'changed.odb')
    assert proof['trial_def'] == sha(src/'changed.def')
    assert proof['verilog'] == sha(src/'changed.v') == sha(stage/'reopened.v') == sha(stage/'filled.v')
    assert not proof['approved'] and proof['new'] == 0 and not proof['remaining']
    stage_log = (stage/'run.log').read_text()
    assert 'FILL_OK 100181 226311 126130 4423' in stage_log and 'PHYSICAL_EXPORT_OK' in stage_log
    placed = Counter()
    names = set()
    pattern = re.compile(rb'    - (FILLER_\w+) ((?:DECAPx[0-9]+|FILLER(?:xp5)?)_ASAP7_75t_R) \+ SOURCE DIST \+ PLACED \( (-?\d+) (-?\d+) \) (\w+) ;\n')
    with (src/'changed.def').open('rb') as old, (stage/'filled.def').open('rb') as new:
        while True:
            a, b = old.readline(), new.readline()
            if a.startswith(b'COMPONENTS '):
                assert a==b'COMPONENTS 100181 ;\n' and b==b'COMPONENTS 226311 ;\n'
                break
            assert a and a == b
        prior_names=set()
        matched = 0
        for line in new:
            if line.startswith(b'    - FILLER_'):
                m = pattern.fullmatch(line)
                assert m, line
                name, kind, x, y, orient = m.groups()
                assert name not in names and orient in (b'N', b'FS')
                names.add(name)
                assert 0 <= int(x) < 209952 and 0 <= int(y) < 803520
                placed[kind.decode()] += 1
            else:
                previous = old.readline()
                assert previous == line, (previous[:120], line[:120])
                if line == b'END COMPONENTS\n':
                    break
                prior_names.add(line.split()[1])
                matched += 1
        assert matched == 100181 and placed.total() == 126130
        assert len(prior_names)==matched and not names & prior_names
        assert through(old,b'SPECIALNETS 2 ;\n') == through(new,b'SPECIALNETS 2 ;\n')
        initial = supplies(through(old,b'END SPECIALNETS\n'),prior_names,False)
        filled = supplies(through(new,b'END SPECIALNETS\n'),prior_names|names,True)
        assert all(initial[k][1]==filled[k][1] for k in initial)
        digest = hashlib.sha256()
        while True:
            x,y = old.read(1048576),new.read(1048576)
            assert x==y, 'pin or wiring difference'
            if not x:
                break
            digest.update(x)
    # TAPCELL instances have no logic pins. Keep them for the physical record
    # and remove only empty tap instances for the Yosys input.
    text = (stage/'filled.v').read_text()
    logic, ntaps = re.subn(r'^ TAPCELL_ASAP7_75t_R \S+ \(\);\n','',text,flags=re.M)
    assert ntaps == 8436 and 'TAPCELL_ASAP7_75t_R' not in logic
    (dest/'logic.v').write_text(logic)
    lef = (stage/'hbf_dat.lef').read_text()
    pins = re.findall(r'^  PIN (\S+)',lef,flags=re.M)
    assert len(set(pins)) == len(pins) == 4423 and 'MACRO hbf_dat' in lef
    rec = dict(source_odb=proof['trial_odb'], prefill_def=proof['trial_def'], placed_unchanged=matched,
               added=placed, added_count=placed.total(), total=matched+placed.total(), ports=len(pins),
               supply_geometry_identical=True, ports_identical=True, signal_routes_identical=True,
               initial_supply_refs=95594, final_supply_refs='wildcard VDD and VSS',
               supply_geometry={k.decode():v[1] for k,v in initial.items()}, signal_routing_sha=digest.hexdigest(), placement_check=True,
               verilog_identical=True, empty_taps=ntaps, logic=sha(dest/'logic.v'), source_verilog=proof['verilog'],
               filled_def=sha(stage/'filled.def'), abstract_lef=sha(stage/'hbf_dat.lef'), approved=False)
    (dest/'fill.json').write_text(json.dumps(rec,indent=2)+'\n')
    print('FILL_RECONCILED',matched,placed.total(),len(pins),ntaps,dict(placed))


if __name__=='__main__':
    audit(*map(Path,sys.argv[1:]))
