"""Second half of the notes from the result files: python3 finish.py [write]. The first half stays as it is.
It finds its files beside itself (work/hbf_blk) and in the repository above."""
import os, json, re, sys
from pathlib import Path
W = Path(__file__).resolve().parent; S = M = W.parents[1]        # the folder of this script, the repository
R = M / "results"
NOTES = S / "brief/notes_hbf_blk.md"
tests = json.loads((R / "hbf_blk_tests.json").read_text())
t = json.loads((R / "hbf_blk_times.json").read_text())
w = json.loads((R / "hbf_blk_wear.json").read_text())["runs"]
bugs = json.loads((R / "hbf_blk_bugs.json").read_text())
synth = json.loads((R / "hbf_blk_synth.json").read_text())["units"]

# one row per kind of run; the exact commands stand in the file
rows = ["| kind | runs (`results/hbf_blk_tests.json`) | tests passed | failed | simulated cycles |", "|---|---|---|---|---|"]
kinds = {}
# only rows of today's files; a kind that has none yet shows its newest ones, and says so
g = {"__file__": str(M / "tb/hbf_blk/run.py"), "__name__": "runpy"}
exec(compile((M / "tb/hbf_blk/run.py").read_text().split('if __name__ == "__main__"')[0].replace("from cocotb_tools.runner import get_runner", ""), "run.py", "exec"), g)
kind_of = lambda c: c.split("tb/hbf_blk/run.py ")[1].split()[0]
now = {k: g["digest"](g["sources"](k) + g["scripts"](k)) for k in g["SETS"]}
good = {c: r for c, r in tests.items() if r["sources"] == now[kind_of(c)]}
older = set(map(kind_of, tests)) - set(map(kind_of, good))
for k in older:
    last = max((r for c, r in tests.items() if kind_of(c) == k), key=lambda r: r.get("date") or "")["sources"]
    good |= {c: r for c, r in tests.items() if kind_of(c) == k and r["sources"] == last}
tests = dict(sorted(good.items()))
for cmd, r in tests.items():
    env, _, rest = cmd.partition("python tb/hbf_blk/run.py ")
    kind, *sizes = rest.split()
    kinds.setdefault(kind, []).append((" ".join([env.strip().replace("CASE=", ""), *(x for x in sizes if x != "PL_LG=4")]).strip() or "all", r))
for kind, runs in kinds.items():
    names = "; ".join(f"`{n}`" for n, _ in runs).replace("|", "\\|")
    if kind in older: names += " (files before the last change; not repeated since)"
    rows.append(f"| **{kind}** | {names} | {sum(r['passed'] for _, r in runs)} | {sum(len(r['failed']) for _, r in runs)} | {sum(r['simulated_cycles'] for _, r in runs):,} |")
count = lambda f: (M / "tb/hbf_blk" / f).read_text().count("@cocotb.test()")
most = max((r["transitions"] for r in tests.values() if "transitions" in r), key=len)
resets = max(((int(re.search(r"one of (\d+)", k)[1]), n) for r in tests.values() for k, n in r.get("transitions", {}).items() if k.startswith("reset in")))
states = len(re.search(r"typedef enum[^{]*\{([^}]*)\} st_t", re.sub(r"//.*", "", (M / "rtl/hbf/hbf_blk_eng.sv").read_text()))[1].split(","))
cover = {c["files"].get("hbf_cmd.sv") and "cmd" or "blk": c for c in json.loads((R / "hbf_blk_cover.json").read_text()).values()}
never = [x.split(":")[0] + ":" + x.split(":")[1].split()[0] for x in cover["blk"]["never"] + cover["cmd"]["never"]]
by = {}
for b in bugs["bugs"].values():
    by[b["file"]] = by.get(b["file"], 0) + 1
TESTS = "\n".join(rows) + f"""

The run with all tests of `hbf_blk` counts {len(most) - any(k.startswith('reset in') for k in most)} different transitions and answers. Resets: {resets[1]} in the run of the kind `reset`, in {resets[0]} of the {states} states of the engine, each time a whole walk and a comparison of all tables behind them.
**Planted bugs: {bugs['caught']} of {bugs['planted']} caught** ({', '.join(f'{n} in `{f}`' for f, n in by.items())}), one at a time. Earlier runs had missed twelve in all (ten of 61, one of 66, one of 68): each led to a better test.
**Lines and branches reached** (`COVER=1`, one seed, `results/hbf_blk_cover.json`): {cover['blk']['reached']} of {cover['blk']['points']} in `hbf_blk*`, {cover['cmd']['reached']} of {cover['cmd']['points']} in `hbf_cmd`. Never reached: {', '.join(f'`{x}`' for x in never)} (a `return` in a loop that the counter misses, test `jobs` gets the answer that only it can give; and the `default` of the state machine, for codes that it never takes). The first measurement had shown two places without a test: `both_blocks_weak` and `tables_that_disagree` came from it, with a planted bug each. Expressions and signals (toggles) were not measured"""

def pair(k):
    return f"{t['answer_' + k + '_cycles_at_rest']} | {t['answer_' + k + '_cycles_when_busy']}"
