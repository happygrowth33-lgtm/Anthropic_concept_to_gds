"""Summarize directed reads of the routed trial's synthesis input.

Each cocotb process starts the comparison counter again. Count only the final
snapshot of each process, keeping the maximum used by gate_test.py separately.
The trial's optional random run has its own counter and result.
"""
import argparse
from pathlib import Path
import hashlib
import json
import re
import xml.etree.ElementTree as ET


TESTS = ("comes_up_and_reads", "registers_of_the_base_die", "lost_page")


def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def audit(directory, rtlil, evidence):
    interface = json.loads((evidence/"interface.json").read_text())["inputs"]
    assert digest(rtlil) == interface["1_1_yosys_canonicalize.rtlil"]
    summary = json.loads((evidence/"summary.json").read_text())
    assert summary["digests"]["6_final.v"] == interface["6_final.v"]
    assert all(json.loads((evidence/f"{k}.json").read_text())["equal"] for k in ("rtl", "lec"))
    code = (directory/"reference_and_gl.sv").read_text()
    assert (directory/"as_read.v").read_text() in code
    assert "npu_flash_end_gl u_gl" in code and "rd_n++;" in code and "final rd_say();" in code
    log = (directory/"log.txt").read_text()
    assert re.findall(r"^(\w+), seed 1: passed", log, re.M) == list(TESTS)
    assert "model: 3 tests, seeds 1..1, failed: none" in log
    snapshots = []
    for line in (directory/"differ_tests").read_text().splitlines():
        w = line.split()
        if w[0] == "c":
            snapshots.append((int(w[1]), []))
        elif w[0] == "m":
            assert len(w) == 3 and int(w[2], 16) >= 0
            snapshots[-1][1].append(int(w[1]))
        else:
            raise ValueError(f"Mismatch or unexpected comparator row: {line}")
    assert snapshots and snapshots[0][1]
    counts = []
    for val, mask in snapshots:
        assert mask == list(range(len(snapshots[0][1]))), "incomplete register mask"
        if val == 1024:
            counts.append([])
        counts[-1].append(val)
    assert len(counts) == len(TESTS)
    cases = []
    for name, seq in zip(TESTS, counts):
        assert seq[1:] and seq[-1] >= seq[-2]
        assert seq[:-1] == [1024 << k for k in range(len(seq)-1)], seq
        xml = directory/f"{name}.xml"
        suite, = ET.parse(xml).iter("testsuite")
        case, = suite.iter("testcase")
        assert suite.get("tests") == "1" and all(suite.get(k) == "0" for k in ("errors","failures","skipped"))
        assert case.get("name") == name and case.get("classname") == "test_flash_end"
        assert not any(case.find(k) is not None for k in ("skipped", "failure", "error"))
        props = {p.get("name"): p.get("value") for p in case.iter("property")}
        assert props["random_seed"] == "1" and props["sim_time_unit"] == "ns"
        assert float(props["sim_time_duration"]) == seq[-1]+1.5
        cases.append(dict(test=name, passed=True, compared_clocks=seq[-1], xml_sha256=digest(xml)))
    numbers = [case["compared_clocks"] for case in cases]
    result = json.loads((directory/"read.json").read_text())
    assert result["read"] == {"npu_flash_end_asap7_1000_cg_gap10":digest(rtlil)[:12]}
    assert result["equal"] and result["tests"] == result["passed"] == 3
    assert not result["returncode"] and not result["failed"] and not result["skipped"]
    assert not result["differences"] and not result["x_read_at"] and result["clocks"]==max(numbers)
    assert result["random"]["built"] and not result["random"]["differences"]
    registers = result["registers"]
    def activity(filename, masks):
        clocks = []
        for line in (directory/filename).read_text().splitlines():
            w = line.split()
            if w[0] == "c":
                clocks.append(int(w[1]))
            elif w[0] == "m":
                key = int(w[1])
                if key < registers:
                    masks[key] |= int(w[2],16)
            else:
                raise ValueError("Unexpected comparator result: "+line)
        return clocks, sum(v.bit_count() for v in masks)
    masks = [0]*registers
    _, directed = activity("differ_tests",masks)
    assert result["bits_seen_at_0_and_1"] == directed
    c, total = activity("differ",masks)
    assert c[-1] == result["random"]["clocks"] == 1000000
    assert result["bits_seen_at_0_and_1_with_random"] == total
    assert all(masks) and not result["registers_that_never_moved_with_random"]
    return dict(scope="RTL vs RTLIL on this synthesis input. Directed and random runs counted separately. No gate delays or physical acceptance included.",
                random_clocks=c[-1], random_differences=0,
                bits=result["bits"], registers=registers, directed_bits=directed,
                combined_bits=total, bits_not_observed_in_both_states=result["bits"]-total,
                rtlil_sha256=digest(rtlil), linked_final_netlist_sha256=interface["6_final.v"],
                seed=1, tests=cases, passed=len(cases), failed=0, differences=0,
                total_clocks=sum(numbers), gate_test_max_clocks=max(numbers),
                captured_sha256={name: digest(directory/name) for name in
                                 ("differ_tests", "differ", "read.json", "log.txt", "as_read.v", "reference_and_gl.sv",
                                  "run.py", "test_flash_end.py")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("directory", "rtlil", "evidence", "out"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    result = audit(args.directory,args.rtlil,args.evidence)
    args.out.write_text(json.dumps(result,indent=2)+"\n")
    print("DIRECTED",result["passed"], result["total_clocks"],result["gate_test_max_clocks"])
