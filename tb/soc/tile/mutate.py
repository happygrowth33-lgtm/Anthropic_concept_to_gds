#!/usr/bin/env python3
"""Does the bench see a fault? One simulator that holds all faults of the list below, one of them chosen at the start (+planted=N, 0 = none).

  python tb/soc/tile/mutate.py write <folder>            copies of the RTL with the faults in them, for run.py (RTL=<folder>)
  RTL=<folder> python tb/soc/tile/run.py chip16 NR=16 BUILD=only       builds the simulator
  python tb/soc/tile/mutate.py run <folder of tb_tile> chip16 [names]  every fault against the tests
  python tb/soc/tile/mutate.py list
Every text must stand in the RTL exactly once: if the RTL changes, this file says so."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
# name: (what is wrong, file, text, text with the fault; $ = "this fault is chosen"[, more pairs of texts], which test has to see it)
FAULTS = dict(
    bank=("operands go to the other bank", "ctl", "= bank;\n            e_n.f.place[A_OPR_LAY_LSB", "= bank ^ $;\n            e_n.f.place[A_OPR_LAY_LSB", "mixed"),
    map_off=("block map: block 9 of a record goes to a neighbouring place", "ctl", "map_t[{de[k1_s].tag, k1_n}] <= k1_t;", "map_t[{de[k1_s].tag, k1_n}] <= k1_t ^ SLOT_LG'($ && k1_n == 5'd9);", "mat"),
    early_end=("a record ends before the last ACK", "out", "end_valid <= ak_v && left[ak_slot] == NW_W'(1);", "end_valid <= ak_v && left[ak_slot] == NW_W'($ ? 2 : 1);", "mixed"),
    trunc=("BF16 is cut instead of rounded", "pkg", "16'(m[1] && (m[0] || m[2]))", "16'(!$ && m[1] && (m[0] || m[2]))", "mixed"),
    ties=("E4M3: a tie goes up", "pkg", "11'(f[9] && (f[10] || f[8:0] != '0))", "11'(f[9] && ($ || f[10] || f[8:0] != '0))", "mixed"),
    members=("weights: one member of the group is not counted", "ctl", "dn.wto.members <= 7'(g_hi - g_lo) + 7'd1;", "dn.wto.members <= 7'(g_hi - g_lo) + 7'(!$);", "mixed"),
    no_tag=("group number of operands without the tag of the record, as before D26", "ctl", "{1'b1, run_k + 2'd1, r[R_TILE_MAT_TAG_LSB +: 2], run_set, 6'(run_code & 7'((1 << LN_LG) - 1))}",
            "$ ? {2'b11, bank, run_set, run_k, 6'(run_code & 7'((1 << LN_LG) - 1))} : {1'b1, run_k + 2'd1, r[R_TILE_MAT_TAG_LSB +: 2], run_set, 6'(run_code & 7'((1 << LN_LG) - 1))}", "meet"),
    wait=("the counter is compared without its overflow", "ctl", "S_WAIT: if (!diff[15]) st <= S_FORM;", "S_WAIT: if ($ ? cnt[`TM(WAIT_CNT)] >= `TM(WAIT_VAL) : !diff[15]) st <= S_FORM;", "mixed"),
    idle_add=("an idle record gives no ADD", "ctl", "add_n[s] <= `TM(ADD_VAL) != '0 && `TM(ADD_FAR) != 2'd1;", "add_n[s] <= !$ && `TM(ADD_VAL) != '0 && `TM(ADD_FAR) != 2'd1;", "mixed"),
    busy_bank=("operands are loaded while the bank is in use", "ctl", "(use_n[bank] == '0 && !x_busy[bank])", "(use_n[bank] == '0 && ($ || !x_busy[bank]))", "mixed"),
    use_bank=("operands are loaded before the job of the record before has been taken", "ctl", "(use_n[bank] == '0 && ", "(($ || use_n[bank] == '0) && ", "mixed"),
    list_bank=("the list buffer is used again too early", "ctl", "!(is_att && lb_busy[bank])", "!(is_att && !$ && lb_busy[bank])", "att"),
    behind=("the unit right behind the visible entries is read", "ctl", "assign i2_see = i2_d > 0;", "assign i2_see = i2_d > 0 || $ && i2_d == 0;", "att"),
    length=("15 visible entries of a unit count as 16", "ctl", "h_l <= i2_d > 26'sd15 ? 5'd16", "h_l <= i2_d > ($ ? 26'sd14 : 26'sd15) ? 5'd16", "att"),
    causal=("entries of later tokens of the step are never seen, whatever the record says", "ctl", "(`TA(CAUSAL) ? 22'(rk) + 22'd1 : 22'(q))", "(`TA(CAUSAL) || $ ? 22'(rk) + 22'd1 : 22'(q))", "att"),
    own_set=("own = 1: set of the group number from the first row", "ctl", "run_set  = own && DIE_LG != 0 ?", "run_set  = own && !$ && DIE_LG != 0 ?", "mat"),
    own_code=("half of an operand row and of its place are swapped", "ctl", "R_W'({c_row[LN_LG-1:0] >> 2, c_row[LN_LG], c_row[1:0]})", "R_W'({c_row[LN_LG-1:0] >> 2, c_row[LN_LG] ^ $, c_row[1:0]})", "mat"),
    one_copy=("results for both dies are stored in one only", "out", "c1.more <= DIE_LG != 0 && tc.both", "c1.more <= DIE_LG != 0 && !$ && tc.both", "mixed"),
    far_place=("all words for the other die name place 0", "out", "{2'b00, tile, fi}", "{2'b00, tile, $ ? 2'd0 : fi}", "mixed"),
    seven=("seven open fields at a port", "ctl", "? 3'd6 : 3'd5;", "? ($ ? 3'd7 : 3'd6) : ($ ? 3'd7 : 3'd5);", "mat"),
    sixth=("a later record takes the last place of a port", "ctl", "lim      = bs[b] == rp[QN_LG-1:0] ?", "lim      = bs[b] == rp[QN_LG-1:0] || $ ?", "mat"),
    page=("results run over a page that has not left yet", "out", "!(y_first[p] && pg_busy[p][wp[p]])", "!(y_first[p] && !$ && pg_busy[p][wp[p]])", "mat"),
    other_c=("an attention with another scale does not wait", "ctl", "(!de[gs].att || att_in == '0 ||", "(!de[gs].att || $ || att_in == '0 ||", "att"),
    rexp=("results of attention without their power of two", "out", "- 9'd127 + 9'(signed'(ox[2]));", "- 9'd127 + ($ ? 9'd0 : 9'(signed'(ox[2])));", "att"),
    shared=("a word of several rows gets the name of the last one", "out", "YR_W'((1 << cx[pg_slot[p][w.page]].shr) - 1);\n    end", "YR_W'($ ? 0 : (1 << cx[pg_slot[p][w.page]].shr) - 1);\n    end", "mat"),
    half=("results of attention go to the half of the row, not of the tile", "out", "(tc.att ? half : t_row[2])", "(tc.att && !$ ? half : t_row[2])", "att"),
    strobe=("a write of half a word is taken", "ctl", "== 2'd1 && i_e[X_REG_STROBE_LSB +: X_REG_STROBE_W] == '1;", "== 2'd1 && ($ || i_e[X_REG_STROBE_LSB +: X_REG_STROBE_W] == '1);", "regs"),
    counter0=("counter 0 can be written", "ctl", "if (reg_w && off[17:6] == '0 && off[5:0] != '0)", "if (reg_w && off[17:6] == '0 && ($ || off[5:0] != '0))", "regs"),
    table_half=("the request table of the other half", "ctl", "off[17:8] == (h ? 10'd2 : 10'd1)", "off[17:8] == (h ^ $ ? 10'd2 : 10'd1)", "att"),
    alive=("a request that has ended stays alive", "ctl", "live[t_wa] <= i_w[31];", "live[t_wa] <= i_w[31] || $ && live[t_wa];", "att"),
    give_back=("the place of a record is given back when its job has been taken", "ctl", "assign ret_ok = ended[rs] &&", "assign ret_ok = (ended[rs] || $ && rp != gp) &&", "mixed"),
    mi_lost=("a result is lost when the network does not take it at once", "out", "else if (mi_ready)   mi_valid <= 1'b0;", "else if (mi_ready || $) mi_valid <= 1'b0;", "mixed"),
    si_over=("a packet of the second plane is overwritten while it waits", "ctl", "assign o_free = !si_valid || si_ready;", "assign o_free = !si_valid || si_ready || $;", "mixed"),
    beats=("the last beat of an operand row is not loaded", "ctl", "8'(x_addr) + 1'b1 >= bk_beats[x_bank]", "8'(x_addr) + ($ ? 8'd2 : 8'd1) >= bk_beats[x_bank]", "mat"),
    old_bytes=("the end of a short result word is not zero", "out", "rq_zero <= rg > rd_ngrp;", "rq_zero <= rg > rd_ngrp && !$;", "att"),
    old_flag=("an idle record starts the job of the record before it in the same place", "ctl", "gp != sp && !none[gs] && asked[gs]", "gp != sp && (!none[gs] || $) && asked[gs]", "mixed"),
    kept=("a kept bank is loaded again from another place", "ctl", "gq_n <= keep ? '0", "gq_n <= keep && !$ ? '0", "mat"),
    q_tokens=("a token behind the last whole group of its rectangle works", "ctl", "{1'b0, dk} >= dn_s", "{1'b0, dk} >= dn_s && !$", "att"),
)
FILES = dict(ctl="tile_ctl.sv", out="tile_out.sv", pkg="tile_pkg.sv", att="tile_att.sv")


def write(folder):
    text = {k: (ROOT / "rtl/soc" / f).read_text() for k, f in FILES.items()}
    for i, (name, (_, file, old, new, _)) in enumerate(FAULTS.items(), 1):
        hits = text[file].count(old)
        if hits != 1: raise SystemExit(f"{name}: the text stands {hits} times in {FILES[file]}: {old!r}")
        text[file] = text[file].replace(old, new.replace("$", f"(planted == {i})"))
    text["pkg"] = text["pkg"].replace("package tile_pkg;\n", "package tile_pkg;\n    /* verilator lint_off UNDRIVEN */\n    int planted;                                                        // bench only: number of the fault, tb/soc/tile/mutate.py\n    /* verilator lint_on UNDRIVEN */\n", 1)
    text["att"] = text["att"].replace("    logic                        half;\n", "    initial if (!$value$plusargs(\"planted=%d\", tile_pkg::planted)) tile_pkg::planted = 0;\n    logic                        half;\n", 1)
    assert "int planted" in text["pkg"] and "planted=%d" in text["att"]
    Path(folder).mkdir(parents=True, exist_ok=True)
    for k, f in FILES.items(): (Path(folder) / f).write_text(text[k])


def run(sim, shape, names):
    """Every fault against the test that has to see it, then against the others; a fault is found when a test that passes without it fails."""
    here, missed = Path(__file__).resolve().parent, []
    number = {n: i for i, n in enumerate(FAULTS, 1)}

    def one(planted, what, seeds, **env):
        e = dict(os.environ, SIM=str(sim), PLUS=f"+planted={planted}", **env)
        p = subprocess.run([sys.executable, str(here / "run.py"), shape, f"WHAT={what}", f"SEEDS={seeds}", *KIND.get(what, [])], env=e, capture_output=True, text=True)
        if p.returncode == 0: return None
        lines = [x.strip() for x in p.stdout.splitlines() if "Fault:" in x or "AssertionError:" in x or "Error" in x and "raise" not in x]
        return lines[-1][:230] if lines else "ended with an error: " + p.stdout[-300:].replace("\n", " ")

    clean = {}
    for name in names or FAULTS:
        note, _, _, _, first = FAULTS[name]
        found = None
        for what, seeds in [(first, "1-4")] + [(w, "5-8") for w in ("mixed", "mat", "att") if w != first] + [(first, "9-16")]:
            env = {"OPR_NUMBER": "both"} if what == "meet" else {}
            if (what, seeds) not in clean: clean[what, seeds] = one(0, what, seeds, **env)
            if clean[what, seeds]:
                print(f"without a fault {what} {seeds} fails: {clean[what, seeds]}", flush=True)
                return 1
            found = one(number[name], what, seeds, **env)
            if found: break
        print(f"{'found ' if found else 'MISSED'} {number[name]:2d} {name:10s} {what:6s} {note} | {found or ''}", flush=True)
        if not found: missed.append(name)
    print(f"{len(names or FAULTS) - len(missed)} of {len(names or FAULTS)} planted faults are found", missed)
    return bool(missed)


KIND = dict(mat=["RECORDS=10", "MOST=800"], att=["RECORDS=10"], mixed=["RECORDS=10", "MOST=800"], meet=["RECORDS=4", "HOW=calm"])


if __name__ == "__main__":
    if sys.argv[1:2] == ["write"]: write(sys.argv[2])
    elif sys.argv[1:2] == ["run"]: sys.exit(run(Path(sys.argv[2]).resolve(), sys.argv[3], sys.argv[4:]))
    else:
        for i, (n, f) in enumerate(FAULTS.items(), 1): print(i, n, f[4], "-", f[0])
