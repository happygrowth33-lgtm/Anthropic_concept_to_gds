#!/usr/bin/env python3
"""runs_queue.py: takes one line after the other out of merge/queue.txt and runs it with run.sh, until the file has no open line for ten minutes.
A line:   <name> | <settings, NAME=value ...> | <command>       '#' in front: not now. Lines may be added, moved or taken out at any time.
What has been started stands in merge/queue_done.txt (name, exit code, time); a name runs once, to repeat it take its line out there.
A name that begins with '+' runs only if the line <first part>.build ended well."""
import os, shlex, subprocess, time
from pathlib import Path
H = Path(__file__).resolve().parent; Q, D = H / "queue.txt", H / "queue_done.txt"
D.touch(); (H / "queue.pid").write_text(str(os.getpid())); idle = 0
now = lambda: time.strftime("%H:%M", time.gmtime())
while idle < 60:
    done = {l.split()[0]: l.split()[1] for l in D.read_text().splitlines() if l.strip()}; todo = None
    for l in Q.read_text().splitlines():
        if l.count("|") < 2 or l.lstrip().startswith("#"): continue
        n, env, cmd = (x.strip() for x in l.split("|", 2)); need = n.startswith("+"); n = n.lstrip("+")
        if n in done: continue
        if need and done.get(n.split(".")[0] + ".build", "0") != "0":
            with open(D, "a") as f: f.write(f"{n} skipped {now()}\n")
            continue
        todo = n, env, cmd; break
    if not todo: idle += 1; time.sleep(10); continue
    idle = 0; n, env, cmd = todo
    subprocess.run([str(H / "run.sh"), n, *shlex.split(cmd)], env=os.environ | dict(x.split("=", 1) for x in shlex.split(env)))
    log = H / "log" / f"{n}.log"; last = log.read_text(errors="replace").split()[-3:] if log.exists() else []
    with open(D, "a") as f: f.write(f"{n} {last[1] if last[:1] == ['rc'] else '?'} {now()}\n")
