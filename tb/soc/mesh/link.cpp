// One link alone: two clocks of the same period with any phase, a phase that moves while words flow, jitter, wires of different length, resets in any order.
//   link seed=1 cycles=200000 mode=flow|limit|reset|rate|forced move=1760 ...
// Reference: a queue of the words that were given in on one side; exactly these have to come out on the other one, in this order.
#include "bench.h"
#include "Vtb_link.h"

#ifndef W
#define W 96
#endif
#ifndef HW
#define HW 32
#endif
#ifndef KIND
#define KIND 0
#endif
#ifndef DEPTH
#define DEPTH 12
#endif
#ifndef OQ
#define OQ 4
#endif
#ifndef LGD
#define LGD 4
#endif
#ifndef REPS
#define REPS 0
#endif
static constexpr int NW = (W + 31) / 32, PLACES = (KIND ? 1 << LGD : DEPTH) + OQ;       // words that a link takes when nobody reads

struct Wires {                                                          // what one side sends, as its neighbour sees it: every wire has its own delay
    struct Shot { u64 t; bool v, cr; u32 d[NW + 1]; };
    std::deque<Shot> past;                                              // newest last
    std::vector<int> late;                                              // ps, per wire: data, then v, then cr
    int clk_late = 0;
    std::deque<std::pair<u64, bool>> clk;                               // edges of the clock on their way
};

struct Cfg {
    u64 cycles = 100000;
    double phase0 = 0, phase1 = 0, move_lo = 0, move_hi = 0, rate = .5, period1 = 1000;
    int jitter = 0, duty = 0, delay = 60, skew = 0, setup = 25, hold = 10;
    int fwd = 0;                                                        // 1: the far phase goes straight to move_hi (or move_lo), no way back
    int start0 = 0, start1 = 0;
    u64 rst0 = 20000, rst1 = 20000, clk0_on = 0, clk1_on = 0;           // ps
    u64 rep0 = 20000, rep1 = 20000;                                     // end of the reset of the stations on the way to side 0 and 1 (if there are any)
    int busy = 0;                                                       // 0 random bursts, 1 always
    bool full_rate = true;                                              // after the traffic the link has to carry a word per cycle again, or credits are lost
    u64 settle = 300;                                                   // cycles without moving
    int luck = 0;                                                       // another chance for the synchronisers, the same traffic
};
struct Got {
    Faults f;
    u64 words = 0, first_word = 0, lat_min = ~0ull, lat_max = 0, age_min = ~0ull, age_max = 0, dage_min = ~0ull, rate_words = 0, rate_cycles = 0, open_max = 0;
    double lat_sum = 0;
    u64 trace = 0;                                                      // when which word came out: the same number, the same run
    int stat0 = 0, stat1 = 0, asserts = 0;
    bool warned = false;
};