TIMES = ["| `wb_valid` -> `wa_valid`, longest | nothing else to do | everybody else asks all the time |", "|---|---|---|"]
for k, name in (("ASK_other_page", "ASK; OPEN, page > 0"), ("OPEN_page_0", "**OPEN, page 0**: a look at all 68 blocks (aim: 100)"),
                ("DONE_other_page", "DONE, page > 0"), ("DONE_page_0", "DONE, page 0"), ("FAIL_other_page", "FAIL"), ("ERFAIL_page_0", "ERFAIL")):
    TIMES.append(f"| {name} | {pair(k)} |")
assert t["answer_ASK_other_page_cycles_when_busy"] == t["answer_OPEN_other_page_cycles_when_busy"]
TIMES.append(f"| 512 bits of the bitmap (aim: 600) | {t['bitmap_512_bits_cycles_at_rest']} | {t['bitmap_512_bits_cycles_when_busy']:,} |")
TIMES = "\n".join(TIMES) + f"""

"Everybody": reads over the limit on both channels, lost pages, a zone swap or clear, a Secure Erase, the bitmap and questions of the registers without a pause; no real traffic comes near to that. Walk after a start or reset {t['walk_cycles']:,}. Zone swap {t['zone_swap_cycles']:,}. Secure Erase: first part {t['secure_erase_first_part_cycles_per_zone']:,} per zone; then, right after a start, all {t['secure_erase_erases']:,} blocks of the channel, one per plane at a time, at most
{t['secure_erase_gap_between_erases_of_a_plane_cycles']:,} between two erases of a plane; {t['secure_erase_nothing_to_do_cycles']:,} if nothing has been written since the last one. `hbf_cmd`: 5 cycles from the read path to the pins, 2 for programs and erases, one command per cycle and channel with 128 planes; at most 16 reads overtake a program."""

def line(name, k, note):
    d = w[k]["design"]
    return f"| {name} | {d['mean']} | {d['sigma']} | {d['least']}..{d['most']:,} | {note} |"
u, h = w["uniform, WLS = 01"], w["uniform, WLS = 10"]
hot, one = w["one block of ten gets nine of ten rewrites, WLS = 01"], w["one block of every plane gets all rewrites, WLS = 01"]
long_run = u["rule_alone_by_rewrites_per_plane"]
WEAR = "\n".join(["| blocks that are rewritten | mean | sigma | fewest..most erases | compare |", "|---|---|---|---|---|",
    line("at random, WLS = 01b", "uniform, WLS = 01", f"theory: sigma {u['theory']['sigma']} (fewest erases first, many blocks); {u['theory']['sigma_first_come_first_served']} if spare blocks were used in turn"),
    line("at random, WLS = 10b (stay in place)", "uniform, WLS = 10", f"theory: sigma {h['theory']['sigma']}"),
    line("one of ten gets nine of ten rewrites, 01b", "one block of ten gets nine of ten rewrites, WLS = 01", f"most {hot['most_erases_without_levelling']:,} without levelling"),
    line("always the same one of a plane, 01b", "one block of every plane gets all rewrites, WLS = 01", f"most {one['most_erases_without_levelling']:,} without levelling: it shares with the 4 spare ones only")]) + f"""

The spread stops growing: sigma {' / '.join(str(x['sigma']) for x in long_run.values())} after {' / '.join(f'{int(n):,}' for n in long_run)} rewrites per plane (the rule alone, in Python; theory in the long run {u['theory']['sigma_in_the_long_run']}). The theory holds for many blocks per plane; with 68 it is 10 to 25 % off, therefore every counter is also compared with the rule itself."""

# the newest layout whose checks have come to their end
RUN = next(r for r in ("hbf_blk_asap7_1000_cg_v4", "hbf_blk_asap7_1000_cg_v3", "hbf_blk_asap7_1000_cg_v2") if (S / f"lay/runs/{r}.check/drc.json").exists() and (S / f"lay/runs/{r}/signoff_FF.txt").exists())
sg = {c: dict(re.findall(r"^SIGNOFF asap7 hbf_blk \S+ (\S+) (\S+)", (S / f"lay/runs/{RUN}/signoff_{c}.txt").read_text(), re.M)) for c in ("TT", "SS", "FF")}
mhz = lambda c, k="fmax_mhz": f"{int(sg[c][k]):,}"
low = lambda k: min(float(sg[c][k]) for c in sg)
assert low("hold_wns_ps") > 0 > low("strict_hold_wns_ps")
drc = json.loads((S / f"lay/runs/{RUN}.check/drc.json").read_text())
events = (S / "lay/events.log").read_text()
check = re.findall(rf"{RUN}\.check: done: (.*)", events)[-1]
proof = json.loads((S / "lay/write/rtl_proof/hbf_blk_asap7_1000_cg_v3.json").read_text())
assert proof["equal"] and all(x["found"] for x in proof["faults"])
what = {"hbf_blk_core": "`hbf_blk_core` (all logic of `hbf_blk`)", "hbf_cmd": "`hbf_cmd`"}
srows = [f"{what[top]}: {r['area_um2']:,} um2, of it {r['flip_flop_area_um2']:,} flip-flops, shortest period **{r['min_period_ps']:.0f} ps** (aim: 870), slowest path `"
         + re.sub(r"[$]_\w+", "", r["worst_path"]) + "`." for top, r in synth.items()]
