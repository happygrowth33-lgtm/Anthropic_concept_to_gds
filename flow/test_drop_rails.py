"""A voltage report must include both rails from the same operating point."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import drop_rails
else:
    import drop_rails


class SplitGrid(unittest.TestCase):
    point = dict(clock_ps=1000, power_mw=142.58, top_metal="M7", straps_above_every_tracks=54)
    positive = dict(worst_mv=17.8, worst_at_macros_mv={"ram": 1.2})
    ground = dict(worst_mv=17.6, worst_at_macros_mv={"ram": 1.4})

    def test_keep_each_rail(self):
        vdd, vss = dict(self.point, VDD=self.positive), dict(self.point, VSS=self.ground)
        self.assertEqual(drop_rails.combine(vdd, vss), dict(self.point, VDD=self.positive, VSS=self.ground))
        for change in (dict(power_mw=140), dict(clock_ps=950), dict(top_metal="M8"),
                       dict(straps_above_every_tracks=68), dict(VDD=self.positive)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                drop_rails.combine(vdd, vss | change)

    def test_stale_or_missing_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            final = root / "drop.json"
            final.write_text("{}")
            (root / "drop_VDD.json").write_text(json.dumps(dict(self.point, VDD=self.positive)))

            def incomplete(command, env, check):
                if env["DROP_RAIL"] == "VSS":
                    (root / "drop_VSS.json").write_text(json.dumps(dict(self.point, VSS=self.ground)))

            with patch.object(drop_rails.subprocess, "run", incomplete), self.assertRaises(FileNotFoundError):
                drop_rails.measure("openroad", root)
            self.assertFalse(final.exists())


if __name__ == "__main__":
    unittest.main()
