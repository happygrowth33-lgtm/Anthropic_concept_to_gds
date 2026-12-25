#!/usr/bin/env python3
"""Plant one bug at a time in a copy of the RTL; every one must be caught."""
import os
import shutil
import signal
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / "mutants"
LIMIT = int(os.environ.get("LIMIT", 1200))                  # seconds for the build and the tests of one bug
BUGS = [  # name, file, correct text, broken text, test set
    ("three pages per bank", "hbf_rd_lane_ctl.sv", "!bank_cnt[win_page[i][BANK_LG-1:0]][1]", "!(&bank_cnt[win_page[i][BANK_LG-1:0]])", "channel"),
    ("retry status ignored", "hbf_rd_lane_ctl.sv", "assign cp_done = cp_v && (cp_fatal || cp_give_up || !(cp_retry || cp_later));", "assign cp_done = cp_v;", "channel"),
    ("retry stage not copied", "hbf_rd_lane_ctl.sv", "retry_v ? retry_stage[retry_slot] : 3'd0", "3'd0", "channel"),
    ("slot freed on first pass", "hbf_rd_lane_ctl.sv", "assign slot_free    = dr_pg_end && dr_last_pass;", "assign slot_free    = dr_pg_end;", "channel"),
    ("output FIFO overruns", "hbf_rd_lane_ctl.sv", "room   <= ($clog2(DEPTH+1))'(DEPTH);", "room   <= ($clog2(DEPTH+1))'(DEPTH + 1);", "channel"),
    ("page that comes later taken as lost", "hbf_rd_lane_ctl.sv", "assign st_later = st inside {ST_OFF, ST_BLOCKED, ST_PENDING};", "assign st_later = 1'b0;", "later"),
    ("later page never asked for again", "hbf_rd_lane_ctl.sv", "retry_pend | later;", "retry_pend;", "later"),
    ("later pages asked for at once", "hbf_rd_lane_ctl.sv", "assign later_go = &later_t;", "assign later_go = 1'b1;", "later"),
    ("old retry stage for new data", "hbf_rd_lane_ctl.sv", "if (cp_v && !cp_retry) retry_stage[cp_slot]  <= '0;", "", "later"),
    ("never gives up", "hbf_rd_lane_ctl.sv", "cp_later && (&rounds);", "1'b0;", "later"),
    ("gives up although pages come", "hbf_rd_lane_ctl.sv", "if (used == '0 || cp_done && !cp_later) rounds <= '0;\n            else if", "if (used == '0) rounds <= '0;\n            else if", "later"),
    ("dead flash given up page by page", "hbf_rd_lane_ctl.sv", "cp_done && !cp_later) rounds", "cp_done) rounds", "later"),
    ("no patience after an outage", "hbf_rd_lane_ctl.sv", "if (used == '0 || cp_done", "if (cp_done", "later"),
    ("a retry starts the wait of the others again", "hbf_rd_lane_ctl.sv", "if (used == '0 || cp_done && !cp_later)", "if (used == '0 || cp_v && !cp_later)", "later"),
    ("INT4 low nibble unsigned", "pe_row.sv", "{neg[o*NIN+i], w[3:0]}", "{1'b0, w[3:0]}", "slice"),
    ("accumulator not cleared", "pe_row.sv", "y_hi[o] <= (s_first ? '0 : y_hi[o])", "y_hi[o] <= y_hi[o]", "slice"),
    ("wrong token batch on replay", "mac_tile.sv", "x_base <= pass_end ? '0 : xa + 1'b1;", "x_base <= '0;", "slice"),
    # FP4 tile
    ("FP4 largest code misread", "pe_row_fp4.sv", "3'd7: mag = 4'd12;", "3'd7: mag = 4'd10;", "fp4"),
    ("FP4 small scale taken as normal", "pe_row_fp4.sv", "sig = {c[6:3] != 0, c[2:0]};", "sig = {1'b1, c[2:0]};", "fp4"),
    ("FP4 block sum loses its sign", "pe_row_fp4.sv", "ACC_W'($signed(s_p[o]))", "ACC_W'(s_p[o])", "fp4"),
    ("FP4 scales of the wrong block", "mac_tile_fp4.sv", "assign wbeat = beat - 5'd1;", "assign wbeat = beat;", "fp4"),
    ("scale per 32 taken as per 16", "mac_tile_fp4.sv", "cfg_s32 ? wbeat[3:1] : wbeat[2:0]", "wbeat[2:0]", "fp4"),
    # way through HBM, with a ring that holds one expert so that it wraps and fills up
    ("ring space reused under a read", "weight_stage_ctl.sv", "end else if (!gone[HA_W]) begin", "end else begin", "m4"),
    ("ring overfilled", "weight_stage_ctl.sv", "cfg_stage && ring_room", "cfg_stage", "m4"),
    ("read back without buffer space", "weight_stage_ctl.sv", "rs == R_READ && !f_res[FIFO_LG]", "rs == R_READ", "m4"),
    ("staged group misnamed", "weight_stage_ctl.sv", "{1'b0, p_tag[r_i], p_rp[r_i],", "{1'b0, p_tag[r_i], 6'd0,", "m4"),
    ("staged weights meet wrong tokens", "weight_stage_ctl.sv", "sg_x[1]     <= o_x;", "sg_x[1]     <= sg_x[0];", "m4"),
    ("page padding taken as weights", "weight_stage_ctl.sv", "else if (cfg_pad[s_kind] != '0)  ss <= S_PAD;", "else if (1'b0)  ss <= S_PAD;", "m4"),
    ("word read back before it is written", "weight_stage_ctl.sv", " && !(r_last && r_wait);", ";", "stage"),
    # several lots of tokens, and none
    ("weights of a further lot not kept", "weight_stage_ctl.sv", "ss <= s_more ? S_BOTH : S_LIVE;", "ss <= S_LIVE;", "m4"),
    ("ring freed before the last lot", "weight_stage_ctl.sv", "snap_p <= !p_last[f_i] ? p_base[f_i] :", "snap_p <= !p_last[f_i] ? p_ra[f_i] :", "m4"),
    ("part freed before the last lot", "weight_stage_ctl.sv", "fr_pop  <= f_ptr != s_ptr && p_last[f_i] &&", "fr_pop  <= f_ptr != s_ptr &&", "m4"),
    ("lots not told apart", "weight_stage_ctl.sv", "p_tag[tk_slot] <= tk_tag;", "p_tag[tk_slot] <= TAG_W'(tk_slot);", "m4"),
    ("second lot starts where the first ended", "weight_stage_ctl.sv", "if (turn) p_ra[d_i] <= p_base[d_i];", "if (turn) p_ra[d_i] <= p_ra[d_i];", "m4"),
    ("next lot asked for too early", "weight_stage_ctl.sv", "!p_last[i] && p_str[i] && p_st[i] == p_rp[i];", "!p_last[i] && p_st[i] == p_rp[i];", "m4"),
    ("weights nobody wants reach the tile", "weight_stage_ctl.sv", "ss == S_PICK && s_rdy && !s_nil &&", "ss == S_PICK && s_rdy &&", "m4"),
    ("weights nobody wants fetched back", "weight_stage_ctl.sv", "want[i] <= p_rdy[i] && !p_nil[i] &&", "want[i] <= p_rdy[i] &&", "m4"),
    ("slot keeps the counts of its last part", "weight_stage_ctl.sv", "p_st[pt_slot]   <= '0;", "", "m4"),
    # experts that stay in HBM
    ("resident address wraps like the ring", "weight_stage_ctl.sv", "hr_addr <= r_job ? hr_addr + 1'b1 :", "hr_addr <=", "m4"),
    ("resident group counted for a slot", "weight_stage_ctl.sv", "if (rq_push && !r_job) p_rp[r_i]", "if (rq_push) p_rp[r_i]", "m4"),
    ("ring address moved by a resident part", "weight_stage_ctl.sv", "if (rq_push && !r_job) p_ra[r_i]", "if (rq_push) p_ra[r_i]", "m4"),
    ("resident part one group short", "weight_stage_ctl.sv", "j_last   = j_grp == cfg_grps[rj_kind] - 1'b1;", "j_last   = j_grp == cfg_grps[rj_kind] - 6'd2;", "m4"),
    ("resident part goes on at the old address", "weight_stage_ctl.sv", "j_grp == '0 ? rj_addr : j_ra", "j_ra", "m4"),
    ("resident part named like a slot", "weight_stage_ctl.sv", "{1'b1, rj_tag, j_grp,", "{1'b0, rj_tag, j_grp,", "m4"),
    ("unit length with a scale per 32", "weight_stage_ctl.sv", "{units[5:0], 4'b0000}", "{units, 3'b000}", "m4s32"),
    # results stay right, only the speed drops
    ("later layer does not give way", "weight_stage_ctl.sv", "w_hold <= hr_valid && r_lay != p_layer[s_i];", "w_hold <= 1'b0;", "m4rate"),
]
FUNC = dict(FUNC="1", LAYERS="3", EXPERTS="6")
KIND = {"channel": ("channel", ["BANK_LG=4"], {}), "later": ("channel", ["BANK_LG=4", "LATER_LG=9", "ROUNDS_LG=4"], {}), "slice": ("slice", ["ROWS=16"], {}), "fp4": ("fp4", ["ROWS=8"], {}),
        "stage": ("stage", [], dict(COCOTB_TEST_FILTER="writes_held_back")),
        "m4": ("m4", ["ROWS=4", "HA_W=9", "FIFO_LG=5"], FUNC | dict(MODEL="small")),
        "m4s32": ("m4", ["ROWS=4", "HA_W=9", "FIFO_LG=5"], FUNC | dict(MODEL="small32")),
        # real experts, results/m4_ROWS2_HA_W17_first*.json: 142.2 GB/s with the rule, 80.3 without
        "m4rate": ("m4", ["ROWS=2", "HA_W=17"], dict(MODEL="m4", LAYERS="6", EXPERTS="8", ATT="0.235", FIRST="1", HRATE="96", RING="0.5", STAGE="1", MIN_GBS="130"))}


