#!/usr/bin/env python3
"""Plant one bug at a time in a copy of the RTL of the expert engine; every one must be caught.

  ONLY=<kinds, comma>  MATCH=<a word in the name>  python tb/engine/mutate.py
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build/engine")) / "mutants"
E = "engine/"
BUGS = [  # name, file under rtl, correct text, broken text, test set
    # choices -> chains
    ("two choices of one expert in a row, first one lost", E + "eng_lists.sv", "assign cur = again ? w_q : t_rd[fb];", "assign cur = t_rd[fb];", "lists"),
    ("reader writes into both banks", E + "eng_lists.sv", "full[b] ? q_twe && read :", "full[b] ? q_twe :", "lists"),
    ("expert of the next stack taken as ours", E + "eng_lists.sv", "off[G_W-1:0] < G_W'(cfg_n)", "off[G_W-1:0] <= G_W'(cfg_n)", "lists"),
    # lots, spaces, commands
    ("empty part renamed while it waits", E + "eng_maker.sv", "if (!nk_valid) nk_part <=", "nk_part <=", "dispatch"),
    ("last token of a lot forgotten", E + "eng_maker.sv", "r_top[c] <= all ? ROW_W'(cnt[c] - 1'b1)", "r_top[c] <= all && cnt[c] > 1 ? ROW_W'(cnt[c] - 2'd2)", "dispatch"),
    ("last line of a token not copied", E + "eng_root.sv", "line == LN_W'(cfg_lines - 1'b1)", "line == LN_W'(cfg_lines - 2'd2)", "dispatch"),
    ("tokens sent for a part nobody has heard of", E + "eng_lots.sv", "(l3.res || known3)", "1'b1", "dispatch"),
    ("lots of one expert overtake each other", E + "eng_lots.sv", "ok1    <= !pv[n0] ||", "ok1    <= 1'b1 ||", "dispatch"),
    ("command before the last word", E + "eng_lots.sv", "full3  <= cnt[n2] == want2;", "full3  <= cnt[n2] + 4 >= want2;", "dispatch"),
    ("sum called for before the last expert", E + "eng_retire.sv", "left == M_W'(1)", "left <= M_W'(2)", "dispatch"),
    ("down part from the page of gate and up", E + "eng_announce.sv", "dp <= ly_page + cfg_down;", "dp <= ly_page;", "dispatch"),
    # chain
    ("events of the channels behind ignored", E + "eng_join.sv", "dn <= last ? me :", "dn <= 1'b1 ? me :", "dispatch"),
    ("word lost when the place on the chain is taken", E + "eng_xnet.sv", ".o_ready(!up_v_i[h.lane])", ".o_ready(1'b1)", "engine"),
    # arithmetic of the sums
    ("rest of the smaller number dropped", E + "eng_fadd.sv", "{wide[51:26], wide[25:0] != '0}", "{wide[51:26], 1'b0}", "out"),
    ("ties always up", E + "eng_fadd.sv", "assign up   = sh[0][3] && (sh[0][4] || sh[0][2:0] != '0);", "assign up   = sh[0][3];", "out"),
    ("first term added to the last sum", E + "eng_reduce.sv", "a3    <= sd[2].first ? '0 : fresh ? y : acc[sd[2].n];", "a3    <= fresh ? y : acc[sd[2].n];", "out"),
    ("sum that is just leaving the adder overlooked", E + "eng_reduce.sv", "fresh <= v[5] && sd[5].n == sd[1].n;", "fresh <= 1'b0;", "out"),
    ("results stored told one group early", E + "eng_out.sv", "assign full = grps[o_sd.q] + 1'b1 == cfg_gd;", "assign full = grps[o_sd.q] + 2'd2 == cfg_gd;", "engine"),
    # channel
    ("empty part overwrites the tokens of lot 0", E + "eng_channel.sv", "tk_valid && tk_ready && tk.tok != '0", "tk_valid && tk_ready", "engine"),
    ("group starts without a place for its rows", E + "eng_gather.sv", "y_room[t] <= free[t] >= (RQ_LG+1)'(ROWS);", "y_room[t] <= 1'b1;", "engine"),
    ("inputs of the down part in the neighbour's place", E + "eng_gather.sv", "assign blk    = {x_grp, ch};", "assign blk    = {x_grp, ch ^ CH_W'(1)};", "engine"),
    ("down part of a resident expert read from its start", E + "eng_lots.sv", "(s1 != COPY ? cfg_rdown : '0)", "'0", "dispatch"),
    # slice: my changes there, and the fault that the bench has found in it
    ("both tiles read one bank", "m4_slice.sv", ".x_gnt(t == 1 || !x_clash)", ".x_gnt(1'b1)", "engine"),
    ("word asked for while its write still waits", "weight_stage.sv", "!f_res[FIFO_LG] && !(r_last && r_wait);", "!f_res[FIFO_LG];", "engine"),
    ("slot keeps the counters of its last part", "weight_stage.sv", "p_st[pt_slot]   <= '0;", "", "engine"),
    ("name of a lot taken too late", "weight_stage.sv", "p_tag[tk_slot] <= tk_tag;", "if (tk_tag[TAG_W-1]) p_tag[tk_slot] <= tk_tag;", "engine"),
]
KIND = {"lists": (["lists"], {}), "dispatch": (["dispatch", "NCH=2", "ROWS=4"], {}), "out": (["out"], {}),
        "engine": (["engine", "NCH=2", "ROWS=4"], {"TESTS": "plain|many_tokens|rough_ride"})}


def run(name, file, good, bad, kind):
    d = WORK / kind                                         # the same folder every time: unchanged parts come from the compiler cache
    for sub in ("rtl", "tb"):
        shutil.rmtree(d / sub, ignore_errors=True)
        shutil.copytree(ROOT / sub, d / sub, ignore=shutil.ignore_patterns("__pycache__"))
    src = d / "rtl" / file
    text = src.read_text()
    assert text.count(good) == 1, f"{name}: pattern found {text.count(good)} times"
    src.write_text(text.replace(good, bad))
    args, env = KIND[kind]
    p = subprocess.run([sys.executable, str(d / "tb/engine/run.py"), *args], cwd=d, capture_output=True, text=True,
                       env={**os.environ, **env, "BUILD_ROOT": str(d / "build"), "RESULTS": str(d / "results")}, timeout=7200)
    out = p.stdout + p.stderr
    failed = sorted({ln.split()[1].split(".")[1] for ln in out.splitlines() if " FAIL " in ln and ln.strip().startswith("**")})
    print(f"{'caught' if failed else 'MISSED'}  {name}: {', '.join(failed) or out[-300:]}", flush=True)
    return dict(bug=name, file=file, tests=kind, caught=bool(failed), by=failed)


if __name__ == "__main__":
    only, match = os.environ.get("ONLY", ""), os.environ.get("MATCH", "")
    res = [run(*b) for b in BUGS if (not only or b[4] in only.split(",")) and match in b[0]]
    path = Path(os.environ.get("RESULTS", ROOT / "results")) / "engine_mutants.json"
    old = json.loads(path.read_text()) if path.exists() else []
    names = {b[0] for b in BUGS} - {x["bug"] for x in res}
    path.write_text("[" + ",\n ".join(json.dumps(x) for x in [x for x in old if x["bug"] in names] + res) + "]\n")
    print(f"{sum(x['caught'] for x in res)} of {len(res)} caught")
    sys.exit(sum(not x["caught"] for x in res))
