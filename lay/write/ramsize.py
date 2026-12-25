import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lay/flow"))
import ram_macro as r, math
wr = {"claim":(6,74,0,1),"time":(6,32,0,1),"who":(10,16,0,1),"st":(10,9,0,1),"un":(10,10,0,1),"idn":(10,10,0,1),"free":(10,10,0,1),"first":(6,10,0,1),
      "la":(12,11,0,4),"info":(8,30,0,1),"data":(11,512,0,2),"flist":(8,14,0,1),"there":(6,64,1,1)}
blk = {"plr":(7,37,0,1),"map":(12,31,0,2),"fl":(12,3,0,2),"mpl":(12,26,0,2),"ueb":(12,3,0,2),"pst_main":(12,21,0,2),"pst_x":(9,21,0,2),"rdc_main":(12,20,0,2),"rdc_x":(9,20,0,2)}
for nm, d in (("hbf_wr_core",wr),("hbf_blk",blk)):
    tot=0
    for k,(aw,dw,m,cnt) in d.items():
        n=math.ceil(dw/132); b=math.ceil(dw/n); w,h=r.size(1<<aw,b,m); tot+=w*h*n*cnt
        print(f"{nm:12} {k:9} {1<<aw:5} x {dw:3}{'m' if m else ' '} : {n*cnt} of ram2p_{1<<aw}x{b}{'m' if m else ''}  {w:8.3f} x {h:8.3f} = {w*h:8.0f} each")
    print(nm,"memories",round(tot),"um2")
