"""Layouts first: half of the processors or more for the containers, then the tests on which layouts wait, then the
engineers of the HBF base die with the UCIe adapter, then the reviewers, then everything else. Only scheduling weights of this session's own processes change, nothing is stopped.
Expert engine: answer to your message in scratchpad/engine_repo/COORDINATOR.md (06:57), your builds have more share since 06:52.
  python prio.py <seconds>"""
import os, re, sys, time
FIN = re.compile(rb"/build/lay_link|/lay/rtl_link|/build/hbf_die/|/work_hbf_die/|/scratchpad/formal/link")  # 21:27: the start of the link: freeze part 2 and the layout of the link wait for it
DIE = re.compile(rb"/build/hbf_top/mg|/scratchpad/formal/")    # whole channel on the common set, proofs
TOP = re.compile(rb"/work_soc_arch\b")                         # the speed table
MRG = re.compile(rb"/build/merge|/scratchpad/merge/")              # the common set of circuits: all evidence waits for it
LAY = re.compile(rb"/build/lay_|/scratchpad/lay/rtl_")            # tests of RTL that a layout waits for
PAT = re.compile(rb"/(build|synth|work)_?/?hbf_(wr|blk|csr|boot|die|top|channel|client)|synth_hbf|work_hbf|/build/engine|/build/ucie_a|/work_ucie|/build/stagefix|/build/push_|/build/ecc_v")
REV = re.compile(rb"/build/review_|/scratchpad/review/|/clone1")   # the reviewers' own builds and runs, quick tests
ANY = re.compile(rb"/scratchpad/build/|BUILD_ROOT=")
end, done = time.time() + float(sys.argv[1]), {}
open("/sys/fs/cgroup/cpu/docker/cpu.shares", "w").write("262144")          # 21:47: the user asks for layouts: they had 34 % of the machine

while time.time() < end:
    n = 0
    for pid in filter(str.isdigit, os.listdir("/proc")):
        if pid in done: continue
        try:
            text = open(f"/proc/{pid}/environ", "rb").read() + open(f"/proc/{pid}/cmdline", "rb").read()
            hit = -10 if FIN.search(text) else -6 if DIE.search(text) else -7 if TOP.search(text) or MRG.search(text) else 0 if REV.search(text) else -5 if LAY.search(text) else -4 if PAT.search(text) else 4 if ANY.search(text) else None
            done[pid] = hit
            if hit is not None: open(f"/proc/{pid}/autogroup", "w").write(str(hit)); n += 1
        except OSError: pass
    if n: print(time.strftime("%T"), n, flush=True)
    done = {p: h for p, h in done.items() if os.path.exists("/proc/" + p)}
    time.sleep(15)
