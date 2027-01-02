// The host link between an AXI4 master with random bursts and stalls and the model of the network (host_ref.h). Options name=value.
// Checks: every burst is answered once, with its number, the right count of beats and `last`; bytes read are the bytes of the last write whose B has come;
// bursts that the chip cannot do end with an error and leave no packet; writes of registers arrive once, before their B.
#include "host_dut.h"
#include <memory>

struct Burst {
    Addr a; bool write = false, legal = true, reg = false, any = false;     // any: an error or a good answer, both are right
    std::vector<Line> d; std::vector<u64> s;
    int at = 0; u64 regs_before = 0;
    i64 born = 0;
};

struct HBench {
    const Opt &o;
    Rnd r;
    Faults f;
    HDut &u;
    const int die;
    Net net;
    i64 c = 0;
    const i64 cycles;
    const int wr_pm, rd_pm, bad_pm, reg_pm, w_pm, b_pm, r_pm, si_pm, most, hot, longest, data_first;
    std::unordered_map<u64, Line> want;                                 // what a read has to give: from the answered writes
    std::set<u64> unknown;                                              // lines of a burst that ended with an error on its way
    std::deque<Burst> wq, rq;                                           // offered next: address channel
    std::deque<Burst> wdata;                                            // whose data are not all out
    std::map<int, std::deque<Burst>> wait_b, wait_r;                    // by number of the master
    std::vector<std::pair<u64, u64>> busy_w, busy_r;                    // ranges of lines under way
    int n_wait = 0, n_read = 0;
    u64 n_w = 0, n_r = 0, n_bad = 0, n_reg = 0, lines_w = 0, lines_r = 0, warm_w = 0, warm_r = 0;
    bool aw_out = false, ar_out = false, w_out = false;
    std::vector<Net::Reg> regs_wanted;
    u64 regs_came = 0;
    i64 last_move = 0;
    // stability of what the host link offers
    bool was_r = false, was_b = false, was_s = false; int k_rid = 0, k_rr = 0, k_bid = 0, k_br = 0; bool k_rl = false; Line k_rd{}; Pkt k_si;
    double sum_rd = 0; u64 n_lat = 0;
    struct Ask { int offset; i64 at; };
    std::map<int, Ask> asked;                                           // reads of the registers of this node by the controllers: die * 32 + tag
    std::map<int, u32> heard;                                           // the last value of a register
    u64 n_ask = 0; bool err_seen = false, err_ok = false;
    i64 stop_r_from, stop_r_to, stop_b_from, stop_b_to; const int ask_pm, ask_most; const i64 cut_every; u64 w_in_stop = 0, r_in_stop = 0;

    HBench(const Opt &oo, HDut &d) : o(oo), r(u64(oo.i("seed", 1))), u(d), die(int(oo.i("die", 0)) & 1), net(f, u64(oo.i("seed", 1)) + 77, die, 0, int(oo.i("my_y", 7)), int(oo.i("lo", 40)), int(oo.i("hi", 160)), int(oo.i("far", 120))),
        cycles(oo.i("cycles", 30000)), wr_pm(int(oo.i("wr", 60))), rd_pm(int(oo.i("rd", 60))), bad_pm(int(oo.i("bad", 0))), reg_pm(int(oo.i("reg", 0))), w_pm(int(oo.i("w_pm", 1000))), b_pm(int(oo.i("b_pm", 1000))),
        r_pm(int(oo.i("r_pm", 1000))), si_pm(int(oo.i("si_pm", 1000))), most(int(oo.i("most", 8))), hot(int(oo.i("hot", 0))), longest(int(oo.i("longest", 256))), data_first(int(oo.i("data_first", 200))),
        stop_r_from(oo.i("stop_r", -1)), stop_r_to(stop_r_from + oo.i("stop_len", 5000)), stop_b_from(oo.i("stop_b", -1)), stop_b_to(stop_b_from + oo.i("stop_len", 5000)), ask_pm(int(oo.i("ask", 0))), ask_most(int(oo.i("ask_most", 1))), cut_every(oo.i("cut_every", 0)) { f.show = int(oo.i("show", 10)); }

