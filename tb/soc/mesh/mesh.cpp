// A mesh of tiles, every one on its own clock phase, both planes at once. One model of a node (tb_node.sv) for every tile, for every node at x = 0 and for the bridge;
// the wires between them are here. nx, ny: size, wests: rows with a node at x = 0 (bits); the turning rows are parameters of the build.
//   mesh seed=1 cycles=100000 mode=random            all kinds of words, all loads, phases that move by `move` ps against each other: every target one copy, nobody else, in order, never stuck
//   mesh mode=hop                                    time of single words over 1, 2, .. links, nothing else on the way
//   mesh mode=load pattern=uniform|groups|dense|own  how much gets through when every sender always has a word (compare with ONE_CLOCK=1), or load=78 words in 100 cycles
//   mesh mode=port16 ports=1 split=0                 memory ports, each sends to a block of w x h tiles
//   mesh mode=random row6=1 asserts=0                forbidden traffic: writes also to the row of the bridge. The mesh has to stop then, sooner or later, so exit code 1 is right:
//                                                    Y_MID=2 TURN_N=1 TURN_S=3 nx=3 ny=5 is the smallest mesh with the pattern of the real one (2 of 3 seeds stop within 20,000 cycles)
// dx, dy: delay of all wires of a link between columns, between rows, in ps (below 950).
// Reference: the targets are all pairs of xm and ym (soc.md 5.2). Which way a word takes does not matter here; router.cpp looks at the ways.
// The bridge: there is one die only. What crosses the bridge comes back into the same die, in the row in which the other die would get it. A circle of waiting links across two
// equal dies would be a circle here as well, so "never stuck" covers both dies.
#include <algorithm>
#include <memory>
#include <unordered_map>
#include "traffic.h"
#include "Vtb_node.h"

#ifndef MD
#define MD 64
#endif
#ifndef SD
#define SD 64
#endif
#ifndef Y_MID
#define Y_MID 6
#endif
#ifndef TURN_N
#define TURN_N 5
#endif
#ifndef TURN_S
#define TURN_S 7
#endif
#ifndef ONE_CLOCK
#define ONE_CLOCK 0
#endif
static constexpr int MW = MD + 68, SW = SD + 58, WMAX = (MW > SW ? MW : SW) / 32 + 2;
static constexpr int W_OF[2] = {MW, SW}, D_OF[2] = {MD, SD}, H_OF[2] = {68, 58};

struct Word { u64 id = 0; Pkt p; };                                                       // id: source, plane, number; everything else in the word follows from it
struct Cell;
struct Unit {                                                                             // what sits at a socket: a sender for each plane
    int x = 0, y = 0, i = 0;
    Cell *c = nullptr;
    u32 serial[2] = {0, 0};
    std::deque<Word> out[2];
    int load[2] = {0, 0};                                                                 // per cent of the cycles with a new word
    u64 got[2] = {0, 0}, sent[2] = {0, 0};
};
struct Due { u32 serial, kind; u64 born; u32 xm, ym; };

enum Role { TILE, NODE0, BRIDGE_M, BRIDGE_S };
struct Cell {
    Role role; int x, y, k;                                                               // k: which row of the bridge
    Unit *unit = nullptr;
    std::unique_ptr<Vtb_node> m;
    Clock ck;
    u64 rst = 0, evals = 0;                                                               // end of the reset, 0: over
    bool on = false, heard = false, took[2] = {false, false};                             // took: the port takes the word at this edge
    struct { Cell *c = nullptr; int side = 0; u64 fell = 0; bool level = false; } to[2][5]; // who hears this side; when its clock wire went low; what it carries now
    void eval() { m->eval(); evals++; }
    CData &clk() { return role == TILE ? m->clk : role == BRIDGE_M ? m->me_clk : m->se_clk; }
    void reset(bool v) { on = v; m->rst_n = role == TILE && v; m->me_rst_n = role == BRIDGE_M && v; m->se_rst_n = (role == NODE0 || role == BRIDGE_S) && v; }
};

struct Bench {
    Opt &o;
    const u64 seed;
    const int NX, NY, NN;
    u64 now = 0;
    Rnd r;
    Traffic tr;
    Faults f;
    VerilatedContext ctx;
    std::vector<std::unique_ptr<Cell>> cell;                                              // tiles first, row by row
    std::vector<std::unique_ptr<Unit>> u;
    std::unordered_map<u64, std::deque<Due>> due;                                         // by plane, class, target, source
    u64 open = 0, sent[2] = {}, got[2] = {}, last = 0, crossed = 0, lat_max = 0, lat_n = 0;
    u32 kinds[2] = {};                                                                    // kinds of words that have arrived
    double lat_sum = 0;
    std::deque<std::vector<u32>> bridge[4];                                               // words under way over the bridge: memory plane by row, second plane
    int errs = 0, bridge_pc = 100;
    int delay[2];                                                                         // of the wires: between columns, between rows
    struct Edge { u64 t; Cell *c; u32 clk; };                                             // clk: levels of all clock wires of the cell, memory plane in bits 0 to 4
    std::deque<Edge> way[2];                                                              // edges of the clocks that go with the words, on their way
    bool quiet = false;                                                                   // no checks yet

