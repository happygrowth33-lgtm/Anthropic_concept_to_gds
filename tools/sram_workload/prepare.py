"""Prepare two disposable RTL trees for the workload audit. Run from the repository root."""
import shutil
import sys
from pathlib import Path

src = Path.cwd()
scratch = Path(sys.argv[1]).resolve()
root = scratch / "work"
root.mkdir(parents=True, exist_ok=False)
for folder in ("rtl", "tb", "model", "sw"):
    shutil.copytree(src / folder, root / folder, ignore=shutil.ignore_patterns("*.pyc", "__pycache__"))
shutil.copyfile(src / "hbf_bw_model.py", root / "hbf_bw_model.py")
(root / "results").mkdir()
for suffix in ("a", "b"):
    trace = src / f"results/m4_ROWS2_HA_W17_gap_{suffix}.json"
    shutil.copy2(trace, root / "results" / trace.name)

monitor = """
    /* verilator lint_off PROCASSINIT */
    // Simulation-only per logical memory. Allow zero-mask writes to be elided,
    // but count them separately. Counters cover the entire run.
    longint unsigned audit_r=0, audit_w=0, audit_same=0, audit_diff=0;
    longint unsigned audit_partial=0, audit_empty=0, audit_first=0;
    logic [AW-1:0] audit_wa='0, audit_ra='0;
    /* verilator lint_on PROCASSINIT */
    wire audit_write = WRITE_EXPR;
    always @(posedge clk) begin
        if (re) audit_r <= audit_r + 1;
        if (audit_write) audit_w <= audit_w + 1;
        if (we && !audit_write) audit_empty <= audit_empty + 1;
        PARTIAL
        if (re && audit_write) begin
            if (raddr == waddr) audit_same <= audit_same + 1;
            else audit_diff <= audit_diff + 1;
            if (audit_same==0 && audit_diff==0) begin
                audit_first <= $time;
                audit_ra <= raddr; audit_wa <= waddr;
            end
        end
    end
    final begin
        $display("SRAM_STAT %m %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d",AW,DW,MASKED,audit_r,audit_w,audit_same,audit_diff,audit_partial,audit_empty,audit_first,audit_ra,audit_wa);
    end
"""

for f in ("rtl/ram_1r1w.sv", "tb/hbf_wr/ram_1r1w.sv", "rtl/hbf/hbf_ram_bw.sv"):
    masked = "ram_bw" in f
    code = monitor.replace("WRITE_EXPR", "we && (|wmask)" if masked else "we")
    partial = "if (audit_write && !(&wmask)) audit_partial <= audit_partial + 1;"
    code = code.replace("PARTIAL", partial if masked else "").replace("MASKED", str(int(masked)))
    p = root / f
    t = p.read_text()
    if t.count("endmodule") != 1:
        raise ValueError(f"Expected one module in {p}")
    p.write_text(t.replace("endmodule", code + "endmodule"))

# Keep the speed bench's timing and arithmetic stubs but use the MAC's real
# activation read pipeline on every row. The unmodified stub reads only row zero.
orig = (src / "rtl/mac_tile_fp4.sv").read_text()
a = orig.index("    logic [ROWS-1:0]           ev;")
pipeline = orig[a:orig.index("    // Eight rows", a)]
p = root / "tb/engine/fast_models.sv"
t = p.read_text()
a = t.index("    assign x_re  ")
p.write_text(t[:a] + pipeline + t[t.index("    assign y_data", a):])

# Independent 1RW A/B run. Share one address, keep the output when writing
# and fail immediately on dual requests. Leave the write buffer unchanged.
work = scratch / "single"
shutil.copytree(root, work)
p = work / "rtl/ram_1r1w.sv"
src = p.read_text()
single = src.replace('module ram_1r1w', 'module trial_1rw').replace("""    always_ff @(posedge clk) begin
        if (we) mem[waddr] <= wdata;
        if (re) rdata <= mem[raddr];
    end""","""    wire [AW-1:0] addr = we ? waddr : raddr;
    always_ff @(posedge clk) begin
        if (we && re) $fatal(1, "simultaneous read/write in %m");
        if (we) mem[addr] <= wdata;
        else if (re) rdata <= mem[addr];
    end""")
assert '$fatal' in single
p.write_text(src + '\n' + single)
p = work / 'rtl/hbm/hbm_ctrl_ram.sv'
t = p.read_text()
assert t.count('ram_1r1w #(.AW(RB_LG)') == 2
p.write_text(t.replace('ram_1r1w #(.AW(RB_LG)', 'trial_1rw #(.AW(RB_LG)'))
