"""Measure guide footprints for aligned bypass pairs. Guides are routing regions."""
from pathlib import Path
import statistics,json,sys,re
src,dst=map(Path,sys.argv[1:])
by={};tag=None
with src.open() as f:
    for raw in f:
        line=raw.strip()
        if line.startswith('by_i['):
            assert line not in by and re.fullmatch(r'by_i\[\d+\]',line)
            by[line]=[];tag=line
        elif line==')':tag=None
        elif tag and line!='(':
            x,y,p,q,m=line.split()
            by[tag].append((int(x),int(y),int(p),int(q),m))
assert len(by)==2048 and all(by.values())
assert all(min(v[1] for v in g)==0 and max(v[3] for v in g)==134784 for g in by.values())
width={n:max(z[2] for z in g)-min(z[0] for z in g) for n,g in by.items()}
info=dict(nets=len(by),single_column=sum(v==570 for v in width.values()),more_than_one_column=sum(v>570 for v in width.values()),
        non_m7=sum(any(v[4]!='M7' for v in g) for g in by.values()),widest_um=max(width.values())/1000,
        median_um=statistics.median(width.values())/1000,net_widest=max(width,key=width.get),
        note='Width is the union bounding box of a complete net in the initial five-iteration guide file. Guide rectangles cannot estimate actual wire detours exactly.')
dst.write_text(json.dumps(info,indent=2)+'\n');print(info)
