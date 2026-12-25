#!/usr/bin/env python3
"""Plant bugs in the glue between NPU and channel and in what the driver believes, one at a time; the tests of run.py must
catch every one.

  python tb/hbf_client/mutate.py      all of them, small sizes, reader with the sink that compares every beat
  ONLY=<regular expression>           bugs with matching names; KEEP=1 with the copy that is already built

Bugs of the glue (npu_hbf_join.sv, and the bench's use of the reader) are all in one copy that is built once; a plusarg,
+bug=<number>, switches one of them on. Bugs of the driver are planted in the copy of host.py right before the run. The copy
without a bug has to pass first. A complete run is kept in results/hbf_client_bugs.json.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NPU_ROOT = Path(os.environ.get("NPU_ROOT") or ROOT)
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbf_client")) / "mutants"
SIZE = "MODEL=small PACK=14 EXPERTS=14 BANK_LG=2 MEM_LG=15 HM_LG=17 BLK_LG=3 LB_W=3".split()
SWITCH = """package client_bug;
    function automatic int from_plusarg();
        int k;
        return $value$plusargs("bug=%d", k) != 0 ? k : 0;
    endfunction
    int n = from_plusarg();
endpackage
"""
JOIN, TB, HOST = "npu_hbf_join.sv", "tb_client.sv", "host.py"
BUGS = [  # name, file, text with the part to be broken between the marks, what stands there instead, tests
    # glue
    ("answers for the control processor go to the reader", JOIN, "assign to_cp[p]       = «r_id[p][5:0] == CP»;", "r_id[p][5:0] == 6'h3E", "mixed"),
    ("data for the reader also go to the control processor", JOIN, "assign cp_r_valid[p]  = «r_valid[p] && to_cp[p]»;", "r_valid[p]", "mixed"),
    ("command exchanged while it waits", JOIN, "assign cp[p]          = «held[p] ? held_cp[p] : cp_ar_valid[p] && !(rd_ar_valid[p] && cp_last[p])»;",
     "cp_ar_valid[p] && !(rd_ar_valid[p] && cp_last[p])", "mixed"),
    ("both users told that their command is taken", JOIN, "assign rd_ar_ready[p] = «!cp[p] && ar_ready[p]»;", "ar_ready[p]", "mixed"),
    ("user bits of the reader for everybody", JOIN, "assign ar_user[p]     = «cp[p] ? cp_ar_user[p]  : rd_ar_user[p]»;", "rd_ar_user[p]", "mixed"),
    ("slow control processor loses beats", JOIN, "assign r_ready[p]     = «to_cp[p] ? cp_r_ready[p] : rd_r_ready[p]»;", "1'b1", "mixed"),
    ("control processor goes first for ever", JOIN, "cp_ar_valid[p] && «!(rd_ar_valid[p] && cp_last[p])»;\n", "1'b1", "greedy"),
    ("ports of the reader exchanged", TB, ".rd_ar_valid(rav), .rd_ar_ready(rar), .rd_ar_id(rai), «.rd_ar_addr(raa)», .rd_ar_len(ral)",
     "{raa[3], raa[2], raa[0], raa[1]}", "mixed"),
]
DRIVER = [  # name, correct text, broken text, tests
    ("flash never switched on", "await reg(BUCC, await reg(BUCC) & ~0xC1 | 1 << 6 | 1)", "await reg(BUCC, await reg(BUCC) & ~0xC1 | 1 << 6)", "life loss"),
    ("blocks rewritten without KEEP", "await reg(BLKCFG, 2 << 4 | keep)", "await reg(BLKCFG, 2 << 4)", "life refresh"),
    ("pages of a block in steps of a row", "return (block * self.rows + row) * self.planes + plane", "return (row * self.blocks + block) * self.planes + plane", "life loss"),
    ("rows written from the last to the first", "for row in range(rows):\n            bad = await self.put(self.page(block, row), where(row), self.planes)",
     "for row in reversed(range(rows)):\n            bad = await self.put(self.page(block, row), where(row), self.planes)", "life loss"),
    ("page taken for written although there was no room", "later.append((first + j, m + 64 * j))", "pass", "crowded"),
    ("failed program not noticed", "elif st != W_OK:\n                        bad", "elif st not in (W_OK, W_FAIL):\n                        bad", "life fail"),
    ("lost page written again with what lay in the memory", "await self.p.poke(self.scratch + 64 * (pg % self.planes), await self.p.beats(good, 64))", "pass", "life loss"),
    ("page that the driver itself finds lost is passed over", "self.lost.add(pg)\n                            self.found.add(pg)", "self.found.add(pg)", "life loss"),
    ("log read one entry too far", "e = words[(k - 1) % 64 // 4] >> 128 * ((k - 1) % 4)", "e = words[k % 64 // 4] >> 128 * (k % 4)", "life loss"),
    ("causes of the interrupt not cleared", "        await reg(ISTAT, cause)\n", "", "life loss"),
    ("block and plane exchanged in the map of worn blocks", "return {divmod(512 * i + b, self.planes) for", "return {divmod(512 * i + b, self.planes)[::-1] for", "life worn"),
    ("half-full block taken for a full one", """self.rows if table[pl]["keep"] else table[pl]["next"] for""", "self.rows for", "life night"),
    ("rewrite of a half-full block never ended", "if any(n < self.rows for n in have.values()):", "if False:", "life night"),
    ("power off before the stop has ended", "            if await reg(BUCSTS) >> 2 & 3 == 2:", "            if await reg(BUCSTS) >> 2 & 3:", "life night"),
    ("stage of the next try not taken over", "stage[pg] = info", "stage[pg] = lvl", "stages"),
]


def plant():
    """Copy of the sources with a switch around every place of the glue."""
    shutil.rmtree(WORK, ignore_errors=True)
    for d in ("rtl/hbf", "rtl/hbf_ecc", "tb/hbf_client"):
        shutil.copytree(ROOT / d, WORK / d, ignore=shutil.ignore_patterns("__pycache__"))
    for f in ("rtl/hbf_rd_lane.sv", "rtl/ram_1r1w.sv", "tb/hbf_boot/nand_full.sv", "tb/hbf_top/ram_1r1w.sv"):
        (WORK / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / f, WORK / f)
    shutil.copy(NPU_ROOT / "tb/m4.py", WORK / "tb")
    (WORK / "results").mkdir()
    edits = {}
    for k, (name, file, where, bad, _) in enumerate(BUGS, 1):
        head, good, tail = re.split("[«»]", where)
        text = (ROOT / "tb/hbf_client" / file).read_text()
        assert text.count(head + good + tail) == 1, f"{name}: pattern found {text.count(head + good + tail)} times"
        at = text.index(head + good + tail) + len(head)
        edits.setdefault(file, []).append((at, at + len(good), k, good, bad))
    for file, es in edits.items():
        text = (ROOT / "tb/hbf_client" / file).read_text()
        es.sort(reverse=True)                                   # an inner place before the one around it
        while es:
            a, b, k, good, bad = es.pop(0)
            port = re.fullmatch(r"\.(\w+)\((.*)\)", good, re.S)
            value = f"(client_bug::n == {k} ? ({bad}) : ({port[2] if port else text[a:b]}))"
            value = f".{port[1]}{value}" if port else value
            text = text[:a] + value + text[b:]
            es = [(x, y + len(value) - (b - a) if y >= b else y, *rest) for x, y, *rest in es]
        (WORK / "tb/hbf_client" / file).write_text(text)
    join = WORK / "tb/hbf_client" / JOIN
    join.write_text(join.read_text().replace("`default_nettype none\n", "`default_nettype none\n" + SWITCH, 1))
    for name, good, _, _ in DRIVER:
        n = (ROOT / "tb/hbf_client" / HOST).read_text().count(good)
        assert n == 1, f"{name}: pattern found {n} times"


def run(case, **env):
    """`case`: name of the case, and after a blank the part of it."""
    name, part = (case.split() + [""])[:2]
    p = subprocess.run([sys.executable, str(WORK / "tb/hbf_client/run.py"), "day", f"CASE={name}", *([f"PARTS={part}"] if part else []), *SIZE],
                       cwd=WORK, capture_output=True, text=True,
                       env={"JOBS": "1", **os.environ, "HBF": "chan", "NPU": "lanes", "NPU_ROOT": str(WORK), "BUILD_ROOT": str(WORK / "build"), "PATIENCE_US": "800", **env}, timeout=3600)
    return p.returncode, p.stdout + p.stderr


def verdict(out):
    """What the test said: the assertion of a module, the message of the test, or that it did not end well."""
    fired = re.findall(r"(npu_hbf_join: [^\n]*|mon_pages: [^\n]*|npu_copy: [^\n]*|nand_full: [^\n]{0,80})", out)
    said = re.findall(r"(?:AssertionError|Trouble|KeyError|IndexError|ValueError): ([^\n]{0,110})", out)
    return sorted(set(fired))[:1] + said[-1:] or ["test failed"]


def main():
    if not os.environ.get("KEEP"):
        plant()
        rc, out = run("mixed", BUILD_ONLY="1", KEEP="")
        assert rc == 0, out[-3000:]
    todo = [(k, b[0], b[1], b[4], None) for k, b in enumerate(BUGS, 1)] + [(0, b[0], HOST, b[3], b[1:3]) for b in DRIVER]
    todo = [t for t in todo if re.search(os.environ.get("ONLY", ""), t[1])]
    host, whole = WORK / "tb/hbf_client" / HOST, (ROOT / "tb/hbf_client" / HOST).read_text()
    host.write_text(whole)
    for case in sorted({t[3] for t in todo}):
        rc, out = run(case, KEEP="1", PLUS="+bug=0")
        assert rc == 0, f"the copy fails without a bug in {case}: " + out[-3000:]
    print("copy without a bug: all tests pass", flush=True)
    found = {}
    for k, name, file, case, change in todo:
        host.write_text(whole.replace(*change) if change else whole)
        try:
            rc, out = run(case, KEEP="1", PLUS=f"+bug={k}")
            why = verdict(out) if rc else []
        except subprocess.TimeoutExpired:
            why = ["the simulation does not end"]
        print(f"{'caught' if why else 'MISSED'}  {name}: {' / '.join(why)}", flush=True)
        found[name] = {"file": file, "test": case, "caught_by": why}
    host.write_text(whole)
    missed = [n for n, f in found.items() if not f["caught_by"]]
    print(f"{len(found) - len(missed)} of {len(found)} bugs caught")
    if not os.environ.get("ONLY"):
        (ROOT / "results/hbf_client_bugs.json").write_text(json.dumps(
            {"command": "python tb/hbf_client/mutate.py", "size": " ".join(SIZE), "planted": len(found), "caught": len(found) - len(missed), "bugs": found}, indent=1) + "\n")
    sys.exit(len(missed))


if __name__ == "__main__":
    main()
