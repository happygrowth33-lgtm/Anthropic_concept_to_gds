// forward: r' = r + addends in their order (FP32, rounded to BF16 at the end); operands x = norm(r', gain) in E4M3; on demand the same in FP4 to the engines
#include "vec.h"
#include "num.h"
enum { D, RSTEP, XSTEP, NADD, ATSTEP, ASTRIDE, DEPS_E, DEPS_M, ABASE, ALEN, PER_STACK, CSTEP, K };
enum { AT_R, AT_OUT, AT_ADD, AT_X, AT_GAIN, AT_CHOICES };
enum { FL_STORE = 1, FL_ACT = 2 };

// one addend: the sum of two BF16 numbers is exact in 24 bits, or the smaller one does not count at all; so it is rounded only once
static APART void sum1(u16 *r, const u16 *a, u32 n) {
    for (u16 *end = r + n; r < end; r++, a++) {
        u32 x = *r, y = *a;
        if ((x & 0x7FFF) < (y & 0x7FFF)) { const u32 t = x; x = y; y = t; }
        const u32 ey = y >> 7 & 255;
        if (!ey) { *r = (u16)(x & 0x7F80 ? x : 0); continue; }
        i32 e = (i32)(x >> 7 & 255);
        const u32 d = (u32)e - ey;
        if (d > 16) { *r = (u16)x; continue; }
        u32 m = ((x & 0x7F) | 0x80) << 23;              // the hidden one at bit 30
        const u32 b = (((y & 0x7F) | 0x80) << 23) >> d;
        if ((x ^ y) & 0x8000) {
            m -= b;
            if (!m) { *r = 0; continue; }
            const u32 s = clz(m) - 1;
            m <<= s; e -= (i32)s;
            if (e <= 0) { *r = 0; continue; }
        } else {
            m += b;
            if ((i32)m < 0) { m = m >> 1 | (m & 1); e++; }
        }
        const u32 c = ((u32)(e - 1) << 7) + ((m + 0x3FFFFF + (m >> 23 & 1)) >> 23);
        *r = (u16)((x & 0x8000) | (__builtin_expect(c >= 0x7F80, 0) ? 0x7F7F : c));
    }
}
static APART void sum2(u16 *r, const u16 *a, const u16 *b, u32 n) {
    for (u16 *end = r + n; r < end; r++, a++, b++) *r = (u16)narrow(fadd(fadd(wide(*r), wide(*a)), wide(*b)));
}
static APART void sums(u16 *r, const u16 *const *a, u32 na, u32 n) {
    for (u32 j = 0; j < n; j++) {
        u32 x = wide(r[j]);
        for (u32 i = 0; i < na; i++) x = fadd(x, wide(a[i][j]));
        r[j] = (u16)narrow(x);
    }
}

// r = r + the addends i of a (step bytes apart) whose bit is set in on. The sum unit takes whole lines of 256 bytes
static void add(u32 r, u32 a, u32 step, u32 on, u32 bytes, u32 unit) {
    if (unit) {
        SUM(0) = r >> 6 | ((bytes - 1) >> 8) << 16;
        SUM(1) = a >> 6 | step >> 6 << 16;
        SUM(2) = on;
        return;
    }
    const u16 *p[32];
    u32 n = 0;
    for (; on; on >>= 1, a += step) if (on & 1) p[n++] = (const u16 *)a;
    if (n == 1) sum1((u16 *)r, p[0], bytes >> 1); else if (n == 2) sum2((u16 *)r, p[0], p[1], bytes >> 1); else sums((u16 *)r, p, n, bytes >> 1);
}

