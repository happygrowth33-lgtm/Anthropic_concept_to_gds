// lib.c: what all programs share. All sizes of the tokens and of the die come from the register SHAPE, all sizes of the model from the parameter block.
#include "vec.h"
run_t g;
extern u8 heap_start[];
#define HEAP_END 0x1FC00u                               // above it: the stack

void fail(void) { FAIL = 1; for (;;) ; }

u32 take(u32 bytes) {
    const u32 a = g.heap;
    g.heap = up(a + bytes, 256);
    if (g.heap > HEAP_END || bytes > HEAP_END) fail();
    return a;
}

void load(u32 half, u32 addr, u32 ram, u32 bytes) { move(LOAD, OWN, half, addr, (bytes + 255) >> 8, 1, 0, ram, 0); }

void start(void) {
    const u32 s = SHAPE, a = RECORD(5);
    g.z = (shape_t){.x = s & 15, .y = s >> 4 & 31, .die = s >> 9 & 1, .unit = s >> 10 & 3, .half_lg = s >> 14 & 1, .vt_lg = s >> 15 & 3, .die_lg = s >> 17 & 1, .req_lg = s >> 18 & 7, .adder = s >> 24 & 1,
                    .both = s >> 17 & 1 ? BOTH : OWN};
    g.set = a & 255; g.sets = a >> 8 & 255; g.part = a >> 16 & 15; g.parts = a >> 20 & 15; g.flags = a >> 24;
    g.i = g.part;
    g.n = g.parts ? g.sets << g.z.half_lg : 0;
    for (u32 i = 0; i < 6; i++) g.at[i] = RECORD(7 + i);
    g.heap = (u32)heap_start;
    g.num_at = ~0u;
    g.num_buf = take(256);
    const u32 p = take(256);
    g.par = (const u32 *)p;
    load(0, RECORD(6), p, 256);
    moves_done();
}

u32 groups_left(void) { return g.i < g.n ? (g.n - g.i + g.parts - 1) / g.parts : 0; }

u32 next_group(group_t *q) {
    if (g.i >= g.n) return 0;
    q->half = g.i & ((1u << g.z.half_lg) - 1);
    q->v = (((g.set + (g.i >> g.z.half_lg)) << g.z.die_lg | g.z.die) << g.z.vt_lg | (g.z.x - 1)) << 2;
    g.i += g.parts;
    return 1;
}

void request(u32 half, u32 v, u32 q, req_t *r) {
    const u32 k = g.z.vt_lg + 2, slot = v >> (k + g.z.die_lg) << k | (v & ((1u << k) - 1)), rho = slot / q;
    r->live = 0;
    if (rho >> g.z.req_lg) return;
    const u32 w1 = TABLE(half, 4 * rho + 1);
    if (!(w1 >> 31)) return;
    r->live = 1;
    r->tau = slot - rho * q;
    r->pos = (w1 & 0x1FFFFF) + r->tau;
    r->base = TABLE(half, 4 * rho) & 0x1FFFFFF;
    r->cap = TABLE(half, 4 * rho + 3) & 0x7FF;
}

u32 number_of(u32 numbers, u32 T) {
    const u32 w = numbers + (T >> 6 << 2);
    if (w != g.num_at) {
        load(0, w, g.num_buf, 256);
        moves_done();
        g.num_at = w;
    }
    return ((volatile u32 *)g.num_buf)[T & 63] & 0xFFFFF;
}

void clear(u32 a, u32 bytes) {
    for (volatile u32 *p = (volatile u32 *)a, *e = (volatile u32 *)(a + bytes); p < e; p += 4) p[0] = p[1] = p[2] = p[3] = 0;
}

void copy(u32 to, u32 from, u32 bytes) {                // both multiples of 4; the rest of the last 16 bytes goes with it
    volatile u32 *t = (volatile u32 *)to;
    const volatile u32 *f = (const volatile u32 *)from;
    for (u32 *e = (u32 *)(to + (bytes & ~15u)); t < e; t += 4, f += 4) {
        const u32 a = f[0], b = f[1], c = f[2], d = f[3];
        t[0] = a; t[1] = b; t[2] = c; t[3] = d;
    }
    for (u32 i = 0; i < (bytes >> 2 & 3); i++) t[i] = f[i];
    if (bytes & 2) *(volatile u16 *)(to + bytes - 2) = *(const volatile u16 *)(from + bytes - 2);
}

// ---------------------------------------------------------------- numbers that tiles have made
// A piece with whole words, or a line with one piece, stays where the mover puts it. Else the pieces are brought together by the core.
INLINE u32 direct(const lay_t *l) { return l->pieces == 1 || (l->tstep >= 4 && !(l->outs & 127)); }

void fetch_room(fetch_t *f, const lay_t *l) {
    const u32 piece = 2 * l->outs;
    if (direct(l)) {
        f->pitch = l->tstep < 4 ? l->tstep << 6 : up(piece, 256) * l->pieces;
        f->raw = f->buf = take(4 * f->pitch);
    } else {
        f->pitch = up(piece * l->pieces, 64);
        f->buf = take(4 * f->pitch);
        f->raw = take((l->tstep < 4 ? l->tstep << 8 : 4 * up(piece, 256)) * l->pieces);
    }
}

void fetch(const fetch_t *f, const lay_t *l, u32 half, u32 base, u32 v, u32 live) {
    const u32 piece = 2 * l->outs, words = up(piece, 256);
    if (l->tstep < 4) {                                 // the four tokens share the words of a piece
        if (live) move(LOAD, OWN, half, base + v * l->tstep, l->tstep, l->pieces, l->lstep, f->raw, l->tstep << 8);
    } else
        for (u32 k = 0; k < 4; k++) if (live >> k & 1)
            move(LOAD, OWN, half, base + (v + k) * l->tstep, words >> 8, l->pieces, l->lstep, f->raw + k * words * l->pieces, words);
    moves_done();
    if (f->raw == f->buf) return;
    for (u32 k = 0; k < 4; k++) if (live >> k & 1)
        for (u32 i = 0; i < l->pieces; i++)
            copy(f->buf + k * f->pitch + i * piece, l->tstep < 4 ? f->raw + i * (l->tstep << 8) + k * (l->tstep << 6) : f->raw + (k * l->pieces + i) * words, piece);
}

// ---------------------------------------------------------------- lines that go out
u32 line_room(u32 bytes, u32 step) { return step < 4 ? step << 6 : up(bytes, 256); }

void store_lines(u32 half, u32 base, u32 v, u32 step, u32 buf, u32 room, u32 n) {
    if (step < 4) move(STORE, OWN, half, base + v * step, step, 1, 0, buf, 0);
    else move(STORE, OWN, half, base + v * step, room >> 8, n, step, buf, room);
}
