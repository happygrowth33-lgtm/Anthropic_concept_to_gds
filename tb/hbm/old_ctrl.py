#!/usr/bin/env python3
"""The controller as it was before port K could read single words, under names of its own (old_...), for tests side by side.

  python tb/hbm/old_ctrl.py <folder>      writes old_hbm_*.sv and old_cfg.sv there

It is taken from the last commit before the change (OLD_REV), so nobody keeps a second copy of the RTL. OLD_DIR = a folder that has the files already.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
REV = os.environ.get("OLD_REV", "a0997c3")
FILES = ("pkg", "ret", "front", "rows", "cols", "ctrl", "ctrl_ram")


def struct(text, name):
    """names of the fields of a packed struct in a package"""
    end = text.index("} " + name + ";")
    body = text[text.rindex("typedef struct packed {", 0, end):end]
    return [ln.split(";")[0].split()[-1] for ln in body.splitlines()[1:] if ln.split("//")[0].strip()]


def write(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    out, pkg = [], ""
    for f in FILES:
        text = subprocess.run(["git", "-C", str(ROOT), "show", f"{REV}:rtl/hbm/hbm_{f}.sv"], check=True, capture_output=True, text=True).stdout
        if f == "pkg": pkg = text
        text = re.sub(r"\b(hbm_(?:%s))\b" % "|".join(sorted(FILES, key=len, reverse=True)), r"old_\1", text)
        out.append(folder / f"old_hbm_{f}.sv")
        put(out[-1], text)
    copy = lambda t, names: "\n".join(f"        {t}.{n} = x.{n};" for n in names)
    out.append(folder / "old_cfg.sv")
    put(out[-1], "\n".join([
        "// Settings and counters between the package of today and the one before, field by field (written by old_ctrl.py)", "package old_cfg;",
        "    function automatic old_hbm_pkg::hbm_cfg_t to_old(input hbm_pkg::hbm_cfg_t x);", copy("to_old", struct(pkg, "hbm_cfg_t")), "    endfunction",
        "    function automatic hbm_pkg::hbm_stat_t to_new(input old_hbm_pkg::hbm_stat_t x);", "        to_new = '0;", copy("to_new", struct(pkg, "hbm_stat_t")), "    endfunction", "endpackage", ""]))
    return out


def put(path, text):
    """leaves an unchanged file alone, so that nothing is built again for it"""
    if not path.exists() or path.read_text() != text: path.write_text(text)


def files(folder):
    given = os.environ.get("OLD_DIR")
    return [Path(given) / f"old_hbm_{f}.sv" for f in FILES] + [Path(given) / "old_cfg.sv"] if given else write(folder)


if __name__ == "__main__":
    print("\n".join(map(str, write(sys.argv[1]))))
