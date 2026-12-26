"""The package that a step runs on: how many parts, how fast they are, how they are used. Every number names where it comes from.

Rates are in GB/s, times in microseconds. What stands on the compute dies runs at `clock` GHz: 1 byte per cycle = 1 GB/s at 1 GHz.
"""
import json
import math
from collections import namedtuple
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CHANNELS, PORTS = 16, 8                     # flash channels that hold an expert together: a stack of 16 dies or two stacks of 8; every channel has dies of its own
                                            # (OCP HBF 0.7.0, section 4). Ports of an HBM4 stack (rtl/hbm: eight pseudo-channels a port)
PAGE = 4096                                 # bytes that a plane reads or programs at a time
PLANE = 192 * 342 * PAGE                    # bytes of a published plane (2607.10186, Table III)
DIE_GB = 32 * 2**30 / 1e9                   # most that a flash die may hold: 512 GiB in 16 dies (OCP HBF 0.7.0)
FIT = int((10.975 * 16 - 12) / 1.43)        # planes that fit on a flash die: die of 10.975 x 16 mm, 12 mm2 for the vertical connections, planes of 1.43 mm2
# TB/s that a stack can be read with for hours, by the number of its flash dies and the temperature at the hottest place of its flash: results/heat.json, rounded as in the
# documents. The specification promises data for 24 hours at 85 C only. At 105 C they have to be written again every 5 hours (converted with 1.04 eV; 0.03 % of the planes'
# time), and the maker of the flash has to confirm that. 8 dies need two UCIe modules in each of the four groups at the edge of the die; all eight in one half leave 0.88
HEAT = {(16, 85): 0.60, (12, 85): 0.83, (8, 85): 1.20, (16, 105): 0.90, (8, 105): 1.536}
HBM_USE = 0.95                              # share of HBM that may be filled (assumed)
HBM_RUN = "9375_slow"                       # HBM4 at 9,375 Mb/s, the slower of two published values for reads of one bank group

Shape = namedtuple("Shape", "tiles dies halves operand slices lists parts least")      # what the shapes of the work on the attention tiles depend on


def hbm_port():
    """GB/s of a port that only reads and that only writes: controller RTL with the HBM4 model."""
    d = json.loads((ROOT / "results/hbm_efficiency.json").read_text())[HBM_RUN]
    return float(d["read_only"]["read"]), float(d["write_only"]["write"])


def hbm_shares(use=0.97):
    """Part of HBM's time that attention gets while the ring takes the flash stream, for six settings of k_share, blocks of 4 KiB at random places:
    controller RTL (hbm_share.py). Beyond 224 it does not grow."""
    rows = json.loads((ROOT / "model/step/hbm_share.json").read_text())
    return tuple(round(r["attention"] / hbm_port()[0] / use, 3) for r in rows if r["k_share"] in (32, 64, 96, 128, 160, 224) and not r["k_seq"])


@lru_cache(None)
def heat(high, at=85):
    """What a stack of `high` flash dies bears for hours with `at` C at its hottest place: TB/s (0: more than its channels give), low and high end of what is likely
    (80 % of the random draws). Calculated by model/heat.py, nothing measured."""
    file = ROOT / "results/heat.json"
    if not file.exists():
        raise SystemExit("results/heat.json is missing: run model/heat.py")
    row = json.loads(file.read_text())["lasting_tbs"][f"{high} dies" + ", up to 105 C" * (at == 105)]
    if abs(HEAT[high, at] - row["middle"]) > 0.03:
        raise SystemExit(f"HEAT in model/step/package.py is out of date: {HEAT[high, at]} for {high} dies at {at} C, results/heat.json has {row['middle']}")
    return HEAT[high, at] * (HEAT[high, at] < row["peak"]), row["low"], row["high"]


# interposer: outlines in mm
RETICLE = (26.0, 33.0)                      # largest die (2611.35524)
HBF_WH = (10.975, 16.0)                     # edge towards the compute die, depth (OCP HBF 0.7.0)
HBM_WH = (11.0, 13.0)                       # assumed outline, as in 2510.15893
IO_EDGE = 11.0                              # mm kept free on each short side for I/O (assumed)
# reticles of 858 mm2 on offer, from when. Read only in excerpts of a search, the pages could not be opened:
# 5.5 in volume production: trendforce.com/news/2026/10/15, TSMC press release of 22 April 2026. 9.5 in 2027, with 12 stacks of memory: Tom's Hardware on TSMC's 2026 symposium
OFFERED = ((5.5, 2026), (9.5, 2027))


