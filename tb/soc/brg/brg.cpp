// Two bridges back to back: traffic of both dies, a model of the ports of HBM that give places back, and the reference (ref.h) between them.
// Built with -DRTL it drives tb_brg.sv, without it the stand-in. Options name=value, see `Bench`. Prints faults and one line RESULT {json}.
#include "dut.h"
#ifdef RTL
#include "vdut.h"
#else
#include "standin.h"
#endif
#include <memory>

struct Win { i64 from = -1, to = -1; bool in(i64 c) const { return c >= from && c < to; } };
static Win window(const Opt &o, const char *n) {                        // name=from:length in cycles
    Win w; const std::string s = o.str(n, "");
    if (auto p = s.find(':'); p != std::string::npos) { w.from = atoll(s.c_str()); w.to = w.from + atoll(s.c_str() + p + 1); }
    return w;
}

struct Bench {
    const Opt &o;
    Rnd r;
    Faults f;
    Ref ref{f};
    Dut &dut;
    u64 t = 0;
    // options
    const i64 cycles, warm, quiet;                                      // offered traffic ends here; measured from here on; without any hand-over for so long at the end: it hangs
    const int odd, hot, ack_lo, ack_hi, ack_first, mi_pm, si_pm;
    const i64 le, rt, give_up;                                          // mean time between LinkErrors and between Retrains of a pair, 0: none; cycles until a bridge gives up
    Win reset[2], cut[2];                                               // die in reset; pair that does not come up
    i64 loss_until[2] = {}, was_down[2] = {};                           // reports of this die are right until this cycle; since when this die sees no link
    int le_left[2] = {}, rt_left[2] = {};
    struct Say { i64 at; Pkt p; };                                      // packets from the controller for the bridge: a taken event, a register
    std::deque<Say> tell[2];
    std::map<int, u32> asked[2];                                        // reads of registers that wait for an answer: tag -> offset
    u64 answers = 0, n_le = 0, n_rt = 0;
    int regs, few, next_tag[2] = {}, err_bits[2] = {};
    bool err_seen[2] = {};
    int mem[2], sec[2];                                                 // per thousand cycles and row: words offered; small packets offered
    Win stop_mi[2], stop_si[2], stop_ack[2];
    // state
    i64 cyc[2] = {};
    Pkt mo[2][3], so[2];
    struct From { int x = 0, y = 0; } mo_from[2][3], so_from[2];
    std::vector<int> room[2][3];                                        // places of the senders that are free, by row
    std::vector<int> ports;
    std::multimap<i64, int> store[2];                                   // words in the ports: cycle at which the ACK reaches the bridge
    bool took[2][4] = {};                                               // the bridge has taken this word at the last edge: the next one may come
    u64 number = 1, last_give = 0, t_end = 0, waited[2][4] = {}, longest[2][4] = {};
    u64 taken[2][2] = {}, given[2][3] = {};                             // by die that sends; words, small, (given:) ACKs of its words
    Win part[4];                                                        // stretches of time that are measured: all; before, in (without its first third) and after the time in which somebody stops
    u64 sum[4][2][3] = {};                                              // given, by stretch, die that sends, kind
    bool goes_on[2][3] = {{true, true, true}, {true, true, true}};      // flows that may not notice that somebody stops

