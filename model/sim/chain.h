// What lies between two layers of experts: records of matrix products, lists of keys and programs of the vector tiles, played block by block.
//
// The compute dies are four halves of 32 attention tiles, 4 vector tiles and 16 ports of HBM; half h stores its rings and tables beside flash stack h.
// A record is cut into streams (docs/design/soc.md): a round of a matrix is one stream on all tiles of a half, whose rectangles take the same weights at the same time;
// a list of keys is a stream on a whole tile or on 64 of its rows; the vector tiles of a half are one stream. A stream asks for its blocks a window ahead,
// computes a group of them when all have come, and sends its results as words of 256 bytes to the ports. Its operands load while the stream before it computes.
// A record ends when every result has been stored; the next one of the same wave starts a fixed time later. Nothing here adds up times: they come out.
#pragma once
#include "channel.h"

constexpr int HALVES = 4, PORTS = 16, ROWCHAINS = 64, LANES = ROWCHAINS + 2;       // 32 tiles x 64 rows x 2, then the vector tiles and the way of the activations

struct Seg { double n, cyc, blk; int kind, rnd, win; };         // groups, cycles per group, requests per group, their kind (see KReq), at random places or one after the other, groups ahead
struct RecIn {                                                  // a record: amounts for one wave in one half
    int chain, unit, streams, over, dep;                        // unit 0 matrix, 1 lists, 2 vector, 3 activations to the stacks, 4 only time, 5 pages from flash
    Seg s[2];
    double pre, pre_cyc, fixed, bursts, words, rows, far;       // operands: blocks and least cycles; cycles behind the last group; results of a stream: bursts, words and rows of one
    int die, tag;                                               // die 1: the results that stay in the die go to both of its halves
    double wait;                                                // ns after the record before
};

struct Package;

struct Stream {
    const RecIn *r = nullptr;
    int inst = 0, half = 0, ps = 0, pi = 0, pc = 0;             // streams before it on the same rows that have not started, not asked for everything, not ended
    bool rel = false, preq = false, begun = false, asked = false, over = false;
    double t_rel = 0, t_pre = 0, t_iss = 0, t_free = 0, t_ops = 0, t_ask = 0;
    int pre_left = 0;
    int64_t rq = 0, cs = 0, n = 0, n0 = 0, nr = 0, b = 0;
    uint32_t addr = 0;
    vector<double> tm, ts; vector<int16_t> cnt;                 // of the groups under way: last arrival, start, blocks still missing
    vector<int> succ;
    double t_begin = 0;
};

struct Inst { int play, rec, wave, open = 0; int64_t pend = 0; bool done = false; double t = 0, t0 = 0, t1 = INF; vector<int> mem; };     // released, first group, end

struct Play {                                                   // one run through a chain
    int chain = 0, layer = 0, waves = 1, left = 0; bool on = false, side = false; double t0 = 0, t1 = 0, fresh = 0;
    vector<int> inst;                                           // rec x wave
};


struct Chains {
    vector<Unit> *u; const Set *c; Rng rng;
    vector<RecIn> recs; vector<vector<int>> of;                 // records of a chain
    vector<int> waves, lag;
    vector<Stream> st; vector<int> freed; vector<Inst> in; vector<int> infree;
    vector<Play> plays;
    int last[HALVES][LANES];
    double net = 60, latency = 470, bridge = 236, br[2] = {0, 0}, cycle = 1;
    double busy[HALVES][4] = {{0}}, c_far = 0; int64_t c_blocks = 0, c_words = 0;
    int active = 0;
    bool draw = false; std::map<std::array<int, 3>, std::array<double, 2>> spans;      // for a picture: layer, record, half -> from the first group to the last one
    vector<int> ready;                                          // plays that ended since the last look
    int rot = 0;
    vector<std::array<double, 3>> took;                         // of a record: sum of the times from its release and from its first group to its end, how often

    static int port_of(uint32_t n) {                            // GF(16) hash of the block number (rtl: address of a node)
        int p = 0;
        for (int i = 6; i >= 0; i--) p = ((p << 1) & 15) ^ ((p & 8) ? 3 : 0) ^ ((n >> (4 * i)) & 15);
        return p;
    }
    void init() { std::memset(last, -1, sizeof last); }

