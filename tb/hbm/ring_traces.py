"""Traffic of the ring as tb/tb_m4.sv recorded it, as a rate table for tb_hbm.sv.

results/m4_ROWS2_HA_W17_gap_a.json and ..._gap_b.json hold GB/s per microsecond for the write
stream (HBF to ring) and the read stream (ring to tiles) of one layer: HBM limited to 205 GB/s for
the ring, 0.235 and 0.45 of the layer without any HBF transfer.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CASES = {"gap_0.235": ("m4_ROWS2_HA_W17_gap_a.json", "att0.235_stage1_hbm205_ring0.5"),
         "gap_0.45": ("m4_ROWS2_HA_W17_gap_b.json", "att0.45_stage1_hbm205_ring0.5")}
SPACE = 1024                                    # lines per trace in the table
MARGIN = 1024                                   # words that always stay between writer and reader


def load(name):
    """Microseconds, rates per microsecond as (write, read) in GB/s, start distance and place in the table."""
    file, case = CASES[name]
    entry = next(e for e in json.loads((ROOT / "results" / file).read_text()) if e["case"] == case)
    rate = [(t[1], t[2]) for t in entry["trace"]]
    fill, low, high = 0.0, 0.0, 0.0
    for w, r in rate:
        fill += (w - r) * 1000 / 256
        low, high = min(low, fill), max(high, fill)
    return dict(us=len(rate), rate=rate, behind=int(MARGIN - low), highest=int(MARGIN - low + high), at=SPACE * list(CASES).index(name))


def write(path):
    """One line per microsecond: {W, R} in words per 1024 cycles of 1 ns, that is GB/s x 4."""
    lines = []
    for name in CASES:
        t = load(name)
        assert t["us"] <= SPACE
        lines.append(f"@{t['at']:x}")
        lines += [f"{min(1024, round(4 * w)) << 11 | min(1024, round(4 * r)):06x}" for w, r in t["rate"]]
    path.write_text("\n".join(lines) + "\n")
