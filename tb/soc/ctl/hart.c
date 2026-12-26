// hart.c: the hart of iss.py once more in C, for the long tests of the firmware (virt.py): RV32IMC Zba Zbb Zbs Zcb Zcmp, machine mode only.
// iss.py is the reference: `python tb/soc/ctl/fast.py` compares both, one random instruction from a random state at a time.
#include <stdint.h>
#include <string.h>
typedef uint32_t u32; typedef int32_t i32; typedef uint64_t u64; typedef int64_t i64; typedef uint8_t u8;
typedef struct {
    u64 now, stop_at, n_insn, n_trap;
    u32 x[32], pc;
    u32 mstatus, mie, mtvec, mscratch, mepc, mcause, mtval, nscr, nepc, ncause, nst;
    u32 lines, nmi, asleep, hartid, last_trap, last_pc, stop;
    u8 *ram, *rom;
    u64 (*load)(u32 a, u32 n);                  // everything that is not RAM or ROM: value, bit 32: fault
    u32 (*store)(u32 a, u32 n, u32 v);          // 1: fault
} hart;
#define RAM 0x10000000u
#define RAM_N 0x20000u
#define ROM 0x02000000u
#define ROM_N 0x1000u
#define IN(a, n, base, size) ((a) - (base) < (size) && (a) - (base) + (n) <= (size))
typedef struct { u32 bad, cause, tval, next; } step_t;
#define TRAP(c, v) do { s->bad = 1; s->cause = (c); s->tval = (v); return; } while (0)
static inline u32 sxt(u32 v, int b) { return (u32)((i32)(v << (32 - b)) >> (32 - b)); }
static inline u32 bits(u32 v, int lo, int n) { return v >> lo & ((1u << n) - 1); }

static u32 part_load(hart *h, u32 a, u32 n, u32 *bad) {
    u32 v = 0;
    if (IN(a, n, RAM, RAM_N)) memcpy(&v, h->ram + (a - RAM), n);
    else if (IN(a, n, ROM, ROM_N)) memcpy(&v, h->rom + (a - ROM), n);
    else {
        u64 r = h->load(a, n);
        if (r >> 32) *bad = 1;
        v = (u32)r;
    }
    return v;
}
static u32 load(hart *h, step_t *s, u32 a, u32 n) {
    u32 k = 4 - (a & 3), bad = 0, v;
    if (n <= k) {
        v = part_load(h, a, n, &bad);
        if (bad) { s->bad = 1; s->cause = 5; s->tval = a; }
        return v;
    }
    v = part_load(h, a, k, &bad);
    if (bad) { s->bad = 1; s->cause = 5; s->tval = a; return 0; }
    v |= part_load(h, a + k, n - k, &bad) << 8 * k;
    if (bad) { s->bad = 1; s->cause = 5; s->tval = (a + k) & ~3u; }
    return v;
}
static u32 part_store(hart *h, u32 a, u32 n, u32 v) {
    if (IN(a, n, RAM, RAM_N)) { memcpy(h->ram + (a - RAM), &v, n); return 0; }
    if (IN(a, n, ROM, ROM_N)) return 1;
    return h->store(a, n, n == 4 ? v : v & ((1u << 8 * n) - 1));
}
static void store(hart *h, step_t *s, u32 a, u32 n, u32 v) {
    u32 k = 4 - (a & 3);
    if (n <= k) {
        if (part_store(h, a, n, v)) TRAP(7, a);
        return;
    }
    if (part_store(h, a, k, v)) TRAP(7, a);
    if (part_store(h, a + k, n - k, v >> 8 * k)) TRAP(7, (a + k) & ~3u);
}
static inline void wr(hart *h, u32 rd, u32 v) { if (rd) h->x[rd] = v; }

