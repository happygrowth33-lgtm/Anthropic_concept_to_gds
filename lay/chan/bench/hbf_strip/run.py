#!/usr/bin/env python3
"""The strip of a channel (hbf_base_die_ch with hbf_channel, ways, gates, synchronisers, sideband) without its nine cores, in lockstep with its own RTL.

  python tb/hbf_strip/run.py [SEEDS=1-3] [N=60000]       REF=0: without the copy of the RTL beside it (then somebody else compares, as gate_test.py --read does)

For netlists of the strip: they are flat and hold the cores as instances without parameters. Every core is replaced by a box whose outputs are pseudo-random bits that
depend on everything that has arrived at its inputs before, so a wrong value at any pin of any core shows at its outputs and in the end at the pins of the strip.
The boxes start equal in both copies and take no notice of their inputs in the first WARM cycles: until then every register has got a value. Inputs of the
strip are random, resets fall now and then, refclk and lclk drift against each other. The function of the channel is tested by tb/hbf_top and tb/hbf_die.
"""
import os, re, subprocess, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent.parent; B = Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / "hbf_strip"
arg = dict(a.split("=", 1) for a in sys.argv[1:]); lo, _, hi = arg.get("SEEDS", "1-3").partition("-"); N = arg.get("N", "60000"); REF = os.environ.get("REF", "1") == "1"; WARM = 3000
FILES = (HERE / "files.txt").read_text().split()

MIX = """function automatic logic [63:0] mix(input logic [63:0] x);         // splitmix64
    logic [63:0] z; z = x + 64'h9E3779B97F4A7C15; z = (z ^ (z >> 30)) * 64'hBF58476D1CE4E5B9; z = (z ^ (z >> 27)) * 64'h94D049BB133111EB; return z ^ (z >> 31);
endfunction
"""


def box(name, head, seed):
    """A core with random outputs; a clock that only passes a core passes here, too."""
    p = [(d, int(w or 0) + 1, n) for d, w, n in re.findall(r"^\s*(input|output)\s+wire\s*(?:\[(\d+):0\])?\s*(\w+)", head, re.M)]
    through = [(w, n) for d, w, n in p if d == "output" and n == "ck_th_o"]; out = [(w, n) for d, w, n in p if d == "output" and n != "ck_th_o"]; inp = [n for d, w, n in p if d == "input" and n not in ("clk", "ck_th_i")]
    W, I = sum(w for w, _ in out), sum(w for d, w, n in p if d == "input" and n not in ("clk", "ck_th_i"))
    rare = lambda n: re.search(r"err|fatal|severe|trip|down|lost|stall|cancel|shut|halt", n)            # these end things: one of sixteen; ready and the like three of four, the rest one of two
    often = lambda n: re.search(r"ready|idle|trdy|gnt|run|own|ok$|presen|_on$|sts$", n)
    bias = "\n".join(f"    assign {n} = " + (f"rnd_{n} & {{{w}{{&s[3:1]}}}}" if rare(n) else f"rnd_{n} | {{{w}{{s[5]}}}}" if often(n) else f"rnd_{n}") + ";" for w, n in out)
    return (f"module {name} (\n{head}\n);\n{MIX}" + "".join(f"    logic [{w - 1}:0] rnd_{n};\n" for w, n in out) + f"""    logic [63:0] s = 64'h{seed:x}; int age = 0; wire [{I + 63}:0] i = {{64'd0, {', '.join(inp)}}}; logic [{W + 63}:0] o;
    always_ff @(posedge clk) begin
        logic [63:0] h; h = mix(s);
        if (age >= {WARM}) for (int k = 0; k < {(I + 63) // 64}; k++) h = mix(h ^ i[64 * k +: 64]);
        s <= h; age <= age + 1;
    end
    always_comb begin o = '0; for (int k = 0; k < {(W + 63) // 64}; k++) o[64 * k +: 64] = mix(s + 64'(k) * 64'h2545F4914F6CDD1D); end
    assign {{{', '.join('rnd_' + n for _, n in out)}}} = o[{W - 1}:0];
{bias}
""" + "".join(f"    assign {n} = {{{w}{{ck_th_i}}}};\n" for w, n in through) + "endmodule\n")


