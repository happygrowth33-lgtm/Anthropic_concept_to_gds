#!/usr/bin/env python3
"""Packs the routed experts of a GLM-5.3-Flash checkpoint into an image of flash pages in our format.

  mkimage.py scan CHECKPOINT                     which k (power of two in front of the scales) the checkpoint needs
  mkimage.py make CHECKPOINT IMAGE [options]     writes IMAGE, IMAGE.journal (what is done; the same command again goes on from there) and IMAGE.json

It works expert by expert with the files that are there; an expert whose files are missing is left for a later run. At the end it says which files of the
checkpoint are no longer needed. Nothing is written before every tensor name is understood (glm_names.py)."""
import argparse
import fcntl
import hashlib
import json
import os
import resource
import stat
import sys
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np

import fp4
import glm_names
import pages
import st_read

VERSION = 2                                             # of journal and manifest
CODE = "BCH over GF(2^10), x^10+x^3+1, t = 6 on 64 bytes; word = 512 data, 60 check, 1 parity, 3 marker cells (rtl/hbf_ecc/bch_code_pkg.sv)"
SCRAMBLER = "hbf_scr of {page of the block, plane, word} (rtl/hbf/hbf_scr.sv)"


COUNTERS = ("over", "lost", "small")                     # scales that were cut, became zero, were rounded below 2^-6 (fp4.py)


class Stop(Exception):
    """A reason not to go on, for the person at the keyboard."""


def sha(*arrays):
    h = hashlib.sha256()
    for a in arrays:
        h.update(a)
    return h.hexdigest()


def peak():
    """Most memory this process had at one time, in MB. (ru_maxrss also counts the process that started this one.)"""
    try:
        return int(Path("/proc/self/status").read_text().split("VmHWM:")[1].split()[0]) // 1024
    except (OSError, IndexError):
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024


def numbers(text):
    """'3-5,9' -> [3, 4, 5, 9]"""
    out = []
    for p in text.split(","):
        a, _, b = p.partition("-")
        out += range(int(a), int(b or a) + 1)
    return out


