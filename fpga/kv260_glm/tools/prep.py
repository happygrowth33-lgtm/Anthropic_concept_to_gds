#!/usr/bin/env python3
"""Makes the set of sources of a block or an image for the KV260: copies the files of a list and applies our patches to the copies.

  prep.py OUT NAME [NAME ...]    sources of lists/NAME.f into the new or empty folder OUT, same paths as in the repository.
                                 OUT/files.f: the files in reading order, relative to OUT; a line with + is a folder for `include
  prep.py --check                everything above for every list, and every patch, in a temporary folder; exit code 1 on any failure
  prep.py --diff PATH EDITED     writes patches/PATH.patch and its line in patches/base.md5 from an edited copy of the file PATH

A list (lists/NAME.f) has one path per line, relative to the root of the repository. # begins a comment, +FOLDER is a folder for
`include; what the files of the list include from there is copied, too, and does not stand in files.f. Several lists give one set;
a file that stands in more than one is taken once.

A patch is a unified diff, patches/PATH.patch for the file PATH. It fits one version of that file only: patches/base.md5 holds
its md5 sum. When the file in the repository has changed since, prep.py stops: a person has to look at the change and at the
patch, then make the patch again with --diff. No file of the repository itself is ever changed."""
import difflib
import hashlib
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
PATCHES, LISTS = HERE / "patches", HERE / "lists"
HUNK = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
INCLUDE = re.compile(r'^\s*`include\s+"([^"]+)"', re.M)


class Stop(Exception):
    pass


def sums(patches):
    """{path: md5 of the file that its patch was made for}"""
    f = patches / "base.md5"
    return {p: m for m, p in (ln.split(maxsplit=1) for ln in f.read_text().splitlines() if ln.strip())} if f.exists() else {}


def patched_paths(patches):
    return sorted(f.relative_to(patches).as_posix().removesuffix(".patch") for f in patches.rglob("*.patch"))


def rows(text):
    """Lines with their ends; only \n ends a line (str.splitlines knows a dozen other characters)"""
    return re.findall(r"[^\n]*\n|[^\n]+$", text)


def apply(old, patch, name):
    """Text of the patched file. Every line of context has to stand exactly where the patch says."""
    src, out, at = rows(old), [], 0
    lines = rows(patch)
    i = next((n for n, ln in enumerate(lines) if ln.startswith("@@")), len(lines))
    if i == len(lines):
        raise Stop(f"{name}: the patch has no hunk")
    while i < len(lines):
        m = HUNK.match(lines[i])
        if not m:
            raise Stop(f"{name}: line {i + 1} of the patch is no hunk: {lines[i].rstrip()}")
        start, n_old, n_new = int(m[1]), int(m[2] or 1), int(m[4] or 1)
        start -= n_old > 0                                  # an insertion names the line before it
        if start < at:
            raise Stop(f"{name}: hunks out of order at line {i + 1} of the patch")
        out += src[at:start]
        at, i = start, i + 1
        while n_old or n_new:
            ln = lines[i] if i < len(lines) else ""
            kind, text = ln[:1], ln[1:]
            if kind not in (" ", "-", "+"):
                raise Stop(f"{name}: line {i + 1} of the patch does not belong to a hunk")
            if kind != "+":
                if at >= len(src) or src[at] != text:
                    raise Stop(f"{name}: line {at + 1} of the file is not what the patch expects")
                at, n_old = at + 1, n_old - 1
            if kind != "-":
                out.append(text)
                n_new -= 1
            i += 1
    return "".join(out + src[at:])


def source(path, patches=PATCHES, root=ROOT):
    """Bytes of the file as the board gets it: as in the repository, or with its patch."""
    f = root / path
    if not f.is_file():
        raise Stop(f"{path}: no such file in the repository (is the checkout sparse?)")
    data, patch, want = f.read_bytes(), patches / f"{path}.patch", sums(patches).get(path)
    if not patch.exists():
        if want:
            raise Stop(f"{path}: stands in base.md5, but there is no patch")
        return data
    if not want:
        raise Stop(f"{path}: has a patch, but no line in {patches.name}/base.md5")
    now = hashlib.md5(data).hexdigest()
    if now != want:
        raise Stop(f"{path}: the file in the repository has changed since its patch was made (md5 {now}, the patch belongs to {want}).\n"
                   f"  Look at the change and at {patch}, then make the patch again: prep.py --diff")
    return apply(data.decode(), patch.read_bytes().decode(), path).encode()


