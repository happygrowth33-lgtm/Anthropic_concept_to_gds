"""Faults in step tables. Every function changes a copy of a table in one place and says what it has done, or gives None if the table has nothing of that kind. Which record is hit is up to the generator r.

  hit(t, r, name) -> (changed copy, text)        FAULTS: all names in their order;  VALUES: wrong numbers that no rule of section 14 forbids, only the results tell them
A fault is named after what the checker of the tables has to notice (soc.md section 14)."""
import copy

FAULTS = {}
VALUES = {}


def fault(f):
    FAULTS[f.__name__] = f
    return f


def hit(t, r, name):
    u = copy.deepcopy(t)
    text = {**FAULTS, **VALUES}[name](u, r)
    return (u, text) if text else (None, None)


def some(t, r, kind=None, ok=lambda e: True):
    """number of a record of this kind that fits"""
    k = [i for i, e in enumerate(t.entries) if (kind is None or e["kind"] == kind or e["kind"].startswith(kind + "_")) and ok(e)]
    return int(r.choice(k)) if k else None


def say(t, i, what):
    e = t.entries[i]
    return f"record {i} ({e['kind']}, layer {e.get('layer')}, wave {e.get('wave')}): {what}"


def waits(e): return e["f"].get("wait_cnt", 0) != 0


def words(e): return [e["f"]["args"] >> 32 * j & 0xFFFFFFFF for j in range(8)]


def pack(w): return sum((x & 0xFFFFFFFF) << 32 * j for j, x in enumerate(w))


def nodes(e): return bin(e["xm"]).count("1") * bin(e["ym"]).count("1")


def life(t, p):
    """numbers of the records of a region without those of the engine, which are sent long before their work begins"""
    by = [i for i in (p.get("by") or range(p["first"], p["last"] + 1)) if not t.entries[i]["kind"].startswith("eng")]
    return (min(by), max(by)) if by else (0, -1)


def retag(t):
    """tags count up by one per kind of node; after a record more or less they do so again, so that the checker has to find the fault itself"""
    n = {}
    for e in t.entries:
        k = e["kind"].split("_")[0]
        e["f"]["tag"] = n.get(k, 0) & 255
        n[k] = n.get(k, 0) + 1


def field(kind, name, change, ok=lambda e: True, text=None):
    """fault that changes one field of one record"""
    def f(t, r):
        import rules
        i = some(t, r, kind, lambda e: (name in e["f"] or name in rules.REC[e["kind"]]) and ok(e))
        if i is None: return None
        a = t.entries[i]["f"].get(name, 0)
        b = change(a, t.entries[i])
        if a == b: return None
        t.entries[i]["f"][name] = b
        return say(t, i, f"{name} {a} -> {b}")
    f.__name__ = text
    FAULTS[text] = f


# ------------------------------------------------------------------------------------------------------------ counters
@fault
def no_wait(t, r):
    """a wait is missing"""
    i = some(t, r, None, waits)
    e = t.entries[i]
    c = e["f"]["wait_cnt"]
    e["f"].update(wait_cnt=0, wait_val=0)
    e["patches"] = [p for p in e["patches"] if p[0] != "wait_val"]
    return say(t, i, f"does not wait for counter {c} any more")


@fault
def no_wait2(t, r):
    """the second wait of a vector record is missing"""
    i = some(t, r, "vec", lambda e: e["f"].get("wait2_cnt", 0))
    if i is None: return None
    e = t.entries[i]
    e["f"].update(wait2_cnt=0, wait2_val=0)
    e["patches"] = [p for p in e["patches"] if p[0] != "wait2_val"]
    return say(t, i, "does not wait for its second counter any more")


field(None, "wait_val", lambda a, e: a - 1 & 0xFFFF, waits, "wait_one_less")
field(None, "wait_val", lambda a, e: a + 1 & 0xFFFF, waits, "wait_one_more")
field(None, "add_val", lambda a, e: 2, lambda e: e["f"].get("add_val") == 1, "add_twice")
field(None, "add_val", lambda a, e: 0, lambda e: e["f"].get("add_val"), "add_never")


@fault
def patch_wrong(t, r):
    """a patch with the wrong factor: right in step 0, wrong from step 1 on"""
    i = some(t, r, None, lambda e: any(p[0] == "wait_val" for p in e["patches"]))
    e, d = t.entries[i], int(r.choice([-1, 1]))
    e["patches"] = [(p[0], p[1] + d & 0xFFFF) if p[0] == "wait_val" else p for p in e["patches"]]
    return say(t, i, f"factor of the patch of wait_val {d:+d}")


