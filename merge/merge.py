#!/usr/bin/env python3
"""One common set of circuits and test benches out of the shared folder and the layout copies.

  merge.py                          write rtl/ and tb/ of merge/repo as table.toml says. Uses only merge/store and merge/hand, so the
                                    result is the same whatever the owners do in the meantime
  merge.py --check                  name the files to look at again: somebody has a version that nobody has judged here. Exit 1 if there are any
  merge.py --check -v               the same with the changed lines
  merge.py take COPY FILE.. -w WHY  decide: the version of this copy
  merge.py three MINE BASE THEIRS FILE.. -w WHY   decide: git merge-file into merge/hand; a conflict is left there with its marks and not recorded
  merge.py hand FILE.. -w WHY       decide: the version in merge/hand, made by hand out of all versions there are now
  merge.py leave FILE.. -w WHY      decide: not in the common set
  merge.py seen FILE..              the versions there are now have been looked at, the decision stays
  ... --open COPY,COPY              with take, three or hand: the versions of these copies are not ready yet, --check goes on naming them
  merge.py auto                     take the shared folder where all other versions are older states of it

table.toml has one line per file: from = the copy the version was taken from (or "hand", "-" for not in the set), md5 = what goes into the set,
seen = every version that was there when this was decided, why = one sentence for a file with more than one version.
Files that stand in the store are named by their md5."""
import argparse, difflib, fnmatch, hashlib, json, os, shutil, subprocess, sys, time, tomllib
from pathlib import Path

S = Path("$S"); HERE = S / "merge"
REPO, STORE, HAND, TABLE = HERE / "repo", HERE / "store", HERE / "hand", HERE / "table.toml"
COPY = dict(M=Path("this repository"), push=S / "push_new", read=S / "lay/rtl_read", write=S / "lay/rtl_write", host=S / "lay/rtl_host",
            link=S / "lay/rtl_link", dec2=S / "lay/rtl_dec2", die=S / "lay/rtl_die", chan=S / "lay/rtl_chan", npu=S / "lay/rtl_npu", ucie=S / "ucie_repo",
            top=S / "work_hbf_top/fz12", tile4=S / "tile4")
ONLY = {"top": "tb/hbf_top/", "tile4": ("rtl/mac_tile_fp4", "rtl/pe_group_fp4", "rtl/pe_row_fp4", "tb/test_fp4", "tb/run.py")}      # the only part of a copy that counts
# older states of the shared folder that somebody took as his base
BASE = dict(b_host=S / "lay/host/base", b_die=S / "lay/die/base", b_write=S / "lay/write/base", b_link=S / "lay/rtl_base")
GIT = ["7d29c18", "63fb02e", "3d981e5", "a0997c3"]
FLAT = {"chan": S / "lay/chan/rtl"}                       # files of a copy that stand somewhere else before they are taken over
WATCH = ["lay/chan/tb_patch.py", "lay/chan/overlay.txt"]  # tables of others that change files of a copy
SKIP_DIR = ("__pycache__", "sim_build", "results", "build", ".pytest_cache", "obj_dir")
SKIP_EXT = (".pyc", ".log", ".fst", ".vcd", ".orig", ".rej")
md5 = lambda b: hashlib.md5(b).hexdigest()[:12]


def files(root):
    for d in ("rtl", "tb"):
        for f in sorted((root / d).rglob("*")):
            r = f.relative_to(root)
            if any(p in SKIP_DIR or p.startswith("sim_build") for p in r.parts) or f.suffix in SKIP_EXT or not f.is_file(): continue
            yield str(r), f


def survey():
    """{file: {copy: digest}}; every version goes into the store. Digests are kept in work/cache.json as long as time and size of a file stay"""
    T = {}; c = HERE / "work/cache.json"; old = json.loads(c.read_text()) if c.exists() else {}; new = {}
    for who, root in COPY.items():
        for f, p in files(root):
            if not f.startswith(ONLY.get(who, "")): continue
            s = p.stat(); k = [s.st_mtime_ns, s.st_size]; e = old.get(str(p))
            if e and e[:2] == k and (STORE / e[2]).exists(): h = e[2]
            else:
                b = p.read_bytes(); h = md5(b)
                if not (STORE / h).exists(): (STORE / h).write_bytes(b)
            T.setdefault(f, {})[who] = h; new[str(p)] = [*k, h]
    c.write_text(json.dumps(new))
    m = HERE / "work/m_states.json"; ms = json.loads(m.read_text()) if m.exists() else {}      # states of the shared folder that this script has met
    for f, v in T.items():
        if "M" in v and v["M"] not in ms.setdefault(f, []): ms[f].append(v["M"])
    m.write_text(json.dumps(ms))
    for who, d in FLAT.items():
        for p in d.glob("*.sv"):
            b = p.read_bytes(); h = md5(b); f = next((n for n in T if n.startswith("rtl/") and Path(n).name == p.name), f"rtl/hbf/{p.name}")
            T.setdefault(f, {})[who + "_own"] = h
            if not (STORE / h).exists(): (STORE / h).write_bytes(b)
    return T


