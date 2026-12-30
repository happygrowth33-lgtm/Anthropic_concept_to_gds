"""Audit all emitted wires of the paired RCX sensitivity test and the C3 timing runs."""
from collections import Counter,defaultdict
import json,re,itertools,csv
from pathlib import Path
import sys
from paths import digest,nets
if not __debug__: raise ValueError("Enable assertions")

def tip_audit(tsv,ref,other,alias):
    changes=defaultdict(list)
    count=0
    for raw,key,use,metal,t,a,u,v in csv.reader(open(tsv),delimiter='\t'):
        b=u if alias=="control" else v
        x,y,p,q=(a,t,b,"*") if metal=="M4" else (t,a,"*",b)
        changes[raw].append(f"      NEW {metal} ( {x} {y} 0 ) ( {p} {q} 0 )")
    for (n,l),(m,r) in zip(nets(ref),nets(other),strict=True):
        assert n==m
        count+=1
        if n in changes:
            assert l.endswith(" ;\n")
            l=l[:-3]+"\n"+"\n".join(changes.pop(n))+" ;\n"
        assert l==r,(n,repr(l[-130:]),repr(r[-130:]))
    assert not changes and count==29430
    print(alias,count,"nets verified")
    return dict(design=digest(ref),model=digest(other),nets=count)

def metrics(path):
    log=path.read_text()
    assert "TRUNK_TIMING " in log and "WINDOW_COMPLETE " in log and 'finished 0 peak' in log
    props={k:float(v) for k,v in re.findall(r'^SIGNOFF \S+ npu_flash_end \w+ (\w+) ([-0-9.]+)$',log,re.M)}
    assert props["check_ps"]==1000
    props.update({f"negative_{mode}":int(n) for mode,n in re.findall(r'^NEG_TOTAL (max|min) (\d+)$',log,re.M)})
    nearest={m:dict(slack_ps=float(s),src=a,dst=b) for m,s,a,b in re.findall(r'^NEAREST (max|min) 1 (\S+) (\S+) (\S+)$',log,re.M)}
    links=re.findall(r'^PAIR (?:outbound|inbound) .+$',log,re.M)
    assert len(links)==6064
    return dict(metrics=props,worst=nearest,queries=len(links),sha256=digest(path))

def report(where,base,work,dest):
    parent=base/"6_final.def"
    cand=work/"c3/6_final.def"
    data={"layout":"e199964b7bde9cef","accepted":False,"cells":358799,"nets":29430,
        "netlist":digest(base/"6_final.v"), "odb":digest(work/"c3/6_final.odb"),
        "def":digest(cand),"control_def":digest(parent),"sdc":digest(base/"6_final.sdc"),
        "extraction":json.load(open(where/"spef.json")),"corners":{}}
    assert data["netlist"]==digest(work/"c3/6_final.v")
    assert data["def"]==json.load(open(where/"matched.json"))["trial_def"]
    assert data["extraction"]["same_except_date"] is True
    groups=defaultdict(list)
    for c in ('FF','TT','SS'):
        prior=dest/(c+'.log')
        current=where/(c+'.log')
        row=metrics(current)
        assert 'C3_TIMING '+c in current.read_text() and len(row['worst'])==2
        def records(path):
            return [line for line in path.read_text().splitlines() if line.startswith(("SIGNOFF ","NEG ","NEG_TOTAL ","PAIR ","PAIR_TOTAL "))]
        assert records(prior)==records(current)
        row["same_signoff_and_query_records"]=True
        row["parent_log"]=digest(prior)
        data["corners"][c]=row
        for mode,s,a,b in re.findall(r'^NEG (max|min) (\S+) (\S+) (\S+)$',current.read_text(),re.M):
            assert c=='SS' and mode=='max'
            key=tuple(re.sub(r'\[\d+\]','[]',name) for name in (a,b))
            groups[key].append(float(s))
    assert sum(map(len,groups.values()))==data["corners"]["SS"]["metrics"]["negative_max"]==443
    with (where/'ss-groups.csv').open('w') as f:
        w=csv.writer(f)
        w.writerow(['start','end','count','worst_ps','best_ps'])
        for (src,dst),slacks in sorted(groups.items(),key=lambda item: -len(item[1])):
            w.writerow([src,dst,len(slacks),min(slacks),max(slacks)])
    data["sensitivity"]={}
    for v,p in [('control',parent),('candidate',cand)]:
        if (where/(v+'.ok')).exists():
            data["sensitivity"][v]=tip_audit(where/'tips.tsv',p,work/(v+'.def'),v)
        if (where/(v+'-FF.ok')).exists():
            data["sensitivity"][v]['ff']=metrics(where/(v+'-FF.log'))
    if (where/'paired.json').exists():
        data["sensitivity"]["comparison"]=json.load(open(where/'paired.json'))
    print('Corners and nominal SPEF matched. SS groups',len(groups))
    (where/'timing.json').write_text(json.dumps(data,indent=2)+"\n")
if __name__=='__main__':report(*map(Path,sys.argv[1:]))
