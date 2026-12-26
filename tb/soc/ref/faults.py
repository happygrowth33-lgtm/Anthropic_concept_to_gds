"""Faults in step tables. Every function changes a copy of a table in one place and says what it has done, or gives None if the table has nothing of that kind. Which record is hit is up to the generator r.

  hit(t, r, name) -> (changed copy, text)        FAULTS: all names in their order
A fault is named after what the checker of the tables has to notice (soc.md section 14)."""
import copy

FAULTS = {}


def fault(f):
    FAULTS[f.__name__] = f
    return f


def hit(t, r, name):
    u = copy.deepcopy(t)
    text = FAULTS[name](u, r)
    return (u, text) if text else (None, None)


def some(t, r, kind=None, ok=lambda e: True):
    """number of a record of this kind that fits"""
    k = [i for i, e in enumerate(t.entries) if (kind is None or e["kind"] == kind or e["kind"].startswith(kind + "_")) and ok(e)]
    return int(r.choice(k)) if k else None


def say(t, i, what):
    e = t.entries[i]
    return f"record {i} ({e['kind']}, layer {e.get('layer')}, wave {e.get('wave')}): {what}"


def waits(e): return e["f"].get("wait_cnt", 0) != 0


def field(kind, name, change, ok=lambda e: True, text=None):
    """fault that changes one field of one record"""
    def f(t, r):
        i = some(t, r, kind, lambda e: name in e["f"] and ok(e))
        if i is None: return None
        a = t.entries[i]["f"][name]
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
    ps = [p for p in t.plan if p["wave"] is not None and p["last"] > p["first"] >= 0]
    pairs = [(a, b) for a in ps for b in ps if a is not b and a["first"] <= b["last"] and b["first"] <= a["last"] and a["base"] != b["base"]]
    if not pairs: return None
    a, b = pairs[int(r.integers(len(pairs)))]
    d = b["base"] - a["base"]
    lo, hi = a["base"] + a.get("v0", 0) * a["step"], a["base"] + a.get("v0", 0) * a["step"] + max(a["lines"] * a["step"], a.get("units", 0))
    moved = []
    for i in range(a["first"], a["last"] + 1):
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
    return f"record {i} ({e['kind']}, layer {e.get('layer')}) is sent as the last one of the step"