void prog_forward(void) {
    start();
    const u32 *p = g.par, n = p[D], bytes = 2 * n, nadd = p[NADD], act = g.flags & FL_ACT, deps = p[DEPS_E] << 8 | p[DEPS_M];
    const u32 rroom = line_room(bytes, p[RSTEP]), xroom = line_room(n, p[XSTEP]), aroom = up(bytes, 256), whole = p[RSTEP] >= 4 && p[XSTEP] >= 4;
    if (nadd > 32 || n & 7 || (act && n & 127)) fail();
    const u32 gain = take(bytes), croom = p[PER_STACK] && nadd ? line_room(8 * p[K], p[CSTEP]) : 0, cho = croom ? take(4 * croom) : 0;
    const u32 unit = g.z.adder && !(rroom & 255), all = nadd == 32 ? ~0u : (1u << nadd) - 1;
    // four tokens at once if there is room for them, else one; the addends in pieces that fit
    u32 many = 4;
    if (whole && g.heap + 4 * (rroom + xroom + (act ? n : 0) + nadd * aroom) > 0x1FC00) many = 1;
    const u32 rbuf = take(many * rroom), xbuf = take(many * xroom), fbuf = act ? take(many * n) : 0;
    u32 chunk = aroom;
    while (many * nadd * chunk > 0x1FC00 - g.heap) { if (chunk == 256) fail(); chunk = up(chunk >> 1, 256); }
    const u32 abuf = nadd ? take(many * nadd * chunk) : 0;
    load(0, g.at[AT_GAIN], gain, bytes);
    group_t q;
    while (next_group(&q)) for (u32 k0 = 0; k0 < 4; k0 += many) {
        const u32 v = q.v + k0;
        moves_done();                                   // of the tokens before
        if (p[RSTEP] < 4) move(LOAD, OWN, q.half, g.at[AT_R] + v * p[RSTEP], p[RSTEP], 1, 0, rbuf, 0);
        else move(LOAD, OWN, q.half, g.at[AT_R] + v * p[RSTEP], rroom >> 8, many, p[RSTEP], rbuf, rroom);
        u32 on[4] = {all, all, all, all};
        if (cho) {                                      // only stacks that one of the token's choices names
            if (!k0) {
                if (p[CSTEP] < 4) move(LOAD, OWN, q.half, g.at[AT_CHOICES] + v * p[CSTEP], p[CSTEP], 1, 0, cho, 0);
                else move(LOAD, OWN, q.half, g.at[AT_CHOICES] + v * p[CSTEP], croom >> 8, 4, p[CSTEP], cho, croom);
                moves_done();
            }
            for (u32 k = 0; k < many; k++) {
                const volatile u32 *c = (const volatile u32 *)(cho + (k0 + k) * croom);
                on[k] = 0;
                for (u32 i = 0; i < p[K]; i++) if (c[2 * i + 1] >> 13 & 1) on[k] |= 1u << (c[2 * i] >> 16 & 0x7FF) / p[PER_STACK];
                on[k] &= all;
            }
        }
        u32 owed = many;                                // tokens whose norm has not been started; it needs the whole sum
        #define NORM_OF(k) norm(F_E4M3 | (act ? F_FP4 : 0), deps, gain, rbuf + (k) * rroom, n, 1, xbuf + (k) * xroom, fbuf + (k) * n, 0, 0, 0, 0)
        if (xroom != n) clear(xbuf, many * xroom);
        for (u32 off = 0; nadd && off < bytes; off += chunk) {
            const u32 size = bytes - off < chunk ? bytes - off : chunk;
            for (u32 i = 0; i < nadd; i++) for (u32 k = 0, m; k < many; k += m) {         // neighbours that need the same addend share a move
                for (m = 0; k + m < many && on[k + m] >> i & 1; m++) ;
                if (!m) { m = 1; continue; }
                move(LOAD, OWN, q.half, g.at[AT_ADD] + (v + k) * p[ATSTEP] + i * p[ASTRIDE] + (off >> 6), (size + 255) >> 8, m, p[ATSTEP], abuf + (i * many + k) * chunk, chunk);
            }
            moves_done();
            for (u32 k = 0; k < many; k++) {
                add(rbuf + k * rroom + off, abuf + k * chunk, many * chunk, on[k], size, unit);
                if (k && size == bytes && rroom == bytes) { NORM_OF(k - 1); owed--; }                            // the start of this sum has waited for the one before
            }
            while (g.z.adder && SUMS) ;
        }
        moves_done();                                   // without addends nobody has waited for r yet
        if (rroom != bytes) for (u32 k = 0; k < many; k++) clear(rbuf + k * rroom + bytes, rroom - bytes);       // the rest of a line is zero, whatever stood there
        if (g.flags & FL_STORE) store_lines(q.half, g.at[AT_OUT], v, p[RSTEP], rbuf, rroom, many);
        for (u32 k = many - owed; k < many; k++) NORM_OF(k);
        norms_done();
        store_lines(q.half, g.at[AT_X], v, p[XSTEP], xbuf, xroom, many);
        if (act) move(ACT, g.z.both, 0, p[ABASE] + token(q.half, v) * p[ALEN], n >> 7, many, p[ALEN], fbuf, n);
    }
}
