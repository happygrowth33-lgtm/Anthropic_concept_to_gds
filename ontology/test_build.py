#!/usr/bin/env python3
"""Plants wrong inputs in a copy of the ontology and looks whether build.py sees them.

  python ontology/test_build.py            all of them, exit code 1 if one goes through
  python ontology/test_build.py B-06 -v    single ones, with everything that build.py says

In the copy every result gets the digest of today first, as if everything had been measured again: otherwise most states could not fall any more.
A fault is seen if the build ends with an error or the state of a requirement falls. No state may rise, except in a build that ends with an error.
B-01 to B-43 are the wrong inputs that an outside review tried on 25 December; 40 of them went through at that time. The others came later.
S-01 and the following are faults in the link from the specification to its tests (ontology/chain.py); there the requirements of the specification must
not rise. One that rises is only seen because build.py wants --accept for it, and the line says so.
E-01 and the following are stored rows of a bench that prove less than they seem to (rules/evidence.py): a test counts as passed only if the row is clear.
"""
import copy
import hashlib
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

from build import HERE, STATES, Ontology
from chain import Chain, lists
import evidence
from evidence import Evidence
from stored import Stored, Tree, faults

ROOT, TREE = HERE.parent, Tree()
GAP = "m4_ROWS2_HA_W17_gap_a.json"
MISS = {"nand_par": ["ch_n3", "ch_n4", "ch_n3x64", "ch_nblk_serial", "ch_nslc"], "stack_bw": ["stack_n3", "die_n3"], "ucie_modules": ["mod16_n3"], "gap": ["gap_on_n3", "gap_base_m4", "gap_n3_read", "gap_n3_expert"],
        "step_util": ["chain_use", "chain_use_ds", "chain_use_n3", "chain_use_ds_n3", "chain_new_m4", "chain_new_ds"], "other_model": ["chain_ds", "chain_ds_n3", "chain_ds_114"], "fits": ["interposer"],
        "nand_area": ["planes_fit3"], "cool": ["heat_limit_own"], "wear": ["life", "life_ds", "life_hot", "life_ds_hot"], "slow_corner": ["lane7_slow", "fp4_7_slow", "fp8_7_slow"]}


