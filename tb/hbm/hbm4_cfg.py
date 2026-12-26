#!/usr/bin/env python3
"""HBM4 parameters: hbm4_params.json -> device clocks -> controller cycles -> hbm4_cfg_pkg.sv

  python tb/hbm/hbm4_cfg.py            writes tb/hbm/hbm4_cfg_pkg.sv
  python tb/hbm/hbm4_cfg.py show       prints the tables
"""
import functools
import json
import math
import sys
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
P = json.loads((HERE / "hbm4_params.json").read_text())
RATES = [int(r) for r in P["rates"]]                    # Mb/s per pin
PRESETS = list(P["presets"])
S = {k: v["value"] for k, v in P["structure"].items()}
CLK_PS = 1000                                           # controller clock


def ratio(rate):
    """Device clocks per controller cycle."""
    return Fraction(rate, 1000 * S["transfers_per_ck"]) * Fraction(CLK_PS, 1000)


def nck(entry, rate):
    """Lower limit in whole device clocks: the larger of the clock and the time limit."""
    ck = Fraction(rate, 1000 * S["transfers_per_ck"])   # per ns
    return max(entry.get("nck", 0), math.ceil(Fraction(str(entry.get("ns", 0))) * ck))


def device(rate, preset="slow"):
    """All timings in device clocks."""
    d = {}
    for name, e in P["timing"].items():
        if "count" in e:
            d[name] = e["count"]
            continue
        options = [e] + e.get("other", [])
        if name == "tRTWx":                             # analogue part of the read-to-write gap
            d[name] = math.ceil(Fraction(str(e["ck"])) + Fraction(str(e["ns"])) * Fraction(rate, 4000))
        elif preset == "fast":
            d[name] = min(nck(o, rate) for o in options)
        elif preset == "ccdl4" and name == "tCCDL":
            d[name] = nck(e["other"][0], rate)
        else:
            d[name] = nck(e, rate)
    d["tREFI"] = math.floor(P["timing"]["tREFI"]["ns"] * float(Fraction(rate, 4000)))   # an upper limit
    d["BL"] = S["burst_length"] // S["transfers_per_ck"]
    d["tRTW"] = d["RL"] + d["BL"] - d["WL"] + d["tRTWx"]
    return d


def controller(rate, preset="slow"):
    """The same in the units of rtl/hbm/hbm_ctrl.sv (hbm_pkg::hbm_cfg_t).

    Two commands d cycles apart are at least floor(d x ratio) device clocks apart, so a
    distance of T clocks needs ceil(T / ratio) cycles. The PHY sends the commands of the
    second pseudo-channel of a channel later on the shared pins: column commands by 1, row
    commands by 2 clocks. An activate takes 1.5 clocks; what follows it counts from its end.
    """
    t, r = device(rate, preset), ratio(rate)
    cyc = lambda clocks: math.ceil(Fraction(clocks) / r)
    top_phase = math.ceil(r) - 1                        # a column command can sit this late in its cycle
    n_pair = S["stack_ids"] * S["banks_per_group"]
    c = dict(g_rr=max(2 * t["BL"], t["tCCDL"]), g_rx=t["BL"] + t["tCCDR"],
             g_ww=max(2 * t["BL"], t["tCCDL"]), g_wx=2 * t["BL"],
             g_rw=t["BL"] + t["tRTW"], g_wr=t["WL"] + t["BL"] + max(t["tWTRL"], t["BL"] + t["tWTRS"]))
    c["t_rrd"] = max(2, cyc(t["tRRDS"]), cyc(4))        # two activates for two pseudo-channels take 4 clocks
    c["t_act"] = max(cyc(t["tRRDL"]), c["t_rrd"] + cyc(t["tRRDS"]), math.ceil(cyc(t["tFAW"]) / 2))
    if "t_faw" in field_widths():                       # rows of one bank, for single words of port K
        c["t_one"] = max(4, cyc(t["tRRDL"]))            # activate of one bank -> next operation; the row machine needs 4
        c["t_faw"] = cyc(t["tFAW"])                     # no five activates or refreshes of a bank within this time
    for k, name in (("t_rcdr", "tRCDRD"), ("t_rcdw", "tRCDWR")):
        c[k] = max(cyc(t[name] + 2), c["t_rrd"] + cyc(t[name] + 2 - t["BL"]))
    c["t_rc"] = cyc(max(t["tRC"], 1 + t["tRAS"] + t["tRP"]))
    c["t_rp"] = cyc(t["tRP"])
    c["t_rda"] = cyc(t["tRTP"] + t["tRP"] + top_phase)
    c["t_wra"] = cyc(t["WL"] + t["BL"] + t["tWR"] + t["tRP"] + top_phase)
    c["t_rref"] = cyc(t["tRREFD"])
    c["t_rfc"] = cyc(t["tRFCpb"]) + max(0, c["t_rref"] - c["t_rrd"])
    c["t_refi"] = math.floor(P["timing"]["tREFI"]["ns"] * 1000 / CLK_PS / n_pair)
    # policy, tuned by simulation (results/hbm_efficiency.json)
    c.update(ref_max=24, idle=32, w_hi=96, w_len=128, r_len=16, w_age=128, r_burst=16, k_share=0, w_ilv=int(t["tCCDL"] > 2 * t["BL"]))
    return c


