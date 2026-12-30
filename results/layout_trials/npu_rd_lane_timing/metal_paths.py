"""Expand the two series paths into native DRT format, then compare per-net shapes and unchanged DEF text."""
from collections import Counter
import json
from pathlib import Path
import re
import sys
from metal_compare import strip_routes, targets
from metal_route_report import sha

root = Path(__file__).resolve().parent
measured = root/"measured"


def parts(route):
    body = route.removeprefix("+ ROUTED ").removesuffix(";").strip()
    tokens = re.findall(r"\([^)]+\)|\S+", body)
    layer, x, y = None, None, None
    i = 0
    while i < len(tokens):
        t = tokens[i]
        i += 1
        if t == "NEW":
            x = y = layer = None
        elif re.fullmatch(r"M[1-7]", t):
            assert layer is None
            layer = int(t[1:])
        elif t.startswith("("):
            a, b = t[1:-1].split()
            a = x if a == "*" else int(a)
            b = y if b == "*" else int(b)
            assert layer and a is not None and b is not None
            if x is not None:
                assert ((x == a) != (y == b)) and ((x == a) == bool(layer % 2))
                yield (f"M{layer}", min(x,a), min(y,b), "wire", max(x,a), max(y,b))
            x, y = a, b
        elif re.fullmatch(r"VIA[1-6][2-7]", t):
            lo, hi = int(t[3]), int(t[4])
            assert hi == lo+1 and layer in (lo,hi) and x is not None
            yield (f"M{lo}", x, y, "via", t)
            layer = hi if layer == lo else lo
        elif t == "RECT":
            rect = tuple(map(int,tokens[i][1:-1].split()))
            i += 1
            assert (layer,x,y,rect) == (2,4401,429885,(-23,-9,0,9))
            yield (f"M{layer}", x, y, "patch", *rect)
        else:
            raise ValueError(t)


def main(original, native, mode):
    h, unchanged, series = strip_routes(original/"6_final.def")
    expected = json.loads((measured/"metal.json").read_text())
    assert h == expected["trial_def"] and unchanged == expected["unchanged_def_content"]
    paths = {n: list(parts(series[n]["route"])) for n in sorted(targets)}
    rows = "".join("\t".join(map(str,(n,*s)))+"\n" for n in paths for s in paths[n])
    plan = native/"paths.tsv"
    if mode == "plan":
        if plan.exists():
            assert plan.read_text() == rows
        else:
            plan.write_text(rows)
        for n, items in paths.items():
            print(n,Counter(s[3] for s in items))
        return
    assert mode == "check" and plan.read_text() == rows
    h2, rest, output = strip_routes(native/"6_final.def")
    assert unchanged == rest and h2 != h
    for n in sorted(targets):
        assert series[n]["header"] == output[n]["header"]
        assert Counter(paths[n]) == Counter(parts(output[n]["route"])), n
    result = dict(source_def_sha256=h, native_def_sha256=h2, other_def_sha256=rest,
                  source_odb_sha256=sha(original/"6_final.odb"), native_odb_sha256=sha(native/"6_final.odb"),
                  native_plan_sha256=sha(plan), paths=paths,
                  check="Exact per-net segment extents, via masters, coordinates and patch. All other DEF text matches.")
    (native/"comparison.json").write_text(json.dumps(result,indent=2)+"\n")
    print("Identical paths",len(paths), "other DEF content",rest[:12])


if __name__ == "__main__":
    main(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