class Copy:
    """A small copy of the repository: what build.py reads, and nothing else."""
    def __init__(self, folder):
        self.dir, self.touched = Path(folder), set()
        for f in ["ontology/schema.toml", "ontology/objects.toml", "results/index.toml", *(p.relative_to(ROOT).as_posix() for p in (ROOT / "rules").glob("*.toml"))]:
            (self.dir / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / f, self.dir / f)
        self.fresh()
        self.kept = {f: (self.dir / f).read_text() for f in ("ontology/schema.toml", "ontology/objects.toml", "results/index.toml")}
        o = Ontology(self.dir, TREE)
        self.used = sorted({f for v in o.all("verification") for f in v["files"] if (ROOT / f).exists()})
        self.restore(self.used)

    def fresh(self):
        """Digest of today in every entry of the list. The bench that is not in the repository is replaced by another one."""
        p = self.dir / "results/index.toml"
        text, start = p.read_text().replace('lost = "the bench that wrote it is not in the repository"\n', "").replace("start = []\n", 'start = ["tb/tb_m4.sv"]\n'), {}
        for m in re.finditer(r"(?ms)^\[group\.(\w+)\]\nstart = (\[.*?\])$", text):
            start[m[1]] = json.loads(m[2])
        out = []
        for part in re.split(r"(?m)^(?=\[)", text):
            group = re.search(r'(?m)^group = "(\w+)"', part)
            mine = json.loads(re.search(r"(?m)^start = (\[.*\])$", part)[1]) if part.startswith("[[file.row]]") else start[group[1]] if group else None
            if mine and all(f in TREE.files for f in mine):
                part = re.sub(r"(?m)^(digest|content) = .*\n", "", part)            # without `content` every fault in a result has to be seen by its own check
                body = part.rstrip("\n")
                part = f'{body}\ndigest = "{TREE.digest(mine)}"' + part[len(body):]
            out.append(part)
        p.write_text("".join(out))

    def restore(self, files):
        for f in files:
            if f in getattr(self, "kept", {}):
                (self.dir / f).write_text(self.kept[f])
            else:
                shutil.copy(ROOT / f, self.dir / f)
        if (self.dir / "results/hbf_top_rates.json").exists():
            rows = json.loads((self.dir / "results/hbf_top_rates.json").read_text())
            (self.dir / "results/hbf_top_rates.json").write_text(json.dumps([{k: v for k, v in r.items() if k != "sources"} for r in rows]))
        if (tests := self.dir / "results/hbf_top_tests.json").exists():                 # a failure that stands there today would hide a planted one
            tests.write_text(json.dumps({k: v for k, v in json.loads(tests.read_text()).items() if not v.get("failed")}))
        self.touched.clear()

    # ------------------------------------------------- ways to do harm
    def rows(self, name, change):
        f = f"results/{name}"
        self.touched.add(f)
        p = self.dir / f
        d = json.loads(p.read_text())
        p.write_text(json.dumps([change(r) for r in d] if isinstance(d, list) else change(d)))

    def typed(self, name, change):
        """Somebody changes a value in a result whose digest is in the list."""
        whole = hashlib.sha256((self.dir / "results" / name).read_bytes()).hexdigest()[:12]
        self.text("results/index.toml", f'name = "{name}"\n', f'name = "{name}"\ncontent = "{whole}"\n')
        self.rows(name, change)

    def gone(self, name):
        self.touched.add(f"results/{name}")
        (self.dir / "results" / name).unlink()

    def text(self, f, old, new):
        self.touched.add(f)
        p = self.dir / f
        t = p.read_text()
        assert old in t, f"{f}: nothing to change: {old}"
        p.write_text(t.replace(old, new, 1))

    def block(self, id_, change):
        """Changes the lines of one object."""
        f = "ontology/objects.toml"
        self.touched.add(f)
        parts = re.split(r"(?m)^(?=\[\[)", (self.dir / f).read_text())
        i = [k for k, p in enumerate(parts) if f'\nid = "{id_}"\n' in p]
        assert len(i) == 1, id_
        new = change(parts[i[0]])
        assert new != parts[i[0]], f"{id_}: the fault changes nothing"
        parts[i[0]] = new
        (self.dir / f).write_text("".join(parts))


def line(key, value):
    """Sets a line of an object, whether it is there or not."""
    return lambda t: re.sub(rf"(?m)^{key} = .*$", lambda m: f"{key} = {value}", t) if re.search(rf"(?m)^{key} = ", t) else re.sub(r"(?m)^(id = .*)$", lambda m: f"{m[1]}\n{key} = {value}", t, count=1)


def drop(key):
    return lambda t: re.sub(rf"(?m)^{key} = .*\n", "", t)


def every(ids, change):
    return lambda c: [c.block(i, change) for i in ids]


def lost_row(t):
    return line("where", "{ nothing = 1 }")(t)


def put(**new):
    return lambda r: r | new


FAULTS = {
    "B-01": ("wrong = 5 in every row of the streaming run", lambda c: c.rows(GAP, put(wrong=5))),
    "B-02": ("bad = 5 and exact = false in every row", lambda c: c.rows(GAP, put(bad=5, exact=False))),
    "B-03": ("no result was compared", lambda c: c.rows(GAP, put(results=0))),
    "B-04": ("every test of the complete channel failed", lambda c: c.rows("hbf_top_tests.json", lambda d: {k: v | {"passed": 0, "failed": ["first_start (seed 1)"]} for k, v in d.items()})),
    "B-05": ("the tests of the complete channel are deleted", lambda c: c.gone("hbf_top_tests.json")),
}
FAULTS |= {f"B-{6 + i:02}": (f"the misses of {r} are called a reference", every(ids, line("reference", "true"))) for i, (r, ids) in enumerate(MISS.items())}
FAULTS |= {f"B-{17 + i:02}": (f"the rows with the misses of {r} are lost", every(MISS[r], lost_row))
           for i, r in enumerate(["nand_par", "stack_bw", "ucie_modules", "gap", "step_util", "other_model", "fits", "slow_corner"])}
