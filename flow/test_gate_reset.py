"""Preserve an explicit pre-clock reset through the gate test wrapper."""

import gzip
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

if __package__:
    from . import lay
else:
    import lay

with patch.dict(os.environ, {"LAY_HOME": str(lay.HOME)}):
    if __package__:
        from . import gate_test
    else:
        import gate_test


class BenchReset(unittest.TestCase):
    def test_wrapper_changes_only_the_reset(self):
        rtl = "module toy (\n    input logic clk, input logic rst_n, output logic v\n);\nendmodule\n"
        gl = rtl.replace("module toy ", "module toy_gl ")
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            work = base / "toy_job"
            tree = base / "bench"
            (work / "gates").mkdir(parents=True)
            (work / "src").mkdir()
            tree.mkdir()
            (base / "toy_job.json").write_text(json.dumps(dict(block="toy", kv={})))
            (work / "sources.json").write_text(json.dumps({"toy.sv": hashlib.sha256(rtl.encode()).hexdigest()}))
            (work / "src/toy.sv").write_text(rtl)
            (work / "gates/toy_gl.v.gz").write_bytes(gzip.compress(gl.encode()))
            src = tree / "toy.sv"
            with patch.multiple(gate_test, JOBS=base, RUNS=base), patch.object(gate_test, "switches", return_value=(gl, {})):
                src.write_text(rtl)
                default = gate_test.replace(tree, "toy_job", False)
                delayed = src.read_text()
                src.write_text(rtl)
                self.assertEqual(default, gate_test.replace(tree, "toy_job", False, bench_reset=True))
                direct = src.read_text()
            delay = "    logic rst_n_g = 1'b1; always_ff @(negedge clk) rst_n_g <= rst_n;\n"
            self.assertIn(delay, delayed)
            self.assertIn("toy_gl u_gl (.*, .rst_n(rst_n_g));", delayed)
            self.assertIn("toy_gl u_gl (.*);", direct)
            self.assertEqual(delayed.replace(delay, "").replace(", .rst_n(rst_n_g)", ""), direct)

    def test_flash_jobs_select_three_tests_and_only_gate_job_uses_bench_reset(self):
        plan = json.loads(Path(__file__).with_name("plan").joinpath("sims.json").read_text())
        block = "npu_flash_end"
        cmd = ["DEFINES=LAYOUT_NUMBERS", "TESTS=comes_up_and_reads,registers_of_the_base_die,lost_page", "tb/npu/run.py"]
        for key in ("npu_link_host", "npu_channel", block):
            for flag in ("test", "read"):
                self.assertEqual(plan[key][flag].split(), cmd)
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            run = "flash"
            (base / "tb").mkdir()
            (base / "flash.json").write_text(json.dumps(dict(block=block, kv={}, src=tmp, ps=1000)))
            gl = base / run / "gates" / (block + "_gl.v.gz")
            gl.parent.mkdir(parents=True)
            gl.touch()

            def args(step):
                with patch.multiple(lay, JOBS=base, RUNS=base, HOME=base/"lay", SRC=base), \
                     patch.object(lay, "state", return_value=""), patch.object(lay, "snapshot"), \
                     patch.object(lay, "sims", return_value=plan), patch.object(lay, "rtlil", return_value=gl), \
                     patch.object(lay, "put") as put:
                    lay.sim(SimpleNamespace(runs=[run], what=step, prio=70, mem=0))
                    return put.call_args[0][1]["kv"]["SIM"].split()

            read = args("read")
            self.assertNotIn("--bench-reset", read)
            self.assertEqual(read[read.index("--read"):], ["--read", "--", *cmd])
            sim = args("sim")
            self.assertEqual(sim[sim.index("--faults"):], ["--faults", "2", "--bench-reset", "--", *cmd, "---", "REUSE=1", *cmd])
            del plan[block]["bench_reset"]
            self.assertNotIn("--bench-reset", args("sim"))


if __name__ == "__main__":
    unittest.main()
