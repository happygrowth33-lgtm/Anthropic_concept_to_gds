"""Values above 512 numbers: 8 sums of 56 bits + 38 bits of denominator fit into one word of 512 bits; a bank has 128 words, so 512 values (64 words) fit beside the query, 1,024 do not. The tool then writes two records (voff), and the key passes run twice.
Only dots3-note has such values (window layers). What does it cost?"""
import re, sys
src = open("design.py").read()
assert src.count('t["value"] / 512)') == 1; src = src.replace('t["value"] / 512)', 't["value"] / LIM)')
exec(compile(src.split('if __name__ == "__main__":')[0], "design.py", "exec"))
m = [mf.load(f) for f in sorted((M / "models").glob("*.toml")) if "dots" in f.name][0]
print(m["model"]["name"], {t["value"] for o in mf.expand(m).values() for t in o["attend"]})
print("RAM words: sums", 8 * 56 + 38, "bits of 512; 512 values =", 512 // 8, "words, query", 1088 // 64, "words")
for LIM in (1024, 512):
    print(LIM, [(r["requests"], round(r["util"], 3), r["tok_s"]) for r in (best_run(m, c) for c in (8000, 114400, 294000))], flush=True)