FAULTS |= {
    "B-25": ("scale = 10 at a miss", every(["ch_n4"], line("scale", "10"))),
    "B-26": ("GB/s compared with TB/s: the number of channels forgotten", every(["stack_n3"], drop("times"))),
    "B-27": ("the misses in MB/s, the target in GB/s", every(MISS["nand_par"], line("unit", '"MB/s"'))),
    "B-28": ("the misses get a target of their own", every(MISS["stack_bw"], line("target", "2.7"))),
    "B-29": ("a calculated value is called measured", every(["util"], line("basis", '"rtl"'))),
    "B-30": ("a calculated value is called a run of gates", every(["util"], line("basis", '"gate"'))),
    "B-31": ("a published value is replaced by one of a layout", every(["cap4"], lambda t: drop("published")(t).replace('["ocp"]', '["v_layout"]').rstrip("\n") + '\nfile = "results/layout.json"\nwhere = { block = "pe_row_fp4", node = "asap7", clock_ps = 800 }\nfield = "die_um2"\n\n')),
    "B-32": ("the direction of a target is forgotten, 5 wrong results", lambda c: (c.block("exact", drop("aim")), c.rows(GAP, put(wrong=5)))),
    "B-33": ("an infinite speed", lambda c: (c.rows("bandwidth_BANK_LG5_base_3us.json", put(gbs=float("inf"))), c.rows("hbf_read_bandwidth.json", put(gbs=float("inf"))))),
    "B-34": ("true instead of a speed", lambda c: c.rows("hbf_top_rates.json", put(gbs=True))),
    "B-35": ("the runs with pinned experts are deleted, only calculated values are left", lambda c: [c.gone(f"m4_ROWS2_HA_W17_res_v41f{x}.json") for x in ("", "_half", "_none")]),
    "B-36": ("eight of nine models have no speed any more", lambda c: [c.rows(f.removeprefix("results/"), put(hbf_gbs=None)) for f in c.used if "_open_" in f and "gptoss" not in f]),
    "B-37": ("the runs through UCIe are deleted", lambda c: c.gone("link_slice.json")),
    "B-38": ("no layout has a slow corner any more", lambda c: c.rows("layout.json", lambda r: {k: v for k, v in r.items() if k != "fmax_mhz_SS"})),
    "B-39": ("999 routing violations and negative hold time in every layout", lambda c: c.rows("layout.json", put(route_drc=999, hold_TT=-500.0, hold_SS=-500.0, hold_FF=-500.0))),
    "B-40": ("9 wrong bytes in every run through UCIe", lambda c: (c.rows("link_slice.json", put(wrong=9)), c.rows("link_stack.json", put(wrong=9)))),
    "B-41": ("every speed run of the complete channel failed", lambda c: c.rows("hbf_top_rates.json", put(verdict="FAIL", error="assertion"))),
    "B-42": ("the results were made from other sources", lambda c: (c.rows("hbf_top_rates.json", put(sources="00000000")), c.rows("link_slice.json", put(sources="00000000")))),
    "B-43": ("all results are deleted", lambda c: [c.gone(f.removeprefix("results/")) for f in c.used]),
    "C-01": ("the misses of the 3 µs case only compare", every(MISS["gap"] + MISS["stack_bw"], lambda t: t.replace("\nmeasures = ", '\nwhy = "not the base configuration"\ncompares = '))),
    "C-02": ("a whole step that misses only compares", every(["chain_ds", "chain_ds_114"], lambda t: t.replace("\nmeasures = ", '\nwhy = "calculated"\ncompares = '))),
    "C-03": ("a run at 2 µs without its condition", every(["open_k3", "skew_2"], drop("under"))),
    "C-04": ("a run at 2 µs is said to be one at 3 µs", every(["open_k3"], line("under", '["n3"]'))),
    "C-05": ("a slip in the name of a key", every(["gap_on_n3"], lambda t: t.replace("\nmeasures = ", "\nmeasure = "))),
    "C-06": ("two rows fit", every(["mod16"], line("where", "{ modules = 16 }"))),
    "C-07": ("a file that nobody has listed", lambda c: c.text("results/index.toml", 'name = "link_stack.json"', 'name = "link_stacks.json"')),
    "C-08": ("a number in the formula of a field", every(["die_n3"], line("field", '"gbs * 1.2"'))),
    "C-09": ("a published value that comes from no source", every(["heat_limit"], line("evidence", '["v_layout"]'))),
    "C-10": ("a value is there, but the metric still waits", every(["mod16_n3"], line("pending", '"comes later"'))),
    "C-11": ("nobody wrote down the sources", lambda c: c.text("results/index.toml", next(x for x in re.split(r"(?m)^(?=\[)", c.kept["results/index.toml"]) if 'name = "link_slice.json"' in x),
             re.sub(r"(?m)^digest = .*\n", "", next(x for x in re.split(r"(?m)^(?=\[)", c.kept["results/index.toml"]) if 'name = "link_slice.json"' in x)))),
    "C-12": ("the rows have no verdict although their bench writes one", lambda c: c.rows("hbf_m4_channel.json", lambda r: {k: v for k, v in r.items() if k != "lost"})),      # not link_stack.json: its requirement also rests on hbf_die_stack.json
    "C-13": ("a target typed as text", every(["planes_fit3"], line("goal", '"100"'))),
    "C-14": ("negative hold time between registers at one corner", lambda c: c.rows("layout.json", put(hold_reg_wns_ps_TT=-3.0, hold_wns_ps_TT=-3.0))),
    "C-15": ("no scenario is the cautious one", every(["n3"], drop("cautious"))),
    "C-16": ("a value typed by hand", every(["mod16_n3"], line("value", "3.1"))),
    "C-17": ("the blocks of the base die without the word that takes the worst", every(["die_slow", "die_tt"], drop("worst"))),
    "C-18": ("a calculation for 294K tokens per request does not say so", every(["gap_base_m4"], line("under", '["n2"]'))),
    "C-19": ("the bench of the real read path says that its run failed", lambda c: c.rows("hbf_m4_channel.json", put(passed=False))),
    "C-20": ("the real read path lost three pages", lambda c: c.rows("hbf_m4_channel.json", put(lost=3))),
    "C-21": ("a value for 114K tokens counts for a requirement that asks for 294K", every(["util"], lambda t: drop("why")(t).replace("\ncompares = ", "\nmeasures = "))),
    "C-23": ("a speed typed into a stored result", lambda c: c.typed("link_slice.json", put(of_direct=101.0))),
    "C-24": ("a sentence asks for a number that nobody has", every(["d_heat"], lambda t: t.replace("{{heat_limit_own", "{{heat_limit_mine", 1))),
    "C-25": ("a question that is still open already has its answer", every(["d_package"], line("after", '"eight stacks of 8 dies"'))),
    "C-26": ("a requirement is changed by a question that is still open", every(["cool"], line("changed_by", '["d_package"]'))),
    "C-27": ("a requirement waits for something that has been decided", every(["cool"], line("waits_for", '["d_heat"]'))),
    "C-28": ("the model of the whole step was not run for hours", lambda c: c.rows("whole_step.json", lambda r: r | {"case": "lost"} if "heat" in r["case"] else r)),
    "C-22": ("the misses at the start of a step and with half of the time for attention are lost", every(["gap_first", "gap_first_big", "gap_on50"], lost_row)),
}


