"""The benches of the complete channel (tb/hbf_top) and of the die (tb/hbf_die) for the strip as it is cut for the layout: new files, two new outputs.
Use: tb_patch.py <copy of the repository>. The changes belong into the repository together with the RTL of the strip."""
import re
import sys
from pathlib import Path
R = Path(sys.argv[1])

def change(name, *pairs):
    f = R / name; t = f.read_text()
    for a, b in pairs:
        assert a in t, (name, a)
        t = t.replace(a, b, 1)
    f.write_text(t)

change("tb/hbf_top/run.py",
       ('PART = ["hbf_fifo", "hbf_rr",', 'PART = ["hbf_fifo", "hbf_rr", "hbf_way", "hbf_tap", "hbf_adm_rt", "hbf_mgt", "hbf_dat",'),
       ('("bch_code_pkg", "bch_dec", "bch_enc")]', '("bch_code_pkg", "bch_dec", "bch_dec_seq", "bch_enc")]'))
change("tb/hbf_top/tb_hbf_top.sv",
       ("    hbf_channel #(", "    logic [1:0] pins_clk, pins_rst_n;\n    hbf_channel #("), ("dut.cmd_idle", "dut.dat_idle"))
# Resets that go through registers (hbf_rst_way, hbf_rd_core) need an edge before the first one of the clock, or they show a level by chance there
change("tb/hbf_top/tb_hbf_top.sv", ("assign pwr_i  = pwr_n && began;", "assign pwr_i  = pwr_n || !began;"),
       # a chain that starts low by chance gives no edge at all: the blocks behind it are in reset after some cycles of the clock, their assertions count from then on
       ("    initial began = 1'b0;\n", """    initial began = 1'b0;
    int n_on;
    initial begin n_on = 0; $assertoff; end
    always @(posedge clk) if (n_on < 8) begin n_on <= n_on + 1; if (n_on == 7) $asserton; end
"""))
# (state of 12:51) a variable of the write driver has the name of the new level `first`: Verilator stops
f = R / "tb/hbf_top/tb_hbf_top.sv"; a, b, c = f.read_text().partition("logic               have_r, have_a, have_w, first;")
if b: f.write_text(a + re.sub(r"\bfirst\b", "w_first", b + c))
change("tb/hbf_top/host.py", ('''        cocotb.start_soon(Clock(d.clk, 1, "ns").start())
        d.rst_n.value = 1
        d.pwr_n.value = 0
''', '''        d.rst_n.value = 1
        d.pwr_n.value = 1
        await Timer(1, "ns")
        d.pwr_n.value = 0
        await Timer(1, "ns")
        cocotb.start_soon(Clock(d.clk, 1, "ns").start())
'''))
change("tb/hbf_die/run.py",
       ('ROOT / "rtl/hbf_ecc/bch_dec.sv",', 'ROOT / "rtl/hbf_ecc/bch_dec.sv", ROOT / "rtl/hbf_ecc/bch_dec_seq.sv",'))