m = re.search(r"equal_to_rtl equal in (\d+) functions, (\d+) of (\d+)", check)
EQUAL = (f"proved for the finished layout ({int(m[1]):,} functions, {m[2]} of {m[3]} planted faults found)" if m else
         f"proved by the layout engineer for the synthesis of the third run ({proof['compared_functions']:,} functions, `lay/write/rtl_proof`)")
SYNTH = "`results/hbf_blk_synth.json`: PL_LG = 7, ASAP7 typical, clock 1,000 ps, 200 ps taken at each port (also for the memories, an assumption), no wires.\n" + " ".join(srows) + f"""
@CMD@Layout of `hbf_blk` with its memories (`lay/runs/{RUN}` and `.check`; the logic of today's files): {mhz('TT')} MHz at the typical corner with 200 ps taken at every pin, {mhz('SS')} slow, {mhz('FF')} fast; hold met (least {low('hold_wns_ps')} ps); {sg['TT']['power_busy_mw']} mW busy, {sg['TT']['power_idle_mw']} at rest, both with an access in every memory at every clock edge (that is how the model of the memories counts, at rest as well).
**It is not clean yet.** 1 GHz is met at the typical corner only. In the stricter set (assumed jitter, 5 % spread, load) {mhz('TT', 'strict_fmax_mhz')} MHz typical, {mhz('SS', 'strict_fmax_mhz')} slow, and hold is missed at every corner, by up to {-low('strict_hold_wns_ps')} ps. Signal edges that are too slow: {sg['TT']['slew_violations']} typical, {sg['SS']['slew_violations']} at the slow corner.
The router reports no errors, the rule check of the kit {drc['violations']:,} markers, {drc['wires']:,} of them on wires. Netlist = RTL: {EQUAL}."""

text = (W / "notes_second.md").read_text()
OPEN0 = (f"OPEN of a page 0 takes up to {t['answer_OPEN_page_0_cycles_when_busy']} cycles when everybody else asks without a pause (aim: 100), {t['answer_OPEN_page_0_cycles_at_rest']} otherwise. The erase that follows takes milliseconds.")
CMD = "" if "hbf_cmd" in synth else ("`hbf_cmd` waits in the queue of the layouts; the run of the layout engineer with the same file, but clock gates and a clock of 900 ps (`lay/runs/hbf_cmd_asap7_900_PL_LG7_cg`), gives 505 ps from or to pins and 344 ps inside.\n")
# the module that was repaired, before and after, at full size (same.py), and the logic as the synthesis reads it beside the RTL (read/go.py)
import subprocess
same = subprocess.run([sys.executable, W / "same.py", W / "read/full/before.v", W / "read/full/now.v"], capture_output=True, text=True).stdout
assert same.strip().endswith("same logic"), same
statements = int(re.search(r"hbf_blk_eng: (\d+) /", same)[1])
SAME = f"At full size it cannot happen (LB_W = 6: all 32 zones exist), and the logic is the same before and after the repair ({statements:,} statements of `hbf_blk_eng` as the synthesis reads it, compared one by one)."
def as_read(name, size):
    """One comparison of the design as the synthesis has read it with the RTL, in the same simulation."""
    f = W / "read" / name
    if not f.exists(): return ""
    r = json.loads(f.read_text())
    assert r["equal"] and r["passed"] and not r["failed"], r["differences"]
    more = f" and {r['random']['clocks']:,} with random inputs" if r["random"]["clocks"] else ""
    return f"{size}: {r['passed']} tests, {r['clocks']:,} clocks in the longest{more}, {r['registers']} registers, {r['bits_seen_at_0_and_1_with_random']:,} of {r['bits']:,} bits seen at 0 and at 1"
READ = "; ".join(x for x in (as_read("result.json", "small size (random mixes, jobs, a reset in every step)"), as_read("result_full.json", "full size, final RTL beside the design of layout v3 (kind `size`, the same times as below)")) if x)
READ = f"**Simulator and synthesis read the RTL alike:** the design as slang has read it for the synthesis stood beside the RTL, every register, array and output compared at every clock, no difference. {READ[0].upper()}{READ[1:]}.\n" if READ else ""
for k, v in dict(SAME=SAME, READ=READ, N_BLK=str(count("test_hbf_blk.py")), N_CMD=str(count("test_hbf_cmd.py")), TESTS=TESTS, TIMES=TIMES, WEAR=WEAR, SYNTH=SYNTH, OPEN0=OPEN0, CMD=CMD).items():
    assert text.count(f"@{k}@") == 1 or k in ("CMD", "READ"), k
    text = text.replace(f"@{k}@", v)
first = NOTES.read_text().split("\n## How to run")[0].rstrip("\n")
whole = first + "\n" + text
print(whole[len(first):] if "write" not in sys.argv else "", len(whole.splitlines()), "lines")
if "write" in sys.argv:
    NOTES.write_text(whole)
