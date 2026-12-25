"""What every correction is worth: the final model with one of them taken back."""
import sys, copy, json; sys.dont_write_bytecode=True
sys.path.insert(0,"dev/model")
from dataclasses import replace
import numpy as np
from step import modelfile as mf, step as st, flash
from step.step import Step, Experts
from step.package import Package
P=Package(); out={}
def us(m,c,p=P,n=128,skew=0.0): return Step(m,c,n,p,skew).best()["us"]
for f in ("minimax-m4","deepseek-v4.1-flash"):
    m=mf.load(f)
    for c in (114400,294000):
        b=us(m,c); e={"tok_s":round(128*mf.accepted(m)[0]*1e6/b),"ms":round(b/1e3,2)}
        def put(name,without): e[name]=round(100*(without/b-1),2)      # + : the step is shorter without the correction by this much in speed: effect = b/without-1
        def eff(name,without): e[name]=round(100*(without/b-1),2)       # effect of the correction on the speed in %
        s=Step(m,c,128,P)
        head=s.alone("output matrix",q=m["draft"]["tokens"])[0]; eff("a output matrix for drafted tokens",b-head)
        m2=copy.deepcopy(m); m2.get("kv",{}).pop("flash",None); eff("b key and value writes",us(m2,c))
        eff("c rewrites as built (64 at a time, 1,024 pages, 500k)",us(m,c,replace(P,plan="")))
        nw=us(m,c,replace(P,plan="")); e["c published 256 pages, 1M reads"]=round(100*(nw/us(m,c,replace(P,block=256,reads=1e6))-1),2)
        e["c 1,024 pages, 1M"]=round(100*(nw/us(m,c,replace(P,reads=1e6))-1),2); e["c 128 at a time"]=round(100*(nw/us(m,c,replace(P,units=128))-1),2)
        s2,r2,aside=st.spread(m,c,128,P); e["c spread, planes aside"]=(round(100*(nw/r2["us"]-1),2),aside)
        load=flash.busy(P,*s.flash_work()); e["c nobody plans, one channel"]=round(100*(nw/flash.unplanned(nw,load)-1),1); e["c nobody plans, all channels"]=round(100*(nw/flash.unplanned(nw,load,64)-1),1)
        q=replace(P,block=256,reads=1e6); l2=flash.busy(q,*Step(m,c,128,q).flash_work()); e["c nobody plans, one channel, published"]=round(100*(nw/flash.unplanned(nw,l2)-1),1); e["c nobody plans, all, published"]=round(100*(nw/flash.unplanned(nw,l2,64)-1),1)
        e["d 64 slots against 128"]=round(100*(b/us(m,c,replace(P,slots=64))-1),2)
        e["e all fixed weights in both dies"]=round(100*(b/us(m,c,replace(P,own=10**9))-1),2)
        e["e all fixed weights once per package"]=round(100*(b/us(m,c,replace(P,own=0))-1),2)
        e["e no traffic between the dies"]=round(100*(b/us(m,c,replace(P,faster=(("bridge",1e6),)))-1),2)
        e["g measured shares against 0, 0.5, 1"]=round(100*(us(m,c,replace(P,shares=(0.0,0.5,1.0)))/b-1),2)
        e["g waiting twice as long"]=round(100*(b/us(m,c,replace(P,latency=1.6))-1),2)
        L=st.LARGEST; st.LARGEST={k:0.0 for k in L}; st.crowd.cache_clear(); eff("S2 busiest stack, even choice",us(m,c)); st.LARGEST=L; st.crowd.cache_clear()
        for z in (.5,.8,1.0): e[f"S2 Zipf {z}"]=round(100*(b/us(m,c,skew=z)-1),2)
        e["FP8 64 -> 90 tiles"]=round(100*(b/us(m,c,replace(P,tiles=88))-1),2)
        e["control 60 us"]=round(100*(us(m,c,replace(P,control=0.0))/b-1),2)
        if m["moe"]["act"]!="fp4":
            m3=copy.deepcopy(m); m3["moe"]["act"]="fp4"; e["8-bit activations against 4-bit"]=round(100*(us(m3,c)/b-1),2)
        out[f"{f}@{c}"]=e; print(json.dumps({f"{f}@{c}":e},indent=1),flush=True)
json.dump(out,open("effects.json","w"),indent=1)