    Bench(const Opt &oo, Dut &d) : o(oo), r(u64(oo.i("seed", 1))), dut(d), cycles(oo.i("cycles", 20000)), warm(oo.i("warm", 3000)), quiet(oo.i("quiet", 20000)),
        odd(int(oo.i("odd", 0))), hot(int(oo.i("hot", 32))), ack_lo(int(oo.i("ack_lo", 60))), ack_hi(int(oo.i("ack_hi", 200))), ack_first(int(oo.i("ack_first", 750))),
        mi_pm(int(oo.i("mi_pm", 0))), si_pm(int(oo.i("si_pm", 0))), le(oo.i("le", 0)), rt(oo.i("rt", 0)), give_up(oo.i("give_up", 20000)), regs(int(oo.i("regs", 0))), few(int(oo.i("few", 0))) {
        for (int i = 0; i < 2; i++) {
            const std::string n = std::to_string(i);
            mem[i] = int(o.i(("mem" + n).c_str(), o.i("mem", 1000))); sec[i] = int(o.i(("sec" + n).c_str(), o.i("sec", 1000)));
            stop_mi[i] = window(o, ("stop_mi" + n).c_str()); stop_si[i] = window(o, ("stop_si" + n).c_str()); stop_ack[i] = window(o, ("stop_ack" + n).c_str());
            // Who stops may hold up only what goes through him. stop_mi: words for this die. stop_si: small packets for this die and the ACKs of its own words, so
            // after 640 words also those. stop_ack: the ports of this die keep the places of the words that came to them.
            if (stop_mi[i].from >= 0) goes_on[1 - i][0] = goes_on[1 - i][2] = false;
            if (stop_si[i].from >= 0) goes_on[1 - i][1] = goes_on[i][2] = goes_on[i][0] = false;
            if (stop_ack[i].from >= 0) goes_on[1 - i][0] = goes_on[1 - i][2] = false;
            for (const Win &w : {stop_mi[i], stop_si[i], stop_ack[i]}) if (w.from >= 0 && part[1].from < 0) { part[1] = {warm, w.from}; part[2] = {w.from + (w.to - w.from) / 3, w.to}; part[3] = {w.to + 2000, cycles}; }
            reset[i] = window(o, ("reset" + n).c_str()); cut[i] = window(o, ("cut" + n).c_str());
            all_room(i);
        }
        part[0] = {warm, cycles};
        for (int i = 0; i < 32; i++) ports.push_back(i);
        for (int i = 31; i > 0; i--) std::swap(ports[size_t(i)], ports[r.below(u32(i + 1))]);
        ports.resize(size_t(hot));
        f.show = int(o.i("show", 10));
    }
    void all_room(int d) {
        for (auto &q : room[d]) q.clear();
        for (int p = 0; p < 256; p++) room[d][p < 128 ? 0 : 2].push_back(p);
        for (int p = 512; p < 1024; p++) if ((p & 63) < 48) room[d][1].push_back(p);
    }
    static int port_y(int p) { static const int y[4] = {5, 0, 7, 12}; return y[p >> 3]; }

