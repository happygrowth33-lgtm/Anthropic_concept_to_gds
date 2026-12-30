"""Create a one-step state correspondence check for 8-bit vs 5-bit MAC tiles.

Read Yosys JSON after Slang and proc. Compare every next-state input of
the retained flops, all controls, all inputs to the four identical hard
macros and all observable outputs. State in the old discarded bits may
have any value. A negative test swaps the two lowest output tag bits.
"""
import argparse
import json
from pathlib import Path

CORE = 'mac_tile_fp4_core'
NARROW = {'$driver$tag', *(f'$driver$ginf[{i}]' for i in range(4))}


def project(src, reference, negative=False):
    module = json.loads(src.read_text())['modules'][CORE]
    ports, cells = module['ports'], module['cells']
    assert len(ports['y_tag']['bits']) == len(ports['seg_tag']['bits']) == (8 if reference else 5)
    assert not module.get('memories')
    fresh = max(i for v in module['netnames'].values() for i in v['bits'] if isinstance(i, int)) + 1

    def add(name, direction, bits):
        assert name not in ports
        ports[name] = dict(direction=direction, bits=bits)

    def upper(name, bits):
        nonlocal fresh
        if reference:
            assert len(bits) == 3
        else:
            assert not bits
            bits = list(range(fresh, fresh + 3))
            fresh += 3
        add(name, 'input', bits)

    upper('unused_input', ports['seg_tag']['bits'][5:])
    for name in ['y_tag', 'seg_tag']:
        ports[name]['bits'] = ports[name]['bits'][:5]
    if negative:
        y = ports['y_tag']['bits']
        y[0], y[1] = y[1], y[0]
    state = {}
    groups = {}
    for key in sorted(list(cells)):
        c = cells[key]
        kind = c['type']
        if kind in ('$dff', '$aldff'):
            con = c['connections']
            index = len(state)
            if key in NARROW:
                assert kind == '$dff'
                keep = 5 if key == '$driver$tag' else 18
                upper('unused_state_%d' % index, con['Q'][keep:])
                assert len(con['D']) == len(con['Q']) == keep + (3 if reference else 0)
                for pin in ('D', 'Q'):
                    con[pin] = con[pin][:keep]
            state[key] = [kind, len(con['Q']), {k: v for k, v in c['parameters'].items() if k != 'WIDTH'}]
            for pin, bits in con.items():
                add('ff_%d_%s' % (index, pin), 'input' if pin == 'Q' else 'output', bits)
        elif kind == 'pe_group_fp4':
            index = len(groups)
            groups[key] = c['parameters']
            for pin, bits in c['connections'].items():
                direction = {'input': 'output', 'output': 'input'}[c['port_directions'][pin]]
                add('group_%d_%s' % (index, pin), direction, bits)
        else:
            assert kind in ('$mux', '$buf', '$logic_and', '$sub', '$gt', '$logic_not',
                            '$add', '$eq', '$shiftx', '$reduce_bool', '$logic_or', '$lt',
                            '$xor', '$bmux', '$ge', '$demux', '$bwmux'), kind
            continue
        del cells[key]
    assert len(state) == 134 and NARROW <= state.keys()
    assert sum(row[1] for row in state.values()) == 7024 and len(groups) == 4
    signature = {n: (p['direction'], len(p['bits'])) for n, p in ports.items()}
    return dict(ports=ports, cells=cells, netnames={}), (state, groups, signature)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--negative', action='store_true')
    opts = parser.parse_args()
    path = opts.directory
    ref, inputs = project(path / 'tile8.json', True)
    new, check = project(path / 'tile5.json', False, opts.negative)
    assert inputs == check
    (path / 'step.json').write_text(json.dumps(dict(modules=dict(ref8=ref, tile5=new))))
    print('flop bits: 7024, PE groups: 4, all inputs and outputs matched')
    print('output bits to compare:', sum(n for d, n in inputs[2].values() if d == 'output'))
