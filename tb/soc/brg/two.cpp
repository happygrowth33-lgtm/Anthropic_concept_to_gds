// Two small meshes and the bridges between them: columns 7 and 8 and rows 5 to 7 of each die, every tile with the real routers and links on its own clock phase, both planes at
// full width; bridge nodes, adapters and the models of the PHYs in between (tb_two.sv). Behind the sockets stand models: ports of HBM in rows 5 and 7, vector tiles in row 6.
// Checked from socket to socket (soc.md 5.2 to 5.5, 12): every target gets one copy with the same bits, nobody else gets one, in the order of the sender; a write in the other
// die has a place 96 to 127 that is free at its port; its sender gets one ACK, after the port has stored it; nothing is reported as lost while both dies live.
// Options name=value: seed, cycles, mem, sec (most words offered in 1,000 cycles), err, le, rt, lat, trdy as in brg.cpp, wire (ps), reset0/1=from:length, show.
#include "ref.h"
#include "Vtb_node.h"
#include "Vtb_two.h"
#include <memory>

enum { NX = 2, NY = 3, X0 = 7, Y0 = 5, N = NX * NY, VEC_PLACES = 48 };
struct Mod { u64 evals = 0; bool heard = false; virtual void ev() = 0; void eval() { ev(); evals++; } virtual ~Mod() {} };
struct Node : Mod { std::unique_ptr<Vtb_node> m; void ev() override { m->eval(); } };
struct Both : Mod { std::unique_ptr<Vtb_two> m; void ev() override { m->eval(); } };
struct Wire {                                                           // one direction of a link: the pins of the sender, the pins of the receiver
    const CData *c, *v, *cr; const u32 *d;
    Mod *to; CData *rc, *rv, *rcr; u32 *rd; int words;
    bool level = false; u64 fell = 0;
};
struct Dom {                                                            // what runs on one clock: a tile with its unit, or the bridge of a die
    int die = 0, x = 0, y = 0, n = 0; bool bridge = false;
    Mod *mod = nullptr; Vtb_node *m = nullptr;
    Clock ck; u64 rst = 0; bool on = true, took[2] = {};
    std::vector<Wire> out;
    Pkt now[2];                                                         // offered now
    std::multimap<u64, int> acks;                                       // a port: time at which a place is given back
    std::vector<int> room;                                              // a vector tile: its free places
    int load[2] = {};
};
struct Exp { Pkt p; int sn, tn; u32 left, all; u64 seq, t; bool may = false, old = false; };        // tn: 6 x die of the targets; left: nodes that wait for it
struct Write { u64 id = 0; int port = -1; bool stored = false, lost = false; u64 t = 0; };

struct Bench {
    const Opt &o;
    Rnd r;
    Faults f;
    VerilatedContext ctx;
    std::vector<std::unique_ptr<Node>> node;
    Both two;
    std::vector<std::unique_ptr<Dom>> dom;                              // 12 tiles, then the 2 bridges
    u64 now = 0, seq = 0, number = 1, last_move = 0;
    std::unordered_map<u64, Exp> exp;
    std::unordered_map<u64, char> done;                                 // came everywhere; bit 1: the die; bit 0: may come again, because that die has been reset since
    u64 last[3][2 * N][2 * N] = {};                                     // class, sender, target
    Write open[2][NX][64];                                              // writes of the vector tiles into the other die
    int busy[2 * N][32] = {};                                           // places of the bridge at a port: 1 in use
    struct Edge { u64 t; Wire *w; bool level; };
    std::deque<Edge> way;
    std::vector<Mod *> hears;
    bool quiet = true;
    const u64 cycles; const int mem, sec, wire;
    int le_left[2] = {}, rt_left[2] = {}; const i64 le, rt; u64 n_le = 0, n_rt = 0, losses = 0, words[2] = {}, small[2] = {}, acks = 0, local = 0, again = 0, asserts = 0;
    struct Sum { u64 n = 0, lo = ~0ull, hi = 0; double t = 0; void add(u64 d) { n++; t += double(d); lo = std::min(lo, d); hi = std::max(hi, d); } } late[3];
    bool err_seen[2] = {}, was_reset = false;

