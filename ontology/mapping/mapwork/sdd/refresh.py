#!/usr/bin/env python3
"""Refresh V8 evidence and V8.1 sync status from two independently pinned scanners."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
MAPPING = HERE.parents[1]
REPO = MAPPING.parents[1]
SYNC_SHA256 = "3c63f2eca0b190df9600418856176dd30b9d7abb1a09f188ed1b66e35dc44cd1"
SCANNER_SHA256 = "5885512ed72f6419261713be163aa39ec172b74add0df9bfed492a02d236eb8b"


def checksum(data):
    return sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("knowledge", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    pin = json.loads((HERE/"knowledge.json").read_text())["revision"]
    # Only execute the reviewed implementation. Incoming Git blobs are data.
    scanner = subprocess.check_output(["git", "-C", args.knowledge, "show", pin+":tools/v8.py"])
    if checksum(scanner) != SCANNER_SHA256:
        raise ValueError("Review the new scanner before updating the Knowledge Space pin")
    ledger = subprocess.check_output(["git", "-C", args.knowledge, "show", pin+":tools/sync81.py"])
    if checksum(ledger) != SYNC_SHA256:
        raise ValueError("Review the V8.1 scanner before changing the pin")
    target = HERE/"v8.json"
    published = HERE/"sync81.json"
    with tempfile.TemporaryDirectory() as tmp:
        snapshot = Path(tmp)/"v8.json"
        subprocess.run([sys.executable,"-I","-B","-",REPO,"--knowledge",args.knowledge.resolve(),
                        "--output",snapshot],input=scanner,check=True)
        sync = Path(tmp)/"sync81.json"
        if published.exists():
            sync.write_bytes(published.read_bytes())
        subprocess.run([sys.executable,"-I","-B","-",REPO,"--knowledge",args.knowledge.resolve(),
                        "--v8",snapshot,"--output",sync,*(["--check"] if args.check else [])],
                       input=ledger, check=True)
        if args.check:
            if snapshot.read_bytes()!=target.read_bytes():
                raise ValueError("Stale SDD V8 results")
            payload = (MAPPING/"index.html").read_text().split('id="data">',1)[1].split("</script>",1)[0]
            if json.loads(payload)["sdd"]["v8"]!=json.loads(snapshot.read_text()):
                raise ValueError("Stale browser V8 payload")
            if json.loads(payload)["sdd"]["sync"]!=json.loads(sync.read_text()):
                raise ValueError("Stale browser sync status")
            return
        if published.exists() and published.read_bytes()==sync.read_bytes() and target.exists() and target.read_bytes()==snapshot.read_bytes():
            print("V8 and V8.1 are current")
            return
        # Keep the existing distribution intact until rendering has succeeded.
        sys.path.insert(0,str(HERE.parent))
        from render import render
        doc = (MAPPING/"index.html").read_text()
        payload = json.loads(doc.split('id="data">',1)[1].split("</script>",1)[0])
        html = render(HERE.parent,(MAPPING/"generated/index.html").read_text(),
                      payload, v8=json.loads(snapshot.read_text()), sync=json.loads(sync.read_text()))
        files = {"mapwork/sdd/v8.json":snapshot.read_bytes(),
                 "mapwork/sdd/sync81.json":sync.read_bytes(), "index.html":html.encode()}
        manifest = MAPPING/"SHA256SUMS"
        lines = manifest.read_text().splitlines()
        if not files.keys() <= {line[66:] for line in lines}:
            raise ValueError("Missing SDD file in SHA256SUMS")
        for name,raw in files.items():
            (MAPPING/name).write_bytes(raw)
        manifest.write_text("".join(
            (checksum(files[line[66:]])+line[64:] if line[66:] in files else line)+"\n"
            for line in lines))


if __name__=="__main__":
    main()