static Got run(const Cfg &c, u64 seed) {
    Rnd r(seed);
    Got g;
    VerilatedContext ctx;
    stops = 0;
    ctx.randSeed(int(r.below(1u << 30)) + 1 + c.luck);
    ctx.randReset(2);
    Vtb_link top(&ctx);
    Clock ck[2];
    for (int s = 0; s < 2; s++) {
        ck[s].phase = 2000 + (s ? c.phase1 : c.phase0);
        ck[s].jitter = c.jitter; ck[s].duty = c.duty; ck[s].rate = c.rate;
        ck[s].period = s ? c.period1 : 1000;
        ck[s].start(r, double(s ? c.clk1_on : c.clk0_on));
        ck[s].rate = 0;
    }
    Wires w[2];                                                         // w[s]: from side s to the other one
    for (int s = 0; s < 2; s++) {
        w[s].clk_late = c.delay;
        for (int b = 0; b < W + 2; b++) w[s].late.push_back(c.delay + (c.skew ? r.range(-c.skew, c.skew) : 0));
    }
    struct Side {
        u64 sent = 0, taken = 0, serial = 0, mode_end = 0;
        int p_send = 50, p_take = 50;
        std::deque<std::pair<u64, u64>> way;                            // words under way: number, time given in
        std::deque<u64> wrote;                                          // when each word that is in the queue of this side was written
        std::deque<std::pair<u64, u64>> seen;                           // announced by a_valid, not yet popped: number, time of the write
        u64 announced = 0;
        bool up = false;
    } sd[2];
    top.clk = 0; top.rst_ni = 3; top.rep_rst_n = 3; top.t_valid = 0; top.r_pop = 0; top.li_clk = 0; top.li_v = 0; top.li_cr = 0;
    top.start = c.start0 | c.start1 << 3;
    memset(lane(top.t_d), 0, sizeof top.t_d); memset(lane(top.li_d), 0, sizeof top.li_d);
    {
        Mute off;                                                       // what the registers hold before the first reset is chance, so assertions mean nothing here
        top.eval();
        for (int k = 0; k < 24; k++) { top.clk = top.clk ? 0 : 3; top.li_clk = top.clk ? 0 : 3; top.eval(); }
    }
    top.rst_ni = 0; top.rep_rst_n = 0;                                   // A reset works without a clock; in a simulation it needs an edge at every register, also behind the reset synchronisers. Hence the cycles before.
    top.eval();
    stops = 0;
    int lo_clk = top.lo_clk;
    const u64 awake = std::max({c.rst0, c.rst1, REPS ? c.rep0 : 0, REPS ? c.rep1 : 0}) + std::max(c.clk0_on, c.clk1_on);
    const u64 end = u64(double(c.cycles) * 1000) + awake, calm = awake + c.settle * 1000;
    const u64 drain = end + 2000000, meter = 1000000;                   // afterwards: nothing new for 2 us, all has to be out; then 1 us at full speed
    const u64 full = drain + meter + 200000;                            // then nobody reads for 200 cycles: every place has to be used, no more
    u64 rst_t[4] = {c.rst0, c.rst1, c.rep0, c.rep1}, now = 0;
    bool moving = false;
    int errs = 0;
    const u32 dmask = W % 32 ? (1u << W % 32) - 1 : ~0u;
    while (now < drain + 2 * meter) {
        // next event: an edge of one of the clocks, an edge of a clock on the wires, the end of a reset
        u64 t = std::min(ck[0].next(), ck[1].next());
        for (int s = 0; s < 2; s++) {
            if (!w[s].clk.empty()) t = std::min(t, w[s].clk.front().first);
        }
        for (u64 e : rst_t) if (e) t = std::min(t, e);
        now = t;
        ctx.time(now);
        if (!moving && now >= calm) {
            moving = true;
            ck[1].rate = c.rate; ck[1].lo = c.move_lo; ck[1].hi = c.move_hi; ck[1].free = !c.fwd;
            ck[1].goal = c.fwd ? (c.move_hi > 0 ? c.move_hi : c.move_lo) : r.one_in(2) ? c.move_hi : c.move_lo;
        }
        for (int s = 0; s < 4; s++) if (rst_t[s] && rst_t[s] == now) { rst_t[s] = 0; if (s < 2) top.rst_ni = top.rst_ni | 1 << s; else top.rep_rst_n = top.rep_rst_n | 1 << (s - 2); }
        // clocks on the wires: what stands on the other wires at this moment is what the register takes
        for (int s = 0; s < 2; s++)
            while (!w[s].clk.empty() && w[s].clk.front().first == now) {
                const bool up = w[s].clk.front().second;
                w[s].clk.pop_front();
                const int to = 1 - s;
                top.li_clk = (top.li_clk & ~(1 << to)) | up << to;
                if (!up) continue;
                u32 d[NW + 1] = {0};
                bool v = false, cr = false;
                auto value = [&](int b) -> int {                        // the wire b at the time of the edge; a change inside the set-up or hold time gives anything
                    const i64 late = w[s].late[size_t(b)];
                    int out = 0, before = -1;
                    for (size_t k = 0; k < w[s].past.size(); k++) {
                        const auto &h = w[s].past[k];
                        const i64 at = i64(h.t) + late;
                        const int x = b == W ? h.v : b == W + 1 ? h.cr : int(h.d[b >> 5] >> (b & 31) & 1);
                        if (at > i64(now) - c.setup && at < i64(now) + c.hold && before >= 0 && before != x) return int(r.below(2));
                        if (at <= i64(now)) out = x;
                        before = x;
                    }
                    return out;
                };
                bool easy = true;                                       // no wire changes near this edge: take the word as a whole
                const Wires::Shot *q = nullptr;
                const int band = c.skew + std::max(c.setup, c.hold) + 2;
                for (auto &h : w[s].past) {
                    const i64 at = i64(h.t) + c.delay;
                    if (at > i64(now) - band && at < i64(now) + band) easy = false;
                    if (at <= i64(now)) q = &h;
                }
                if (easy) { if (q) { memcpy(d, q->d, sizeof(u32) * NW); v = q->v; cr = q->cr; } }
                else {
                    for (int b = 0; b < W; b++) d[b >> 5] |= u32(value(b)) << (b & 31);
                    v = value(W); cr = value(W + 1);
                }
                for (int k = 0; k < W; k += 32) put(lane(top.li_d), to * W + k, std::min(32, W - k), d[k >> 5]);
                top.li_v = (top.li_v & ~(1 << to)) | v << to;
                top.li_cr = (top.li_cr & ~(1 << to)) | cr << to;
                if (v && top.rst_no >> to & 1) sd[to].wrote.push_back(now);
            }
        // own clocks
        int rose = 0;
        for (int s = 0; s < 2; s++) if (ck[s].next() == now) {
            if (!ck[s].level) rose |= 1 << s;
            ck[s].turn();
            top.clk = (top.clk & ~(1 << s)) | int(ck[s].level) << s;
        }
        for (int s = 0; s < 2; s++) if (rose >> s & 1 && top.rst_no >> s & 1) {     // what the tile sees just before its edge
            Side &me = sd[s], &he = sd[1 - s];
            if (top.t_valid >> s & top.t_ready >> s & 1) {
                me.way.push_back({me.serial++, now});
                g.open_max = std::max<u64>(g.open_max, me.way.size());
                me.sent++;
            }
            if (top.r_pop >> s & 1) {                                   // the bench pops only while r_valid
                if (he.way.empty()) g.f.add(now, "word from nowhere", "side " + std::to_string(s));
                else {
                    const auto e = he.way.front();
                    he.way.pop_front();
                    u32 d[NW + 1];
                    for (int k = 0; k < W; k += 32) d[k >> 5] = u32(get(lane(top.r_d), s * W + k, std::min(32, W - k)));
                    const int bad = differs(d, 0, W, (seed << 20) + (e.first << 1 | u64(1 - s)));
                    if (bad >= 0) g.f.add(now, "wrong word", "side " + std::to_string(s) + " word " + std::to_string(e.first) + " bit " + std::to_string(bad));
                    const u64 lat = now - e.second;
                    g.lat_min = std::min(g.lat_min, lat); g.lat_max = std::max(g.lat_max, lat); g.lat_sum += double(lat);
                    if (!me.seen.empty()) { g.dage_min = std::min(g.dage_min, now - me.seen.front().second); me.seen.pop_front(); }
                }
                me.taken++;
                g.trace = Rnd::mix(g.trace ^ now << 1 ^ u64(s));
                g.words++;
                if (!g.first_word) g.first_word = now;
                if (now >= drain + 100000 && now < drain + 100000 + meter) g.rate_words++;
            }
            if (top.a_valid >> s & 1) {                                 // the header is taken at this edge
                if (me.wrote.empty()) g.f.add(now, "announced before it was written", "side " + std::to_string(s));
                else {
                    const u64 at = me.wrote.front();
                    me.wrote.pop_front();
                    g.age_min = std::min(g.age_min, now - at); g.age_max = std::max(g.age_max, now - at);
                    me.seen.push_back({me.announced, at});
                    u32 h[(HW + 31) / 32 + 1], ref[NW + 1] = {0};
                    for (int k = 0; k < HW; k += 32) h[k >> 5] = u32(get(lane(top.a_h), s * HW + k, std::min(32, HW - k)));
                    fill(ref, 0, W, (seed << 20) + (me.announced << 1 | u64(1 - s)));
                    for (int k = 0; k < HW; k += 32) if (h[k >> 5] != u32(get(ref, W - HW + k, std::min(32, HW - k)))) { g.f.add(now, "wrong header", "side " + std::to_string(s) + " word " + std::to_string(me.announced)); break; }
                }
                me.announced++;
            }
        }
        top.eval();
        for (int s = 0; s < 2; s++) if (rose >> s & 1) {
            w[s].past.push_back({});
            auto &h = w[s].past.back();
            h.t = now; h.v = top.lo_v >> s & 1; h.cr = top.lo_cr >> s & 1;
            for (int k = 0; k < W; k += 32) h.d[k >> 5] = u32(get(lane(top.lo_d), s * W + k, std::min(32, W - k)));
            while (w[s].past.size() > 6 + size_t(c.delay + c.skew) / 1000) w[s].past.pop_front();
        }
        for (int s = 0; s < 2; s++) if ((top.lo_clk ^ lo_clk) >> s & 1) w[s].clk.push_back({now + u64(w[s].clk_late), top.lo_clk >> s & 1});
        lo_clk = top.lo_clk;
        // what the tile does after its edge
        for (int s = 0; s < 2; s++) if (rose >> s & 1) {
            Side &me = sd[s];
            if (now >= me.mode_end) {
                static const int P[] = {0, 100, 100, 50, 10, 90};
                me.p_send = P[r.below(6)]; me.p_take = P[1 + r.below(5)];
                me.mode_end = now + 1000 * u64(r.range(5, 300));
            }
            const bool flat_out = now >= drain || c.busy;
            const bool more = now < end || now >= drain;
            if (!(top.t_valid >> s & 1) || top.t_ready >> s & 1 || true) {          // valid may come and go: the port must not count on it
                const bool v = more && now < full + 200000 && (flat_out || int(r.below(100)) < me.p_send) && top.rst_no >> s & 1;
                top.t_valid = (top.t_valid & ~(1 << s)) | v << s;
                u32 d[NW + 1];
                if (v) fill(d, 0, W, (seed << 20) + (me.serial << 1 | u64(s)));
                else for (auto &x : d) x = u32(r.next());
                for (int k = 0; k < W; k += 32) put(lane(top.t_d), s * W + k, std::min(32, W - k), d[k >> 5] & (k + 32 > W ? dmask : ~0u));
            }
            const bool take = (now < full || now >= full + 200000) && (now > end || flat_out || int(r.below(100)) < me.p_take) && top.r_valid >> s & 1;
            if (now >= full + 190000 && now < full + 192000 && me.way.size() != size_t(PLACES)) g.f.add(now, "places lost or invented", "side " + std::to_string(s) + ": " + std::to_string(me.way.size()) + " words wait, not " + std::to_string(PLACES));
            top.r_pop = (top.r_pop & ~(1 << s)) | take << s;
        }
        if (stops != errs) {
            if (!errs) g.f.add(now, "assertion of the RTL", "see the line above");
            errs = stops;
        }
        if (g.f.sum() > 20 || errs > 50) break;
    }
    for (int s = 0; s < 2; s++) if (!sd[s].way.empty() && g.f.sum() == 0) g.f.add(now, "words lost", "side " + std::to_string(s) + ": " + std::to_string(sd[s].way.size()) + " did not arrive");
    if (!g.words && !g.f.sum()) g.f.add(now, "nothing arrived", "the link did not start");
    if (!g.f.sum() && c.full_rate && c.period1 == 1000 && g.rate_words < 2 * meter / 1000 - 2) g.f.add(now, "slower after the traffic", std::to_string(g.rate_words) + " of 2000 words: credits lost");
    g.rate_cycles = meter / 1000;
    g.warned = (top.stat | top.stat >> 8) >> 7 & 1;
    g.stat0 = top.stat & 255; g.stat1 = top.stat >> 8 & 255;
    g.asserts = errs;
    top.final();
    return g;
}

