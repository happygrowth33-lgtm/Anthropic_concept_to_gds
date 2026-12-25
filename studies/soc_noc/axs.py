"""List titles found by the search page of arxiv.org."""
import sys, re, html, urllib.parse, subprocess, time
for q in sys.argv[1:]:
    u = "https://arxiv.org/search/?" + urllib.parse.urlencode(dict(query=q, searchtype="all", abstracts="hide", size=25, order=""))
    t = subprocess.run(["curl", "-sS", "-m", "50", u], capture_output=True, text=True).stdout
    print("==", q, len(t))
    for e in re.findall(r'<li class="arxiv-result">(.*?)</li>', t, re.S):
        i = re.search(r'arxiv.org/abs/([\w./-]+)', e)
        ti = re.search(r'<p class="title is-5 mathjax">(.*?)</p>', e, re.S)
        print("  ", i.group(1) if i else "?", html.unescape(re.sub(r"<[^>]+>|\s+", " ", ti.group(1))).strip() if ti else "?")
    time.sleep(3)
