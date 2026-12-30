"""Generate a geometry engine with disk backing only for persistent GDS vectors."""
from pathlib import Path
import sys
if not __debug__:raise RuntimeError('Use assertions')
source,target=map(Path,sys.argv[1:])
text=source.read_text()
lines=text.splitlines(keepends=True)
found=0
for i,s in enumerate(lines):
    if not s.startswith('struct Cell {'):continue
    found+=1
    assert s.count('vector<')==4
    lines[i]='#include "layout_allocator.hh"\n'+s.replace('vector<','Stored<')
assert found==1
target.write_text(''.join(lines))
