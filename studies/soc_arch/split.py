"""Cut the clean chain.py in two: chain.py (records) and step.py (whole step)."""
from pathlib import Path
D=Path("$S/work_soc_arch/dev/model/step")
s=(D/"chain.py").read_text()
a,b=s.split("# ----------------------------------------------------------------------- the step\n")
(D/"chain.py").write_text(a.rstrip()+"\n")
(D/"step_old.txt").write_text(b)
print(len(a.splitlines()),len(b.splitlines()))