    Bench(Opt &opt, u64 s) : o(opt), seed(s), NX(int(opt.i("nx", 3))), NY(int(opt.i("ny", 4))), NN(NX * NY), r(s * 7919 + 3) {
        const u32 wests = u32(o.i("wests", 0));
        tr.g.xl = NX; tr.g.yl = NY - 1; tr.g.mid = Y_MID; tr.g.tn = TURN_N; tr.g.ts = TURN_S; tr.g.edge = wests;
        tr.row6 = o.i("row6", 0);
        delay[0] = int(o.i("dx", 0)); delay[1] = int(o.i("dy", 0));
        ctx.randSeed(int(r.below(1u << 30)) + 1); ctx.randReset(2);
        for (int n = 0; n < NN; n++) add(TILE, n % NX + 1, n / NX, 0);
        for (int y = 0; y < NY; y++) if (wests >> y & 1) add(NODE0, 0, y, 0);
        const int rows[3] = {TURN_N, Y_MID, TURN_S};
        for (int k = 0; k < 3; k++) if (rows[k] < NY && (k == 1 || rows[k] != Y_MID)) add(BRIDGE_M, NX + 1, rows[k], k);
        if (Y_MID < NY) add(BRIDGE_S, NX + 1, Y_MID, 3);
        // wires: 0 north, 1 south, 2 west, 3 east; 4: the side of a node that is no tile
        auto join = [&](Cell *a, int sa, Cell *b, int sb, int plane) { a->to[plane][sa].c = b; a->to[plane][sa].side = sb; b->to[plane][sb].c = a; b->to[plane][sb].side = sa; };
        for (int n = 0; n < NN; n++) {
            Cell *a = cell[size_t(n)].get();
            if (a->y + 1 < NY) for (int p = 0; p < 2; p++) join(a, 1, cell[size_t(n + NX)].get(), 0, p);
            if (a->x < NX) { join(a, 3, cell[size_t(n + 1)].get(), 2, 1); if (!tr.bare(a->y)) join(a, 3, cell[size_t(n + 1)].get(), 2, 0); }
        }
        for (auto &c : cell) if (c->role == NODE0) join(c.get(), 4, cell[size_t(c->y * NX)].get(), 2, 1);
        for (auto &c : cell) if (c->role == BRIDGE_M || c->role == BRIDGE_S) join(c.get(), 4, cell[size_t(c->y * NX + NX - 1)].get(), 3, c->role == BRIDGE_S);
        // the numbers x and y run through the static wires of the tiles
        for (int pass = 0; pass < NX + NY; pass++) for (int n = 0; n < NN; n++) {
            Vtb_node *m = cell[size_t(n)]->m.get();
            m->x_i = n % NX ? cell[size_t(n - 1)]->m->x_o : 1; m->y_i = n / NX ? cell[size_t(n - NX)]->m->y_o : 0; m->eval();
        }
        for (auto &x : u) x->i = int(&x - u.data());
    }
    ~Bench() { for (auto &c : cell) c->m->final(); }
    void add(Role role, int x, int y, int k) {
        auto c = std::make_unique<Cell>();
        c->role = role; c->x = x; c->y = y; c->k = k;
        c->m = std::make_unique<Vtb_node>(&ctx, ("n" + std::to_string(cell.size())).c_str());
        if (role == TILE || role == NODE0) { u.push_back(std::make_unique<Unit>()); Unit *w = u.back().get(); w->x = x; w->y = y; w->c = c.get(); c->unit = w; }
        Vtb_node *m = c->m.get();
        m->clk = m->me_clk = m->se_clk = 0; m->mi_valid = m->si_valid = m->me_tv = m->me_rp = m->se_tv = m->se_rp = 0;
        for (int l = 0; l < 5; l++) m->m_li_clk[l] = m->m_li_v[l] = m->m_li_cr[l] = m->s_li_clk[l] = m->s_li_v[l] = m->s_li_cr[l] = 0;
        c->reset(true);
        cell.push_back(std::move(c));
    }
    // ---- clocks: all of one frequency, any phase; two neighbours that go to opposite ends of their range are `move` apart. Then the reset, which ends everywhere at another time
    void start() {
        const double move = o.num("move", 1760);
        const int jitter = int(o.i("jitter", ONE_CLOCK ? 0 : 20)), spread = int(o.i("spread", 0));
        const double half = ONE_CLOCK ? 0 : std::max(0.0, (move - 4 * jitter) / 2);
        for (auto &c : cell) {
            c->ck.phase = ONE_CLOCK ? 0 : r.range(0, 999);
            c->ck.jitter = jitter; c->ck.rate = o.num("rate", .5); c->ck.lo = -half; c->ck.hi = half;
            c->ck.start(r, 2000);
        }
        // a few cycles without reset first, so that every register sees an edge of it, also those behind a clock wire; what the registers hold until then is chance
        quiet = true;
        {
            Mute off;
            for (int k = 0; k < 16; k++) for (auto &c : cell) if (c->role == TILE) {     // A side without a neighbour has no clock at all. A chip clears its registers by the level of the reset, a simulation only at an edge
                for (int l = 0; l < 4; l++) { if (!c->to[0][l].c) c->m->m_li_clk[l] = ~k & 1; if (!c->to[1][l].c) c->m->s_li_clk[l] = ~k & 1; }
                c->eval();
            }
            while (now < 20000) step([](Unit &, int) {});
            for (auto &c : cell) { c->reset(false); c->rst = 40000 + u64(r.range(0, spread)); c->eval(); }
        }
        stops = 0; quiet = false;
    }
    void drift(bool on) { if (!ONE_CLOCK) for (auto &c : cell) { c->ck.free = on; if (on) c->ck.goal = r.one_in(2) ? c->ck.lo : c->ck.hi; } }

