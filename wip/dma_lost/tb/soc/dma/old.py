"""The circuit as it was before a change, under other names, so that both can stand in one bench.

A module is old if its file has changed since the commit, or if it contains such a module. Its copy is called old_<name>; everything else is shared."""
import re
import subprocess
from pathlib import Path


def old_sources(root, folder, commit, tops):
    """Writes the old files that differ, and those that contain them, up to the modules `tops`. -> the new files"""
    git = lambda *a: subprocess.run(["git", "-C", str(root), *a], capture_output=True, text=True, check=True).stdout
    files = [f for f in git("ls-tree", "-r", "--name-only", commit, "rtl").split() if f.endswith(".sv")]
    text = {f: git("show", f"{commit}:{f}") for f in files}
    strip = {f: re.sub(r"//[^\n]*|/\*.*?\*/", " ", t, flags=re.S) for f, t in text.items()}
    names = {f: re.findall(r"^\s*module\s+(\w+)", t, re.M) for f, t in strip.items()}
    inside = {}
    every = {m for ns in names.values() for m in ns}
    for f, t in strip.items():
        for me, part in re.findall(r"^[ \t]*module\s+(\w+)(.*?)^[ \t]*endmodule", t, re.M | re.S):
            inside[me] = {w for w in re.findall(r"\b(\w+)\b", part) if w in every} - {me}
    old = {m for f in files if not (Path(root) / f).exists() or (Path(root) / f).read_text() != text[f] for m in names[f]}
    while True:
        more = {m for m, k in inside.items() if k & old} - old
        if not more:
            break
        old |= more
    # only what stands under the tops
    need, todo = set(), list(tops)
    while todo:
        m = todo.pop()
        if m not in need:
            need.add(m)
            todo += inside[m]
    old = (old & need) | set(tops)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for f in files:
        if set(names[f]) & old:
            t = text[f]
            for m in sorted(set(names[f]) | {m for m in old}):
                t = re.sub(rf"\b{m}\b(?!\.sv)", "old_" + m, t)
            p = folder / ("old_" + Path(f).name)
            p.write_text(t)
            out.append(p)
    return out


def beside(root, module, folder):
    """A module of the same name and ports that holds two: new_<module>, the text of today, and old_<module>. Outputs come from the new one and must equal the
    old one's in every cycle; words that belong to a valid bit are compared when it is set. -> its file"""
    src = next(p for p in (Path(root) / "rtl").rglob(f"{module}.sv"))
    text = src.read_text()
    head = text[text.index(f"module {module}"):]
    head = head[:head.index(");") + 2]
    ports = re.findall(r"^\s*(input\s+wire|output\s+logic|output\s+\w+)\s+((?:signed\s+)?(?:\[[^\]]+\]\s*)*)([\w ,]+?),?\s*(?://.*)?$", head, re.M)
    params = re.findall(r"^\s*parameter\s+int\s+(\w+)", head, re.M)
    outs = [(w.strip(), n.strip()) for d, w, ns in ports if d.startswith("output") for n in ns.split(",")]
    names = [n.strip() for _, _, ns in ports for n in ns.split(",")]
    valid = {}                                              # which bit says that these wires mean something
    for _, n in outs:
        pre = n.rsplit("_", 1)[0]
        for v in (pre + "_valid", re.sub(r"_(row|addr|data|q|op|d)_o$", "_v_o", n)):
            if v != n and v in [m for _, m in outs]:
                valid[n] = v
    over = "#(" + ", ".join(f".{p}({p})" for p in params) + ")"
    body = [f"`default_nettype none", head.replace(f"module {module}", f"module {module}", 1)]
    body += [f"    logic {w} x_{n};" for w, n in outs]
    body += [f"    new_{module} {over} u_new (.*);"]
    body += [f"    old_{module} {over} u_old (" + ", ".join(f".{n}(x_{n})" if n in [m for _, m in outs] else f".{n}" for n in names) + ");"]
    body += ["    int seen = 0;", "    always @(negedge clk) if (rst_n) begin", "        seen++;"]
    for w, n in outs:
        v = valid.get(n)
        if v and v.endswith("_v_o") and w.startswith("[3:0][") or v == "ar_valid":      # four lanes, a valid bit each
            body += [f"        for (int p = 0; p < 4; p++) if ({v}[p] && {n}[p] !== x_{n}[p]) $fatal(1, \"cycle %0d: {n} of lane %0d differs from the old circuit\", seen, p);"]
        else:
            body += [f"        if ({v + ' && ' if v else ''}{n} !== x_{n}) $fatal(1, \"cycle %0d: {n} differs from the old circuit\", seen);"]
    body += ["    end", "    final $display(\"%m: old and new were the same in %0d cycles\", seen);", "endmodule", "`default_nettype wire", ""]
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    both, new = folder / f"both_{module}.sv", folder / f"new_{module}.sv"
    both.write_text("\n".join(body))
    new.write_text(re.sub(rf"\bmodule {module}\b", f"module new_{module}", text))
    return [both, new]


