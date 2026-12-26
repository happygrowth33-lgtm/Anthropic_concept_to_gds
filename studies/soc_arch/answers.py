"""Answers to the review of the model: numbers from effects.json (one correction taken back at a time) and from results/whole_step.json."""
import json
from pathlib import Path
N = Path("$S/push_new")
E, R = json.load(open("effects.json")), json.loads((N / "results/whole_step.json").read_text())
S = json.load(open("search_effect.json"))
at = {(r["model"], r["ctx"], r["case"]): r for r in R}
M4, V = "minimax-m4", "deepseek-v4.1-flash"
SHORT = {M4: "M4", V: "V4.1-Flash"}
AS_BUILT = "85 C and 5 years, set by wear: 1,024 pages per block, 0.5 million reads"


def eff(key, pick=lambda x: x):
    """Effect on tok/s in %, for 114K and 294K tokens."""
    return {SHORT[m]: {f"{c // 1000}K": pick(E[f"{m}@{c}"][key]) for c in (114400, 294000)} for m in (M4, V)}


def rel(case, of="base", ctx=294):
    return {SHORT[m]: round(100 * (at[m, ctx, case]["tok_s"] / at[m, ctx, of]["tok_s"] - 1), 1) for m in (M4, V)}


def val(case, *keys, ctx=294):
    return {SHORT[m]: {k: at[m, ctx, case].get(k) for k in keys} for m in (M4, V) if (m, ctx, case) in at}


out = []
def add(id, state, where, test, effect, note=""):
    out.append(dict(id=id, state=state, where=where, test=test, effect_pct=effect) | (dict(note=note) if note else {}))


CHECK = "python model/whole_step.py --check"
add("3a: model F12, numbers F10", "right, repaired", "model/step/step.py end(); model/package_model.py end_macs, end_req", f"{CHECK}, overlap: both models of a step agree",
    eff("a output matrix for drafted tokens"), "End of a step of M4: output matrix for 8 + 7 = 15 tokens, 4 dense layers with 8 tokens, 5 draft layers with 7. The reads of the index and of the keys and values in these nine layers (12.5 GB) are counted now")
add("3b: numbers F11, index search of M4", "right, counted", "model/step/chain.py search(); model/step/models/minimax-m4.toml", f"{CHECK}, bytes and overlap", {"M4": S},
    "Not free at 294K tokens, as the review expected, but small")
add("3b: key and value writes of M4 into flash", "right, counted", "model/step/step.py flash_work(); model/step/flash.py", f"{CHECK}, writes", eff("b key and value writes"))
add("3c: model F2, F5, F7, outside 5.2: rewrites after read disturb, in the pauses", "right, counted", "model/step/flash.py; model/step/step.py pauses()", f"{CHECK}, writes, with 128, 64 and 16 pages at a time",
    {"as built, 1,024 pages, 500,000 reads": eff("c rewrites as built (64 at a time, 1,024 pages, 500k)"), "256 pages, 1 million reads": eff("c published 256 pages, 1M reads"), "1,024 pages, 1 million reads": eff("c 1,024 pages, 1M"),
     "as built with 128 pages at a time (UN_LG = 7)": eff("c 128 at a time")},
    "Life in years with the writes in turn through the whole flash: " + json.dumps({"as built": val("base", "years", "years_turns"), "published values": val("base", "years_published", "years_published_turns")}))
add("3c: spread over the planes", "right, counted", "model/step/step.py spread()", f"{CHECK}, writes", eff("c spread, planes aside", lambda x: x[0]), "Planes per channel that every layer leaves out: " + json.dumps(eff("c spread, planes aside", lambda x: x[1])))
add("3c: nobody plans them", "right, counted as a case of its own", "model/step/flash.py unplanned()", "closed form; the review found -38 to -48 % with the published values by hand and by simulation",
    {"one channel, as built": eff("c nobody plans, one channel"), "one channel, published values": eff("c nobody plans, one channel, published"), "all channels wait for each other, as built": eff("c nobody plans, all channels")})
add("3d: model F4, part slots", "right, parameter", "model/step/package.py slots; model/channel.c slots", f"{CHECK}, channel: both programs agree with 64 and with 128 slots", {"64 instead of 128": eff("d 64 slots against 128")})
add("3e: numbers F4, fixed weights", "right as a condition, wrong as a loss", "model/step/chain.py in_both(); model/step/package.py own", f"{CHECK}, roofline and order",
    {"all of them in both dies instead of one place": eff("e all fixed weights in both dies"), "no traffic between the dies": eff("e no traffic between the dies")},
    "The model keeps every large matrix once per package: each half die makes a quarter of its outputs for all tokens, so operands and results cross to the other die. Small matrices (at most 512 inputs, or less than 12 million products per token in one step) stand in both dies. The other way, every matrix in both dies, costs no speed but room in HBM: M4 92.8 instead of 60.8 GB, V4.1-Flash 27.7 instead of 23.0 GB")
add("3f: model F8, more FP8 makes a step longer", "right, repaired", "model/package_model.py ways(), room; model/step/chain.c", f"{CHECK}, more: over 1,000 pairs; model/explore.py falls() stops the search if a neighbour with more of a part is slower by 0.5 %",
    "none any more", "Attention reads HBM while the layer streams as well, and the choice of pinned experts and ring is made over all of them, not step by step")
