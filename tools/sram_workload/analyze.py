"""Audit physical 1R1W instances using RTL port observations. Standard library only."""
import argparse
import csv
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

TRIALS = Path("results/layout_trials")
DEFAULT = TRIALS / "sram_ports"
RATES = (8000, 9375, 9600, 11000)
PRESETS = ("slow", "ccdl4", "fast")
HBM = "hbm_ctrl_ram"
# A block's replication in the simulated hierarchy, not a chip multiplier.
GROUPS = {
    "engine": {"npu_rd_lane": (".u_lane.", 16), "npu_edge_a": (".u_strip.u_a.", 4),
               "npu_edge_b": (".u_strip.u_b.", 4), "npu_hbm_end": (".u_strip.u_end.", 4),
               "npu_act_seg": (".u_act.", 32)},
    "wr": {"hbf_dat": (".u_dat.", 1)},
    "rd": {"hbf_rd_core_c3": (".u_core.", 1)},
    "attn": {"attn_group": (".u_grp.", 16)},
    "hbm": {HBM: (".u_dut.", 1)},
}
BASE = {"engine-m4": 1, "engine-v41f": 1, "rd-tests": 21, "rd-throughput": 3,
        "wr-rate": 4, "wr-tests": 19, "wr-stress": 2, "attn-perf": 7,
        "hbm-trace": 3, "hbm-controls": 20, "hbm-fasttrace": 3, "hbm-ccdltrace": 3}
PAIRS = {"one-trace": "hbm-trace", "one-controls": "hbm-controls", "one-default": "hbm-burst-9375-0"}
PATTERNS = ("gap_0.235", "gap_0.235_blocks", "gap_0.45", "gap_0.45_blocks")
FIELDS = ("reads", "writes", "same", "different", "partial", "empty")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def write_csv(path, rows):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def extract(home, out):
    """Count direct memory columns, including real widths from the synthesized designs."""
    rows, hashes = [], {}
    for block in json.loads((TRIALS / "sram_usage.json").read_text())["blocks"]:
        run = block["run"]
        top = json.loads((home / "jobs" / (run + ".json")).read_text())["block"]
        net = home / "runs" / run / "results/asap7" / top / "base/1_2_yosys.v"
        sources = json.loads((home / "runs" / run / "sources.json").read_text())
        for src, expected_hash in sources.items():
            check(hashlib.sha256(Path(src).read_bytes()).hexdigest() == expected_hash, f"Stale RTL in {run}: {src}")
        raw = net.read_bytes()
        hashes[run] = hashlib.sha256(raw).hexdigest()
        cells = re.findall(r"^\s*(ram2p_\d+x\d+m?)\s+\\?(\S+)\s*\(", raw.decode(), re.M)
        expected = {m["model"]: m["instances"] for m in block["macros"]}
        check(Counter(m for m, _ in cells) == expected, f"{run} count mismatch")
        for model, path in cells:
            match = re.fullmatch(r"(.+)\.m\.col\[(\d+)\]\.u_ram", path)
            check(match, path)
            rows.append(dict(block=block["block"], logical=match[1], column=int(match[2]), model=model))
    check(len(rows) == 341, "Unexpected scope, recheck block inventory")
    write_csv(out / "mapping.csv", rows)
    (out / "netlists.json").write_text(json.dumps(hashes, indent=2) + "\n")


def mapping(out):
    cells = defaultdict(dict)
    with (out / "mapping.csv").open() as f:
        reader = csv.reader(f)
        next(reader)
        for b, path, col, model in reader:
            check(int(col) not in cells[b, path], (b, path, col))
            cells[b, path][int(col)] = model
    expected = {(b["block"], m["model"]): m["instances"]
                for b in json.loads((TRIALS / "sram_usage.json").read_text())["blocks"] for m in b["macros"]}
    check(Counter((b, m) for (b, _), cols in cells.items() for m in cols.values()) == expected,
          "Mapping disagrees with design inventory")
    return cells


def parse(log, name, tests, cells):
    text = log.read_text()
    found = re.findall(r"TESTS=(\d+) PASS=(\d+) FAIL=(\d+) SKIP=(\d+)", text)
    check(found == [(str(tests), str(tests), "0", "0")], f"Incomplete run {name} {found}")
    group = name.split("-")[0]
    design = GROUPS["hbm" if group == "one" else group]
    samples = defaultdict(list)
    for line in text.splitlines():
        if not line.startswith("SRAM_STAT "):
            continue
        _, path, *numbers = line.split()
        aw, dw, mask, r, w, same, diff, partial, empty, _, _, _ = map(int, numbers)
        for block, (marker, copies) in design.items():
            if marker not in path:
                continue
            key = path.rsplit(marker, 1)[1]
            if (block, key) not in cells:  # other memories in the bench
                continue
            n = math.ceil(dw / 132)
            model = f"ram2p_{1 << aw}x{math.ceil(dw / n)}" + ("m" if mask else "")
            check(cells[block, key] == dict.fromkeys(range(n), model), (name, path, model))
            check(same + diff <= min(r, w) and partial <= w, (name, path))
            samples[block, key].append((path, r, w, same, diff, partial, empty))
    rows = []
    for b, k in cells:
        if b not in design:
            continue
        group_samples = samples[b, k]
        check(len(group_samples) == design[b][1], (name, b, k, len(group_samples), design[b][1]))
        check(len({x[0] for x in group_samples}) == len(group_samples), (name, b, k))
        counts = dict(zip(FIELDS, map(sum, list(zip(*group_samples))[1:])))
        rows.append(dict(run=name, block=b, logical=k, replicas=len(group_samples),
                         exercised=sum(bool(x[1] and x[2]) for x in group_samples),
                         overlapping=sum(bool(x[3] + x[4]) for x in group_samples), **counts))
    metrics = {p: json.loads(v) for p, v in re.findall(r" (gap_[.\d]+(?:_blocks)?) (\{[^\n]+\})", text)}
    if name.endswith("trace"):
        check(set(metrics) == set(PATTERNS), name + " missing profiles")
    return rows, metrics


