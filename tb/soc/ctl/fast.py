"""hart.c for Python: FastHart has the interface that virt.py needs of iss.Hart.

  python tb/soc/ctl/fast.py [n]      compares hart.c with iss.py: n random instructions, each from a random state"""
import ctypes as C
import hashlib
import os
import random
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOAD, STORE = C.CFUNCTYPE(C.c_uint64, C.c_uint32, C.c_uint32), C.CFUNCTYPE(C.c_uint32, C.c_uint32, C.c_uint32, C.c_uint32)
CSRS = {0x300: "mstatus", 0x304: "mie", 0x305: "mtvec", 0x340: "mscratch", 0x341: "mepc", 0x342: "mcause", 0x343: "mtval", 0x740: "nscr", 0x741: "nepc", 0x742: "ncause", 0x744: "nst"}


class State(C.Structure):
    _fields_ = [(n, C.c_uint64) for n in ("now", "stop_at", "n_insn", "n_trap")] + [("x", C.c_uint32 * 32), ("pc", C.c_uint32)] + [(n, C.c_uint32) for n in CSRS.values()] \
        + [(n, C.c_uint32) for n in ("lines", "nmi", "asleep", "hartid", "last_trap", "last_pc", "stop")] + [("ram", C.c_void_p), ("rom", C.c_void_p), ("load", LOAD), ("store", STORE)]


def library():
    src = HERE / "hart.c"
    d = Path(os.environ.get("BUILD_ROOT", tempfile.gettempdir()))
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"hart_{hashlib.sha256(src.read_bytes()).hexdigest()[:12]}.so"
    if not out.exists():
        tmp = out.with_suffix(f".{os.getpid()}")
        subprocess.run([os.environ.get("CC", "clang"), "-O2", "-shared", "-fPIC", "-o", str(tmp), str(src)], check=True)
        tmp.rename(out)
    lib = C.CDLL(str(out))
    lib.run.argtypes, lib.run.restype = [C.POINTER(State)], C.c_int
    return lib


class Csr:
    def __init__(self, s): self.s = s
    def __getitem__(self, n): return getattr(self.s, CSRS[n])
    def __setitem__(self, n, v): setattr(self.s, CSRS[n], v)


class FastHart:
    mode = 3

    def __init__(self, ram, rom, pc, load, store, hartid=0, boot=0):
        """ram, rom: bytearrays; load(a, n) -> value or None for a fault, store(a, n, v) -> False for a fault"""
        self.lib, self.s = library(), State()
        s = self.s
        self.keep = [(C.c_ubyte * len(m)).from_buffer(m) for m in (ram, rom)]
        s.ram, s.rom = (C.addressof(k) for k in self.keep)
        s.pc, s.hartid, s.mstatus, s.mtvec = pc, hartid, 0x80, boot & ~0xFF | 1
        self.error = None

        def ld(a, n):
            try: v = load(a, n)
            except BaseException as e:
                self.error, s.stop = e, 1
                return 1 << 32
            return 1 << 32 if v is None else v & 0xFFFFFFFF

        def st(a, n, v):
            try: return int(not store(a, n, v))
            except BaseException as e:
                self.error, s.stop = e, 1
                return 1
        s.load, s.store = LOAD(ld), STORE(st)
        self.csr = Csr(s)

    @property
    def pc(self): return self.s.pc

    def run(self):
        r = self.lib.run(C.byref(self.s))
        if self.error:
            e, self.error = self.error, None
            raise e
        return r


