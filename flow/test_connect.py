"""Small, deterministic GDS regressions for rail and signal connectivity.

Run with KLayout's Python bindings and libmdrc.so as for connect_prove.py.
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import klayout.db as db

import connect
from connect_prove import by_klayout, groups


def pair(path, defect):
    """Two buffers sharing rails, with two labels at different points on VDD."""
    ly = db.Layout()
    ly.dbu = 0.00025
    top, buf = (ly.create_cell(n) for n in ("pair", "BUF"))
    metal, labels = ly.layer(19, 0), ly.layer(19, 251)

    def wire(cell, x1, y, x2):
        cell.shapes(metal).insert(db.Box(x1, y - 8, x2, y + 8))

    def pin(cell, name, x, y):
        cell.shapes(labels).insert(db.Text(name, x, y))

    for name, x, y in (("A", 40, 80), ("Y", 160, 80), ("VDD", 40, 160),
                       ("VDD", 160, 160), ("VSS", 40, 0)):
        pin(buf, name, x, y)
        wire(buf, x - 10, y, x + 10)

    for name, x in (("u0", 0), ("u1", 300)):
        ref = top.insert(db.CellInstArray(buf.cell_index(), db.Trans(x, 0)))
        ref.set_property(1, name)
    wire(top, 0, 0, 500)
    if defect == "split_supply":
        wire(top, 0, 160, 100)
        wire(top, 120, 160, 500)
    else:
        wire(top, 0, 160, 500)
    if defect != "open":
        wire(top, 160, 80, 340)
    if defect == "short":
        top.shapes(metal).insert(db.Box(230, 80, 245, 160))
    pin(top, "a", 40, 80)
    pin(top, "z", 460, 80)
    ly.write(str(path))


class ConnectivityTest(unittest.TestCase):
    @patch.dict(os.environ, {"LEFS": ""})
    def test_pins_on_other_layer_and_empty_outline(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "pin.gds"
            ly = db.Layout()
            top = ly.create_cell("block")
            for i, name in enumerate(("drawn", "empty")):
                cell = ly.create_cell(name)
                if not i:
                    cell.shapes(ly.layer(19, 0)).insert(db.Box(0, 0, 20, 20))
                top.insert(db.CellInstArray(cell.cell_index(), db.Trans(i*50, 0)))
            ly.write(str(file))
            connect.mdrc.open_gds(str(file))
            e = connect.E
            metals = connect.array(2)
            metals[:] = [19, 20]
            pin = connect.array(5)
            pin[:] = [1, 0, 0, 20, 20]
            area = (connect.ctypes.c_int64 * 1)()
            ids = {e.gds_cell_name(i).decode(): i for i in range(e.gds_cells())}
            self.assertEqual(e.bare_pins(ids["empty"], metals, 2, pin, 1, area), -1)
            self.assertEqual(e.bare_pins(ids["drawn"], metals, 2, pin, 1, area), 1)
            self.assertEqual(area[0], 400)
            pin[0] = 0
            self.assertEqual(e.bare_pins(ids["drawn"], metals, 2, pin, 1, area), 0)
            self.assertEqual(area[0], 0)

    def test_shared_rails(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, layout = Path(tmp) / "pair.v", Path(tmp) / "pair.gds"
            src.write_text("module pair(a,z); input a; output z; wire b;\n"
                           "BUF u0 (.A(a),.Y(b)); BUF u1 (.A(b),.Y(z)); endmodule\n")
            netlist = connect.read_netlist(str(src))
            for defect, expected in (("none", {}), ("open", {"opens": 1}),
                                     ("short", {"shorts": 1}), ("split_supply", {"opens": 1})):
                with self.subTest(defect=defect):
                    pair(layout, defect)
                    found = connect.extract(str(layout), [])
                    pins = found[0]
                    ref, _, _ = by_klayout(str(layout))
                    self.assertEqual(ref.keys(), pins.keys())
                    self.assertEqual(groups(ref), groups(pins))
                    result = connect.compare(found, netlist)
                    saved = connect.detach_wires()
                    self.assertEqual(result, connect.compare(found, netlist, saved))
                    self.assertEqual(result["faults"], expected, result["examples"])
                    self.assertEqual(result["clean"], not expected)
                    self.assertEqual(len(pins["u0", "VDD"]), 2 if defect == "split_supply" else 1)
                    self.assertEqual(len(pins["u1", "VDD"]), 1)


if __name__ == "__main__":
    unittest.main()
