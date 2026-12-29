#!/usr/bin/env python3
"""Refresh only the SDD V8 snapshot, browser and their two checksum entries."""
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
SCANNER_SHA256 = "577718495dd3a964521b2d42ff2129298b0da2576f69d43acd1563dd7583cb54"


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
    target = HERE/"v8.json"
    with tempfile.TemporaryDirectory() as tmp:
        snapshot = Path(tmp)/"v8.json"
        subprocess.run([sys.executable,"-I","-B","-",REPO,"--knowledge",args.knowledge.resolve(),
                        "--output",snapshot],input=scanner,check=True)
        if args.check:
            if snapshot.read_bytes()!=target.read_bytes():
                raise ValueError("Stale SDD V8 results")
            payload = (MAPPING/"index.html").read_text().split('id="data">',1)[1].split("</script>",1)[0]
            if json.loads(payload)["sdd"]["v8"]!=json.loads(snapshot.read_text()):
                raise ValueError("Stale browser V8 payload")
            return
        if target.exists() and target.read_bytes()==snapshot.read_bytes():
            print("V8 is current")
            return
        # Keep the existing distribution intact until rendering has succeeded.
        sys.path.insert(0,str(HERE.parent))
        from render import render
        doc = (MAPPING/"index.html").read_text()
        payload = json.loads(doc.split('id="data">',1)[1].split("</script>",1)[0])
        html = render(HERE.parent,(MAPPING/"generated/index.html").read_text(),
                      payload, v8=json.loads(snapshot.read_text()))
        files = {"mapwork/sdd/v8.json":snapshot.read_bytes(), "index.html":html.encode()}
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
