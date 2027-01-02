// The world around one memory port: 64 attention tiles, 8 vector tiles, engine adapters, controllers, host and bridge with their places and limits (soc.md 5.5),
// the traffic they make, and the check of everything that leaves the port. The port itself (RTL or stand-in) is seen through Pins only.
#pragma once
#include "ref.h"

struct Pins {                                                           // names as in soc.md 17: mo, so come out of the network into the port, mi, si leave it
    bool mo_v = false, so_v = false, mi_r = false, si_r = false;        // driven here
    u32 mo_d[MWW] = {}, so_d[SWW] = {};
    bool mi_v = false, si_v = false;                                    // driven by the port
    u32 mi_d[MWW] = {}, si_d[SWW] = {};
    bool hw_v = false, hr_v = false, hw_r = false, hr_r = false, hd_v = false;     // ring side, clock of the end
    u32 hw_a = 0, hr_a = 0;
    u8 hw_d[WB] = {}, hd_d[WB] = {};
};

enum Role { ATT, VEC, ENG, CTL, HOST, BRIDGE };
struct Shape { int cols = 8, rows = 4, y0[2] = {1, 8}, vec_y = 6, eng_y[2] = {4, 8}, ctl_y = 6, px = 3, py = 5; bool die = false; };    // px, py: where the port is

struct Load {
    double req = 1, hwr = .3, hwq = .3, junk = .02;                     // chance of a packet per cycle, if there is one to send
    double mi_r = .9, si_r = .9;                                        // chance that the network takes a word
    int stall = 0;                                                      // now and then nothing is taken for up to so many cycles
    int ahead = 2;                                                      // fields every asker has ready behind those that are open
    int pool = 24;                                                      // blocks in use
    double group = .3, conv = .4, opr = .3, single = .5, near_rd = .5;  // near_rd: chance that an ACK is followed at once by reads of that word
    int dmin = 1, dmax = 12;                                            // cycles from an ACK to the first read of the word
    bool reads = true, writes = true, full = false;                     // full: whole blocks only
    double rate = 0;                                                    // > 0: blocks per cycle that all askers together ask for, at random times (chance per cycle)
    double chain = .5;                                                  // chance that the next field is one of the same group
    int gi = 8;                                                         // group numbers in use, log2
    double rw = 0, rr = 0;                                              // ring link: words per cycle of the end that it writes and reads in its own region
    double rpool = 0;                                                   // chance that a word of the ring link goes to (comes from) the blocks that the tiles use
    double over = .3;                                                   // chance that a write goes to a word although another write of it is under way (single quarter and whole word, or two quarters)
    bool seq = false;                                                   // blocks one after another instead of at random
    bool hrd = true;                                                    // controllers and host read, too (their answers go out in quarters, four cycles for a word)
};

struct World {
    Shape z;
    Load l;
    Rnd r;
    Memory mem;
    Faults bad;
    Pins &p;
    u64 now = 0, cyc = 0;                                               // ps, cycles of the node
    explicit World(u64 seed, Pins &pins, Shape s = {}) : z(s), r(seed), p(pins) { people(); }

    // -------------------------------------------------------------------------------------------- who there is
    struct Asker {
        Role role; int x, y; bool far; int lim, coll, first_place, n_place;     // coll: collector or -1; places for HWR
        int open = 0;
        std::deque<FieldP> todo;
        int buf = 32, fifo = 0;                                         // free block places, free words of the FIFO
        u32 seq = 0;                                                    // places used at the moment
        std::unordered_map<u32, std::pair<FieldP, int>> want;           // kind << 17 | addr -> answer word
        int turn = 0;                                                   // next word of the collector
    };
    std::vector<Asker> a;
    std::unordered_multimap<int, int> at;                               // far << 9 | y << 4 | x -> asker, for answers (HRD and memory plane)
    static int node(int x, int y, bool far) { return int(far) << 9 | y << 4 | x; }
    struct Write { bool busy = false; int who = 0; u32 word = 0; u32 ver[4] = {}; int have = 0, need = 0; bool single = false; u64 t = 0; };
    std::unordered_map<int, Write> open_w;                              // node << 8 | host << 7 | place
    static int hosts(const Asker &s) { return s.role == HOST ? 128 : 0; }     // the port marks its ACKs in bit 1 of `queue`
    void people() {
        for (int h = 0; h < 2; h++) for (int y = 0; y < z.rows; y++) for (int x = 1; x <= z.cols; x++) a.push_back({ATT, x, z.y0[h] + y, false, 6, -1, z.rows * z.cols * h + z.cols * y + x - 1, 1, 0, {}, 32, 128});
        for (int x = 1; x <= z.cols; x++) a.push_back({VEC, x, z.vec_y, false, 12, -1, 2 * z.rows * z.cols + 4 * (x - 1), 4, 0, {}, 0, 64});
        for (int d = 0; d < 2; d++) for (int h = 0; h < 2; h++) a.push_back({ENG, 0, z.eng_y[h], d != int(z.die), 0, 2 * d + h, 0, 0, 0, {}, 0, 0});
        for (int d = 0; d < 2; d++) a.push_back({CTL, 0, z.ctl_y, d != int(z.die), 10, 4 + d, 0, 0, 0, {}, 0, 0});
        a.push_back({HOST, 0, z.ctl_y + 1, r.one_in(2), 12, 6, 0, 0, 0, {}, 0, 0});   // a node of its own (decision D19), in one of the dies
        a.push_back({BRIDGE, 9, z.vec_y, false, 0, -1, 2 * z.rows * z.cols + 4 * z.cols, 32, 0, {}, 0, 0});
        for (int i = 0; i < int(a.size()); i++) at.emplace(node(a[size_t(i)].x, a[size_t(i)].y, a[size_t(i)].far), i);
    }