class Statements(Chain):
    """Only the part of chain.py that links the specification with its tests, with inputs that somebody has changed."""
    def __init__(self, base, evidence, doc, rows):
        self.o, self.ev, self.rules, self.doc, self.list = base, evidence, [], doc, rows
        self.needs()
        self.clauses()


def pick(rows, verdict="tested", tests=True):
    return next(c for c in rows if c["verdict"] == verdict and bool(c["tests"]) == tests)


def unlisted(doc, name):
    for n in doc["need"]:
        n["statements"] = [s for s in n.get("statements", []) if s != name]


def without(doc, rows, name):
    unlisted(doc, name)
    rows[:] = [c for c in rows if c["id"] != name]


def verdicts(ev, change, test=None):
    ev.seen = {k: [change(r) for r in v] if test in (None, "::".join(k)) else v for k, v in ev.seen.items()}


LINKS = {                               # each gets the requirements of the specification, their statements and the stored verdicts
    "S-01": ("a statement is lost", lambda d, c, e: c.remove(pick(c))),
    "S-02": ("a requirement forgets one of its statements", lambda d, c, e: unlisted(d, pick(c)["id"])),
    "S-03": ("every statement without a full test is taken out of both lists", lambda d, c, e: [without(d, c, x["id"]) for x in list(c) if x["verdict"] != "tested"]),
    "S-04": ("a test that no bench has", lambda d, c, e: pick(c)["tests"].append("tb/hbf/test_hbf_read.py::not_written_yet")),
    "S-05": ("a stored row that is gone", lambda d, c, e: pick(c)["rows"].append("hbf_wr_rate.json#a_row_that_is_gone")),
    "S-06": ("a statement without a test is called tested", lambda d, c, e: pick(c, "none", False).update(verdict="tested", absent=[])),
    "S-07": ("one test fails on the sources of today", lambda d, c, e: verdicts(e, lambda r: (True, "failed", *r[2:]), pick(c)["tests"][0])),
    "S-08": ("all verdicts come from other sources", lambda d, c, e: verdicts(e, lambda r: (False, *r[1:]))),
    "S-09": ("no bench has a stored verdict", lambda d, c, e: setattr(e, "seen", {})),
    "S-10": ("somebody types the state tested", lambda d, c, e: d["need"][0].update(state="tested", why="looks good")),
    "S-11": ("left out without a reason", lambda d, c, e: d["need"][0].update(state="out")),
    "S-12": ("our reading of a statement that does not exist", lambda d, c, e: d["reading"][0].update(statement="raw_1")),
    "S-13": ("an agreed change that is not in the list", lambda d, c, e: d["reading"][0].update(later=99)),
    "S-14": ("a statement stands there twice", lambda d, c, e: c.append(dict(c[0]))),
    "S-15": ("a statement of a requirement that does not exist", lambda d, c, e: c[0].update(need="nothing")),
    "S-17": ("a known fault breaks a statement that does not exist", lambda d, c, e: c.remove(next(x for x in c if x["id"] == "ucie_1064"))),
    "S-18": ("the only kind of run that shows our own fault has not passed on the files of today",
             lambda d, c, e: verdicts(e, lambda r: (False, *r[1:]) if "run.py stack" in r[2] else r, "tb/hbf_die/test_die_link.py::test_link_start")),
    "S-16": ("a new test for a statement that does not exist", lambda d, c, e: d["added"].append({"statement": "raw_1", "test": ["tb/hbf/test_hbf_read.py::order"]})),
}


