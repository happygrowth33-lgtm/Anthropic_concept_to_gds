"""Check each exact marker against the original M4 area, independent of the net326-only trial."""
from collections import Counter
from pathlib import Path
import json
import shutil
import sys
from compare import compare, digest, output

where = Path(sys.argv[1])
def read(path):
    data = json.loads(path.read_text())
    assert data['rules_loaded'] == 266 and data['core_nm'] == [19000,63000,27000,71000]
    return Counter((m['origin'], m['rule'], m['geometry']) for m in data['markers'])

base = read(output/'clip.rules.json')
new = read(where/'slew1.rules.json')
result = compare(base, new)
result['scope'] = 'ten-buffer GDS, 12 by 12 um cutout, 8 by 8 um core only'
result['before_M4_S1'], result['after_M4_S1'] = [
    sum(n for (_, k, _), n in group.items() if k == 'M4.S.1') for group in (base, new)]
assert result['before_M4_S1'] == 2
result['cutout_sha256'] = digest(where/'slew1.gds')
for file in ['primary_stream.json','slew1.rules.json']:
    shutil.copyfile(where/file, output/file)
(output/'primary_local.json').write_text(json.dumps(result, indent=2)+'\n')
print(json.dumps(result))
