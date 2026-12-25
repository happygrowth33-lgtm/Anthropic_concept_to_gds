from pathlib import Path
n = Path("$S/work_soc_arch/new")
def sub(f, a, b, k=1):
    p = n / f; s = p.read_text(); assert s.count(a) == k, (f, a[:100], s.count(a)); p.write_text(s.replace(a, b))
# lines saved
sub("answer.md", "- The expert weights keep their own way. Nothing of the network lies between flash and FP4 tiles: 192 GB/s per channel as today.\n", "")
sub("answer.md", "A new kind of tile needs that socket and the same outline, nothing else.", "A new kind of tile needs that socket and the same outline, nothing else. Only the expert weights keep their own way: nothing of the network lies between flash and FP4 tiles, 192 GB/s per channel as today.")
s = (n / "p1.md").read_text(); a = "Own ports of routers (to the node) have no ready signal. A node that cannot take a word is an error: assertion.\n"
assert s.count(a) == 1; s = s.replace(a, ""); b = "Two words of one plane from the same sender to the same target keep their order. Nothing else is promised."; assert s.count(b) == 1
s = s.replace(b, b + " Own ports of routers (to the node) have no ready signal: a node that cannot take a word is an error (assertion)."); (n / "p1.md").write_text(s)
sub("p2.md", "\n\n**Matrix** (outputs O", "\n- **Matrix** (outputs O")
sub("p2.md", "\n\nRecords have 64 bytes = 16 words", "\n- Records have 64 bytes = 16 words")
sub("p2.md", "\n- eng_const: the constants of `expert_engine`", " eng_const: the constants of `expert_engine`")
sub("p2.md", "\n\n**Step table.** The firmware", "\n- **Step table.** The firmware")
sub("p2.md", "\nEvent (queue 0 of the controller, 64 bytes):", "\n- Event (queue 0 of the controller, 64 bytes):")
