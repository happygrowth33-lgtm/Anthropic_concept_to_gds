"""Every relative link and every file name in backticks of the Markdown files of a folder: does the file exist?  links.py FOLDER"""
import os, re, subprocess, sys
root = sys.argv[1]; os.chdir(root)
files = subprocess.run("git ls-files -co --exclude-standard", shell=True, capture_output=True, text=True).stdout.split("\n")
have = {f for f in files if f and os.path.exists(f)}; dirs = {os.path.dirname(f) for f in have}
while True:
    more = {os.path.dirname(d) for d in dirs} | dirs
    if more == dirs: break
    dirs = more
def head(p):
    return {re.sub(r"[^\w\- ]", "", h.lower()).strip().replace(" ", "-") for h in re.findall(r"^#+ (.*)$", open(p).read(), re.M)}
bad = []; soft = []
for f in sorted(have):
    if not f.endswith(".md"): continue
    t = open(f).read()
    for m in re.finditer(r"\]\(([^)\s]+)\)", t):
        u = m.group(1)
        if re.match(r"(https?:|mailto:)", u): continue
        path, _, anchor = u.partition("#")
        p = os.path.normpath(os.path.join(os.path.dirname(f), path)) if path else f
        if path and p not in have and p.rstrip("/") not in dirs: bad.append((f, u)); continue
        if anchor and p.endswith(".md") and anchor not in head(p): bad.append((f, u + "  (no such heading)"))
    for m in re.finditer(r"`([\w./-]+/[\w.-]+\.(?:py|sv|md|json|toml|sh|c|cpp|hpp|tcl|sdc|mk|html|txt|png|svg|gz))`", t):
        u = m.group(1)
        if u in have or os.path.normpath(os.path.join(os.path.dirname(f), u)) in have: continue
        if not any(h.endswith("/" + u) for h in have): soft.append((f, u))
print(len(bad), "broken links"); [print("  ", *b) for b in bad]
print(len(set(soft)), "names of files that are not in the repository"); [print("  ", *b) for b in sorted(set(soft))]