@fault
def patch_gone(t, r):
    i = some(t, r, None, lambda e: e["patches"])
    e = t.entries[i]
    p = e["patches"].pop(int(r.integers(len(e["patches"]))))
    return say(t, i, f"without the patch of {p[0]}")


@fault
def counter_shared(t, r):
    """a counter used twice: a record and all that wait for its counter move to a counter that others use at the same time"""
    i = some(t, r, None, lambda e: e["f"].get("add_val") and e["f"]["add_cnt"] < 60)
    e = t.entries[i]
    near = sorted({x["f"]["add_cnt"] for x in t.entries[max(0, i - 6):i + 7] if x["f"]["add_cnt"] < 60} - {e["f"]["add_cnt"]})
    if not near: return None
    a, b = e["f"]["add_cnt"], int(r.choice(near))
    e["f"]["add_cnt"] = b
    return say(t, i, f"adds to counter {b} instead of {a}")


@fault
def add_mask_short(t, r):
    """one column of the nodes that wait does not get the ADD"""
    i = some(t, r, None, lambda e: bin(e["f"].get("add_xm", 0)).count("1") > 1)
    e = t.entries[i]
    x = int(r.choice([x for x in range(10) if e["f"]["add_xm"] >> x & 1]))
    e["f"]["add_xm"] ^= 1 << x
    return say(t, i, f"its ADD does not go to column {x}")


@fault
def mask_short(t, r):
    """one column of the tiles does not get the record"""
    i = some(t, r, None, lambda e: bin(e["xm"]).count("1") > 1)
    e = t.entries[i]
    x = int(r.choice([x for x in range(10) if e["xm"] >> x & 1]))
    e["xm"] ^= 1 << x
    return say(t, i, f"does not go to column {x}")


@fault
def mask_wrong(t, r):
    """the record goes to a row of other nodes"""
    i = some(t, r, "tile", lambda e: bin(e["ym"]).count("1") > 1)
    e = t.entries[i]
    a = e["ym"]
    e["ym"] = (a << 1) & 0x1FFFF
    return say(t, i, f"rows {a:x} -> {e['ym']:x}")


@fault
def last_early(t, r):
    """the step ends with another record than the last one"""
    i = int(r.integers(len(t.entries) - 1))
    t.entries[i]["last"] = 1
    return say(t, i, "says that it is the last one of the step")


@fault
def end_wrong(t, r):
    """the head names another sum for the end of the step"""
    if not hasattr(t, "end_adds"): return None
    t.end_adds -= 1
    return f"the head waits for {t.end_adds} ADDs, one too few"


@fault
def queue_wrong(t, r):
    i = some(t, r, "tile")
    t.entries[i]["queue"] = 1
    return say(t, i, "for queue 1 of a tile")


# ------------------------------------------------------------------------------------------------------------ places
def live_with(t, i):
    """regions that somebody uses while record i is under way"""
    return [p for p in t.plan if p["wave"] is not None and p["first"] <= i <= p["last"]]


@fault
def two_regions(t, r):
    """two regions on one place: a record and everybody who reads its result move onto a region that lives at the same time"""
    ps = [(p, *life(t, p)) for p in t.plan if p["wave"] is not None and p["last"] > p["first"] >= 0]
    pairs = [(a, b) for a, a0, a1 in ps for b, b0, b1 in ps if a is not b and a0 < b1 and b0 < a1 and a["base"] != b["base"]]
    if not pairs: return None
    a, b = pairs[int(r.integers(len(pairs)))]
    d = b["base"] - a["base"]
    lo, hi = a["base"] + a.get("v0", 0) * a["step"], a["base"] + a.get("v0", 0) * a["step"] + max(a["lines"] * a["step"], a.get("units", 0))
    moved = []
    for i in a.get("by") or range(a["first"], a["last"] + 1):
        e = t.entries[i]
        for k in ("xbase", "qbase", "dest", "sbase"):
            if k in e["f"] and lo <= e["f"][k] + a.get("v0", 0) * e["f"].get(dict(xbase="xstep", qbase="qstep", dest="tstep", sbase="sstep")[k], 0) < hi:
                e["f"][k] += d
                moved.append(i)
        if e["kind"] == "vec_run":
            w = [e["f"]["args"] >> 32 * j & 0xFFFFFFFF for j in range(8)]
            for j in range(2, 8):
                if a["base"] <= w[j] < hi: w[j] += d; moved.append(i)
            e["f"]["args"] = sum(x << 32 * j for j, x in enumerate(w))
    a["base"] = b["base"]
    return f"region {a['name']} of layer {a['layer']}, wave {a['wave']} lies on {b['name']} of layer {b['layer']}, wave {b['wave']} (records {sorted(set(moved))})" if moved else None


