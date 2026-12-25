"""The kit's own rule deck (asap7_drc.py, unchanged) on the geometry engine mdrc.cpp instead of KLayout's.

A Layer here has the methods of klayout_drc.Layer that the deck calls; values follow the same convention: a float is in
microns, an int in database units, ranges are (min, max) with the upper end excluded. drc_prove.py shows that both
engines report the same places.
"""
import ctypes
import math
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
FLOW = os.environ.get("ORFS_FLOW", "/OpenROAD-flow-scripts/flow")
DECK = FLOW + "/platforms/asap7/drc/asap7_drc.py"
E = ctypes.CDLL(os.environ.get("MDRC", HERE + "/libmdrc.so"))
for name, res, args in (("gds_open", "i", "s"), ("gds_draw_pins", "L", "sp"), ("gds_dbu", "d", ""), ("gds_top", "s", ""), ("gds_cells", "i", ""), ("gds_cell_name", "s", "i"), ("gds_skip", None, "s"), ("gds_hide", None, "ii"), ("gds_places", "L", "ipp"),
                        ("gds_layer", "i", "iiiiii"), ("gds_extent", "i", "p"), ("gds_content", None, "piiiiip"), ("drop", None, "i"), ("kind", "i", "i"), ("size", "L", "i"), ("region_area", "L", "i"), ("rect_count", "L", "i"),
                        ("from_rects", "i", "pL"), ("from_edges", "i", "pL"), ("region_area_filter", "i", "iddi"), ("region_box_filter", "i", "iiddi"),
                        ("edges_length", "i", "iddi"), ("get_rects", "L", "ip"), ("get_edges", "L", "ip"), ("get_pairs", "L", "ip"), ("get_quads", "L", "ip"),
                        ("named", "L", "iiiiiip"), ("origins", None, "iiiiiipLip"), ("name_count", "i", ""), ("name_text", "s", "i"), ("net_extract", "L", "ppipLp"), ("net_at", "i", "iii"), ("instances", "L", "p"), ("inside", "L", "pipLp"),
                        ("label_count", "L", "i"), ("label", "s", "iip"), ("label_nets", "L", "ipLp"), ("wire_nets", "L", "iip"), ("polygon_nets", "L", "ip"), ("bare_pins", "L", "ipipLp"), ("gds_mark", "U", "i")):
    f = getattr(E, name); t = dict(i=ctypes.c_int, L=ctypes.c_int64, U=ctypes.c_uint64, d=ctypes.c_double, s=ctypes.c_char_p, p=ctypes.c_void_p)
    f.restype = t[res] if res else None; f.argtypes = [t[c] for c in args]
OR, AND, SUB, XOR = range(4)
WIDTH, SPACE, NOTCH, SEPARATION, ENCLOSING = range(5)
REGION, EDGES, PAIRS, QUADS = range(4)
MAX = 1e18


class Option:
    def __init__(self, kind, value): self.kind, self.value = kind, value


class Width:                                                 # width(projection) < x, width(projection) != x
    def __init__(self, *opts): self.opts, self.op = opts, None
    def __lt__(self, v): self.op = ("<", v); return self
    def __ne__(self, v): self.op = ("!=", v); return self