    int new_stream() {
        if (!freed.empty()) {                                   // used again with its arrays
            int i = freed.back(); freed.pop_back();
            Stream n; Stream &o = st[i];
            n.succ.swap(o.succ), n.tm.swap(o.tm), n.ts.swap(o.ts), n.cnt.swap(o.cnt), n.succ.clear();
            std::swap(o, n);
            return i;
        }
        st.emplace_back();
        return (int)st.size() - 1;
    }
    int new_inst() {
        if (!infree.empty()) { int i = infree.back(); infree.pop_back(); in[i] = Inst(); return i; }
        in.emplace_back();
        return (int)in.size() - 1;
    }
    static constexpr int G = 256;

    // starts a chain at t: all its streams are made in the order in which the rows and the vector tiles will take them
    int launch(int chain, int layer, double t, bool side) {
        int p = -1;
        for (size_t i = 0; i < plays.size(); i++) if (!plays[i].on) p = (int)i;
        if (p < 0) p = (int)plays.size(), plays.emplace_back();
        Play &y = plays[p];
        const vector<int> &rs = of[chain];
        int W = waves[chain], R = (int)rs.size();
        y.chain = chain, y.layer = layer, y.waves = W, y.left = R * W, y.on = true, y.side = side, y.t0 = t, y.t1 = t;
        y.inst.assign(R * W, 0);
        active++;
        vector<std::pair<int, int>> order;                      // records that wait for the same one follow each other
        vector<int> deep(R);
        for (int r = 0; r < R; r++) deep[r] = recs[rs[r]].dep < 0 ? 0 : deep[recs[rs[r]].dep] + 1;
        for (int r = 0; r < R; r++) for (int w = 0; w < W; w++) order.push_back({(deep[r] + lag[chain] * w) * 64 + w, r * W + w});
        std::sort(order.begin(), order.end());
        for (auto &o : order) {
            int r = o.second / W, w = o.second % W, k = new_inst();
            const RecIn &x = recs[rs[r]];
            in[k].play = p, in[k].rec = r, in[k].wave = w;
            y.inst[r * W + w] = k;
            if (x.unit >= 4) continue;
            for (int h = 0; h < HALVES; h++) for (int j = 0; j < x.streams; j++) {
                int s = new_stream();
                Stream &a = st[s];
                a.r = &x, a.inst = k, a.half = h;
                a.n0 = (int64_t)x.s[0].n, a.n = a.n0 + (int64_t)x.s[1].n;
                a.tm.assign(G, 0), a.ts.assign(G, 0), a.cnt.assign(G, 0);
                a.addr = rng.below(1u << 27);
                in[k].open++, in[k].mem.push_back(s);
                int from = 0, many = 1;
                if (x.unit == 0) many = ROWCHAINS;
                else if (x.unit == 1) many = x.over, from = x.over == 1 ? j * 2 % ROWCHAINS + (j * 2 / ROWCHAINS) % 2 : j * x.over % ROWCHAINS;     // first one list per tile, then the second half of its rows
                else from = ROWCHAINS + (x.unit == 3);
                int seen = -2;
                for (int l = from; l < from + many; l++) {
                    int q = last[h][l];
                    if (q >= 0 && q != seen) st[q].succ.push_back(s), a.ps++, a.pi++, a.pc++;
                    if (q < 0) a.t_free = max(a.t_free, ends[h][l]);
                    seen = q, last[h][l] = s;
                }
            }
        }
        for (int r = 0; r < R; r++) if (recs[rs[r]].dep < 0) for (int w = 0; w < W; w++) release(y.inst[r * W + w], t + recs[rs[r]].wait);
        return p;
    }

    void release(int k, double t) {
        Inst &i = in[k];
        Play &y = plays[i.play];
        const RecIn &x = recs[of[y.chain][i.rec]];
        i.t0 = i.t = t;
        if (x.unit == 4) { finish(k); return; }
        if (x.unit == 5) {                                      // pages of keys and values that are not in HBM: each lies in some channel and plane of its stack
            int n = (int)std::ceil(x.s[0].n - 1e-9);
            i.pend = (int64_t)n * HALVES;
            for (int h = 0; h < HALVES; h++) for (int j = 0; j < n; j++) (*u)[h * PORTS + rng.below(PORTS)].add_copy(t + net, k);
            return;
        }
        todo.push_back(k);
    }
    vector<int> todo;                                           // records that were released: their streams are told outside of any other work

