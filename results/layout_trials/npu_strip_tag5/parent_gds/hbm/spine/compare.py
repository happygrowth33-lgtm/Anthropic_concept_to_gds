"""Check provenance, windows and geometry of pre/post-insertion markers."""
import hashlib
import json
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from delta import canonical

if not __debug__:
    raise RuntimeError("Assertions required")


def by_rule(items):
    counts = Counter()
    for (rule, _, _), n in items.items():
        counts[rule] += n
    return counts


def compare(proof, output, merged, parent, spine):
    inputs = json.loads(proof.read_text())
    reports = {}
    results = {}
    for key, folder, digest in [('merged', merged, 'sha256'), ('parent', parent, 'source'),
                                ('spine', spine, 'spine')]:
        rec = json.loads((folder / 'checks.json').read_text())
        assert rec['tag'] == key and rec['gds'] == inputs[digest]
        assert rec['windows'] == len(rec['counts']) == len(rec['hashes']) == 220
        assert rec['dbu_nm'] == .25 and rec['halo_nm'] == 2000
        assert len(set(rec['rules'])) == 265 and not rec['latchup'] and not rec['full_drc']
        reports[key] = rec
        assert all(rec[k] == reports['merged'][k] for k in ('code', 'rules'))
        matches = Counter()
        for i, sha in enumerate(rec['hashes']):
            data = (folder / f'{i}.json').read_bytes()
            assert hashlib.sha256(data).hexdigest() == sha
            box, hits, area = json.loads(data)
            assert box == [-8000, -8000+26395456*i//220, 28736, -8000+26395456*(i+1)//220]
            assert len(area) == 9 and len(hits) == rec['counts'][i]
            matches.update(canonical(r, 0) for r in hits)
        assert matches.total() == rec['markers']
        results[key] = matches
    baseline = results['parent'] | results['spine']
    new = results['merged'] - baseline
    dropped = baseline - results['merged']
    summary = dict(input_sha256={k: v['gds'] for k, v in reports.items()},
                   scope='rst3 insertion into HBM strip, 2 um around spine, 2 um rule halo',
                   windows_each=220, markers={k: v.total() for k, v in results.items()},
                   by_rule={k: by_rule(v) for k, v in results.items()},
                   reference_overlap=(results['parent'] & results['spine']).total(),
                   added=new.total(), removed=dropped.total(), new_by_rule=by_rule(new),
                   removed_by_rule=by_rule(dropped), examples=new.most_common(8),
                   code=rec['code'], rules=265, full_drc=False, latchup=False, approved=False)
    output.write_text(json.dumps(summary, indent=2) + '\n')
    print('COLUMN_DIFFERENCE', summary['markers'], 'added', new.total(), 'removed', dropped.total())


if __name__ == '__main__':
    compare(*map(Path, sys.argv[1:]))