def links(ids, talk):
    """The faults in the link from the specification to its tests."""
    order, tree, evidence, given, base = ["failed", "open", "older", "tested"], TREE, Evidence(), lists(), Ontology(tree=TREE)
    base.errors.clear()

    def state(plant):
        o, e, (doc, rows) = copy.copy(base), copy.copy(evidence), copy.deepcopy(given)
        o.objects, o.links, o.errors = dict(base.objects), [], []
        plant(doc, rows, e)
        Statements(o, e, doc, rows)
        return o.errors, {n["name"]: n["state"] for n in o.all("need")}
    errors, before = state(lambda d, c, e: None)
    if errors:
        sys.exit("the statements have errors without any planted fault:\n  " + "\n  ".join(errors[:20]))
    missed = 0
    for i in ids:
        what, plant = LINKS[i]
        errors, now = state(plant)
        moved = {k: (v, now.get(k)) for k, v in before.items() if now.get(k) != v}
        risen = [k for k, (a, b) in moved.items() if a in order and (b not in order or order.index(b) > order.index(a))]
        seen = bool(errors or moved)
        missed += not seen
        print(f"{'seen  ' if seen else 'MISSED'} {i}  {what}: {len(errors)} errors, {len(moved) - len(risen)} requirements of the specification fall, {len(risen)} rise"
              + " (needs --accept)" * bool(risen and not errors) + (f"  [{errors[0]}]" if errors else ""))
        for e in errors if talk else ():
            print("         ", e)
    return missed


