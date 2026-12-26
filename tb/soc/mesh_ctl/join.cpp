// Two blocks joined: the packet interface of the controller (pkt_if) and the network. pkt_if sits at the socket of a mesh_end at (0,6), beside it nx x ny mesh_node with
// their real numbers (columns 1.., rows 4..), words of 576 bits in the second plane. One model of a node (tb_node.sv) for all of them, one of pkt_if; the wires are here.
// Every node has its own clock: same frequency, any phase, moving by `move` ps against each other, 20 ps of jitter, and its own end of the reset.
// The program plays the processor on one side and simple units on the other and compares with a reference that knows nothing of routers: registers of random nodes
// (write, bytes, read back, in order), counters by masks from everybody to everybody, records that wait for places, events to the controller.
//   join seed=1 ops=600 nx=1 ny=5 y0=4 dx=500 dy=300 [plant=1|2|3: ready ignored | rows one too far | wrong counter]        nx=8 ny=13 y0=0: all tiles of a die
#include <algorithm>
#include <array>
#include <memory>
#include "bench.h"
#include "Vtb_node.h"
#include "Vpkt_if.h"

static constexpr int YC = 6;
static constexpr u32 ATT = 0xF1E;                                       // rows of the attention tiles
enum { ADD = 1, ACK = 2, REC = 3, REG = 4 };
typedef std::array<u32, 20> Word;                                        // 634 bits
typedef std::array<u32, 16> Rec;                                         // 512 bits
static Word pack(u32 xm, u32 ym, u32 a, int kind, u64 e, const u32 *d) {
    Word w{};
    if (d) memcpy(w.data(), d, 64);
    put(w.data(), 512, 64, e); put(w.data(), 576, 10, xm); put(w.data(), 586, 17, ym); put(w.data(), 605, 25, a); put(w.data(), 630, 4, u64(kind));
    return w;
}
static u32 blank(int n, int o) { return u32(n) * 0x01000193u ^ u32(o) * 0x9E3779B1u; }

struct Unit { std::map<int, u32> mem; std::deque<Word> q; std::deque<int> acks; int free_ev = 2; u32 serial = 0; int sum[64] = {}; };
struct Cell {
    int x = 0, y = 0, n = 0; bool ctl = false, on = false, heard = false, took = false; int age = 0;
    std::unique_ptr<Vtb_node> m; Clock ck; u64 rst = 0, evals = 0; Unit u;
    struct { Cell *c = nullptr; int side = 0; u64 fell = 0; bool level = false; } to[5];
    void eval() { m->eval(); evals++; }
    void reset(bool v) { on = v; m->rst_n = !ctl && v; m->se_rst_n = ctl && v; m->me_rst_n = 0; }
};

struct Bench {
    Opt &o; const int NX, NY, NN, Y0, plant; u64 now = 0, cycles = 0; Rnd r; Faults f; VerilatedContext ctx;
    std::vector<std::unique_ptr<Cell>> cell; Cell *ctl = nullptr; std::unique_ptr<Vpkt_if> p;
    std::array<std::array<u32, 19>, 128> ram{};
    struct { bool ready, err; u32 rdata; bool we, re; int wa, ra; std::array<u32, 19> d; } pre{};
    std::vector<std::map<int, u32>> mem_ref; std::vector<std::array<int, 64>> sum_ref; std::vector<std::deque<Rec>> rec_ref, ev_ref;
    u64 reads = 0, writes = 0, adds = 0, recs = 0, events = 0, masks_sent = 0;
    bool stop = false, quiet = false; int delay[2]; int errs = 0;
    struct Edge { u64 t; Cell *c; u32 clk; }; std::deque<Edge> way[2];
    std::vector<Cell *> rose, hears;

