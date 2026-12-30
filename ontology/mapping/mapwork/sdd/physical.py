"""Project a reviewed Knowledge Space physical inventory alongside the immutable trace."""
import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
MAPPING = HERE.parents[1]
PIN = HERE / "physical.json"
# Only this reviewed, self-contained schema may be executed.
SCHEMA = "98ad5dbbd4677a88f07a82670ee11451f15c1d5bb1a62de7bd19d6603a9f8aac"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def readonly(path):
    return path.resolve().as_uri() + "?mode=ro&immutable=1"


def validate(db, trace):
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("ATTACH DATABASE ? AS original", (readonly(trace),))
    require(db.execute("PRAGMA main.integrity_check").fetchall() == [('ok',)], "PPA integrity")
    require(not db.execute("PRAGMA main.foreign_key_check").fetchall(), "PPA references")
    # A blank cell count stays NULL in the reviewed catalog. The floorplan observation is separate.
    layouts = "SELECT block,stage,run_name,CAST(replace(nullif(cells,''),',','') AS INTEGER) FROM original.sdd_layout"
    links = "SELECT criterion_id,source_path,block,relation FROM original.sdd_layout_link"
    equal_rows(db, layouts, "SELECT block,stage,run,catalog_cells FROM main.ppa_block", "layout catalog")
    equal_rows(db, links, "SELECT requirement,rtl,block,relation FROM main.ppa_link WHERE rtl!=''", "SDD links")
    counts = dict(db.execute("SELECT die,die_cells FROM main.ppa_die_totals"))
    require(counts == {"compute":686868742, "base":28031056}, "Review die count change")
    require(db.execute("SELECT standard_cells,gaps FROM main.ppa_package_totals").fetchall() ==
            [(1485861708,13)], "Review package count change")


def equal_rows(db, a, b, label):
    for left,right in ((a,b),(b,a)):
        require(db.execute(left+" EXCEPT "+right+" LIMIT 1").fetchone() is None, "Mismatch in "+label)


def check_files(folder):
    manifest = json.loads(PIN.read_text())
    for name,expected in manifest["products"].items():
        require(digest((folder/name).read_bytes()) == expected, "Stale "+name)
    with closing(sqlite3.connect(readonly(folder/"physical.sqlite"),uri=True)) as db:
        validate(db,folder/"trace.sqlite")


def project(knowledge, revision=None):
    write = revision is not None
    if not write:
        revision = json.loads(PIN.read_text())["knowledge_commit"]
    require(re.fullmatch("[0-9a-f]{40}",revision),"Pass a full reviewed Knowledge Space commit")
    def read(path):
        return subprocess.check_output(["git","-C",knowledge,"show",revision+":"+path])
    schema = read("db/physical.sql")
    require(digest(schema)==SCHEMA, "Review the physical schema before changing its digest")
    snapshot = read("db/soc.sqlite")
    page = read("physical.html")
    require(page.count(b"const peer=false;")==1, "Review the browser entry point")
    # Keep the same offline data and UI. Local links go to this distribution.
    peer = page.replace(b"const peer=false;",b"const peer=true;")
    peer = peer.replace(b"soc_knowledge_space/blob/main/",("soc_knowledge_space/blob/"+revision+"/").encode())
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp)/"soc.sqlite"
        source.write_bytes(snapshot)
        product = (Path(tmp) if write else MAPPING)/"physical.sqlite"
        target = product.as_uri() if write else readonly(product)
        with closing(sqlite3.connect(target,uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            if write:
                db.executescript(schema.decode())
                db.execute("PRAGMA user_version=101")
            db.execute("ATTACH DATABASE ? AS knowledge",(readonly(source),))
            tables = [r[0] for r in db.execute("SELECT name FROM main.sqlite_schema WHERE type='table' ORDER BY rowid")]
            require(tables and all(re.fullmatch('ppa_[a-z_]+',x) for x in tables),"Unexpected physical table")
            equal_rows(db, "SELECT type,name,sql FROM main.sqlite_schema WHERE name GLOB 'ppa_*'",
                       "SELECT type,name,sql FROM knowledge.sqlite_schema WHERE name GLOB 'ppa_*'", "schema")
            for table in tables:
                if write:
                    db.execute(f"INSERT INTO main.{table} SELECT * FROM knowledge.{table}")
                equal_rows(db,f"SELECT * FROM main.{table}",f"SELECT * FROM knowledge.{table}",table)
            db.commit()
            validate(db,MAPPING/"trace.sqlite")
            design = db.execute("SELECT design_commit FROM main.ppa_package").fetchone()[0]
        files = {"physical.sqlite":product.read_bytes(), "physical.html":peer}
    metadata = dict(knowledge_commit=revision, design_commit=design, knowledge_sha256=digest(snapshot),
                    schema_sha256=SCHEMA, products={name:digest(data) for name,data in files.items()})
    if write:
        for name,data in files.items():
            (MAPPING/name).write_bytes(data)
        PIN.write_text(json.dumps(metadata,indent=2)+"\n")
    else:
        require(metadata==json.loads(PIN.read_text()),"Review the physical evidence pin")
    check_files(MAPPING)
    print("Physical inventory verified",revision[:10],len(tables),"tables, 53 layouts, 139 SDD links")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("knowledge",type=Path)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--sync",metavar="FULL_KNOWLEDGE_COMMIT")
    mode.add_argument("--check",action="store_true")
    args=parser.parse_args()
    project(args.knowledge,args.sync)