    // -------------------------------------------------------------------------------------------- counts
    struct {
        u64 fields = 0, groups = 0, merged_chance = 0, words = 0, hwr = 0, hwq = 0, single = 0, acks = 0, hrd = 0, conv = 0, tight16 = 0, tight64 = 0, fresh = 0, asked512 = 0, blocks = 0, junk = 0, adds = 0;
        u64 lat = 0, lat_n = 0, lat_max = 0, wlat = 0, wlat_n = 0, wlat_max = 0, slat = 0, slat_n = 0, slat_max = 0, open_max = 0, w_open_max = 0, g64 = 0, named = 0, needed = 0, twins = 0, over = 0;
    } n;
    std::vector<u32> hist = std::vector<u32>(8192), whist = std::vector<u32>(8192);         // cycles from a field to its last word, from a write to its ACK
    std::array<std::vector<bool>, 3> seen{std::vector<bool>(4096), std::vector<bool>(4096), std::vector<bool>(4096)};       // scale x code that were compared, per conv
    bool d14 = true;
    int groups_open = 0, open_now = 0, w_open_now = 0;
    u64 last_move = 0, ack_limit = 0;
    void fault(const char *k, const std::string &t) { bad.add(now, k, t); }

    // -------------------------------------------------------------------------------------------- addresses
    std::vector<u32> pool;                                              // block numbers
    u32 next_block = 0;
    struct Busy { u8 n[4] = {}, whole = 0, one[2] = {}; bool ring = false; bool free() const { return !(n[0] | n[1] | n[2] | n[3]); } };
    std::unordered_map<u32, Busy> wbusy;                                // words that are being written: writes per quarter, of whole words, of single quarters from this die and the other one
    std::array<u32, 4> lately{};                                        // words of the last single quarters
    void hold(u32 w, int quarters, bool one, bool far) {
        Busy &b = wbusy[w];
        if (one) { n.twins += b.one[!far] > 0; n.over += b.whole > 0; b.one[far]++; lately[r.below(4)] = w; } else { n.over += b.one[0] + b.one[1] > 0; b.whole++; }
        for (int q = 0; q < 4; q++) b.n[q] = u8(b.n[q] + (quarters >> q & 1));
    }
    void let_go(u32 w, int quarters, bool one, bool far) {
        Busy &b = wbusy[w];
        if (one) b.one[far]--; else b.whole--;
        for (int q = 0; q < 4; q++) b.n[q] = u8(b.n[q] - (quarters >> q & 1));
        if (b.free()) wbusy.erase(w);
    }
    void make_pool() {
        while (int(pool.size()) < l.pool) {
            const u32 b = pool.size() % 3 == 1 && !pool.empty() ? pool.back() ^ 1u : r.below(PORT_WORDS / 16 - 4096) + 4096;     // neighbours, too: blocks of one row
            if (std::find(pool.begin(), pool.end(), b) == pool.end()) pool.push_back(b);
        }
    }
    u32 some_block() {
        if (l.seq) return 65536 + next_block++ % 65536;
        if (l.pool > 100000) return 65536 + r.below(1u << 19);
        make_pool();
        return pool[r.below(u32(pool.size()))];
    }

    // -------------------------------------------------------------------------------------------- reads
    struct Later { u64 when; u32 word; };
    std::vector<Later> later;                                           // reads that follow an ACK
    std::unordered_map<int, std::pair<FieldP, u64>> gidx;               // groups that are open
    std::vector<int> again;                                             // numbers of groups that are complete: may be used from the next cycle on
    int new_gidx() {
        if (!again.empty() && r.chance(.6)) { const int g = again.back(); again.pop_back(); if (!gidx.count(g)) return g; }
        for (int t = 0; t < 4 && !gidx.empty() && r.one_in(2); t++) {   // one that differs from an open one in a single bit
            const int g = std::next(gidx.begin(), long(r.below(u32(gidx.size()))))->first ^ 1 << r.below(u32(l.gi));
            if (!gidx.count(g)) return g;
        }
        int g; do g = int(r.below(1u << l.gi)); while (gidx.count(g)); return g;
    }