    // ---- content of a word
    static u64 id_of(int src, int plane, u32 serial) { return u64(src) << 33 | u64(plane) << 32 | serial; }
    u64 key(u64 id) const { return Rnd::mix(id ^ seed << 48); }
    void write(const Word &w, u32 *d) const {                                             // the first 40 bits say who and which number, the rest hangs on it
        const int plane = w.p.plane, n = D_OF[plane];
        const u64 k = key(w.id);
        Head h;
        h.xm = w.p.xm; h.ym = w.p.ym; h.far = w.p.far; h.kind = u32(w.p.kind); h.addr = u32(k) & 0x1ffffff; h.place = plane ? 0 : u32(k >> 32) & 1023; h.bad = k >> 50 & 1;
        put(d, 0, 40, w.id); fill(d, 40, n - 40, k); h.to(d, n, H_OF[plane]);
    }
    static u64 lane_of(int plane, int cls, int tx, int ty, int src) { return u64(plane) << 40 | u64(cls) << 36 | u64(tx) << 28 | u64(ty) << 20 | u64(src); }
    // Two words of one plane from the same sender to the same target keep their order (soc.md 5.4). A word over the bridge has a target on the other die, so it has a row of its own
    static int cls_of(const Pkt &p) { return p.far; }
    void enter(Unit &m, int plane) {                                                      // the network has taken the word: from now on every target waits for it
        const Word w = m.out[plane].front();
        m.out[plane].pop_front();
        Traffic::targets(w.p, [&](int x, int y) { due[lane_of(plane, cls_of(w.p), x, y, m.i)].push_back({u32(w.id), u32(w.p.kind), now, w.p.xm, w.p.ym}); open++; });
        sent[plane]++; m.sent[plane]++;
        if (w.p.far) crossed++;
    }
    std::string at(const Unit &m) const { return "(" + std::to_string(m.x) + "," + std::to_string(m.y) + ")"; }
    void arrive(Unit &m, int plane, const u32 *d) {
        if (quiet) return;
        const int n = D_OF[plane];
        const u64 id = get(d, 0, 40), k = key(id);
        const int src = int(id >> 33);
        const Head h = Head::from(d, n, H_OF[plane]);
        char b[240];
        if (src >= int(u.size()) || int(id >> 32 & 1) != plane || differs(d, 40, n - 40, k) >= 0) {
            snprintf(b, sizeof b, "plane %d at %s: the data belong to no word (%010llx)", plane, at(m).c_str(), (unsigned long long)id);
            f.add(now, "broken word", b); return;
        }
        if (h.addr != (u32(k) & 0x1ffffff) || h.bad != (k >> 50 & 1) || (plane == 0 && h.place != (u32(k >> 32) & 1023)) || h.far) f.add(now, "header changed", "at " + at(m));
        if (!(h.xm >> m.x & 1) || !(h.ym >> m.y & 1)) f.add(now, "own place not in the masks", "at " + at(m));
        for (int cls = 0; cls < 2; cls++) {
            auto q = due.find(lane_of(plane, cls, m.x, m.y, src));
            if (q == due.end() || q->second.empty() || q->second.front().serial != u32(id)) continue;
            if (q->second.front().kind != h.kind) f.add(now, "header changed", "kind at " + at(m));
            const u64 lat = now - q->second.front().born;
            lat_sum += double(lat); lat_n++; lat_max = std::max(lat_max, lat);
            q->second.pop_front();
            open--; got[plane]++; m.got[plane]++; last = now; kinds[plane] |= 1u << h.kind;
            return;
        }
        std::string why = "a copy that nobody expects (a second one, or at the wrong place)";
        for (int cls = 0; cls < 2; cls++) {
            auto q = due.find(lane_of(plane, cls, m.x, m.y, src));
            if (q != due.end()) for (auto &e : q->second) if (e.serial == u32(id)) {
                const Due &a = q->second.front();
                snprintf(b, sizeof b, "too early: number %u (kind %u, xm %x, ym %x) of the same sender is missing", a.serial, a.kind, a.xm, a.ym);
                why = b;
            }
        }
        snprintf(b, sizeof b, "plane %d at %s from %s number %u kind %u: %s", plane, at(m).c_str(), at(*u[size_t(src)]).c_str(), u32(id), h.kind, why.c_str());
        f.add(now, "wrong word", b);
    }
    // ---- one step: the next edge of any clock
    std::vector<Cell *> rose, hears;
    template <class Next> void step(Next next) {
        u64 t = ~0ull;
        for (auto &c : cell) { t = std::min(t, c->ck.next()); if (c->rst) t = std::min(t, c->rst); }
        for (auto &q : way) if (!q.empty()) t = std::min(t, q.front().t);
        now = t;
        ctx.time(now);
        rose.clear(); hears.clear();
        for (auto &c : cell) {
            if (c->rst == now) { c->rst = 0; c->reset(true); }
            if (c->ck.next() != now) continue;
            if (!c->ck.level) { rose.push_back(c.get()); if (c->on && !quiet) before(*c); }
            c->ck.turn();
            c->clk() = c->ck.level;
            c->eval();
            u32 lv = 0;
            for (int l = 0; l < 5; l++) lv |= u32(c->m->m_lo_clk[l]) << l | u32(c->m->s_lo_clk[l]) << (5 + l);
            for (int k = 0; k < 2; k++) way[k].push_back({now + u64(delay[k]), c.get(), lv});
        }
        for (int k = 0; k < 2; k++) while (!way[k].empty() && way[k].front().t == now) {
            const Edge e = way[k].front();
            Vtb_node *m = e.c->m.get();
            way[k].pop_front();
            wires(*e.c, 0, k, e.clk, m->m_lo_v, m->m_lo_cr, m->m_lo_d); wires(*e.c, 1, k, e.clk >> 5, m->s_lo_v, m->s_lo_cr, m->s_lo_d);
        }
        for (Cell *c : hears) { c->eval(); c->heard = false; }
        for (Cell *c : rose) if (c->on && !quiet) after(*c, next);
        if (stops != errs) { if (!errs && !quiet && o.i("asserts", 1)) f.add(now, "assertion of the RTL", "see the line above"); errs = quiet ? 0 : stops; if (quiet) stops = 0; }
    }
    // The other wires change with the low level of their clock wire and stay for a whole cycle, so they are read here, up to 950 ps after they have changed
    template <class V, class D> void wires(Cell &c, int plane, int dir, u32 clk, V &v, V &cr, D &d) {
        for (int l = dir ? 0 : 2; l < (dir ? 2 : 5); l++) {
            auto &w = c.to[plane][l];
            const bool level = clk >> l & 1;
            if (!(l < 4 ? c.role == TILE : plane ? c.role == NODE0 || c.role == BRIDGE_S : c.role == BRIDGE_M)) continue;      // the part of the model that this node does not use
            if (!w.c) { if (v[l] && !quiet) f.add(now, "word into a wire that is not there", "plane " + std::to_string(plane) + " from (" + std::to_string(c.x) + "," + std::to_string(c.y) + ") side " + std::to_string(l)); continue; }
            if (level == w.level) continue;
            Vtb_node *m = w.c->m.get();
            auto &li_clk = plane ? m->s_li_clk : m->m_li_clk;
            if (!level) {
                li_clk[w.side] = 0; w.level = false; w.fell = w.c->evals;
                if (plane) copy_s(m, w.side, v[l], cr[l], d[l]); else copy_m(m, w.side, v[l], cr[l], d[l]);
            } else {
                if (w.fell == w.c->evals) w.c->eval();                                    // the other side has to see the low level first
                li_clk[w.side] = 1; w.level = true;
                if (!w.c->heard) { w.c->heard = true; hears.push_back(w.c); }
            }
        }
    }
    template <class D> static void copy_m(Vtb_node *m, int s, CData v, CData cr, const D &d) { m->m_li_v[s] = v; m->m_li_cr[s] = cr; if constexpr (sizeof(d) == sizeof(m->m_li_d[0])) memcpy(&m->m_li_d[s], &d, sizeof d); }
    template <class D> static void copy_s(Vtb_node *m, int s, CData v, CData cr, const D &d) { m->s_li_v[s] = v; m->s_li_cr[s] = cr; if constexpr (sizeof(d) == sizeof(m->s_li_d[0])) memcpy(&m->s_li_d[s], &d, sizeof d); }