def placement(hbf, hbm, dies=(1, 2)):
    """Smallest arrangement with every stack on a compute-die edge, on as few dies as possible: dies, interposer mm2 without gaps. Two dies stand side by side at
    their 33 mm edges."""
    w, h = RETICLE
    for count, side, short in ((1, h, w), (2, 2 * w, h)):       # one die: 33 mm sides, two dies side by side: 52 mm sides
        found = []
        for along in range(hbf + 1) if count in dies else ():   # HBF on the long sides beside the HBM, the rest on the short sides
            ends = hbf - along
            if math.ceil(hbm / 2) * HBM_WH[0] + math.ceil(along / 2) * HBF_WH[0] <= side and math.ceil(ends / 2) * HBF_WH[0] <= short - IO_EDGE:
                depth = sum(HBF_WH[1] if along > i else HBM_WH[1] if hbm > i else 0.0 for i in (0, 1))
                found.append((side + min(ends, 2) * HBF_WH[1]) * (short + depth))
        if found:
            return count, min(found)
    return None, None


def in_rows(hbf, hbm):
    """Interposer mm2 if two dies stand together at their 26 mm edges and the stacks stand in two rows along the 66 mm sides; None if they are too many.
    Six stacks fill such a side completely, so with gaps between them a row stands out by a mm or two at each end."""
    w, h = RETICLE
    if math.ceil(hbf / 2) * HBF_WH[0] + math.ceil(hbm / 2) * HBM_WH[0] > 2 * h:
        return None
    return 2 * h * (w + 2 * HBF_WH[1])


def offer(mm2):
    """An interposer in reticles, and since when or from when the size it needs is on offer."""
    size = mm2 / (RETICLE[0] * RETICLE[1])
    return round(size, 1), next((year for most, year in OFFERED if size <= most), None)


@lru_cache(None)
def areas():
    """mm2 on a compute die as drawn (flow/plan/npu_die.json): a flash stack, an HBM stack, an attention tile, the second expert tile of a flash stack, everything
    else, and all blocks together. The rest of the drawn die is taken by wires and by the edges, so more than that sum has no place."""
    plan = json.loads((ROOT / "flow/plan/npu_die.json").read_text())
    mm2 = lambda part, *names: sum(b["w"] * b["h"] for b in plan[part] if b["name"].startswith(names))
    flash, hbm = mm2("blocks", "strip", "UCIe module", "activation store") / 2, mm2("blocks", "HBM", "mesh port") / 4
    tile, second, every = mm2("blocks", "attention tile") / 64, CHANNELS * mm2("strip", "FP4 tile B", "B ", "edge B"), mm2("blocks", "")
    return dict(flash=flash, hbm=hbm, tile=tile, second=second, rest=every - 2 * flash - 4 * hbm - 64 * tile, every=every)


