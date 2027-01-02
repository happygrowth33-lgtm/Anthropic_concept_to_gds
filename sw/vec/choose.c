// choose: the k best experts of every token and their gates: into memory and to the engines.
// The hardware router finds the four best and, for k = 4, their gates. For more than four it runs once more without those that are chosen already; the gates of
// any other k are worked out here with the arithmetic of the hardware (sigmoid from the same table, exact division), for the chosen ones only.
#include "vec.h"
#include "num.h"
#include "sigmoid.h"
enum { EXPERTS, K, PIECES, OUTS, TSTEP, LSTEP, CSTEP, Q };
enum { AT_LOGITS, AT_BIAS, AT_CHOICES };
enum { NEVER = 0x800000, LOW_SCORE = 0xC700 };          // bias and score of an expert that must not be chosen again

// sigmoid(x) = w 2^(-13-n) for a BF16 number
static void gate_part(u32 code, u32 *w, u32 *n) {
    const u32 e = code >> 7 & 255, m = e ? ((code & 0x7F) | 0x80) << 4 : 0;
    const u32 sh = 127 + 11 + LOG2E_F - 11 - e, t = e >= 134 ? (1u << 19) - 1 : sh > 31 ? 0 : (m * LOG2E) >> sh;       // |x| log2(e) in units of 2^-11
    const u32 k = t >> 11, c = SIGMOID[(k > SIG_ROWS - 1 ? SIG_ROWS - 1 : k) << 3 | (t >> 8 & 7)];
    const u32 s = ((c >> 10 << 8) + 128 - (c & 1023) * (t & 255)) >> 8;
    if (code >> 15) { *w = s; *n = k; }
    else { *w = 8192 - (k > 31 ? 0 : s >> k); *n = 0; }
}

// (w 2^10) / (total 2^n) as BF16: nearest, ties to even; below 2^-126 it is 0
static u32 ratio(u32 w, u32 total, u32 n) {
    u32 r = w << 10, q = 0;
    i32 e = (i32)(clz(r) - clz(total));                 // not below 0: r is one of the numbers in total
    r <<= e;
    if (r < total) { r <<= 1; e++; }                    // total <= r < 2 total, the ratio is r / total 2^-e
    for (u32 i = 0; i < 8; i++) {
        q <<= 1;
        if (r >= total) { r -= total; q |= 1; }
        r <<= 1;
    }
    e += (i32)n;
    if (e > 126) return 0;
    return (((u32)(126 - e) << 7) + q + (r > total || (r == total && q & 1))) & 0xFFFF;
}

void prog_choose(void) {
    start();
    const u32 *p = g.par, k = p[K], experts = p[EXPERTS], room = line_room(8 * k, p[CSTEP]);
    const lay_t l = {p[PIECES], p[OUTS], p[TSTEP], p[LSTEP]};
    const u32 bias = take(4 * experts), out = take(4 * room), res = take(512), per = k > 4 ? 1 : 2, items = k * per;
    if (k > 8 || experts < k || experts < 4 || experts > 2048) fail();
    fetch_t f;
    fetch_room(&f, &l);
    u32 packets = (groups_left() * 4 + per - 1) / per;
    if (packets > 128) packets = 128;
    const u32 cho = take(64 * packets);
    load(0, g.at[AT_BIAS], bias, 4 * experts);
    u32 *item = (u32 *)cho, *last = 0;                  // next free place; place of the last choice that is not yet on its way
    u32 used = 0;                                       // choices in the open packet
    clear(cho, 64);
    group_t q;
    while (next_group(&q)) {
        u32 live = 0;
        for (u32 i = 0; i < 4; i++) { req_t r; request(q.half, q.v + i, p[Q], &r); live |= r.live << i; }
        fetch(&f, &l, q.half, g.at[AT_LOGITS], q.v, live);
        moves_done();                                   // bias; the choices of the group before
        clear(out, 4 * room);
        const u32 T = token(q.half, q.v);
        if (k == 4) for (u32 i = 0; i < 4; i++) if (live >> i & 1) {
            ROUTE(0) = (f.buf + i * f.pitch) >> 6 | bias >> 6 << 16;
            ROUTE(1) = (experts - 1) | (res + 64 * i) >> 6 << 16;
        }
        while (ROUTES) ;
        for (u32 i = 0; i < 4; i++) {
            if (!(live >> i & 1)) continue;
            volatile u32 *c = (volatile u32 *)(res + 64 * i);                                               // gate, expert << 16, slot << 27
            if (k != 4) {
                volatile u16 *x = (volatile u16 *)(f.buf + i * f.pitch);
                volatile u32 *b = (volatile u32 *)bias;
                u32 who[8], keep_b[4], w[8], n[8], least = ~0u, total = 0;
                ROUTE(0) = (u32)x >> 6 | bias >> 6 << 16;
                ROUTE(1) = (experts - 1) | (u32)c >> 6 << 16;
                while (ROUTES) ;
                for (u32 j = 0; j < 4 && j < k; j++) { who[j] = c[j] >> 16 & 0x7FF; gate_part(x[who[j]], &w[j], &n[j]); }
                if (k > 4) {
                    for (u32 j = 0; j < 4; j++) { keep_b[j] = b[who[j]]; b[who[j]] = NEVER | 0xFF000000u; x[who[j]] = LOW_SCORE; }
                    ROUTE(1) = (experts - 1) | (u32)c >> 6 << 16;
                    while (ROUTES) ;
                    for (u32 j = 4; j < k; j++) { who[j] = c[j - 4] >> 16 & 0x7FF; gate_part(x[who[j]], &w[j], &n[j]); }
                    for (u32 j = 0; j < 4; j++) b[who[j]] = keep_b[j];
                }
                for (u32 j = 0; j < k; j++) if (n[j] < least) least = n[j];
                for (u32 j = 0; j < k; j++) { n[j] -= least; total += n[j] > 31 ? 0 : (w[j] << 10) >> n[j]; }
                for (u32 j = 0; j < k; j++) c[j] = ratio(w[j], total, n[j]) | who[j] << 16 | j << 27;
            }
            if (used == items) {                        // the open packet is full
                used = 0;
                item = (u32 *)(((u32)item + 63) & ~63u);
                if ((u32)item == cho + 64 * packets) {  // so is the room for packets: send them, none of them is the last one
                    move(CHO, g.z.both, 0, 0, packets, 1, 0, cho, 0);
                    moves_done();
                    item = (u32 *)cho;
                }
                clear((u32)item, 64);
            }
            u32 *line = (u32 *)(out + i * room);
            for (u32 j = 0; j < k; j++, item += 2) {
                const u32 lo = c[j], hi = (T + i) | 1u << 13;
                line[2 * j] = item[0] = lo;
                line[2 * j + 1] = item[1] = hi;
            }
            last = item - 2;
            used += k;
        }
        store_lines(q.half, g.at[AT_CHOICES], q.v, p[CSTEP], out, room, 4);
    }
    u32 n = 1;
    if (last) { last[1] |= 1u << 12; n = (((u32)last - cho) >> 6) + 1; }                                    // the mark goes with the last choice
    else ((u32 *)cho)[1] = (g.z.die << g.z.vt_lg | (g.z.x - 1)) << (g.z.half_lg + 2) | 1u << 12;            // no choice: the mark alone, with the token that names the sender
    move(CHO, g.z.both, 0, 0, n, 1, 0, cho, 0);
}
