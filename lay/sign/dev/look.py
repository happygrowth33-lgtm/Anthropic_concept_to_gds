import os, sys
os.environ["MACROS"]="hbf_wr_dir"; sys.path.insert(0,"lay/sign/dev"); sys.dont_write_bytecode=True
import mdrc, drc_asap7 as d
d.start("lay/runs/hbf_wr_ctl_asap7_1000_cg/results/asap7/hbf_wr_ctl/base/6_final.gds"); u=d.DBU
print("extent", [v*u for v in mdrc.extent()], "places", [([v*u for v in b],t) for b,t in d.PLACES], "layers", d.LAYERS)
b,t=d.PLACES[0]; cx,cy=(b[0]+b[2])/2,(b[1]+b[3])/2; w=[round(v) for v in (cx-17/u,cy-17/u,cx+17/u,cy+17/u)]
d.hide(1); print({n: mdrc.Layer(None, mdrc.E.gds_layer(n,0,*w)).count() for n in d.LAYERS}); d.hide(0)

