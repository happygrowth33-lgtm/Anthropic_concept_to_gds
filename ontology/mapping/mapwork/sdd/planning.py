"""Verify the Knowledge Space planning snapshot. Join to trace.sqlite without modifying it."""
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

HERE = Path(__file__).resolve().parent
FILE = HERE / "planning.json"
TRACE = HERE.parents[1] / "trace.sqlite"
REPO = "https://github.com/happygrowth33-lgtm/Anthropic_concept_to_gds/blob/"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def validate(snapshot, trace=TRACE):
    data = snapshot["data"]
    require(re.fullmatch("[a-f0-9]{40}", snapshot["revision"]), "Invalid planning revision")
    require(data["schema"] == 1 and data["trace_sha256"] == sha256(trace.read_bytes()).hexdigest(),
            "Planning catalog references a different trace database")
    for field in ("design", "review"):
        require(re.fullmatch("[a-f0-9]{40}", data[field]), "Invalid design revision")
    plans, ips = data["plans"], data["ips"]
    raw = (json.dumps(data, ensure_ascii=False, indent=1)+"\n").encode()
    require(sha256(raw).hexdigest()==snapshot["sha256"], "Planning snapshot digest mismatch")
    with closing(sqlite3.connect(trace.as_uri()+"?mode=ro", uri=True)) as db:
        base = {k: values for k, *values in db.execute(
            "select ip_id,domain,implementation_state,verification_state from sdd_ip")}
        rtl = set(db.execute("""select criterion_id,path,line_number from acceptance_source
                                where path glob 'rtl/*.sv'"""))
        layouts = set(db.execute("select criterion_id,source_path,block,relation from sdd_layout_link"))
        checks = dict((k, (n, passes)) for k,n,passes in db.execute(
            "select criterion_id,count(*),sum(result='pass') from acceptance_item group by 1"))
        evidence = Counter(k for k, in db.execute("select criterion_id from sdd_proof"))
        tests = set(db.execute("""select criterion_id,condition_id,test_id,outcome,evaluated_under,
               case when path like 'mapwork/%' or path like 'generated/%'
                    then 'ontology/mapping/'||path else path end from sdd_proof"""))
        expected = set(db.execute("select ip_id,subsystem_id,role from sdd_path"))
    require(base.keys() <= ips.keys(), "Plan missing for a reviewed IP")
    actual_tests = set()
    members = defaultdict(list)
    actual_rtl, actual_layout, paths = set(), set(), set()
    for k,r in ips.items():
        require(r["id"] == k and re.fullmatch(r"IP-[\w.-]+", r["ip"]), "Invalid planning IP")
        roles = Counter(a["role"] for a in r["plans"])
        if k in base:
            require(base[k] == [r["domain"],r["implementation"],r["verification_status"]]
                    and roles["primary"] == 1 and not (roles.keys()-{"primary","shared"}),
                    "Planning decision mismatch for "+k)
        else:
            require(roles == {"proposed":1} and r["implementation"] == "unassessed"
                    and not r["rtl"] and not r["tests"], "Unexpected proposal evidence for "+k)
        require((r["conditions"],r["passed"]) == checks.get(k,(0,0)) and
                r["evidence_rows"] == evidence[k], "Planning coverage mismatch for "+k)
        for a in r["plans"]:
            mid = a["plan"]
            require(mid in plans and plans[mid]["state"] == ("draft" if k in base else "proposed"),
                    "Incorrect plan scope for "+k)
            if k in base:
                require((k,a["basis"],a["role"]) in expected or
                        (a["role"]=="shared" and (k,a["basis"],"primary") in expected),
                        "Incorrect design allocation for "+k)
                paths.add((k,a["basis"],a["role"]))
            members[mid].append(k)
        for s in r["rtl"]:
            require(s["url"] == REPO+data["design"]+"/"+s["path"]+"#L"+str(s["line"]),
                    "Unexpected RTL anchor for "+k)
            actual_rtl.add((k,s["path"],s["line"]))
        for t in r["tests"]:
            require(t["url"].startswith(REPO+data["review"]+"/"), "Unexpected evidence URL")
            actual_tests.add((k,t["condition_id"],t["test"],t["outcome"],t["evaluated_under"],
                              t["url"].removeprefix(REPO+data["review"]+"/")))
        for b in r["physical"]:
            require(not b["report_url"] or b["report_url"].startswith(REPO), "Unexpected layout URL")
        actual_layout.update((k,b["path"],b["block"],b["relation"]) for b in r["layout"])
    require(tests == actual_tests, "Planning test links differ from the reviewed evidence")
    require(rtl == actual_rtl and layouts == actual_layout and expected <= paths,
            "Planning RTL, physical links or design assignments differ")
    for mid,p in plans.items():
        require(re.fullmatch("MA-[A-Z0-9-]+", mid) and p["id"] == mid and
                re.fullmatch("[a-f0-9]{64}", p["revision"]), "Invalid plan ID or version")
        require(p["members"] and sorted(members[mid]) == sorted(p["members"])
                and len(set(p["members"])) == len(p["members"]), "Invalid plan membership "+mid)
        require(not p["reference"] or p["reference"].startswith(REPO+data["design"]+"/docs/design/"),
                "Unexpected design reference")
    return snapshot