    Bench(const Opt &oo) : o(oo), r(u64(oo.i("seed", 1)) * 7919 + 3), cycles(u64(oo.i("cycles", 20000))), mem(int(oo.i("mem", 600))), sec(int(oo.i("sec", 600))), wire(int(oo.i("wire", 0))), le(oo.i("le", 0)), rt(oo.i("rt", 0)) {
        f.show = int(o.i("show", 10));
        ctx.randSeed(int(r.below(1u << 30)) + 1); ctx.randReset(2);
        two.m = std::make_unique<Vtb_two>(&ctx, "two");
        Vtb_two *t = two.m.get();
        t->clk = 0; t->rst_n = 3; t->cfg_lat = CData(o.i("lat", 8)); t->cfg_trdy_pm = SData(o.i("trdy", 0)); t->cfg_err = IData(o.num("err", 0) * 0x1p32);
        t->cfg_sb_lose = IData(o.num("sb_lose", 0) * 0x1p32); t->cfg_sb_err = IData(o.num("sb_err", 0) * 0x1p32); t->do_linkerror = t->do_retrain = 0;
        for (int i = 0; i < 6; i++) t->m_li_clk[i] = t->m_li_v[i] = t->m_li_cr[i] = 0;
        for (int i = 0; i < 2; i++) t->s_li_clk[i] = t->s_li_v[i] = t->s_li_cr[i] = 0;
        for (int n = 0; n < 2 * N; n++) {
            node.push_back(std::make_unique<Node>());
            node.back()->m = std::make_unique<Vtb_node>(&ctx, ("n" + std::to_string(n)).c_str());
            dom.push_back(std::make_unique<Dom>());
            Dom &d = *dom.back(); Vtb_node *m = node.back()->m.get();
            d.n = n; d.die = n / N; d.x = X0 + n % NX; d.y = Y0 + n % N / NX; d.mod = node.back().get(); d.m = m;
            m->clk = m->me_clk = m->se_clk = 0; m->mi_valid = m->si_valid = m->me_tv = m->me_rp = m->se_tv = m->se_rp = 0; m->rst_n = 1; m->me_rst_n = m->se_rst_n = 0;
            m->x_i = CData(d.x); m->y_i = CData(d.y);
            for (int l = 0; l < 5; l++) m->m_li_clk[l] = m->m_li_v[l] = m->m_li_cr[l] = m->s_li_clk[l] = m->s_li_v[l] = m->s_li_cr[l] = 0;
            if (d.y == 6) all_room(d);
        }
        for (int i = 0; i < 2; i++) { dom.push_back(std::make_unique<Dom>()); Dom &d = *dom.back(); d.die = i; d.n = -1; d.bridge = true; d.mod = &two; }
        // sides: 0 north, 1 south, 2 west, 3 east
        auto tile = [&](int a, int sa, int b, int sb) {                 // the way from tile a to tile b, both planes
            Vtb_node *p = node[size_t(a)]->m.get(), *q = node[size_t(b)]->m.get();
            dom[size_t(a)]->out.push_back({&p->m_lo_clk[sa], &p->m_lo_v[sa], &p->m_lo_cr[sa], lane(p->m_lo_d[sa]), node[size_t(b)].get(), &q->m_li_clk[sb], &q->m_li_v[sb], &q->m_li_cr[sb], lane(q->m_li_d[sb]), 67});
            dom[size_t(a)]->out.push_back({&p->s_lo_clk[sa], &p->s_lo_v[sa], &p->s_lo_cr[sa], lane(p->s_lo_d[sa]), node[size_t(b)].get(), &q->s_li_clk[sb], &q->s_li_v[sb], &q->s_li_cr[sb], lane(q->s_li_d[sb]), 20});
        };
        for (int d = 0; d < 2; d++) {
            for (int k = 0; k < N; k++) {
                const int n = d * N + k;
                if (k % NX == 0) { tile(n, 3, n + 1, 2); tile(n + 1, 2, n, 3); }
                if (k + NX < N) { tile(n, 1, n + NX, 0); tile(n + NX, 0, n, 1); }
            }
            for (int k = 0; k < NY; k++) {                              // the bridge stands east of column 8
                const int n = d * N + k * NX + 1, i = 3 * d + k;
                Vtb_node *p = node[size_t(n)]->m.get();
                dom[size_t(n)]->out.push_back({&p->m_lo_clk[3], &p->m_lo_v[3], &p->m_lo_cr[3], lane(p->m_lo_d[3]), &two, &t->m_li_clk[i], &t->m_li_v[i], &t->m_li_cr[i], lane(t->m_li_d[i]), 67});
                dom[size_t(2 * N + d)]->out.push_back({&t->m_lo_clk[i], &t->m_lo_v[i], &t->m_lo_cr[i], lane(t->m_lo_d[i]), node[size_t(n)].get(), &p->m_li_clk[3], &p->m_li_v[3], &p->m_li_cr[3], lane(p->m_li_d[3]), 67});
                if (k != 1) continue;
                dom[size_t(n)]->out.push_back({&p->s_lo_clk[3], &p->s_lo_v[3], &p->s_lo_cr[3], lane(p->s_lo_d[3]), &two, &t->s_li_clk[d], &t->s_li_v[d], &t->s_li_cr[d], lane(t->s_li_d[d]), 20});
                dom[size_t(2 * N + d)]->out.push_back({&t->s_lo_clk[d], &t->s_lo_v[d], &t->s_lo_cr[d], lane(t->s_lo_d[d]), node[size_t(n)].get(), &p->s_li_clk[3], &p->s_li_v[3], &p->s_li_cr[3], lane(p->s_li_d[3]), 20});
            }
        }
        for (auto &n : node) n->eval();
        two.eval();
    }
    ~Bench() { for (auto &n : node) n->m->final(); two.m->final(); }
    static void all_room(Dom &d) { d.room.clear(); for (int i = 0; i < VEC_PLACES; i++) d.room.push_back(i); }
    void set_clk(Dom &d) { if (d.bridge) two.m->clk = CData((two.m->clk & ~(1u << d.die)) | u32(d.ck.level) << d.die); else d.m->clk = d.ck.level; }
    void set_rst(Dom &d, bool on) { d.on = on; if (d.bridge) two.m->rst_n = CData((two.m->rst_n & ~(1u << d.die)) | u32(on) << d.die); else d.m->rst_n = on; }