    // gives field f to asker i, if the asker has room for the answer and none of its addresses is in use
    bool room(int i, const Field &f) {
        Asker &s = a[size_t(i)];
        const int k = f.total();
        if (f.rkind == R_BLK && s.buf < 1) return false;
        if ((f.rkind == R_OPR || f.rkind == R_VEC) && s.fifo < k) return false;
        for (int j = 0; j < k; j++) if (s.want.count(u32(f.rkind) << 17 | f.addr(j))) return false;
        return true;
    }
    void give(int i, const FieldP &f) {
        Asker &s = a[size_t(i)];
        if (f->rkind == R_BLK) s.buf--;
        if (f->rkind == R_OPR || f->rkind == R_VEC) s.fifo -= f->total();
        for (int j = 0; j < f->total(); j++) s.want[u32(f->rkind) << 17 | f->addr(j)] = {f, j};
        s.todo.push_back(f);
    }
    FieldP shape_field(int i, u32 block, int word) {                    // word: one that has to be in it, or -1
        Asker &s = a[size_t(i)];
        auto f = std::make_shared<Field>();
        f->asker = i;
        f->rkind = s.role == ATT ? (r.chance(l.opr) ? R_OPR : R_BLK) : s.role == VEC ? R_VEC : R_HRD;
        f->conv = f->rkind != R_HRD && WB == 256 && r.chance(l.conv) ? 1 + int(r.below(2)) : 0;
        const int lo = f->conv == 1 ? 2 : f->conv ? 1 : 0;
        int from, len;
        if (l.full && !f->conv) { from = 0; len = 16; }
        else if (word >= lo) { from = std::max(lo, word - int(r.below(3))); len = std::max(word - from + 1, 1 + int(r.below(f->conv ? 8 : 16))); }
        else { from = lo + int(r.below(u32(16 - lo))); len = 1 + int(r.below(f->conv ? 8 : 16)); }
        if (r.one_in(4)) len = f->conv ? 8 : 16;
        len = std::min(len, std::min(16 - from, f->conv ? 8 : 16));
        if (f->rkind == R_HRD) len = std::min(len, 1 + int(r.below(3)));
        f->word = block << 4 | u32(from);
        f->words = u32(len);
        const int k = f->total();
        switch (f->rkind) {
        case R_BLK: f->place = u32(r.below(u32(17 - k))) | r.below(32) << A_BLK_SEQ_LSB | r.below(4) << A_BLK_CHM_LSB | r.below(2) << A_BLK_LST_LSB; break;
        case R_OPR: f->place = r.below(3) << A_OPR_LAY_LSB | r.below(2) << A_OPR_BANK_LSB | r.below(128) << A_OPR_ROW_LSB | r.below(128); break;
        case R_VEC: f->place = r.below(64) << (A_VEC_UNIT_LSB + A_VEC_UNIT_W) | r.below(4) << A_VEC_UNIT_LSB | r.below(r.one_in(8) ? 512 : u32(513 - k)); break;     // the mover puts its own number of the field into the six bits above
        default: f->place = r.below(256) << A_HRD_TAG_LSB | r.below(u32(17 - len)) << A_HRD_WORD_LSB;
        }
        f->xm = 1u << s.x; f->ym = 1u << s.y; f->far = s.far;
        return f;
    }
    void group(u32 block, int word) {
        const bool all = r.one_in(5);                                   // up to 64 members
        const u32 xm = (all ? (1u << z.cols) - 1 : r.below(1u << z.cols) | 1u << r.below(u32(z.cols))) << 1;
        u32 ym = 0;
        std::vector<int> in;
        for (int h = 0; h < 2; h++) for (int y = 0; y < z.rows; y++) if (all || r.one_in(2)) ym |= 1u << (z.y0[h] + y);
        if (!ym) ym = 1u << z.y0[0];
        for (int i = 0; i < 2 * z.rows * z.cols; i++) if (xm >> a[size_t(i)].x & 1 && ym >> a[size_t(i)].y & 1) in.push_back(i);
        std::vector<int> ghosts;                                        // these are in the mask and do not ask
        if (r.one_in(2)) for (size_t k = in.size(); k-- > 0;) if (in.size() > 1 && r.one_in(all ? 16 : 4)) { ghosts.push_back(in[k]); in.erase(in.begin() + long(k)); }
        FieldP f = shape_field(in[0], block, word);
        if (f->rkind == R_BLK) f->place |= 1u << A_BLK_G_LSB | r.below(4) << (A_BLK_SEQ_LSB + 5);
        f->xm = xm; f->ym = ym;
        f->members = int(in.size());
        for (int i : in) if (!room(i, *f)) return;
        for (int i : ghosts) if (!room(i, *f)) return;                  // a tile knows an answer that is not for it by the address alone
        f->gidx = new_gidx();
        gidx[f->gidx] = {f, cyc};
        groups_open++; n.groups++; n.g64 += f->members >= 60;
        for (int i : in) give(i, f);
        for (int i : ghosts) for (int j = 0; j < f->total(); j++) a[size_t(i)].want[u32(f->rkind) << 17 | f->addr(j)] = {f, j};
    }
    int group_max() const { return std::min(64, 1 << (l.gi - 1)); }
    double budget = 0;
    void ask() {                                                        // new work for the askers
        for (size_t k = later.size(); k-- > 0;) if (later[k].when <= cyc) {
            const u32 w = later[k].word;
            later[k] = later.back(); later.pop_back();
            if (r.chance(l.group) && groups_open < group_max()) { group(w >> 4, int(w & 15)); continue; }
            for (int t = 0; t < 4; t++) {
                const int i = int(r.below(u32(a.size())));
                if (!a[size_t(i)].lim) continue;
                FieldP f = shape_field(i, w >> 4, int(w & 15));
                if (room(i, *f)) { give(i, f); std::rotate(a[size_t(i)].todo.begin(), a[size_t(i)].todo.end() - 1, a[size_t(i)].todo.end()); break; }      // it goes first
            }
        }
        if (!l.reads) return;
        if (l.rate > 0) { budget = std::min(budget + r.chance(l.rate), 1000.0); if (budget < 1) return; }
        for (int t = 0; t < 2; t++) {
            const int i = int(r.below(u32(a.size())));
            Asker &s = a[size_t(i)];
            if (!s.lim || int(s.todo.size()) >= l.ahead || (!l.hrd && (s.role == CTL || s.role == HOST))) continue;
            if (s.role == ATT && r.chance(l.group / 8) && groups_open < group_max()) { group(some_block(), -1); budget--; continue; }
            FieldP f = shape_field(i, some_block(), -1);
            if (room(i, *f)) { give(i, f); budget--; }
            if (l.rate > 0) break;
        }
    }
    void header(u32 *d, int kind, u32 xm, u32 ym, bool far, u32 addr, u32 place = 0) {
        put(d, HDR_XM_LSB, HDR_XM_W, xm); put(d, HDR_YM_LSB, HDR_YM_W, ym); put(d, HDR_FAR_LSB, 1, far); put(d, HDR_BAD_LSB, 1, 0);
        put(d, HDR_ADDR_LSB, HDR_ADDR_W, addr); put(d, HDR_KIND_LSB, HDR_KIND_W, u32(kind));
        (void)place;
    }
    // the word under way on each plane, set by drive(), seen by the port at the next edge
    FieldP so_field; int so_who = 0;
    std::vector<std::pair<int, int>> so_q;                              // key of the write and quarter that this packet carries
    int mo_key = -1;
    u8 mo_data[WB], so_data[64];

    int last_group = -1;
    void send_req(int i) {
        Asker &s = a[size_t(i)];
        FieldP f = s.todo.front();
        s.todo.pop_front();
        s.open++; open_now++;
        n.open_max = std::max(n.open_max, u64(open_now));
        so_field = f; so_who = i;
        last_group = f->members ? f->gidx : -1;
        if (!f->born) f->born = now;
        u32 h[SWW] = {}, e[4] = {};
        header(h, KIND_REQ, 1u << z.px, 1u << z.py, false, r.below(1u << 25));
        put(e, X_REQ_RXM_LSB, X_REQ_RXM_W, f->xm); put(e, X_REQ_RYM_LSB, X_REQ_RYM_W, f->ym); put(e, X_REQ_RKIND_LSB, 2, u32(f->rkind)); put(e, X_REQ_CONV_LSB, 2, u32(f->conv));
        put(e, X_REQ_MEMBERS_LSB, X_REQ_MEMBERS_W, u32(f->members)); put(e, X_REQ_RFAR_LSB, 1, f->far);
        for (int c = 0; c < 8; c++) {                                   // fields of other columns are for other ports
            u32 w[2] = {u32(r.next()), u32(r.next())};
            if (c == z.px - 1) {
                w[0] = w[1] = 0;
                put(w, F_REQ_FIELD_WORD_LSB, F_REQ_FIELD_WORD_W, f->word); put(w, F_REQ_FIELD_WORDS_LSB, F_REQ_FIELD_WORDS_W, f->words - 1);
                put(w, F_REQ_FIELD_PLACE_LSB, F_REQ_FIELD_PLACE_W, f->place); put(w, F_REQ_FIELD_GIDX_LSB, F_REQ_FIELD_GIDX_W, f->members ? u32(f->gidx) : r.below(32768)); put(w, F_REQ_FIELD_VALID_LSB, 1, 1);
            }
            put(p.so_d, 64 * c, 32, w[0]); put(p.so_d, 64 * c + 32, 32, w[1]);
        }
        put(p.so_d, SDATA, 32, e[0]); put(p.so_d, SDATA + 32, 32, e[1]);
        put(p.so_d, SDATA + SX, 32, h[0]); put(p.so_d, SDATA + SX + 32, HS - 32, h[1]);
        p.so_v = true;
    }