add("3g: outside 5.4, HBM shared by ring and attention", "right, counted", "model/step/hbm_share.py, hbm_share.json (runs of the controller circuit); model/step/chain.c", f"{CHECK}, channel",
    {"measured shares instead of free ones": eff("g measured shares against 0, 0.5, 1"), "waiting between two parts twice as long": eff("g waiting twice as long")},
    "Attention gets 0.24 to 0.74 of a port while the ring takes 192 GB/s; the best of six settings is taken for every step. The runs show a wait of 0.3 to 0.9 us per read under load; the chain counts 0.8 us between two parts, and twice as much costs next to nothing")
add("3h: physical P3, slow parts", "right, repaired", "model/whole_step.py SLOW_DIE, SLOW_STACK", CHECK, {"slow compute die (739 MHz) and slow stack (16 GT/s)": rel("slow parts"), "slow compute die": rel("slow compute die"), "slow stack": rel("slow flash stack")},
    "Two separate cases and both together, as the correction asked")
add("model N2 / F12 of the second message: HBM port at a slow clock", "right, repaired", "model/step/step.py: min(rate, 256 bytes x clock)", CHECK, {"slow compute die": rel("slow compute die")})
add("model F1, F2, N1; physical P2: base values", "right, new values", "results/whole_step.json", CHECK, val("base", "tok_s", "tok_s_user", "tbs_used", "gap_us", "of_read"), "The gap of every layer is in the field gaps; speed over the gap with 64 and 128 part slots: results/gap_curve.json")
add("model F13: experts in HBM lift the speed above the limit of HBF", "right: not met for a whole step", "results/whole_step.json, case pinned experts", "tok/s per user against total read rate / bytes read per step without pinned experts",
    val("pinned experts", "tok_s_user", "pins"), "Limit of HBF alone: 33.5 tok/s per user for M4 and 148.8 for V4.1-Flash. Requirement 'beyond' holds in runs of one channel only")
add("S1: a package that lasts", "right, cases added", "results/whole_step.json; results/lasting.json", f"{CHECK}, packages",
    {c: val(c, "tok_s", "tok_s_user", "heat_tbs", "pins", "years_turns", "years_published_turns") for c in ("heat limit", "heat limit, pinned experts", "105 C", "eight stacks of 8 dies, 4 HBM4, heat limit", AS_BUILT, AS_BUILT + ", pinned experts")},
    "Heat limits: calculated with model/heat.py, nothing measured (results/heat.json); a separate program agrees with the same inputs and gives less with its own (docs/heat.md). Life is the harder limit as built: five years allow 0.17 TB/s per stack of 16 dies; with 256 pages and 1 million reads they allow "
    "1.36, more than heat does. A stack of 8 dies holds half as much and lives half as long at the same rate: 0.09 and 0.68 TB/s, both below its heat limit of 1.20")
add("S2: crowded experts", "right, counted", "model/step/step.py crowd()", "binomial counts per expert, the busiest of the stacks ends the layer; an own model of the review with drawn numbers gives -0.1 to -9 % (M4) and -5 to -20 % (V4.1-Flash) for Zipf 0.5 to 1.0",
    {"busiest stack, even choice (in the base)": eff("S2 busiest stack, even choice"), "Zipf 0.5": eff("S2 Zipf 0.5"), "Zipf 0.8": eff("S2 Zipf 0.8"), "Zipf 1.0": eff("S2 Zipf 1.0")})
add("S4, model F10: accepted tokens of M4", "right, cases added", "results/whole_step.json, cases 4.23 and 4.6 accepted tokens", "speed is proportional to the number", {"4.23": rel("4.23 accepted tokens")["M4"] if (M4, 294, "4.23 accepted tokens") in at and (V, 294, "4.23 accepted tokens") in at else round(100 * (4.23 / 4.16 - 1), 1), "4.6": round(100 * (4.6 / 4.16 - 1), 1)},
    "4.16 stays the base, the safe side: published, but simulated (2612.09588). Measured: 4.23 with a frozen draft model, 4.4 to 4.6 after joint training (2612.11484, Fig. 27)")
add("new requests", "missing, case added", "results/whole_step.json, case with new requests", "650 new input tokens per 770 tokens of an answer (2612.09588, section 8.1), taken as further requests in every step", {"with new requests": rel("with new requests")})
add("physical P8: area of the compute dies", "right, repaired", "model/step/package.py areas(), die_use; model/explore.py place(), fails 'compute die area'", "flow/plan/npu_die.json: the drawn die with 64 tiles gives 1.00", "a filter, no speed")
add("physical P20: capacity follows from the planes", "right, repaired", "model/step/package.py flash_gb; model/explore.py HBF_GB", f"{CHECK}, bytes: 114 planes hold 85 requests of M4, 94 hold 17, 72 none, as the review calculated",
    {"3 us, 114 planes against 3 us, 128 planes": rel("3 us, 114 planes", "3 us, 128 planes")}, "planes, stack_gib, planes_fit and requests stand in every row. 128 planes of the published size do not fit on a flash die")
(Path("../roofreview") / "answers_model.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
print(len(out), "answers")