    void start() {
        const double move = o.num("move", 1760);
        const int jitter = int(o.i("jitter", 20));
        for (auto &d : dom) { d->ck.period = o.num("period", 1000); d->ck.phase = r.range(0, 999); d->ck.jitter = jitter; d->ck.rate = o.num("rate", .5); d->ck.hi = std::max(0., (move - 4 * jitter) / 2); d->ck.lo = -d->ck.hi; d->ck.start(r, 2000); }
        Mute off;
        // sides without a neighbour have no clock. A chip clears their registers by the level of the reset, a simulation only at an edge
        for (int k = 0; k < 16; k++) for (int n = 0; n < 2 * N; n++) {
            Vtb_node *m = node[size_t(n)]->m.get(); const int x = n % NX, y = n % N / NX;
            for (int l = 0; l < 4; l++) {
                const bool wall = l == 0 ? y == 0 : l == 1 ? y == NY - 1 : l == 2 ? x == 0 : false;
                if (wall) m->m_li_clk[l] = m->s_li_clk[l] = ~k & 1;
                if (l == 3 && x == 1 && y != 1) m->s_li_clk[l] = ~k & 1;                                // the second plane meets the bridge in row 6 only
            }
            node[size_t(n)]->eval();
        }
        while (now < 20000) step();
        const u64 spread = u64(o.i("spread", 200000));
        for (auto &d : dom) { set_rst(*d, false); d->rst = 40000 + r.below(u32(spread)); d->mod->eval(); }
        stops = 0;
    }
    // ---- the next edge of any clock
    void step() {
        u64 t = ~0ull;
        for (auto &d : dom) { t = std::min(t, d->ck.next()); if (d->rst) t = std::min(t, d->rst); }
        if (!way.empty()) t = std::min(t, way.front().t);
        now = t; ctx.time(now); hears.clear();
        std::vector<Dom *> rose;
        for (auto &p : dom) {
            Dom &d = *p;
            if (d.rst && d.rst <= now) { d.rst = 0; set_rst(d, true); quiet = false; }
            if (d.ck.next() != now) continue;
            if (!d.ck.level) { rose.push_back(&d); if (d.on && !quiet && !d.bridge) before(d); }
            d.ck.turn(); set_clk(d); d.mod->eval();
            for (Wire &w : d.out) way.push_back({now + u64(wire), &w, bool(*w.c)});
        }
        while (!way.empty() && way.front().t == now) {
            Wire &w = *way.front().w; const bool level = way.front().level; way.pop_front();
            if (level == w.level) continue;
            if (!level) { *w.rc = 0; w.level = false; w.fell = w.to->evals; *w.rv = *w.v; *w.rcr = *w.cr; memcpy(w.rd, w.d, size_t(w.words) * 4); }
            else {
                if (w.fell == w.to->evals) w.to->eval();                // the receiver has to see the low level first
                *w.rc = 1; w.level = true;
                if (!w.to->heard) { w.to->heard = true; hears.push_back(w.to); }
            }
        }
        for (Mod *m : hears) { m->eval(); m->heard = false; }
        for (Dom *d : rose) if (d->on && !quiet) { if (d->bridge) steer(*d); else after(*d); }
        if (stops) { if (!quiet && !asserts++) f.add(now, "assertion", "see the line above"); stops = 0; }
    }
    void steer(Dom &d) {                                                // in the clock of a bridge: what happens to the link, and what the bridge reports
        Vtb_two *t = two.m.get(); const int i = d.die;
        if (le && now < cycles * 1000 && r.one_in(u32(le))) { le_left[i] = 1; n_le++; }
        if (rt && now < cycles * 1000 && r.one_in(u32(rt))) { rt_left[i] = 1; n_rt++; }
        auto bit = [&](CData &c, bool v) { c = CData((c & ~(1u << i)) | u32(v) << i); };
        bit(t->do_linkerror, le_left[i] > 0); bit(t->do_retrain, rt_left[i] > 0);
        if (le_left[i]) le_left[i]--;
        if (rt_left[i]) rt_left[i]--;
        if (t->lost_valid >> i & 1) { losses++; if (!was_reset) f.add(now, "report", "die " + std::to_string(i) + " reports a loss, but both dies live"); }
        if ((t->err >> i & 1) && !err_seen[i]) { err_seen[i] = true; f.add(now, "error bit", "bridge of die " + std::to_string(i)); }
    }