def compare(n=200000, seed=1):
    from iss import Fault, Hart, Mem
    r = random.Random(seed)
    RAM, ROM = 0x10000000, 0x02000000
    mem = Mem([(RAM, 0x20000), (ROM, 0x1000)])
    mem.fixed = (ROM, 0x1000)
    a = bytearray(r.randbytes(0x20000))
    rom = bytearray(r.randbytes(0x1000))
    mem.r[0][2][:], mem.r[1][2][:] = a, rom
    f = FastHart(a, rom, RAM, lambda x, k: None, lambda x, k, v: False)
    f.s.stop_at = 1 << 62
    ops = [0x33, 0x13, 0x03, 0x23, 0x63, 0x37, 0x17, 0x6F, 0x67, 0x0F, 0x73]
    f7 = [0, 0x20, 1, 0x10, 5, 0x30, 0x24, 0x34, 0x14, 4, 0x60]
    good = {}
    for k in range(n):
        h = Hart(mem, 0, boot=ROM, const={0xF11: 0, 0xF12: 22, 0xF13: 0, 0x301: 0x40101104})
        h.ask = lambda kind, c: 0
        if r.random() < 0.55:
            i = r.getrandbits(32) & ~0x7F | r.choice(ops)
            if i & 0x7F in (0x33, 0x13) and r.random() < 0.95: i = i & 0x01FFFFFF | r.choice(f7) << 25
            if i & 0x707F in (0x1013, 0x5013) and r.random() < 0.3: i = i & 0xFFFFF | r.choice([0x600, 0x601, 0x602, 0x604, 0x605, 0x698, 0x287]) << 20
            if i & 0x7F == 0x73: i = i & 0xFFFFF | r.choice(list(CSRS) + [0xF14, 0xF11, 0x301, 0x7C0, 0x344]) << 20 if r.random() < 0.8 else r.choice([0x73, 0x100073, 0x30200073, 0x10500073, 0x10200073])
            b, size = i.to_bytes(4, "little"), 4
        else:
            i = r.getrandbits(16)
            if i & 3 == 3: i ^= r.randrange(1, 4)
            if r.random() < 0.15: i = 0xA002 | r.getrandbits(13) & 0x1FFC
            b, size = i.to_bytes(2, "little"), 2
        pc = RAM + 2 * r.randrange(0x8000)
        x = [0] + [r.choice([r.getrandbits(32), RAM + r.randrange(0x10000, 0x1FFC0), ROM + r.randrange(0x1000), 0, 1, 0xFFFFFFFF, 0x80000000, RAM + r.randrange(0x4000, 0x7000) * 4]) for _ in range(31)]
        if r.random() < 0.9: x[2] = RAM + 16 * r.randrange(0x1100, 0x1F00)
        off = pc - RAM
        a[off:off + size] = b
        mem.r[0][2][off:off + size] = b
        h.x[:], h.pc = x, pc
        c = {0x300: r.choice([0x1880, 0x1808, 0x80, 0]) | 0x1800, 0x304: r.getrandbits(32) & 0x7FFF0888, 0x305: RAM | 1, 0x340: r.getrandbits(32), 0x341: r.getrandbits(32) & ~1, 0x342: 3, 0x343: 9, 0x744: r.choice([0, 8]), 0x740: 5, 0x741: 6, 0x742: 7}
        for q, v in c.items():
            h.csr[q], f.csr[q] = v, v
        for j in range(32): f.s.x[j] = x[j]
        f.s.pc, f.s.lines, f.s.nmi, f.s.asleep = pc, 0, 0, 0
        t = f.s.n_trap
        f.s.stop_at = f.s.now + 1
        d = h.step()
        f.run()
        A = (h.x, h.pc, {q: h.csr[q] for q in CSRS}, d.trap)
        B = (list(f.s.x), f.s.pc, {q: f.csr[q] for q in CSRS}, f.s.last_trap if f.s.n_trap != t else None)
        assert A == B, (hex(i), hex(pc), [(j, hex(p), hex(q)) for j, (p, q) in enumerate(zip(A[0], B[0])) if p != q], hex(A[1]), hex(B[1]), {hex(q): (hex(A[2][q]), hex(B[2][q])) for q in CSRS if A[2][q] != B[2][q]}, A[3], B[3])
        for q, v, _ in d.stores: assert a[q - RAM:q - RAM + v] == mem.r[0][2][q - RAM:q - RAM + v], hex(i)
        if d.trap is None:
            for q in h.seen: good[q] = good.get(q, 0) + 1
    assert a == mem.r[0][2]
    print(f"{n} instructions, the same in both models; {len(good)} kinds done without a trap, {sum(good.values())} times")


if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
    compare(int(sys.argv[1]) if len(sys.argv) > 1 else 200000, int(os.environ.get("SEED", 1)))