def bench(text):
    """All ports of the strip: inputs random, outputs compared with the copy."""
    head = re.sub(r"//[^\n]*", "", text[re.search(r"^module hbf_base_die_ch\b", text, re.M).start():]); head = head[head.index(") (") + 3:]; head = head[:head.index(");")]
    p = [(d, re.sub(r"\s+", "", w), n) for d, w, n in re.findall(r"\b(input|output)\s+(?:wire|logic)\s*((?:\[[^\]]*\]\s*)*)(\w+)", head)]
    inp = [(w, n) for d, w, n in p if d == "input" and n not in ("lclk", "refclk")]; out = [(w, n) for d, w, n in p if d == "output"]
    slow = "adp_on link_on ch_on aq_ack aq_rdata cold lived tj r_pl_cfg r_pl_cfg_vld".split(); rst = [n for _, n in inp if n.endswith("rst_n")]; fast = [n for _, n in inp if n not in slow and n not in rst]
    fill = lambda n: f"for (int k = 0; k < $bits({n}); k += 32) f_{n}[k +: 32] = $urandom;"
    return f"""`timescale 1ns/1ps
module tb;
    import hbf_pkg::*; import hbf_mgt_pkg::*; import hbf_sbreg_pkg::*;
    localparam int PL_LG = 7, BLK_LG = 10;
    logic lclk = 0, refclk = 0; int n = 0, bad = 0, many, seed;
    always #0.5 lclk = ~lclk;
    always #2.507 refclk = ~refclk;
""" + "".join(f"    logic {w} {n}; logic [$bits({n}) + 31:0] f_{n} = '0; assign {n} = f_{n}[$bits({n}) - 1:0];\n" for w, n in inp) + "".join(f"    logic {w} {n}, q_{n};\n" for w, n in out) + f"""
    hbf_base_die_ch #(.STAGES(0)) dut (.*);
""" + (f"    hbf_base_die_ch_ref #(.STAGES(0)) u_ref (.*, {', '.join(f'.{n}(q_{n})' for _, n in out)});\n" if REF else "") + f"""
    always @(posedge lclk) #0.1 begin {' '.join(fill(n) for n in fast)} end
    // Sideband from the PHY: after most resets sound requests for registers, as many as there are credits, now and then with a damaged word; else only noise
    sb_hdr_t h; logic [63:0] d; logic [3:0][31:0] w; int left = 0, at = 0, crd = 4; logic sound = 1;
    always @(posedge lclk) #0.2 begin
        f_r_pl_cfg_vld = 0; f_r_pl_cfg = {{$urandom, $urandom}}; crd += int'(r_lp_cfg_crd);
        if (!sb_rst_n || !aon_rst_n) begin left = 0; crd = 4; sound = $urandom % 4 != 0; end
        else if (!sound) f_r_pl_cfg_vld = $urandom;
        else begin
            if (left == 0 && crd > 0 && $urandom % 16 == 0) begin
                h = '0; h.op = {{1'b0, 1'($urandom), 1'($urandom), 1'b0, 1'($urandom)}}; h.be = $urandom % 2 == 0 ? '1 : 8'($urandom); h.tag = 5'($urandom);
                h.src = SB_SRC_D2D; h.dst = SB_DST_REQ; h.addr = {{SB_SPACE, 8'd0, h.op[2] ? 2'b00 : 2'($urandom), 10'($urandom)}};
                if ($urandom % 8 != 0) h.addr[2:0] = '0;
                d = h.op[0] ? {{$urandom, $urandom}} : '0; if (!h.op[3]) d[63:32] = '0;
                w = {{d, sb_seal(h, d)}}; left = h.op[0] ? 4 : 2; at = 0; crd--; if ($urandom % 64 == 0) w[$urandom % left] ^= 32'd1 << ($urandom % 32);
            end
            if (left > 0 && $urandom % 4 != 0) begin f_r_pl_cfg_vld = 1; f_r_pl_cfg[31:0] = w[at]; at++; left--; end
        end
    end
    always @(posedge refclk) #0.1 begin
        f_aq_rdata = {{$urandom, $urandom}}; f_tj = {{$urandom, $urandom}}; f_aq_ack = $urandom;
        if ($urandom % 64 == 0) begin f_adp_on = $urandom % 8 != 0; f_link_on = $urandom % 8 != 0; f_ch_on = $urandom % 8 != 0; end
        if ($urandom % 256 == 0) begin f_cold = $urandom; f_lived = $urandom; end
{chr(10).join(f"        f_{r} = f_{r} == 0 ? $urandom % 8 == 0 : $urandom % {1500 if r in ('aon_rst_n', 'sb_rst_n') else 700} != 0;" for r in rst)}
    end
""" + (f"""    always @(negedge lclk) if (n > {WARM}) begin
{chr(10).join(f'        if ({n} !== q_{n}) begin bad++; if (bad <= 8) $display("%0t {n}: %h instead of %h", $time, {n}, q_{n}); end' for _, n in out if n != "pins_clk")}
    end
""" if REF else "") + """    initial begin
        if (!$value$plusargs("N=%d", many)) many = 1000; if (!$value$plusargs("SEED=%d", seed)) seed = 1;
        void'($urandom(seed));
        while (n < many) begin @(posedge lclk); n++; end
        $display("RESULT clocks %0d differences %0d", n, bad); $finish;
    end
endmodule
"""


