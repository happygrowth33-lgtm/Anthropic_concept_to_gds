"""Where a weight stands in the image, and how a page of 4,096 bytes becomes 4,608 bytes of cells.

Place (tools/soc/soc_ref.py put_flash, tools/soc/mktable.py experts(), tb/m4.py pack_groups):
  an expert lies on one stack, spread over its `nch` channels; a channel has four lanes, page = 4 * page of the lane + lane; on a lane: layer, expert, gate+up,
  down, each part filled up to whole pages with zeros.
Window: one flash channel with its own page numbers from 0 on. It holds `per_window` layers of the experts of one stack. Pages lie in the file one behind the
  other; page p of a window is at offset + 4608 * p.
Cells (rtl/hbf/hbf_scr.sv, rtl/hbf_ecc/bch_code_pkg.sv): plane = p mod 2^pl_lg, page of the block = the next blk_lg bits. 64 words per page; a word is 72 bytes,
  cell i = bit i mod 8 of byte i div 8: 512 scrambled data bits, 60 check bits, parity, three markers (0).

Three versions of the cells: plain() calls the models of the repository word by word, Numpy does the same with tables, Fast is fast.c.
"""
import ctypes
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

import fp4
from repo import BCH, M4, VEC, WR

DATA, RAW = 4096, 4608
LABEL = b"KV260 GLM window"                             # 16 bytes at the start of the page that closes a window