    // -------------------------------------------------------------------------------------------- writes
    u32 word_to_write(int quarters) {                                   // a word whose quarters nobody writes, or now and then one that is being written; 0: none found
        for (int t = 0; t < 8; t++) {
            u32 w = !recent.empty() && r.one_in(3) ? recent[r.below(u32(recent.size()))] : some_block() << 4 | r.below(16);
            if (r.one_in(6)) w &= ~14u;                                 // often the words with the scales
            if (lately[0] && r.chance(l.over / 2)) w = lately[r.below(4)];
            const auto k = wbusy.find(w);
            if (!w || (k != wbusy.end() && k->second.ring)) continue;
            if (k != wbusy.end()) {                                     // two whole words at the same time: nobody does that
                bool hit = quarters == 15;
                for (int q = 0; q < 4; q++) hit |= quarters >> q & 1 && k->second.n[q];
                if (hit && (!r.chance(l.over) || (quarters == 15 && k->second.whole))) continue;
            }
            return w;
        }
        return 0;
    }
    std::vector<u32> recent;
    void noise(u8 *d, int k) { for (int i = 0; i < k; i += 8) { const u64 x = r.next(); memcpy(d + i, &x, 8); } }
    bool send_hwr() {
        for (int t = 0; t < 6; t++) {
            const int i = int(r.below(u32(a.size())));
            Asker &s = a[size_t(i)];
            if (!s.n_place) continue;
            const int pl = s.first_place + int(r.below(u32(s.n_place))), key = node(s.x, s.y, false) << 8 | pl;
            if (open_w[key].busy) continue;
            const u32 w = word_to_write(15);
            if (!w) return false;
            open_w[key] = {true, i, w, {}, 0, 1, false, now};
            hold(w, 15, false, false);
            noise(mo_data, WB);
            u32 h[4] = {};
            put(h, HDR_XM_LSB, HDR_XM_W, 1u << z.px); put(h, HDR_YM_LSB, HDR_YM_W, 1u << z.py); put(h, HDR_ADDR_LSB, HDR_ADDR_W, w); put(h, HDR_KIND_LSB, HDR_KIND_W, KIND_HWR); put(h, HDR_PLACE_LSB, HDR_PLACE_W, u32(pl));
            memcpy(p.mo_d, mo_data, WB);
            for (int b = 0; b < HM; b += 32) put(p.mo_d, MD + b, std::min(32, HM - b), h[b / 32]);
            p.mo_v = true;
            mo_key = key;
            w_open_now++; n.hwr++;
            n.w_open_max = std::max(n.w_open_max, u64(w_open_now));
            return true;
        }
        return false;
    }
    int hq_deep = 6;                                                    // words that wait for quarters, changes now and then
    std::vector<int> half_done;                                         // collector words that wait for more quarters: keys
    bool send_hwq(bool only_finish = false) {
        int key = -1;
        if (!half_done.empty() && (only_finish || r.chance(int(half_done.size()) > hq_deep ? .97 : .3))) key = half_done[r.below(u32(half_done.size()))];
        else if (only_finish) return false;
        else for (int t = 0; t < 4 && key < 0; t++) {
            const int i = int(r.below(u32(a.size())));
            Asker &s = a[size_t(i)];
            if (s.coll < 0) continue;
            const int words = s.coll < 4 ? 16 : 2, k = node(s.x, s.y, s.far) << 8 | hosts(s) | s.turn;
            if (open_w[k].busy) continue;
            const bool one = r.chance(s.coll < 4 ? l.single / 4 : l.single);
            const int q = one ? int(r.below(4)) : 0;
            const u32 w = word_to_write(one ? 1 << q : 15);
            if (!w) continue;
            open_w[k] = {true, i, w, {}, one ? 15 & ~(1 << q) : 0, one ? 1 : 4, one, now};
            hold(w, one ? 1 << q : 15, one, s.far);
            s.turn = (s.turn + 1) % words;
            half_done.push_back(k);
            key = k;
            w_open_now++;
            n.hwq++; n.single += one;
            n.w_open_max = std::max(n.w_open_max, u64(w_open_now));
        }
        if (key < 0) return false;
        Write &w = open_w[key];
        int q = 0;
        while (w.have >> q & 1) q++;
        if (r.one_in(8)) for (int k = 3; k > q; k--) if (!(w.have >> k & 1)) { q = k; break; }          // not always in order
        w.have |= 1 << q;
        if (w.have == 15) half_done.erase(std::find(half_done.begin(), half_done.end(), key));
        const Asker &s = a[size_t(w.who)];
        noise(so_data, QB);
        u32 h[4] = {}, e[2] = {};
        header(h, KIND_HWQ, 1u << z.px, 1u << z.py, false, w.word);
        put(e, X_HWQ_QUARTER_LSB, 2, u32(q)); put(e, X_HWQ_COLL_LSB, 3, u32(s.coll)); put(e, X_HWQ_SINGLE_LSB, 1, w.single); put(e, X_HWQ_X_LSB, 4, u32(s.x)); put(e, X_HWQ_Y_LSB, 5, u32(s.y));
        put(e, X_HWQ_FAR_LSB, 1, s.far); put(e, X_HWQ_CPLACE_LSB, X_HWQ_CPLACE_W, u32(key & 127));
        memcpy(p.so_d, so_data, 64);
        put(p.so_d, SDATA, 32, e[0]); put(p.so_d, SDATA + 32, 32, e[1]); put(p.so_d, SDATA + SX, 32, h[0]); put(p.so_d, SDATA + SX + 32, HS - 32, h[1]);
        p.so_v = true;
        so_q.push_back({key, q});
        return true;
    }
    void send_junk() {                                                  // a request that is not for this port: its own field is not valid
        u32 h[4] = {};
        header(h, KIND_REQ, 1u << z.px, 1u << z.py, false, 0);
        for (int i = 0; i < SDATA + SX; i += 32) put(p.so_d, i, 32, r.next());
        if (!r.one_in(4)) {                                             // one that would be answered at once if the valid bit were not looked at
            put(p.so_d, SDATA + X_REQ_MEMBERS_LSB, X_REQ_MEMBERS_W, r.one_in(3) ? 1 : 0); put(p.so_d, SDATA + X_REQ_RXM_LSB, X_REQ_RXM_W, 2u << r.below(u32(z.cols))); put(p.so_d, SDATA + X_REQ_RYM_LSB, X_REQ_RYM_W, 1u << z.y0[r.below(2)]);
            put(p.so_d, SDATA + X_REQ_CONV_LSB, X_REQ_CONV_W, 0);
        } else if (last_group >= 0) put(p.so_d, 64 * (z.px - 1) + F_REQ_FIELD_GIDX_LSB, F_REQ_FIELD_GIDX_W, u32(last_group));
        put(p.so_d, 64 * (z.px - 1) + F_REQ_FIELD_VALID_LSB, 1, 0);
        put(p.so_d, SDATA + SX, 32, h[0]); put(p.so_d, SDATA + SX + 32, HS - 32, h[1]);
        p.so_v = true;
        n.junk++;
    }