@dataclass(frozen=True)
class Package:
    # parts
    flash: int = 4                          # HBF stacks
    hbm: int = 8                            # HBM4 stacks
    dies: int = 2                           # compute dies
    tiles: int = 64                         # attention tiles per die, each 128 rows of 64 FP8 multipliers: as many as the floor plan has room for
    lanes: int = 384                        # FP32 lanes per die: 8 vector tiles of 3 clusters with 16 lanes
    fp4: int = 2                            # expert tiles per flash channel, each takes 256 bytes per cycle
    clock: float = 1.0                      # GHz of the compute dies
    # flash
    high: int = 16                          # flash dies in a stack, one per channel
    planes: int = 128                       # per channel
    tr: float = 2.0                         # us to read a page into the plane's buffer
    link: float = 192.0                     # GB/s of a channel: 64 lanes at 32 GT/s, 75 % payload
    cool: float = 0.0                       # TB/s per stack that heat allows for hours, 0: no limit. It holds for the mean over every layer of experts: a stack
                                            # evens out bursts of some ms, but not a whole step at full speed with a pause behind it
    block: int = 1024                       # pages of a NAND block (the base die is built with this)
    reads: float = 500e3                    # reads of a block before it is written again (the base die after a reset; published: 1 million, 2611.36929)
    program: float = 75.0                   # us to program a page (2607.10186)
    erase: float = 3000.0                   # us to erase a block (assumed)
    units: int = 64                         # pages of a channel that may be programmed at a time (hbf_wr_core, UN_LG = 6)
    erases: int = 16                        # planes of a channel that may erase at a time (hbf_csr, WRCFG after a reset)
    cycles: float = 100e3                   # writes that a block stands (2611.36929)
    plan: str = "pause"                     # when blocks are written again: "pause" while the flash has nothing to read, "spread" over the planes, "" never
    aside: int = 0                          # planes of a channel that a layer leaves out for these writes if they are spread, other planes in every layer
    pins: int = 0                           # experts per layer and stack that stay in HBM
    # HBM
    hbm_stack: float = 36.0                 # GB of an HBM4 stack: 12 dies of 24 Gbit; 16 dies hold 48
    port: tuple = field(default_factory=hbm_port)
    hbm_use: float = 0.97                   # share of these rates in mixed traffic: the lowest of the saturated runs (package_model.py --check)
    # ways
    bridge: float = 236.0                   # GB/s from die to die, each way: two UCIe modules, flits with 250 of 256 bytes used
    store: float = 64.0                     # GB/s of results that the network brings into a port
    row: int = 4                            # words of 256 bytes per cycle that the row of the network with the vector tiles carries into them
    latency: float = 0.8                    # us from the end of a record to the start of the next one: store, count, order, first operands (assumed)
    control: float = 60.0                   # us per step in which the control processors take the new tokens over and start the next step (hand count: 40 to 80)
    # attention tiles
    tile_use: float = 0.95                  # share of its cycles in which a tile has its operands while the ring runs (calculated with a model of the ports)
    operand: int = 64                       # bytes per cycle into a tile
    lists: int = 2                          # lists of keys that a tile follows at a time
    parts: int = 16                         # parts that a list may be cut into
    slices: int = 8                         # slices that the inputs of a matrix may be cut into
    least: float = 1.0                      # cycles that a tile needs for an output at least, however few inputs it has: what its result ports let through. 1: enough
                                            # ports for every product, as the plan needs them. The circuit has two ports of 64 rows, with room for two outputs: 75.5
                                            # (measured with 128 rows, tb/attn: 151 cycles from the last input of an output until its last sum has left)
    own: int = 8                            # matrices with at most this many beats per slice, or below 12e6 products, stand in both dies
    # order of the work
    waves: int = 4                          # waves of tokens that may be under way
    slots: int = 128                        # parts of experts (half an expert each) that the ring of a channel can hold at a time (weight_stage, PART_LG = 7)
    ring: float = 0.5                       # largest ring, as a share of what a layer reads from flash
    shares: tuple = field(default_factory=hbm_shares)                   # part of HBM's time that attention can count on while the ring fills: the best one is taken
    overlap: bool = False                   # True: all work between two layers overlaps, the rule of package_model.py
    faster: tuple = ()                      # (("tiles", 1.1), ...): resources that are made faster, to see what holds the step up

    @property
    def channels(self):
        return self.flash * self.high

    @property
    def groups(self):
        """Groups of 16 channels. An expert is cut over the channels of one of them."""
        return self.channels // CHANNELS

    @property
    def halves(self):
        return 2 * self.dies

    @property
    def shape(self):
        return Shape(self.tiles, self.dies, self.halves, self.operand, self.slices, self.lists, self.parts, self.least)

    @property
    def channel(self):
        """GB/s of a flash channel: link, planes, the 256 bytes per cycle at which the compute die takes it in."""
        return min(self.link, (self.planes - self.aside) * PAGE / self.tr / 1e3, 256 * self.clock)

    @property
    def flash_gb(self):
        """GB of all flash stacks: planes of the published size, without spare blocks."""
        return self.channels * min(DIE_GB, self.planes * PLANE / 1e9)

    @property
    def planes_fit(self):
        """Whether so many planes of the published size have a place on a flash die."""
        return self.planes <= FIT

    @property
    def hbm_gb(self):
        return self.hbm * self.hbm_stack * HBM_USE * self.speed("room")

    @property
    def fp8(self):
        """PFLOPS of the attention tiles, at their peak."""
        return self.dies * self.tiles * 128 * 64 * 2 * self.clock / 1e6

    @property
    def die_use(self):
        """Area of the blocks on the fuller compute die as a share of what the drawn die holds: above 1 they have no place."""
        a = areas()
        need = math.ceil(self.flash / self.dies) * self.high / CHANNELS * (a["flash"] - a["second"] * (self.fp4 < 2)) + math.ceil(self.hbm / self.dies) * a["hbm"]
        return (need + self.tiles * a["tile"] + a["rest"]) / a["every"]

    @property
    def most_tiles(self):
        """The largest number of attention tiles per die that has a place, in whole rows of both halves (16 tiles)."""
        a = areas()
        return max(0, int((1.0005 - replace(self, tiles=0).die_use) * a["every"] / a["tile"]) // 16 * 16)

    def speed(self, name):
        return dict(self.faster).get(name, 1.0)
