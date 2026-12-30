"""Cross-check the full tile marker databases, preserving multiplicity and geometry.

Pass the original .check directory, the repaired GDS, and the repaired DEF.
The GDS hash must be the one recorded by the full check.
"""
from collections import Counter
from decimal import Decimal
from pathlib import Path
import gzip
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET

measured = Path(__file__).resolve().parent / 'measured'


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(2**20), b''):
            h.update(block)
    return h.hexdigest()


def load(report):
    stats = json.loads(report.read_text())
    markers = Counter()
    with gzip.open(report.with_suffix('.lyrdb.gz'), 'rb') as stream:
        for _, item in ET.iterparse(stream):
            if item.tag != 'item':
                continue
            assert item.findtext('cell') == stats['top'] == 'attn_tile'
            key = (item.findtext('comment'), item.findtext('category').strip("'"),
                   tuple(value.text for value in item.findall('values/value')))
            markers[key] += 1
            item.clear()
    origin = Counter((o, k) for (o, k, _) in markers.elements())
    assert origin == {(o, k): v for o, by_rule in stats['origin'].items() for k, v in by_rule.items()}
    assert Counter(k for _, k, _ in markers.elements()) == stats['by_rule']
    assert sum(markers.values()) == stats['violations']
    assert sum(stats['origin'].get('wires', {}).values()) == stats['wires']
    return stats, markers


def edge_nm(loc):
    assert loc.startswith('edge: ')
    pts = [Decimal(s) * 1000 for s in re.findall(r'-?\d+(?:\.\d+)?', loc)]
    assert len(pts) == 4 and all(int(x) == x for x in pts)
    return tuple(map(int, pts))


def head_edges(path):
    info = json.loads((measured / 'head_edge.json').read_text())
    assert info['top'] == 'attn_head'
    assert sha(path) == json.loads((measured / 'def_check.json').read_text())['sha256']['repair.def']
    matches = re.findall(r'- u_head attn_head \+ FIXED \( (\d+) (\d+) \) N ;', path.read_text())
    assert len(matches) == 1
    origin = tuple(map(int, matches[0]))
    edges = [tuple(x + d for x, d in zip(edge_nm(loc), origin * 2)) for loc in info['wire_edges_um']]
    return origin, Counter(edges)


def main(original, gds, new_def):
    before, old = load(original / 'drc.json')
    after, new = load(measured / 'full_drc.json')
    digest = sha(gds)
    assert digest == (measured / 'full.sha256').read_text().split()[0]
    for key in ('top', 'rules_checked', 'windows', 'inside', 'upper_metals_only', 'latchup'):
        assert before[key] == after[key], key
    assert after['inside']['attn_head'] == {'placed': 1, 'layout': '48f1fae92dadb598'}
    assert after['windows'] == 2646 and after['rules_checked'] == 266
    removed = Counter((o, k) for o, k, _ in (old - new).elements())
    added = Counter((o, k) for o, k, _ in (new - old).elements())
    print('Removed', removed, 'Added', added)
    assert removed == {('wires', 'V5.S.1-2-3'): 1264} and not added
    assert after['origin'].get('wires') == {'M4.S.5': 4} and not after['origin'].get('power')
    assert after['by_rule'].get('V5.S.1-2-3', 0) == 0
    origin, head = head_edges(new_def)
    remaining = Counter(edge_nm(loc[0]) for o, k, loc in new.elements() if o == 'wires')
    assert not remaining - head
    summary = dict(top=after['top'], trial_gds_sha256=digest, windows=after['windows'],
                   upper_metals_only=after['upper_metals_only'], rules=after['rules_checked'],
                   before=before['origin'], after=after['origin'], total_before=before['violations'],
                   total_after=after['violations'], added=0, removed_wire_markers={'V5.S.1-2-3': 1264},
                   unchanged_markers_exact=sum((old & new).values()), head_origin_nm=origin,
                   accepted_head=after['inside']['attn_head']['layout'],
                   remaining_wire_edges_nm=sorted(remaining.elements()), matched_in_head=sum((remaining & head).values()),
                   scope='Two result ports. 16 outline-only groups. Timing and final integration pending.')
    (measured / 'full_delta.json').write_text(json.dumps(summary, indent=2) + '\n')
    print('Confirmed', summary['unchanged_markers_exact'], 'identical markers,',
          summary['matched_in_head'], 'wire edges reproduced on the standalone head.')


if __name__ == '__main__':
    main(*map(Path, sys.argv[1:]))
