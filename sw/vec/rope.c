// rope: norm and rotation of the queries, and the new entry of the list of keys, at the position of the token. No request: the queries are zeros, no entry is written.
#include "vec.h"
enum { HEADS, Q, QPIECES, QOUTS, QTSTEP, QLSTEP, KPIECES, KOUTS, KTSTEP, KLSTEP, QSTEP, KESIZE, DEPS_E, DEPS_M };
enum { AT_YQ, AT_YK, AT_Q, AT_GAIN_Q, AT_GAIN_K, AT_KOFF };
enum { LEN = 256 };                                     // numbers of a query and of a key

void prog_rope(void) {
    start();
    const u32 *p = g.par, deps = p[DEPS_E] << 8 | p[DEPS_M], line = p[HEADS] * LEN, room = line_room(line, p[QSTEP]);
    const lay_t ql = {p[QPIECES], p[QOUTS], p[QTSTEP], p[QLSTEP]}, kl = {p[KPIECES], p[KOUTS], p[KTSTEP], p[KLSTEP]};
    const u32 gq = take(2 * LEN), gk = take(2 * LEN), out = take(4 * room), key = take(4 * LEN);
    fetch_t fq, fk;
    fetch_room(&fq, &ql);
    fetch_room(&fk, &kl);
    load(0, g.at[AT_GAIN_Q], gq, 2 * LEN);
    load(0, g.at[AT_GAIN_K], gk, 2 * LEN);
    group_t q;
    while (next_group(&q)) {
        req_t r[4];
        u32 live = 0;
        for (u32 k = 0; k < 4; k++) { request(q.half, q.v + k, p[Q], &r[k]); live |= r[k].live << k; }
        fetch(&fq, &ql, q.half, g.at[AT_YQ], q.v, live);         // waits for the stores of the group before, too
        fetch(&fk, &kl, q.half, g.at[AT_YK], q.v, live);
        if (room != line) clear(out, 4 * room);
        for (u32 k = 0; k < 4; k++) {
            if (!(live >> k & 1)) { clear(out + k * room, room); continue; }
            norm(F_E4M3 | F_SAME, deps, gq, fq.buf + k * fq.pitch, LEN, p[HEADS], out + k * room, 0, 0, 1, r[k].pos, 0);
            norm(F_E4M3, deps, gk, fk.buf + k * fk.pitch, LEN, 1, key + k * LEN, 0, 0, 1, r[k].pos, 0);
        }
        norms_done();
        for (u32 k = 0; k < 4; k++) if (live >> k & 1)
            move(STORE, OWN, q.half, ((r[k].base + g.at[AT_KOFF] * r[k].cap) << 6) + r[k].pos * p[KESIZE], 1, 1, 0, key + k * LEN, 0);
        store_lines(q.half, g.at[AT_Q], q.v, p[QSTEP], out, room, 4);
    }
}