    // ---- packets
    static int at(int die, int x, int y) { return die * N + (y - Y0) * NX + x - X0; }
    static std::string name(int n) { return "die " + std::to_string(n / N) + " (" + std::to_string(X0 + n % NX) + "," + std::to_string(Y0 + n % N / NX) + ")"; }
    static u32 targets(const Pkt &p) { u32 m = 0; for (int k = 0; k < N; k++) if ((p.hdr(FD(HDR_XM)) >> (X0 + k % NX) & 1) && (p.hdr(FD(HDR_YM)) >> (Y0 + k / NX) & 1)) m |= 1u << k; return m; }
    static int cls(const Pkt &p) { return p.plane == SEC ? 2 : p.hwr() ? 0 : 1; }
    void entered(Dom &d, const Pkt &p) {                                // the mesh has taken a packet
        last_move = now;
        if (p.plane == SEC && p.hdr(FD(HDR_XM)) == 1 << 9) {            // a port gives a place back
            const int pl = int(p.addr(FD(A_ACK_PLACE))) - 96;
            busy[d.n][pl] = 0;
            for (auto &a : open[1 - d.die]) for (Write &w : a) if (w.port == d.n * 32 + pl) { w.stored = true; w.t = now; w.port = -2; }
            return;
        }
        const bool far = p.hdr(FD(HDR_FAR));
        Exp e; e.p = p; e.p.hdr(FD(HDR_FAR), 0); e.sn = d.n; e.tn = (far ? 1 - d.die : d.die) * N; e.all = e.left = targets(p); e.seq = ++seq; e.t = now;
        if (far && p.hwr()) { Write &w = open[d.die][d.x - X0][p.hdr(FD(HDR_PLACE)) & 63]; w = Write(); w.id = p.id(); }
        exp.emplace(p.id(), e);
        if (!far) local++;
    }
    void arrived(Dom &d, const Pkt &p) {
        last_move = now;
        auto i = exp.find(p.id());
        if (i == exp.end()) {
            if (p.plane == SEC && p.kind() == KIND_ACK && p.addr(FD(A_ACK_WHAT)) == 1) { ack(d, p); return; }
            auto h = done.find(p.id());
            if (h != done.end() && (h->second & 1)) { again++; if (cls(p) == 0) store(d, p, nullptr); return; }        // the die was reset since, its bridge could not have said that this came
            f.add(now, h == done.end() ? "unknown" : "twice", Ref::str(p) + " at " + name(d.n)); return;
        }
        Exp &e = i->second;
        const int k = d.n - e.tn;
        if (k < 0 || k >= N || !(e.all >> k & 1)) { f.add(now, "wrong place", Ref::str(p) + " at " + name(d.n)); return; }
        if (!(e.left >> k & 1) && !e.old) { f.add(now, "twice", Ref::str(p) + " at " + name(d.n)); return; }
        Pkt q = p; const bool other = e.sn / N != e.tn / N;
        if (other && p.hwr() && e.p.hwr()) q.hdr(FD(HDR_PLACE), e.p.hdr(FD(HDR_PLACE)));
        for (int j = 0; j < WORDS[p.plane]; j++)
            if (u32 x = q.w[j] ^ e.p.w[j]) { f.add(now, "bits", Ref::str(p) + " at " + name(d.n) + ": bit " + std::to_string(j * 32 + __builtin_ctz(x)) + " is wrong, wanted " + Ref::str(e.p)); break; }
        if (other && cls(p) == 0) store(d, p, &e);
        u64 &l = last[cls(p)][e.sn][d.n];
        if (e.seq < l && !e.old) f.add(now, "order", Ref::str(p) + " at " + name(d.n) + " came after a later one from " + name(e.sn)); else l = std::max(l, e.seq);
        if (other) { (cls(p) == 2 ? small : words)[e.sn / N]++; if (!e.may && !e.old) late[cls(p) == 2 ? 1 : 0].add(now - e.t); }
        e.left &= ~(1u << k);
        if (!e.left) { done[p.id()] = char(e.tn / N * 2); exp.erase(i); }
    }
    void store(Dom &d, const Pkt &p, const Exp *e) {                    // a write from the other die reaches a port
        const int pl = int(p.hdr(FD(HDR_PLACE)));
        if (pl < 96 || pl > 127) { f.add(now, "place", Ref::str(p) + ": not a place of the bridge"); return; }
        if (busy[d.n][pl - 96]) f.add(now, "place", Ref::str(p) + " at " + name(d.n) + ": this place is in use");
        busy[d.n][pl - 96] = 1;
        d.acks.emplace(now + 1000 * u64(r.range(40, 300)), pl);
        for (auto &a : open[1 - d.die]) for (Write &w : a) if (w.id == p.id() && (!e || !e->may)) w.port = d.n * 32 + pl - 96;
    }
    void ack(Dom &d, const Pkt &p) {                                    // for a vector tile: a write is stored in the other die
        const int i = int(p.addr(FD(A_ACK_PLACE)));
        if (d.y != 6 || i >= VEC_PLACES || !open[d.die][d.x - X0][i].id) { f.add(now, "ack", Ref::str(p) + " at " + name(d.n) + ": no write waits for that"); return; }
        Write &w = open[d.die][d.x - X0][i];
        if (!w.stored && !w.lost) f.add(now, "ack", Ref::str(p) + " at " + name(d.n) + ": the port has not stored it yet");
        if (w.stored && !w.lost) late[2].add(now - w.t);
        w = Write(); d.room.push_back(i); acks++;
    }