field("tile_mat", "dest", lambda a, e: a + 1, text="dest_64_bytes_on")
field("tile_mat", "tstep", lambda a, e: a - 1, text="line_step_64_bytes_short")
field("tile_mat", "lstep", lambda a, e: a - 1, text="share_step_64_bytes_short")
field("tile_att", "tstep", lambda a, e: a - 1, text="att_line_step_64_bytes_short")
field("tile_mat", "xbase", lambda a, e: a + 4, text="operands_256_bytes_on")
field("tile_mat", "xstep", lambda a, e: a - 1, text="operand_step_64_bytes_short")
field("tile_mat", "base", lambda a, e: a + 64, text="weights_one_block_on")
field("tile_mat", "base", lambda a, e: a + 1, text="weights_in_the_middle_of_a_block")
field("tile_mat", "bstep", lambda a, e: a - 1, lambda e: e["f"]["gx"] + e["f"]["gy"] > 0, "weight_shares_overlap")
field("tile_att", "qbase", lambda a, e: a + 4, text="queries_256_bytes_on")
field("tile_att", "list", lambda a, e: a + 1, text="list_64_bytes_on")
field("eng_layer", "sbase", lambda a, e: a + 1, text="sums_64_bytes_on")
field("eng_layer", "sstep", lambda a, e: a - 1, text="sum_step_64_bytes_short")


@fault
def reads_too_early(t, r):
    """a product takes its operands from a region that is written later in the step"""
    late = lambda i: [p for p in t.plan if p["wave"] is not None and p["wave"] == t.entries[i].get("wave") and p["first"] > i and "xbase" in t.entries[i]["f"]]
    i = some(t, r, "tile_mat", lambda e: True)
    ps = late(i)
    if not ps: return None
    p = ps[int(r.integers(len(ps)))]
    t.entries[i]["f"]["xbase"] = p["base"]
    return say(t, i, f"reads {p['name']} of layer {p['layer']}, which record {p['first']} writes")


@fault
def vector_place(t, r):
    """an address among the arguments of a vector program points one line on"""
    i = some(t, r, "vec", lambda e: "args" in e["f"])
    if i is None: return None
    e = t.entries[i]
    w = [e["f"]["args"] >> 32 * j & 0xFFFFFFFF for j in range(8)]
    at = [j for j in range(2, 8) if w[j] > 4096]
    if not at: return None
    j = int(r.choice(at))
    w[j] += 64
    e["f"]["args"] = sum(x << 32 * k for k, x in enumerate(w))
    return say(t, i, f"argument {j} points 4 KiB on")


