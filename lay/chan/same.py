"""What is laid out against what is tested: every file that the layouts of the strip and of its cores read, compared with the merged set, module by module, without
comments and white space. A module that differs but that the layout does not contain is named as such. same.py [folder of the merged set] [run ...]"""
import hashlib, json, re, sys
from pathlib import Path
S = Path("@ROOT@"); M = Path(sys.argv[1] if len(sys.argv) > 1 else S / "merge/repo"); L = S / "lay"
md = lambda p: hashlib.md5(p.read_bytes()).hexdigest()[:8]
def core(p):                                                      # {module or package: text without comments (not inside strings) and white space}, "" = the rest of the file
    t = re.sub(r'("(?:\\.|[^"\\\n])*")|//[^\n]*|/\*.*?\*/', lambda m: m[1] or " ", p.read_text(errors="replace"), flags=re.S); d = {}
    def one(m): d[m[2]] = re.sub(r"\s+", " ", m[0]).strip(); return " "
    rest = re.sub(r"\b(module|package)\s+(\w+).*?\bend\1\b", one, t, flags=re.S); d[""] = re.sub(r"\s+", " ", rest).strip(); return d
def runs():
    for b in "hbf_base_die_ch ucie_adapter_wrap hbf_link_dev hbf_route hbf_rd_core hbf_rd_dir hbf_rd_port hbf_ecc_dec hbf_wr_ctl hbf_wr_dir hbf_mgt hbf_blk hbf_boot hbf_dat".split():
        j = [json.load(open(f)) for f in L.glob(f"jobs/{b}_asap7_*.json")]; j = [x["run"] for x in j if x["block"] == b and "." not in x["run"] and (L / "runs" / x["run"] / "src").exists()]
        made = lambda r: max((f.stat().st_mtime for f in [L / "runs" / r / f"results/asap7/{b}/base/1_synth.odb"] if f.exists()), default=(L / "runs" / r / "src").stat().st_mtime)
        if j: yield max(j, key=made)                              # the newest synthesis
total = bad = 0
for r in sys.argv[2:] or runs():
    d = L / "runs" / r / "src"; files = [f for f in sorted(d.rglob("*")) if f.suffix in (".sv", ".v", ".svh", ".vh") and "flow" not in f.relative_to(d).parts]
    text = " ".join(" ".join(core(f).values()) for f in files); out = []
    for f in files:
        q = f.relative_to(d); m = M / q; total += 1
        if not m.exists(): out.append(f"  {q} {md(f)}: not in the merged set"); continue
        a, b = core(f), core(m); diff = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
        if not diff: continue
        used = [k for k in diff if k == "" or f"module {k}" in text and len(re.findall(rf"\b{k}\b", text)) > 1 or f"package {k}" in text or k == f.stem]
        bad += bool(used); out.append(f"  {q}: laid out {md(f)}, merged {md(m)}: " + (("DIFFERS in " + ", ".join(k or "text outside modules" for k in used)) if used else "differs only in what this layout does not contain") + f" ({', '.join(diff)})")
    print(f"{r}: {len(files)} files" + ("" if out else ", all the same")); print("\n".join(out)) if out else None
print(f"{total} files compared, {bad} differ in what is laid out")
for f in sorted((L / "chan/rtl").glob("*.sv")): m = M / "rtl/hbf" / f.name; print(f"lay/chan/rtl/{f.name} {md(f)}: " + ("not in the merged set" if not m.exists() else "same" if core(f) == core(m) else f"differs from {md(m)}"))