def energy():
    """pJ per command and pJ per ns of standby, per pseudo-channel, at 8 Gb/s."""
    e = {k: v["value"] for k, v in P["energy"].items() if isinstance(v, dict)}
    floor, dq, t2, bus = e["pattern"]
    scale = (floor + 0.5 * (dq + t2 + bus)) / floor     # random data against the all-zero loop
    dq_part = 0.5 * dq / (floor + 0.5 * (dq + t2 + bus))
    trc, tras, trp = e["loop"]
    t_burst = S["burst_length"] / 8.0                   # ns at 8 Gb/s
    v = e["VDDC"]                                       # V x mA x ns = pJ
    i_theta = (e["IDD0"] * (trp + tras) - e["IDD2N"] * trp) / tras
    i_one = (e["IDD3N1"] + 15 * e["IDD3N1"]) / 16
    rd = v * (e["IDD4R"] - e["IDD3N1"]) * scale * t_burst
    wr = v * (e["IDD4W"] - e["IDD3N1"]) * scale * t_burst
    refab = v * (e["IDD5B"] - e["IDD3N16"]) * P["timing"]["tRFCab"]["ns"]
    return dict(act=v * (i_theta - i_one) * tras, rd=rd * (1 - dq_part * (1 - e["VDDQ"] / v)), wr=wr,
                refab=refab, refpb=refab * e["refpb"], standby=v * e["IDD3N1"])


def package():
    assert list(field_widths()) == list(controller(8000)), "hbm_cfg_t and controller() list different fields"
    dev = [k for k in device(8000) if k != "tRTWx"]
    ctl = list(controller(8000))
    out = ["// Written by tb/hbm/hbm4_cfg.py from hbm4_params.json. Do not edit.",
           "// Device timings in device clocks, controller settings in controller cycles of 1 ns.",
           "package hbm4_cfg_pkg;", "    typedef struct packed {"]
    out += [f"        int {k};" for k in ["num", "den"] + dev] + ["    } hbm4_dev_t;", ""]
    out += [f"    localparam int HBM4_SID   = {S['stack_ids']};", f"    localparam int HBM4_ROWS  = {S['rows']};",
            f"    localparam int PHY_CMD    = {P['phy']['cmd_cycles']['value']};", f"    localparam int PHY_RD     = {P['phy']['rd_cycles']['value']};"]
    out += [f"    localparam real E_{k.upper():8s} = {v:.2f};   // pJ{' per ns' if k == 'standby' else ''}" for k, v in energy().items()]
    out += ["", "    // preset: " + ", ".join(f"{i} {p}" for i, p in enumerate(PRESETS)),
            "    function automatic hbm4_dev_t hbm4_dev(input int rate, input int preset);", "        case (rate * 10 + preset)"]
    for i, (rate, p) in enumerate((r, p) for r in RATES for p in PRESETS):
        d, r = device(rate, p), ratio(rate)
        vals = [r.numerator, r.denominator] + [d[k] for k in dev]
        label = "default" if (rate, p) == (9375, "slow") else str(rate * 10 + PRESETS.index(p))
        out.append(f"            {label}: return '{{{', '.join(map(str, vals))}}};")
    out += ["        endcase", "    endfunction", "", "    function automatic hbm_pkg::hbm_cfg_t hbm4_ctl(input int rate, input int preset);",
            "        case (rate * 10 + preset)"]
    widths = field_widths()
    for rate, p in ((r, p) for r in RATES for p in PRESETS):
        c = controller(rate, p)
        for k in ctl:
            assert 0 <= c[k] < 1 << widths[k], f"{k}={c[k]} does not fit"
        label = "default" if (rate, p) == (9375, "slow") else str(rate * 10 + PRESETS.index(p))
        out.append(f"            {label}: return '{{{', '.join(f'''{widths[k]}'d{c[k]}''' for k in ctl)}}};")
    out += ["        endcase", "    endfunction", "endpackage", ""]
    return "\n".join(out)


@functools.cache
def field_widths():
    """Order and widths of hbm_cfg_t; the order must match controller()."""
    text = (HERE.parent.parent / "rtl/hbm/hbm_pkg.sv").read_text()
    body = text[text.index("typedef struct packed {"):text.index("} hbm_cfg_t;")]
    w = {}
    for line in body.splitlines()[1:]:
        f = line.split(";")[0].split()
        if len(f) >= 2 and f[0] == "logic":
            w[f[-1]] = int(f[1][1:].split(":")[0]) + 1 if f[1].startswith("[") else 1
    return w


def write():
    """brings hbm4_cfg_pkg.sv in line with the parameter table and with hbm_cfg_t; run.py does this before every build"""
    file, text = HERE / "hbm4_cfg_pkg.sv", package()
    if file.read_text() != text: file.write_text(text)


if __name__ == "__main__":
    if sys.argv[1:] == ["show"]:
        for f in (device, controller):
            for p in PRESETS:
                rows = [f(r, p) for r in RATES]
                print(f"\n{f.__name__} {p:28s}" + "".join(f"{r:>8d}" for r in RATES))
                for k in rows[0]:
                    print(f"  {k:36s}" + "".join(f"{x[k]:>8d}" for x in rows))
        print("\nenergy", {k: round(v, 1) for k, v in energy().items()})
    else:
        write()
        print("wrote", HERE / "hbm4_cfg_pkg.sv")
