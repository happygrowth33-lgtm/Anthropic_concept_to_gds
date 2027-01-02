// sample: the number with the largest logit (of equal ones the lowest). A drafted token is accepted if the next one of its request holds this number.
#include "vec.h"
enum { VOCAB, Q, PIECES, OUTS, TSTEP, LSTEP };
enum { AT_LOGITS, AT_NUMBERS, AT_STEP };
enum { IN_EVENT = 13 };                                 // tokens in an event of type 2

static APART u32 best_of(const u16 *x, u32 n) {
    i32 top = -0x10000;
    u32 at = 0;
    for (u32 i = 0; i < n; i++) {
        const u32 c = x[i];
        i32 v = c & 0x7F80 ? (i32)(c & 0x7FFF) : 0;     // the codes rise with the numbers
        if (c >> 15) v = -v;
        if (v > top) { top = v; at = i; }
    }
    return at;
}

void prog_sample(void) {
    start();
    const u32 *p = g.par, k = g.z.vt_lg + 2, mask = (1u << k) - 1;
    const lay_t l = {p[PIECES], p[OUTS], p[TSTEP], p[LSTEP]};
    fetch_t f;
    fetch_room(&f, &l);
    u32 said = 0;
    group_t q;
    EVENT(0) = 2 | g.z.x << 4 | g.z.y << 8 | g.z.die << 13;
    EVENT(1) = 0;
    EVENT(2) = g.at[AT_STEP] << 10;
    while (next_group(&q)) {
        req_t r[4];
        u32 live = 0;
        for (u32 i = 0; i < 4; i++) { request(q.half, q.v + i, p[Q], &r[i]); live |= r[i].live << i; }
        fetch(&f, &l, q.half, g.at[AT_LOGITS], q.v, live);
        for (u32 i = 0; i < 4; i++) {
            const u32 T = token(q.half, q.v + i);
            u32 best = 0, good = 0;
            if (r[i].live) {
                best = best_of((const u16 *)(f.buf + i * f.pitch), p[VOCAB]);
                if (r[i].tau + 1 < p[Q]) {
                    const u32 slot = ((q.v + i) >> (k + g.z.die_lg) << k | ((q.v + i) & mask)) + 1;
                    good = number_of(g.at[AT_NUMBERS], token(q.half, (slot >> k << g.z.die_lg | g.z.die) << k | (slot & mask))) == best;
                }
            }
            EVENT(3 + said) = best | T << 20 | good << 31;
            if (++said == IN_EVENT) said = 0;           // the last word has sent it
        }
    }
    if (said) while (said < IN_EVENT) EVENT(3 + said++) = ~0u;
}
