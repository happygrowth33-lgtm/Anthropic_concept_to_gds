"""A scratch copy of hbf_blk in which every register without a reset gets random contents during every reset, not only when the simulation starts.
scramble.py <folder> [engine file]    a test that passes on it shows that no old value left in such a register can matter.
S = work folder (with brief/, lay/, build/), M = the repository, both in the environment."""
import os, re, shutil, sys
from pathlib import Path
M, T = Path(os.environ["M"]), Path(sys.argv[1])
shutil.rmtree(T, ignore_errors=True)
for d in ("rtl/hbf", "tb/hbf_blk", "tb/hbf_boot"): shutil.copytree(M / d, T / d, ignore=shutil.ignore_patterns("__pycache__"))
(T / "results").mkdir()
if len(sys.argv) > 2: shutil.copy(sys.argv[2], T / "rtl/hbf/hbf_blk_eng.sv")
ENUM = {"kind": ("kind_t", 4, 10), "pick": ("pick_t", 3, 5)}         # codes that exist: the bench turns them into names
total = 0
for f in ("hbf_blk.sv", "hbf_blk_core.sv", "hbf_blk_eng.sv", "hbf_blk_look.sv", "hbf_blk_rdc.sv"):
    p = T / "rtl/hbf" / f; lines = p.read_text().splitlines(); out, i, names_all = [], 0, []
    while i < len(lines):
        l = lines[i]; m = re.match(r"(\s*)always_ff @\(posedge clk\)(.*)", l)
        if not m: out.append(l); i += 1; continue
        pad, rest = m[1], m[2]; j = i + 1; body = [rest]
        while j < len(lines) and (not lines[j].strip() or len(lines[j]) - len(lines[j].lstrip()) > len(pad)): body.append(lines[j]); j += 1
        closing = j < len(lines) and lines[j].strip().startswith("end") and rest.strip().endswith("begin")
        text = re.sub(r"//.*", "", "\n".join(body)); names = []
        for x in re.findall(r"(\{[^{}]*\}|[A-Za-z_]\w*(?:\s*\[[^\]]*\])*)\s*<=(?!=)\s*(?=[^;]*;)", text):
            for n in re.findall(r"[A-Za-z_]\w*", re.sub(r"\[[^\]]*\]", "", x)):
                if n not in names: names.append(n)
        names = [n for n in names if n not in ("NX",)]          # a comparison j.pos >= .. || NX <= STEP
        scr = [f"{pad}        {n} <= {ENUM[n][0]}'({ENUM[n][1]}'($urandom() % {ENUM[n][2]}));" if n in ENUM else f"{pad}        {n} <= $bits({n})'({{{', '.join(['$urandom()'] * 17)}}});" for n in names]
        out.append(f"{pad}always_ff @(posedge clk) begin{rest}")
        out += lines[i + 1:j] + ([lines[j]] if closing else [])
        out += [f"{pad}    if (!rst_n) begin", *scr, f"{pad}    end", f"{pad}end"]
        i = j + closing; names_all += names
    p.write_text("\n".join(out) + "\n"); total += len(names_all); print(f"{f}: {len(names_all)}: {' '.join(names_all)}")
print(total, "registers")
r = T / "tb/hbf_blk/run.py"; t = r.read_text(); a = '"--assert", '; assert t.count(a) == 1
r.write_text(t.replace(a, '"--assert", "-Wno-fatal", '))