def old_states():
    """{file: digests of older states of the shared folder}"""
    T = {}
    for root in BASE.values():
        for f, p in files(root): T.setdefault(f, set()).add(md5(p.read_bytes()))
    for c in GIT:
        ls = subprocess.run(["git", "-C", S / "push_new", "ls-tree", "-r", c, "rtl", "tb"], capture_output=True, text=True, check=True).stdout.splitlines()
        names = [(l.split()[2], l.split("\t")[1]) for l in ls]
        p = subprocess.run(["git", "-C", S / "push_new", "cat-file", "--batch"], input="\n".join(n for n, _ in names).encode(), capture_output=True, check=True).stdout
        i = 0
        for n, f in names:
            j = p.index(b"\n", i); size = int(p[i:j].split()[2]); T.setdefault(f, set()).add(md5(p[j + 1:j + 1 + size])); i = j + 2 + size
    for f, h in json.loads((HERE / "work/m_states.json").read_text()).items() if (HERE / "work/m_states.json").exists() else (): T.setdefault(f, set()).update(h)
    return T


def load():
    return tomllib.loads(TABLE.read_text()) if TABLE.exists() else {"files": {}, "watch": {}}


def save(t):
    q = lambda x: json.dumps(x, ensure_ascii=False)
    out = ["# One line per file of the common set; written by merge.py, see its head. seen: every version that was there at the decision, \"copy,copy:md5\"", "[watch]"]
    out += [f"{q(k)} = {q(v)}" for k, v in sorted(t["watch"].items())] + ["", "[files]"]
    for f, e in sorted(t["files"].items()):
        out.append(f"{q(f)} = {{ from = {q(e['from'])}, md5 = {q(e['md5'])}, seen = [{', '.join(map(q, e['seen']))}], why = {q(e['why'])}, at = {q(e['at'])} }}")
    tmp = TABLE.with_suffix(".new"); tmp.write_text("\n".join(out) + "\n"); tomllib.loads(tmp.read_text()); tmp.rename(TABLE)


def kinds(v):
    k = {}
    for w, h in v.items(): k.setdefault(h, []).append(w)
    return [f"{','.join(w)}:{h}" for h, w in k.items()]


OPEN = set()                                              # copies whose version of today has not been judged: --check goes on naming it


def put(t, T, f, frm, h, why):
    old = {x.split(":")[1] for x in t["files"].get(f, {}).get("seen", ())}
    late = {T[f][w] for w in OPEN if w in T.get(f, {})} - {h}; old -= late
    new = kinds({w: x for w, x in T.get(f, {}).items() if x not in late}); have = {x.split(":")[1] for x in new}
    t["files"][f] = {"from": frm, "md5": h, "seen": new + [f"old:{x}" for x in sorted(old - have)], "why": why or t["files"].get(f, {}).get("why", ""),
                     "at": time.strftime("%d %b %H:%M", time.gmtime())}


def check(verbose=False):
    t, T, bad = load(), survey(), 0
    for f in sorted(set(T) | set(t["files"])):
        e = t["files"].get(f)
        if e is None: print(f"{f}: no decision yet; {' '.join(kinds(T[f]))}"); bad += 1; continue
        seen = {x.split(":")[1] for x in e["seen"]} | {e["md5"]}
        new = {}
        for w, h in T.get(f, {}).items():
            if h not in seen: new.setdefault(h, []).append(w)
        for h, w in new.items():
            root = COPY.get(w[0]) or FLAT[w[0][:-4]]; p = root / f if w[0] in COPY else root / Path(f).name
            before = next((x.split(":")[1] for x in e["seen"] if w[0] in x.split(":")[0].split(",")), None)
            n = ""
            if before and (STORE / before).exists():
                a, b = (STORE / before).read_text(errors="replace").splitlines(), (STORE / h).read_text(errors="replace").splitlines()
                d = [l for l in difflib.unified_diff(a, b, lineterm="", n=0) if l[0] in "+-" and not l.startswith(("+++", "---"))]
                n = f", {len(d)} changed lines since {before}"
                if verbose: n += "\n" + "\n".join("      " + l[:200] for l in d)
            print(f"{f}: new version {h} at {','.join(w)} ({time.strftime('%H:%M', time.gmtime(p.stat().st_mtime))}){n}; the set has {e['md5']} from {e['from']}"); bad += 1
        gone = [w for x in e["seen"] for w in x.split(":")[0].split(",") if w in COPY and w not in T.get(f, {})]
        if e["from"] in gone: print(f"{f}: is gone at {e['from']}"); bad += 1
    for w in WATCH:
        h = md5((S / w).read_bytes()) if (S / w).exists() else "-"
        if t["watch"].get(w) != h: print(f"{w}: changed, {h}"); bad += 1
    print(f"{bad} to look at, {len(t['files'])} files in the table"); subprocess.run([sys.executable, HERE / "older.py"]); return bad