    void fault(const char *kind, const std::string &t) { f.add(now, kind, t); }
    std::string at(int n) const { return "(" + std::to_string(n % NX + 1) + "," + std::to_string(n / NX + Y0) + ")"; }
    Bench(Opt &opt, u64 seed) : o(opt), NX(int(opt.i("nx", 1))), NY(int(opt.i("ny", 5))), NN(NX * NY), Y0(int(opt.i("y0", 4))), plant(int(opt.i("plant", 0))), r(seed * 7919 + 5), mem_ref(size_t(NN)), sum_ref(size_t(NN) + 1), rec_ref(size_t(NN)), ev_ref(size_t(NN)) {
        delay[0] = int(o.i("dx", 0)); delay[1] = int(o.i("dy", 0));
        for (auto &s : sum_ref) s.fill(0);
        ctx.randSeed(int(r.below(1u << 30)) + 1); ctx.randReset(2);
        for (int n = 0; n <= NN; n++) {
            auto c = std::make_unique<Cell>();
            c->ctl = n == NN; c->n = n; c->x = c->ctl ? 0 : n % NX + 1; c->y = c->ctl ? YC : n / NX + Y0;
            c->m = std::make_unique<Vtb_node>(&ctx, ("n" + std::to_string(n)).c_str());
            Vtb_node *m = c->m.get();
            m->clk = m->me_clk = m->se_clk = 0; m->mi_valid = m->si_valid = m->me_tv = m->me_rp = m->se_tv = 0; m->se_rp = c->ctl; m->x_i = m->y_i = 0;
            for (int l = 0; l < 5; l++) m->m_li_clk[l] = m->m_li_v[l] = m->m_li_cr[l] = m->s_li_clk[l] = m->s_li_v[l] = m->s_li_cr[l] = 0;
            c->reset(true); if (c->ctl) ctl = c.get();
            cell.push_back(std::move(c));
        }
        p = std::make_unique<Vpkt_if>(&ctx, "pkt"); p->clk = 0; p->rst_n = 1; p->die = 0; p->b_valid = 0; p->so_valid = 0; p->si_ready = 0;
        auto join = [&](Cell *a, int sa, Cell *b, int sb) { a->to[sa].c = b; a->to[sa].side = sb; b->to[sb].c = a; b->to[sb].side = sa; };
        for (int n = 0; n < NN; n++) {
            if (n + NX < NN) join(cell[size_t(n)].get(), 1, cell[size_t(n + NX)].get(), 0);
            if (n % NX != NX - 1) join(cell[size_t(n)].get(), 3, cell[size_t(n + 1)].get(), 2);
        }
        join(ctl, 4, cell[size_t((YC - Y0) * NX)].get(), 2);
        for (int pass = 0; pass < NX + NY; pass++) for (int n = 0; n < NN; n++) {
            Vtb_node *m = cell[size_t(n)]->m.get();
            m->x_i = n % NX ? cell[size_t(n - 1)]->m->x_o : 1; m->y_i = n / NX ? cell[size_t(n - NX)]->m->y_o : Y0; m->eval();
        }
    }
    ~Bench() { for (auto &c : cell) c->m->final(); p->final(); }