    static bool meets(const std::vector<std::pair<u64, u64>> &v, u64 a, u64 b) { for (auto &x : v) if (a < x.second && x.first < b) return true; return false; }
    static u64 key(u64 addr) { return addr >> 6 & 0x1ffffffffull; }                                      // {die, half, a}: the same number as in the network
    u64 good_addr(int lines) {                                          // inside the memory; few places, so that reads meet writes; often across 4 KiB
        for (;;) {
            const u64 dh = r.below(4), block = hot ? 16ull * r.below(u32(hot)) : u64(r.below(6)) * (r.one_in(2) ? 1 : 1048583);
            const u64 top = (72ull << 30 >> 12) - 1, bl = r.one_in(40) ? top : block % top;
            const u64 a = dh << 37 | bl << 12 | u64(r.one_in(3) ? 0 : r.below(64)) << 6;
            if ((a & 0x1fffffffffull) + u64(lines) * 64 <= 72ull << 30) return a;
        }
    }
    static u64 full(int n) { return n >= 64 ? ~0ull : (1ull << n) - 1; }
    void make(bool write) {
        Burst b; b.write = write; b.born = c;
        b.a.id = int(r.below(o.i("ids", 0) ? u32(o.i("ids", 0)) : 256));
        b.a.len = r.one_in(4) ? 0 : int(r.below(u32(r.one_in(4) ? longest : std::min(longest, 20))));
        const int n = b.a.len + 1;
        if (bad_pm && r.chance(bad_pm / 1000.)) {                       // what the chip cannot do
            b.legal = false; n_bad++;
            b.a.addr = good_addr(n);
            switch (r.below(write ? 12 : 9)) {
            case 0: b.a.burst = 0; break;                                                              // FIXED
            case 1: b.a.burst = 2; b.a.len = (2 << r.below(4)) - 1; break;                              // WRAP
            case 2: b.a.size = int(r.below(6)); break;                                                 // narrow beats
            case 3: b.a.addr |= 1ull << (40 + r.below(8)); break;                                      // no such address
            case 4: b.a.addr = (72ull << 30 | u64(r.below(4)) << 37) + (u64(r.below(1 << 20)) << 6); break;                    // behind the end of the memory of a half
            case 5: b.a.addr = (u64(r.below(4)) << 37) + (72ull << 30) - 64ull; b.a.len = 1 + int(r.below(40)); break;         // begins inside, ends behind it
            case 6: b.a.addr = 1ull << 39 | 1ull << (30 + r.below(9)) | 0x200; b.a.len = 0; b.a.size = 2; break;               // no such register space
            case 7: if (write) { b.a.addr = 1ull << 39 | 0x02100200; b.a.size = 2; b.a.len = 1 + int(r.below(5)); }           // registers one at a time
                    else { b.a.addr = 1ull << 39 | u64(r.below(9) + 1) << 25 | u64(r.below(13)) << 20 | u64(r.below(1024)) << 2; b.a.size = 2; b.a.len = 0; }          // registers are not read this way
                    break;
            case 8: b.a.addr = 1ull << 39 | 0x02100200; b.a.size = 6; b.a.len = 0; break;                                      // a register is no 64 bytes
            case 9: if (r.one_in(2)) {                                                                                          // a node that does not exist
                        const bool right = r.one_in(2);
                        b.a.addr = 1ull << 39 | u64(r.below(2)) << 29 | u64(right ? 10 + r.below(6) : 1 + r.below(8)) << 25 | u64(right ? r.below(13) : 13 + r.below(19)) << 20 | 0x200; b.a.size = 2; b.a.len = 0;
                    }
                    break;
            default: break;                                                                                                    // missing strobes, below
            }
            const bool strobes = write && b.a.burst == 1 && b.a.size == 6 && !(b.a.addr >> 39) && b.a.len == n - 1 && (b.a.addr & 0x1fffffffffull) + 64ull * u64(n) <= 72ull << 30;
            for (int i = 0; i <= b.a.len; i++) { Line l; fill(l.data(), 0, 512, r.next()); b.d.push_back(l); b.s.push_back(b.a.size == 6 ? ~0ull : full(1 << b.a.size) << (b.a.addr & 63 & ~u64((1 << b.a.size) - 1))); }
            if (strobes) b.s[r.below(u32(b.s.size()))] &= ~(1ull << r.below(64));
            const u64 k = key(b.a.addr), e = k + u64(b.a.len) + 1;
            if (strobes && (meets(busy_w, k, e) || meets(busy_r, k, e))) return;
            if (strobes) { busy_w.emplace_back(k, e); for (u64 i = k; i < e; i++) unknown.insert(i); }
        } else if (write && reg_pm && r.chance(reg_pm / 1000.)) {
            b.reg = true; n_reg++;
            const bool bell = r.one_in(3);
            const int d = int(r.below(2)), x = bell ? 0 : int(r.below(10)), y = bell || x == 9 ? 6 : x == 0 ? 6 : int(r.below(13)), off = bell ? int(r.below(64)) * 4 : 0x100 + 4 * int(r.below(0x3FFC0));
            b.a.addr = 1ull << 39 | u64(d) << 29 | u64(x) << 25 | u64(y) << 20 | u64(off); b.a.len = 0; b.a.size = 2;
            Line l; fill(l.data(), 0, 512, r.next()); b.d.push_back(l);
            const int ln = off >> 2 & 15; b.s.push_back(bell ? 15ull << (4 * ln) : (1 + r.below(15)) * (1ull << (4 * ln)));
            regs_wanted.push_back({d, x, y, off, bell ? 15 : int(b.s[0] >> (4 * ln) & 15), bell ? l[size_t(ln)] & 255 : l[size_t(ln)], bell});
        } else {
            for (int k = 0; k < 20; k++) {
                const u64 a = good_addr(n), s = key(a), e = s + u64(n);
                if (meets(busy_w, s, e) || (write && meets(busy_r, s, e))) { if (k == 19) return; continue; }
                b.a.addr = a; (write ? busy_w : busy_r).emplace_back(s, e); break;
            }
            if (write) for (int i = 0; i < n; i++) { Line l; fill(l.data(), 0, 512, r.next()); b.d.push_back(l); b.s.push_back(~0ull); }
        }
        (write ? wq : rq).push_back(b);
        (write ? n_wait : n_read)++;
    }
    static void drop(std::vector<std::pair<u64, u64>> &v, u64 s, u64 e) { for (size_t i = 0; i < v.size(); i++) if (v[i].first == s && v[i].second == e) { v[i] = v.back(); v.pop_back(); return; } }

