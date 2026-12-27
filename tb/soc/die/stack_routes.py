"""Exercise the four product engine locations and save actual cross-die writes for UCIe replay."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / p) for p in ("tb/soc/eng", "tb", "tb/vec", "tb/engine", "tools/soc")]
import ref_adapter as adapter
import test_eng


def check(seed, folder):
    folder.mkdir(parents=True, exist_ok=True)
    directions = [[], []]
    ports = set()
    for stack in range(4):
        die, half = divmod(stack, 2)
        # Same product dimensions for each of the four positions. The engine
        # supplies synthetic FP32 sums. The RTL adapter issues the actual HWQs.
        case = test_eng.play("rtl", "wide", seed + stack, dict(d=die, h=half, tokens=96), quiet=True)
        if case.wrong:
            raise RuntimeError(f"stack {stack}: {case.wrong[:4]}")
        targets = [0] * 4
        for _, way, packet in case.log:
            if way != "O":
                continue
            kind, h, _, _, _ = adapter.split(packet)
            if kind != "HWQ":
                continue
            dest_half, port = case.site.port_at(adapter.one(h["xm"]), adapter.one(h["ym"]))
            dest = 2 * (die ^ h["far"]) + dest_half
            ports.add((dest, port))
            targets[dest] += 1
            if h["far"]:
                directions[die].append(packet)
        if not all(targets) or sum(targets) != case.j.quarters:
            raise RuntimeError(f"stack {stack} incomplete destination coverage {targets}")
        print(f"PACKAGE die {die} half {half} 16 channels, HWQs by destination half {targets} PASS", flush=True)
    expected = {(dest, port) for dest in range(4) for port in range(16)}
    if ports != expected:
        raise RuntimeError(f"missing ports {sorted(expected - ports)}")
    for side, packets in enumerate(directions):
        (folder / f"remote_{side}.hex").write_text("".join(f"{v:0159x}\n" for v in packets))
    print(f"PACKAGE all {len(ports)} ports, cross-die HWQs {[len(d) for d in directions]} PASS")


if __name__ == "__main__":
    check(int(sys.argv[1]), Path(sys.argv[2]))
