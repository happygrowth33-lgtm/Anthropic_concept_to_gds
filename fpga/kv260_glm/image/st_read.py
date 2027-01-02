#!/usr/bin/env python3
"""Reads safetensors files with numpy alone, one tensor or a part of it at a time, without loading the file.

Format (source: github.com/huggingface/safetensors, safetensors/src/tensor.rs, read on 2 January 2027):
  8 bytes   length n of the header, little-endian
  n bytes   JSON: {"name": {"dtype": "F32", "shape": [..], "data_offsets": [begin, end]}, .., "__metadata__": {str: str}}
  the rest  raw data, little-endian, row-major; offsets count from the end of the header; no holes, no overlaps, nothing behind the last tensor
A checkpoint in several files has model.safetensors.index.json with {"weight_map": {tensor name: file name}}.

  ck = Checkpoint(folder)          or a single .safetensors file
  ck.read(name)                    whole tensor, in the storage type of the table below
  ck.read(name, 3)                 row 3;  ck.read(name, 3, (0, 8)) rows 0..7 of it
  to_float(array, dtype)           exact values as float32 (float64 for F64)
  python3 st_read.py FILE          lists a file
"""
import hashlib
import json
import os
import sys
from pathlib import Path

import numpy as np

MAX_HEADER = 100_000_000                                # the same limit as tensor.rs
# All names of tensor.rs: bits per number and the numpy type in which read() gives them. BF16 and the 8-bit floats come as raw codes, numpy has no
# type for them. None: numbers that are no whole bytes; no build of this model is known to use them, so they are refused.
DTYPES = {"BOOL": (8, "u1"), "U8": (8, "u1"), "I8": (8, "i1"), "I16": (16, "<i2"), "U16": (16, "<u2"), "I32": (32, "<i4"), "U32": (32, "<u4"),
          "I64": (64, "<i8"), "U64": (64, "<u8"), "F16": (16, "<f2"), "BF16": (16, "<u2"), "F32": (32, "<f4"), "F64": (64, "<f8"), "C64": (64, "<c8"),
          "F8_E4M3": (8, "u1"), "F8_E5M2": (8, "u1"), "F8_E8M0": (8, "u1"), "F8_E4M3FNUZ": (8, "u1"), "F8_E5M2FNUZ": (8, "u1"),
          "F4": (4, None), "F6_E2M3": (6, None), "F6_E3M2": (6, None)}


class FormatError(Exception):
    pass


def _e4m3():
    """Values of the 256 codes of E4M3 (torch.float8_e4m3fn): bias 7, no infinity, 0x7F and 0xFF are not a number, largest 448."""
    c = np.arange(256)
    e, m = c >> 3 & 15, c & 7
    v = np.where(e == 0, m * 2.0**-9, (8 + m) * np.exp2(e - 10.0))
    v[[0x7F, 0xFF]] = np.nan
    return np.where(c & 128, -v, v).astype(np.float32)


E4M3_VALUE = _e4m3()


def to_float(a, dtype):
    """Exact values. Refuses a dtype whose values this file does not know."""
    if dtype == "F8_E4M3":
        return E4M3_VALUE[a]
    if dtype == "BF16":
        return (a.astype(np.uint32) << 16).view(np.float32)
    if dtype in ("F16", "F32"):
        return a.astype(np.float32)
    if dtype == "F64":
        return a
    raise FormatError(f"no conversion to numbers for dtype {dtype}")


class Entry:
    __slots__ = ("name", "dtype", "shape", "begin", "end")

    def __init__(self, name, dtype, shape, begin, end):
        self.name, self.dtype, self.shape, self.begin, self.end = name, dtype, shape, begin, end

    @property
    def nbytes(self):
        return self.end - self.begin