    // -------------------------------------------------------------------------------------------- registers: one read open at a time, from the controller of the own die
    struct Reg { bool write; u32 off; u32 data; u32 strobe, mask; };    // off in bytes; read: data & mask is expected
    std::deque<Reg> regs;
    bool reg_open = false, reg_now = false;
    Reg reg_cur{};
    u32 reg_tag = 0, reg_value = 0;
    u64 n_reg = 0;
    void send_reg() {
        reg_cur = regs.front();
        regs.pop_front();
        reg_tag = r.below(32);
        u32 h[4] = {}, e[2] = {u32(r.next()), u32(r.next())};
        header(h, KIND_REG, 1u << z.px, 1u << z.py, false, reg_cur.off / 4 | u32(reg_cur.write) << A_REG_OP_LSB | reg_tag << A_REG_TAG_LSB);
        put(e, X_REG_X_LSB, X_REG_X_W, 0); put(e, X_REG_Y_LSB, X_REG_Y_W, u32(z.ctl_y)); put(e, X_REG_FAR_LSB, 1, 0); put(e, X_REG_STROBE_LSB, 4, reg_cur.strobe);
        for (int i = 0; i < SDATA; i += 32) put(p.so_d, i, 32, r.next());
        put(p.so_d, 0, 32, reg_cur.data);
        put(p.so_d, SDATA, 32, e[0]); put(p.so_d, SDATA + 32, 32, e[1]); put(p.so_d, SDATA + SX, 32, h[0]); put(p.so_d, SDATA + SX + 32, HS - 32, h[1]);
        p.so_v = true;
        reg_open = !reg_cur.write;
        n_reg++;
    }
    void reg_answer() {
        const u32 *d = p.si_d;
        const int lsb = SDATA + SX;
        const u32 ad = u32(get(d, lsb + HDR_ADDR_LSB, HDR_ADDR_W));
        char s[200];
        last_move = cyc;
        if (!reg_open) { fault("reg", "an answer that nobody waits for"); return; }
        reg_open = false;
        if (get(d, lsb + HDR_XM_LSB, HDR_XM_W) != 1 || get(d, lsb + HDR_YM_LSB, HDR_YM_W) != 1u << z.ctl_y || get(d, lsb + HDR_FAR_LSB, 1) || (ad >> A_REG_OP_LSB & 3) != 2 || ad >> A_REG_TAG_LSB != reg_tag || (ad & 0x3FFFF) != reg_cur.off / 4) {
            snprintf(s, sizeof s, "answer of register +%X: header is wrong (addr %07X, tag %u)", reg_cur.off, ad, reg_tag); fault("reg", s);
        }
        reg_value = u32(get(d, 0, 32));
        if ((reg_value ^ reg_cur.data) & reg_cur.mask) { snprintf(s, sizeof s, "register +%X reads %08X, wanted %08X (mask %08X)", reg_cur.off, reg_value, reg_cur.data, reg_cur.mask); fault("reg", s); }
    }

    // an ADD of the port itself: only after an error, to the node and the counter of +0x10C
    int add_x = -1, add_y = 0, add_c = 0;
    void add_packet() {
        const u32 *d = p.si_d;
        const int lsb = SDATA + SX;
        n.adds++;
        if (add_x < 0 || get(d, lsb + HDR_XM_LSB, HDR_XM_W) != 1ull << add_x || get(d, lsb + HDR_YM_LSB, HDR_YM_W) != 1ull << add_y || get(d, lsb + HDR_FAR_LSB, 1) || get(d, lsb + HDR_ADDR_LSB, HDR_ADDR_W) != (u64(add_c) << 8 | 1))
            fault("add", "an ADD that nobody expects, or to the wrong place");
    }
    // one packet with something wrong in it; which: number of the error bit
    std::deque<int> wrong;
    void send_wrong(int which) {
        u32 h[4] = {}, e[2] = {};
        for (int i = 0; i < SDATA; i += 32) put(p.so_d, i, 32, 0);
        if (which == 0) {                                               // memory plane: a word that is no write
            put(h, HDR_XM_LSB, HDR_XM_W, 1u << z.px); put(h, HDR_YM_LSB, HDR_YM_W, 1u << z.py); put(h, HDR_KIND_LSB, HDR_KIND_W, KIND_BLK);
            for (int b = 0; b < HM; b += 32) put(p.mo_d, MD + b, std::min(32, HM - b), h[b / 32]);
            p.mo_v = true;
            return;
        }
        if (which == 1) header(h, KIND_ADD, 1u << z.px, 1u << z.py, false, 0x301);
        if (which == 3) { header(h, KIND_HWQ, 1u << z.px, 1u << z.py, false, 77); put(e, X_HWQ_COLL_LSB, 3, 7); }
        put(p.so_d, SDATA, 32, e[0]); put(p.so_d, SDATA + 32, 32, e[1]); put(p.so_d, SDATA + SX, 32, h[0]); put(p.so_d, SDATA + SX + 32, HS - 32, h[1]);
        p.so_v = true;
    }

