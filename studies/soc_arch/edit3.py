from pathlib import Path
n = Path("$S/work_soc_arch/new")
def sub(f, a, b, k=1):
    p = n / f if not f.endswith(".py") else n.parent / f; s = p.read_text(); assert s.count(a) == k, (f, a[:100], s.count(a)); p.write_text(s.replace(a, b))
sub("p1.md", "a port sends at most 179 GB/s on average, its line is 0.70 busy", "a port sends at most @@PORTG@@ GB/s on average, its line is @@PORT@@ busy")
sub("p1.md", "| at most 21 GB/s per port; busiest line of rows 5 and 7 0.36, of row 6 0.58 (busiest of all); 0.27 per vector tile |", "| at most @@WR0@@ GB/s per port; busiest line of rows 5 and 7 @@ROW5@@, of row 6 @@ROW6@@ (busiest of all); @@VEC@@ per vector tile |")
sub("p1.md", "| at most 0.18 of a layer; 5.2 GB/s per stack (M4), 8.8 (V4.1-Flash), at most 25.7 (Ergo) = 0.40 of a line |", "| at most @@ACT@@ of a layer; 5.2 GB/s per stack (M4), 8.8 (V4.1-Flash), at most @@SUMS@@ (Ergo) = 0.40 of a line |")
sub("p1.md", "(`fields.py`); at most 0.17; small |", "(`fields.py`); at most @@ACK@@; small |")
sub("p1.md", "| at most 143 of the 236 GB/s of memory words;", "| at most @@BR0@@ of the 236 GB/s of memory words;")
s = (n / "p1.md").read_text(); i = s.index("16 MiB per die would give"); print(s[i - 90:i + 160])
