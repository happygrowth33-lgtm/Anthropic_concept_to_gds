"""Queue an interior supply repair against an archived band and inspect its inputs."""
import argparse
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import lay
else:
    import lay


class BandRepair(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        env = patch.multiple(lay, RUNS=root / "runs", JOBS=root / "jobs", FLOW=Path(__file__).resolve().parent)
        env.start()
        self.addCleanup(env.stop)
        lay.JOBS.mkdir()
        self.job = dict(run="band", ps=1000, block="hbf_die_band", mem=4500, kv={"HARD": "1296 198.72"})
        self.args = argparse.Namespace(what="straps", runs=["band"], prio=90, mem=0,
                                      window=[[680., 132., 803., 141.4], [900., 56.5, 995., 65.8]])
        parent = lay.RUNS / "band"
        (parent / "src/flow").mkdir(parents=True)
        (parent / "src/flow/strap_more.tcl").write_text("# legacy")
        (parent / "state").write_text("done 01-01_00:00:00\n")
        (parent / "sources.json").write_text("{}")
        (lay.JOBS / "band.json").write_text(json.dumps(self.job))
        base = lay.layout_of(self.job).parent
        base.mkdir(parents=True)
        for f in ("1_1_yosys_canonicalize.rtlil", "1_2_yosys.v", "1_2_yosys.sdc", "1_synth.sdc",
                  "6_final.odb", "6_final.sdc", "6_final.v", "6_final.gds"):
            (base / f).touch()
        logs = parent / "logs/asap7/hbf_die_band/base"
        logs.mkdir(parents=True)
        (logs / "5_2_route.json").write_text("{}")

    def test_archived_source_and_replay(self):
        lay.eco(self.args)
        new = json.loads((lay.JOBS / "band_e1.json").read_text())
        self.assertEqual(new["eco_of"], "band")
        self.assertEqual(new["kv"]["STRAP_WINDOWS"], "{680.0 132.0 803.0 141.4} {900.0 56.5 995.0 65.8}")
        self.assertEqual((lay.RUNS / "band/src/flow/strap_more.tcl").read_text(), "# legacy")
        self.assertEqual((lay.RUNS / "band_e1/src/flow/strap_more.tcl").read_bytes(), (lay.FLOW / "strap_more.tcl").read_bytes())
        with patch.object(lay, "RUNS", lay.RUNS / "elsewhere"):
            with self.assertRaisesRegex(SystemExit, r"lay.py straps band --window 680.0 .* --window 900.0"):
                lay.again(argparse.Namespace(runs=["band_e1"]))

    def test_reject_outside_before_writing(self):
        for box in ([3, 1, 2, 4], [0, 1, 1, 199], [0, -1, 1, 1], [0, 1, 1297, 2], [1, 2, 1, 3]):
            self.args.window = [box]
            with self.subTest(box=box), self.assertRaisesRegex(SystemExit, "inside"):
                lay.eco(self.args)
        self.assertFalse((lay.RUNS / "band_e1").exists())


if __name__ == "__main__":
    unittest.main()
