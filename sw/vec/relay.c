// relay: results of one matrix (or of the attention) become operands in E4M3, with a norm if there is a gain. A line without a request is not read and becomes zeros
#include "vec.h"
enum { Q, PIECES, OUTS, TSTEP, LSTEP, XSTEP, XLSTEP, EXP, DEPS_E, DEPS_M };
enum { AT_Y, AT_X, AT_GAIN };

void prog_relay(void) {
    start();
    const u32 *p = g.par, deps = p[DEPS_E] << 8 | p[DEPS_M], outs = p[OUTS], pieces = p[PIECES], n = pieces * outs, slot = p[XLSTEP] << 6, room = line_room(pieces * slot, p[XSTEP]);
    const lay_t l = {pieces, outs, p[TSTEP], p[LSTEP]};
    const i32 exp = (i32)p[EXP];
    const u32 plain = g.at[AT_GAIN] == 0, gain = plain ? 0 : take(2 * n), out = take(4 * room);
    const u32 dense = outs == slot, split = plain && !(outs & 31), side = dense || split ? 0 : take(4 * up(n, 64));       // side: one line of codes without gaps
    if (exp > 31 || exp < -32 || n & 7) fail();
    fetch_t f;
    fetch_room(&f, &l);
    if (!plain) load(0, g.at[AT_GAIN], gain, 2 * n);
    group_t q;
    while (next_group(&q)) {
        u32 live = 0;
        for (u32 k = 0; k < 4; k++) { req_t r; request(q.half, q.v + k, p[Q], &r); live |= r.live << k; }
        fetch(&f, &l, q.half, g.at[AT_Y], q.v, live);
        moves_done();
        if (!dense || room != pieces * slot || live != 15) clear(out, 4 * room);
        for (u32 k = 0; k < 4; k++) if (live >> k & 1) {
            const u32 src = f.buf + k * f.pitch, dst = out + k * room;
            if (dense) norm(F_E4M3, deps, gain, src, n, 1, dst, 0, plain, 0, 0, exp);
            else if (split) for (u32 i = 0; i < pieces; i++) norm(F_E4M3, deps, 0, src + 2 * outs * i, outs, 1, dst + i * slot, 0, 1, 0, 0, exp);
            else norm(F_E4M3, deps, gain, src, n, 1, side + k * up(n, 64), 0, plain, 0, 0, exp);
        }
        norms_done();
        if (side) for (u32 k = 0; k < 4; k++) if (live >> k & 1)
            for (u32 i = 0; i < pieces; i++) copy(out + k * room + i * slot, side + k * up(n, 64) + i * outs, outs);
        store_lines(q.half, g.at[AT_X], q.v, p[XSTEP], out, room, 4);
    }
}