def capture(logs, out, cells):
    tests = BASE | {f"hbm-burst-{rate}-{p}": 1 for rate in RATES for p in range(3)}
    pairs = PAIRS | {f"one-verify-{rate}-{p}": f"hbm-burst-{rate}-{p}"
                     for rate in RATES for p in range(3) if rate == 8000 or (p == 0 and rate != 9375)}
    samples, metrics = [], {}
    for name, count in (tests | {k: tests[v] for k, v in pairs.items()}).items():
        rows, performance = parse(logs / (name + ".log"), name, count, cells)
        samples.extend(rows)
        if performance:
            metrics[name] = performance
    check(metrics["hbm-trace"] == metrics["one-trace"], "M4 reported metrics differ")
    failure = (logs / "one-soak.log").read_text()
    reason = re.search(r"simultaneous read/write in tb_hbm\.u_dut\.g_lane\[\d+\]\.u_[rk]b", failure)
    check(reason and "TESTS=1 PASS=0 FAIL=1" in failure, "Negative control did not trip the port assertion")
    write_csv(out / "samples.csv", samples)
    (out / "runs.json").write_text(json.dumps(dict(tests_passed=tests, verified_pairs=pairs,
        expected_failure_11000_fast=reason.group(), m4_metrics=metrics), indent=2) + "\n")


def summarize(out, cells):
    runs = json.loads((out / "runs.json").read_text())
    readings = defaultdict(dict)
    with (out / "samples.csv").open() as f:
        for record in csv.DictReader(f):
            tag = record.pop("run")
            key = record.pop("block"), record.pop("logical")
            check(key in cells and key not in readings[tag], (tag, key))
            readings[tag][key] = Counter({k: int(v) for k, v in record.items()})
    expected = set(runs["tests_passed"]) | set(runs["verified_pairs"])
    check(set(readings) == expected, "Missing run")
    for tag in readings:
        group = tag.split("-")[0]
        targets = GROUPS["hbm" if group == "one" else group]
        check(set(readings[tag]) == {k for k in cells if k[0] in targets}, tag)
        for (b, k), obs in readings[tag].items():
            check(obs["replicas"] == targets[b][1], (tag, b, k))
    for trial, baseline in runs["verified_pairs"].items():
        check(readings[trial] == readings[baseline], f"1RW and 1R1W counters differ in {trial}")
    check(runs["m4_metrics"]["hbm-trace"] == runs["m4_metrics"]["one-trace"], "Different M4 metrics")

    matrix = []
    for rate in RATES:
        for p, preset in enumerate(PRESETS):
            tag = f"hbm-burst-{rate}-{p}"
            buffers = {}
            for k in ("rb", "kb", "wb"):
                data = [v for (_, key), v in readings[tag].items() if key.endswith("u_" + k)]
                check(len(data) == 2 and all(v["exercised"] for v in data), (tag, k))
                buffers[k] = sum(v["same"] + v["different"] for v in data)
            tested = tag in runs["verified_pairs"].values()
            check(tested == (buffers["rb"] == buffers["kb"] == 0), tag)
            matrix.append(dict(rate_Mbps=rate, timing=preset, **buffers, checked_1rw=int(tested)))
    write_csv(out / "hbm_conditions.csv", matrix)

    # One template may be reused in many locations. A single conflicting
    # replica rules out a direct port change for that whole template.
    rows = []
    for (block, key), cols in cells.items():
        aggregate = Counter()
        high = Counter()
        for tag in runs["tests_passed"]:
            if tag.startswith("hbm-") and tag not in ("hbm-trace", "hbm-controls", "hbm-burst-9375-0"):
                high.update(readings[tag].get((block, key), {}))
            else:
                aggregate.update(readings[tag].get((block, key), {}))
        check(aggregate["replicas"] > 0, (block, key))

        collision = aggregate["same"] + aggregate["different"]
        def classify(c):
            if c:
                return "overlap"
            if aggregate["exercised"] < aggregate["replicas"]:
                return "insufficient"
            return "candidate"
        extra = high["same"] + high["different"]
        rows.append(dict(block=block, logical=key, model=cols[0], macros=len(cols), **aggregate,
                         overlaps=collision, extended_overlaps=extra, nominal=classify(collision),
                         all_profiles=classify(collision + extra)))
    write_csv(out / "instances.csv", rows)
    for level in ("nominal", "all_profiles"):
        result = Counter()
        for row in rows:
            result[row[level]] += row["macros"]
        print(level, dict(result))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--lay-home", type=Path, help="Extract a new mapping from the nine syntheses")
    cli.add_argument("--logs", type=Path, help="Ingest the logs created by run.sh")
    cli.add_argument("--out", type=Path, default=DEFAULT, help="Evidence directory")
    args = cli.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.lay_home:
        extract(args.lay_home, args.out)
    cells = mapping(args.out)
    if args.logs:
        capture(args.logs, args.out, cells)
    summarize(args.out, cells)