    void before(Cell &c) {                                                                // what the registers of this clock domain take at the edge
        Vtb_node *m = c.m.get();
        switch (c.role) {
        case TILE:
            if (m->mi_valid && m->mi_ready) { enter(*c.unit, 0); c.took[0] = true; }
            if (m->si_valid && m->si_ready) { enter(*c.unit, 1); c.took[1] = true; }
            if (m->mo_valid) arrive(*c.unit, 0, lane(m->mo_d));
            if (m->so_valid) arrive(*c.unit, 1, lane(m->so_d));
            break;
        case NODE0:
            if (m->se_tv && m->se_tr) { enter(*c.unit, 1); c.took[1] = true; }
            if (m->se_rv && m->se_rp) arrive(*c.unit, 1, lane(m->se_rd));
            break;
        case BRIDGE_M:
            if (m->me_tv && m->me_tr) { bridge[c.k].pop_front(); c.took[0] = true; }
            if (m->me_rv && m->me_rp) over(0, c.k, lane(m->me_rd));
            break;
        case BRIDGE_S:
            if (m->se_tv && m->se_tr) { bridge[3].pop_front(); c.took[1] = true; }
            if (m->se_rv && m->se_rp) over(1, 3, lane(m->se_rd));
        }
    }
    void over(int plane, int k, const u32 *d) {                                           // a word has reached the bridge: into the same die again, far = 0, in the row where it changes the column
        const int n = D_OF[plane];
        Head h = Head::from(d, n, H_OF[plane]);
        if (!h.far) { f.add(now, "a word for this die on the bridge", "row " + std::to_string(k)); return; }
        std::vector<u32> w(d, d + (W_OF[plane] + 31) / 32);
        w.push_back(0);
        h.far = false;
        h.to(w.data(), n, H_OF[plane]);
        int row = 3;
        if (plane == MEM) { const int t = tr.g.turn(__builtin_ctz(h.ym)); row = t == Y_MID ? 1 : t == TURN_N ? 0 : 2; }
        bridge[row].push_back(w);
    }
    template <class P> static void give(P &port, const u32 *d, int w) { u32 *p = lane(port); for (int b = 0; b < (w + 31) / 32; b++) p[b] = d[b]; }
    template <class Next> void after(Cell &c, Next next) {                                // new inputs for this clock domain
        Vtb_node *m = c.m.get();
        u32 d[WMAX] = {};
        if (c.role != TILE && !(c.role == BRIDGE_M ? m->me_on : m->se_on)) return;         // the unit comes out of the reset together with its port
        if (c.took[0]) m->mi_valid = m->me_tv = c.took[0] = false;                        // only now: the edge itself has to see the word
        if (c.took[1]) m->si_valid = m->se_tv = c.took[1] = false;
        if (c.unit) {
            Unit &a = *c.unit;
            if (c.role == TILE && !m->mi_valid) { if (a.out[0].empty()) next(a, 0); if (!a.out[0].empty()) { write(a.out[0].front(), d); give(m->mi_d, d, MW); m->mi_valid = 1; } }
            CData &v = c.role == TILE ? m->si_valid : m->se_tv;
            if (!v) { if (a.out[1].empty()) next(a, 1); if (!a.out[1].empty()) { memset(d, 0, sizeof d); write(a.out[1].front(), d); if (c.role == TILE) give(m->si_d, d, SW); else give(m->se_td, d, SW); v = 1; } }
            if (c.role == NODE0) m->se_rp = m->se_rv;                                     // the node at x = 0 always takes its word, as 5.5 demands
        } else if (c.role == BRIDGE_M) {
            auto &q = bridge[c.k];
            if (!m->me_tv && !q.empty()) { give(m->me_td, q.front().data(), MW); m->me_tv = 1; }
            m->me_rp = m->me_rv && bridge[0].size() + bridge[1].size() + bridge[2].size() < 64 && int(r.below(100)) < bridge_pc;
        } else {
            if (!m->se_tv && !bridge[3].empty()) { give(m->se_td, bridge[3].front().data(), SW); m->se_tv = 1; }
            m->se_rp = m->se_rv && bridge[3].size() < 64 && int(r.below(100)) < bridge_pc;
        }
    }
    Word make(Unit &m, const Pkt &p) { Word w; w.p = p; w.id = id_of(m.i, p.plane, m.serial[p.plane]++); return w; }
    bool until_quiet(u64 limit) {                                                         // nothing new any more: everything has to arrive
        const u64 t0 = now;
        last = now;
        auto nothing = [](Unit &, int) {};
        while (open && now < t0 + limit && f.sum() < 8 && now < last + 20000000) step(nothing);
        if (open && f.sum() < 8) stuck("copies did not arrive");
        for (int k = 0; k < 20000 && f.sum() < 8; k++) step(nothing);                     // and nothing may come after that
        return !open;
    }
    void stuck(const char *why) {
        f.add(now, "stuck", std::to_string(open) + " " + why);
        int show = 6;
        for (auto &q : due) if (!q.second.empty() && show-- > 0)
            printf("  plane %d class %d to (%d,%d) from %s: %zu open, first %u (xm %x, ym %x)\n", int(q.first >> 40), int(q.first >> 36 & 15), int(q.first >> 28 & 255), int(q.first >> 20 & 255), at(*u[q.first & 0xfffff]).c_str(),
                   q.second.size(), q.second.front().serial, q.second.front().xm, q.second.front().ym);
    }
    int count_links(bool up_only) const {                                                 // links with a neighbour, one count for each side; up_only: those that have started
        int n = 0;
        for (auto &c : cell) for (int p = 0; p < 2; p++) for (int l = 0; l < 5; l++) if (c->to[p][l].c) n += !up_only || ((p ? c->m->s_stat[l] : c->m->m_stat[l]) >> 6 & 1);
        return n;
    }
    int warned() const {                                                                  // sides whose watch has seen the phase move by more than a cycle
        int n = 0;
        for (auto &c : cell) for (int l = 0; l < 5; l++) n += (c->to[0][l].c && c->m->m_stat[l] >> 7 & 1) + (c->to[1][l].c && c->m->s_stat[l] >> 7 & 1);
        return n;
    }
};

