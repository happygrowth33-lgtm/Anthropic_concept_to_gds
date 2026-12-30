"""Re-evaluate the same core on one of the 12 µm clips. One process per clip."""
from collections import Counter
from pathlib import Path
import json
import sys
import drc_asap7 as drc

gds = Path(sys.argv[1])
drc.start(str(gds))
assert drc.DBU == 0.00025
core = (19000, 63000, 27000, 71000)
items, rules, _, partial = drc.window(tuple(x * 4 for x in core))
assert not partial
found = Counter((origin, key) for key, origin, _, _ in items)
summary = dict(file=gds.name, core_nm=core, rules_loaded=len(rules),
               markers=[dict(rule=key, origin=origin, geometry=loc) for key, origin, _, loc in items])
gds.with_suffix('.rules.json').write_text(json.dumps(summary, indent=2) + '\n')
print(gds.name, len(rules), found)
