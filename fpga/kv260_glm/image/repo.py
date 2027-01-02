"""The Python models of the repository that these tools call instead of writing them again. Each is loaded under a name of its own: three files of the
repository are called ref.py."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def part(name, path):
    s = importlib.util.spec_from_file_location(name, ROOT / path)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


M4 = part("m4_ref", "tb/m4.py")                         # pack_groups, to_pages
VEC = part("vec_ref", "tb/vec/ref.py")                  # join_gate_up, gate_up_rows, fp4_block (our rounding rule)


class _Late:
    """Loaded at its first use: bch_ref.py proves its own tables when it is loaded, which takes about 6 seconds of processor time."""

    def __init__(self, name, path):
        self.load, self.path, self.module = (name, path), ROOT / path, None

    def __getattr__(self, x):
        if self.module is None:
            self.module = part(*self.load)
        return getattr(self.module, x)


BCH = _Late("bch_ref", "tb/hbf_ecc/bch_ref.py")         # encode, decode, GEN
WR = part("ref_wr", "tb/hbf_wr/ref_wr.py")              # scramble, TAPS, CONST