BOOT, BLOCK, READ = "tb/hbf_boot/test_hbf_boot.py", "tb/hbf_blk/test_hbf_blk.py", "tb/hbf/test_nand.py"
XFAIL = '\n\n@cocotb.xfail(raises=Known, reason="point 19 of round two")\n@cocotb.test()\nasync def copy_not_read(dut):\n    pass\n'
RUN = {BOOT: "SEED=1-2 python tb/hbf_boot/run.py boot PL_LG=4", BLOCK: "SEED=1-2 python tb/hbf_blk/run.py blk PL_LG=4", READ: "python tb/hbf/run.py nand PL_LG=4"}
ROWS = {                                # each gets a stored row in which every test has passed, and spoils it: then this test is no proof any more
    "E-01": ("one scene of a test failed", BOOT, "cuts", lambda r: r | {"passed": r["passed"] - 1, "failed": ["cuts/scene=stop, seed 1"]}),
    "E-02": ("the same, written with a blank", BOOT, "cuts", lambda r: r | {"passed": r["passed"] - 1, "failed": ["cuts scene=stop, seed 1"]}),
    "E-03": ("a test that passes because it expects a known fault", BOOT, "copy_not_read", lambda r: r),
    "E-04": ("the row itself calls it a known fault", BOOT, "warm", lambda r: r | {"passed": r["passed"] - 1, "failed": ["warm (known fault, round two), seed 1"]}),
    "E-05": ("the row has a list of known faults", BOOT, "warm", lambda r: r | {"known": ["warm, seed 2"]}),
    "E-06": ("a test that this command leaves out", READ, "misuse", lambda r: r),
    "E-07": ("two results fewer than tests: they were written later, or did not run", BLOCK, "resets", lambda r: r | {"passed": r["passed"] - 2}),
    "E-08": ("nothing ran at all", BLOCK, "resets", lambda r: r | {"passed": 0}),
    "E-09": ("a failure that belongs to no test of the bench", BLOCK, "resets", lambda r: r | {"passed": r["passed"] - 1, "failed": ["crash at the end"]}),
    "E-10": ("the run came to no end", BLOCK, "resets", lambda r: r | {"failed": ["stopped by an assertion, seed 2"]}),
    "E-11": ("the row does not say how many passed", BLOCK, "resets", lambda r: {k: v for k, v in r.items() if k != "passed"}),
}


