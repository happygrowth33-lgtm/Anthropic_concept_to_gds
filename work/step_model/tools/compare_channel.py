"""Closed form for the experts of a layer (class Experts in model/step/step.py) against model/channel.c, over packages, pauses of 0.1 to 1.5 times the read time and rings.
Equal layers, one after the other. python work/step_model/tools/compare_channel.py FOLDER   FOLDER holds model/, "." for the repository. Needs the version with one expert tile."""
import sys, json, copy, itertools, time; sys.dont_write_bytecode=True
sys.path.insert(0,sys.argv[1]+"/model")
import numpy as np
import package_model as pm
from step import modelfile as mf
from step.package import Package
from step.step import Step, Experts
out=[]; t0=time.process_time()
for name,short in (("minimax-m4","m4"),("deepseek-v4.1-flash","v41f")):
    m=mf.load(name)
    for flash,hbm,high in ((4,8,16),(6,6,16),(8,4,16),(8,4,8),(3,8,16),(4,4,16)):
        for fp4,pins in itertools.product((2,1),(0,1,2,8,24)):
            p=Package(plan="",flash=flash,hbm=hbm,high=high,fp4=fp4,pins=pins); per=m["moe"]["experts"]//p.groups
            if pins>per*7//8: continue
            s=Step(m,294000,128,p); kind=s.streams[-1]; e=copy.copy(s.keep(Experts,kind,s.q))
            e.sums=e.network=e.results=e.beside=e.data=0.0; e.ways=[(0.0,0.0,256e3*p.fp4*s.channels)]; e.b_rate=256e3*s.channels; e.slow=max(1/e.b_rate,1/s.rd)
            for f in (0.1,0.3,0.6,1.0,1.5):
                g=f*e.read; best=None
                for ring in sorted({min(x,g*s.stream,g*s.wr) for x in (*e.rings,0.1*e.fresh,0.3*e.fresh,0.5*e.fresh) if x<=e.most}):
                    t=float(e.time(g,ring)[0]); 
                    c=pm.channel([g]*12,per,ring>0,(s.rd/s.channels,s.wr/s.channels),ring/s.channels+1,link=s.stream/s.channels,tr=2.0,dt=e.read/1000,warm=4,m=pm.MODELS[short],share=[min(1.0,ring/g/s.wr)]*12,slots=p.slots,tiles=p.fp4,pins=p.pins)["layer_us"]
                    x=dict(model=short,pack=(flash,high,hbm),fp4=fp4,pins=pins,gap=f,ring=round(ring/e.fresh,3),closed=t,c=c,err=t/c-1,read=e.read,part=e.fresh/s.channels/(per-pins)/2,rd=s.rd/s.channels,wr=s.wr/s.channels)
                    out.append(x)
                    if best is None or t<best["closed"]-1e-9: best=x
                best["best"]=1
print(len(out),"cases, CPU s",round(time.process_time()-t0,1))
def show(rows,what):
    err=[abs(x["err"]) for x in rows]; print(f"{what}: {len(rows)} cases, mean {100*np.mean(err):.2f} %, worst {100*max(err):.2f} %, above 1.5 %: {sum(x>0.015 for x in err)}; most optimistic {100*min(x['err'] for x in rows):+.2f}, most pessimistic {100*max(x['err'] for x in rows):+.2f}")
show(out,"all"); show([x for x in out if x.get("best")],"best ring")
for pack in sorted({x["pack"] for x in out}):
    for f in (2,1): show([x for x in out if x["pack"]==pack and x["fp4"]==f and x.get("best")],f"{pack} {f} tiles")
for x in sorted((x for x in out if x.get("best")),key=lambda x:-abs(x["err"]))[:14]: print({k:(round(v,3) if isinstance(v,float) else v) for k,v in x.items()})