# ------------------------------------------------------------------------------------------------ weights from the checkpoint
class Source:
    """Routed experts of a checkpoint in our number format."""

    def __init__(self, m, k=None, mode="round", eng=None):
        self.m, self.ck, self.k, self.mode, self.eng = m, m.ck, k, mode, eng or pages.Numpy()
        c = m.model.c
        self.hidden, self.width = c.hidden_size, c.moe_intermediate_size

    def here(self, layer, expert):
        """True: all tensors can be read. False: a file is not there."""
        n = self.m.expert_names(layer, expert)
        return n is not None and all(self.ck.entry(x) for x in n)

    def build(self, layer, expert):
        if layer in self.m.fused:
            return "fused"
        b = {self.m.builds.get((layer, expert, k)) for k in glm_names.MATRICES}
        if len(b) != 1 or None in b:
            raise Stop(f"layer {layer} expert {expert}: number formats {b}")
        return b.pop()

    def raw(self, layer, expert, matrix):
        """(packed codes, scales, global scale) of the published 4-bit build"""
        p = self.m.experts[layer, expert, matrix]
        g = self.ck.read(p["weight_global_scale"])
        s = self.ck.read(p["weight_scale"])
        return self.ck.read(p["weight_packed"]), s, fp4.check_nvfp4(s, g, p["weight_global_scale"])

    def floats(self, layer, expert, matrix, a, b):
        """rows a..b-1 as exact floats: float32, or float64 for the FP8 release"""
        if layer in self.m.fused:
            name = self.m.fused[layer]["down" if matrix == "down" else "gate_up"]
            off = self.width if matrix == "up" else 0
            return st_read.to_float(self.ck.read(name, expert, (off + a, off + b)), self.ck.entry(name).dtype)
        p = self.m.experts[layer, expert, matrix]
        w = st_read.to_float(self.ck.read(p["weight"], (a, b)), self.ck.entry(p["weight"]).dtype)
        if "weight_scale_inv" in p:
            w = w * fp4.block_scales(self.ck.read(p["weight_scale_inv"]), b - a, w.shape[1], a)
        return w

    def expert(self, layer, expert):
        """((codes, scales) of gate above up, the same of down, {factor, over, lost, small}), see fp4.py"""
        W, D, build = self.width, self.hidden, self.build(layer, expert)
        out = [(np.empty((n, i // 2), np.uint8), np.empty((n, i // 16), np.uint8)) for n, i in ((2 * W, D), (D, W))]
        info = dict(factor=[], over=0, lost=0, small=0)
        for matrix, part, first, rows in (("gate", 0, 0, W), ("up", 0, W, W), ("down", 1, 0, D)):
            codes, scales = (x[first:first + rows] for x in out[part])
            if build == "nvfp4":
                c, s, g = self.raw(layer, expert, matrix)
                codes[:] = c
                scales[:], f, n = fp4.convert(s, g, self.k[part], self.mode == "factor" and matrix != "gate")
                info["factor"].append(f)
                info |= {x: info[x] + n[x] for x in n}
            else:
                for a in range(0, rows, 128):
                    b = min(rows, a + 128)
                    codes[a:b], scales[a:b], n = self.eng.quantise(self.floats(layer, expert, matrix, a, b), self.k[part])
                    info |= {x: info[x] + n[x] for x in n}
                info["factor"].append(1.0)
        return *out, info

    def scan(self, layers, say=print):
        """Largest k of both parts with which no scale goes above 448, from the experts that are here. For the 4-bit and the FP8 build only the scales are
        read, for 16-bit weights everything. Returns (k of gate and up, k of down, all experts seen)."""
        big, seen, all_ = [0.0, 0.0], 0, True                           # largest scale that would be needed, without k
        low = [np.inf, np.inf]
        for l in layers:
            for e in range(self.m.model.c.n_routed_experts):
                if not self.here(l, e):
                    all_ = False
                    continue
                seen += 1
                build = self.build(l, e)
                for matrix in glm_names.MATRICES:
                    part = matrix == "down"
                    if build == "nvfp4":
                        p = self.m.experts[l, e, matrix]
                        s = self.ck.read(p["weight_scale"])
                        g = fp4.check_nvfp4(s, self.ck.read(p["weight_global_scale"]), p["weight_global_scale"])
                        top = fp4.E4M3_INT[s.max()] / 512 / g
                        low[part] = min(low[part], fp4.E4M3_INT[max(1, s.min())] / 512 / g)
                    elif build == "fp8":
                        inv = self.ck.read(self.m.experts[l, e, matrix]["weight_scale_inv"])
                        if not (np.isfinite(inv).all() and (inv >= 0).all()):
                            raise Stop(f"layer {l} expert {e} {matrix}: weight_scale_inv")
                        top = float(inv.max()) * 448 / 6                # a bound: no weight of a block is larger than 448 times its scale
                    else:
                        rows = self.hidden if part else self.width
                        top = max(float(np.abs(self.floats(l, e, matrix, a, min(rows, a + 128))).max()) for a in range(0, rows, 128)) / 6
                    big[part] = max(big[part], top)
        if not seen:
            raise Stop("no expert of these layers is complete in the files that are here")
        k = [int(np.floor(np.log2(448 / b))) if b > 0 else 0 for b in big]
        for name, b, a, q in zip(("gate and up", "down"), big, low, k):
            say(f"{name}: largest scale {b:.6g}{'' if a == np.inf else f', smallest {a:.3g}'}; k = {q} makes them {b * 2.0**q:.1f}"
                f"{'' if a == np.inf else f' and {a * 2.0**q:.3g}'} (E4M3 goes to 448; below 0.0156 it has fewer than 4 bits)")
        say(f"{seen} experts seen{'' if all_ else '; OTHERS ARE NOT HERE: with files still to come take k one or two smaller, a group that is cut stops the run'}")
        return *k, all_


# ------------------------------------------------------------------------------------------------ errors on purpose
def plan_flips(specs):
    """'window:page:word:n' or 'window:page:word:n:seed' -> {(window, page): [(word, [cells])]}. n different cells among the 573 that the code covers."""
    out = {}
    for s in specs:
        f = [int(x) for x in s.split(":")]
        if len(f) not in (4, 5) or not (0 <= f[2] < 64 and 1 <= f[3] <= 573):
            raise Stop(f"--flip {s}: window:page:word:number[:seed]")
        w, p, b, n = f[:4]
        cells = sorted(int(x) for x in np.random.default_rng([w, p, b, n, *f[4:]]).choice(573, n, replace=False))
        if any(x[0] == b for x in out.get((w, p), [])):
            raise Stop(f"--flip {s}: this word stands twice")
        out.setdefault((w, p), []).append((b, cells))
    return out


def flip(raw, first, window, plan):
    """Changes the cells of pages first .. in place; returns what was done."""
    done = []
    for (w, p), words in plan.items():
        if w == window and first <= p < first + len(raw):
            for b, cells in words:
                for c in cells:
                    raw[p - first, 72 * b + c // 8] ^= 1 << c % 8
                done.append(dict(window=w, page=p, word=b, cells=cells))
    return done


# ------------------------------------------------------------------------------------------------ what is done
class Journal:
    """One JSON object per line: first the configuration, then events. A line is written only after the data it speaks of are on the disk."""

    def __init__(self, path, config):
        self.path, self.events, self.waiting, old = Path(path), [], [], None
        self.f = open(self.path, "ab")
        try:
            fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)      # goes with the process, also if that is killed
            self.fresh = self.load(config)
        except BlockingIOError:
            self.close()
            raise Stop(f"another run is working on this image ({path} is locked)") from None
        except BaseException:
            self.close()
            raise
        if self.fresh:
            self.put([config])

    def load(self, config):
        """Reads what is there; True: nothing yet"""
        raw, old = self.path.read_bytes(), None
        if raw:
            good = raw[:raw.rfind(b"\n") + 1]                   # a line without its end was cut short: its data count as not written
            lines = good.splitlines()
            if lines:
                old = json.loads(lines[0])
                if old != config:
                    d = sorted(k for k in {*old, *config} if old.get(k) != config.get(k))
                    raise Stop(f"{self.path} belongs to another image; different: {', '.join(d)}. Use the same options, or another name for the image")
                self.events = [json.loads(x) for x in lines[1:]]
            if len(good) != len(raw):
                with open(self.path, "r+b") as f:
                    f.truncate(len(good))
        return old is None

    def close(self):
        self.f.close()

    def put(self, events):
        self.f.write(b"".join(json.dumps(e, separators=(",", ":")).encode() + b"\n" for e in events))
        self.f.flush()
        os.fsync(self.f.fileno())

    def add(self, e):
        self.events.append(e)
        self.waiting.append(e)

    def flush(self, fd):
        if self.waiting:
            os.fdatasync(fd)
            self.put(self.waiting)
            self.waiting = []

    def of(self, kind):
        return [e for e in self.events if e["event"] == kind]

    def files(self, kind):
        """{file: last event of this kind}"""
        return {e["file"]: e for e in self.of(kind)}


def write_at(fd, data, offset):
    view, at = memoryview(data).cast("B"), 0
    while at < len(view):
        at += os.pwrite(fd, view[at:at + (1 << 26)], offset + at)


def read_at(fd, offset, n):
    """n pages of cells"""
    out = np.empty((n, pages.RAW), np.uint8)
    view, at = memoryview(out).cast("B"), 0
    while at < len(view):
        k = os.preadv(fd, [view[at:]], offset + at)
        if k <= 0:
            raise Stop(f"the image ends at byte {offset + at}")
        at += k
    return out


def layout_of(c):
    """Layout from a configuration, as it stands in journal and manifest"""
    l = c["layout"]
    return pages.Layout(l["hidden"], l["width"], l["experts"], l["layers"], l["channels"], l["stacks"], l["layers_per_window"], l["plane_bits"],
                        l["page_bits"], l["block_bits"], l["stride"])


def configure(m, a, k, build):
    c = m.model.c
    layers = numbers(a.layers) if a.layers else m.model.expert_layers
    no = [l for l in layers if l not in m.model.expert_layers and l not in m.model.mtp]
    if no:
        raise Stop(f"layers {no} have no routed experts")
    lay = pages.Layout(c.hidden_size, c.moe_intermediate_size, c.n_routed_experts, layers, a.channels, a.stacks, a.layers_per_window, a.plane_bits, a.page_bits,
                       a.block_bits, a.stride)
    names = [f"{n} {m.ck.file_of(n)}" for n in sorted(m.ck.names())]
    config = dict(format=VERSION, model=a.model, tensors_and_files_sha256=hashlib.sha256("\n".join(names).encode()).hexdigest(),
                  layout=dict(hidden=lay.hidden, width=lay.width, experts=lay.experts, layers=lay.layers, channels=lay.nch, stacks=lay.stacks,
                              layers_per_window=lay.per_window, plane_bits=lay.pl_lg, page_bits=lay.blk_lg, block_bits=lay.lb_lg, stride=lay.stride_mode),
                  numbers=dict(weights="fp4_16: E2M1 codes, one E4M3 scale per 16 along the input; weight = code * scale * 2^-k * factor", cfg_s32=0,
                               k=dict(gate_up=k[0], down=k[1]), source=build, global_scale=a.scale if build == "nvfp4" else "none"),
                  cells=dict(code=CODE, scrambler=SCRAMBLER, data_bytes=pages.DATA, raw_bytes=pages.RAW), flips=sorted(a.flip))
    config["image"] = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()[:16]
    return config, lay


def manifest(config, lay, j, m):
    """Everything about the image in one dictionary."""
    ex = sorted(j.of("expert"), key=lambda e: (lay.layers.index(e["layer"]), e["expert"]))
    wins = {e["window"]: e for e in j.of("window")}
    rows = []
    for e in ex:
        w, p = lay.window(e["layer"], e["expert"])
        rows.append(dict(layer=e["layer"], expert=e["expert"], window=w, page=p, pages=lay.pages, offset=[lay.offset(w + c, p) for c in range(lay.nch)],
                         data_sha256=e["data"], raw_sha256=e["raw"], factor=e["factor"], over=e["over"], lost=e["lost"], small=e["small"]))
    n = len(rows) * lay.pages * lay.nch
    rest = {}
    for name, o in m.objects.items():
        if o.kind in ("expert", "expert_fused") and o.param != "input_global_scale":
            if o.layer in lay.layers:
                continue
            kind = "experts of other layers"
        else:
            kind = o.kind if o.kind != "expert" else "input_global_scale"
        t, r = m.ck.entry(name), rest.setdefault(kind, dict(tensors=0, bytes=0))
        r["tensors"], r["bytes"] = r["tensors"] + 1, r["bytes"] + (t.nbytes if t else 0)
    out = dict(config)
    out["complete"] = len(wins) == lay.windows
    out["totals"] = dict(experts=len(rows), experts_wanted=len(lay.layers) * lay.experts, windows=lay.windows, pages_of_an_expert_per_channel=lay.pages,
                         lane_pages_of_its_parts=list(lay.lane_pages), data_pages=n, data_bytes=n * pages.DATA, raw_bytes=n * pages.RAW, file_bytes=lay.size,
                         **{f"scales_{x}": sum(e[x] for e in ex) for x in COUNTERS},
                         window_stride_pages=lay.stride, pages_a_channel_can_address=lay.capacity)
    out["windows"] = [dict(lay.window_info(w), offset=lay.offset(w), label_page=lay.window_info(w)["pages"], complete=w in wins,
                           **({"label_raw_sha256": wins[w]["raw"]} if w in wins else {})) for w in range(lay.windows)]
    out["experts"] = rows
    out["planted"] = [x for e in j.events for x in e.get("planted", [])]
    out["sources"] = [{k: v for k, v in e.items() if k != "event"} for e in j.files("source").values()]
    out["not_in_image"] = rest
    out["rest"] = [{k: v for k, v in e.items() if k != "event"} for e in j.files("rest").values()]
    return out


def write_json(path, d):
    tmp = Path(f"{path}.part")
    long = ("experts", "windows")
    with open(tmp, "w") as f:                                   # one line per expert and window
        f.write("{\n" + ",\n".join(f' "{k}": ' + ("[\n  " + ",\n  ".join(json.dumps(x) for x in v) + "\n ]" if k in long and v else json.dumps(v))
                                    for k, v in d.items()) + "\n}\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def rest_names(m, lay):
    """What --rest copies: everything but the routed experts, and the draft layer whole if the image does not hold its experts."""
    draft = [n for n, o in m.objects.items() if o.kind in ("expert", "expert_fused") and o.param != "input_global_scale" and o.layer in m.model.mtp
             and o.layer not in lay.layers]
    return m.others() + draft


def cold(fd):
    """What is read next comes from the disk, not from the memory of the system."""
    os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)


def rest_of(m, lay):
    """{source file that is here: its tensors for --rest, in the order of the file}"""
    out = {}
    for n in rest_names(m, lay):
        if n in m.ck.where:
            out.setdefault(m.ck.where[n], []).append(n)
    return {f: sorted(x, key=lambda n: m.ck.files[f].tensors[n].begin) for f, x in out.items()}


def same_heads(f, g, names):
    return set(g.tensors) == set(names) and all((f.tensors[n].dtype, f.tensors[n].shape) == (g.tensors[n].dtype, g.tensors[n].shape) for n in names)


def check_folders(m, a, rest, j):
    """Everything that could make --rest or --delete-done hurt the checkpoint, before anything is written. j: {file: event} of the copies made so far."""
    if a.delete_done:
        links = [n for n in m.ck.files if (m.ck.folder / n).is_symlink() or (m.ck.folder / n).stat().st_nlink > 1]
        if links:
            raise Stop(f"--delete-done: {len(links)} files of {m.ck.folder} are links, the first is {links[0]}; to delete them frees no room. Use a folder with the files "
                       "themselves, or delete by hand")
    if not a.rest:
        return
    folder = Path(a.rest)
    if folder.exists() and not folder.is_dir():
        raise Stop(f"--rest {folder} is no folder")
    folder.mkdir(parents=True, exist_ok=True)
    own = {m.ck.folder.resolve()} | {(m.ck.folder / n).resolve().parent for n in m.ck.files}
    if folder.resolve() in own or any(os.path.samefile(folder, x) for x in own):
        raise Stop(f"--rest {folder} is the folder of the checkpoint: the copies would take the place of its files. Give another folder")
    for n in set(j) | set(rest):
        to = folder / n
        if to.is_symlink() or to.exists() and not to.is_file():
            raise Stop(f"{to} is a link or no file: not touched")
        if not to.exists():
            if n in j and n not in m.ck.files:
                raise Stop(f"the copy {to} was made and is not there, and {m.ck.folder / n} is not here either")
        elif n in j:
            if to.stat().st_size != j[n]["file_bytes"]:
                raise Stop(f"{to} is not the copy that was made: not touched. Take it away and it will be made again")
        else:                                                   # a copy made just before a stop, or something of somebody else
            g = st_read.File(to)
            g.close()
            if not same_heads(m.ck.files[n], g, rest[n]):
                raise Stop(f"{to} is there and is no copy from this checkpoint: not touched")
    c, d = m.ck.folder / "config.json", folder / "config.json"
    if c.is_file() and d.exists() and d.read_bytes() != c.read_bytes():
        raise Stop(f"{d} is there and is another one: not touched")


def copy_rest(m, file, here, folder):
    """These tensors of one source file, unchanged, in a file of the same name. Never writes over a file that is there."""
    f = m.ck.files[file]

    def pieces(e):
        for a in range(0, e.nbytes, 1 << 23):
            b = np.empty(min(1 << 23, e.nbytes - a), np.uint8)
            f.raw(e.begin + a, b)
            yield b
    if not (folder / file).exists():
        st_read.write(folder / file, {n: (f.tensors[n].dtype, f.tensors[n].shape, pieces(f.tensors[n])) for n in here}, f.metadata)
    g = st_read.File(folder / file)
    try:
        cold(g.fd)
        if not same_heads(f, g, here):
            raise Stop(f"{folder / file} is no copy from this checkpoint")
        for n in here:                                          # read back before anybody deletes the source
            a = [hashlib.sha256(), hashlib.sha256()]
            for h, x in zip(a, (f, g)):
                e = x.tensors[n]
                for p in range(0, e.nbytes, 1 << 23):
                    b = np.empty(min(1 << 23, e.nbytes - p), np.uint8)
                    x.raw(e.begin + p, b)
                    h.update(b)
            if a[0].digest() != a[1].digest():
                raise Stop(f"{folder / file}: {n} reads back differently")
        return dict(event="rest", file=file, tensors=len(here), bytes=sum(f.tensors[n].nbytes for n in here), file_bytes=g.size, sha256=g.sha256())
    finally:
        g.close()


class Goodbye:
    """The last look before a source file is deleted. What the journal says may be old: image, copy and source are read again, all of them, and compared with their
    checksums. The journal says only that the experts were once compared with the source weight by weight."""

    def __init__(self, m, lay, j, fd, image, rest):
        self.m, self.lay, self.fd, self.image, self.rest = m, lay, fd, image, Path(rest)
        self.source, self.copy = j.files("source"), j.files("rest")
        self.cells = {(e["layer"], e["expert"]): e["raw"] for e in j.of("expert") if e["verified"]}
        self.good, self.experts, self.others = {}, {}, set()
        other = set(rest_names(m, lay))
        for n, o in m.objects.items():
            f = m.ck.file_of(n)
            if n in other:
                self.others.add(f)
            else:
                self.experts.setdefault(f, set()).update((o.layer, e) for e in (range(lay.experts) if o.kind == "expert_fused" else (o.expert,)))
        cold(fd)
        for folder in {Path(image).resolve().parent, self.rest.resolve()}:      # the names of new files have to be on the disk as well
            d = os.open(folder, os.O_RDONLY)
            try:
                os.fsync(d)
            finally:
                os.close(d)

    def expert(self, key):
        if key not in self.good:
            self.good[key] = all(sha(read_at(self.fd, self.lay.offset(*self.lay.window(*key, c)), self.lay.pages)) == self.cells[key][c] for c in range(self.lay.nch))
        return self.good[key]

    def objections(self, file):
        """Why this file has to stay; [] if it may go"""
        f, path, known = self.m.ck.files[file], self.m.ck.folder / file, self.source.get(file)
        if not known or not known["sha256"]:
            return ["there is no checksum of it from the time when it was read"]
        if not os.path.samestat(os.fstat(self.fd), os.stat(self.image)):
            return ["the image was exchanged during this run"]
        bad = sorted(k for k in self.experts.get(file, ()) if not self.expert(k))
        if bad:
            return [f"{len(bad)} of its experts are damaged in the image, the first is layer {bad[0][0]} expert {bad[0][1]}"]
        if file in self.others:
            to = self.rest / file
            if not to.is_file() or to.is_symlink() or os.path.samefile(to, path):
                return [f"{to} is no copy of its own"]
            g = st_read.File(to)
            try:
                cold(g.fd)
                if g.sha256() != self.copy[file]["sha256"]:
                    return [f"its copy {to} is damaged"]
            finally:
                g.close()
        cold(f.fd)
        if not os.path.samestat(os.fstat(f.fd), os.stat(path)) or f.sha256() != known["sha256"]:
            return ["it is not the file that was read"]
        return []


def done_files(m, lay, j, verified):
    """Source files that this image (and the copy of the rest) no longer needs. verified: only experts that were read back count."""
    have = {(e["layer"], e["expert"]) for e in j.of("expert") if e["verified"] or not verified}
    copied = {e["file"] for e in j.of("rest")}
    need, other = set(), set(rest_names(m, lay))
    for n, o in m.objects.items():
        f = m.ck.file_of(n)
        if n in other:
            if f not in copied:
                need.add(f)
        elif o.kind == "expert" and o.param != "input_global_scale":
            if (o.layer, o.expert) not in have:
                need.add(f)
        elif o.kind == "expert_fused":
            if any((o.layer, e) not in have for e in range(lay.experts)):
                need.add(f)
    return sorted(set(m.ck.files) - need)


def make(a):
    t0 = time.time()
    m = glm_names.Map(st_read.Checkpoint(a.checkpoint), a.accept)
    m.check()
    eng = pages.engine(a.engine, a.threads)
    src = Source(m, None, a.scale, eng)
    layers = numbers(a.layers) if a.layers else m.model.expert_layers
    builds = {src.build(l, e) for l in layers for e in range(m.model.c.n_routed_experts) if m.expert_names(l, e)}
    if len(builds) != 1:
        raise Stop(f"number formats in these layers: {builds or 'no experts at all'}")
    path, log = Path(a.image), Path(f"{a.image}.journal")
    if a.k:
        src.k = tuple(int(x) for x in a.k.split(","))
        if len(src.k) != 2:
            raise Stop("--k: two whole numbers, for gate and up, and for down")
    elif log.exists() and log.read_bytes().count(b"\n"):
        old = json.loads(log.read_bytes().splitlines()[0])["numbers"]["k"]
        src.k = (old["gate_up"], old["down"])
    else:
        *k, whole = src.scan(layers)
        if not whole:
            raise Stop("not all files are here, so k cannot be found; give it with --k, see `mkimage.py scan`")
        src.k = tuple(k)
    config, lay = configure(m, a, src.k, builds.pop())
    plan = plan_flips(a.flip)
    for (w, p) in plan:
        if not (w < lay.windows and p < lay.window_info(w)["pages"]):
            raise Stop(f"--flip: window {w} page {p} holds no weights")
    if path.exists() and not stat.S_ISREG(path.stat().st_mode):
        raise Stop(f"{path} is not a plain file; this tool never writes to a device")
    if path.exists() and not log.exists():
        raise Stop(f"{path} is there, but not {log}: not touched")
    have = path.stat().st_blocks * 512 if path.exists() else 0
    free = os.statvfs(path.resolve().parent)
    if free.f_bavail * free.f_frsize < lay.windows * (lay.stride if lay.stride_mode == "packed" else lay.window_info(0)["pages"]) * pages.RAW - have and not a.no_space_check:
        raise Stop(f"the image takes {lay.size:,} bytes, {free.f_bavail * free.f_frsize:,} are free (--no-space-check goes on all the same)")
    if Path(f"{a.image}.json").exists() and not log.exists():
        raise Stop(f"{a.image}.json is there, but not {log}: not touched")
    rest = rest_of(m, lay) if a.rest else {}
    j, fd = Journal(log, config), None
    try:
        if j.events and not path.exists():
            raise Stop(f"{log} is there, but not {path}")
        for n, e in j.files("source").items():                  # the same files as last time?
            f = m.ck.files.get(n)
            if f and (e["bytes"], e["fingerprint"]) != (f.size, f.fingerprint()):
                raise Stop(f"{n} is not the file it was when this image was begun")
        check_folders(m, a, rest, j.files("rest"))
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
        return fill(a, m, src, eng, config, lay, plan, rest, j, fd, t0)
    finally:
        if fd is not None:
            os.close(fd)
        elif j.fresh:                                           # refused before anything was done: leave nothing behind
            os.unlink(log)
        j.close()


def fill(a, m, src, eng, config, lay, plan, rest, j, fd, t0):
    """The work itself, when everything is known to be in order."""
    path = Path(a.image)
    if os.fstat(fd).st_size != lay.size:
        if j.of("expert"):
            raise Stop(f"{path} has {os.fstat(fd).st_size} bytes, {lay.size} expected")
        os.ftruncate(fd, lay.size)
    print(f"image {config['image']}: {len(lay.layers)} layers x {lay.experts} experts in {lay.windows} windows of {lay.stride} pages, {lay.size:,} bytes; "
          f"k = {src.k[0]} (gate, up), {src.k[1]} (down); loops in {eng.name}, {a.threads} threads")
    known, stopped = j.files("source"), False

    def know(n):
        if n not in known:
            f = m.ck.files[n]
            known[n] = dict(event="source", file=n, bytes=f.size, fingerprint=f.fingerprint(), sha256=f.sha256() if not a.no_source_sha else None)
            j.add(known[n])
    if a.verify or a.delete_done:
        import ckimage
    done = {(e["layer"], e["expert"]) for e in j.of("expert")}
    closed = {e["window"] for e in j.of("window")}
    count, t1, since, cpu = 0, time.time(), 0, time.process_time()
    try:
        for l in lay.layers:
            for e in range(lay.experts):
                if (l, e) in done:
                    continue
                if not src.here(l, e):
                    continue
                for n in {m.ck.where[x] for x in m.expert_names(l, e)}:
                    know(n)
                gu, down, info = src.expert(l, e)
                if info["over"] and not a.allow_cut:
                    raise Stop(f"layer {l} expert {e}: {info['over']} scales above 448 with k = {src.k}; begin again with a smaller k (or --allow-cut)")
                rec = dict(event="expert", layer=l, expert=e, data=[], raw=[], planted=[], verified=a.verify or a.delete_done, **info)
                for c in range(lay.nch):
                    w, p = lay.window(l, e, c)
                    d = eng.lay(lay, gu, down, c)
                    raw = eng.encode(d, p, lay.pl_lg, lay.blk_lg)
                    rec["planted"] += flip(raw, p, w, plan)
                    write_at(fd, raw, lay.offset(w, p))
                    rec["data"].append(sha(d))
                    rec["raw"].append(sha(raw))
                if a.verify or a.delete_done:
                    os.fdatasync(fd)
                    cold(fd)
                    bad = ckimage.Check(lay, src, eng, fd, True).expert(rec, rec["planted"])
                    if bad:
                        raise Stop(f"layer {l} expert {e} reads back differently: {bad[0]}")
                j.add(rec)
                done.add((l, e))
                count, since = count + 1, since + 1
                if since >= 16:
                    j.flush(fd)
                    since = 0
                if count % 100 == 0 or time.time() - t1 > 60 and count % 10 == 0:
                    print(f"  layer {l} expert {e}: {count * lay.pages * lay.nch * pages.RAW / 1e6 / (time.time() - t1):.0f} MB of image per second", flush=True)
                if a.stop_after and count >= a.stop_after:
                    raise KeyboardInterrupt
            for w in range(lay.windows):                        # windows that are full get their label, the rest of their places reads as erased
                i = lay.window_info(w)
                if w not in closed and l in i["layers"] and all((x, y) in done for x in i["layers"] for y in range(i["experts"][0], i["experts"][1] + 1)):
                    raw = eng.encode(lay.label(w, config["image"]), i["pages"], lay.pl_lg, lay.blk_lg)
                    write_at(fd, raw, lay.offset(w, i["pages"]))
                    if lay.stride_mode == "packed" and lay.stride > i["pages"] + 1:
                        write_at(fd, np.full((min(lay.stride - i["pages"] - 1, 8), pages.RAW), 255, np.uint8), lay.offset(w, i["pages"] + 1))
                    j.add(dict(event="window", window=w, raw=sha(raw)))
                    closed.add(w)
            j.flush(fd)
        if a.rest:
            copied = j.files("rest")
            for n, here in rest.items():
                if n not in copied or not (Path(a.rest) / n).exists():
                    know(n)
                    j.add(copy_rest(m, n, here, Path(a.rest)))
                    j.flush(fd)
            c, d = m.ck.folder / "config.json", Path(a.rest) / "config.json"
            if c.is_file() and not d.exists():
                d.write_bytes(c.read_bytes())
    except KeyboardInterrupt:
        print("stopped; the same command goes on from here")
        stopped = True
    finally:
        j.flush(fd)
    t, cpu = time.time() - t1, time.process_time() - cpu
    man = manifest(config, lay, j, m)
    write_json(f"{a.image}.json", man)
    size = count * lay.pages * lay.nch * pages.RAW
    print(f"{count} experts, {size / 1e6:.0f} MB of image in {t:.1f} s: {size / 1e6 / t if t else 0:.0f} MB/s, {size / 1e6 / cpu if cpu else 0:.0f} MB per second of processor time; {len(done)} of {len(lay.layers) * lay.experts} experts are there; "
          f"peak memory {peak()} MB; total {time.time() - t0:.1f} s")
    lost = man["totals"]["scales_lost"]
    if lost:
        print(f"{lost} scales were so small that they became 0 (`lost` in the manifest)")
    small = man["totals"]["scales_small"]
    if small:
        print(f"{small} scales fell below 2^-6 and were rounded there, where E4M3 has fewer bits (`small` in the manifest)")
    if not a.rest and man["not_in_image"]:
        print(f"NOT in the image: {sum(r['tensors'] for r in man['not_in_image'].values())} tensors ({', '.join(man['not_in_image'])}); --rest FOLDER copies them")
    free_now, other = done_files(m, lay, j, a.delete_done), done_files(m, lay, j, False)
    kept = 0
    if a.delete_done and stopped and free_now:
        print("nothing was deleted, because the run was stopped")
    elif a.delete_done and free_now:
        last = Goodbye(m, lay, j, fd, path, a.rest)
        for n in free_now:
            why = last.objections(n)
            if why:
                kept += 1
                print(f"WRONG, NOT DELETED: {m.ck.folder / n}: {why[0]}")
            else:
                os.unlink(m.ck.folder / n)
                m.ck.files[n].close()
                print(f"deleted: {m.ck.folder / n}")
    else:
        for n in free_now:
            print(f"no longer needed: {m.ck.folder / n}")
        if free_now:
            print("this is what the journal says; compare with ckimage.py --source before you delete by hand")
    if a.delete_done and len(free_now) < len(other):
        print("files stay because their experts were written by a run without --verify; begin again with it, or compare with ckimage.py --source and delete by hand")
    print(f"{f'{kept} FILES FAILED THE LAST LOOK, nothing of them was deleted' if kept else 'COMPLETE' if man['complete'] else 'NOT COMPLETE'}: {a.image}.json")
    return 1 if kept else 0 if man["complete"] else 3


def options():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="what", required=True)
    x = s.add_parser("scan", help="find k")
    x.add_argument("checkpoint")
    x.add_argument("--layers")
    x.add_argument("--accept", help=argparse.SUPPRESS)
    x = s.add_parser("make", help="write the image", epilog="exit code: 0 complete, 3 not complete (files missing or stopped), 1 refused, or a file that should be deleted failed the last look")
    x.add_argument("checkpoint")
    x.add_argument("image")
    x.add_argument("--model", default="GLM-5.3-Flash", help="name for the manifest")
    x.add_argument("--layers", help="for example 3 or 3-44; default: all layers with routed experts, without the draft layer")
    x.add_argument("--scale", choices=fp4.MODES, default="round", help="the scale per tensor of the 4-bit build: round = rounded into the scales; "
                   "factor = so for gate only, up and down stay exact and leave a factor per expert in the manifest (README, Numbers)")
    x.add_argument("--k", help="GATE_UP,DOWN: powers of two in front of the scales; default: found by scan")
    x.add_argument("--channels", type=int, default=1, help="flash channels over which an expert is spread (16 in the product)")
    x.add_argument("--stacks", type=int, default=1, help="parts into which the experts of a layer are divided, each with its own windows")
    x.add_argument("--layers-per-window", type=int, default=1)
    x.add_argument("--plane-bits", type=int, default=4, help="PL_LG of the base die: 4 = 16 planes")
    x.add_argument("--page-bits", type=int, default=10, help="BLK_LG: 10 = 1,024 pages per block")
    x.add_argument("--block-bits", type=int, default=6, help="LB_W: 6 = 64 blocks per plane")
    x.add_argument("--stride", choices=("packed", "full"), default="packed", help="full: a window takes all pages that its channel can address")
    x.add_argument("--rest", help="folder for a copy of all tensors that are not in the image")
    x.add_argument("--verify", action="store_true", help="read every expert back and compare it with the checkpoint at once")
    x.add_argument("--delete-done", action="store_true", help="DELETES files of the checkpoint that are no longer needed (with --verify; needs --rest). Image, copy and "
                   "source are read again and compared with their checksums right before")
    x.add_argument("--flip", action="append", default=[], metavar="W:P:WORD:N[:SEED]", help="test: N wrong cells in this word")
    x.add_argument("--stop-after", type=int, help="test: stop after so many experts")
    x.add_argument("--accept", metavar="REGEX", help="names that are not known but may be treated as `not in the image` (see glm_names.py)")
    x.add_argument("--allow-cut", action="store_true")
    x.add_argument("--no-source-sha", action="store_true", help="do not read the source files a second time for their checksums")
    x.add_argument("--no-space-check", action="store_true")
    x.add_argument("--engine", choices=("auto", "c", "numpy"), default="auto")
    x.add_argument("--threads", type=int, default=1)
    return p


def main(argv=None):
    a = options().parse_args(argv)
    try:
        if a.what == "make":
            if a.delete_done and not a.rest:
                raise Stop("--delete-done without --rest would lose every tensor that is not in the image")
            if a.delete_done and a.no_source_sha:
                raise Stop("--delete-done compares the source with its checksum before it deletes, so --no-source-sha does not go with it")
            return make(a)
        m = glm_names.Map(st_read.Checkpoint(a.checkpoint), a.accept)
        m.check()
        k = Source(m).scan(numbers(a.layers) if a.layers else m.model.expert_layers)
        print(f"--k {k[0]},{k[1]}")
        return 0
    except (Stop, ValueError, OSError, RuntimeError, st_read.FormatError, glm_names.UnknownTensor, fp4.Range) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