    // -------------------------------------------------------------------------------------------- one cycle of the node's clock
    int mi_stall = 0, si_stall = 0;
    bool mi_kept = false, si_kept = false;
    u32 mi_was[MWW], si_was[SWW];
    void drive() {                                                      // after the edge: what the port sees at the next one
        p.mo_v = p.so_v = false;
        so_field.reset(); so_q.clear(); mo_key = -1;
        ask();
        if (r.one_in(600)) hq_deep = std::array<int, 5>{0, 3, 12, 40, 100}[r.below(5)];
        if (l.writes && r.chance(l.hwr) && (wrong.empty() || wrong.front())) send_hwr();
        if (!wrong.empty()) { send_wrong(wrong.front()); wrong.pop_front(); }
        if (!p.so_v && !regs.empty() && !reg_open) send_reg();
        if (!p.so_v && l.writes && r.chance(l.hwq)) send_hwq();
        if (!p.so_v && !l.writes && !half_done.empty()) send_hwq(true);
        if (!p.so_v && r.chance(l.junk)) send_junk();
        if (!p.so_v && last_group >= 0 && r.chance(l.chain))
            for (int i = 0; i < int(a.size()); i++) { Asker &s = a[size_t(i)]; if (!s.todo.empty() && s.open < s.lim && s.todo.front()->members && s.todo.front()->gidx == last_group) { send_req(i); break; } }
        if (!p.so_v && r.chance(l.req))
            for (int t = 0, i = int(r.below(u32(a.size()))); t < int(a.size()); t++, i = (i + 1) % int(a.size()))
                if (!a[size_t(i)].todo.empty() && a[size_t(i)].open < a[size_t(i)].lim) { send_req(i); break; }
        if (l.stall && r.one_in(400)) mi_stall = r.range(1, l.stall);
        if (l.stall && r.one_in(400)) si_stall = r.range(1, l.stall);
        p.mi_r = mi_stall ? (mi_stall--, false) : r.chance(l.mi_r);
        p.si_r = si_stall ? (si_stall--, false) : r.chance(l.si_r);
    }
    void sample(u64 t) {                                                // just before the edge: what goes in and out at this edge
        now = t; cyc++;
        // ---- out first: a read or an ACK that leaves now has not seen what comes in now
        if (mi_kept && (!p.mi_v || memcmp(mi_was, p.mi_d, sizeof p.mi_d))) fault("protocol", "word of the memory plane changes while it waits");
        if (si_kept && (!p.si_v || memcmp(si_was, p.si_d, sizeof p.si_d))) fault("protocol", "word of the second plane changes while it waits");
        mi_kept = p.mi_v && !p.mi_r; si_kept = p.si_v && !p.si_r;
        if (mi_kept) memcpy(mi_was, p.mi_d, sizeof p.mi_d);
        if (si_kept) memcpy(si_was, p.si_d, sizeof p.si_d);
        // ---- in
        if (p.mo_v && mo_key >= 0) { Write &w = open_w[mo_key]; for (int q = 0; q < 4; q++) w.ver[q] = mem.write(w.word, q, mo_data + q * QB, t); w.have = 15; w.need = 0; w.t = t; }
        if (p.so_v) for (auto [key, q] : so_q) { Write &w = open_w[key]; w.ver[q] = mem.write(w.word, q, so_data, t); w.need--; w.t = t; }
        if (p.so_v && so_field) arrive(*so_field, so_who);
        if (p.mi_v && p.mi_r) answer(false);
        if (p.si_v && p.si_r) {
            const int kind = int(get(p.si_d, SDATA + SX + HDR_KIND_LSB, HDR_KIND_W));
            if (kind == KIND_ACK) ack(); else if (kind == KIND_HRD) answer(true); else if (kind == KIND_REG) reg_answer(); else if (kind == KIND_ADD) add_packet(); else fault("kind", "second plane: kind " + std::to_string(kind));
        }
    }
    void arrive(Field &f, int who) {
        f.who.push_back(who);
        f.came = now;
        n.fields++;
        if (f.conv) n.conv++;
        const auto need = needs(f);
        bool t16 = false, t64 = false, fresh = false;
        for (size_t k = 0; k < need.size(); k++) {
            MWord &w = mem.at(need[k]);
            if (f.who.size() == 1) { w.reads++; f.old.push_back({}); }
            for (int q = 0; q < 4; q++) {
                f.old[k][size_t(q)] = mem.oldest(need[k], q, now);
                const Ver &v = mem.ver(need[k], q, f.old[k][size_t(q)]);
                if (v.sent) { const double d = double(now - v.ack) / 1000; fresh = true; t16 |= d <= 16.5; t64 |= d <= 64.5; }
            }
        }
        n.tight16 += t16; n.tight64 += t64; n.fresh += fresh;
        if (f.members && int(f.who.size()) == f.members) { gidx.erase(f.gidx); again.push_back(f.gidx); if (again.size() > 8) again.erase(again.begin()); }
        if (f.members == 0 || int(f.who.size()) == f.members) { n.blocks++; n.named += f.words; n.needed += need.size(); for (size_t k = 0; k < need.size(); k++) for (size_t j = 0; j < k; j++) n.needed -= need[j] == need[k]; }
        if (f.members == 0 || f.who.size() == 1) for (int k = int(f.word & 15) / 2; k <= int((f.word & 15) + f.words - 1) / 2; k++) n.asked512++;
    }
    void answer(bool second) {
        const u32 *d = second ? p.si_d : p.mi_d;
        const int lsb = second ? SDATA + SX : MD;
        const u32 xm = u32(get(d, lsb + HDR_XM_LSB, HDR_XM_W)), ym = u32(get(d, lsb + HDR_YM_LSB, HDR_YM_W)), addr = u32(get(d, lsb + HDR_ADDR_LSB, HDR_ADDR_W)), kind = u32(get(d, lsb + HDR_KIND_LSB, HDR_KIND_W));
        const bool far = get(d, lsb + HDR_FAR_LSB, 1);
        char s[200];
        if (get(d, lsb + HDR_BAD_LSB, 1)) fault("header", "bit bad is set");
        const int rk = second ? int(R_HRD) : kind == KIND_BLK ? R_BLK : kind == KIND_OPR ? R_OPR : kind == KIND_VEC ? R_VEC : -1;
        if (rk < 0) { fault("kind", "memory plane: kind " + std::to_string(kind)); return; }
        FieldP f; int i = -1;
        for (int y = 0; y < 17; y++) for (int x = 0; x < 10; x++) if (ym >> y & 1 && xm >> x & 1) {
            const auto [from, to] = at.equal_range(node(x, y, far));
            if (from == to) { snprintf(s, sizeof s, "kind %u goes to node (%d, %d), where nobody is", kind, x, y); fault("target", s); }
            for (auto w = from; w != to; ++w) {
                Asker &k = a[size_t(w->second)];
                const auto e = k.want.find(u32(rk) << 17 | addr);
                if (e == k.want.end()) continue;
                if (f && (f != e->second.first || i != e->second.second)) fault("target", "one word answers two different fields");
                f = e->second.first; i = e->second.second;
                k.want.erase(e);
            }
        }
        if (!f) { snprintf(s, sizeof s, "kind %u addr %05X to columns %03X rows %05X: nobody has asked for it, or it comes twice", kind, addr, xm, ym); fault("unasked", s); return; }
        if (xm != f->xm || ym != f->ym || far != f->far) { snprintf(s, sizeof s, "mask %03X %05X, wanted %03X %05X", xm, ym, f->xm, f->ym); fault("mask", s); }
        if (int(f->who.size()) < std::max(1, f->members)) { snprintf(s, sizeof s, "group %d answered after %zu of %d members have asked", f->gidx, f->who.size(), f->members); fault("group", s); }
        if (d14 && !second) {                                           // which port, and whether it is the first word of the field (decision D14)
            const u32 pl = u32(get(d, lsb + HDR_PLACE_LSB, HDR_PLACE_W)), want = u32(i == 0) << 9 | u32(z.py) << 4 | u32(z.px);
            if (pl != want) { snprintf(s, sizeof s, "place of answer word %d of %d is %03X, wanted %03X {first, y, x}", i, f->total(), pl, want); fault("place", s); }
        }
        if (i != f->next) { snprintf(s, sizeof s, "answer %d of %d comes after answer %d", i, f->total(), f->next - 1); fault("order", s); }
        f->next = std::max(f->next, i + 1);
        n.words += !second; n.hrd += second;
        if (!f->first) {
            f->first = now;
            for (int w : f->who) { a[size_t(w)].open--; open_now--; }
        }
        u8 b[WB];
        memcpy(b, d, second ? size_t(QB) : size_t(WB));
        const std::string e = judge(mem, *f, i, b);
        if (!e.empty()) fault(e.substr(0, e.find(':')).c_str(), e.substr(e.find(':') + 2));
        else if (f->conv) cover(*f, i);
        if (++got[f.get()] == f->total()) done(f);
        last_move = cyc;
    }
    std::unordered_map<Field *, int> got;
    void cover(const Field &f, int i) {
        const u32 code = f.word + u32(i / 2), base = f.word & ~15u;
        const Quarter *cq = mem.at(code).q;
        for (u32 w : needs(f)) for (auto &q : mem.at(w).q) if (q.v.back().ack >= f.came) return;      // count only what can have come from one version
        for (u32 k = 0; k < 256; k++) {
            const u32 n0 = u32(i % 2) * 256 + k, sb = (512 * (code - base - (f.conv == 1 ? 2 : 1)) + n0) / (f.conv == 1 ? 16 : 32);
            seen[size_t(f.conv)][size_t(mem.at(base + sb / 256).q[sb % 256 / 64].v.back().d[sb % 64]) << 4 | (cq[n0 / 128].v.back().d[n0 % 128 / 2] >> (4 * (n0 & 1)) & 15)] = true;
        }
    }
    void done(const FieldP &f) {
        const u64 c = (now - f->came) / 1000;
        n.lat += c; n.lat_n++; n.lat_max = std::max(n.lat_max, c);
        hist[std::min<size_t>(hist.size() - 1, c)]++;
        got.erase(f.get());
        for (u32 w : needs(*f)) mem.at(w).reads--;
        for (int w : f->who) { Asker &s = a[size_t(w)]; if (f->rkind == R_BLK) s.buf++; if (f->rkind == R_OPR || f->rkind == R_VEC) s.fifo += f->total(); }
        if (f->members) groups_open--;
    }
    void ack() {
        const u32 *d = p.si_d;
        const int lsb = SDATA + SX;
        const u32 xm = u32(get(d, lsb + HDR_XM_LSB, HDR_XM_W)), ym = u32(get(d, lsb + HDR_YM_LSB, HDR_YM_W)), ad = u32(get(d, lsb + HDR_ADDR_LSB, HDR_ADDR_W));
        const bool far = get(d, lsb + HDR_FAR_LSB, 1);
        auto part = [&](int b, int w) { return ad >> b & ((1u << w) - 1); };
        const u32 pl = part(A_ACK_PLACE_LSB, A_ACK_PLACE_W);
        char s[200];
        n.acks++; last_move = cyc;
        if (__builtin_popcount(xm) != 1 || __builtin_popcount(ym) != 1) { snprintf(s, sizeof s, "ACK to columns %03X rows %05X", xm, ym); fault("ack", s); return; }
        const u32 queue = part(A_ACK_QUEUE_LSB, 3);
        if (part(A_ACK_WHAT_LSB, 2) || (queue & 5) != u32(far) || part(A_ACK_X_LSB, 4) != u32(z.px) || part(A_ACK_Y_LSB, 5) != u32(z.py) || get(d, lsb + HDR_BAD_LSB, 1)) { snprintf(s, sizeof s, "ACK with addr %07X: what, queue, x or y is wrong", ad); fault("ack", s); }
        const auto k = open_w.find(node(__builtin_ctz(xm), __builtin_ctz(ym), far) << 8 | (queue >> 1 & 1) << 7 | int(pl));
        if (k == open_w.end() || !k->second.busy) { snprintf(s, sizeof s, "ACK for place %u to node (%d, %d)%s, which has nothing open there", pl, __builtin_ctz(xm), __builtin_ctz(ym), far ? " of the other die" : ""); fault("ack", s); return; }
        Write &w = k->second;
        if (w.need > 0) { snprintf(s, sizeof s, "ACK for place %u of node (%d, %d), which waits for %d more quarters", pl, __builtin_ctz(xm), __builtin_ctz(ym), w.need); fault("ack", s); return; }
        u8 mask = 0;
        for (int q = 0; q < 4; q++) if (!w.single || w.ver[q]) { if (!w.ver[q]) continue; mem.ver(w.word, q, w.ver[q]).ack = now; mask |= u8(1 << q); }
        let_go(w.word, mask, w.single, far);
        w.busy = false;
        w_open_now--;
        const u64 c = (now - w.t) / 1000;
        if (w.single) { n.slat += c; n.slat_n++; n.slat_max = std::max(n.slat_max, c); }
        else { n.wlat += c; n.wlat_n++; n.wlat_max = std::max(n.wlat_max, c); whist[std::min<size_t>(whist.size() - 1, c)]++; if (ack_limit && c > ack_limit) fault("late", "an ACK came after " + std::to_string(c) + " cycles"); }
        if (recent.size() < 16) recent.push_back(w.word); else recent[r.below(16)] = w.word;
        if (r.chance(l.near_rd)) later.push_back({cyc + u64(r.range(l.dmin, l.dmax)), w.word});
    }
    bool idle() {
        if (open_now || w_open_now || groups_open || !later.empty() || !ring.empty() || p.hw_v || p.hr_v || reg_open || !regs.empty() || !wrong.empty()) return false;
        for (auto &s : a) if (!s.todo.empty() || !s.want.empty()) return false;
        return true;
    }
    // -------------------------------------------------------------------------------------------- the ring link beside the node, in the clock of the end
    struct RingRead { FieldP f; u64 t; };
    std::deque<RingRead> ring;                                          // reads that hd has to answer, in order
    u32 rw_at = 0, rr_at = 0;                                           // words written and read in the own region
    u8 rw_data[WB];
    int rr_open = 0;
    double rw_tok = 0, rr_tok = 0;
    u64 ring_w = 0, ring_r = 0, ring_wait = 0, ring_far = 0;
    static constexpr u32 RING = 32768;
    bool rw_pool = false;
    void drive_ring() {                                                 // after the edge of the end's clock
        const bool on = l.reads || l.writes;
        rw_tok = std::min(rw_tok + (on ? l.rw : 0), 64.0); rr_tok = std::min(rr_tok + (on ? l.rr : 0), 64.0);
        if (!p.hw_v && rw_tok >= 1 && rw_at - rr_at < RING - 128) {
            rw_pool = false;
            u32 w = rw_at % RING;
            if (r.chance(l.rpool)) { const u32 k = word_to_write(15); if (k && !wbusy.count(k)) { w = k; rw_pool = true; hold(k, 15, false, false); wbusy[k].ring = true; } }
            noise(rw_data, WB);
            p.hw_v = true; p.hw_a = w;
            memcpy(p.hw_d, rw_data, WB);
        }
        if (!p.hr_v && rr_tok >= 1 && int(ring.size()) < 60) {          // the link has room for 64 words
            if (r.chance(l.rpool)) { p.hr_v = true; p.hr_a = some_block() << 4 | r.below(16); }
            else if (rr_at < rw_at || l.rw == 0) { p.hr_v = true; p.hr_a = l.rw == 0 ? r.below(RING) : rr_at % RING; }
        }
    }
    void sample_ring(u64 t) {                                           // just before that edge
        if (t > now) now = t;
        if (p.hd_v) {
            if (ring.empty()) fault("ring", "a word on hd that nobody asked for");
            else {
                const FieldP f = ring.front().f;
                ring.pop_front();
                ring_r++;
                const std::string e = judge(mem, *f, 0, p.hd_d);
                if (!e.empty()) fault("ring", "hd: " + e);
                mem.at(f->word).reads--;
            }
        }
        if (p.hw_v && !p.hw_r) ring_wait++;
        if (p.hw_v && p.hw_r) {                                         // stored in this moment
            const u32 w = p.hw_a;
            for (int q = 0; q < 4; q++) { const u32 v = mem.write(w, q, rw_data + q * QB, t); mem.ver(w, q, v).ack = t; }
            if (rw_pool) { let_go(w, 15, false, false); ring_far++; if (r.chance(l.near_rd)) later.push_back({cyc + 1, w}); } else rw_at++;
            p.hw_v = false; rw_tok--; ring_w++;
        }
        if (p.hr_v && p.hr_r) {
            auto f = std::make_shared<Field>();
            f->word = p.hr_a; f->words = 1; f->came = t; f->who.push_back(-1);
            MWord &m = mem.at(f->word);
            m.reads++;
            f->old.push_back({});
            for (int q = 0; q < 4; q++) f->old[0][size_t(q)] = mem.oldest(f->word, q, t + 1);       // a write taken in the same cycle counts, too
            if (f->word < RING && l.rw > 0) rr_at++;
            ring.push_back({f, t});
            p.hr_v = false; rr_tok--;
        }
    }
    static double part_of(const std::vector<u32> &h, double q) { u64 s = 0, k = 0; for (u32 c : h) s += c; for (size_t i = 0; i < h.size(); i++) if ((k += h[i]) >= u64(double(s) * q + .5)) return double(i); return -1; }
};
