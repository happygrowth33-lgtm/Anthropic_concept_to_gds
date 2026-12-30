"""Use only the bypass which removes contact with the M6 supply."""
from selected import change,create
from pathlib import Path
import sys
def bypass(name,body):
    if name=='u_wr.u_ld.u_enc0.i_data[78]':return change(name,body)
    return body
if __name__=='__main__':create(*map(Path,sys.argv[1:]),bypass)
