#!/usr/bin/env python3
"""Plant one bug at a time in a copy of rtl/hbf_ecc; the tests must catch every one.

  python tb/hbf_ecc/mutate.py             all bugs, one after the other (JOBS=1)
  ONLY=4,7 python tb/hbf_ecc/mutate.py    only these (numbers in BUGS, from 0)
The results go to results/ecc_mutate.json, each as soon as it is known. Each mutant is built in its own folder under
BUILD_ROOT and tested group by group (each group a short simulation): first the C++ bench, then
the cocotb tests in three groups. The first group with a failed test or a failed assertion
catches it, and the later groups are skipped. A mutant that does not build counts as not
caught: a broken pattern must not pass for a caught bug.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock

ROOT = Path(__file__).resolve().parents[2]
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / "mutants"
BUGS = [  # name, file, correct text, broken text, kind of bug
    ("check bits in reverse order", "bch_enc.sv", "assign chk[j] = ^(d1 & ENC_MASK[j]);",
     "assign chk[j] = ^(d1 & ENC_MASK[R-1-j]);", "encoder bit order"),
    ("parity cell over data only", "bch_enc.sv", "assign par = ^(d1 & PAR_MASK);", "assign par = ^d1;", "encoder parity"),
    ("received word in cell order", "bch_dec.sv", "assign r1 = {c1[K-1:0], c1[N-1:K]};", "assign r1 = c1[N-1:0];",
     "decoder bit order"),
    ("swap when L < s", "bch_code_pkg.sv", "swap = delta != '0 && st.len <= 4'(s);", "swap = delta != '0 && st.len < 4'(s);",
     "BM condition"),
    ("B moves one place", "bch_code_pkg.sv", "(i >= 2 ? st.b[i-2] : '0)", "(i >= 1 ? st.b[i-1] : '0)", "BM update"),
    ("new length off by one", "bch_code_pkg.sv", "4'(2*s + 1) - st.len", "4'(2*s + 2) - st.len", "BM length"),
    ("gamma kept on a swap", "bch_code_pkg.sv", "bm_step.gam = swap ? delta : st.gam;", "bm_step.gam = st.gam;",
     "BM scaling"),
    ("parity cell ignored", "bch_dec.sv", "assign mis  = sp[8] ^ len[0];", "assign mis  = 1'b0;", "decision"),
    ("root count modulo 4 ignored", "bch_dec.sv", "assign fail = m4 != 2'd0 || (len >= 4'd4 && !th[2]) || ncb > 4'(T);",
     "assign fail = (len >= 4'd4 && !th[2]) || ncb > 4'(T);", "decision"),
    ("L - 4 roots taken for L", "bch_dec.sv", "assign fail = m4 != 2'd0 || (len >= 4'd4 && !th[2]) || ncb > 4'(T);",
     "assign fail = m4 != 2'd0 || ncb > 4'(T);", "decision"),
    ("carry lost in the root sum", "bch_dec.sv", "a[i] = {a[2*i][1] ^ a[2*i+1][1] ^ (a[2*i][0] & a[2*i+1][0]), a[2*i][0] ^ a[2*i+1][0]};",
     "a[i] = {a[2*i][1] ^ a[2*i+1][1], a[2*i][0] ^ a[2*i+1][0]};", "root count arithmetic"),
    ("last position never counted", "bch_dec.sv", "            if (CG*g + i < N) begin : g_on\n                assign x[i] = root",
     "            if (CG*g + i < N - 1) begin : g_on\n                assign x[i] = root", "root search range"),
    ("correction one cell off", "bch_dec.sv", "rt  <= root[N-1:R];", "rt  <= root[N-2:R-1];", "correction"),
    ("erased with 9 zeros", "bch_dec.sv", "(z5_d[0] <= 4'(ZMAX))", "(z5_d[0] <= 4'(ZMAX + 1))", "erased threshold"),
    ("one marker cell is enough", "bch_dec.sv",
     "assign mk_c = (c1[MK] & c1[MK+1]) | (c1[MK] & c1[MK+2]) | (c1[MK+1] & c1[MK+2]);",
     "assign mk_c = c1[MK] | c1[MK+1] | c1[MK+2];", "erased markers"),
    ("zero count wraps", "bch_dec.sv", "return s > 5'(ZC) ? 4'(ZC) : s[3:0];", "return s[3:0];", "erased counter"),
    ("late stages load every word", "bch_dec.sv", "assign ld[k] = HOLD ? d[k-1] : v[k-1];", "assign ld[k] = v[k-1];",
     "hold logic"),
    ("syndromes of clean words loaded", "bch_dec.sv", "if (HOLD ? v[1] && any_c : v[1]) syn[2] <= syn_c;",
     "if (v[1]) syn[2] <= syn_c;", "hold logic"),
    ("tag of the previous stage", "bch_dec.sv", "o_tag  <= tag[8];", "o_tag  <= tag[7];", "pipeline alignment"),
    ("erased data corrected", "bch_dec.sv", "o_data <= d[8] && !er[8] ? data8 ^ rt : data8;",
     "o_data <= d[8] ? data8 ^ rt : data8;", "output"),
    ("parity cell alone not counted", "bch_dec.sv", ": 3'(sp[8]);", ": 3'd0;", "ncorr"),
    ("squaring table entry wrong", "bch_code_pkg.sv", "localparam gf_t SQ [M] = '{\n        10'h001,",
     "localparam gf_t SQ [M] = '{\n        10'h003,", "generated table"),
    # planted by the independent check, most of them where the cocotb tests do not look
    ("reset leaves stage 8 valid", "bch_dec.sv", "            v <= '0;\n            d <= '0;",
     "            v[7:1] <= '0;\n            d <= '0;", "reset"),
    ("reset leaves the uecc flag", "bch_dec.sv", "            o_uecc   <= 1'b0;\n", "", "reset"),
    ("reset leaves a word in the encoder", "bch_enc.sv", "            v1      <= 1'b0;\n", "", "reset"),
    ("reset leaves the encoder answer", "bch_enc.sv", "            o_valid <= 1'b0;\n", "", "reset"),
    ("Lambda_5 dropped after step 2", "bch_code_pkg.sv", "if (i > 2*s + 1) bm_trim.lam[i] = '0;",
     "if (i > 2*s + 1 - int'(s == 2)) bm_trim.lam[i] = '0;", "BM, rare path"),
    ("B_5 dropped after step 2", "bch_code_pkg.sv", "if (i < 1 || i > 2*s + 2) bm_trim.b[i] = '0;",
     "if (i < 1 || i > 2*s + 2 - 2*int'(s == 2)) bm_trim.b[i] = '0;", "BM, rare path"),
    ("register length wraps at 8", "bch_code_pkg.sv", "bm_step.len = swap ? 4'(2*s + 1) - st.len : st.len;",
     "bm_step.len = swap ? {1'b0, 3'(2*s + 1) - st.len[2:0]} : st.len;", "BM length"),
    ("length 7 let through", "bch_dec.sv", "|| ncb > 4'(T);", "|| (ncb > 4'(T) && len != 4'd7);", "decision"),
    ("zero count waits for the markers of the next word", "bch_dec.sv", "if (v[2] && mk[2]) z3 <= z3_d[8:0];",
     "if (v[2] && mk_c) z3 <= z3_d[8:0];", "erased, neighbours"),
    ("erased by the markers of the next word", "bch_dec.sv", "er[5] <= mk[4] && ", "er[5] <= mk[3] && ", "erased, neighbours"),
    ("zero in cell 571 not counted", "bch_dec.sv", "            if (8*g + i < N) begin : g_on\n                assign x[i] = c1",
     "            if (8*g + i < N - 1) begin : g_on\n                assign x[i] = c1", "erased counter"),
    ("stale roots flip clean words", "bch_dec.sv", "o_data <= d[8] && !er[8] ? data8 ^ rt : data8;",
     "o_data <= !er[8] ? data8 ^ rt : data8;", "hold, neighbours"),
    ("a marker cell in the parity", "bch_dec.sv", "sp[2]   <= ^c1[N:0];", "sp[2]   <= ^c1[N+1:0];", "decoder parity"),
    # the root search with neighbour steps (bch_root.sv, written by gen_root.py): after a new run of the generator
    # these lines may have other numbers, then take other ones
    ("root search, wrong neighbour in a step", "bch_root.sv", "assign u[142] = u[65] ^ u[141];    // k = 202: 125, 201",
     "assign u[142] = u[65] ^ u[140];    // k = 202: 125, 201", "root search, one position"),
    ("root search, wrong input of a shared sum", "bch_root.sv", "assign su[55] = lam[0][8] ^ su[47];",
     "assign su[55] = lam[0][7] ^ su[47];", "root search, start values of one slice"),
    ("root search, wrong start value of a bit chain", "bch_root.sv", "assign w[80] = sw[5];    // index 140",
     "assign w[80] = sw[4];    // index 140", "root search, Lambda_5 in one slice"),
    ("root search, Lambda_0 missing at one position", "bch_root.sv", "^ l0) ^ u[70];    // k = 130",
     "^ 10'd0) ^ u[70];    // k = 130", "root search, one position"),
    ("root search, last slice one place off", "bch_root.sv", "assign root[571:489] = r3[82:0];",
     "assign root[571:489] = r3[83:1];", "root search, order of the slices"),
    ("data ring, the next place is read", "bch_dec.sv", "data8 |= data[2+e] & {K{place[e]}};",
     "data8 |= data[2+e] & {K{place[(e + 1) % 7]}};", "data ring"),
    ("data ring stops while the last word waits", "bch_dec.sv", "else if (v != '0) place <=", "else if (v[6:1] != '0) place <=",
     "data ring, single words"),
]


# Bugs that change nothing a test could see, with the reason (the run shows them as missed).
EQUIVALENT = {
    "late stages load every word": "syn[2] still loads only words with a non-zero syndrome, so for a clean word "
                                   "stages 3-8 load exactly the values they already hold: no output and no "
                                   "register bit changes. The hold that matters sits on syn[2] (next bug).",
}


GROUPS = ["ind",                                # tb/hbf_ecc/ind_bench.cpp, all its tests
          "test_reference_itself,test_encoder,test_clean,test_single,test_bursts,test_check_cells_only,"
          "test_markers,test_reset_in_flight",
          "test_double,test_random_1_to_6,test_seven",
          "test_heavy,test_raw_error_rate,test_erased,test_programmed_never_erased,test_erased_lookalike,"
          "test_shortened_positions,test_hold_toggles"]


def verdict(out):
    """Failed tests, 'assertion' if an SV assertion stopped the run, None if the bench did not run."""
    failed = sorted({l.split()[1].split(".")[1] for l in out.splitlines() if " FAIL " in l and l.strip().startswith("**")})
    failed += sorted({l.split()[1].rstrip(",") for l in out.splitlines() if l.startswith("  WRONG ")})      # C++ bench
    if "Assertion failed" in out:
        failed.append("assertion")
    if not failed and "** TESTS=" not in out and "all answers right" not in out:
        return None
    return failed


def run(i):
    name, file, good, bad, kind = BUGS[i]
    # always the same folder with one job, so that ccache finds the files that did not change
    d = WORK / ("one" if int(os.environ.get("JOBS", 1)) == 1 else f"{i:02d}")
    shutil.rmtree(d, ignore_errors=True)
    for sub in ("rtl/hbf_ecc", "tb/hbf_ecc"):
        shutil.copytree(ROOT / sub, d / sub, ignore=shutil.ignore_patterns("__pycache__"))
    (d / "rtl/hbf").mkdir()
    for f in ("hbf_pkg.sv", "hbf_ecc_dec.sv"):                    # the block around the decoder, for `ind`
        shutil.copy(ROOT / "rtl/hbf" / f, d / "rtl/hbf" / f)
    src = d / "rtl/hbf_ecc" / file
    text = src.read_text()
    assert text.count(good) == 1, f"{name}: pattern found {text.count(good)} times"
    src.write_text(text.replace(good, bad))
    t = time.time()
    failed, built, out = [], True, ""
    for g, tests in enumerate(GROUPS):
        bench, tests = ("ind", "") if tests == "ind" else ("func", tests)
        p = subprocess.run([sys.executable, str(d / "tb/hbf_ecc/run.py"), bench], cwd=d, capture_output=True, text=True,
                           env={**os.environ, "BUILD_ROOT": str(d / "build"), "JOBS": "1", "TESTS": tests, "STOP": "1",
                                "SIM_OPT": "-O0" if bench == "ind" else "-O1"}, timeout=36000)
        out = p.stdout + p.stderr
        f = verdict(out)
        if f is None:
            built = False
            break
        if f:
            failed = f
            break
    state = "caught" if failed else "MISSED" if built else "NO BUILD"
    print(f"{state}  {i:2d} {name}: {', '.join(failed) or out[-300:]}", flush=True)
    shutil.rmtree(d / "build", ignore_errors=True)
    return {"bug": name, "kind": kind, "file": file, "caught": bool(failed), "built": built, "failed_tests": failed,
            "groups_run": g + 1, "seconds": round(time.time() - t),
            **({"equivalent": EQUIVALENT[name]} if name in EQUIVALENT else {})}


def keep(r):
    """Every result at once: a run that is stopped keeps what it has found."""
    with LOCK:
        old = json.loads(PATH.read_text()) if PATH.exists() else {}
        old = {k: v for k, v in old.items() if k in [b[0] for b in BUGS]} | {r["bug"]: r}
        PATH.write_text(json.dumps(old, indent=1) + "\n")
    return r["caught"]


only = [int(x) for x in os.environ.get("ONLY", "").split(",") if x]
PATH, LOCK = ROOT / "results/ecc_mutate.json", Lock()
PATH.parent.mkdir(exist_ok=True)
if not only:
    PATH.unlink(missing_ok=True)
with ThreadPoolExecutor(int(os.environ.get("JOBS", 1))) as ex:
    res = list(ex.map(lambda i: keep(run(i)), only or range(len(BUGS))))
sys.exit(len(res) - sum(res))