    void work() {                                               // tells the streams of new records; a stream may end at once, so the list can grow
        while (!todo.empty()) {
            int k = todo.back(); todo.pop_back();
            double t = in[k].t0;
            vector<int> m = in[k].mem;
            for (int s : m) st[s].rel = true, st[s].t_rel = t;
            for (int s : m) advance(s);
        }
    }

    void ask(Stream &a, int s, double t, int kind, bool rnd, int g) {
        int p = rnd ? (int)(rng.next() >> 60) : port_of(a.addr + (uint32_t)a.b);
        a.b++, c_blocks++;
        (*u)[a.half * PORTS + p].add_k({t + net, s, g, kind});
    }
    // number of requests of group g
    static int count(const Stream &a, int64_t g) {
        const Seg &q = g < a.n0 ? a.r->s[0] : a.r->s[1];
        int64_t i = g < a.n0 ? g : g - a.n0;
        return (int)(std::floor((i + 1) * q.blk + 1e-6) - std::floor(i * q.blk + 1e-6));
    }
    void arrive(int s, int g, double t) {
        Stream &a = st[s];
        if (g < 0) {
            a.t_ops = max(a.t_ops, t + net);
            if (--a.pre_left == 0) advance(s);
            return;
        }
        a.tm[g & (G - 1)] = max(a.tm[g & (G - 1)], t + net);
        if (--a.cnt[g & (G - 1)] == 0 && (a.cs & (G - 1)) == (g & (G - 1))) advance(s);
    }

    void advance(int s) {
        Stream &a = st[s];
        if (!a.rel || a.over) return;
        const RecIn &x = *a.r;
        if (!a.preq && a.ps == 0) {                             // the other bank of operands is free as soon as the stream before computes
            a.preq = true;
            double t = max(a.t_rel, a.t_pre);
            int n = (int)std::ceil(x.pre - 1e-9);
            a.t_ops = t + x.pre_cyc * cycle, a.pre_left = n;
            for (int i = 0; i < n; i++) ask(a, s, t + x.pre_cyc * cycle * i / n, 0, false, -1);
        }
        for (;;) {
            bool moved = false;
            if (a.pi == 0) while (a.rq < a.n) {                 // blocks, a window ahead
                const Seg &q = a.rq < a.n0 ? x.s[0] : x.s[1];
                if (a.rq >= a.cs + q.win) break;
                double t = max(max(a.t_rel, a.t_iss), a.rq >= q.win ? a.ts[(a.rq - q.win) & (G - 1)] : 0.0);
                int n = count(a, a.rq), g = (int)(a.rq & (G - 1));
                a.cnt[g] = (int16_t)n, a.tm[g] = t;
                a.t_ask = max(a.t_ask, t);
                for (int i = 0; i < n; i++) ask(a, s, t, q.kind, q.rnd, g);
                a.rq++, moved = true;
            }
            if (a.rq == a.n && a.pi == 0 && !a.asked) {
                a.asked = true;
                for (int z : a.succ) { st[z].t_iss = max(st[z].t_iss, a.t_ask); if (--st[z].pi == 0) later.push_back(z); }
            }
            if (a.pc == 0 && a.preq && a.pre_left == 0) while (a.cs < a.rq && a.cnt[a.cs & (G - 1)] == 0) {
                const Seg &q = a.cs < a.n0 ? x.s[0] : x.s[1];
                int g = (int)(a.cs & (G - 1));
                double t = max(max(a.t_free, a.t_ops), a.tm[g]);
                if (!a.begun) {
                    a.begun = true;
                    a.t_begin = t, in[a.inst].t1 = min(in[a.inst].t1, t);
                    for (int z : a.succ) { st[z].t_pre = max(st[z].t_pre, t); if (--st[z].ps == 0) later.push_back(z); }
                }
                a.ts[g] = t, a.t_free = t + q.cyc * cycle, a.cs++, moved = true;
                busy[a.half][x.unit] += q.cyc * cycle * (x.unit == 1 ? x.over / 64.0 : 1);
                if (x.bursts > 0) while (a.nr < (int64_t)x.bursts && (a.nr + 1) * a.n <= a.cs * (int64_t)x.bursts) { results(a, a.t_free + x.fixed * cycle); a.nr++; }
            }
            if (!moved) break;
        }
        if (a.cs == a.n && a.asked && a.pc == 0 && !a.over) end_of(s);
        drain();
    }
    vector<int> later; bool draining = false;
    void drain() {
        if (draining) return;
        draining = true;
        while (!later.empty()) { int z = later.back(); later.pop_back(); advance(z); }
        draining = false;
    }
    void end_of(int s) {
        Stream &a = st[s];
        const RecIn &x = *a.r;
        a.over = true;
        double t = a.t_free + x.fixed * cycle;
        if (draw) {
            const Play &y = plays[in[a.inst].play];
            auto &z = spans.insert({{y.layer, of[y.chain][in[a.inst].rec], a.half}, {INF, 0}}).first->second;
            z = {min(z[0], a.t_begin), max(z[1], t)};
        }
        for (int z : a.succ) { st[z].t_free = max(st[z].t_free, t); if (--st[z].pc == 0) later.push_back(z); }
        for (int l = 0; l < LANES; l++) if (last[a.half][l] == s) last[a.half][l] = -1, ends[a.half][l] = t;
        Inst &i = in[a.inst];
        i.t = max(i.t, t);
        a.r = nullptr;
        freed.push_back(s);
        if (--i.open == 0 && i.pend == 0) finish(a.inst);
    }
    double ends[HALVES][LANES] = {{0}};

