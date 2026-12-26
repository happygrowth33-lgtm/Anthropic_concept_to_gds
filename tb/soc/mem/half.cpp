// Half of the compute die on one clock: 32 attention tiles (rows 1 to 4), 16 real memory ports (rows 0 and 5) with controller and HBM4 model, 48 real mesh nodes between them.
// Words of 256 bits and one pseudo-channel instead of eight: every rate in words per cycle is that of the full width, because the eight work in lockstep.
//   mode=att   every tile reads its own list of random blocks (attention: keys and values)              ahead=32 blocks before the one that is used
//   mode=mat   gw x gh tiles read the same list (matrices), every member asks, the port answers once
//   ring=.755  words per cycle that the ring link writes into every port; ring_r= words it reads        share= k_share        lim=6 open fields per tile and port
//   use=1      a tile uses up one block of 4 KiB in 64/use cycles
// Not shown: the length of the wires between tiles (one register each way), other traffic of the network, clocks with different phases.
#include <memory>
#include "Vtb_mem.h"
#include "Vtb_sock.h"
#include "ref.h"

static constexpr int NX = 8, NY = 6, NT = 32, NP = 16;
struct Link { bool mv, mc, sv, sc; u32 md[MWW], sd[SWW]; };
struct Tile {
    int x, y, list;
    u64 asked = 0, used = 0;                                            // blocks of the list
    int busy_for = 0;
    int open[NP] = {};
    struct B { int port = 0; u32 block = 0; int got = 0; u64 t = 0; bool sent = false; } b[128];
    std::deque<u64> send;                                               // numbers that wait for the network
    u64 busy = 0, idle = 0;
};
struct Port { std::unique_ptr<Vtb_mem> m; int x, y; double tok = 0, tok_r = 0; u32 w = 0, r = 0; int ropen = 0; u64 words = 0, ring_w = 0, ring_r = 0, wait = 0; };

