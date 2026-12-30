"""Read terminal connections, series resistance and total D_NET capacitance from OpenRCX."""
from collections import Counter
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import statistics


def sha(f):
    with f.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def spec(folder):
    p = {}
    with (folder/"pairs.tsv").open() as f:
        for row in csv.DictReader(f,delimiter="\t"):
            name = row["net"].replace("\\","")
            assert name not in p
            p[name] = {"u_strip:"+row["from"],"u_flash:"+row["to"]}
    plan = {}
    for line in (folder/"fix/plan.txt").read_text().splitlines():
        net, layer, *coords = line.split()
        x,y,u,v,lo,pivot,hi = map(int,coords)
        assert net not in plan
        if pivot:
            assert abs(x-u) == 64 and hi-lo >= 128 and layer == "M7"
            group = "bridge"
        elif lo:
            assert lo == hi and abs(x-u) > 64 and layer == "M7"
            group = "jog"
        else:
            assert x == u and not hi
            group = layer
        plan[net] = (group, x, u, lo, pivot, hi)
    assert p.keys() == plan.keys() and len(plan) == 2230
    assert Counter(row[0] for row in plan.values()) == {"M5":177, "M7":355, "jog":1152, "bridge":546}
    return p, plan


def spef(path, pins):
    raw = path.read_text()
    assert '*DESIGN "npu_channel"' in raw and '"PIN_CAP NONE"' in raw
    assert '*C_UNIT 1 PF' in raw and '*R_UNIT 1 OHM' in raw
    header,*nets = raw.split("\n*D_NET ")
    mapping = {}
    for line in header.split("*NAME_MAP\n")[1].split("*PORTS")[0].splitlines():
        if not line.strip():
            continue
        key, name = line.split()
        assert key not in mapping
        mapping[key] = name.replace("\\","")
    def actual(s):
        key, pin = s.split(":",1)
        return mapping[key]+":"+pin.replace("\\","")
    data = {}
    for section in nets:
        pre,rest = section.split("\n*CONN\n")
        key,cap = pre.split()
        name = mapping[key]
        assert name not in data
        conn,rest = rest.split("\n*CAP\n")
        caps,rest = rest.split("\n*RES\n")
        entries = [s.split() for s in conn.splitlines()]
        assert len(entries)==2 and all(item[0]=="*I" for item in entries)
        assert {actual(item[1]) for item in entries} == pins[name], name
        assert {item[2] for item in entries} == {"I","O"}
        source, = [actual(item[1]) for item in entries if item[2]=="O"]
        # The two terminals collapse to one series segment on this short seam.
        edge, = rest.split("\n*END")[0].splitlines()
        _, a, b, resistance = edge.split()
        assert {actual(a),actual(b)} == pins[name]
        total, ground, cc = float(cap)*1000, 0, 0
        for row in caps.splitlines():
            fields = row.split()
            assert len(fields) in (3,4)
            value = 1000*float(fields[-1])
            assert value >= 0
            if len(fields)==3:
                assert actual(fields[1]) in pins[name]
                ground += value
            else:
                assert sum(actual(v) in pins[name] for v in fields[1:3])==1
                cc += value
        assert math.isclose(ground+cc,total,rel_tol=2e-5), (name,total,ground+cc)
        assert math.isfinite(float(resistance)) and float(resistance)>0 and total>0
        data[name] = dict(source=source, r_ohm=float(resistance), total_fF=total, ground_fF=ground, mutual_fF=cc)
    assert data.keys()==pins.keys()
    return data


def review(layout, rc, out):
    pins, plan = spec(layout)
    before, after = (spef(rc/(case+".spef"),pins) for case in ("original","repaired"))
    measures = ["r_ohm","total_fF","ground_fF","mutual_fF"]
    rows = []
    for name,(kind,x,u,lo,p,hi) in sorted(plan.items()):
        a,b = before[name],after[name]
        assert a["source"] == b["source"]
        row = dict(net=name,kind=kind,driver=a["source"],x_strip_nm=x,x_flash_nm=u,
                   lower_track_nm=lo,via_x_nm=p,upper_track_nm=hi)
        for k in measures:
            row["old_"+k] = a[k]
            row["new_"+k] = b[k]
            row["delta_"+k] = round(b[k]-a[k],9)
        rows.append(row)
    with (out/"paths.csv").open("w",newline="") as f:
        w = csv.DictWriter(f,fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    groups = {}
    for label in ("all","bridge","unchanged","jog","M7","M5"):
        selection = [v for v in rows if label in ("all",v["kind"]) or
                     (label=="unchanged" and v["kind"]!="bridge")]
        summary = dict(nets=len(selection))
        for metric in measures:
            delta = [v["delta_"+metric] for v in selection]
            old = statistics.fmean(v["old_"+metric] for v in selection)
            new = statistics.fmean(v["new_"+metric] for v in selection)
            summary[metric] = dict(mean_original=round(old,8), mean_repaired=round(new,8),
                change_pct=round(100*(new-old)/old,4) if old else None,
                lower=sum(d<0 for d in delta), equal=delta.count(0), higher=sum(d>0 for d in delta),
                min_delta=min(delta), max_delta=max(delta), max_net=selection[delta.index(max(delta))]["net"])
        groups[label] = summary
    result = dict(scope="Channel wires only. Same 5-bit strip and routed flash LEFs with M8/M9 power. Pin capacitances excluded. Couplings contribute to the total on both nets.",
                  input_sha256={p.name:sha(p) for p in [rc/"original.spef",rc/"repaired.spef",layout/"npu_flash_end.lef",layout/"npu_strip.lef",layout/"pairs.tsv",layout/"fix/plan.txt"]},
                  groups=groups,paths_sha256=sha(out/"paths.csv"))
    (out/"comparison.json").write_text(json.dumps(result,indent=2)+"\n")
    return groups


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("layout","rc","out"):
        p.add_argument(k,type=Path)
    a=p.parse_args()
    result=review(a.layout,a.rc,a.out)
    for key in ["all","bridge","unchanged"]:
        print(key, result[key]["nets"], result[key]["r_ohm"], result[key]["total_fF"])
