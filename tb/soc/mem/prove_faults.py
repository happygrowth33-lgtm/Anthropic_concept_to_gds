"""Plants faults in the circuits, one at a time, and runs the proofs of prove.py on them: each one has to be found.

  python tb/soc/mem/prove_faults.py [node end fifo count link]      environment as in prove.py"""
import json, os, shutil, sys, tempfile
from pathlib import Path
import prove as P
F = [("node", "a whole word goes past the lock", "soc/mem_node.sv", "wire                    w_can  = w_v && !hold[1] && !(lk_v && w_a == lk_a);", "wire                    w_can  = w_v && !hold[1];"),
     ("node", "a collected word goes past the lock", "soc/mem_node.sv", "wire                    cm_can = cm_v && !hold[1] && !(lk_v && cm_a == lk_a);", "wire                    cm_can = cm_v && !hold[1];"),
     ("node", "the lock does not wait for the words before it", "soc/mem_node.sv", "M_WAIT:  if (rest == '0) ms <= M_ASK;", "M_WAIT:  if (1'b1) ms <= M_ASK;"),
     ("node", "the word picked in the cycle of the lock is not counted", "soc/mem_node.sv", "rest <= wo_n - (WO_LG+1)'(up_ok);", "rest <= wo_n - (WO_LG+1)'(up_ok) - (WO_LG+1)'(wo_n > 6'd1);"),
     ("node", "ACK one word too early", "soc/mem_node.sv", "wire                    ak_ok  = aq_v && ok_n != '0;", "wire                    ak_ok  = aq_v && (ok_n != '0 || up_ok);"),
     ("node", "ACK without the report", "soc/mem_node.sv", "wire                    ak_ok  = aq_v && ok_n != '0;", "wire                    ak_ok  = aq_v;"),
     ("node", "old count for two members right behind each other", "soc/mem_node.sv", "wire  [6:0]             cnt     = (g1_fw ? g1_cnt : gc_rdata) + 7'd1;", "wire  [6:0]             cnt     = gc_rdata + 7'd1;"),
     ("node", "counter not cleared after the block is read", "soc/mem_node.sv", "assign gc_wdata = gc_put && !g1_all ? cnt : '0;", "assign gc_wdata = gc_put ? cnt : '0;"),
     ("node", "a group field does not wait for the sweep", "soc/mem_node.sv", "(!g0_grp || g0_zero) &&", ""),
     ("node", "read place given back while its field still goes out", "soc/mem_node.sv", "if (cu_end) tag_free[cu_tag] <= 1'b1;", "tag_free[cu_tag] <= 1'b1;"),
     ("node", "a tag stays free while it stands ready", "soc/mem_node.sv", "                tag_free[ft_n] <= 1'b0;\n", ""),
     ("node", "33 words on the way", "soc/mem_node.sv", "!n_v && !wo_n[WO_LG] && !aq_full", "!n_v && wo_n <= 6'd32 && !aq_full"),
     ("end", "reported when offered, not when taken", "soc/mem_end.sv", "assign n_get      = n_took || n_cfg;", "assign n_get      = n_sel || n_cfg;"),
     ("end", "a read of the ring passes in the cycle of the node", "soc/mem_end.sv", "assign hr_ready   = m_hr_ready && !mine;", "assign hr_ready   = m_hr_ready;"),
     ("end", "the ring believes that its word was taken", "soc/mem_end.sv", "assign hw_ready   = m_hw_ready && !mine;", "assign hw_ready   = m_hw_ready;"),
     ("fifo", "the queue moves on without get", "soc/mem_pkg.sv", "assign re   = n != '0 && (!valid || get);", "assign re   = n != '0;"),
     ("link", "what is still to come is not looked at", "soc/mem_link.sv", "12'(due) + 12'(k_n) + 12'({df_n, 3'd0})", "12'(k_n) + 12'({df_n, 3'd0})"),
     ("link", "room for three words more than there is", "soc/mem_link.sv", "12'(8 * ((1 << DF_LG) - 2))", "12'(8 * ((1 << DF_LG) + 1))"),
     ("link", "a request is not counted", "soc/mem_link.sv", "due  <= due + (kq_valid ? (TAG_W+5)'(k_n) : '0)", "due  <= due + (kq_valid ? (TAG_W+5)'(k_n >> 1) : '0)"),
     ("link", "words that wait count four times instead of eight", "soc/mem_link.sv", "12'({df_n, 3'd0})", "12'({df_n, 2'd0})"),
     ("count", "binary pointer instead of a Gray pointer", "soc/mem_link.sv", "return b ^ (b >> 1);", "return b;"),
     ("count", "the pointer leaves one thing early", "soc/mem_link.sv", "else if (put) {wb, wg} <= {wb_n, gray(wb_n)};", "else if (put) {wb, wg} <= {wb_n, gray(wb_n + 1'b1)};"),
     ("count", "a thing is heard of twice: the reader does not move on with the last place", "soc/mem_link.sv", "else if (get) {ab, ag} <= {ab_n, gray(ab_n)};", "else if (get && !(&ab[LG-1:0])) {ab, ag} <= {ab_n, gray(ab_n)};"),
     ("count", "the highest bit is not compared: a full line looks empty", "soc/mem_link.sv", "assign some = wg_s != ag;", "assign some = wg_s[LG-1:0] != ag[LG-1:0];"),
     ("count", "the place of the next one instead of this one", "soc/mem_link.sv", "assign r = ab[LG-1:0];", "assign r = ab_n[LG-1:0];")]
only = [a for a in sys.argv[1:]]
missed = []
for name, what, file, old, new in F:
    if only and name not in only: continue
    with tempfile.TemporaryDirectory(dir=os.environ.get("WORK_DIR")) as w:
        rtl = Path(w) / "rtl"
        for f in P.PKG + P.WHAT[name][1]:
            (rtl / f).parent.mkdir(parents=True, exist_ok=True); shutil.copy(P.RTL / f, rtl / f)
        t = (rtl / file).read_text(); assert t.count(old) == 1, (what, t.count(old))
        (rtl / file).write_text(t.replace(old, new)); keep, P.RTL = P.RTL, rtl
        r = P.prove(name, P.WHAT[name][2], reach=0); P.RTL = keep
    print(("found     " if r["failed"] else "NOT FOUND ") + f"{name}: {what}: {', '.join(r['failed'][:4])}", flush=True)
    if not r["failed"]: missed.append(what)
print("RESULT " + json.dumps({"bench": "prove_mem_faults", "missed": missed}))