int main(int argc, char **argv) {
    Opt o(argc, argv);
    const std::string mode = o.str("mode", "flow");
    const u64 seed = u64(o.i("seed", 1));
    Rnd r(seed + 77);
    Cfg c;
    c.cycles = u64(o.i("cycles", 100000));
    c.jitter = int(o.i("jitter", 20)); c.duty = int(o.i("duty", 30)); c.skew = int(o.i("skew", 300)); c.delay = int(o.i("delay", 400));
    c.rate = o.num("rate", .5);
    c.period1 = o.num("period1", 1000);
    c.full_rate = o.i("full", 1);                                       // 0: a queue too short for the way, on purpose
    const double L = o.num("move", 1760) - 4 * c.jitter - 2 * c.duty;    // jitter of both clocks and of the falling edge, at the start one way and later the other way, belong to the movement
    Json j;
    j.t("bench", "link").t("mode", mode).n("seed", double(seed));
    if (mode == "flow") {                                               // any start phase, moves inside the allowed range in both directions, random traffic
        c.phase0 = r.range(0, 999); c.phase1 = r.range(0, 999);
        c.move_hi = r.one_in(2) ? L : 0; c.move_lo = c.move_hi > 0 ? 0 : -L;   // the whole way between both ends is L
        if (o.i("both", 0)) { c.move_hi = L; c.move_lo = -L; }
        c.rst0 = 5000 + u64(r.range(0, 40000)); c.rst1 = 5000 + u64(r.range(0, 40000)); c.rep0 = 5000 + u64(r.range(0, 40000)); c.rep1 = 5000 + u64(r.range(0, 40000));
        Got g = run(c, seed);
        j.n("cycles", double(c.cycles)).n("words", double(g.words)).n("faults", double(g.f.sum())).n("asserts", g.asserts).t("first", g.f.first)
            .n("age_min_ps", double(g.age_min)).n("age_max_ps", double(g.age_max)).n("data_age_min_ps", double(g.dage_min)).n("lat_min_ps", double(g.lat_min)).n("open_max", double(g.open_max))
            .n("rate", double(g.rate_words) / 2 / double(g.rate_cycles)).n("move_from", c.move_lo).n("move_to", c.move_hi);
        j.end();
        return g.f.sum() ? 1 : 0;
    }
    if (mode == "reset") {                                              // many short runs: resets and clocks start at any time and in any order
        const int runs = int(o.i("runs", 300));
        u64 bad = 0, words = 0, slow = 0;
        std::string first;
        for (int k = 0; k < runs; k++) {
            c.cycles = 400;
            c.phase0 = r.range(0, 999); c.phase1 = r.range(0, 999);
            c.rst0 = u64(r.range(1000, r.one_in(3) ? 6000 : 200000)); c.rst1 = u64(r.range(1000, r.one_in(3) ? 6000 : 200000));
            c.rep0 = u64(r.range(1000, r.one_in(3) ? 6000 : 200000)); c.rep1 = u64(r.range(1000, r.one_in(3) ? 6000 : 200000));
            c.clk0_on = r.one_in(3) ? u64(r.range(0, 100000)) : 0; c.clk1_on = r.one_in(3) ? u64(r.range(0, 100000)) : 0;
            c.settle = 0; c.move_hi = 0; c.move_lo = 0; c.busy = r.one_in(3);
            Got g = run(c, seed * 1000 + u64(k));
            words += g.words;
            if (g.first_word) slow = std::max(slow, g.first_word - std::max({c.rst0, c.rst1, c.clk0_on, c.clk1_on, REPS ? c.rep0 : 0, REPS ? c.rep1 : 0}));
            if (g.f.sum()) {
                bad++;
                if (first.empty()) first = g.f.first + " (resets " + std::to_string(c.rst0) + " " + std::to_string(c.rst1) + (REPS ? " stations " + std::to_string(c.rep0) + " " + std::to_string(c.rep1) : "") + ", clocks " + std::to_string(c.clk0_on) + " " + std::to_string(c.clk1_on) + ")";
                printf("run %d: resets %llu %llu clocks %llu %llu phases %.0f %.0f: %s\n", k, (unsigned long long)c.rst0, (unsigned long long)c.rst1, (unsigned long long)c.clk0_on, (unsigned long long)c.clk1_on, c.phase0, c.phase1, g.f.first.c_str());
            }
        }
        j.n("runs", runs).n("words", double(words)).n("faults", double(bad)).t("first", first).n("slowest_start_ps", double(slow));
        j.end();
        return bad ? 1 : 0;
    }
    if (mode == "limit") {                                              // one way, further and further: where does it begin to fail? For many phases at the start
        const int step = int(o.i("step", 20)), phases = int(o.i("phases", 40)), top = int(o.i("top", 4500));
        double least[2] = {1e9, 1e9}, most[2] = {0, 0}, warn_lo[2] = {1e9, 1e9}, warn_hi[2] = {0, 0}, lead[2] = {1e9, 1e9};
        u64 age[2] = {~0ull, ~0ull};
        std::string kind[2];
        for (int dir = 0; dir < 2; dir++)
            for (int k = 0; k < phases; k++) {
                int lo = 0, hi = top, quiet_at = 0, warns_at = top;     // it holds at lo, it fails at hi; no warning at quiet_at, one at warns_at
                Got gh;
                const double ph = 1000.0 * k / phases + r.range(0, 1000 / phases);
                while (hi - lo > step || warns_at - quiet_at > step) {
                    const int m = hi - lo > step ? (lo + hi) / 2 : (quiet_at + warns_at) / 2;
                    Cfg q = c;
                    q.phase0 = 0; q.phase1 = ph; q.jitter = 0; q.duty = 0; q.rate = 1; q.fwd = 1;
                    q.move_hi = dir ? m : 0; q.move_lo = dir ? 0 : -m;  // dir 1: the clock of side 1 comes later and later
                    q.cycles = u64(m) + 1500;
                    q.rst0 = 5000; q.rst1 = 5000;
                    Got g;
                    { Mute quiet; g = run(q, seed * 100000 + u64(k)); }
                    if (!g.f.sum()) { if (m > lo) { lo = m; age[dir] = std::min(age[dir], g.age_min); } } else if (m < hi) { hi = m; gh = g; }
                    if (g.warned) warns_at = std::min(warns_at, m); else quiet_at = std::max(quiet_at, m);
                }
                if (lo < least[dir]) { least[dir] = lo; kind[dir] = gh.f.first; }
                most[dir] = std::max(most[dir], double(lo));
                warn_lo[dir] = std::min(warn_lo[dir], double(warns_at)); warn_hi[dir] = std::max(warn_hi[dir], double(warns_at)); lead[dir] = std::min(lead[dir], double(hi - warns_at));
                if (o.i("show", 0)) printf("phase %.0f direction %d: holds up to %d ps, then %s\n", ph, dir, lo, gh.f.first.c_str());
            }
        j.n("holds_earlier_ps", least[0]).n("holds_later_ps", least[1]).n("best_earlier_ps", most[0]).n("best_later_ps", most[1]).t("fails_earlier", kind[0]).t("fails_later", kind[1])
            .n("warns_from_earlier_ps", warn_lo[0]).n("warns_from_later_ps", warn_lo[1]).n("warns_at_last_earlier_ps", warn_hi[0]).n("warns_at_last_later_ps", warn_hi[1]).n("warning_before_fault_earlier_ps", lead[0]).n("warning_before_fault_later_ps", lead[1])
            .n("age_min_ps", double(std::min(age[0], age[1]))).n("faults", 0);
        j.end();
        return 0;
    }
    if (mode == "rate") {                                               // both ways at full speed, phase at rest and at the ends of its range
        c.busy = 1; c.jitter = 0; c.skew = 0; c.duty = 0; c.full_rate = false;      // the rate is the result here, no check
        double worst = 1e9, lat = 0, lmin = 1e18, lmax = 0;
        u64 bad = 0;
        int n = 0;
        for (int k = 0; k < 20; k++) {
            Cfg q = c;
            q.phase0 = 0; q.phase1 = 50 * k + 7; q.cycles = 4000; q.rate = 1; q.fwd = 1; q.delay = int(o.i("delay", 60));
            const int way = k % 3;
            q.move_hi = way == 1 ? 1760 : 0; q.move_lo = way == 2 ? -1760 : 0;
            Got g = run(q, seed * 1000 + u64(k));
            bad += g.f.sum();
            worst = std::min(worst, double(g.rate_words) / 2 / double(g.rate_cycles));
            lat += g.lat_sum / double(g.words); lmin = std::min(lmin, double(g.lat_min)); lmax = std::max(lmax, double(g.lat_max)); n++;
        }
        j.n("words_per_cycle", worst).n("latency_min_ps", lmin).n("latency_mean_busy_ps", lat / n).n("faults", double(bad));
        j.end();
        return bad ? 1 : 0;
    }
    if (mode == "forced") {                                             // the start value of the last run given to `start`: the next run is the same one, whatever the synchronisers see
        const int runs = int(o.i("runs", 100));
        u64 bad = 0;
        int luck_free = 0, luck_forced = 0, other = 0;
        std::string first;
        c.jitter = 0; c.duty = 0; c.skew = 0; c.settle = 1ull << 30;
        for (int k = 0; k < runs; k++) {
            Cfg q = c;
            q.cycles = 300; q.phase0 = 0; q.phase1 = 1000.0 * k / runs; q.rst0 = 20250 + 1000 * u64(r.range(0, 30)); q.rst1 = 20250 + 1000 * u64(r.range(0, 30)) + u64(q.phase1);
            const u64 s = seed * 1000 + u64(k);
            Got a = run(q, s), b, x, y;
            q.luck = 1; b = run(q, s);
            q.luck = 0; q.start0 = a.stat0 & 7; q.start1 = a.stat1 & 7; x = run(q, s);
            q.luck = 1; y = run(q, s);
            Got z; z.trace = x.trace;
            for (int l = 2; l < 5 && z.trace == x.trace; l++) { q.luck = l; z = run(q, s); }
            luck_free += a.trace != b.trace; luck_forced += x.trace != y.trace || x.trace != z.trace; other += a.trace != x.trace;
            const u64 n = a.f.sum() + b.f.sum() + x.f.sum() + y.f.sum() + (((x.stat0 ^ a.stat0) | (x.stat1 ^ a.stat1)) & 7 ? 1 : 0);
            if (n && first.empty()) first = "phase " + std::to_string(int(q.phase1)) + ": " + (a.f.first + b.f.first + x.f.first + y.f.first);
            bad += n != 0;
        }
        const bool empty = !luck_free;                                  // no free run differs: the synchronisers had no choice, so the forced ones could not fail either
        if (empty && first.empty()) first = "no free run differs: the test shows nothing (SOC_CDC_RANDOM)";
        j.n("runs", runs).n("differ_by_chance_when_free", luck_free).n("differ_by_chance_when_forced", luck_forced).n("forced_not_as_the_free_run", other).n("faults", double(bad + u64(luck_forced) + u64(empty))).t("first", first);
        j.end();
        return bad || luck_forced || empty ? 1 : 0;
    }
    fprintf(stderr, "mode?\n");
    return 2;
}
