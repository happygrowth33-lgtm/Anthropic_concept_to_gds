"""Use the verified GDS projection for neighborhoods of three candidate flops."""
from pathlib import Path
import sys,csv,re
if not __debug__:raise RuntimeError()
here=Path(__file__).resolve().parent
src=here.parents[2]/'enable/local.c'
with Path(sys.argv[1]).open() as f:
 rows=[p for p in csv.DictReader(f) if p['right_cell'].startswith('FILLER')]
assert len(rows)==3 and all(r['orient']=='N' for r in rows)
expr=[]
for r in rows:
 x,y=int(r['reg_x_nm']),int(r['reg_y_nm'])
 box=[x-3650,y-3550,x+4800,y+3850]
 expr.append('touches(b,(Box){'+','.join(str(v*4) for v in box)+'})')
code=src.read_text()
assert code.count('touches(b,keep)')==2
code=code.replace('the four buffer neighborhoods','the three DFF neighborhoods')
code=re.sub(r'^static const Box keep = .*?;$','',code,flags=re.M)
code=code.replace('touches(b,keep)','('+'||'.join(expr)+')')
Path(sys.argv[2]).write_text(code)
