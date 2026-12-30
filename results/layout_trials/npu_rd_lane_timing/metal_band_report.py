"""Summarize only completed OpenROAD checks of a full database, with overlapping boxes in database units."""
from collections import Counter
import csv
import json
from pathlib import Path
import re
import shutil
import sys
from metal_route_report import sha, manifest


def verify_stripe(root, i, total):
    flag = root/f"idx-{i}.ok"
    proof = manifest(flag)
    files = {Path(name).name:Path(name) for h,name in (s.split("  ",1) for s in flag.read_text().splitlines())}
    rpt = files[f"stripe{i:03d}.drc"]
    log = files["run.log"]
    assert rpt.parent==log.parent and rpt.parent.parent.resolve()==root.resolve()
    assert all(proof[k]==sha(p) for k,p in files.items())
    text = log.read_text()
    assert "stopping only this trial" not in text and "[ERROR" not in text
    assert re.search(r"^finished 0 peak MiB ",text,re.M)
    n = int(re.search(r"^STRIPES_FINISHED (\d+)$",text,re.M)[1])
    lines = text.splitlines()
    assert n==len(re.findall(r"^STRIPE_COMPLETE ",text,re.M))==len(re.findall(r"^STRIPE_BEGIN ",text,re.M))
    assert all(lines.count(x)==1 for x in ["OPENDB_ROUTED 1","PLACEMENT_CHECKED","AREA_DBU 0 0 158976 1021248","NPU_COMPONENTS 142467"])
    assert re.search(r"^Number of components:\s+142467$",text,re.M)
    assert "PREFILL_ONLY" not in text
    y1,y2 = (1021248*k//total for k in (i,i+1))
    low,high=max(0,y1-1200),min(1021248,y2+1200)
    begin = f"STRIPE_BEGIN {i} {total} core={y1},{y2} box=0 {low} 158976 {high}"
    end = f"STRIPE_COMPLETE {i} bytes={rpt.stat().st_size}"
    assert lines.count(begin)==lines.count(end)==1 and lines.index(begin)<lines.index(end)
    lengths = re.findall(r"^(M[2-7])\s+(\d+\.\d+)um\s+\d+%", text, re.M)
    assert [name for name,value in lengths]==[f"M{k}" for k in range(2,8)]
    raw = rpt.read_text()
    entries = [e.strip() for e in re.split("(?=^violation type:)",raw,flags=re.M) if e.strip()]
    assert not raw or (entries and all(e.startswith("violation type:") and "bbox =" in e for e in entries))
    row=dict(index=i, start_nm=y1, end_nm=y2, checked_from_nm=low, checked_to_nm=high,
             reports=len(entries),report_sha256=proof[rpt.name],log_sha256=proof["run.log"])
    return row, entries, {k:float(v) for k,v in lengths}, rpt, log


def pieces(folder, index, total):
    """Allow a dense region to be covered by two independently checked halves."""
    flag=folder/f'idx-{index}.ok'
    proof=manifest(flag)
    if 'run.log' in proof:
        assert set(proof)=={'run.log',f'stripe{index:03d}.drc'}
        piece=verify_stripe(folder,index,total)
        piece[0]['partition']=total
        return [piece]
    assert total in (48,96,192)
    child=folder.parent/f'bands{total*2}'
    assert (child/'inputs.sha256').read_bytes()==(folder/'inputs.sha256').read_bytes()
    flags=[child/f'idx-{j}.ok' for j in (index*2,index*2+1)]
    assert flag.read_text()==''.join(f'{sha(f)}  {f}\n' for f in flags)
    parts=[]
    for j in (index*2,index*2+1):
        parts.extend(pieces(child,j,total*2))
    assert parts[0][0]['start_nm']==1021248*index//total
    assert parts[-1][0]['end_nm']==1021248*(index+1)//total
    for a,b in zip(parts,parts[1:]):
        assert a[0]['end_nm']==b[0]['start_nm']
        assert a[0]['checked_to_nm']-b[0]['checked_from_nm']==2400
    return parts


def join_regions(base,index,total):
    """Validate both underlying checks before recording a parent checksum list."""
    assert total in (48,96,192) and 0<=index<total
    db=base/'6_final.odb'
    folder=base/f'bands{total}'
    child=base/f'bands{total*2}'
    assert (child/'inputs.sha256').read_bytes()==(folder/'inputs.sha256').read_bytes()
    manifest_text=(folder/'inputs.sha256').read_text().splitlines()
    assert f'{sha(db)}  {db}' in manifest_text
    script=Path(__file__).resolve().with_name('metal_bands.tcl')
    script_paths=[Path(line.split('  ',1)[1]) for line in manifest_text if line.endswith('metal_bands.tcl')]
    assert len(script_paths)==1 and script_paths[0].samefile(script)
    assert f'{sha(script)}  {script_paths[0]}' in manifest_text
    files=[child/f'idx-{j}.ok' for j in (2*index,2*index+1)]
    hashes=''.join(f'{sha(f)}  {f}\n' for f in files)
    halves=[pieces(child,j,2*total) for j in (2*index,2*index+1)]
    left,right=halves[0][-1][0],halves[1][0][0]
    assert left['end_nm']==right['start_nm'] and left['checked_to_nm']-right['checked_from_nm']==2400
    assert halves[0][0][0]['start_nm']==1021248*index//total
    assert halves[1][-1][0]['end_nm']==1021248*(index+1)//total
    assert all(p[2]==halves[0][0][2] for h in halves for p in h)
    flag=folder/f'idx-{index}.ok'
    if flag.exists():
        assert flag.read_text()==hashes
    else:
        tmp=flag.with_suffix('.tmp')
        tmp.write_text(hashes)
        tmp.replace(flag)
    print('Verified nested area',index,'of',total,'from',len(pieces(folder,index,total)),'checks')


def collect(base, db_sha, dest, total=48):
    root = base / f"bands{total}"
    records = [s.split("  ",1) for s in (root/"inputs.sha256").read_text().splitlines()]
    hashes = {Path(p).resolve():h for h,p in records}
    database = base if (base/"comparison.json").is_file() else base/"physical"
    assert hashes[(database/"6_final.odb").resolve()]==db_sha
    runner = Path(__file__).resolve().with_name("metal_bands.tcl")
    assert hashes[runner]==sha(runner)
    dest.mkdir(parents=True,exist_ok=True)
    records=[]
    per_stripe={}
    distinct=Counter()
    lengths=None
    for i in range(total):
        if not (root/f"idx-{i}.ok").is_file():
            continue
        local=Counter()
        for row,entries,wires,rpt,log in pieces(root,i,total):
            assert lengths is None or lengths==wires
            lengths=wires
            row['parent_index']=i
            records.append(row)
            # Count exact markers of overlapping windows only once at their
            # largest observed in-window multiplicity.
            local |= Counter(entries)
            if entries:
                prefix='' if total==row['partition'] else f"bands{row['partition']}-"
                shutil.copyfile(rpt,dest/(prefix+rpt.name))
            shutil.copyfile(log,dest/("run-"+row["log_sha256"][:16]+".log"))
        distinct |= local
        per_stripe[i]=sum(local.values())
    assert records
    with (dest/"stripes.csv").open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(records[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(records)
    done=set(per_stripe)
    full=done==set(range(total))
    if full:
        assert records[0]['start_nm']==0 and records[-1]['end_nm']==1021248
        assert all(a['end_nm']==b['start_nm'] for a,b in zip(records,records[1:]))
    assert all(a['end_nm']<=b['start_nm'] for a,b in zip(records,records[1:]))
    by_type=Counter(e.splitlines()[0].split(": ",1)[1] for e in distinct.elements())
    pct=sum(r['end_nm']-r['start_nm'] for r in records)*100/1021248
    result=dict(odb_sha256=db_sha, design_is_routed=True, check_placement=True, checked_placement_instances=142467,
                check_stage="Merged OpenDB with all cells. Full physical database for each overlapping region.",
                checked_stripes=len(done),physical_checks=len(records),total_stripes=total,covered_percent=round(pct,2),
                full_coverage=full,missing=sorted(set(range(total))-done),
                per_stripe=per_stripe, checked_markers=sum(distinct.values()),
                route_drc=sum(distinct.values()) if full else None,violations_by_rule=dict(by_type),
                wirelength_um=round(sum(lengths.values()),2),layer_um=lengths)
    (dest/'report.json').write_text(json.dumps(result,indent=2)+"\n")
    return result


def main(root):
    dest=Path(__file__).resolve().parent/"measured"/"spacing"
    latest=root/"r2"
    current=json.loads((latest/"comparison.json").read_text())
    actual=sha(latest/"6_final.odb")
    assert current["odb_sha256"]==actual
    control=json.loads((root/"native/comparison.json").read_text())
    geometry=json.loads((latest/"geometry.json").read_text())
    assert geometry["control_geometry_equal"] and geometry["other_records_identical"]
    assert geometry["sha256"]["shifted"]==sha(latest/"6_final.gds")
    for source,name in [(root/"native","comparison.json"),(root/"native","paths.tsv"),
                        (latest,"comparison.json"),(latest,"paths.tsv"),(latest,"geometry.json"),
                        (latest/"check","sides.json"),(latest/"check","connect.json"),(latest,"rcx.log")]:
        shutil.copyfile(source/name,dest/("control_"+name if source==root/"native" else name))
    for tag,source,db_sha in [
        ("series",root,manifest(root/"physical/def.compare")["6_final.odb"]),
        ("control",root/"native",control["native_odb_sha256"]),
        ("shifted",latest,actual)]:
        x=collect(source,db_sha,dest/tag)
        if tag=="series":
            y=collect(source,db_sha,dest/"repeat",49)
            assert y["per_stripe"]=={20:47,38:106} and x["per_stripe"]=={15:0,20:47,31:0,37:106}
            for i,j in ((20,20),(37,38)):
                assert sha(dest/tag/f"stripe{i:03d}.drc")==sha(dest/"repeat"/f"stripe{j:03d}.drc")
        elif tag=="control":
            assert x["per_stripe"]=={15:0,20:2,31:0,37:0}
        elif x["full_coverage"]:
            (dest/"metal_route_check.json").write_text(json.dumps(x,indent=2)+"\n")
        print(tag,x["checked_stripes"],x["checked_markers"],x["wirelength_um"],x["route_drc"])


if __name__=="__main__":
    if sys.argv[1]=='join':
        join_regions(Path(sys.argv[2]),int(sys.argv[3]),int(sys.argv[4]))
    else:
        main(Path(sys.argv[1]))
