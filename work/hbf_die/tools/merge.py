#!/usr/bin/env python3
"""notes = both drafts with the numbers of facts.txt (lines "NAME: text", going on until the next name) -> brief/notes_hbf_die.md"""
import re, sys
from pathlib import Path
W = Path(__file__).parent
a, b = (W / "notes_draft.md").read_text(), (W / "rest_draft.md").read_text()
t = a.replace("@@REST@@", b)
facts = dict(re.findall(r"^([A-Z]+): (.*?)(?=^[A-Z]+: |\Z)", (W / "facts.txt").read_text(), re.S | re.M))
for k, v in facts.items():
    if f"@@{k}@@" not in t:
        print("no place for", k)
    t = t.replace(f"@@{k}@@", v.rstrip("\n"))
left = re.findall(r"@@\w+@@", t)
print(len(t.splitlines()), "lines", "left:", left)
if len(sys.argv) > 1:
    Path(sys.argv[1]).write_text(t.rstrip("\n") + "\n")
