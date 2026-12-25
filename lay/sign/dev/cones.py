# cones of the open outputs: how many gates and inputs, how much both have in common
import sys, collections, re
sys.setrecursionlimit(10**6)
def read(p):
    t=open(p).read().replace("\\\n"," "); g={}; ins=[]; outs=[]; cur=None
    for l in t.split("\n"):
        if l.startswith(".inputs"): ins=l.split()[1:]
        elif l.startswith(".outputs"): outs=l.split()[1:]
        elif l.startswith(".names"): w=l.split()[1:]; cur=w[-1]; g[cur]=(w[:-1],[])
        elif l and l[0]!=".": g[cur][1].append(l)
    return ins,outs,g
ia,oa,ga=read(sys.argv[1]); ib,ob,gb=read(sys.argv[2]); I=set(ia)
def cone(g,o):
    seen=set(); st=[o]
    while st:
        n=st.pop()
        if n in seen: continue
        seen.add(n)
        if n in g and n not in I: st+=g[n][0]
    return seen
kinds=collections.defaultdict(list)
for o in oa:
    a=cone(ga,o); b=cone(gb,o); a.discard(o); b.discard(o); i=a&I; j=b&I
    kinds[re.sub(r"\d+","#",o)].append((len(a-I),len(b-I),len(i),len(j),len((a&b)-I),o))
for k,v in sorted(kinds.items(), key=lambda x:-len(x[1])):
    v.sort(); print(f"{k[:60]:60s} {len(v):4d}  smallest a {v[0][0]} b {v[0][1]} inputs {v[0][2]}/{v[0][3]} common {v[0][4]} {v[0][5]}   largest {v[-1][0]} {v[-1][1]} {v[-1][2]} common {v[-1][4]}")