class Layer:
    def __init__(self, deck, h): self.deck, self.h = deck, h
    def __del__(self):
        if self.h is not None and E: E.drop(self.h)
    def forget(self): pass
    data = property(lambda s: s)
    def _new(self, h): return Layer(self.deck, h)
    def kind(self): return E.kind(self.h)
    def count(self): return E.size(self.h)

    def _bool(self, o, op):
        a, b = self.kind(), o.kind()
        if a == REGION: return self._new(E.region_bool(self.h, o.h, op))
        if a == EDGES and b == REGION: return self._new(E.edges_region(self.h, o.h, op == SUB))
        if a == EDGES and b == EDGES: return self._new(E.edges_add(self.h, o.h) if op == OR else E.edges_edges(self.h, o.h, op == SUB))
        if a == QUADS and b == REGION and op == SUB: return self._new(E.quads_not(self.h, o.h))
        raise TypeError(f"no operation {op} for {a} and {b}")
    def __and__(self, o): return self._bool(o, AND)
    def __sub__(self, o): return self._bool(o, SUB)
    def __add__(self, o): return self._bool(o, OR)
    and_, not_ = __and__, __sub__
    def andnot(self, o): return self & o, self - o
    def interacting(self, o): return self._new(E.interacting(self.h, o.h, 0))
    def not_interacting(self, o): return self._new(E.interacting(self.h, o.h, 1))

    def _check(self, what, *args):
        other, value, euclid, rect = self, None, 1, 0
        for a in args:
            if isinstance(a, Layer): other = a
            elif isinstance(a, Option): euclid, rect = (a.value, rect) if a.kind == "metrics" else (euclid, rect | a.value)
            else: value = self.deck.v(a)
        if self.kind() == REGION: return self._new(E.region_check(self.h, other.h, what, value, euclid, 1, rect))
        return self._new(E.edges_check(self.h, other.h, what, value, euclid))
    def width(self, *a): return self._check(WIDTH, *a)
    def space(self, *a): return self._check(SPACE, *a)
    def notch(self, *a): return self._check(NOTCH, *a)
    def separation(self, *a): return self._check(SEPARATION, *a)
    def enclosing(self, *a): return self._check(ENCLOSING, *a)
    def drc(self, op):
        if op.op[0] == "<": return self._check(WIDTH, op.op[1], *op.opts)
        return self._new(E.region_width_not(self.h, self.deck.v(op.op[1]), 0))

    def _range(self, args, conv):
        a = args[0] if len(args) == 1 else args
        lo, hi = a if isinstance(a, tuple) else (a, None)
        lo, hi = conv(lo), conv(hi)
        return (-MAX if lo is None else lo), (MAX if hi is None else hi) if isinstance(a, tuple) else lo + 1
    def with_area(self, *a): return self._new(E.region_area_filter(self.h, *self._range(a, self.deck.area), 0))
    def without_area(self, *a): return self._new(E.region_area_filter(self.h, *self._range(a, self.deck.area), 1))
    def without_bbox_height(self, *a): return self._new(E.region_box_filter(self.h, 1, *self._range(a, self.deck.v), 1))
    def without_bbox_width(self, *a): return self._new(E.region_box_filter(self.h, 0, *self._range(a, self.deck.v), 1))
    def with_length(self, *a): return self._new(E.edges_length(self.h, *self._range(a, self.deck.v), 0))
    def without_length(self, *a): return self._new(E.edges_length(self.h, *self._range(a, self.deck.v), 1))
    def with_angle(self, a): return self._new((E.pairs_angle if self.kind() == PAIRS else E.edges_angle)(self.h, a == 0))

    def edges(self): return self._new(E.pairs_edges(self.h) if self.kind() == PAIRS else E.region_edges(self.h))
    def polygons(self): return self._new(E.pairs_polygons(self.h))
    def holes(self): return self._new(E.region_holes(self.h, 0, -1, 1))
    def extended_out(self, d): return self._new(E.edges_out(self.h, self.deck.v(d)))
    def corners(self, a):
        assert a == (0, 90); return self._new(E.region_corners(self.h))
    def sized(self, *a): v = [self.deck.v(x) for x in a]; return self._new(E.region_size(self.h, v[0], v[-1]))
    def output(self, name, description=None): self.deck.output(self, name, description)

    def read(self):
        """Rows of coordinates: rectangles with polygon, edges with polygon, edge pairs, quads with cluster."""
        k = self.kind(); f = (E.get_rects, E.get_edges, E.get_pairs, E.get_quads)[k]; w = (5, 5, 10, 9)[k]; n = f(self.h, None)
        buf = (ctypes.c_int32 * (n * w))(); f(self.h, buf); return [tuple(buf[i * w:i * w + w]) for i in range(n)]


def with_holes(layer, lo, hi): return Layer(layer.deck, E.region_holes(layer.h, lo or 0, -1 if hi is None else hi, 0))


