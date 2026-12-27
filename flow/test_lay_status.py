"""Read a live timing report at every possible write boundary."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

if __package__:
    from . import lay
else:
    import lay


class LiveSignoff(unittest.TestCase):
    def test_only_complete_metrics(self):
        run = "hbf_die_band_asap7_1000_ODD1_hard"
        prefix = "SIGNOFF asap7 hbf_die_band TT "
        lines = [prefix + "setup_wns_ps 121.2\n", prefix + "power_busy_mw 142.582\n", prefix + "power_idle_mw 0.035\n"]
        with tempfile.TemporaryDirectory() as tmp, patch.object(lay, "RUNS", Path(tmp)):
            work = lay.RUNS / run
            work.mkdir()
            (work / "state").write_text("run:signoff 12-27_06:18:21\n")
            path = work / "signoff_TT.txt"
            text = "".join(lines)
            for n in range(len(text) + 1):
                path.write_text(text[:n])
                metrics = lay.rows(run)
                self.assertEqual(metrics.get("setup_wns_ps_TT"), 121.2 if n >= len(lines[0]) else None)
                self.assertEqual(metrics.get("power_busy_mw_TT"), 142.582 if n >= len(lines[0] + lines[1]) else None)
                self.assertEqual(metrics.get("power_idle_mw_TT"), 0.035 if n == len(text) else None)
            self.assertEqual(metrics["power_busy_mw"], 142.582)
            self.assertEqual(metrics["power_idle_mw"], 0.035)
            (work / "state").write_text("done\n")
            self.assertEqual(lay.rows(run), metrics)


if __name__ == "__main__":
    unittest.main()