B.mkdir(parents=True, exist_ok=True); boxes = (HERE / "boxes.sv").read_text()          # port lists of the nine cores
(B / "boxes_rand.sv").write_text("".join(box(n, h, 0x1234567 * (k + 1)) for k, (n, h) in enumerate(re.findall(r"module (\w+) \(\n(.*?)\n\);", boxes, re.S))))
own = HERE / "ref.sv" if (HERE / "ref.sv").exists() else ROOT / "rtl/hbf/hbf_base_die_ch.sv"; text = own.read_text().replace("hbf_base_die_ch_ref", "hbf_base_die_ch")
(B / "tb.sv").write_text(bench(text)); (B / "ref.sv").write_text(re.sub(r"^module hbf_base_die_ch\b", "module hbf_base_die_ch_ref", text, flags=re.M))
cmd = ["verilator", "--binary", "--timing", "-j", os.environ.get("JOBS", "1"), "--build-jobs", os.environ.get("JOBS", "1"), "-Wno-fatal", "-Wno-WIDTH", "-Wno-lint", "-Wno-style", "-Wno-TIMESCALEMOD", "+define+SYNTHESIS", "--x-initial", "0", "--no-assert", "-O3", "-CFLAGS", "-O1 -fcoroutines",
       "--top-module", "tb", "-Mdir", str(B / "obj"), *[str(ROOT / f) for f in FILES], *([str(B / "ref.sv")] if REF else []), str(B / "boxes_rand.sv"), str(B / "tb.sv")]
if not os.environ.get("REUSE") or not (B / "obj/Vtb").exists():
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True); (B / "build.log").write_text(r.stdout)
    if r.returncode: print("\n".join(l[:300] for l in r.stdout.splitlines() if "Error" in l or "rror:" in l)[:3000]); sys.exit(1)
ok = fail = 0
for s in range(int(lo), int(hi or lo) + 1):
    o = subprocess.run([str(B / "obj/Vtb"), f"+SEED={s}", f"+N={N}"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True).stdout; m = re.search(r"RESULT clocks (\d+) differences (\d+)", o)
    good = bool(m) and m[2] == "0"; ok += good; fail += not good; print("\n".join(l[:200] for l in o.splitlines() if "instead of" in l or "RESULT" in l or "rror" in l)); print(f"** hbf_strip.seed_{s}   {'PASS' if good else 'FAIL'}", flush=True)
print(f"** TESTS={ok + fail} PASS={ok} FAIL={fail} SKIP=0 **"); sys.exit(1 if fail else 0)