int main(int argc, char **argv) {
    Opt o(argc, argv);
    const u64 seed = u64(o.i("seed", 1)), cycles = u64(o.i("cycles", 100000));
    const std::string mode = o.str("mode", "random");
    if (mode == "random" && !o.v.count("spread")) o.v["spread"] = "200000";
    Bench b(o, seed);
    const int NX = b.NX, NN = b.NN;
    auto nothing = [](Unit &, int) {};
    Json j;
    j.t("bench", "mesh").t("mode", mode).n("seed", double(seed));
    b.start();
    if (mode == "random") {
        u64 phase_end = 0;
        std::vector<Traffic> style(b.u.size(), b.tr);
        int hot = -1;
        const u64 start = 300000, end = start + cycles * 1000, calm = start + 300000;
        bool moving = false, checked = false;
        auto next = [&](Unit &m, int plane) {
            if ((m.x == 0 && plane == MEM) || int(b.r.below(100)) >= m.load[plane]) return;
            Pkt p = style[size_t(m.i)].make(b.r, plane, m.x, m.y);
            if (hot >= 0) {                                             // everybody wants the same place
                const int y = hot / NX;
                p.xm = 2u << hot % NX; p.ym = 1u << y;
                if (plane == MEM) { if (b.tr.bare(y)) p.kind = KIND_HWR; else if (p.kind == KIND_HWR && y != TURN_N && y != TURN_S) p.kind = 0; if (p.kind != KIND_HWR) p.far = false; }
            }
            m.out[plane].push_back(b.make(m, p));
        };
        while (b.now < end && b.f.sum() < 8) {
            if (b.now >= phase_end) {                                   // every now and then another kind of load
                phase_end = b.now + 1000 * u64(b.r.range(200, 4000));
                const int kind = int(b.r.below(8));
                hot = kind == 0 ? int(b.r.below(u32(NN))) : -1;
                b.bridge_pc = b.r.one_in(3) ? b.r.range(5, 60) : 100;
                for (auto &m : b.u) {
                    static const int L[] = {0, 2, 10, 30, 60, 100, 100};
                    for (int p = 0; p < 2; p++) m->load[p] = kind == 1 ? 100 : kind == 2 ? 1 : L[b.r.below(7)];
                    Traffic &s = style[size_t(m->i)];
                    s.group_pc = kind == 3 ? 100 : kind == 4 ? 0 : 50;
                    s.far_pc = kind == 5 ? 80 : 20;
                    s.hwr_pc = kind == 6 ? 100 : kind == 7 ? 0 : 50;
                }
            }
            if (!checked && b.now > calm) { checked = moving = true; b.drift(o.i("drift", 1)); if (b.count_links(true) != b.count_links(false)) b.f.add(b.now, "a link has not started", "100 cycles after the last reset"); }
            b.step(next);
            if (b.open && b.now > b.last + 20000000 && b.now > calm) { b.stuck("copies open, nothing has moved for 20,000 cycles"); break; }
        }
        b.until_quiet(100000000);
        j.n("cycles", double(cycles)).n("nx", NX).n("ny", b.NY).n("links", b.count_links(false) / 2).n("words", double(b.sent[0] + b.sent[1])).n("copies", double(b.got[0] + b.got[1])).n("over_the_bridge", double(b.crossed)).n("kinds", __builtin_popcount(b.kinds[0]) + __builtin_popcount(b.kinds[1]))
            .n("faults", double(b.f.sum())).n("asserts", b.errs).t("first", b.f.first).n("latency_mean_ns", b.lat_sum / double(b.lat_n + 1) / 1000).n("latency_max_ns", double(b.lat_max) / 1000).n("move", o.num("move", 1760)).n("warned", b.warned());
        j.end();
        return b.f.sum() ? 1 : 0;
    }
    if (mode == "hop") {                                                // single words, one after another, from any tile to any other one
        while (b.now < 300000) b.step(nothing);
        struct Line { double sum = 0, lo = 1e9, hi = 0; int n = 0; };
        std::map<int, Line> t[2];
        for (int k = 0; k < int(o.i("words", 3000)); k++) {
            const int plane = k & 1, d = int(b.r.below(u32(NN)));
            Unit &m = *b.u[b.r.below(u32(NN))];
            const int tx = d % NX + 1, ty = d / NX, hops = abs(tx - m.x) + abs(ty - m.y);
            if (plane == MEM && b.tr.bare(ty)) continue;
            Pkt p; p.plane = plane; p.kind = 0; p.xm = 1u << tx; p.ym = 1u << ty;
            m.out[plane].push_back(b.make(m, p));
            const double s0 = b.lat_sum; const u64 n0 = b.lat_n;
            while (b.lat_n == n0 && b.f.sum() < 8 && b.now < 1000000000000ull) b.step(nothing);
            Line &e = t[plane][hops];
            const double l = (b.lat_sum - s0) / 1000;
            e.sum += l; e.n++; e.lo = std::min(e.lo, l); e.hi = std::max(e.hi, l);
        }
        for (int plane = 0; plane < 2; plane++) {
            double sx = 0, sy = 0, sxx = 0, sxy = 0, n = 0, hi = 0;     // straight line through all points: cycles per hop and the rest
            for (auto &e : t[plane]) { const double c = e.second.n; n += c; sx += c * e.first; sy += e.second.sum; sxx += c * e.first * e.first; sxy += e.first * e.second.sum; if (e.first) hi = std::max(hi, (e.second.hi - t[plane][0].lo) / e.first); }
            const double hop = (n * sxy - sx * sy) / (n * sxx - sx * sx), rest = (sy - hop * sx) / n;
            j.n(plane ? "second_cycles_per_hop" : "memory_cycles_per_hop", hop).n(plane ? "second_ends" : "memory_ends", rest);
            for (auto &e : t[plane]) printf("plane %d, %d links: %.2f cycles on average (%.2f to %.2f), %d words\n", plane, e.first, e.second.sum / e.second.n, e.second.lo, e.second.hi, e.second.n);
        }
        j.n("faults", double(b.f.sum())).t("first", b.f.first);
        j.end();
        return b.f.sum() ? 1 : 0;
    }
    // ---- rates: warm up, then count
    const std::string pat = o.str("pattern", "uniform");
    const int planes = int(o.i("planes", mode == "port16" ? 1 : 3));
    const double load = o.num("load", 100);
    std::vector<int> ports, tiles[2];                                   // attention tiles of the two halves: the rows between the ports
    for (int n = 0; n < NN; n++) { const int y = n / NX; if (y == 0 || y == TURN_N || y == TURN_S || y == b.NY - 1) ports.push_back(n); else if (y != Y_MID) tiles[y > Y_MID].push_back(n); }
    std::vector<int> all = tiles[0]; all.insert(all.end(), tiles[1].begin(), tiles[1].end());
    if (all.empty()) for (int n = 0; n < NN; n++) if (!b.tr.bare(n / NX)) all.push_back(n);
    struct Src { int unit; u32 xm, ym; int turn; };
    std::vector<Src> src;
    const int w = int(o.i("w", 4)), h = int(o.i("h", 4)), nports = int(o.i("ports", 1)), split = int(o.i("split", 0));
    if (mode == "port16")                                               // ports from the left: row TURN_N first, then row 0; each to the block of w x h tiles (rows 1 to h) that its column belongs to
        for (int k = 0; k < nports; k++) {
            const int col = k % NX, row = k / NX % 2 ? 0 : TURN_N, gx = col / w * w;
            Src a{row * NX + col, 0, 0, 0};
            for (int i = 0; i < w && gx + i < NX; i++) a.xm |= 2u << (gx + i);
            for (int i = 0; i < h; i++) a.ym |= 2u << i;
            src.push_back(a);
        }
    auto next = [&](Unit &m, int plane) {
        if (m.x == 0 || !(planes >> plane & 1)) return;
        if (load < 100 && (b.now < 300000 || double(m.sent[plane]) >= double(b.now - 300000) / 1000 * load / 100)) return;      // a source with a fixed rate, which catches up after it had to wait
        Pkt p; p.plane = plane; p.kind = 0;
        if (mode == "port16") {
            Src *a = nullptr;
            for (auto &s : src) if (s.unit == m.i) a = &s;
            if (!a) return;
            p.xm = a->xm; p.ym = a->ym;
            if (split) { const int k = a->turn++ % (w * h); p.xm = 1u << (__builtin_ctz(a->xm) + k % w); p.ym = 2u << k / w; }     // split: every word for one tile of the block, in turn
        } else if (pat == "uniform") {                                  // any tile to any other tile
            if (std::find(all.begin(), all.end(), m.i) == all.end()) return;
            int d; do d = all[b.r.below(u32(all.size()))]; while (d == m.i);
            p.xm = 2u << d % NX; p.ym = 1u << d / NX;
        } else if (pat == "groups") {                                   // any node to any set: copies in the routers
            do p = b.tr.make(b.r, plane, m.x, m.y); while ((plane == MEM && p.kind == KIND_HWR) || p.xm & 1);
            p.far = false;
        } else if (pat == "dense") {                                    // every port of a half to the 32 tiles of this half, every word for one tile
            if (std::find(ports.begin(), ports.end(), m.i) == ports.end()) return;
            auto &to = tiles[m.y > Y_MID];
            const int d = to[b.r.below(u32(to.size()))];
            p.xm = 2u << d % NX; p.ym = 1u << d / NX;
        } else if (pat == "own") { p.xm = 1u << (m.x % NX + 1); p.ym = 1u << m.y; if (plane == MEM && b.tr.bare(m.y)) return; }       // everybody to the right neighbour, the last one back to the first
        m.out[plane].push_back(b.make(m, p));
    };
    b.drift(o.i("drift", 1));
    const u64 warm = 300000 + 1000 * u64(o.i("warm", 2000)), end = warm + cycles * 1000;
    while (b.now < warm && b.f.sum() < 8) b.step(next);
    u64 s0[2] = {b.sent[0], b.sent[1]}, g0[2] = {b.got[0], b.got[1]};
    std::vector<u64> each;
    for (auto &m : b.u) each.push_back(m->sent[0]);
    const double l0 = b.lat_sum; const u64 n0 = b.lat_n;
    while (b.now < end && b.f.sum() < 8) b.step(next);
    const double cyc = double(cycles);
    double worst = 1e9, senders = 0;
    for (auto &m : b.u) if (m->sent[0] > each[size_t(m->i)]) { senders++; worst = std::min(worst, double(m->sent[0] - each[size_t(m->i)]) / cyc); }
    const double out = double(b.sent[0] - s0[0]) / cyc, in = double(b.got[0] - g0[0]) / cyc;
    if (mode == "port16") j.n("ports", nports).n("block_w", w).n("block_h", h).n("split", split); else j.t("pattern", pat).n("load", load);
    j.n("nx", NX).n("ny", b.NY).n("senders", senders).n("sent_per_cycle", out).n("sent_per_cycle_and_sender", out / std::max(1.0, senders)).n("least_of_one_sender", senders ? worst : 0).n("arrived_per_cycle", in)
        .n("gb_s_per_sender_at_1_ghz", out / std::max(1.0, senders) * MD / 8).n("gb_s_arrived_at_1_ghz", in * MD / 8)
        .n("second_sent_per_cycle", double(b.sent[1] - s0[1]) / cyc).n("second_arrived_per_cycle", double(b.got[1] - g0[1]) / cyc).n("latency_mean_cycles", (b.lat_sum - l0) / double(b.lat_n - n0 + 1) / 1000);
    b.until_quiet(400000000);
    j.n("faults", double(b.f.sum())).t("first", b.f.first);
    j.end();
    return b.f.sum() ? 1 : 0;
}