def proofs(ids):
    """What the evidence makes of stored rows that prove less than they seem to."""
    missed, real = 0, evidence.tests_of
    ev = evidence.Evidence.__new__(evidence.Evidence)

    def state(file, test, change):
        path = evidence.ROOT / file
        bench = next(b for b in evidence.BENCHES if path.parent == b.dir)
        env, args = evidence.words(RUN[file])
        ran = [s for s, out in bench.asked({path: evidence.tests_of(path)}, env, args).values() if not out]
        row = change({"passed": evidence.seeds(env) * sum(ran), "failed": []})
        got = bench.verdicts([path], row, RUN[file], True).get(path, {})
        ev.seen = {(file, n): [(True, v, RUN[file], bench.file.name, "", "")] for n, v in got.items()}
        return ev.of(f"{file}::{test}")[0]
    evidence.tests_of = lambda path: evidence.marks(path.read_text() + XFAIL * (path == evidence.ROOT / BOOT))
    try:
        for i in ids:
            what, file, test, change = ROWS[i]
            clean, now = state(file, "first_start" if i == "E-03" else "timing" if i == "E-06" else test, lambda r: r), state(file, test, change)
            seen = clean == "ok" and now != "ok"
            missed += not seen
            print(f"{'seen  ' if seen else 'MISSED'} {i}  {what}: {test} {clean} -> {now}")
    finally:
        evidence.tests_of = real
    for i, what, row in (("E-12", "the rate of a run whose test did not end", {"test": "not through"}), ("E-13", "the rate of a run with a failed test", {"failed": ["test_stack, seed 1"]})) if len(ids) == len(ROWS) else ():
        s = Stored()
        s.data["results/planted.json"] = {"python x": row | {"rate": {"GB_s": 3509.3}}}
        seen = bool(faults(s.rows("results/planted.json", {"entry": "rate"}, ["python x"])[0]))
        missed += not seen
        print(f"{'seen  ' if seen else 'MISSED'} {i}  {what}")
    return missed


def main():
    asked, talk = [a for a in sys.argv[1:] if a != "-v"], "-v" in sys.argv
    ids = [a for a in asked if a not in LINKS and a not in ROWS] or ([] if asked else list(FAULTS))
    more = [a for a in asked if a in LINKS] or ([] if asked else list(LINKS))
    rows = [a for a in asked if a in ROWS] or ([] if asked else list(ROWS))
    missed = (proofs(rows) if rows else 0) + (links(more, talk) if more else 0)
    if not ids:
        sys.exit(bool(missed))
    with tempfile.TemporaryDirectory() as folder:
        c = Copy(folder)
        base = Ontology(c.dir, TREE)
        base.texts()
        if base.errors:
            sys.exit("the ontology has errors without any planted fault:\n  " + "\n  ".join(base.errors[:20]))
        states = {r["id"]: r["status"] for r in base.all("requirement")}
        print("without a fault:", ", ".join(f"{k} {v}" for k, v in states.items()))
        for i in ids:
            what, plant = FAULTS[i]
            plant(c)
            o = Ontology(c.dir, TREE)
            o.texts()
            c.restore(set(c.touched))
            now = {r["id"]: r["status"] for r in o.all("requirement")}
            moved = {k: STATES.index(now.get(k, "missed")) - STATES.index(v) for k, v in states.items() if now.get(k) != v}
            fallen, risen = [k for k, v in moved.items() if v < 0], [k for k, v in moved.items() if v > 0]
            seen = bool(o.errors) or bool(fallen) and not risen
            missed += not seen
            print(f"{'seen  ' if seen else 'MISSED'} {i}  {what}: {len(o.errors)} errors" + (f", {', '.join(f'{k} {states[k]} -> {now.get(k)}' for k in moved)}" if moved else "") + (f"  [{o.errors[0]}]" if o.errors else ""))
            for e in o.errors if talk else ():
                print("         ", e)
    total = len(ids) + len(more) + len(rows) + 2 * (len(rows) == len(ROWS))
    print(f"{total} faults planted, {total - missed} seen, {missed} missed")
    sys.exit(bool(missed))


if __name__ == "__main__":
    main()