int main(int argc, char **argv) {
    const Opt o(argc, argv);
    const u64 seed = u64(o.i("seed", 1)), warm = u64(o.i("warm", 6000)), cycles = u64(o.i("cycles", 30000));
    const std::string mode = o.str("mode", "att");
    const int gw = mode == "mat" ? int(o.i("gw", 2)) : 1, gh = mode == "mat" ? int(o.i("gh", 2)) : 1, ahead = int(o.i("ahead", 32)), lim = int(o.i("lim", 6)), members = gw * gh;
    const double ring = o.num("ring", 0), ring_r = o.num("ring_r", 0), use = o.num("use", 1);
    Rnd r(seed * 1009 + 7);
    Faults bad;
    VerilatedContext ctx;
    ctx.randReset(2); ctx.randSeed(int(seed) + 11);
    std::vector<std::unique_ptr<Vtb_sock>> n;
    for (int i = 0; i < NX * NY; i++) { n.push_back(std::make_unique<Vtb_sock>(&ctx, ("n" + std::to_string(i)).c_str())); n.back()->x_i = u8(i % NX + 1); n.back()->y_i = u8(i / NX); }
    std::vector<Port> p(NP);
    for (int i = 0; i < NP; i++) {
        p[size_t(i)].x = i % 8 + 1; p[size_t(i)].y = i / 8 ? 5 : 0;
        p[size_t(i)].m = std::make_unique<Vtb_mem>(&ctx, ("p" + std::to_string(i)).c_str());
        Vtb_mem *m = p[size_t(i)].m.get();
        m->x = u8(p[size_t(i)].x); m->y = u8(p[size_t(i)].y); m->die = 0; m->c_share = u8(o.i("share", 0)); m->mo_valid = m->so_valid = m->hw_valid = m->hr_valid = 0;
    }
    std::vector<Tile> t(NT);
    for (int i = 0; i < NT; i++) { t[size_t(i)].x = i % 8 + 1; t[size_t(i)].y = i / 8 + 1; t[size_t(i)].list = (i / 8 / gh) * (8 / gw) + i % 8 / gw; }
    // the blocks of a list: random port of the 16, random block
    auto place = [&](int list, u64 k, int &port, u32 &block) { const u64 h = Rnd::mix(seed << 40 ^ u64(list) << 32 ^ k * 0x9E3779B97F4A7C15ull); port = int(h & 15); block = 8192 + u32(h >> 8) % (1u << 19); };
    std::vector<Link> in(size_t(NX * NY * 4));
    auto node = [&](int x, int y) { return n[size_t(y * NX + x - 1)].get(); };
    auto edge = [&](bool v) { for (auto &m : n) { m->clk = v; m->eval(); } for (auto &q : p) { q.m->clk = q.m->clk_e = v; q.m->eval(); } };
    auto wires = [&]() {
        for (int i = 0; i < NX * NY; i++) for (int l = 0; l < 4; l++) {
            const int x = i % NX, y = i / NX, dx = l == 2 ? -1 : l == 3 ? 1 : 0, dy = l == 0 ? -1 : l == 1 ? 1 : 0, back = l ^ 1;
            Link &k = in[size_t(i * 4 + l)];
            if (x + dx < 0 || x + dx >= NX || y + dy < 0 || y + dy >= NY) { k.mv = k.mc = k.sv = k.sc = false; continue; }
            Vtb_sock *f = n[size_t(i + dx + dy * NX)].get();
            k.mv = f->m_lo_v[back]; k.mc = f->m_lo_cr[back]; k.sv = f->s_lo_v[back]; k.sc = f->s_lo_cr[back];
            if (k.mv) memcpy(k.md, lane(f->m_lo_d[back]), sizeof(f->m_lo_d[0]));
            if (k.sv) memcpy(k.sd, lane(f->s_lo_d[back]), sizeof(f->s_lo_d[0]));
        }
        for (int i = 0; i < NX * NY; i++) for (int l = 0; l < 4; l++) {
            Link &k = in[size_t(i * 4 + l)];
            Vtb_sock *f = n[size_t(i)].get();
            f->m_li_v[l] = k.mv; f->m_li_cr[l] = k.mc; f->s_li_v[l] = k.sv; f->s_li_cr[l] = k.sc;
            if (k.mv) memcpy(lane(f->m_li_d[l]), k.md, sizeof(f->m_li_d[0]));
            if (k.sv) memcpy(lane(f->s_li_d[l]), k.sd, sizeof(f->s_li_d[0]));
        }
    };
    u64 now = 0, last = 0;
    std::vector<u32> hist(16384);
    u64 lat = 0, lat_n = 0;
    auto rst = [&](bool v) { for (auto &m : n) m->rst_n = v; for (auto &q : p) q.m->rst_n = q.m->rst_e_ni = v; };
    for (auto &m : n) m->mi_valid = m->si_valid = 0;
    rst(false);
    { Mute off; for (int k = 0; k < 40; k++) { ctx.time(1000 * ++now); wires(); edge(true); edge(false); } rst(true); for (int k = 0; k < 300; k++) { ctx.time(1000 * ++now); wires(); edge(true); edge(false); } }
    stops = 0;
    const u64 t0 = now;
    while (now < t0 + warm + cycles && bad.sum() < 20) {
        const bool count = now >= t0 + warm;
        if (now == t0 + warm) { for (auto &q : p) q.words = q.ring_w = q.ring_r = q.wait = 0; for (auto &a : t) a.busy = a.idle = 0; std::fill(hist.begin(), hist.end(), 0); lat = lat_n = 0; }
        // ---- what happens at this edge, from the values before it
        for (auto &a : t) {
            Vtb_sock *m = node(a.x, a.y);
            if (m->si_valid && m->si_ready) { Tile::B &b = a.b[a.send.front() & 127]; b.t = now; b.sent = true; a.send.pop_front(); m->si_valid = 0; }
            if (m->mo_valid) {
                const u32 *d = lane(m->mo_d);
                const u32 addr = u32(get(d, MD + HDR_ADDR_LSB, HDR_ADDR_W)), seq = addr >> A_BLK_SEQ_LSB & 127, w = addr & 15;
                Tile::B &b = a.b[seq];
                u8 want[WB];
                blank(b.block * 16 + w, want);
                if (get(d, MD + HDR_KIND_LSB, HDR_KIND_W) != KIND_BLK || !b.sent || b.got != int(w)) bad.add(now, "unasked", "tile " + std::to_string(a.x) + "," + std::to_string(a.y) + " block " + std::to_string(seq) + " word " + std::to_string(w) + " after " + std::to_string(b.got) + " words");
                else if (memcmp(d, want, WB)) bad.add(now, "data", "tile " + std::to_string(a.x) + "," + std::to_string(a.y) + " block " + std::to_string(seq));
                if (b.got == 0) a.open[b.port]--;
                last = now;
                if (++b.got == 16) { const u64 c = now - b.t; hist[std::min<size_t>(hist.size() - 1, c)]++; lat += c; lat_n++; }
            }
            // the tile works through its list in order; a block takes 64 cycles
            if (a.busy_for > 0) { a.busy_for--; a.busy++; if (!a.busy_for) { a.b[a.used & 127].got = 0; a.b[a.used & 127].sent = false; a.used++; } }
            else if (a.asked > a.used && a.b[a.used & 127].got == 16) { a.busy_for = int(64 / use) - 1; a.busy++; }
            else a.idle++;
        }
        for (auto &q : p) {
            Vtb_mem *m = q.m.get();
            if (m->mi_valid && m->mi_ready) q.words++;
            if (m->hw_valid && m->hw_ready) { q.ring_w++; q.w++; q.tok--; m->hw_valid = 0; } else if (m->hw_valid) q.wait++;
            if (m->hr_valid && m->hr_ready) { q.r++; q.tok_r--; q.ropen++; m->hr_valid = 0; }
            if (m->hd_valid) { q.ring_r++; q.ropen--; }
        }
        // ---- the sockets between ports and nodes: values before the edge
        struct S { bool miv, mir, mov, siv, sir, sov; u32 mi[MWW], mo[MWW], si[SWW], so[SWW]; };
        static S s[NP];
        for (int i = 0; i < NP; i++) {
            Vtb_mem *m = p[size_t(i)].m.get(); Vtb_sock *k = node(p[size_t(i)].x, p[size_t(i)].y);
            s[i].miv = m->mi_valid; s[i].siv = m->si_valid; s[i].mir = k->mi_ready; s[i].sir = k->si_ready; s[i].mov = k->mo_valid; s[i].sov = k->so_valid;
            memcpy(s[i].mi, lane(m->mi_d), sizeof(m->mi_d)); memcpy(s[i].si, lane(m->si_d), sizeof(m->si_d)); memcpy(s[i].mo, lane(k->mo_d), sizeof(k->mo_d)); memcpy(s[i].so, lane(k->so_d), sizeof(k->so_d));
        }
        // ---- new inputs
        for (auto &a : t) {
            while (a.asked < a.used + u64(ahead)) {
                int port; u32 block;
                place(a.list, a.asked, port, block);
                if (a.open[port] >= lim) break;                         // the list is asked for in order
                Tile::B &b = a.b[a.asked & 127];
                b = {port, block, 0, 0, false};
                a.open[port]++;
                a.send.push_back(a.asked++);
            }
            Vtb_sock *m = node(a.x, a.y);
            if (!m->si_valid && !a.send.empty()) {
                const u64 k = a.send.front();
                const Tile::B &b = a.b[k & 127];
                u32 d[SWW] = {}, h[4] = {}, e[2] = {}, f[2] = {};
                const int gx = (a.x - 1) / gw * gw + 1, gy = (a.y - 1) / gh * gh + 1;
                put(h, HDR_XM_LSB, HDR_XM_W, 2u << b.port % 8); put(h, HDR_YM_LSB, HDR_YM_W, b.port / 8 ? 1u << 5 : 1u); put(h, HDR_KIND_LSB, HDR_KIND_W, KIND_REQ);
                put(e, X_REQ_RXM_LSB, X_REQ_RXM_W, ((1u << gw) - 1) << gx); put(e, X_REQ_RYM_LSB, X_REQ_RYM_W, ((1u << gh) - 1) << gy); put(e, X_REQ_MEMBERS_LSB, X_REQ_MEMBERS_W, members > 1 ? u32(members) : 0);
                put(f, F_REQ_FIELD_WORD_LSB, 25, b.block * 16); put(f, F_REQ_FIELD_WORDS_LSB, 4, 15); put(f, F_REQ_FIELD_PLACE_LSB, 17, u32(k & 127) << A_BLK_SEQ_LSB);
                put(f, F_REQ_FIELD_GIDX_LSB, F_REQ_FIELD_GIDX_W, u32(a.list) << 5 | u32(k & 31)); put(f, F_REQ_FIELD_VALID_LSB, 1, 1);
                put(d, 64 * (b.port % 8), 32, f[0]); put(d, 64 * (b.port % 8) + 32, 32, f[1]);
                put(d, SDATA, 32, e[0]); put(d, SDATA + 32, 32, e[1]); put(d, SDATA + SX, 32, h[0]); put(d, SDATA + SX + 32, HS - 32, h[1]);
                memcpy(lane(m->si_d), d, sizeof(m->si_d));
                m->si_valid = 1;
            }
        }
        for (int i = 0; i < NP; i++) {
            Port &q = p[size_t(i)];
            Vtb_mem *m = q.m.get(); Vtb_sock *k = node(q.x, q.y);
            m->mi_ready = s[i].mir; m->si_ready = s[i].sir; m->mo_valid = s[i].mov; m->so_valid = s[i].sov;
            k->mi_valid = s[i].miv; k->si_valid = s[i].siv;
            memcpy(lane(k->mi_d), s[i].mi, sizeof(k->mi_d)); memcpy(lane(k->si_d), s[i].si, sizeof(k->si_d)); memcpy(lane(m->mo_d), s[i].mo, sizeof(m->mo_d)); memcpy(lane(m->so_d), s[i].so, sizeof(m->so_d));
            q.tok = std::min(q.tok + ring, 64.0); q.tok_r = std::min(q.tok_r + ring_r, 64.0);
            if (!m->hw_valid && q.tok >= 1) { m->hw_valid = 1; m->hw_addr = q.w % 32768; for (int b = 0; b < WB / 4; b++) lane(m->hw_data)[b] = u32(r.next()); }
            if (!m->hr_valid && q.tok_r >= 1 && q.r + 200 < q.w && q.ropen < 60) { m->hr_valid = 1; m->hr_addr = q.r % 32768; }
        }
        wires();
        ctx.time(1000 * now);
        edge(true); edge(false);
        now++;
        if (now > last + 20000 && now > t0 + 20000) { bad.add(now, "stuck", "no block has come for 20,000 cycles"); break; }
    }
    double busy = 0, all = 0, least = 1, words = 0, rw = 0, rr = 0, viol = 0, wait = 0;
    for (auto &a : t) { busy += double(a.busy); all += double(a.busy + a.idle); least = std::min(least, double(a.busy) / double(a.busy + a.idle)); }
    for (auto &q : p) { words += double(q.words); rw += double(q.ring_w); rr += double(q.ring_r); wait += double(q.wait); viol += q.m->n_viol + q.m->n_pin; if (q.m->err) bad.add(now, "err", "error bit of a port"); }
    if (viol) bad.add(now, "hbm", "timing rules broken");
    auto part = [&](double q) { u64 k = 0; for (size_t i = 0; i < hist.size(); i++) if ((k += hist[i]) >= u64(double(lat_n) * q + .5)) return double(i); return -1.; };
    Json j;
    const double c = double(cycles);
    j.t("mode", mode).n("seed", double(seed)).n("cycles", c).n("faults", double(bad.sum() + u64(stops))).t("first", bad.first).n("members", members).n("ahead", ahead).n("ring", ring).n("ring_r", ring_r).n("share", double(o.i("share", 0))).n("use", use);
    j.n("busy", busy / all).n("busy_least", least).n("words_per_cycle_port", words / c / NP).n("GBps_port", words / c / NP * 256).n("ring_words_per_cycle", rw / c / NP).n("ring_GBps", rw / c / NP * 256).n("ring_read_GBps", rr / c / NP * 256).n("ring_waits", wait / c / NP);
    j.n("lat_mean", lat_n ? double(lat / lat_n) : 0).n("lat_50", part(.5)).n("lat_99", part(.99)).n("lat_999", part(.999)).n("lat_max", part(1)).n("blocks", double(lat_n));
    j.end();
    for (auto &m : n) m->final();
    for (auto &q : p) q.m->final();
    return bad.sum() || stops;
}