def load_deck(path=DECK):
    """The deck as a module; what it imports from KLayout comes from here."""
    k = types.ModuleType("klayout_drc"); k.Layer = Layer; k.nm = lambda v: v * 0.001; k.um = float; k.mm = lambda v: v * 1000.0
    k.euclidian, k.projection = Option("metrics", 1), Option("metrics", 0); k.width = Width
    k.one_side_allowed, k.two_connected_sides_allowed, k.two_opposite_sides_allowed = Option("rect", 1), Option("rect", 48), Option("rect", 1280)
    old = {n: sys.modules.get(n) for n in ("klayout_drc", "klayout", "klayout.db")}
    for n in ("klayout", "klayout.db"): sys.modules[n] = types.ModuleType(n)
    sys.modules["klayout"].db = sys.modules["klayout.db"]; sys.modules["klayout_drc"] = k
    m = types.ModuleType("deck"); m.__file__ = path
    exec(compile(open(path).read(), path, "exec"), m.__dict__); m.with_holes = with_holes
    for n, v in old.items():
        if v is None: sys.modules.pop(n)
        else: sys.modules[n] = v
    return m


class Deck:
    """layers: dict of GDS layer to handle; or none, then they are read from the open layout inside window. only: all other layers stay empty."""
    def __init__(self, dbu, window=None, layers=None, on_output=None, only=None):
        self.dbu, self.window, self.layers, self.found, self.text = dbu, window or (-2**31 + 1, -2**31 + 1, 2**31 - 1, 2**31 - 1), layers, {}, {}
        self.on_output, self.only, self.used = on_output, only, set()
    def v(self, a): return a if a is None or isinstance(a, int) else math.floor(0.5 + a / self.dbu)
    def area(self, a): return a if a is None or isinstance(a, int) else math.floor(0.5 + a / (self.dbu * self.dbu))
    def info(self, text): pass
    def input(self, layer, datatype=0):
        self.used.add(layer)
        if self.only is not None and layer not in self.only: return Layer(self, E.from_rects(None, 0))
        if self.layers is not None:
            return Layer(self, E.from_rects(self.layers[layer], len(self.layers[layer]) // 4) if layer in self.layers else E.from_rects(None, 0))
        return Layer(self, E.gds_layer(layer, datatype, *self.window))
    def output(self, layer, name, description=None):
        self.text[name] = description or self.text.get(name, "")
        if self.on_output: self.on_output(layer, name)
        else: self.found.setdefault(name, []).append(layer)


def open_gds(path):
    n = E.gds_open(path.encode())
    if n: raise SystemExit(f"{path}: {'cannot be read' if n < 0 else f'{n} shapes with sloping edges'}")
    return E.gds_dbu()


def named_boxes(window, layers, without=("VDD", "VSS")):
    """Rectangles of the top cell's wires that carry the name of a net, without the supplies."""
    out, skip = [], {i for i in range(E.name_count()) if E.name_text(i).decode() in without}
    for n in layers:
        k = E.named(n, 0, *window, None); buf = (ctypes.c_int32 * (5 * k))(); E.named(n, 0, *window, buf)
        out += [tuple(buf[5 * i:5 * i + 4]) for i in range(k) if buf[5 * i + 4] not in skip]
    return out


def origins(layer, window, boxes, margin=0):
    """For each box: who drew the shapes of this layer that touch it, sum of 1 (power grid), 2 (router), 4 (cells)."""
    n = len(boxes); b = (ctypes.c_int32 * (4 * max(1, n)))(*(v for q in boxes for v in q)); o = (ctypes.c_ubyte * max(1, n))(); E.origins(layer, 0, *window, b, n, margin, o); return list(o[:n])


def places(cell):
    """Boxes of all placements of a cell in the top cell, and its highest metal; a cell without a layout has none."""
    top = ctypes.c_int32(); k = next((i for i in range(E.gds_cells()) if E.gds_cell_name(i).decode() == cell), None)
    if k is None: return k, [], 0
    n = E.gds_places(k, None, ctypes.byref(top))
    if not top.value: return k, [], 0
    b = (ctypes.c_int32 * (4 * n))(); E.gds_places(k, b, ctypes.byref(top)); return k, [tuple(b[4 * i:4 * i + 4]) for i in range(n)], top.value


def extent():
    b = (ctypes.c_int32 * 4)(); return tuple(b) if E.gds_extent(b) else None


if __name__ == "__main__":                                   # python3 mdrc.py pins <gds>: the ports of the top cell and of every block in it as drawn metal
    twice = ctypes.c_int64(); n = E.gds_draw_pins(sys.argv[2].encode(), ctypes.byref(twice)) if sys.argv[1:2] == ["pins"] else -1
    print(f"pins drawn as metal: {n}, elements that stood there twice: {twice.value}"); sys.exit(n < 0)