def capture(repo):
    """Read only committed data from the peer. Keep the previous pin on unrelated pushes."""
    def git(*args):
        return subprocess.check_output(["git", "-C", repo, *args])
    revision = git("rev-parse","HEAD").decode().strip()
    raw = git("show",revision+":planning/catalog.json")
    pinned = json.loads(FILE.read_text()) if FILE.exists() else None
    if pinned and sha256(raw).hexdigest() == pinned["sha256"]:
        require(pinned["data"] == json.loads(raw), "Planning snapshot content changed")
        revision = pinned["revision"]
        require(git("show",revision+":planning/catalog.json") == raw, "Planning pin mismatch")
    result = validate(dict(revision=revision,sha256=sha256(raw).hexdigest(),data=json.loads(raw)))
    pages = set(git("ls-tree","-r","--name-only",revision,"wiki/microarchitecture").decode().splitlines())
    for mid in result["data"]["plans"]:
        require("wiki/microarchitecture/"+mid+".md" in pages, "Missing plan page "+mid)
    return result


def attach(db, snapshot):
    """Session-local engineering views, scoped by plan AND IP."""
    db.executescript("""
        CREATE TEMP TABLE micro_architecture(id TEXT PRIMARY KEY,title,state,revision,interface,data_flow,control_review,reference);
        CREATE TEMP TABLE ma_allocation(ip_id,plan,role,basis,PRIMARY KEY(ip_id,plan));
        CREATE TEMP VIEW ma_trace AS
          SELECT a.ip_id,a.plan,a.role,a.basis,m.state,m.revision,
                 i.implementation_state,i.verification_state
          FROM ma_allocation a JOIN micro_architecture m ON a.plan=m.id LEFT JOIN sdd_ip i USING(ip_id);
        CREATE TEMP VIEW ma_rtl AS
          SELECT a.plan,a.ip_id,s.path,s.line_number FROM ma_allocation a
          JOIN acceptance_source s ON a.ip_id=s.criterion_id WHERE s.path GLOB 'rtl/*.sv';
        CREATE TEMP VIEW ma_evidence AS
          SELECT a.plan,a.ip_id,s.condition_id,s.test_id,s.run_id,s.outcome,s.path
          FROM ma_allocation a JOIN sdd_proof s ON a.ip_id=s.criterion_id;
        CREATE TEMP VIEW ma_physical AS
          SELECT a.plan,a.ip_id,s.source_path,s.block,s.relation,l.stage,l.run_name
          FROM ma_allocation a JOIN sdd_layout_link s ON a.ip_id=s.criterion_id
          JOIN sdd_layout l ON l.block=s.block;
    """)
    data = snapshot["data"]
    db.executemany("""insert into micro_architecture values
        (:id,:title,:state,:revision,:interface,:data_flow,:control_review,:reference)""",data["plans"].values())
    db.executemany("insert into ma_allocation values (?,?,?,?)",
                   ((k,a["plan"],a["role"],a["basis"]) for k,r in data["ips"].items() for a in r["plans"]))


if __name__=="__main__":
    snapshot = validate(json.loads(FILE.read_text()))
    with closing(sqlite3.connect(TRACE.as_uri()+"?mode=ro",uri=True)) as db:
        attach(db,snapshot)
        for table in ("micro_architecture","ma_trace","ma_rtl","ma_evidence","ma_physical"):
            print(table,db.execute("select count(*) from "+table).fetchone()[0])
        if len(sys.argv)>1:
            for row in db.execute("select * from ma_trace where ?1 in (plan,ip_id) order by ip_id,plan",(sys.argv[1],)):
                print(*row)