# ------------------------------------------------------------------------------------------------------------ shares
field("tile_mat", "slast", lambda a, e: a - 1, lambda e: e["f"]["slast"] > 0, "a_set_missing")
field("tile_mat", "sfirst", lambda a, e: a + 1, text="first_set_missing")
field("tile_mat", "outs", lambda a, e: a // 2, text="half_of_the_outputs")
field("tile_mat", "gx", lambda a, e: a ^ 1, text="other_rectangles")
field("tile_mat", "beats1", lambda a, e: a - 1, lambda e: e["f"]["beats1"] > 0, "64_inputs_less")
field("tile_mat", "e4", lambda a, e: 1 - a, text="other_format_of_the_results")
field("tile_mat", "xshare", lambda a, e: a + 1, text="shares_with_other_inputs")
field("tile_att", "nfirst", lambda a, e: a + 1, text="first_request_missing")
field("tile_att", "tg1", lambda a, e: a + 1, text="one_chain_per_list_too_many")
field("tile_att", "hg1", lambda a, e: a - 1, lambda e: e["f"]["hg1"] > 0, "a_head_missing")
field("tile_att", "q1", lambda a, e: a - 1, lambda e: e["f"]["q1"] > 0, "a_token_missing")
field("tile_att", "top", lambda a, e: a + 8, text="list_longer_than_its_place")
field("tile_att", "chosen", lambda a, e: 1 - a, text="chain_for_two_tokens")
field("eng_layer", "lasts", lambda a, e: a - 1, text="choices_one_sender_less")
field("eng_layer", "lasts", lambda a, e: a + 1, text="choices_one_sender_more")
field("eng_layer", "abase", lambda a, e: a + (1 << 16), text="activations_outside_the_store")
field("vec_run", "unit", lambda a, e: 3, text="cluster_that_is_not_there")


@fault
def order_turned(t, r):
    """a record that others wait for is sent behind them, so late that it has no place any more"""
    i = some(t, r, "vec", lambda e: waits(e))
    e = t.entries[i]
    t.entries.remove(e)
    t.entries.append(e)
    e["last"], t.entries[-2]["last"] = 1, 0
    retag(t)
    return f"record {i} ({e['kind']}, layer {e.get('layer')}) is sent as the last one of the step"


# ------------------------------------------------------------------------------------------------------------ found by reading check_table.py: what could it overlook?
@fault
def half_of_the_ring(t, r):
    """Counters have 16 bits, a record starts when signed16(counter - value) >= 0. If one step adds 2^15 or more to a counter, a wait for a value above that starts at once: 0 - 33,000 looks like + 32,536.
    Everything is multiplied by the same factor, so every sum fits its record; only the ring of 16 bits is too small for it."""
    c = sorted({e["f"]["wait_cnt"] for e in t.entries if waits(e) and e["f"]["wait_val"] > 1})
    c = [c for c in c if c < 60]
    if not c: return None
    c = int(r.choice(c))
    top = max(e["f"]["wait_val"] for e in t.entries if e["f"].get("wait_cnt") == c)
    k = 33000 // top + 1
    if k * top > 65535: return None
    for e in t.entries:
        f = e["f"]
        if f.get("add_cnt") == c: f["add_val"] *= k
        for a, b in (("wait_cnt", "wait_val"), ("wait2_cnt", "wait2_val")):
            if f.get(a) != c: continue
            f[b] *= k
            e["patches"] = [(p[0], p[1] * k & 0xFFFF) if p[0] == b else p for p in e["patches"]]
    return f"counter {c} counts in steps of {k}: a wait for {k * top} looks as if it were over at the start of the step"


@fault
def record_twice(t, r):
    i = some(t, r, None, lambda e: not e.get("last"))
    t.entries.insert(i, copy.deepcopy(t.entries[i]))
    retag(t)
    return say(t, i, "is sent twice")


@fault
def record_gone(t, r):
    """a record is missing, and all that wait for its counter wait for so much less: nobody stands still, but its results are not there"""
    i = some(t, r, None, lambda e: not e.get("last") and e["f"].get("add_val") and e["f"]["add_cnt"] < 60)
    e = t.entries[i]
    c, n = e["f"]["add_cnt"], e["f"]["add_val"] * nodes(e)
    before = sum(x["f"]["add_val"] * nodes(x) for x in t.entries[:i] if x["f"].get("add_cnt") == c)
    for x in t.entries:
        for a, b in (("wait_cnt", "wait_val"), ("wait2_cnt", "wait2_val")):
            if x["f"].get(a) != c: continue
            if x["f"][b] > before: x["f"][b] -= n
            if x["f"][b] <= 0: x["f"].update({a: 0, b: 0})
            x["patches"] = [(p[0], p[1] - n & 0xFFFF) if p[0] == b and x["f"][a] else p for p in x["patches"] if p[0] != b or x["f"][a]]
    text = say(t, i, f"is missing, waits for counter {c} are {n} less")
    del t.entries[i]
    retag(t)
    return text


def matrices(t): return [p for p in t.plan if p["name"].startswith("w_")]


def matrix(t, e): return next((p for p in matrices(t) if p["base"] <= e["f"]["base"] < p["base"] + p["units"]), None)


@fault
def weights_of_another_layer(t, r):
    i = some(t, r, "tile_mat")
    e = t.entries[i]
    a = matrix(t, e)
    b = [p for p in matrices(t) if p["name"] == a["name"] and p["layer"] != a["layer"]]
    if not b: return None
    b = b[int(r.integers(len(b)))]
    e["f"]["base"] += b["base"] - a["base"]
    return say(t, i, f"takes {b['name']} of layer {b['layer']}")


@fault
def weights_of_another_matrix(t, r):
    """another matrix of the same layer that lies in the same way"""
    like = lambda p: (p["layer"], p["N"], p["outs"], p["beats"], p["bstep"], p["groups"], p["slices"])
    fits = lambda e: any(p["name"] != matrix(t, e)["name"] and like(p) == like(matrix(t, e)) for p in matrices(t))
    i = some(t, r, "tile_mat", fits)
    if i is None: return None
    e = t.entries[i]
    a = matrix(t, e)
    b = next(p for p in matrices(t) if p["name"] != a["name"] and like(p) == like(a))
    e["f"]["base"] += b["base"] - a["base"]
    return say(t, i, f"takes {b['name']} instead of {a['name']}")


@fault
def flag_gone(t, r):
    """`forward` does not write the residual, or does not send the activations"""
    i = some(t, r, "vec_run", lambda e: words(e)[0] >> 24)
    if i is None: return None
    e = t.entries[i]
    w = words(e)
    b = int(r.choice([b for b in (24, 25) if w[0] >> b & 1]))
    w[0] ^= 1 << b
    e["f"]["args"] = pack(w)
    return say(t, i, f"without flag {b - 24} ({'store' if b == 24 else 'act'})")


@fault
def tokens_of_another_part(t, r):
    """a vector record works on the groups of its neighbour"""
    i = some(t, r, "vec_run", lambda e: words(e)[0] >> 20 & 15 > 1)
    if i is None: return None
    e = t.entries[i]
    w = words(e)
    p, n = w[0] >> 16 & 15, w[0] >> 20 & 15
    w[0] = w[0] & ~(15 << 16) | (p + 1) % n << 16
    e["f"]["args"] = pack(w)
    return say(t, i, f"part {(p + 1) % n} of {n} instead of {p}")


@fault
def tokens_of_another_set(t, r):
    i = some(t, r, "vec_run")
    if i is None: return None
    e = t.entries[i]
    w = words(e)
    w[0] = w[0] & ~255 | (w[0] & 255) + 1
    e["f"]["args"] = pack(w)
    return say(t, i, f"begins at set {w[0] & 255} instead of {(w[0] & 255) - 1}")


def block(name, change, text, progs=None, ok=lambda c, flags: True):
    """fault in a word of a parameter block; ok: the program uses this word"""
    def f(t, r):
        import rules
        fits = lambda prog, tok, flags, at, _: prog in progs and ok(rules.unpack_par(prog, t.par[at]), flags)
        i = some(t, r, "vec_run", lambda e: fits(*rules.unpack_args(e["f"])))
        if i is None: return None
        prog, _, _, at, _ = rules.unpack_args(t.entries[i]["f"])
        c = rules.unpack_par(prog, t.par[at])
        a = c[name]
        c[name] = change(a)
        if c[name] == a: return None
        t.par[at] = rules.pack_par(prog, **c)
        return say(t, i, f"its parameter block says {name} {c[name]} instead of {a}")
    f.__name__ = text
    FAULTS[text] = f


block("lstep", lambda a: a + 4, "block_pieces_256_bytes_apart", ("relay", "choose", "sample"))
block("tstep", lambda a: a + 4, "block_lines_too_far_apart", ("relay", "choose", "sample"))
block("outs", lambda a: a // 2, "block_half_of_the_numbers", ("relay", "choose", "sample"))
block("pieces", lambda a: a - 1, "block_one_piece_less", ("relay", "choose", "sample"))
block("astride", lambda a: a + 4, "block_addends_256_bytes_apart", ("forward",), lambda c, flags: c["nadd"] > 1)
block("nadd", lambda a: max(0, a - 1), "block_one_addend_less", ("forward",), lambda c, flags: c["nadd"] > 0)
block("alen", lambda a: a - 1, "block_activations_overlap", ("forward",), lambda c, flags: flags & 2)
block("qstep", lambda a: a - 4, "block_queries_overlap", ("rope",))


def argument(prog, name, change, text):
    """fault in an address among the arguments of a vector program"""
    def f(t, r):
        import rules
        i = some(t, r, "vec_run", lambda e: rules.unpack_args(e["f"])[0] == prog and name in rules.unpack_args(e["f"])[4])
        if i is None: return None
        e = t.entries[i]
        w, j = words(e), 2 + rules.PROG[prog].index(name)
        a = w[j]
        w[j] = change(t, a, e)
        if w[j] in (a, None): return None
        e["f"]["args"] = pack(w)
        return say(t, i, f"{name} of `{prog}` {a} -> {w[j]}")
    f.__name__ = text
    FAULTS[text] = f


def like_layer(t, a, e):
    """the same place in the region of another layer"""
    p = next((p for p in t.plan if p["base"] <= a < p["base"] + p["units"] and p["layer"] is not None), None)
    q = [q for q in t.plan if p and q["name"] == p["name"] and q["wave"] == p["wave"] and q["layer"] != p["layer"]]
    return a + q[0]["base"] - p["base"] if q else a


argument("forward", "gain", like_layer, "gain_of_another_layer")
argument("forward", "r", like_layer, "residual_of_another_layer")
argument("forward", "add", lambda t, a, e: a + 4, "addends_256_bytes_on")
argument("choose", "bias", like_layer, "bias_of_another_layer")
argument("rope", "gain_k", lambda t, a, e: words(e)[2 + 3], "gain_of_the_queries_for_the_keys")
argument("rope", "koff", lambda t, a, e: a - 4 if a >= 4 else a + 4, "entries_into_the_list_of_another_layer")
argument("sample", "step", lambda t, a, e: a + 1, "event_with_another_step")

field("tile_att", "koff", lambda a, e: a - 4 if a >= 4 else a + 4, text="lists_of_another_layer")
field("tile", "keep", lambda a, e: 1 - a, text="keeps_operands_that_are_not_there")
field("tile", "bank", lambda a, e: 1 - a, text="both_banks_not_in_turn")
field(None, "tag", lambda a, e: a + 1 & 255, text="tag_out_of_step")
field(None, "add_cnt", lambda a, e: 0, text="adds_to_counter_0")
field("eng_layer", "page", lambda a, e: a + 4, text="pages_of_the_next_expert")
field("eng_layer", "res", lambda a, e: a + 1, text="residents_one_word_on")


@fault
def engine_late(t, r):
    """the record of the engine stands behind those that need its sums or its place for choices"""
    i = some(t, r, "eng_layer")
    e = t.entries.pop(i)
    t.entries.insert(len(t.entries) - 1, e)
    return f"record {i} ({e['kind']}, layer {e.get('layer')}) is sent as the last but one"


@fault
def marks_of_two_layers(t, r):
    """the engine waits for one mark too many in one layer and one too few in the next one: the sum is right"""
    k = [i for i, e in enumerate(t.entries) if e["kind"] == "eng_layer"]
    if len(k) < 2: return None
    a, b = k[:2]
    t.entries[a]["f"]["lasts"] += 1
    t.entries[b]["f"]["lasts"] -= 1
    return f"records {a} and {b} (eng_layer): lasts {t.entries[a]['f']['lasts']} and {t.entries[b]['f']['lasts']}"


@fault
def counter_not_cleared(t, r):
    """a counter that nobody sets to 0 before the first step"""
    used = {e["f"].get(a) for e in t.entries for a in ("wait_cnt", "wait2_cnt")}
    k = [i for i, p in enumerate(t.setup) if getattr(p, "kind", "") == "REG" and p.data == 0 and 0 < (p.addr & 0x3FFFF) < 64 and p.addr & 0x3FFFF in used and p.ym & sum(1 << y for y in (1, 2, 3))]
    if not k: return None
    i = int(r.choice(k))
    a = t.setup.pop(i).addr
    return f"packet {i} of the setup (register {a & 0x3FFFF}) is missing"


# values that only the model file knows; section 14 does not ask for them, the comparison with plain products has to find them
def value(kind, name, change, text, ok=lambda e: True):
    field(kind, name, change, ok, text)
    VALUES[text] = FAULTS.pop(text)


value("tile_mat", "rexp", lambda a, e: a + 1, "exponent_of_a_product")
value("tile_att", "rexp", lambda a, e: a - 1, "exponent_of_the_attention")
value("tile_att", "c", lambda a, e: a + 8, "scale_of_the_scores")
value("tile_att", "k", lambda a, e: a - 1, "shift_of_the_scores")
for name, d, text, progs in (("deps_e", 1, "epsilon_of_a_norm", ("forward", "rope")), ("exp", 1, "exponent_of_a_relay", ("relay",))):
    block(name, lambda a, d=d: a + d, text, progs)
    VALUES[text] = FAULTS.pop(text)
