"""Check the published Knowledge Space crosswalk and collect reverse links for the SDD browser."""
import argparse
from contextlib import closing
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import sqlite3
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LINKS = HERE/"knowledge.json"
REPO = "https://github.com/happygrowth33-lgtm/soc_knowledge_space"


def capture(repo, revision):
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Expected a full Git commit ID")

    def read(path):
        return subprocess.check_output(["git","-C",repo,"show",revision+":"+path])

    for renderer in ("planning.js","planning.css"):
        if (HERE/renderer).read_bytes()!=read("tools/"+renderer):
            raise ValueError("Review the shared planning renderer " + renderer)
    raw = read("wiki/sdd.csv")
    data = json.loads(read("data/sdd.json"))
    trace = ROOT/"trace.sqlite"
    if data["trace_sha256"] != sha256(trace.read_bytes()).hexdigest():
        raise ValueError("The pinned wiki covers a different trace database")
    with closing(sqlite3.connect(trace.as_uri()+"?mode=ro",uri=True)) as db:
        paths = {r[0]:r[1:] for r in db.execute("""select ip_id,domain,ard_id,soc_id,subsystem_id,
                    implementation_state,verification_state from sdd_path where role='primary'""")}
        shared = {k:set() for k in paths}
        for k,ss in db.execute("select ip_id,subsystem_id from sdd_path where role='shared'"):
            shared[k].add(ss)

    fields = ("domain","design_ard","design_soc","design_subsystem","implementation","verification_status")
    files = set(subprocess.check_output(["git","-C",repo,"ls-tree","-r","--name-only",revision,
                                        "wiki/trace","wiki/SDD.md"],text=True).splitlines())
    if "wiki/SDD.md" not in files:
        raise ValueError("No SDD summary in this wiki revision")
    pages, entries = {}, {}
    proposals = 0
    for row in csv.DictReader(io.StringIO(raw.decode())):
        k, area = row["id"], row["domain"]
        if row["link_state"]=="proposal" and k not in paths:
            proposals += 1
            continue
        if (k in entries or row["link_state"]!="linked" or row["design_review"]!=data["revision"]
                or tuple(row[f] for f in fields)!=paths[k]
                or set(filter(None,row["shared_subsystems"].split(", ")))!=shared[k]):
            raise ValueError("Inconsistent crosswalk for "+k)
        if area not in pages:
            pages[area] = read("wiki/sdd/"+area+".md").decode()
        if "\n## "+row["ip"]+"\n" not in pages[area]:
            raise ValueError("Missing wiki record for "+k)
        for level in ("ard","soc","subsystem","ip","verification"):
            if "wiki/trace/"+row[level]+".md" not in files:
                raise ValueError("Missing wiki trace for "+k+" "+level)
        entries[k] = [row[f] for f in ("domain","ard","soc","subsystem","ip","verification")]
    if entries.keys()!=paths.keys():
        raise ValueError("Incomplete IP coverage")
    return dict(repository=REPO, revision=revision, csv_sha256=sha256(raw).hexdigest(),
                proposals=proposals, paths=entries)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path, help="Local soc_knowledge_space checkout")
    parser.add_argument("--sync", metavar="REVISION",help="Refresh from a reviewed wiki commit")
    args = parser.parse_args()
    if args.sync:
        data = capture(args.repo, args.sync)
        LINKS.write_text(json.dumps(data,ensure_ascii=False,indent=1)+"\n")
    else:
        data = json.loads(LINKS.read_text())
        if capture(args.repo,data["revision"])!=data:
            raise ValueError("Reverse links differ from the reviewed wiki snapshot")
        changed = subprocess.check_output(["git","-C",args.repo,"diff","--name-only",data["revision"],
                                           "HEAD","--","wiki/sdd.csv","wiki/sdd","data/sdd.json"],text=True)
        if changed:
            raise ValueError("Review changes in Knowledge Space\n"+changed)
    print(data["revision"][:12],len(data["paths"]),"linked IPs,",data["proposals"],"wiki proposals")
