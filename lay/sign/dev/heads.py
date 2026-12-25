import sys, re, glob, json; S="$S"; sys.path.insert(0,S+"/lay/flow"); import gate_test as g
seen=set(); same=0
for r in sorted(glob.glob(S+"/lay/runs/*/sources.json")):
    run=r.split("/")[-2]
    try:
        b=json.load(open(S+f"/lay/jobs/{run}.json"))["block"]; f=[x for x in json.load(open(r)) if x.endswith("/"+b+".sv")]; t=open(S+f"/lay/runs/{run}/src/{f[0]}").read(); h,_,_=g.head_of(t,b)
    except Exception as e: print(run[:60], repr(e)[:90]); continue
    if h in seen: continue
    seen.add(h)
    a=re.findall(r"^\s*output\s+(?:wire|logic|reg)?\s*(\S.*?)??\s*(\w+)\s*,?\s*(?://.*)?$", h, re.M); a=[(re.sub(r"\s+"," ",d).strip(),n) for d,n in a]
    try: p=g.ports(h)
    except AssertionError as e: print(run[:60], e); continue
    n=[(d,x) for w,d,x in p if w=="output"]; pp=[(x,v.strip()) for x,v in re.findall(r"^\s*parameter\s+(?:[\w:]+\s+)*?(?:\[[^\]]*\]\s*)?(\w+)\s*=\s*([^,/\n]+)", h, re.M)]
    if a!=n or pp!=g.parameters(h): print(run[:60], "outputs", len(a), len(n), [x for x in n if x not in a][:3], [x for x in a if x not in n][:3], "parameters", [x for x in g.parameters(h) if x not in pp][:3], [x for x in pp if x not in g.parameters(h)][:3])
    else: same+=1
print("same as before:", same, "of", len(seen))
