"""Read back a routed candidate. Require exact untouched DEF, netlist and pin sets."""
from collections import defaultdict, Counter
from pathlib import Path
import json
import sys
from verify import data, stats, marks, sha

if not __debug__:
    raise RuntimeError("Assertions required")


def graph(items, pins=2):
    adj = defaultdict(list)
    for layer, x, y, kind, a, b, c, d in items.elements():
        if kind == 'patch':
            continue
        p = (layer, int(x), int(y))
        if kind == 'wire':
            q = (layer, int(a), int(b))
            assert (x == a) != (y == b)
        else:
            assert kind == 'via' and a == f'VIA{layer[-1]}{int(layer[-1])+1}'
            q = ('M' + a[-1], int(x), int(y))
        adj[p].append(q)
        adj[q].append(p)
    assert adj
    # DEF can encode T connections by placing a branch endpoint along
    # the middle of an unsplit segment. Split those segments at the tap.
    if pins > 2:
        points = sorted(adj)
        for a in points:
            for b in list(adj[a]):
                if a >= b or a[0] != b[0]:
                    continue
                mid = [r for r in points if a < r < b and r[0] == a[0]
                       and a[1] <= r[1] <= b[1] and a[2] <= r[2] <= b[2]]
                if not mid:
                    continue
                adj[a].remove(b)
                adj[b].remove(a)
                for u, v in zip([a]+mid, mid+[b]):
                    adj[u].append(v)
                    adj[v].append(u)
    stack = [next(iter(adj))]
    visited = set()
    while stack:
        p = stack.pop()
        if p not in visited:
            visited.add(p)
            stack.extend(adj[p])
    assert set(adj) == visited, (stack, set(adj) - visited)
    assert sum(map(len, adj.values())) == 2 * (len(adj) - 1)
    ends = sorted(node for node in adj if len(adj[node]) == 1)
    assert len(ends) == pins, ends
    return ends


def check(src, test, orig, rpt, out):
    plan = json.loads((test / 'changes.json').read_text())
    assert plan and (test / 'changed.v').read_bytes() == (src / 'original.v').read_bytes()
    before = (src / 'original.def').read_bytes()
    after = (test / 'changed.def').read_bytes()
    changes = {}
    catalog = []
    for key, hashes in plan.items():
        old, new = src / 'signals' / key, test / (key + '.route')
        if key == 'net28759' and not old.exists():
            old = Path(__file__).resolve().parent / 'candidates/net28759.def'
        assert [sha(old), sha(new)] == hashes
        original = old.read_bytes()
        catalog.append((before.index(original), key, original, new.read_bytes()))
    p = q = 0
    for offset, key, old, planned in sorted(catalog):
        assert p <= offset
        start = q + offset - p
        assert memoryview(before)[p:offset] == memoryview(after)[q:start]
        q = after.index(b';\n', start) + 2
        actual = after[start:q]
        assert actual.splitlines()[0] == old.splitlines()[0] == planned.splitlines()[0]
        p = offset + len(old)
        original, updated = data(old.decode()), data(actual.decode())
        assert updated == data(planned.decode())
        pins = old.splitlines()[0].count(b'( ')
        ends = graph(original, pins)
        assert pins >= 2 and all(k[0] == 'M1' for k in ends)
        assert graph(updated, pins) == ends
        anchors = graph(original - updated)
        assert graph(updated - original) == anchors
        for delta in [original - updated, updated - original]:
            for layer, x, y, kind, a, b, c, d in delta:
                assert 103000 < int(x) < 115000 and 163000 < int(y) < 279000
                if kind == 'wire':
                    assert 103000 < int(a) < 115000 and 163000 < int(b) < 279000
        changes[key] = dict(before=stats(original), after=stats(updated),
                            ends=ends, anchors=anchors, connected=True)
    assert memoryview(before)[p:] == memoryview(after)[q:]
    left, right = marks(orig), marks(rpt)
    assert left.total() == 8 and not right - left and right.total() < left.total()
    for removed in (left - right).elements():
        assert any(k in removed[1].replace('\\', '') for k in plan)
    result = dict(nets=changes, def_unchanged_elsewhere=True, verilog_identical=True,
                  all_replacement_segments_connected=True, original_def=sha(src / 'original.def'),
                  trial_def=sha(test / 'changed.def'), verilog=sha(test / 'changed.v'),
                  trial_odb=sha(test / 'changed.odb'), checked_region_nm=[103000,163000,115000,279000],
                  original_report=sha(orig), trial_report=sha(rpt), new=0,
                  removed=list((left - right).elements()),
                  remaining=Counter(k[0].split(': ')[1] for k in right.elements()),
                  full_drc=False, approved=False)
    out.write_text(json.dumps(result, indent=2) + '\n')
    print('NETS_VERIFIED', result['remaining'], {k: (v['before']['total_nm'], v['after']['total_nm'])
          for k, v in changes.items()})


if __name__ == '__main__':
    check(*map(Path, sys.argv[1:]))
