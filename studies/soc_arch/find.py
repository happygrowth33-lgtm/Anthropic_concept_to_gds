import json, sys, re
f, pat, width = sys.argv[1], re.compile(sys.argv[2]), int(sys.argv[3])
n = 0
for i, line in enumerate(open(f)):
    try: d = json.loads(line)
    except Exception: continue
    m = d.get("message", {})
    c = m.get("content")
    if m.get("role") != "assistant" or not isinstance(c, list): continue
    for b in c:
        t = b.get("thinking") or b.get("text") or ""
        for x in pat.finditer(t):
            n += 1
            print(i, b.get("type"), "...", t[max(0, x.start() - width):x.end() + width].replace("\n", " "), "\n")
            if n > int(sys.argv[4]): sys.exit()
