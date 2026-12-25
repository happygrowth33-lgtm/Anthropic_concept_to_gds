"""Pins of the cores that leave less than usual to the strip: late_pins.py <limit ps> <Liberty> ...   (typical corner; relative to the tick of the registers inside)
An output that leaves later than the limit after the tick, or an input that wants to be there earlier than the limit before it; buses together."""
import os, re, subprocess, sys
H = os.path.dirname(os.path.abspath(__file__)); lim = float(sys.argv[1])
for lib in sys.argv[2:]:
    names = sorted({re.sub(r"\[\d+\]$", "", m) for m in re.findall(r'^\s*pin\s*\("([^"]+)"\)', open(lib).read(), re.M)})
    o = subprocess.run([sys.executable, H + "/pinsum.py", lib] + [re.escape(n) + r"(?:\[\d+\])?" for n in names], capture_output=True, text=True).stdout.splitlines()
    print("==", os.path.basename(lib), o[0])
    for l in o[1:]:
        v = [float(x) for x in re.findall(r"\.\. (-?\d+) ps after the tick|there (-?\d+) ps before", l) for x in x if x]
        if v and max(v) > lim: print("  " + re.sub(r"\(\?:.*?\)\?|\\", "", l)[:210])
