// embed: the line of the table that belongs to the number of a token; zeros if nobody asks for the token
#include "vec.h"
enum { D, TSTEP, RSTEP, Q };
void prog_embed(void) {
    start();
    const u32 *p = g.par, bytes = 2 * p[D], room = line_room(bytes, p[RSTEP]), numbers = g.at[0], table = g.at[1], out = g.at[2];
    const u32 whole = p[TSTEP] >= 4 && p[RSTEP] >= 4 && !(bytes & 255);
    const u32 buf = take(4 * room), raw = whole ? 0 : take(4 * up(bytes + 192, 256));
    group_t q;
    while (next_group(&q)) {
        u32 at[4], live = 0;
        for (u32 k = 0; k < 4; k++) {
            req_t r;
            request(q.half, q.v + k, p[Q], &r);
            if (!r.live) continue;
            live |= 1u << k;
            at[k] = table + number_of(numbers, token(q.half, q.v + k)) * p[TSTEP];
        }
        moves_done();                                   // of the group before
        for (u32 k = 0; k < 4; k++) {
            if (!whole || !(live >> k & 1)) clear(buf + k * room, room);
            if (!(live >> k & 1)) continue;
            if (whole) load(0, at[k], buf + k * room, bytes);
            else load(0, at[k] & ~3u, raw + k * up(bytes + 192, 256), ((at[k] & 3) << 6) + bytes);
        }
        moves_done();
        if (!whole) for (u32 k = 0; k < 4; k++) if (live >> k & 1) copy(buf + k * room, raw + k * up(bytes + 192, 256) + ((at[k] & 3) << 6), bytes);
        store_lines(q.half, out, q.v, p[RSTEP], buf, room, 4);
    }
}