def write():
    t, n, want = load(), 0, set()
    for f, e in t["files"].items():
        if e["from"] == "-": continue
        src = HAND / f if e["from"] == "hand" else STORE / e["md5"]
        if e["from"] == "hand" and md5(src.read_bytes()) != e["md5"]: sys.exit(f"{f}: merge/hand has changed since it was recorded: merge.py hand {f}")
        want.add(f); dst = REPO / f; b = src.read_bytes()
        if not dst.exists() or dst.read_bytes() != b:
            dst.parent.mkdir(parents=True, exist_ok=True); dst.write_bytes(b); n += 1; print("written:", f, e["md5"], "from", e["from"])
        x = f.endswith((".sh",)) or b[:2] == b"#!"
        if x: dst.chmod(0o755)
    left = [f for f, p in files(REPO) if f not in want]
    for f in left:
        if f in t["files"]: (REPO / f).unlink(); print("removed:", f); n += 1
    left = [f for f in left if f not in t["files"]]
    print(f"{len(want)} files, {n} written or removed; {len(left)} without a decision stay as they are:", *left[:9], "..." if len(left) > 9 else "")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", nargs="?", default="write"); p.add_argument("args", nargs="*"); p.add_argument("--check", action="store_true")
    p.add_argument("-v", action="store_true"); p.add_argument("-w", default=""); p.add_argument("--open", default="", help="copies whose version is not ready yet")
    a = p.parse_args(); OPEN.update(x for x in a.open.split(",") if x)
    if a.check or a.cmd == "check": sys.exit(1 if check(a.v) else 0)
    if a.cmd == "write": return write()
    t, T = load(), survey()
    for w in WATCH:
        if w not in t["watch"]: t["watch"][w] = md5((S / w).read_bytes())
    glob = lambda pats: [f for q in pats for f in ([q] if q in T or q in t["files"] or (HAND / q).exists() else sorted(x for x in T if fnmatch.fnmatch(x, q)) or sys.exit(f"no file {q}"))]
    if a.cmd == "auto":
        old, n = old_states(), 0
        for f, v in sorted(T.items()):
            if f in t["files"]: continue
            who = "M" if "M" in v else "push" if "push" in v else None
            if who == "M" and v.get("push", v["M"]) != v["M"] and v["M"] in old.get(f, ()): continue      # the shared folder may be the older one: older.py
            if who and all(h == v[who] or h in old.get(f, ()) for h in v.values()):
                put(t, T, f, who, v[who], "" if len(set(v.values())) == 1 else "all other versions are older states of the shared folder"); n += 1
        print(n, "decided;", len([f for f in T if f not in t["files"]]), "open")
    elif a.cmd == "take":
        for f in glob(a.args[1:]):
            if a.args[0] not in T[f]: print(f, "is not at", a.args[0]); continue
            put(t, T, f, a.args[0].removesuffix("_own"), T[f][a.args[0]], a.w); print("taken:", f, T[f][a.args[0]], "from", a.args[0])
    elif a.cmd == "three":
        mine, base, theirs = a.args[:3]; root = COPY | BASE
        for f in glob(a.args[3:]):
            def text(w):
                if w in root: return (root[w] / f).read_bytes()
                if (STORE / w).exists(): return (STORE / w).read_bytes()
                return subprocess.run(["git", "-C", S / "push_new", "show", f"{w}:{f}"], capture_output=True, check=True).stdout
            d = HAND / f; d.parent.mkdir(parents=True, exist_ok=True); tmp = [HERE / "work" / x for x in ("mine", "base", "theirs")]
            for x, w in zip(tmp, (mine, base, theirs)): x.write_bytes(text(w))
            r = subprocess.run(["git", "merge-file", "-q", "--diff3", "-L", mine, "-L", "base", "-L", theirs, *map(str, tmp)]).returncode
            d.write_bytes(tmp[0].read_bytes())
            if r: print(f"CONFLICT ({r}) {d}"); continue
            h = md5(d.read_bytes()); same = next((w for w in (mine, theirs) if w in COPY and T[f].get(w) == h), None)
            put(t, T, f, same or "hand", h, a.w or f"three-way: {mine} and {theirs} on {base}, no conflict"); print("merged:", f, h, f"(= {same})" if same else "")
            if same: d.unlink()
    elif a.cmd == "hand":
        for f in glob(a.args):
            b = (HAND / f).read_bytes(); h = md5(b)
            if any(l.startswith((b"<<<<<<< ", b">>>>>>> ", b"||||||| ")) for l in b.splitlines()): print("CONFLICT marks in", HAND / f); continue
            put(t, T, f, "hand", h, a.w); print("by hand:", f, h)
    elif a.cmd == "leave":
        for f in glob(a.args): put(t, T, f, "-", "", a.w); print("left out:", f)
    elif a.cmd == "seen":
        for f in glob(a.args): e = t["files"][f]; put(t, T, f, e["from"], e["md5"], a.w)
        for w in WATCH:
            if w in a.args: t["watch"][w] = md5((S / w).read_bytes())
    else: sys.exit(__doc__)
    save(t)


if __name__ == "__main__": main()