    void settle() {                                                      // the wires between pkt_if and the socket of mesh_end
        Vtb_node *m = ctl->m.get();
        for (int k = 0; k < 3; k++) {
            p->rst_n = m->se_on; p->si_ready = m->se_tr | (plant == 1); p->so_valid = m->se_rv; memcpy(lane(p->so_d), lane(m->se_rd), 80); p->eval();
            m->se_tv = p->si_valid; memcpy(lane(m->se_td), lane(p->si_d), 80);
            if (plant == 2) put(lane(m->se_td), 586, 17, get(lane(p->si_d), 586, 17) << 1);
            if (plant == 3) put(lane(p->so_d), 605, 25, get(lane(m->se_rd), 605, 25) ^ 1);
            ctl->eval();
        }
    }
    void start() {
        const double move = o.num("move", 1760); const int jitter = int(o.i("jitter", 20)); const int spread = int(o.i("spread", 90000));
        // the clocks move from the reset on, so a link may start with its two clocks already spread / 1000 * rate apart from the middle, each: that is part of `move`
        const double half = std::max(0.0, (move - 4 * jitter - 2 * .5 * (spread / 1000 + 50)) / 2);
        for (auto &c : cell) { c->ck.phase = r.range(0, 999); c->ck.jitter = jitter; c->ck.rate = .5; c->ck.lo = -half; c->ck.hi = half; c->ck.start(r, 2000); }
        quiet = true;
        {
            Mute off;                                                    // every register has to see an edge of the reset, also those behind a clock wire without a neighbour
            for (int k = 0; k < 16; k++) for (auto &c : cell) if (!c->ctl) {
                for (int l = 0; l < 4; l++) { c->m->m_li_clk[l] = ~k & 1; if (!c->to[l].c) c->m->s_li_clk[l] = ~k & 1; }
                c->eval();
            }
            while (now < 20000) step();
            for (auto &c : cell) { c->reset(false); c->rst = 40000 + u64(r.range(0, spread)); c->eval(); }
            settle();
            while (now < 39000) step();
        }
        stops = 0; quiet = false;
        for (auto &c : cell) { c->ck.free = true; c->ck.goal = r.one_in(2) ? c->ck.lo : c->ck.hi; }
    }
    // ---- one step: the next edge of any clock; true if the clock of the controller rose
    bool step() {
        u64 t = ~0ull; bool mine = false;
        for (auto &c : cell) { t = std::min(t, c->ck.next()); if (c->rst) t = std::min(t, c->rst); }
        for (auto &q : way) if (!q.empty()) t = std::min(t, q.front().t);
        now = t; ctx.time(now); rose.clear(); hears.clear();
        for (auto &c : cell) {
            if (c->rst == now) { c->rst = 0; c->reset(true); c->eval(); if (c->ctl) settle(); }
            if (c->ck.next() != now) continue;
            const bool up = !c->ck.level;
            if (up) { rose.push_back(c.get()); before(*c); mine |= c->ctl; }
            c->ck.turn();
            if (c->ctl) { p->clk = c->m->se_clk = up; p->eval(); c->eval(); if (up) store(); settle(); } else { c->m->clk = up; c->eval(); }
            u32 lv = 0;
            for (int l = 0; l < 5; l++) lv |= u32(c->m->s_lo_clk[l]) << l;
            for (int k = 0; k < 2; k++) way[k].push_back({now + u64(delay[k]), c.get(), lv});
        }
        for (int k = 0; k < 2; k++) while (!way[k].empty() && way[k].front().t == now) { const Edge e = way[k].front(); way[k].pop_front(); wires(*e.c, k, e.clk); }
        for (Cell *c : hears) { c->eval(); if (c->ctl) settle(); c->heard = false; }
        for (Cell *c : rose) if (!c->ctl && !quiet) after(*c);
        if (stops != errs) { if (!quiet) fault("assertion of the RTL", "see the line above"); errs = quiet ? 0 : stops; if (quiet) stops = 0; }
        return mine;
    }
    void wires(Cell &c, int dir, u32 clk) {                              // the other wires of a link change with the low level of its clock wire and stay for a whole cycle
        Vtb_node *s = c.m.get();
        for (int l = dir ? 0 : 2; l < (dir ? 2 : 5); l++) {
            if ((l == 4) != c.ctl) continue;
            auto &w = c.to[l]; const bool level = clk >> l & 1;
            if (!w.c) { if (s->s_lo_v[l] && !quiet) fault("word into a wire that is not there", at(c.n)); continue; }
            if (level == w.level) continue;
            Vtb_node *m = w.c->m.get();
            if (!level) {
                m->s_li_clk[w.side] = 0; w.level = false; w.fell = w.c->evals;
                m->s_li_v[w.side] = s->s_lo_v[l]; m->s_li_cr[w.side] = s->s_lo_cr[l]; memcpy(lane(m->s_li_d[w.side]), lane(s->s_lo_d[l]), 80);
            } else {
                if (w.fell == w.c->evals) w.c->eval();
                m->s_li_clk[w.side] = 1; w.level = true;
                if (!w.c->heard) { w.c->heard = true; hears.push_back(w.c); }
            }
        }
    }
    void before(Cell &c) {                                               // what the registers take at the edge
        if (c.ctl) {
            cycles++;
            pre.ready = p->b_ready; pre.err = p->b_err; pre.rdata = p->b_rdata; pre.we = p->m_we; pre.re = p->m_re; pre.wa = p->m_wa; pre.ra = p->m_ra; memcpy(pre.d.data(), lane(p->m_d), 76);
            return;
        }
        if (quiet) return;
        Vtb_node *m = c.m.get();
        if (m->si_valid && m->si_ready) c.took = true;
        if (m->so_valid) arrive(c, lane(m->so_d));
        if (m->mo_valid) fault("a word in the memory plane", at(c.n));
        if (c.on && c.age < 16) c.age++;
        if (c.age == 16) think(c);
    }
    void store() { if (pre.re) memcpy(lane(p->m_q), ram[size_t(pre.ra)].data(), 76); if (pre.we) ram[size_t(pre.wa)] = pre.d; }
    void after(Cell &c) {
        Vtb_node *m = c.m.get();
        if (c.took) { m->si_valid = 0; c.took = false; }
        if (!m->si_valid && c.age == 16 && !c.u.q.empty()) { memcpy(lane(m->si_d), c.u.q.front().data(), 80); m->si_valid = 1; c.u.q.pop_front(); }
    }
    // ---- the units
    void add_all(u32 xm, u32 ym, int k, int v) {
        for (int n = 0; n < NN; n++) if (xm >> (n % NX + 1) & 1 && ym >> (n / NX + Y0) & 1) sum_ref[size_t(n)][size_t(k)] += v;
        if (xm & 1 && ym >> YC & 1) sum_ref[size_t(NN)][size_t(k)] += v;
        masks_sent++;
    }
    void masks(u32 &xm, u32 &ym) {                                       // any set of nodes that exist; column 0 only with row 6 alone
        xm = ym = 0;
        while (!xm) for (int x = 1; x <= NX; x++) xm |= u32(r.one_in(2)) << x;
        while (!ym) for (int y = Y0; y < Y0 + NY; y++) ym |= u32(r.one_in(3)) << y;
        if (r.one_in(4)) { ym = 1u << YC; xm |= 1; }
    }
    void arrive(Cell &c, const u32 *w) {
        Unit &u = c.u; const u32 a = u32(get(w, 605, 25)), oo = a & 0x3ffff, op = a >> 18 & 3; const u64 e = get(w, 512, 64); const int kind = int(get(w, 630, 4));
        if (!(get(w, 576, 10) >> c.x & 1) || !(get(w, 586, 17) >> c.y & 1)) fault("own place not in the masks", at(c.n));
        switch (kind) {
        case REG: {
            auto i = u.mem.find(int(oo)); u32 v = i == u.mem.end() ? blank(c.n, int(oo)) : i->second;
            if (op == 1) { for (int b = 0; b < 4; b++) if (e >> (10 + b) & 1) v = (v & ~(255u << 8 * b)) | (w[0] & 255u << 8 * b); u.mem[int(oo)] = v; }
            else if (op == 0) { u32 d[16] = {v}; u.q.push_back(pack(1u << (e & 15), 1u << (e >> 4 & 31), (a >> 20) << 20 | 2u << 18 | oo, REG, 0, d)); }
            else fault("register packet", "op " + std::to_string(op) + " at " + at(c.n));
            break; }
        case ADD: u.sum[a >> 8 & 63] += int(a & 255); break;
        case REC: {
            auto &q = rec_ref[size_t(c.n)];
            if (q.empty()) fault("a record that nobody sent", at(c.n));
            else { if (memcmp(q.front().data(), w, 64)) fault("wrong record", at(c.n)); q.pop_front(); }
            u.acks.push_back(5 + r.range(0, 80));
            break; }
        case ACK: if (u.free_ev < 2) u.free_ev++; else fault("a place too many", at(c.n)); break;
        default: fault("kind", std::to_string(kind) + " at " + at(c.n));
        }
    }
    void think(Cell &c) {
        Unit &u = c.u;
        if (!u.acks.empty() && --u.acks.front() == 0) { u.acks.pop_front(); u.q.push_back(pack(1, 1u << YC, u32(c.x) << 15 | u32(c.y) << 10 | 2u << 8, ACK, 0, nullptr)); }
        if (stop || u.q.size() >= 4) return;
        if (u.free_ev && r.one_in(100)) {                                // an event for the controller: {.., die, y, x, type}
            Rec d; for (auto &x : d) x = u32(r.next());
            d[0] = (d[0] & ~0x3fffu) | u32(c.y) << 8 | u32(c.x) << 4 | 2; d[1] = u.serial++; u.free_ev--;
            ev_ref[size_t(c.n)].push_back(d); u.q.push_back(pack(1, 1u << YC, 0, REC, u64(c.n), d.data()));
        } else if (r.below(10) < 3) {                                    // traffic between the nodes
            u32 xm, ym; const int k = int(r.below(64)), v = int(r.below(16));
            masks(xm, ym); add_all(xm, ym, k, v); u.q.push_back(pack(xm, ym, u32(k) << 8 | u32(v), ADD, 0, nullptr));
        }
    }
    // ---- the processor
    void cycle() { while (!step()) {} }
    void cycles_(int n) { while (n-- > 0) cycle(); }
    u32 bus(bool wr, u32 a, u32 d, u32 be = 15) {
        p->b_valid = 1; p->b_write = wr; p->b_addr = a; p->b_wdata = d; p->b_be = CData(be);
        int n = 0;
        do { cycle(); if (++n > 60000) { fault("the bus hangs", std::to_string(a)); break; } } while (!pre.ready);
        const u32 q = pre.rdata; char b[60];
        if (pre.err) { snprintf(b, sizeof b, "%s %08x", wr ? "write" : "read", a); fault("bus error", b); }
        p->b_valid = 0;
        if (r.one_in(4)) cycle();
        return q;
    }
    void out(u32 a, u32 d) { bus(true, a, d); }
    u32 in(u32 a) { return bus(false, a, 0); }
    static u32 node_reg(int x, int y, int oo) { return 1u << 30 | u32(x) << 25 | u32(y) << 20 | u32(oo) << 2; }
    void one_event() {
        if (!in(0x200000CC)) return;
        Rec d; for (int i = 0; i < 16; i++) d[size_t(i)] = in(0x20000080 + 4 * u32(i));
        const int k = (int(d[0] >> 8 & 31) - Y0) * NX + int(d[0] >> 4 & 15) - 1;
        if (k < 0 || k >= NN || ev_ref[size_t(k)].empty()) fault("an event that nobody sent", std::to_string(k));
        else { if (ev_ref[size_t(k)].front() != d) fault("wrong event", at(k)); ev_ref[size_t(k)].pop_front(); }
        out(0x200000CC, 0); events++;
    }
    void job() {
        const int x = r.range(1, NX), y = r.range(Y0, Y0 + NY - 1), n = (y - Y0) * NX + x - 1, oo = r.range(0, 7) * 5, c = r.range(0, 99); const u32 d = u32(r.next()); u32 xm, ym;
        auto ref = [&]() { auto i = mem_ref[size_t(n)].find(oo); return i == mem_ref[size_t(n)].end() ? blank(n, oo) : i->second; };
        if (c < 35) {
            const u32 be = r.one_in(3) ? u32(r.range(1, 15)) : 15; u32 v = ref();
            bus(true, node_reg(x, y, oo), d, be); writes++;
            for (int b = 0; b < 4; b++) if (be >> b & 1) v = (v & ~(255u << 8 * b)) | (d & 255u << 8 * b);
            mem_ref[size_t(n)][oo] = v;
        } else if (c < 65) {
            const u32 q = in(node_reg(x, y, oo)); reads++; char b[90];
            if (q != ref()) { snprintf(b, sizeof b, "%d of %s: %08x, reference %08x", oo, at(n).c_str(), q, ref()); fault("register", b); }
        } else if (c < 80) {
            const int k = r.range(0, 63), v = r.range(0, 255); masks(xm, ym);
            out(0x20000048, xm); out(0x2000004C, ym); add_all(xm, ym, k, v); adds++; out(0x20000050, u32(ADD) << 28 | u32(k) << 8 | u32(v));
        } else if (c < 92) {                                             // a record for attention tiles or vector tiles (row 6)
            Rec w; for (int i = 0; i < 16; i++) { w[size_t(i)] = u32(r.next()); out(0x20000000 + 4 * u32(i), w[size_t(i)]); }
            xm = 0; while (!xm) for (int i = 1; i <= NX; i++) xm |= u32(r.one_in(2)) << i;
            const u32 att = ATT & ((1u << (Y0 + NY)) - (1u << Y0)); ym = 0;
            if (r.one_in(4)) ym = 1u << YC; else while (!ym) ym = att & u32(r.next());
            for (int m = 0; m < NN; m++) if (xm >> (m % NX + 1) & 1 && ym >> (m / NX + Y0) & 1) rec_ref[size_t(m)].push_back(w);
            out(0x20000048, xm); out(0x2000004C, ym); recs++; out(0x20000050, u32(REC) << 28);
        } else one_event();
    }
    size_t left() const { size_t n = 0; for (int i = 0; i < NN; i++) n += ev_ref[size_t(i)].size() + rec_ref[size_t(i)].size(); return n; }
    void run(int ops) {
        start();
        while (!ctl->m->se_on) cycle();
        cycles_(5);
        for (int i = 0; i < ops && f.sum() < 8; i++) job();
        stop = true; if (f.sum() >= 8) return;
        cycles_(3000);
        for (int i = 0; i < 400 && left() && f.sum() < 8; i++) { one_event(); cycles_(20); }
        cycles_(1500);
        if (left()) fault("never came", std::to_string(left()) + " records or events");
        char b[120];
        for (int n = 0; n < NN; n++) for (int k = 0; k < 64; k++) if (cell[size_t(n)]->u.sum[k] != sum_ref[size_t(n)][size_t(k)]) { snprintf(b, sizeof b, "%d of %s: %d, reference %d", k, at(n).c_str(), cell[size_t(n)]->u.sum[k], sum_ref[size_t(n)][size_t(k)]); fault("counter", b); }
        for (int k = 1; k < 64; k++) { const u32 q = in(0x23000000 + 4 * u32(k)); if (q != (u32(sum_ref[size_t(NN)][size_t(k)]) & 0xffff)) { snprintf(b, sizeof b, "%d: %u, reference %d", k, q, sum_ref[size_t(NN)][size_t(k)]); fault("counter of the controller", b); } }
        for (int n = 0; n < NN; n++) { const int y = n / NX + Y0; const u32 q = in(0x20000800 + 4 * u32(y * 16 + n % NX + 1)) & 255, want = y == YC ? 16 : ATT >> y & 1 ? 4 : 0; if (q != want) fault("free places", at(n) + ": " + std::to_string(q)); }
        const u32 q = in(0x200000E4); if (q) fault("ERROR register", std::to_string(q));
    }
};

int main(int argc, char **argv) {
    setvbuf(stdout, nullptr, _IOLBF, 0);                                 // a run that is cut off keeps its lines
    Opt o(argc, argv); const u64 seed = u64(o.i("seed", 1)); const int ops = int(o.i("ops", 600));
    Bench b(o, seed);
    b.run(ops);
    Json j; j.t("bench", "join").n("seed", double(seed)).n("nx", b.NX).n("ny", b.NY).n("y0", b.Y0).n("plant", b.plant).n("dx", b.delay[0]).n("dy", b.delay[1]).n("ops", ops).n("cycles", double(b.cycles)).n("register_writes", double(b.writes)).n("register_reads", double(b.reads)).n("adds", double(b.adds))
        .n("records", double(b.recs)).n("events", double(b.events)).n("words_by_mask", double(b.masks_sent)).n("faults", double(b.f.sum())).t("first", b.f.first);
    j.end();
    return b.f.sum() != 0;
}