    // ---- sockets
    void before(Dom &d) {
        Vtb_node *m = d.m; Pkt p;
        if (m->mi_valid && m->mi_ready) { entered(d, d.now[0]); d.took[0] = true; }
        if (m->si_valid && m->si_ready) { entered(d, d.now[1]); d.took[1] = true; }
        if (m->mo_valid) { p.load(MEM, lane(m->mo_d)); arrived(d, p); }
        if (m->so_valid) { p.load(SEC, lane(m->so_d)); arrived(d, p); }
    }
    void after(Dom &d) {
        Vtb_node *m = d.m;
        const bool more = now < cycles * 1000;
        if (d.took[0]) m->mi_valid = d.took[0] = false;
        if (d.took[1]) m->si_valid = d.took[1] = false;
        if (r.one_in(1500)) for (int p = 0; p < 2; p++) { static const int part[4] = {0, 10, 40, 100}; d.load[p] = (p ? sec : mem) * part[r.below(4)] / 100; }
        if (!m->mi_valid && more && r.chance(d.load[0] / 1000.) && make_word(d)) { memcpy(lane(m->mi_d), d.now[0].w, 67 * 4); m->mi_valid = 1; }
        if (!m->si_valid) {
            const bool ack = !d.acks.empty() && d.acks.begin()->first <= now;
            if (ack && r.chance(.7)) {
                Pkt &p = d.now[1]; p = Pkt(); fill(p.w, 0, 576, r.next());
                p.hdr(FD(HDR_XM), 1ull << 9); p.hdr(FD(HDR_YM), 1ull << 6); p.hdr(FD(HDR_KIND), KIND_ACK);
                p.addr(FD(A_ACK_PLACE), u64(d.acks.begin()->second)); p.addr(FD(A_ACK_X), u64(d.x)); p.addr(FD(A_ACK_Y), u64(d.y));
                d.acks.erase(d.acks.begin()); m->si_valid = 1;
            } else if (more && r.chance(d.load[1] / 1000.)) { make_small(d); m->si_valid = 1; }
            if (m->si_valid) memcpy(lane(m->si_d), d.now[1].w, 20 * 4);
        }
    }
    void number_it(Pkt &p) { put(p.w, 0, 64, Rnd::mix(number++ * 0x9E3779B97F4A7C15ull)); }
    void aim(Pkt &p) { p.hdr(FD(HDR_XM), u64(1 + r.below(3)) << X0); p.hdr(FD(HDR_YM), u64(1 + r.below(7)) << Y0); if (r.one_in(2)) { p.hdr(FD(HDR_XM), 1ull << (X0 + r.below(2))); p.hdr(FD(HDR_YM), 1ull << (Y0 + r.below(3))); } }
    bool make_word(Dom &d) {
        Pkt &p = d.now[0]; p = Pkt(); p.plane = MEM; fill(p.w, 0, BITS[MEM], r.next()); number_it(p);
        const int kind = int(r.below(10));
        if (d.y == 6 && kind < 7) {                                     // a write of a vector tile, most of them into the other die
            const bool far = kind < 6;
            if (far) { if (d.room.empty()) return false; const size_t k = r.below(u32(d.room.size())); p.hdr(FD(HDR_PLACE), u64(512 + (d.x - 1) * 64 + d.room[k])); d.room[k] = d.room.back(); d.room.pop_back(); }
            else p.hdr(FD(HDR_PLACE), r.below(96));
            p.hdr(FD(HDR_XM), 1ull << (X0 + r.below(2))); p.hdr(FD(HDR_YM), r.one_in(2) ? 1 << 5 : 1 << 7); p.hdr(FD(HDR_FAR), far); p.hdr(FD(HDR_KIND), KIND_HWR);
            return true;
        }
        static const int k[3] = {KIND_BLK, KIND_OPR, KIND_VEC};
        aim(p); p.hdr(FD(HDR_FAR), r.one_in(20)); p.hdr(FD(HDR_KIND), u64(k[r.below(3)]));              // words inside the die; now and then one that the plan does not have
        return true;
    }
    void make_small(Dom &d) {
        Pkt &p = d.now[1]; p = Pkt(); fill(p.w, 0, BITS[SEC], r.next()); number_it(p);
        const int kind = int(r.below(9));
        aim(p); p.hdr(FD(HDR_FAR), r.one_in(2)); p.hdr(FD(HDR_KIND), u64(kind));
        if (kind == KIND_ACK && p.addr(FD(A_ACK_WHAT)) == 1) p.addr(FD(A_ACK_WHAT), r.one_in(2) ? 0 : 2);
    }

