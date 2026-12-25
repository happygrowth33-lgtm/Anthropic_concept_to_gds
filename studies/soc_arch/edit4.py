from pathlib import Path
n = Path("$S/work_soc_arch/new")
def sub(f, a, b, k=1):
    p = n / f if not f.endswith(".py") else n.parent / f; s = p.read_text(); assert s.count(a) == k, (f, a[:100], s.count(a)); p.write_text(s.replace(a, b))
sub("p1.md", "16 MiB per die would give 0.2 % more tokens/s, any size at most 0.5 | 0.3 % (C), for 5.8 mm2.", "16 MiB per die (5.8 mm2) would change the tokens/s by @@SCRATCH@@, any size by @@ALLRAM@@ (C).")
sub("left.md", "16 to 150 records per layer, so the controller is 0.2 to 14 % busy.", "@@RECL@@ records per layer, so the controller is @@BUSY@@ busy.")
sub("p3.md", "At 300 ns per record it is busy 0.2 to 14 % of the time, 0.4 to 0.7 % with M4 (C, `play.py`);", "At 300 ns per record it is busy @@BUSY@@ of the time, @@BUSYM4@@ with M4 (C, `play.py`);")
sub("p2.md", "16 to 150 records per layer, 1,080 to 13,728 per step (C, `play.py`, 38 models): 0.14 to 1.8 MB per table in HBM,", "@@RECL@@ records per layer, @@RECS@@ per step (C, `play.py`, 38 models): @@RECMB@@ MB per table in HBM,")
sub("p3.md", "most for MiniMax M3.1-Flash, 7 %)", "most for MiniMax M3.1-Flash, @@FOURX@@)")
sub("build_brief.py", ' "W28": two("writes into a port at 28 GB/s"),', ''' "PORTG": f"{256 * float(pick('words out of a port, average over the ports')):.0f}", "WR0": f"{float(pick('writes into a port, GB/s')):.0f}", "BR0": f"{float(pick('words to the other die, GB/s of 236')):.0f}", "ACK": f"{float(pick('acknowledgements per cycle and half')) / 8:.2f}",
 "RECL": f"{min(x['records'] for x in B.values() if 'layer' in x)} to {max(x['records'] for x in B.values() if 'layer' in x)}", "RECS": f"{min(ar):,} to {max(ar):,}", "RECMB": f"{min(ar) * 128e-6:.2f} to {max(ar) * 128e-6:.1f}",
 "BUSY": f"{min(bz):.1f} to {max(bz):.0f} %", "BUSYM4": "{:.1f} to {:.1f} %".format(*(f(300e-7 * B[f"minimax-m4@{c}"]["all_records"] / (B[f"minimax-m4@{c}"]["step_ms"] * 1e-3) for c in CTX) for f in (min, max))),
 "FOURX": f"{max(100 * (x['tok_s'] / B[k]['tok_s'] - 1) for k, x in D['four lists per tile'].items() if 'm3.1' in k):.0f} %",
 "W28": two("writes into a port at 28 GB/s"),''')
sub("build_brief.py", "V = {\n", "CTX = (8000, 32000, 114400, 294000); ar = [x[\"all_records\"] for x in B.values() if \"layer\" in x]; bz = [300e-7 * x[\"all_records\"] / (x[\"step_ms\"] * 1e-3) for x in B.values() if \"layer\" in x]\nV = {\n")
s = (n.parent / "chk_text.py").read_text()
a = s.index('for k, f in (("host_cmd", R.HOST_CMD)'); b = s.index('print("event", next(')
s = s[:a] + '''for k, f in (("host_cmd", R.HOST_CMD), ("host_ans", R.HOST_ANS)):
    q = re.search(r"`" + k + r"` \\(64 bytes\\): (.*?)\\.(?: `host_ans`|$)", t, re.M).group(1); print(k, q); print("   ", [(n, b // 32, b % 32, w) for n, b, w, _ in f])
    g, w = set(), 0
    for part in q.split(";"):
        w = int(re.match(r"\\s*w(\\d+)", part).group(1)); g |= {(32 * w + int(b), int(c)) for b, c in re.findall(r"(?<![\\d.])(\\d+)\\+(\\d+)", part)}
    miss = g - {(b, w) for n, b, w, _ in f}; bad += bool(miss); print("    in the text only:", sorted(miss))
''' + s[b:]
(n.parent / "chk_text.py").write_text(s)