def with_dma(root, folder):
    """eng_channel with a chan_port at its HBM side and dma_traffic that gives it commands: same name and ports. -> its file"""
    t = (Path(root) / "rtl/engine/eng_channel.sv").read_text()
    def put(a, b):
        nonlocal t
        if t.count(a) != 1:
            raise SystemExit(f"eng_channel.sv has changed: {a}")
        t = t.replace(a, b)
    put(".cs(), .wr_v()", ".cs(cs_f), .wr_v()")
    put(".um_i(136'(lb))", ".um_i(136'({cs_f, lb}))")
    put(".fw_valid(), .fw_ready(1'b1), .cu_k('0), .cu_d('0), .cu_ready(), .cs(), .*);",
        """.fw_valid, .fw_ready, .cu_k, .cu_d, .cu_ready, .cs,
        .hw_valid(s_hw_valid), .hw_ready(s_hw_ready), .hw_addr(s_hw_addr), .hw_data(s_hw_data), .hr_valid(s_hr_valid), .hr_ready(s_hr_ready), .hr_addr(s_hr_addr),
        .hd_valid(s_hd_valid), .hd_data(s_hd_data), .*);
    logic         cp_valid, cp_ready, win_open, dn_valid, er_valid;
    logic [75:0]  cp_d;
    logic [15:0]  win_close_in;
    logic [7:0]   share, dn_tag;
    logic [3:0]   dn_err;
    logic [24:0]  p_hwa, p_hra;
    assign hw_addr = HAD_W'(p_hwa);
    assign hr_addr = HAD_W'(p_hra);
    chan_port #(.HAD_W(HAD_W), .BANK_LG(BANK_LG)) u_port (.lost(1'b0), .cfg_t_prog('0), .cfg_t_erase('0), .cfg_t_read(16'd40), .cfg_open(8'd64), .cfg_erases(8'd16), .cfg_lo(25'(1 << (HAD_W-1))), .cfg_hi(25'(1 << HAD_W)),
        .er_page(), .er_lane(), .er_code(), .hw_addr(p_hwa), .hr_addr(p_hra), .*);
    dma_traffic #(.LO(1 << (HAD_W-1)), .HI(1 << HAD_W)) u_traffic (.*);""")
    put("    assign r_ready = '1;", """    logic [7:0]          cs_f, cs;
    logic                fw_valid, fw_ready, cu_ready, s_hw_valid, s_hw_ready, s_hr_valid, s_hr_ready, s_hd_valid;
    logic [2:0]          cu_k;
    logic [127:0]        cu_d;
    logic [HAD_W-1:0]    s_hw_addr, s_hr_addr;
    logic [2047:0]       s_hw_data, s_hd_data;
    assign r_ready = '1;""")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / "eng_channel.sv"
    f.write_text(t)
    return f