static u32 *csr_at(hart *h, u32 n) {
    switch (n) {
    case 0x300: return &h->mstatus; case 0x304: return &h->mie; case 0x305: return &h->mtvec; case 0x340: return &h->mscratch; case 0x341: return &h->mepc; case 0x342: return &h->mcause;
    case 0x343: return &h->mtval; case 0x740: return &h->nscr; case 0x741: return &h->nepc; case 0x742: return &h->ncause; case 0x744: return &h->nst;
    }
    return 0;
}
static void csr(hart *h, step_t *s, u32 i) {
    u32 f3 = bits(i, 12, 3), rs1 = bits(i, 15, 5), rd = bits(i, 7, 5), n = i >> 20, v = f3 < 4 ? h->x[rs1] : rs1, old, *p = csr_at(h, n);
    int write = (f3 & 3) == 1 || rs1;
    if (write && n >> 10 == 3) TRAP(2, i);
    if (p) old = *p;
    else switch (n) {
    case 0x344: old = h->lines; break;
    case 0x301: old = 0x40101104; break;
    case 0xF14: old = h->hartid; break;
    case 0xF12: old = 22; break;
    case 0xF11: case 0xF13: case 0x306: case 0x320: old = 0; break;
    case 0xB00: case 0xC00: old = (u32)h->now; break;
    case 0xB80: case 0xC80: old = h->now >> 32; break;
    case 0xB02: case 0xC02: old = (u32)h->n_insn; break;
    case 0xB82: case 0xC82: old = h->n_insn >> 32; break;
    default: TRAP(2, i);
    }
    if (write) {
        v = (f3 & 3) == 1 ? v : (f3 & 3) == 2 ? old | v : old & ~v;
        switch (n) {
        case 0x300: { u32 mpp = v >> 11 & 3; v = (v & 0x00220088) | (mpp == 0 || mpp == 3 ? mpp : 3) << 11; break; }
        case 0x304: v &= 0x7FFF0888; break;
        case 0x305: v = (v & ~0xFFu) | 1; break;
        case 0x341: v &= ~1u; break;
        case 0x342: v &= 0x8000001F; break;
        case 0x744: v = (h->nst & 0x1808) | (v & 8); break;
        }
        if (p) *p = v;
    }
    wr(h, rd, old);
}
static void run32(hart *h, step_t *s, u32 i) {
    u32 op = i & 127, rd = bits(i, 7, 5), f3 = bits(i, 12, 3), rs1 = bits(i, 15, 5), rs2 = bits(i, 20, 5), f7 = i >> 25, a = h->x[rs1], b = h->x[rs2], v = 0, sh = b & 31, imm = (u32)((i32)i >> 20);
    switch (op) {
    case 0x33:
        switch (f7 << 3 | f3) {
        case 0: v = a + b; break; case 1: v = a << sh; break; case 2: v = (i32)a < (i32)b; break; case 3: v = a < b; break; case 4: v = a ^ b; break; case 5: v = a >> sh; break; case 6: v = a | b; break; case 7: v = a & b; break;
        case 0x100: v = a - b; break; case 0x105: v = (u32)((i32)a >> sh); break; case 0x104: v = a ^ ~b; break; case 0x106: v = a | ~b; break; case 0x107: v = a & ~b; break;
        case 8: v = a * b; break; case 9: v = (u32)((i64)(i32)a * (i32)b >> 32); break; case 10: v = (u32)((i64)(i32)a * (i64)(u64)b >> 32); break; case 11: v = (u32)((u64)a * b >> 32); break;
        case 12: v = !b ? ~0u : a == 0x80000000u && b == ~0u ? a : (u32)((i32)a / (i32)b); break; case 13: v = !b ? ~0u : a / b; break;
        case 14: v = !b ? a : a == 0x80000000u && b == ~0u ? 0 : (u32)((i32)a % (i32)b); break; case 15: v = !b ? a : a % b; break;
        case 0x82: v = (a << 1) + b; break; case 0x84: v = (a << 2) + b; break; case 0x86: v = (a << 3) + b; break;
        case 0x2C: v = (i32)a < (i32)b ? a : b; break; case 0x2D: v = a < b ? a : b; break; case 0x2E: v = (i32)a > (i32)b ? a : b; break; case 0x2F: v = a > b ? a : b; break;
        case 0x181: v = sh ? a << sh | a >> (32 - sh) : a; break; case 0x185: v = sh ? a >> sh | a << (32 - sh) : a; break;
        case 0x121: v = a & ~(1u << sh); break; case 0x125: v = a >> sh & 1; break; case 0x1A1: v = a ^ 1u << sh; break; case 0xA1: v = a | 1u << sh; break;
        case 0x24: if (rs2) TRAP(2, i); v = a & 0xFFFF; break;
        default: TRAP(2, i);
        }
        wr(h, rd, v);
        return;
    case 0x13:
        sh = rs2;
        switch (f3) {
        case 0: v = a + imm; break; case 2: v = (i32)a < (i32)imm; break; case 3: v = a < imm; break; case 4: v = a ^ imm; break; case 6: v = a | imm; break; case 7: v = a & imm; break;
        case 1:
            if (f7 == 0) v = a << sh; else if (f7 == 0x24) v = a & ~(1u << sh); else if (f7 == 0x34) v = a ^ 1u << sh; else if (f7 == 0x14) v = a | 1u << sh;
            else switch (i >> 20) {
            case 0x600: v = a ? (u32)__builtin_clz(a) : 32; break; case 0x601: v = a ? (u32)__builtin_ctz(a) : 32; break; case 0x602: v = (u32)__builtin_popcount(a); break;
            case 0x604: v = sxt(a, 8); break; case 0x605: v = sxt(a, 16); break; default: TRAP(2, i);
            }
            break;
        case 5:
            if (f7 == 0) v = a >> sh; else if (f7 == 0x20) v = (u32)((i32)a >> sh); else if (f7 == 0x30) v = sh ? a >> sh | a << (32 - sh) : a; else if (f7 == 0x24) v = a >> sh & 1;
            else if (i >> 20 == 0x698) v = __builtin_bswap32(a);
            else if (i >> 20 == 0x287) { for (int k = 0; k < 4; k++) if (a >> 8 * k & 255) v |= 255u << 8 * k; }
            else TRAP(2, i);
            break;
        }
        wr(h, rd, v);
        return;
    case 0x03:
        if (f3 == 3 || f3 > 5) TRAP(2, i);
        v = load(h, s, a + imm, 1u << (f3 & 3));
        if (s->bad) return;
        wr(h, rd, f3 == 0 ? sxt(v, 8) : f3 == 1 ? sxt(v, 16) : v);
        return;
    case 0x23:
        if (f3 > 2) TRAP(2, i);
        store(h, s, a + sxt(f7 << 5 | rd, 12), 1u << f3, b);
        return;
    case 0x63: {
        int t;
        switch (f3) { case 0: t = a == b; break; case 1: t = a != b; break; case 4: t = (i32)a < (i32)b; break; case 5: t = (i32)a >= (i32)b; break; case 6: t = a < b; break; case 7: t = a >= b; break; default: TRAP(2, i); }
        if (t) s->next = h->pc + sxt(i >> 31 << 12 | bits(i, 7, 1) << 11 | bits(i, 25, 6) << 5 | bits(i, 8, 4) << 1, 13);
        return; }
    case 0x37: wr(h, rd, i & 0xFFFFF000u); return;
    case 0x17: wr(h, rd, h->pc + (i & 0xFFFFF000u)); return;
    case 0x6F: v = s->next; s->next = h->pc + sxt(i >> 31 << 20 | bits(i, 12, 8) << 12 | bits(i, 20, 1) << 11 | bits(i, 21, 10) << 1, 21); wr(h, rd, v); return;
    case 0x67: if (f3) TRAP(2, i); v = s->next; s->next = (a + imm) & ~1u; wr(h, rd, v); return;
    case 0x0F: if (f3 > 1) TRAP(2, i); return;
    case 0x73:
        if (f3 == 4) TRAP(2, i);
        if (f3) { csr(h, s, i); return; }
        if (i == 0x73) TRAP(11, 0);
        if (i == 0x100073) TRAP(3, 0);
        if (i == 0x30200073) { h->mstatus = (h->mstatus & ~0x1888u) | (h->mstatus >> 7 & 1) << 3 | 0x80; s->next = h->mepc; return; }
        if (i == 0x70200073) { h->nst |= 8; s->next = h->nepc; return; }
        if (i == 0x10500073) { h->asleep = 1; return; }
        TRAP(2, i);
    }
    TRAP(2, i);
}
static void zcmp(hart *h, step_t *s, u32 i) {
    u32 k = i >> 8 & 31, *x = h->x, rl = i >> 4 & 15, regs[13] = {1, 8, 9, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27};
    if (k >> 2 == 3 && i >> 5 & 1) {
        u32 r1 = bits(i, 7, 3), r2 = bits(i, 2, 3), a, b;
        r1 += r1 < 2 ? 8 : 16, r2 += r2 < 2 ? 8 : 16;
        if (i >> 6 & 1) { a = x[r1], b = x[r2]; x[10] = a, x[11] = b; return; }
        if (r1 == r2) TRAP(2, i);
        a = x[10], b = x[11]; x[r1] = a, x[r2] = b;
        return;
    }
    if ((k != 0x18 && k != 0x1A && k != 0x1C && k != 0x1E) || rl < 4) TRAP(2, i);
    u32 n = rl == 15 ? 13 : rl - 3, adj = (rl < 8 ? 16 : rl < 12 ? 32 : rl < 15 ? 48 : 64) + 16 * bits(i, 2, 2), a, got[13];
    if (k == 0x18) {
        a = x[2] - 4;
        for (u32 j = n; j--; a -= 4) { store(h, s, a, 4, x[regs[j]]); if (s->bad) return; }
        x[2] -= adj;
        return;
    }
    a = x[2] + adj - 4;
    for (u32 j = n; j--; a -= 4) { got[j] = load(h, s, a, 4); if (s->bad) return; }
    u32 sp = x[2] + adj;
    for (u32 j = 0; j < n; j++) x[regs[j]] = got[j];
    if (k == 0x1C) x[10] = 0;
    x[2] = sp;
    if (k >= 0x1C) s->next = x[1] & ~1u;
}
static void run16(hart *h, step_t *s, u32 i) {
    u32 *x = h->x, f3 = i >> 13, rd = bits(i, 7, 5), rs2 = bits(i, 2, 5), rq = 8 + bits(i, 2, 3), r1 = 8 + bits(i, 7, 3), v, b12 = bits(i, 12, 1), off, imm = sxt(b12 << 5 | rs2, 6);
    switch ((i & 3) << 3 | f3) {
    case 0: v = bits(i, 11, 2) << 4 | bits(i, 7, 4) << 6 | bits(i, 6, 1) << 2 | bits(i, 5, 1) << 3; if (!v) TRAP(2, i); x[rq] = x[2] + v; return;
    case 2: case 6:
        off = bits(i, 10, 3) << 3 | bits(i, 6, 1) << 2 | bits(i, 5, 1) << 6;
        if (f3 == 6) { store(h, s, x[r1] + off, 4, x[rq]); return; }
        v = load(h, s, x[r1] + off, 4); if (!s->bad) x[rq] = v; return;
    case 4: {
        u32 k = bits(i, 10, 2), b6 = bits(i, 6, 1), b5 = bits(i, 5, 1);
        if (b12) TRAP(2, i);
        if (k == 0) { v = load(h, s, x[r1] + (b5 << 1 | b6), 1); if (!s->bad) x[rq] = v; return; }
        if (k == 1) { v = load(h, s, x[r1] + (b5 << 1), 2); if (!s->bad) x[rq] = b6 ? sxt(v, 16) : v; return; }
        if (k == 2) { store(h, s, x[r1] + (b5 << 1 | b6), 1, x[rq]); return; }
        if (b6) TRAP(2, i);
        store(h, s, x[r1] + (b5 << 1), 2, x[rq]);
        return; }
    case 8: wr(h, rd, x[rd] + imm); return;
    case 9: case 13:
        v = s->next;
        s->next = h->pc + sxt(b12 << 11 | bits(i, 11, 1) << 4 | bits(i, 9, 2) << 8 | bits(i, 8, 1) << 10 | bits(i, 7, 1) << 6 | bits(i, 6, 1) << 7 | bits(i, 3, 3) << 1 | bits(i, 2, 1) << 5, 12);
        if (f3 == 1) x[1] = v;
        return;
    case 10: wr(h, rd, imm); return;
    case 11:
        if (!imm) TRAP(2, i);
        if (rd == 2) x[2] += sxt(b12 << 9 | bits(i, 6, 1) << 4 | bits(i, 5, 1) << 6 | bits(i, 3, 2) << 7 | bits(i, 2, 1) << 5, 10);
        else wr(h, rd, imm << 12);
        return;
    case 12: {
        u32 k = bits(i, 10, 2), a = x[r1], b = x[rq], j = bits(i, 5, 2);
        if (k < 2) { if (b12) TRAP(2, i); x[r1] = k ? (u32)((i32)a >> rs2) : a >> rs2; return; }
        if (k == 2) { x[r1] = a & imm; return; }
        if (!b12) { x[r1] = j == 0 ? a - b : j == 1 ? a ^ b : j == 2 ? a | b : a & b; return; }
        if (j == 2) { x[r1] = a * b; return; }
        if (j == 3) switch (bits(i, 2, 3)) { case 0: x[r1] = a & 255; return; case 1: x[r1] = sxt(a, 8); return; case 2: x[r1] = a & 0xFFFF; return; case 3: x[r1] = sxt(a, 16); return; case 5: x[r1] = ~a; return; }
        TRAP(2, i); }
    case 14: case 15:
        if ((x[r1] == 0) == (f3 == 6)) s->next = h->pc + sxt(b12 << 8 | bits(i, 10, 2) << 3 | bits(i, 5, 2) << 6 | bits(i, 3, 2) << 1 | bits(i, 2, 1) << 5, 9);
        return;
    case 16: if (b12) TRAP(2, i); wr(h, rd, x[rd] << rs2); return;
    case 18: if (!rd) TRAP(2, i); v = load(h, s, x[2] + (b12 << 5 | bits(i, 4, 3) << 2 | bits(i, 2, 2) << 6), 4); if (!s->bad) x[rd] = v; return;
    case 22: store(h, s, x[2] + (bits(i, 9, 4) << 2 | bits(i, 7, 2) << 6), 4, x[rs2]); return;
    case 20:
        if (!b12) { if (!rs2) { if (!rd) TRAP(2, i); s->next = x[rd] & ~1u; return; } wr(h, rd, x[rs2]); return; }
        if (!rs2) { if (!rd) TRAP(3, 0); v = s->next; s->next = x[rd] & ~1u; x[1] = v; return; }
        wr(h, rd, x[rd] + x[rs2]);
        return;
    case 21: zcmp(h, s, i); return;
    }
    TRAP(2, i);
}
static u32 fetch16(hart *h, u32 a, u32 *bad) {
    u32 v = 0;
    if (IN(a, 2, RAM, RAM_N)) memcpy(&v, h->ram + (a - RAM), 2);
    else if (IN(a, 2, ROM, ROM_N)) memcpy(&v, h->rom + (a - ROM), 2);
    else *bad = 1;
    return v;
}
static void enter(hart *h, u32 cause, u32 tval, u32 pc, u32 vector) {
    h->mstatus = (h->mstatus & ~0x1888u) | (h->mstatus >> 3 & 1) << 7 | 0x1800;
    h->mepc = pc, h->mcause = cause, h->mtval = tval;
    h->pc = (h->mtvec & ~0xFFu) + vector;
}
// Runs until stop_at, wfi, or `stop`; -> why: 0 time, 1 wfi, 2 stop
int run(hart *h) {
    static const u8 order[18] = {16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 11, 3, 7};
    while (h->now < h->stop_at) {
        if (h->stop) { h->stop = 0; return 2; }
        if (h->nst & 8) {
            if (h->nmi) {
                h->nepc = h->pc, h->ncause = 0x8000001F, h->nst = (h->nst & ~0x1808u) | 0x1800;
                h->pc = (h->mtvec & ~0xFFu) + 4 * 31;
            } else if (h->mstatus & 8 && h->lines & h->mie) {
                u32 p = h->lines & h->mie;
                for (int k = 0; k < 18; k++) if (p >> order[k] & 1) { enter(h, 0x80000000u | order[k], 0, h->pc, 4u * order[k]); break; }
            }
        }
        step_t s = {0, 0, 0, 0};
        u32 bad = 0, lo = fetch16(h, h->pc, &bad), pc = h->pc;
        if (bad) s.bad = 1, s.cause = 1, s.tval = h->pc;
        else if ((lo & 3) == 3) {
            u32 hi = fetch16(h, h->pc + 2, &bad);
            s.next = h->pc + 4;
            if (bad) s.bad = 1, s.cause = 1, s.tval = h->pc + 2;
            else run32(h, &s, lo | hi << 16);
        } else {
            s.next = h->pc + 2;
            run16(h, &s, lo);
        }
        h->now++, h->n_insn++;
        if (s.bad) {
            h->n_trap++, h->last_trap = s.cause, h->last_pc = pc;
            enter(h, s.cause, s.tval, h->pc, 0);
        } else h->pc = s.next;
        if (h->asleep) { h->asleep = 0; return 1; }
    }
    return 0;
}
