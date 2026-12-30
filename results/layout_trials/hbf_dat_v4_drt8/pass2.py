"""Apply independent candidates around and above the routed SRAM edge."""
from selected import update,ref,base,create
from power import bypass
from pathlib import Path
import sys,hashlib
edits={
'net30675':('d-p50',[9,21,22,26,*range(29,39),48,61,62,63,64,*range(69,77)]),
'net21600':('a-p50',[*range(10,15),*range(16,23),24,*range(38,43),*range(44,51),56]),
'u_wr.u_ld.u_enc1.i_data[69]':('e-p50',[10,11,12,16,24,27,28,35]),
'u_wr.u_ld.u_enc1.i_data[95]':('f-p38',[19,42,43,44,46,70,90,91,92,96])}
def attempt(net,body):
    assert hashlib.sha256(body.encode()).hexdigest()==ref[net]
    if net not in edits:return bypass(net,body)
    path,drop=edits[net]
    points=[tuple(map(int,s.split())) for s in (base/(path+'.txt')).read_text().splitlines()]
    return update(body,drop,points)
if __name__=='__main__':create(*map(Path,sys.argv[1:]),attempt)