    // ---- traffic
    void number_it(Pkt &p) { put(p.w, 0, 64, Rnd::mix(number++ * 0x9E3779B97F4A7C15ull)); }
    bool new_word(int d, int i) {                                       // a word for the memory plane, coming in row 5 + i
        Pkt &p = mo[d][i]; p.plane = MEM;
        const u64 any = r.next();
        if (odd && r.chance(odd / 1000.)) {                             // not in the plan: another kind with far = 1
            fill(p.w, 0, BITS[MEM], any); number_it(p);
            static const int k[3] = {KIND_BLK, KIND_OPR, KIND_VEC};
            p.hdr(FD(HDR_XM), 1 + r.below(1023)); p.hdr(FD(HDR_YM), 1 + r.below(8191)); p.hdr(FD(HDR_FAR), 1); p.hdr(FD(HDR_KIND), u64(k[r.below(3)]));
            mo_from[d][i] = {int(r.below(8)) + 1, i == 0 ? int(r.below(6)) : i == 1 ? 6 : 7 + int(r.below(6))};
            return true;
        }
        auto &q = room[d][i];
        if (q.empty()) return false;
        const size_t k = r.below(u32(q.size()));
        const int place = q[k]; q[k] = q.back(); q.pop_back();
        const int port = ports[r.below(u32(ports.size()))];
        const Owner w = owner(place);
        fill(p.w, 0, BITS[MEM], any); number_it(p);
        p.hdr(FD(HDR_XM), 1ull << ((port & 7) + 1)); p.hdr(FD(HDR_YM), 1ull << port_y(port)); p.hdr(FD(HDR_FAR), 1);
        p.hdr(FD(HDR_KIND), KIND_HWR); p.hdr(FD(HDR_PLACE), u64(place));
        mo_from[d][i] = {w.x, w.y};
        return true;
    }
    void new_small(int d) {
        Pkt &p = so[d]; p.plane = SEC;
        fill(p.w, 0, BITS[SEC], r.next()); number_it(p);
        const int kind = int(r.below(9));
        p.hdr(FD(HDR_KIND), u64(kind)); p.hdr(FD(HDR_FAR), 1);
        if (few) { p.hdr(FD(HDR_XM), 1ull << (2 + r.below(2))); p.hdr(FD(HDR_YM), 1ull << 6); }                              // one sender, two targets: every packet that overtakes is seen
        else if (r.one_in(3)) { p.hdr(FD(HDR_XM), 1 + r.below(1023)); p.hdr(FD(HDR_YM), 1 + r.below(8191)); }                    // a mask for many
        else             { p.hdr(FD(HDR_XM), 1ull << r.below(10)); p.hdr(FD(HDR_YM), 1ull << r.below(13)); }
        if (kind == KIND_ACK && p.addr(FD(A_ACK_WHAT)) == 1) p.addr(FD(A_ACK_WHAT), r.one_in(2) ? 0 : 2);                    // 1 is what the bridges say to each other
        so_from[d] = few ? From{0, 6} : From{int(r.below(3)) * 4, int(r.below(4)) * 3};
    }
    void new_ack(int d, int port, int pl) {
        Pkt &p = so[d]; p.plane = SEC;
        fill(p.w, 0, 576, r.next());                                    // extra and data mean nothing
        for (int i = 576; i < BITS[SEC]; i++) put(p.w, i, 1, 0);
        p.hdr(FD(HDR_XM), 1ull << 9); p.hdr(FD(HDR_YM), 1ull << 6); p.hdr(FD(HDR_KIND), KIND_ACK);
        p.addr(FD(A_ACK_PLACE), u64(pl)); p.addr(FD(A_ACK_X), u64((port & 7) + 1)); p.addr(FD(A_ACK_Y), u64(port_y(port)));
        so_from[d] = {(port & 7) + 1, port_y(port)};
    }