def run(bug):
    name, file, good, bad, kind = bug
    d = WORK / name.replace(" ", "_")
    shutil.rmtree(d, ignore_errors=True)
    for sub in ("rtl", "tb"):
        shutil.copytree(ROOT / sub, d / sub, ignore=shutil.ignore_patterns("__pycache__"))
    src = d / "rtl" / file
    text = src.read_text()
    assert text.count(good) == 1, f"{name}: pattern found {text.count(good)} times"
    src.write_text(text.replace(good, bad))
    tests, args, env = KIND[kind]
    p = subprocess.Popen([sys.executable, str(d / "tb/run.py"), tests, *args], cwd=d, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True,
                         env={**os.environ, **env, "BUILD_ROOT": str(d / "build"), "SIM_OPT": "-O1", "JOBS": "1", "RESULTS_DIR": str(d / "results")})
    try:
        out = p.communicate(timeout=LIMIT)[0]
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)        # the compiler or the simulator as well
        p.communicate()
        print(f"OPEN    {name}: not decided after {LIMIT} s, set LIMIT", flush=True)
        return True
    failed = sorted({l.split()[1].split(".")[1] for l in out.splitlines() if " FAIL " in l and l.strip().startswith("**")})
    print(f"{'caught' if failed else 'MISSED'}  {name}: {', '.join(failed) or out[-300:]}", flush=True)
    return not failed


ONLY, MATCH = os.environ.get("ONLY", "").split(","), os.environ.get("MATCH", "")      # test sets, a word in the name; all if empty
with ThreadPoolExecutor(int(os.environ.get("JOBS", 4))) as ex:
    sys.exit(sum(ex.map(run, [b for b in BUGS if (ONLY == [""] or b[4] in ONLY) and MATCH in b[0]])))