class File:
    """One safetensors file. The header is checked completely before any tensor can be read."""

    def __init__(self, path):
        self.path = Path(path)
        self.size = self.path.stat().st_size
        self.fd = os.open(self.path, os.O_RDONLY)
        try:
            self._header()
        except BaseException:
            self.close()
            raise

    def _bad(self, why):
        raise FormatError(f"{self.path}: {why}")

    def _header(self):
        head = os.pread(self.fd, 8, 0)
        if len(head) < 8:
            self._bad("shorter than 8 bytes")
        n = int.from_bytes(head, "little")
        if n > MAX_HEADER or 8 + n > self.size:
            self._bad(f"header of {n} bytes does not fit (file {self.size} bytes, limit {MAX_HEADER})")
        raw = os.pread(self.fd, n, 8)

        def once(pairs):
            d = dict(pairs)
            if len(d) != len(pairs):
                self._bad("a name stands twice in the header")
            return d
        try:
            h = json.loads(raw.decode("utf-8"), object_pairs_hook=once)
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            self._bad(f"header is not JSON: {e}")
        if not isinstance(h, dict):
            self._bad("header is not a JSON object")
        self.header_sha256 = hashlib.sha256(head + raw).hexdigest()
        self.metadata = h.pop("__metadata__", None) or {}
        self.data, self.tensors = 8 + n, {}
        for name, t in h.items():
            try:
                dtype, shape, (a, b) = t["dtype"], tuple(t["shape"]), t["data_offsets"]
                ok = all(type(x) is int and x >= 0 for x in (*shape, a, b))
            except (KeyError, TypeError, ValueError):
                ok = False
            if not ok:
                self._bad(f"entry of {name!r} is not complete: {t}")
            if dtype not in DTYPES:
                self._bad(f"{name}: unknown dtype {dtype!r}")
            want = DTYPES[dtype][0]
            for x in shape:
                want *= x
            if want % 8 or b - a != want // 8:
                self._bad(f"{name}: {dtype}{list(shape)} takes {want / 8:g} bytes, the offsets give {b - a}")
            self.tensors[name] = Entry(name, dtype, shape, a, b)
        at = 0
        for e in sorted(self.tensors.values(), key=lambda e: (e.begin, e.end)):
            if e.begin != at:
                self._bad(f"{e.name} begins at {e.begin}, the tensor before it ends at {at}")
            at = e.end
        if self.data + at != self.size:
            self._bad(f"{self.size} bytes, but header and tensors take {self.data + at} (download not complete?)")

    def raw(self, offset, out):
        """Fills the numpy array out from byte `offset` of the data part."""
        view = memoryview(out).cast("B")
        at = 0
        while at < len(view):
            n = os.preadv(self.fd, [view[at:at + (1 << 26)]], self.data + offset + at)
            if n <= 0:
                self._bad("ends inside a tensor")
            at += n

    def read(self, name, *index, out=None):
        """index: whole numbers for the first axes, then at most one pair (start, stop)."""
        e = self.tensors[name]
        bits, kind = DTYPES[e.dtype]
        if kind is None:
            raise FormatError(f"{name}: numbers of {bits} bits ({e.dtype}) are not supported")
        shape, step, at = list(e.shape), e.nbytes, 0
        for k, i in enumerate(index):
            if not shape:
                raise IndexError(f"{name}: too many indices {index} for {e.shape}")
            n = shape[0]
            pair = isinstance(i, tuple)
            a, b = i if pair else (i, i + 1)
            if not 0 <= a <= b <= n or (pair and k != len(index) - 1):
                raise IndexError(f"{name}{list(e.shape)}: index {index}")
            step = step // n if n else 0
            at += a * step
            shape = [b - a, *shape[1:]] if pair else shape[1:]
            step *= b - a
        if out is None:
            out = np.empty(shape, kind)
        elif out.dtype != np.dtype(kind) or out.shape != tuple(shape) or not out.flags.c_contiguous:
            raise ValueError(f"{name}: array {out.dtype}{out.shape} for {e.dtype}{shape}")
        if out.nbytes != step:
            self._bad(f"{name}: {step} bytes for an array of {out.nbytes}")
        if step:
            self.raw(e.begin + at, out)
        return out

    def fingerprint(self):
        """Checksum of header and 256 pieces of 4 KiB spread over the file: tells another file of the same shape apart without reading it all."""
        h = hashlib.sha256(self.header_sha256.encode())
        for i in range(256):
            h.update(os.pread(self.fd, 4096, max(0, self.size - 4096) * i // 255))
        return h.hexdigest()

    def sha256(self):
        """Checksum of the whole file, in pieces of 8 MB."""
        h, buf, at = hashlib.sha256(), bytearray(1 << 23), 0
        while at < self.size:
            n = os.preadv(self.fd, [buf], at)
            if n <= 0:
                self._bad("became shorter")
            h.update(memoryview(buf)[:n])
            at += n
        return h.hexdigest()

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


class Checkpoint:
    """A folder with an index, or one file. Files that are named in the index but not there (not yet loaded, or deleted when done) are in .absent."""

    def __init__(self, path):
        path = Path(path)
        self.path, self.files, self.absent, self.where = path, {}, [], {}
        index = path / "model.safetensors.index.json"
        self.index = None
        if path.is_file() and path.suffix == ".safetensors":
            self.folder, names = path.parent, [path.name]
        elif path.is_dir():
            self.folder = path
            if index.is_file():
                self.index = json.loads(index.read_text())["weight_map"]
                names = sorted(set(self.index.values()))
                if any("/" in n or n in ("", ".", "..") or "\\" in n for n in names):
                    raise FormatError(f"{index}: a file name with a path")
            else:
                names = sorted(p.name for p in path.glob("*.safetensors"))
                if not names:
                    raise FormatError(f"{path}: no safetensors files")
                if len(names) > 1:
                    raise FormatError(f"{path}: {len(names)} files and no model.safetensors.index.json")
        else:
            raise FormatError(f"{path}: neither a folder nor a .safetensors file")
        for n in names:
            if (self.folder / n).is_file():
                f = self.files[n] = File(self.folder / n)
                for t in f.tensors:
                    if t in self.where:
                        raise FormatError(f"{t} stands in {self.where[t]} and in {n}")
                    self.where[t] = n
            else:
                self.absent.append(n)
        if self.index is not None:
            for t, n in self.where.items():
                if self.index.get(t) != n:
                    raise FormatError(f"{t} stands in {n}, the index says {self.index.get(t)}")
            for t, n in self.index.items():
                if n in self.files and t not in self.files[n].tensors:
                    raise FormatError(f"{t} should stand in {n}, it does not")

    def names(self):
        """All tensors, also those of absent files."""
        return sorted(self.index if self.index is not None else self.where)

    def entry(self, name):
        """None for a tensor of an absent file."""
        n = self.where.get(name)
        return self.files[n].tensors[name] if n else None

    def file_of(self, name):
        return self.index[name] if self.index is not None else self.where[name]

    def read(self, name, *index, out=None):
        if name not in self.where:
            raise FileNotFoundError(f"{name}: its file {self.file_of(name)} is not there")
        return self.files[self.where[name]].read(name, *index, out=out)

    def config(self):
        p = self.folder / "config.json"
        return json.loads(p.read_text()) if p.is_file() else None

    def close(self):
        for f in self.files.values():
            f.close()


def write(path, tensors, metadata=None):
    """tensors: {name: (dtype, shape, source)}; source: an array with the raw numbers, or a generator of byte strings. Numbers stand in the file in the
    order of the dictionary. The file appears under its name only when it is complete."""
    head, at = {}, 0
    if metadata:
        head["__metadata__"] = {str(k): str(v) for k, v in metadata.items()}
    for name, (dtype, shape, _) in tensors.items():
        n = DTYPES[dtype][0]
        for x in shape:
            n *= int(x)
        assert n % 8 == 0, name
        head[name] = dict(dtype=dtype, shape=[int(x) for x in shape], data_offsets=[at, at + n // 8])
        at += n // 8
    raw = json.dumps(head, separators=(",", ":")).encode()
    raw += b" " * (-len(raw) % 8)
    tmp = Path(f"{path}.part")
    with open(tmp, "wb") as f:
        f.write(len(raw).to_bytes(8, "little") + raw)
        for name, (dtype, shape, source) in tensors.items():
            a, b = head[name]["data_offsets"]
            n = 0
            for piece in ([np.ascontiguousarray(source).reshape(-1).view(np.uint8)] if isinstance(source, np.ndarray) else source):
                f.write(piece)
                n += len(piece)
            if n != b - a:
                raise ValueError(f"{name}: {n} bytes for {dtype}{list(shape)}")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def write_checkpoint(folder, shards, config=None):
    """shards: list of dictionaries as write() takes them. With an index if there is more than one."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    names = ["model.safetensors"] if len(shards) == 1 else [f"model-{i + 1:05d}-of-{len(shards):05d}.safetensors" for i in range(len(shards))]
    for n, t in zip(names, shards):
        write(folder / n, t, {"format": "pt"})
    if len(shards) > 1:
        weight_map = {t: n for n, s in zip(names, shards) for t in s}
        (folder / "model.safetensors.index.json").write_text(json.dumps(dict(metadata={}, weight_map=weight_map), indent=1))
    if config:
        (folder / "config.json").write_text(json.dumps(config, indent=1))


if __name__ == "__main__":
    for p in sys.argv[1:] or sys.exit(__doc__):
        f = File(p)
        print(f"{p}: {len(f.tensors)} tensors, {f.size} bytes, metadata {f.metadata}")
        for e in f.tensors.values():
            print(f"  {e.dtype:10} {str(list(e.shape)):22} {e.name}")