    void before() {                                                     // what is handed over at this edge
        const std::string at = " at cycle " + std::to_string(c);
        auto hold = [&](bool was, bool now, bool same, const char *n) { if (was && (!now || !same)) f.add(u64(c), "axi", std::string(n) + " changed before it was taken" + at); };
        hold(was_r, u.r_v, u.r_id == k_rid && u.r_resp == k_rr && u.r_l == k_rl && u.r_d == k_rd, "R"); hold(was_b, u.b_v, u.b_id == k_bid && u.b_resp == k_br, "B");
        was_r = u.r_v && !u.r_r; k_rid = u.r_id; k_rr = u.r_resp; k_rl = u.r_l; k_rd = u.r_d; was_b = u.b_v && !u.b_r; k_bid = u.b_id; k_br = u.b_resp;
        hold_si();
        if (u.aw_v && u.aw_r) { wait_b[wq.front().a.id].push_back(wq.front()); wq.pop_front(); aw_out = false; last_move = c; }
        if (u.ar_v && u.ar_r) { wait_r[rq.front().a.id].push_back(rq.front()); rq.pop_front(); ar_out = false; last_move = c; }
        if (u.w_v && u.w_r) { Burst &b = wdata.front(); if (++b.at > b.a.len) wdata.pop_front(); w_out = false; last_move = c; }
        if (u.si_v && u.si_r) { net.take(u.si); last_move = c; }
        if (u.b_v && u.b_r) {
            last_move = c;
            auto &q = wait_b[u.b_id];
            if (q.empty()) f.add(u64(c), "answer", "B for number " + std::to_string(u.b_id) + ", which has no write open" + at);
            else {
                const Burst b = q.front(); q.pop_front(); n_wait--; n_w++;
                bool data_out = true; for (auto &x : wdata) if (x.a.addr == b.a.addr && x.born == b.born) data_out = false;
                if (!data_out) f.add(u64(c), "answer", "B before the last beat was taken" + at);
                if ((u.b_resp >= 2) == b.legal && href_bug() != 4) f.add(u64(c), "answer", "B with " + std::to_string(u.b_resp) + " for " + text(b) + at);
                if (!b.reg && !(b.a.addr >> 39)) {
                    const u64 k = key(b.a.addr);
                    if (b.legal) for (size_t i = 0; i < b.d.size(); i++) {
                        want[k + i] = b.d[i]; unknown.erase(k + i); lines_w++;
                        if (net.line(k + i) != b.d[i] && href_bug() != 2) { f.add(u64(c), "early", "B, but the memory does not have beat " + std::to_string(i) + " of " + text(b) + at); break; }
                    }
                    if (b.legal && stop_r_from >= 0 && c > stop_r_from + 500 && c < stop_r_to) w_in_stop += b.d.size();
                    drop(busy_w, k, k + b.d.size());
                }
                if (b.reg && net.regs.size() + regs_came < ++b_regs) f.add(u64(c), "register", "B before the packet had left" + at);
            }
        }
        if (u.r_v && u.r_r) {
            last_move = c;
            auto &q = wait_r[u.r_id];
            if (q.empty()) f.add(u64(c), "answer", "R for number " + std::to_string(u.r_id) + ", which has no read open" + at);
            else {
                Burst &b = q.front();
                const u64 k = key(b.a.addr) + u64(b.at);
                if ((u.r_resp >= 2) == b.legal && href_bug() != 4) f.add(u64(c), "answer", "R with " + std::to_string(u.r_resp) + " for " + text(b) + ", beat " + std::to_string(b.at) + at);
                if (u.r_l != (b.at == b.a.len) && href_bug() != 3) f.add(u64(c), "answer", "last is " + std::to_string(u.r_l) + " at beat " + std::to_string(b.at) + " of " + text(b) + at);
                if (b.legal && !unknown.count(k)) {
                    auto i = want.find(k);
                    const Line l = i == want.end() ? Net::fresh(k) : i->second;
                    if (l != u.r_d && href_bug() != 2) f.add(u64(c), "data", "wrong bytes, beat " + std::to_string(b.at) + " of " + text(b) + at);
                    lines_r++;
                    if (stop_b_from >= 0 && c > stop_b_from + 500 && c < stop_b_to) r_in_stop++;
                }
                if (b.at == 0) { sum_rd += double(c - b.born); n_lat++; }
                if (b.at++ == b.a.len) { if (b.legal) drop(busy_r, key(b.a.addr), key(b.a.addr) + u64(b.a.len) + 1); q.pop_front(); n_read--; n_r++; }
            }
        }
        registers();
    }
    void hold_si() {
        if (was_s && (!u.si_v || memcmp(u.si.w, k_si.w, 80))) f.add(u64(c), "axi", "the packet for the network changed before it was taken at cycle " + std::to_string(c));
        was_s = u.si_v && !u.si_r; k_si = u.si;
    }
    void registers() {                                                  // writes of registers and bells that came
        const std::string at = " at cycle " + std::to_string(c);
        for (; !net.regs.empty(); net.regs.pop_front(), regs_came++) {
            const Net::Reg &g = net.regs.front(); bool hit = false;
            for (size_t i = 0; i < regs_wanted.size() && !hit; i++) {
                const Net::Reg &w = regs_wanted[i];
                if (w.die == g.die && w.x == g.x && w.y == g.y && w.offset == g.offset && w.add == g.add && w.data == g.data && w.strobe == g.strobe) { regs_wanted.erase(regs_wanted.begin() + long(i)); hit = true; }
            }
            for (size_t i = 0; i < regs_maybe.size() && !hit; i++) {    // its B went nowhere
                const Net::Reg &w = regs_maybe[i];
                if (w.die == g.die && w.x == g.x && w.y == g.y && w.offset == g.offset && w.add == g.add && w.data == g.data && w.strobe == g.strobe) { regs_maybe.erase(regs_maybe.begin() + long(i)); hit = true; }
            }
            if (!hit && href_bug() != 5) f.add(u64(c), "register", "die " + std::to_string(g.die) + " node " + std::to_string(g.x) + "," + std::to_string(g.y) + " offset " + std::to_string(g.offset) + " strobes " + std::to_string(g.strobe) + (g.add ? " ADD " : " data ") + std::to_string(g.data) + ": nobody wrote that" + at);
        }
    }
    u64 b_regs = 0;
    static std::string text(const Burst &b) {
        char s[160]; snprintf(s, sizeof s, "%s %012llx len %d size %d burst %d%s%s", b.write ? "write" : "read", (unsigned long long)b.a.addr, b.a.len, b.a.size, b.a.burst, b.reg ? " register" : "", b.legal ? "" : " (not allowed)");
        return s;
    }
    void ask(int d, int offset, int op = 0, u32 data = 0) {             // the controller of die d reads (op 0) or writes a register of the host link
        int tag = int(r.below(32));
        while (op == 0 && asked.count(d * 32 + tag)) tag = (tag + 1) & 31;
        Pkt p = net.to_host(KIND_REG);
        p.addr(FD(A_REG_OFFSET), u64(offset / 4)); p.addr(FD(A_REG_OP), u64(op)); p.addr(FD(A_REG_TAG), u64(tag)); p.ext(FD(X_REG_X), 0); p.ext(FD(X_REG_Y), 6); p.ext(FD(X_REG_FAR), u64(d != die)); p.ext(FD(X_REG_STROBE), 15);
        if (op) p.w[0] = data; else { asked[d * 32 + tag] = {offset, c}; n_ask++; }
        net.out.push_back(p);
    }
    void answers() {
        for (; !net.said.empty(); net.said.pop_front()) {
            const Pkt &p = net.said.front();
            const int d = die ^ int(p.hdr(FD(HDR_FAR))), offset = int(p.addr(FD(A_REG_OFFSET))) * 4;
            auto i = asked.find(d * 32 + int(p.addr(FD(A_REG_TAG))));
            if (i == asked.end() || i->second.offset != offset || p.hdr(FD(HDR_XM)) != 1 || p.hdr(FD(HDR_YM)) != 1 << 6) { f.add(u64(c), "node", "answer that nobody waits for: " + Ref::str(p)); continue; }
            asked.erase(i); heard[offset] = p.w[0];
            if (offset == 0x100 && p.w[0] != 0x484C0001) f.add(u64(c), "node", "kind and version are " + std::to_string(p.w[0]));
            if (offset == 0x104 && p.w[0] && !err_ok) f.add(u64(c), "node", "error bits " + std::to_string(p.w[0]));
        }
        if (u.err && !err_seen && !err_ok) { err_seen = true; f.add(u64(c), "node", "err is up, but nobody has broken a rule"); ask(die, 0x104); }
        for (auto &a : asked) if (c - a.second.at > 5000) { f.add(u64(c), "node", "no answer for the read of register " + std::to_string(a.second.offset)); asked.erase(a.first); break; }
    }
    // packets that must not come: each one sets its bit, a 1 clears it, nothing else happens
    void step() { before(); answers(); u.edge(); after(); u.settle(); c++; }
    // The link to the host breaks: the master and all that it waits for are gone in the middle of everything. The host link has to come to rest by itself
    void cut() {
        u.cut = true; u.aw_v = u.w_v = u.ar_v = false; u.b_r = u.r_r = true; aw_out = ar_out = w_out = w_first = false; was_b = was_r = false;
        auto lost = [&](const Burst &b) { if (b.reg) return; if (!(b.a.addr >> 39)) for (u64 i = 0; i <= u64(b.a.len); i++) unknown.insert(key(b.a.addr) + i); };
        for (auto &q : wait_b) for (auto &b : q.second) lost(b);
        for (auto &b : wdata) lost(b);
        wait_b.clear(); wait_r.clear(); wq.clear(); rq.clear(); wdata.clear(); busy_w.clear(); busy_r.clear(); n_wait = n_read = 0;
        for (auto &g : regs_wanted) regs_maybe.push_back(g);
        regs_wanted.clear();
        u.settle();
        int k = 0;
        for (; k < 20000 && !(u.idle && k > 3); k++) quiet_step();
        if (!u.idle) f.add(u64(c), "cut", "20,000 cycles after the link was lost the host link is still not idle");
        for (int i = 0; i < 4; i++) quiet_step();                       // what was on the way out
        if (!net.idle()) f.add(u64(c), "cut", "the host link says that it is idle, but a port still owes it something");
        for (auto &a : net.coll) for (auto &b : a) for (auto &w : b) if (w.open) f.add(u64(c), "cut", "a word of a collector stays half full");
        n_cut++; last_move = c; b_regs = net.regs.size() + regs_came;
        u.cut = false; u.settle();
    }
    void quiet_step() {                                                 // only the network
        hold_si(); if (u.si_v && u.si_r) net.take(u.si);
        registers(); answers(); u.edge(); net.t = u64(c); net.tick();
        u.si_r = r.chance(si_pm / 1000.); u.so_v = !net.out.empty(); if (u.so_v) { u.so = net.out.front(); net.out.pop_front(); }
        u.settle(); c++;
    }
    std::vector<Net::Reg> regs_maybe; u64 n_cut = 0;
    void wrong_packets() {
        err_ok = true;
        for (int k = 0; k < 5; k++) {
            Pkt p = net.to_host(k < 2 ? KIND_ACK : k < 4 ? KIND_HRD : KIND_REC);
            if (k < 2) { p.addr(FD(A_ACK_X), 1 + r.below(8)); p.addr(FD(A_ACK_Y), 7); p.addr(FD(A_ACK_QUEUE), r.below(2)); p.addr(FD(A_ACK_WHAT), u64(k)); }        // nobody has written; for a tile
            else put(p.w, HDR[SEC] + HDR_ADDR_LSB, 25, k == 2 ? 0 : 0x3f00);                                  // nobody has asked; no such tag
            const u32 bit = k == 0 ? 1 : k == 2 || k == 3 ? 2 : 4;
            net.out.push_back(p);
            for (int i = 0; i < 20; i++) step();
            if (!u.err) f.add(u64(c), "node", "a packet that must not come, and err stays 0: " + Ref::str(p));
            for (int j = 0; j < 2; j++) {
                heard.clear(); ask(int(r.below(2)), 0x104);
                for (int i = 0; i < 1000 && !heard.count(0x104); i++) step();
                if (heard[0x104] != (j ? 0 : bit)) f.add(u64(c), "node", "error bits are " + std::to_string(heard[0x104]) + " after " + Ref::str(p) + (j ? " and after a write of 1" : ""));
                if (!j) { ask(die, 0x104, 1, bit); for (int i = 0; i < 20; i++) step(); }
            }
            if (u.err) f.add(u64(c), "node", "err stays up after a write of 1");
        }
    }
    void after() {                                                      // the inputs until the next edge
        net.t = u64(c); net.tick();
        if (ask_pm && c < cycles && int(asked.size()) < ask_most && r.chance(ask_pm / 1000.)) ask(int(r.below(2)), r.one_in(3) ? 0x104 : 0x100);
        const bool more = c < cycles;
        if (more && n_wait < most && r.chance(wr_pm / 1000.)) make(true);
        if (more && n_read < most && r.chance(rd_pm / 1000.)) make(false);
        // the data of a burst may come before, with or after its address
        if (!w_first && !aw_out && !wq.empty() && r.chance(data_first / 1000.)) { w_first = true; wdata.push_back(wq.front()); lead = r.range(1, 40); }
        if (!aw_out && !wq.empty() && (!w_first || --lead <= 0)) { aw_out = true; u.aw = wq.front().a; if (!w_first) wdata.push_back(wq.front()); w_first = false; }
        u.aw_v = aw_out;
        if (!ar_out && !rq.empty()) { ar_out = true; u.ar = rq.front().a; }
        u.ar_v = ar_out;
        if (!w_out && !wdata.empty() && r.chance(w_pm / 1000.)) { const Burst &b = wdata.front(); u.w_d = b.d[size_t(b.at)]; u.w_s = b.s[size_t(b.at)]; u.w_l = b.at == b.a.len; w_out = true; }
        u.w_v = w_out;
        if (!w_out) { u.w_d[r.below(16)] = u32(r.next()); u.w_l = r.one_in(2); }
        u.b_r = r.chance(b_pm / 1000.) && !(stop_b_from >= 0 && c >= stop_b_from && c < stop_b_to);
        u.r_r = r.chance(r_pm / 1000.) && !(stop_r_from >= 0 && c >= stop_r_from && c < stop_r_to);
        u.si_r = r.chance(si_pm / 1000.);
        u.so_v = !net.out.empty() && r.chance(.98);
        if (u.so_v) { u.so = net.out.front(); net.out.pop_front(); }
        else u.so.w[r.below(20)] = u32(r.next());
    }
    bool w_first = false; int lead = 0;
    int run() {
        for (int i = 0; i < 10; i++) { u.rst_n = false; u.settle(); u.edge(); if (u.aw_r || u.w_r || u.ar_r || u.b_v || u.r_v || u.si_v) { if (i > 1) f.add(0, "reset", "ready or valid in reset"); } }
        u.rst_n = true; u.settle();
        const i64 warm = o.i("warm", 2000);
        for (c = 0;; c++) {
            before(); answers(); u.edge();
            if (u.rst_n && !u.so_r && c > 5) f.add(u64(c), "network", "so_ready is low: a packet would be lost");
            after(); u.settle();
            if (cut_every && c < cycles && c % cut_every == cut_every - 1) cut();
            if (c == warm) { warm_w = lines_w; warm_r = lines_r; }
            if (c == cycles) { warm_w = lines_w - warm_w; warm_r = lines_r - warm_r; }
            if (c > cycles) {
                if (!n_wait && !n_read && net.idle() && asked.empty()) break;
                if (c - last_move > 20000) { f.add(u64(c), "hang", std::to_string(n_wait) + " writes and " + std::to_string(n_read) + " reads are not answered"); break; }
            }
            if (stops > 20) break;
        }
        if (o.i("wrong", 0) && !f.sum()) wrong_packets();
        if (href_bug() != 5) for (auto &w : regs_wanted) f.add(u64(c), "register", "a write of offset " + std::to_string(w.offset) + " at " + std::to_string(w.x) + "," + std::to_string(w.y) + " never came");
        for (auto &w : want) if (!unknown.count(w.first) && net.line(w.first) != w.second && href_bug() != 2) {                  // HREFBUG 2: bytes are not compared
            f.add(u64(c), "data", "the memory does not hold what was written, line " + std::to_string(w.first)); break; }
        if (stops) f.add(u64(c), "assertion", std::to_string(stops) + " failed");
        Json j; std::string kinds; for (auto &k : f.count) kinds += k.first + ":" + std::to_string(k.second) + " ";
        j.n("faults", double(f.sum())).t("first", f.first.substr(0, 200)).t("kinds", kinds).n("cycles", double(c)).n("writes", double(n_w)).n("reads", double(n_r)).n("not_allowed", double(n_bad)).n("registers", double(n_reg));
        j.n("write_GBs", double(warm_w) * 64 / double(cycles - warm)).n("read_GBs", double(warm_r) * 64 / double(cycles - warm)).n("read_first_ns", n_lat ? sum_rd / double(n_lat) : 0).n("hwq", double(net.n_hwq)).n("req", double(net.n_req)).n("hrd", double(net.n_hrd));
        j.n("most_fields", net.most_fields).n("w_in_stop", double(w_in_stop)).n("r_in_stop", double(r_in_stop)).n("register_reads", double(n_ask)).n("cuts", double(n_cut));
        j.end();
        return f.sum() ? 1 : 0;
    }
};

int main(int argc, char **argv) {
    const Opt o(argc, argv);
    if (const int n = int(o.i("where", 0))) {                           // the address rule alone, for the comparison with another source
        Rnd r(7);
        for (int i = 0; i < n; i++) { const int h = int(r.below(2)); const u32 a = u32(r.next()) & 0x7fffffff; const Place p = where(h, a); printf("%d %u %d %d %u %d\n", h, a, p.x, p.y, p.word, p.quarter); }
        return 0;
    }
#ifdef RTL
    std::unique_ptr<HDut> d(new VHost(argc, argv, o));
#else
    std::unique_ptr<HDut> d(new HostStand(int(o.i("die", 0)) & 1));
#endif
    HBench b(o, *d);
    return b.run();
}