def read_list(name):
    """[line] of lists/NAME.f without comments"""
    f = LISTS / f"{name}.f"
    if not f.exists():
        raise Stop(f"no list {name}; there are: {' '.join(sorted(p.stem for p in LISTS.glob('*.f')))}")
    lines = [ln.split("#")[0].strip() for ln in f.read_text().splitlines()]
    for ln in lines:
        if ln.startswith("/") or ".." in Path(ln.lstrip("+")).parts:
            raise Stop(f"{f.name}: {ln} leaves the repository")
    lines = [ln for ln in lines if ln]
    for ln in lines:
        if lines.count(ln) > 1:
            raise Stop(f"{f.name}: {ln} stands there twice")
    return lines


def prepare(out, names):
    """The whole set into OUT. Nothing is written before every file is known to be good."""
    lines = list(dict.fromkeys(ln for n in names for ln in read_list(n)))
    todo, folders = {ln: source(ln) for ln in lines if not ln.startswith("+")}, [ln[1:] for ln in lines if ln.startswith("+")]
    new = list(todo)
    while new:                                              # what they `include, and what that includes in turn
        wanted = [n for p in new for n in INCLUDE.findall(todo[p].decode())]
        found = [f"{d}/{n}" for d in folders for n in wanted if (ROOT / d / n).is_file()]
        new = [p for p in dict.fromkeys(found) if p not in todo]
        todo |= {p: source(p) for p in new}
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise Stop(f"{out} is not empty")
    for path, data in todo.items():
        (out / path).parent.mkdir(parents=True, exist_ok=True)
        (out / path).write_bytes(data)
    for ln in lines:
        if ln.startswith("+"):
            (out / ln[1:]).mkdir(parents=True, exist_ok=True)
    (out / "files.f").write_text("".join(f"{ln}\n" for ln in lines))
    return [p for p in todo if (PATCHES / f"{p}.patch").exists()]


def check():
    bad, used = [], set()
    for path in sorted(set(patched_paths(PATCHES)) | set(sums(PATCHES))):
        try:
            if source(path) == (ROOT / path).read_bytes():
                raise Stop(f"{path}: the patch changes nothing")
            print(f"patch {path}: fits")
        except Stop as e:
            bad.append(str(e))
    for f in sorted(LISTS.glob("*.f")):
        with tempfile.TemporaryDirectory() as tmp:
            try:
                ours = prepare(Path(tmp) / "a", [f.stem])
                used |= set(ours)
                print(f"list {f.stem}: {len(read_list(f.stem))} lines, {len(ours)} files patched")
            except Stop as e:
                bad.append(f"list {f.stem}: {e}")
    if not bad:
        bad += [f"{p}: the patch belongs to no list" for p in patched_paths(PATCHES) if p not in used]
    for b in bad:
        print("WRONG", b)
    print("FAIL" if bad else "PASS")
    return 1 if bad else 0


def make(path, edited, patches=PATCHES, root=ROOT):
    path = Path(path).as_posix()
    old, new = (root / path).read_bytes(), Path(edited).read_bytes()
    if old == new or not (old.endswith(b"\n") and new.endswith(b"\n")):
        raise Stop(f"{path}: nothing changed, or no end of line at the end")
    text = "".join(difflib.unified_diff(rows(old.decode()), rows(new.decode()), f"a/{path}", f"b/{path}"))
    if apply(old.decode(), text, path).encode() != new:
        raise Stop(f"{path}: the patch does not give the edited file")
    f = patches / f"{path}.patch"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(text.encode())
    all_ = sums(patches) | {path: hashlib.md5(old).hexdigest()}
    (patches / "base.md5").write_text("".join(f"{all_[p]}  {p}\n" for p in sorted(all_)))


def main(args):
    try:
        if args == ["--check"]:
            return check()
        if len(args) == 3 and args[0] == "--diff":
            return make(*args[1:])
        if len(args) < 2 or args[0].startswith("-"):
            print(__doc__)
            return 2
        ours = prepare(args[0], args[1:])
        print(f"{args[0]}: files.f and {len(ours)} patched files: {' '.join(ours)}")
    except Stop as e:
        print(f"prep.py: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
