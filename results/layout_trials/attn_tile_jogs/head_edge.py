"""Recheck a small window of the accepted head in its own coordinates."""
import hashlib
import json
import sys
from pathlib import Path

import drc_asap7 as drc

gds, target = map(Path, sys.argv[1:])
drc.start(str(gds))
assert drc.mdrc.E.gds_top().decode() == "attn_head"
assert drc.DBU == 0.00025
assert not drc.OURS
region_nm = (284500, 120000, 285120, 126500)
markers, rules, _, upper = drc.window(tuple(x * 4 for x in region_nm))
assert not upper
items = [loc for name, origin, _, loc in markers if name == "M4.S.5" and origin == "wires"]
with gds.open("rb") as stream:
    digest = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(block)
result = dict(top="attn_head", sha256=digest.hexdigest(), core_nm=region_nm,
              rules_loaded=len(rules), scope="M4.S.5 wire markers in this core only",
              wire_edges_um=sorted(items))
target.write_text(json.dumps(result, indent=2) + "\n")
print(result)