class Layout:
    """All sizes that decide where a byte goes. layers: numbers of the expert layers in the order of the image."""

    def __init__(self, hidden, width, experts, layers, nch=1, stacks=1, per_window=1, pl_lg=4, blk_lg=10, lb_lg=6, stride="packed"):
        per = 16
        if min(nch, stacks, per_window) < 1 or lb_lg < 0:
            raise ValueError(f"{nch} channels, {stacks} stacks, {per_window} layers per window, {lb_lg} bits of blocks")
        # the conditions of mktable.py experts()
        if hidden % (8 * per) or width % (8 * per) or width % (16 * nch) or hidden % (32 * nch):
            raise ValueError(f"experts of {hidden} x {width} do not fill whole groups on {nch} channels")
        if experts % stacks or not layers or len(set(layers)) != len(layers):
            raise ValueError(f"{experts} experts on {stacks} stacks, layers {layers}")
        if not (1 <= pl_lg <= 8 and 2 <= blk_lg <= 10):
            raise ValueError("the scrambler knows 8 bits of planes and 10 bits of pages")
        self.hidden, self.width, self.experts, self.layers, self.nch, self.stacks, self.per_window = hidden, width, experts, list(layers), nch, stacks, per_window
        self.pl_lg, self.blk_lg, self.lb_lg, self.stride_mode = pl_lg, blk_lg, lb_lg, stride
        self.inputs = (hidden, width)
        self.grps = (width // (16 * nch), hidden // (32 * nch))
        self.units = (hidden // 128, width // 128)
        self.beats = tuple(g * u * 9 for g, u in zip(self.grps, self.units))
        self.lane_pages = tuple(-(-b // 64) for b in self.beats)
        self.pages = 4 * sum(self.lane_pages)           # of one expert on one channel
        self.per_stack = experts // stacks
        self.capacity = 1 << pl_lg + blk_lg + lb_lg
        full = per_window * self.per_stack * self.pages
        if full + 1 > self.capacity:
            raise ValueError(f"a window takes {full} pages and one for its label, a channel with {1 << pl_lg} planes has {self.capacity}")
        # 8 pages = 9 sectors of 4,096 bytes: windows begin at whole sectors
        self.stride = self.capacity if stride == "full" else -(-(full + 1) // 8) * 8
        self.windows = -(-len(self.layers) // per_window) * stacks * nch
        self.rows = [[self._rows(kind, c) for kind in (0, 1)] for c in range(nch)]
        self.size = self.windows * self.stride * RAW

    def _rows(self, kind, c):
        """Outputs of this part on channel c (soc_ref.expert_rows), as rows of the matrix; part 0 is gate above up."""
        r = np.concatenate([np.arange(32) + 32 * (g * self.nch + c) for g in range(self.grps[kind])])
        if kind == 0:
            m, i = VEC.gate_up_rows(self.width)
            r = (m * self.width + i)[r]
        return r.astype(np.int32)

    def window(self, layer, expert, channel=0):
        """(window, first page of the expert in it)"""
        i = self.layers.index(layer)
        w = ((i // self.per_window) * self.stacks + expert // self.per_stack) * self.nch + channel
        return w, (i % self.per_window * self.per_stack + expert % self.per_stack) * self.pages

    def window_info(self, w):
        w, c = divmod(w, self.nch)
        g, st = divmod(w, self.stacks)
        layers = self.layers[g * self.per_window:(g + 1) * self.per_window]
        return dict(window=(w * self.nch + c), channel=c, stack=st, layers=layers, experts=[st * self.per_stack, (st + 1) * self.per_stack - 1],
                    pages=len(layers) * self.per_stack * self.pages)

    def offset(self, window, page=0):
        return (window * self.stride + page) * RAW

    # ------------------------------------------------------------ one expert
    def lay_plain(self, gu, down, channel):
        """As put_flash does it, with its own functions. gu, down: (packed codes, scales) by rows, gu = gate above up."""
        lanes, W = [], self.width
        for kind, (b, s) in enumerate((gu, down)):
            c = fp4.unpack(b)
            if kind == 0:
                c, s = (np.stack([x for x in VEC.join_gate_up(y[:W], y[W:])]) for y in (c, s))
            rows = np.concatenate([np.arange(32) + 32 * (g * self.nch + channel) for g in range(self.grps[kind])])
            lanes.append(M4.to_pages(M4.pack_groups(c[rows], s[rows])))
        return np.concatenate(lanes, 1).reshape(4, -1, DATA).transpose(1, 0, 2).reshape(-1, DATA)

    def unlay(self, pages):
        """The way back, for all channels together: pages[channel] -> ((codes, scales) of gate above up, the same of down), and whether the filling is zero."""
        out, clean = [], True
        for kind in (0, 1):
            n, g, u, first = 32 * self.grps[kind] * self.nch, self.grps[kind], self.units[kind], sum(self.lane_pages[:kind])
            codes, scales = np.empty((n, self.inputs[kind] // 2), np.uint8), np.empty((n, self.inputs[kind] // 16), np.uint8)
            for c, p in enumerate(pages):
                b = p.reshape(-1, 4, DATA)[first:first + self.lane_pages[kind]].transpose(1, 0, 2).reshape(4, -1, 64)
                clean &= not b[:, self.beats[kind]:].any()
                x = b[:, :self.beats[kind]].reshape(4, g, u, 9, 64)                     # lane, group, unit, beat
                r = self.rows[c][kind].reshape(g, 4, 8)
                scales[r] = x[:, :, :, 0].reshape(4, g, u, 8, 8).transpose(1, 0, 4, 2, 3).reshape(g, 4, 8, -1)
                codes[r] = x[:, :, :, 1:].reshape(4, g, u, 8, 8, 8).transpose(1, 0, 4, 2, 3, 5).reshape(g, 4, 8, -1)
            out.append((codes, scales))
        return out, clean

    def label(self, w, image):
        """The page behind the last expert of a window: a reader can see from it that it has the right window before it trusts a weight."""
        i = self.window_info(w)
        text = f"image={image} window={w} layers={','.join(map(str, i['layers']))} experts={i['experts'][0]}-{i['experts'][1]} stack={i['stack']} channel={i['channel']}"
        b = LABEL + w.to_bytes(4, "little") + i["layers"][0].to_bytes(4, "little") + bytes.fromhex(image)[:8]
        b = b.ljust(64, b"\0") + text.encode()
        return np.frombuffer(b.ljust(DATA, b"\0"), np.uint8).reshape(1, DATA)


def plain(data, page, pl_lg, blk_lg):
    """Cells of pages by the models of the repository: WR.scramble, BCH.encode."""
    out = np.empty((len(data), 64, 72), np.uint8)
    for i, d in enumerate(data):
        p = page + i
        pat = np.packbits(WR.scramble(p >> pl_lg & (1 << blk_lg) - 1, p & (1 << pl_lg) - 1, np.arange(64)), axis=1, bitorder="little")
        for b in range(64):
            v = BCH.encode(int.from_bytes((d[64 * b:64 * b + 64] ^ pat[b]).tobytes(), "little"))
            out[i, b] = np.frombuffer(v.to_bytes(72, "little"), np.uint8)
    return out.reshape(-1, RAW)


def _columns():
    bit = lambda m: np.packbits((np.bitwise_count(WR.TAPS & np.uint32(m)) & 1).astype(np.uint8), bitorder="little")
    return np.stack([bit(1 << k) for k in range(24)]), np.packbits(WR.CONST, bitorder="little")


class Numpy:
    name = "numpy"

    def __init__(self, threads=1):
        self.col, self.con = _columns()
        self.tab = np.zeros((64, 256), np.uint64)       # byte v at place p -> check bits and parity
        for p in range(64):
            for v in range(1, 256):
                low = v & -v
                self.tab[p, v] = self.tab[p, v ^ low] ^ np.uint64(BCH.encode(low << 8 * p) >> 512) if v != low else np.uint64(BCH.encode(v << 8 * p) >> 512)
        self.beat = np.stack([self._pat(b) for b in range(64)]) ^ self.con

    def _pat(self, key):
        out = np.zeros(64, np.uint8)
        for k in range(24):
            if key >> k & 1:
                out ^= self.col[k]
        return out

    def _pats(self, n, page, pl_lg, blk_lg):
        return np.stack([self._pat((p >> pl_lg & (1 << blk_lg) - 1) << 14 | (p & (1 << pl_lg) - 1) << 6) for p in range(page, page + n)])[:, None] ^ self.beat

    def _check(self, d):
        r = np.zeros(d.shape[:-1], np.uint64)
        for p in range(64):
            r ^= self.tab[p][d[..., p]]
        return r

    def encode(self, data, page, pl_lg, blk_lg):
        out = np.empty((len(data), 64, 72), np.uint8)
        for a in range(0, len(data), 256):
            d = data[a:a + 256].reshape(-1, 64, 64)
            d = d ^ self._pats(len(d), page + a, pl_lg, blk_lg)
            out[a:a + 256, :, :64] = d
            out[a:a + 256, :, 64:] = self._check(d)[..., None].view(np.uint8)
        return out.reshape(-1, RAW)

    def split(self, raw, page, pl_lg, blk_lg):
        """(data without correction, numbers of the words that are no code words)"""
        out, bad = np.empty((len(raw), DATA), np.uint8), []
        for a in range(0, len(raw), 256):
            r = raw[a:a + 256].reshape(-1, 64, 72)
            d = r[..., :64]
            no = self._check(d)[..., None].view(np.uint8) != r[..., 64:]
            bad.append(np.flatnonzero(no.any(-1)) + 64 * a)
            out[a:a + 256] = (d ^ self._pats(len(r), page + a, pl_lg, blk_lg)).reshape(-1, DATA)
        return out, np.concatenate(bad) if bad else np.zeros(0, np.int64)

    def lay(self, layout, gu, down, channel):
        return layout.lay_plain(gu, down, channel)

    def quantise(self, w, k):
        return fp4.quantise(w, k)


def cache(folder=None):
    """A folder of the user for what is worked out once"""
    f = Path(folder or os.environ.get("IMAGE_CACHE") or Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "kv260_glm_image")
    f.mkdir(parents=True, exist_ok=True, mode=0o700)
    return f


def generator():
    """The polynomial of the code from tb/hbf_ecc/bch_ref.py; kept under the checksum of that file, since loading it takes seconds"""
    f = cache() / f"generator-{hashlib.sha256(BCH.path.read_bytes()).hexdigest()[:16]}"
    if not f.is_file():
        fd, tmp = tempfile.mkstemp(dir=f.parent)
        with open(fd, "w") as h:
            h.write(str(BCH.GEN))
        os.replace(tmp, f)
    return int(f.read_text())


def build(folder=None):
    """Compiles fast.c once; the library lies in a folder of the user, under the checksum of its source."""
    src = Path(__file__).with_name("fast.c")
    cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if not cc or sys.byteorder != "little":
        return None
    flags = ["-O3", "-std=c11", "-fPIC", "-shared"] + os.environ.get("IMAGE_CFLAGS", "").split()
    key = hashlib.sha256(src.read_bytes() + " ".join([cc, *flags, platform.machine()]).encode()).hexdigest()[:16]
    folder = cache(folder)
    lib = folder / f"fast-{key}.so"
    if not lib.is_file():
        fd, tmp = tempfile.mkstemp(dir=folder, suffix=".so")
        os.close(fd)
        r = subprocess.run([cc, *flags, str(src), "-o", tmp, "-lm"], capture_output=True, text=True)
        if r.returncode:
            os.unlink(tmp)
            raise RuntimeError(f"fast.c does not compile:\n{r.stderr}")
        os.replace(tmp, lib)
    return lib


class Fast:
    name = "c"

    def __init__(self, threads=1, lib=None):
        self.c = ctypes.CDLL(str(lib or build()))
        P, L, I = ctypes.c_void_p, ctypes.c_int64, ctypes.c_int
        self.c.img_init.argtypes, self.c.img_init.restype = [ctypes.c_uint64, P, P], None
        self.c.img_encode.argtypes, self.c.img_encode.restype = [P, P, L, L, I, I], None
        self.c.img_decode.argtypes, self.c.img_decode.restype = [P, P, L, L, I, I, P, L], L
        self.c.img_lay.argtypes, self.c.img_lay.restype = [P, L, P, P, L, P, L], None
        self.c.img_quantise.argtypes, self.c.img_quantise.restype = [P, P, P, L, P, P, P, P], I
        cols, con = _columns()
        self.c.img_init(generator(), cols.ctypes.data, con.ctypes.data)
        self.threads, self.pool = threads, None
        if threads > 1:
            from concurrent.futures import ThreadPoolExecutor
            self.pool = ThreadPoolExecutor(threads)

    def _each(self, n, work):
        """work(first, last) on pieces of 0 .. n - 1; the C code does not hold Python's lock"""
        if not self.pool:
            return [work(0, n)]
        step = -(-n // self.threads)
        return list(self.pool.map(lambda a: work(a, min(n, a + step)), range(0, n, step)))

    def encode(self, data, page, pl_lg, blk_lg):
        data = np.ascontiguousarray(data, np.uint8)
        out = np.empty((len(data), RAW), np.uint8)
        self._each(len(data), lambda a, b: self.c.img_encode(out[a:].ctypes.data, data[a:].ctypes.data, b - a, page + a, pl_lg, blk_lg))
        return out

    def split(self, raw, page, pl_lg, blk_lg):
        raw = np.ascontiguousarray(raw, np.uint8)
        out = np.empty((len(raw), DATA), np.uint8)

        def work(a, b):
            bad = np.empty((b - a) * 64, np.int64)
            n = self.c.img_decode(out[a:].ctypes.data, raw[a:].ctypes.data, b - a, page + a, pl_lg, blk_lg, bad.ctypes.data, len(bad))
            return bad[:n] + 64 * a
        return out, np.concatenate(self._each(len(raw), work)) if len(raw) else np.zeros(0, np.int64)

    def lay(self, layout, gu, down, channel):
        out = np.zeros((layout.pages, DATA), np.uint8)
        for kind, (b, s) in enumerate((gu, down)):
            b, s = np.ascontiguousarray(b, np.uint8), np.ascontiguousarray(s, np.uint8)
            n = 2 * layout.width if kind == 0 else layout.hidden
            if b.shape != (n, layout.inputs[kind] // 2) or s.shape != (n, layout.inputs[kind] // 16):
                raise ValueError(f"part {kind}: codes {b.shape}, scales {s.shape}")
            self.c.img_lay(out.ctypes.data, sum(layout.lane_pages[:kind]), b.ctypes.data, s.ctypes.data, layout.inputs[kind],
                           layout.rows[channel][kind].ctypes.data, layout.grps[kind])
        return out

    def quantise(self, w, k):
        w = np.ascontiguousarray(w, np.float64) * 2.0 ** (k + 9)
        codes, scales = np.empty((*w.shape[:-1], w.shape[-1] // 2), np.uint8), np.empty((*w.shape[:-1], w.shape[-1] // 16), np.uint8)
        e4, (over, lost, small) = fp4.E4M3_INT.astype(np.float64), np.zeros((3, 1), np.int64)
        if self.c.img_quantise(codes.ctypes.data, scales.ctypes.data, w.ctypes.data, scales.size, e4.ctypes.data, over.ctypes.data, lost.ctypes.data,
                                small.ctypes.data):
            raise fp4.Range("a weight is not a finite number")
        return codes, scales, dict(over=int(over[0]), lost=int(lost[0]), small=int(small[0]))


def engine(name="auto", threads=1):
    if name in ("auto", "c"):
        lib = build()
        if lib:
            return Fast(threads, lib)
        if name == "c":
            raise RuntimeError("no C compiler")
    return Numpy()


def read_page_words(raw, data, bad, page, pl_lg, blk_lg):
    """What our decoder makes of the words that are no code words (tb/hbf_ecc/bch_ref.py decode). Puts corrected data into `data`; returns
    [(page in the window, word, cells corrected, "ok" / "lost" / "erased")]. A lost word keeps the data as read, as the status says they are not valid."""
    out, at = [], raw.reshape(-1, 72)
    for n in bad:
        d, ncorr, uecc, erased = BCH.decode(int.from_bytes(at[n].tobytes(), "little"))
        i, b = divmod(int(n), 64)
        p = page + i
        if not uecc and not erased:
            pat = np.packbits(WR.scramble(p >> pl_lg & (1 << blk_lg) - 1, p & (1 << pl_lg) - 1, np.array([b])), axis=1, bitorder="little")[0]
            data[i, 64 * b:64 * b + 64] = np.frombuffer(d.to_bytes(64, "little"), np.uint8) ^ pat
        out.append((p, b, ncorr, "lost" if uecc else "erased" if erased else "ok"))
    return out


def decode_plain(raw, page, pl_lg, blk_lg):
    """The whole read path by the models of the repository alone, every word through BCH.decode."""
    data = np.empty((len(raw), DATA), np.uint8)
    notes = read_page_words(raw, data, np.arange(len(raw) * 64), page, pl_lg, blk_lg)
    return data, notes
