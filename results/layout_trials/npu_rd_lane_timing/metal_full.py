"""Compare the two complete npu_rd_lane rule reports, including repeated markers.

Usage: python metal_full.py REFERENCE_CHECK_DIRECTORY TRIAL_CHECK_DIRECTORY
       OUTPUT_DIRECTORY PROJECT_JUDGE_PY

This compares exact serialized marker geometries. A change to the order of an
edge pair can count as one removal and one addition. Counts under the project
exceptions remain visible. No design-rule or judgement file is modified.
"""
import ast
from collections import Counter
import csv
import gzip
import hashlib
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET


def load(root, top="npu_rd_lane", windows=170):
    raw = (root / "drc.json").read_bytes()
    summary = json.loads(raw)
    assert summary["top"] == top
    assert summary["windows"] == windows and summary["rules_checked"] == 266
    assert not summary["upper_metals_only"] and not summary["inside"]
    markers = Counter()
    digest = hashlib.sha256()
    with gzip.open(root / "drc.lyrdb.gz", "rb") as report:
        for line in report:
            digest.update(line)
            if line.lstrip().startswith(b"<item>"):
                item = ET.fromstring(line)
                assert item.findtext('cell') == summary['top']
                region = item.findtext('comment')
                rule = item.findtext('category').strip("'")
                shape, = (t.text for t in item.findall('values/value'))
                assert region and rule and shape
                markers[region, rule, shape] += 1
    by_origin = Counter()
    by_rule = Counter()
    for (region, rule, _), n in markers.items():
        by_origin[region, rule] += n
        by_rule[rule] += n
    assert summary["violations"] == markers.total() == by_rule.total()
    assert summary["wires"] == sum(summary["origin"].get("wires", {}).values())
    assert by_rule == summary['by_rule']
    assert by_origin == {(k, r): n for k, v in summary['origin'].items() for r, n in v.items()}
    return markers, dict(origin=summary['origin'], windows=summary['windows'],
                         rules=summary['rules_checked'], latchup=summary['latchup'],
                         violations=markers.total(), report_sha256=hashlib.sha256(raw).hexdigest(),
                         uncompressed_markers_sha256=digest.hexdigest())


def project_rules(path):
    source = path.read_bytes()
    tree = ast.parse(source)
    rules, = (ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
              and any(isinstance(t, ast.Name) and t.id == 'ROUTER' for t in n.targets))
    assert isinstance(rules, set) and rules
    return rules, hashlib.sha256(source).hexdigest()


def delta(before, after):
    counts = Counter()
    for label, group in [('matched', before & after), ('removed', before - after), ('added', after - before)]:
        for (origin, rule, _), n in group.items():
            counts[origin, rule, label] += n
    rows = []
    for org, rule in sorted({(o,r) for o,r,k in counts}):
        same, removed, added = (counts[org,rule,k] for k in ['matched','removed','added'])
        rows.append(dict(origin=org, rule=rule, original=same+removed, trial=same+added,
                         matched=same, removed=removed, added=added))
    assert sum(v['original'] for v in rows) == before.total()
    assert sum(v['trial'] for v in rows) == after.total()
    return rows


def main(ref, trial, out, judge, label=None):
    labels = {None:'Original route versus M7 including the timing1 changes.',
              'r2':'Original route versus R2 including timing1 and M7.',
              'm7-to-r2':'First M7 stream versus R2, isolating the M6 spacing fix.'}
    before, original = load(ref)
    after, revised = load(trial)
    rules, digest = project_rules(judge)
    lines = delta(before, after)
    extra = {k:v for k,v in revised['origin'].get('wires',{}).items() if k not in rules}
    counts = {org: {f: sum(x[f] for x in lines if x['origin']==org)
                    for f in ('original','trial','matched','removed','added')}
              for org in ('wires','power','cells')}
    info = dict(original=original, trial=revised, comparison=counts, project_router_rules=sorted(rules),
                outside_project_router_rules=extra, judge_sha256=digest, by_rule=lines,
                scope=labels[label]+' Exact marker text and multiplicity. This comparison does not grant acceptance.')
    out.mkdir(exist_ok=True,parents=True)
    with (out/'metal_full_delta.csv').open('w',newline='') as fh:
        writer = csv.DictWriter(fh,fieldnames=list(lines[0]))
        writer.writeheader()
        writer.writerows(lines)
    (out/'metal_full_delta.json').write_text(json.dumps(info,indent=2)+'\n')
    print(counts, extra)


if __name__ == '__main__':
    main(*map(Path,sys.argv[1:5]),*sys.argv[5:])