    void count(int d, int from, int what) {                             // something came out in die d
        given[from][what]++; last_give = t;
        for (int k = 0; k < 4; k++) if (part[k].in(cyc[d])) sum[k][from][what]++;
    }
    double rate(int k, int from, int what) const {                      // GB/s; ACKs: per ns
        const double ns = double(part[k].to - part[k].from) * o.num("period", 1000) / 1000;
        return double(sum[k][from][what]) * (what == 0 ? 256 : what == 1 ? 64 : 1) / ns;
    }
    void to_bridge(int d, int kind, i64 at, Pkt p = Pkt()) {            // a packet of the controller (0,6) for the bridge of its own die
        p.hdr(FD(HDR_XM), 1ull << 9); p.hdr(FD(HDR_YM), 1ull << 6); p.hdr(FD(HDR_KIND), u64(kind));
        tell[d].push_back({cyc[d] + at, p});
    }
    void heard(int d) {                                                 // what the bridge says on its own
        for (const Pkt &p : ref.said[d]) {
            if (p.kind() == KIND_REC) { Pkt a; a.addr(FD(A_ACK_WHAT), 2); a.addr(FD(A_ACK_Y), 6); a.addr(FD(A_ACK_PLACE), p.dat(FD(EV_TAG))); to_bridge(d, KIND_ACK, r.range(50, 500), a); }
            else if (p.kind() == KIND_REG) {
                auto i = asked[d].find(int(p.addr(FD(A_REG_TAG))));
                if (i == asked[d].end() || p.hdr(FD(HDR_XM)) != 1 || p.hdr(FD(HDR_YM)) != 1 << 6 || p.hdr(FD(HDR_FAR))) f.add(t, "register", "answer that nobody waits for: " + Ref::str(p));
                else { if (i->second == 0x100 && u32(p.id()) != 0x42520001) f.add(t, "register", "kind and version are " + std::to_string(u32(p.id()))); if (i->second == 0x104) { err_bits[d] = int(u32(p.id())); printf("%llu ps  error bits of die %d: %x\n", (unsigned long long)t, d, err_bits[d]); }
                    asked[d].erase(i); answers++; }
            } else f.add(t, "unknown", Ref::str(p) + " in die " + std::to_string(d));
        }
        ref.said[d].clear();
    }
    // ---- what is handed over at this edge of die d
    void hand_over(int d) {
        for (int i = 0; i < 3; i++) {
            if (dut.mo_v[d][i] && dut.mo_r[d][i] && dut.rst_n[d]) { ref.take(d, mo[d][i], mo_from[d][i].x, mo_from[d][i].y, t); taken[d][MEM]++; took[d][i] = true; waited[d][i] = 0; }
            else if (dut.mo_v[d][i] && ++waited[d][i] > longest[d][i]) longest[d][i] = waited[d][i];
            if (dut.mi_v[d][i] && dut.mi_r[d][i]) {
                Pkt p; p.load(MEM, dut.mi_d[d][i]);
                ref.give(d, 5 + i, p, t); count(d, 1 - d, 0);
            }
        }
        if (dut.so_v[d] && dut.so_r[d] && dut.rst_n[d]) { ref.take(d, so[d], so_from[d].x, so_from[d].y, t); taken[d][SEC]++; took[d][3] = true; waited[d][3] = 0; }
        else if (dut.so_v[d] && ++waited[d][3] > longest[d][3]) longest[d][3] = waited[d][3];
        if (dut.si_v[d] && dut.si_r[d]) {
            Pkt p; p.load(SEC, dut.si_d[d]);
            const size_t n = ref.freed[d].size();
            ref.give(d, 6, p, t);
            if (ref.freed[d].size() > n) count(d, d, 2); else if (ref.said[d].empty()) count(d, 1 - d, 1);
            heard(d);
        }
        if (dut.err[d] && !err_seen[d]) {                               // an error bit: nobody breaks a rule here, so none may be set. The register says which one
            err_seen[d] = true;
            if (!o.i("err_ok", 0)) f.add(t, "error bit", "die " + std::to_string(d));
            Pkt q; q.addr(FD(A_REG_OFFSET), 0x104 / 4); q.addr(FD(A_REG_TAG), 31); q.ext(FD(X_REG_Y), 6); asked[d][31] = 0x104; to_bridge(d, KIND_REG, 0, q);
        }
        if (dut.lost_v[d] && dut.rst_n[d]) { ref.report(d, int(get(dut.lost_d[d], 68, 1)), dut.lost_d[d], t); last_give = t; }
        for (int s : ref.stored[d]) store[d].emplace(cyc[d] + r.range(ack_lo, ack_hi), s);
        ref.stored[d].clear();
        for (int p : ref.freed[d]) room[d][p >> 9 ? 1 : p < 128 ? 0 : 2].push_back(p);
        ref.freed[d].clear();
    }
    // ---- the inputs until the next edge
    void drive(int d) {
        const i64 c = cyc[d];
        const bool more = c < cycles;
        if (took[d][3]) dut.so_v[d] = took[d][3] = false;
        for (int i = 0; i < 3; i++) {
            if (took[d][i]) dut.mo_v[d][i] = took[d][i] = false;
            if (!dut.mo_v[d][i] && more && r.chance(mem[d] / 1000.) && new_word(d, i)) { memcpy(dut.mo_d[d][i], mo[d][i].w, 67 * 4); dut.mo_v[d][i] = true; }
            else if (!dut.mo_v[d][i]) dut.mo_d[d][i][r.below(67)] = u32(r.next());                      // no word: the wires carry anything
            dut.mi_r[d][i] = !stop_mi[d].in(c) && !r.chance(mi_pm / 1000.);
        }
        if (regs && r.one_in(u32(regs)) && asked[d].size() < 4 && more) {
            Pkt q; q.addr(FD(A_REG_OFFSET), 0x100 / 4); q.addr(FD(A_REG_TAG), u64(next_tag[d])); q.ext(FD(X_REG_Y), 6); asked[d][next_tag[d]] = 0x100; next_tag[d] = (next_tag[d] + 1) % 31;
            to_bridge(d, KIND_REG, 0, q);
        }
        if (!dut.so_v[d] && !tell[d].empty() && tell[d].front().at <= c) {
            so[d] = tell[d].front().p; tell[d].pop_front(); so_from[d] = {0, 6}; dut.so_v[d] = true;
            memcpy(dut.so_d[d], so[d].w, 20 * 4);
        }
        if (!dut.so_v[d]) {
            const bool ack = !store[d].empty() && store[d].begin()->first <= c && !stop_ack[d].in(c), small = more && r.chance(sec[d] / 1000.);
            if (ack && (!small || r.chance(ack_first / 1000.))) { const int s = store[d].begin()->second; store[d].erase(store[d].begin()); new_ack(d, s >> 5, 96 + (s & 31)); dut.so_v[d] = true; }
            else if (small) { new_small(d); dut.so_v[d] = true; }
            if (dut.so_v[d]) memcpy(dut.so_d[d], so[d].w, 20 * 4);
            else dut.so_d[d][r.below(20)] = u32(r.next());
        }
        dut.si_r[d] = !stop_si[d].in(c) && !r.chance(si_pm / 1000.);
    }
    bool empty() const {
        for (int d = 0; d < 2; d++) if (!store[d].empty() || !tell[d].empty() || !asked[d].empty() || dut.so_v[d] || dut.mo_v[d][0] || dut.mo_v[d][1] || dut.mo_v[d][2]) return false;
        return ref.empty();
    }
    // ---- resets, broken links
    void trouble(int d) {
        const i64 c = cyc[d], rst = o.i("rst", 20);
        const bool on = c >= rst + (d ? o.i("late1", 0) : 0) && !reset[d].in(c);
        if (dut.rst_n[d] && !on && c > rst) {                           // the whole die goes into reset: its mesh, ports and tiles forget everything
            ref.reset(d, t); store[d].clear(); tell[d].clear(); asked[d].clear(); all_room(d); err_seen[d] = false;
            for (bool &b : took[d]) b = false;
            for (bool &b : dut.mo_v[d]) b = false;
            dut.so_v[d] = false;
            ref.loss[1 - d] = true; loss_until[1 - d] = 1ll << 60;
        }
        dut.rst_n[d] = on;
        // pair p is steered in the clock of die p. A LinkError and a Retrain last one cycle; a pair that is cut does not come up
        if (le && c > warm / 2 && c < cycles && r.one_in(u32(le))) { le_left[d] = 1; n_le++; }
        if (rt && c > warm / 2 && c < cycles && r.one_in(u32(rt))) { rt_left[d] = 1; n_rt++; }
        dut.linkerror[d] = le_left[d] > 0 || cut[d].in(c); if (le_left[d]) le_left[d]--;
        dut.retrain[d] = rt_left[d] > 0; if (rt_left[d]) rt_left[d]--;
        // when is a report right? The other die was reset, or the link has been away as long as GIVE_UP; until some time after the link is back
        if (dut.up[d] == 3) { was_down[d] = c; if (loss_until[d] > c + 6000) loss_until[d] = c + 6000; }
        else if (c - was_down[d] >= give_up - 16) { ref.loss[d] = true; loss_until[d] = 1ll << 60; }
        if (c > loss_until[d]) ref.loss[d] = false;
    }
    int run() {
        std::vector<Clock> clk(size_t(dut.clocks));
        const double period = o.num("period", 1000);
        for (size_t k = 0; k < clk.size(); k++) { clk[k].period = period * (k < 2 ? 1 : o.num("mperiod", 1)); clk[k].jitter = int(o.i("jitter", 20)); clk[k].start(r, 5000 + double(r.below(u32(period)))); }
        for (int d = 0; d < 2; d++) dut.rst_n[d] = false;
        dut.settle();
        const i64 hard = o.i("hard", 4000000);
        while (cyc[0] < hard) {
            size_t k = 0;
            for (size_t i = 1; i < clk.size(); i++) if (clk[i].next() < clk[k].next()) k = i;
            t = clk[k].next();
            const bool rise = !clk[k].level;
            const int d = int(k);
            if (k < 2 && rise) hand_over(d);
            dut.clock(d, rise, t);
            clk[k].turn();
            if (k < 2 && rise) {
                cyc[d]++;
                trouble(d);
                if (dut.rst_n[d]) drive(d);
                if (cyc[d] == cycles) t_end = t;
                dut.settle();
                if (cyc[0] > cycles && cyc[1] > cycles) {
                    if (empty()) break;
                    if (t > std::max(last_give, t_end) + u64(quiet) * u64(period)) { f.add(t, "hang", "nothing comes out any more"); break; }
                }
            }
            if (stops > 20) break;
        }
        ref.end(t);
        static const char *flow[3] = {"words", "small packets", "ACKs of words"};
        if (part[1].from >= 0) for (int d = 0; d < 2; d++) for (int i = 0; i < 3; i++) for (int k = 2; k < 4; k++)
            if ((k == 3 || goes_on[d][i]) && rate(k, d, i) < (i ? .8 : .9) * rate(1, d, i))
                f.add(t, k == 2 ? "stopped" : "slow after", std::string(flow[i]) + (d ? " 1 to 0: " : " 0 to 1: ") + std::to_string(rate(k, d, i)) + " instead of " + std::to_string(rate(1, d, i)));
        if (stops) f.add(t, "assertion", std::to_string(stops) + " failed");
        Json j;
        j.n("faults", double(f.sum())).t("first", f.first.substr(0, 160)).n("cycles", double(cyc[0]));
        std::string kinds;
        for (auto &c : f.count) kinds += c.first + ":" + std::to_string(c.second) + " ";
        j.t("kinds", kinds).n("linkerrors", double(n_le)).n("retrains", double(n_rt)).n("events", ref.events[0] + ref.events[1]).n("answers", double(answers));
        for (int d = 0; d < 2; d++) j.n(d ? "reports1" : "reports0", double(ref.reports[d][0] + ref.reports[d][1])).n(d ? "doubt1" : "doubt0", double(ref.doubt[d])).n(d ? "own_acks1" : "own_acks0", double(ref.own_acks[d]));
        j.n("err_bits0", err_bits[0]).n("err_bits1", err_bits[1]).n("again", double(ref.twice[0] + ref.twice[1]));
        dut.note(j);
        for (int d = 0; d < 2; d++) {
            const std::string n = d ? "1to0_" : "0to1_";
            j.n((n + "words").c_str(), double(given[d][0])).n((n + "small").c_str(), double(given[d][1])).n((n + "acks").c_str(), double(given[d][2]));
            static const char *pre[4] = {"", "before_", "stop_", "after_"};
            for (int k = 0; k < (part[1].from >= 0 ? 4 : 1); k++) j.n((n + pre[k] + "words_GBs").c_str(), rate(k, d, 0)).n((n + pre[k] + "small_GBs").c_str(), rate(k, d, 1)).n((n + pre[k] + "acks_per_ns").c_str(), rate(k, d, 2));
            static const char *w[3] = {"word", "small", "ack"};
            for (int i = 0; i < 3; i++) if (ref.late[d][i].n) j.n((n + w[i] + "_ns_min").c_str(), double(ref.late[d][i].lo) / 1000).n((n + w[i] + "_ns").c_str(), ref.late[d][i].mean() / 1000).n((n + w[i] + "_ns_max").c_str(), double(ref.late[d][i].hi) / 1000);
            j.n((n + "most_words").c_str(), double(ref.most_way[d]));
            j.n((n + "longest_wait").c_str(), double(std::max({longest[d][0], longest[d][1], longest[d][2]}))).n((n + "longest_wait_small").c_str(), double(longest[d][3]));
        }
        j.end();
        return f.sum() ? 1 : 0;
    }
};

int main(int argc, char **argv) {
    const Opt o(argc, argv);
#ifdef RTL
    std::unique_ptr<Dut> dut(new VDut(argc, argv, o));
#else
    auto *s = new StandIn; s->up_at = u64(o.i("up", 2000)) * 1000; s->lat = u64(o.i("lat", 60)) * 1000;
    std::unique_ptr<Dut> dut(s);
#endif
    Bench b(o, *dut);
    return b.run();
}