    // ---- the whole die goes into reset and forgets everything
    void reset(int i, u64 length) {
        was_reset = true;
        for (auto &q : dom) if (q->die == i) {
            Dom &d = *q; set_rst(d, false); d.rst = now + length + r.below(20000); d.took[0] = d.took[1] = false; d.acks.clear();
            if (!d.bridge) { d.m->mi_valid = d.m->si_valid = 0; if (d.y == 6) all_room(d); for (int &b : busy[d.n]) b = 0; for (auto &c : last) for (int k = 0; k < 2 * N; k++) c[d.n][k] = c[k][d.n] = 0; }
            d.mod->eval();
        }
        err_seen[i] = false;
        for (auto &a : open[i]) for (Write &w : a) w = Write();
        for (auto &a : open[1 - i]) for (Write &w : a) if (w.id) { w.lost = true; w.port = -1; }            // its ACK comes from the port, or from the bridge
        for (auto k = exp.begin(); k != exp.end();) {
            Exp &e = k->second; const bool from = e.sn / N == i, to = e.tn / N == i;
            if (from && to) { k = exp.erase(k); continue; }
            if (from || to) { e.may = true; e.old = to; if (to) e.left = e.all; }
            ++k;
        }
        for (auto &k : done) if (k.second >> 1 == i) k.second |= 1;
    }

