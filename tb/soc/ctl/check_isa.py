"""Plays a program on the model of the instruction set (iss.py) and compares it with what the circuit did, instruction by instruction.
Compared: address and bits of every instruction, register and value written, address, mask and data of every load and store, traps, which interrupt was taken and that none was left waiting,
at the end the whole memory. Taken from the circuit: cycle and instruction counters, the pending bits of the interrupts."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from iss import Fault, Hart, Mem

READ_ONLY = {0xF11: 0, 0xF12: 22, 0xF13: 0, 0x301: None}                       # marchid of this core is 22; misa is compared by its own test


class Wrong(Exception):
    pass


def lines(path):
    for l in open(path):
        f = l.split()
        yield [int(z, 16) for z in f]


def broken(h, group, where):
    """Some parts of a push or pop were done, then an interrupt came: what was done has to be right, and nothing that forbids to do it again (the stack pointer) may have changed."""
    x, pc, old = h.x[:], h.pc, []
    for k in range(1, 14):
        try: old.append((x[2] - 4 * k, h.mem.load(x[2] - 4 * k & 0xFFFFFFFF, 4)))
        except Fault: pass
    d = h.step()
    h.x, h.pc = x, pc
    for a, v in old: h.mem.store(a & 0xFFFFFFFF, 4, v)
    for g in group:
        if g[5]:
            if g[5] == 2 or (g[5], g[6]) not in d.writes: raise Wrong(f"{where}: x{g[5]} = {g[6]:08x} before the end")
            h.x[g[5]] = g[6]
        if g[9]:
            if (g[7], 4, g[10]) not in d.stores: raise Wrong(f"{where}: store {g[7]:08x} = {g[10]:08x}")
            h.mem.store(g[7], 4, g[10])


def check(image, trace, dump, base=0x10000000, size=0x20000, full=False, hart=5, dev=((0x20000, 16),), zcmp=True, start=None, rom=None, regs=None):
    """rom: bytes of the ROM at 0x0200_0000, writes to it are refused. regs: model of the registers, see iss.Mem. start: first instruction."""
    mem = Mem([(base, size)] + [(b, n) for b, n in dev] + ([(0x02000000, 4096)] if rom else []), regs=regs)
    mem.write(base, image)
    if rom:
        mem.write(0x02000000, rom)
        mem.fixed = (0x02000000, 4096)
    h = Hart(mem, start if start is not None else base + 0x80, boot=(start if start is not None else base) & ~0xFF, hartid=hart, full=full, const=READ_ONLY, zcmp=zcmp)
    rows = list(lines(trace))
    n = taken = traps = 0
    i = 0
    info = {}
    h.ask = lambda kind, a: info["rdv"]
    if regs: regs.info = info
    while i < len(rows):
        order, pc, insn, trap, intr, rda, rdv, ma, rm, wm, mw, mip, x, xi, lines_now = rows[i]
        info["rdv"] = rdv
        irq = h.pending(mip)
        if irq is not None and pc != (h.csr[0x305] & ~0xFF) + 4 * irq and intr:
            # The trace ports note the lines a few cycles before the core decides. A line that rose in between may win, if it is more urgent than everything noted; it is still up, since only its handler takes it away.
            k = (pc - (h.csr[0x305] & ~0xFF)) // 4
            if 0 < k < 32 and h.pending(mip | 1 << k & lines_now) == k:
                irq = k
                info["late"] = info.get("late", 0) + 1
        if irq is not None:
            h.take(irq)
            taken += 1
        if pc != h.pc:
            raise Wrong(f"instruction {i} (order {order}): the circuit is at {pc:08x}, the model at {h.pc:08x}; interrupt lines {mip:08x}, taken {irq}")
        if bool(intr) != (irq is not None or i > 0 and rows[i - 1][3] == 1):
            raise Wrong(f"instruction {i} at {pc:08x}: marked as first of a trap {intr}, the model says otherwise")
        group = [rows[i]]
        if x & 2:                                                       # one short instruction that the core works off as several
            part = False
            while not group[-1][12] & 1:
                if i + 1 == len(rows) or rows[i + 1][13] != xi or rows[i + 1][1] != pc or rows[i + 1][4]:      # an interrupt came in between: the whole instruction is done again later
                    part = True
                    break
                i += 1
                group.append(rows[i])
                if rows[i][3]: break
            if part:
                broken(h, group, f"instruction {i} at {pc:08x} bits {xi:04x}, interrupted")
                info["parts"] = info.get("parts", 0) + 1
                i += 1
                continue
        d = h.step()
        where = f"instruction {i} at {pc:08x} bits {d.insn:08x}"
        if d.trap is not None: traps += 1
        if bool(group[-1][3]) != (d.trap is not None):
            raise Wrong(f"{where}: trap in the circuit {group[-1][3]}, in the model {d.trap}")
        if x & 2:
            if xi != d.insn: raise Wrong(f"{where}: the circuit reads {xi:04x}")
            got, want, st = {}, {}, []
            for g in group:
                if g[5]: got[g[5]] = g[6]
                if g[9]: st.append((g[7], 4, g[10]))
            for r, v in d.writes: want[r] = v
            if d.trap is None and {**want, **got} != {**got, **want}: raise Wrong(f"{where}: registers {got}, expected {want}")
            if d.trap is None and any(got.get(r, None) != v for r, v in want.items()): raise Wrong(f"{where}: registers {got}, expected {want}")
            if d.trap is None and sorted(st) != sorted(d.stores): raise Wrong(f"{where}: stores {st}, expected {d.stores}")
        else:
            if d.trap != 1 and insn != d.insn: raise Wrong(f"{where}: the circuit reads {insn:08x}")
            if (rda, rdv if rda else 0) != (d.rd, d.val): raise Wrong(f"{where}: x{rda} = {rdv:08x}, expected x{d.rd} = {d.val:08x}")
            if d.mem is not None and d.trap is None and (wm if d.stores else rm) != d.mask: raise Wrong(f"{where}: mask {rm:x}/{wm:x}, expected {d.mask:x}")       # other instructions show a mask without meaning
            if wm and not d.stores and d.trap is None: raise Wrong(f"{where}: writes to memory")
            if d.mask and d.trap is None:
                if ma != d.mem: raise Wrong(f"{where}: memory address {ma:08x}, expected {d.mem:08x}")
                if wm and (mw & sum(255 << 8 * k for k in range(4) if d.mask >> k & 1)) != d.wdata: raise Wrong(f"{where}: stores {mw:08x}, expected {d.wdata:08x}")
        n += 1
        i += 1
    if dump:
        words = [int(l, 16) for l in open(dump) if l.strip() and l[0] not in "/@"]
        want = mem.r[0][2]
        for k, w in enumerate(words):
            v = int.from_bytes(want[4 * k:4 * k + 4], "little")
            if v != w:
                raise Wrong(f"memory at {base + 4 * k:08x}: {w:08x}, expected {v:08x}")
    h.parts, h.late = info.get("parts", 0), info.get("late", 0)
    return n, traps, taken, h


if __name__ == "__main__":
    n, t, i, h = check(open(sys.argv[1], "rb").read(), sys.argv[2], sys.argv[3], full="full" in sys.argv)
    print(n, "instructions,", t, "exceptions,", i, "interrupts,", len(h.seen), "kinds")
