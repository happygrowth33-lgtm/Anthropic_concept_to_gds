#!/usr/bin/env python3
"""온톨로지를 검사하고 결과 파일의 값을 채워 graph.json을 만든다.

  python ontology/build.py           graph.json을 쓰고 요구사항별 상태를 출력
  python ontology/build.py --check   쓰지 않고 검사만. 오류가 있으면 종료 코드 1

규칙
  1. 모든 지표에는 증거가 있어야 한다. 측정·계산 지표의 값은 결과 파일에서만 온다.
  2. 그 결과 파일은 증거로 연결된 검증 객체의 files에 들어 있어야 한다.
  3. 연결의 양 끝은 schema.toml이 허용하는 유형이어야 한다.
"""
import hashlib
import json
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
HARD = {"rtl", "gate", "layout"}                 # 설계를 실제로 돌려 얻은 값
TOL = 0.01                                       # 목표의 1 % 이내면 도달로 본다

schema = tomllib.loads((HERE / "schema.toml").read_text())
raw = tomllib.loads((HERE / "objects.toml").read_text())
errors, pending = [], []

objects = {}
for kind, rows in raw.items():
    if kind not in schema["types"]:
        errors.append(f"schema에 없는 유형: {kind}")
        continue
    for o in rows:
        if o["id"] in objects:
            errors.append(f"id가 겹침: {o['id']}")
        objects[o["id"]] = o | {"type": kind}
        errors += [f"{o['id']}: {f} 없음" for f in schema["types"][kind]["need"] if f not in o]

links = []
for o in objects.values():
    for name, rule in schema["links"].items():
        for to in o.get(name, []):
            t = objects.get(to)
            if t is None:
                errors.append(f"{o['id']} -{name}-> {to}: 없는 객체")
            elif o["type"] not in rule["from"] or t["type"] not in rule["to"]:
                errors.append(f"{o['id']} -{name}-> {to}: {o['type']}에서 {t['type']}로는 쓸 수 없는 연결")
            else:
                links.append({"from": o["id"], "to": to, "link": name})


def lookup(m):
    """지표의 값을 결과 파일에서 찾는다. 조건에 맞는 줄이 정확히 하나여야 한다."""
    path = ROOT / m["file"]
    if not path.exists():
        return None
    rows = [r for r in json.loads(path.read_text()) if all(r.get(k) == v for k, v in m.get("where", {}).items())]
    if len(rows) > 1:
        errors.append(f"{m['id']}: 조건에 맞는 줄이 {len(rows)}개")
    if not rows:
        return None
    v = rows[0].get(m["field"], m.get("default"))
    return None if v is None else round(v * m.get("scale", 1), 4)


for m in (o for o in objects.values() if o["type"] == "metric"):
    if not m.get("evidence"):
        errors.append(f"{m['id']}: 증거가 없는 지표")
    if m["basis"] == "paper":
        if any(objects[e]["type"] != "source" for e in m.get("evidence", []) if e in objects):
            errors.append(f"{m['id']}: 문헌값의 증거는 출처여야 함")
    else:
        if "value" in m:
            errors.append(f"{m['id']}: 측정·계산 지표에 값을 직접 적음")
        if not any(m.get("file") in objects[e].get("files", []) for e in m.get("evidence", []) if e in objects):
            errors.append(f"{m['id']}: {m.get('file')}이 연결된 검증의 files에 없음")
        m["value"] = lookup(m)
    if m["value"] is None:
        pending.append(m["id"])
        m["ok"] = None
        continue
    req = objects[m["measures"][0]]
    goal = m.get("target", req["target"])
    m["target"] = goal
    m["ok"] = m["value"] <= goal if m.get("below") else m["value"] >= goal * (1 - TOL)

for r in (o for o in objects.values() if o["type"] == "requirement"):
    ms = [o for o in objects.values() if o["type"] == "metric" and r["id"] in o["measures"] and not o.get("reference") and o["ok"] is not None]
    good = [m for m in ms if m["ok"]]
    if not ms:
        r["status"] = "아직"
    elif not good:
        r["status"] = "미달"
    elif len(good) < len(ms):
        r["status"] = "조건부"
    elif any(m["basis"] in HARD for m in good):
        r["status"] = "확인"
    else:
        r["status"] = "계산만"

for v in (o for o in objects.values() if o["type"] == "verification"):
    v["found"] = [{"file": f, "sha256": hashlib.sha256((ROOT / f).read_bytes()).hexdigest()[:12]} for f in v["files"] if (ROOT / f).exists()]
for g in (o for o in objects.values() if o["type"] == "layout"):
    if not (ROOT / g["file"]).exists():
        errors.append(f"{g['id']}: {g['file']} 없음")

if __name__ == "__main__":
    for r in (o for o in objects.values() if o["type"] == "requirement"):
        print(f"{r['status']:4s} {r['name']}")
        for m in objects.values():
            if m["type"] == "metric" and r["id"] in m["measures"]:
                cond = " / ".join(objects[s]["name"] for s in m.get("under", []))
                shown = "값 없음" if m["value"] is None else f"{m['value']:g} {m['unit']}"
                print(f"       {'기준' if m.get('reference') else '도달' if m['ok'] else '모자람' if m['ok'] is False else '대기'}  {shown:14s} {m['name']}" + (f" [{cond}]" if cond else ""))
    count = {}
    for o in objects.values():
        count[o["type"]] = count.get(o["type"], 0) + 1
    print("객체", count, "연결", len(links))
    if pending:
        print("값을 기다리는 지표:", ", ".join(pending))
    for e in errors:
        print("오류:", e)
    if "--check" not in sys.argv and not errors:
        graph = {"objects": list(objects.values()), "links": links, "types": {k: v["name"] for k, v in schema["types"].items()},
                 "link_names": {k: v["name"] for k, v in schema["links"].items()}, "tolerance": TOL}
        (HERE / "graph.json").write_text(json.dumps(graph, ensure_ascii=False, indent=1) + "\n")
    sys.exit(bool(errors))