    int run() {
        start();
        u64 at[2] = {~0ull, ~0ull}, len[2] = {};
        for (int i = 0; i < 2; i++) { const std::string s = o.str(i ? "reset1" : "reset0", ""); if (auto c = s.find(':'); c != std::string::npos) { at[i] = u64(atoll(s.c_str())) * 1000; len[i] = u64(atoll(s.c_str() + c + 1)) * 1000; } }
        const u64 calm = u64(o.i("quiet", 40000)) * 1000;
        bool moving = false, all_up = false;
        while (true) {
            step();
            for (int i = 0; i < 2; i++) if (now >= at[i]) { at[i] = ~0ull; reset(i, len[i]); }
            if (!moving && now > 600000) { moving = true; for (auto &d : dom) { d->ck.free = o.i("drift", 1); if (d->ck.free) d->ck.goal = r.one_in(2) ? d->ck.lo : d->ck.hi; } }
            if (two.m->link_up == 15) all_up = true;
            if (now > cycles * 1000 && now > last_move + 3000000 && empty()) break;                         // and nothing may come after the last one
            if (now > cycles * 1000 && now > last_move + calm) { f.add(now, "hang", "nothing moves any more"); break; }
            if (f.sum() >= 20) break;
        }
        for (auto &e : exp) if (!e.second.may) f.add(now, "missing", Ref::str(e.second.p) + " from " + name(e.second.sn) + ", nodes " + std::to_string(e.second.left) + " of die " + std::to_string(e.second.tn / N));
        for (int d = 0; d < 2; d++) for (int x = 0; x < NX; x++) for (int i = 0; i < 64; i++) if (open[d][x][i].id) f.add(now, "missing", "ACK for write " + std::to_string(i) + " of " + name(at_vec(d, x)));
        if (!all_up) f.add(now, "link", "the modules have never all been up");
        Json j; std::string kinds; for (auto &c : f.count) kinds += c.first + ":" + std::to_string(c.second) + " ";
        j.n("faults", double(f.sum())).t("first", f.first.substr(0, 200)).t("kinds", kinds).n("cycles", double(now / 1000)).n("0to1_words", double(words[0])).n("1to0_words", double(words[1])).n("0to1_small", double(small[0])).n("1to0_small", double(small[1]))
            .n("acks", double(acks)).n("local", double(local)).n("linkerrors", double(n_le)).n("retrains", double(n_rt)).n("losses", double(losses)).n("again", double(again)).n("slips", double(two.m->slips));
        static const char *w[3] = {"word", "small", "ack"};
        for (int i = 0; i < 3; i++) if (late[i].n) j.n((std::string(w[i]) + "_ns_min").c_str(), double(late[i].lo) / 1000).n((std::string(w[i]) + "_ns").c_str(), late[i].t / double(late[i].n) / 1000).n((std::string(w[i]) + "_ns_max").c_str(), double(late[i].hi) / 1000);
        j.end();
        return f.sum() ? 1 : 0;
    }
    static int at_vec(int d, int x) { return d * N + NX + x; }
    bool empty() const {
        for (auto &e : exp) if (!e.second.may) return false;
        for (auto &a : open) for (auto &b : a) for (const Write &w : b) if (w.id) return false;
        for (auto &d : dom) if (!d->acks.empty() || (d->m && (d->m->mi_valid || d->m->si_valid))) return false;
        return true;
    }
};

int main(int argc, char **argv) {
    const Opt o(argc, argv);
    Bench b(o);
    return b.run();
}