    // `words` words in `rows` rows of HBM: a part of them for the other die
    void put(int half, double t, double words, double rows, int k, bool die) {
        if (words <= 0) return;
        int first = die ? half / 2 * 2 : half, n = die ? 2 * PORTS : PORTS;
        c_words += (int64_t)words;
        if (rows > words * .5) {                                // words of their own: all ports take the same number, up to one
            double each = words / n;
            if (each >= 1) for (int i = 0; i < n; i++) store(first * PORTS + i, t, each, each * rows / words, k);
            else for (int i = 0, m = (int)std::ceil(words); i < m; i++) store(first * PORTS + (rot++ * 7) % n, t, words / m, rows / m, k);
        } else for (int i = 0, m = (int)std::ceil(rows); i < m; i++) store(first * PORTS + (rot++ * 7) % n, t, words / m, rows / m, k);
    }
    void store(int port, double t, double words, double rows, int k) {
        (*u)[port].add_w({t + net, k, (float)words, (float)rows});
        if (k >= 0) in[k].pend++;
    }
    void results(const Stream &a, double t) {
        const RecIn &x = *a.r;
        double f = x.words * x.far, own = x.words - f;
        put(a.half, t, own, x.rows * (1 - x.far), a.inst, x.die);
        if (f > 0) {
            int d = a.half / 2;
            br[d] = max(br[d], t) + f * 256 / bridge, c_far += f * 256;
            put((a.half + 2) % 4, br[d] + 26, f, x.rows * x.far, a.inst, x.die);
        }
    }
    void stored(int k, double t) {
        Inst &i = in[k];
        i.t = max(i.t, t + net);
        if (--i.pend == 0 && i.open == 0) finish(k);
    }
    void finish(int k) {
        Inst &i = in[k];
        if (i.done) return;
        i.done = true;
        Play &y = plays[i.play];
        y.t1 = max(y.t1, i.t);
        if (took.size() < recs.size()) took.resize(recs.size());
        took[of[y.chain][i.rec]][0] += i.t - i.t0, took[of[y.chain][i.rec]][1] += i.t - min(i.t1, i.t), took[of[y.chain][i.rec]][2]++;
        const vector<int> &rs = of[y.chain];
        for (int r = 0; r < (int)rs.size(); r++) if (recs[rs[r]].dep == i.rec) release(y.inst[r * y.waves + i.wave], i.t + recs[rs[r]].wait);
        if (--y.left == 0) ready.push_back(i.play);
    }
    void close(int p) {                                         // the caller has seen the end
        for (int k : plays[p].inst) infree.push_back(k);
        plays[p].on = false, active--;
    }
};
