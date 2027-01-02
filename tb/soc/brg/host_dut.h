// The host link as the bench sees it: AXI4 target on one side, socket of the second plane on the other. Behind it the RTL (-DRTL) or a stand-in in C++.
#pragma once
#include "host_ref.h"
#ifdef RTL
#include "Vtb_host.h"
#include <memory>
#endif
struct Addr { int id = 0; u64 addr = 0; int len = 0, size = 6, burst = 1; };
struct HDut {
    bool rst_n = false, aw_v = false, w_v = false, b_r = false, ar_v = false, r_r = false, si_r = false, so_v = false, cut = false;          // the bench writes
    Addr aw, ar;
    Line w_d{}; u64 w_s = 0; bool w_l = false;
    Pkt so;
    bool aw_r = false, w_r = false, b_v = false, ar_r = false, r_v = false, si_v = false, so_r = true, err = false, idle = true;             // the host link writes
    int b_id = 0, b_resp = 0, r_id = 0, r_resp = 0; bool r_l = false; Line r_d{};
    Pkt si;
    virtual void edge() = 0;                                            // rising edge with the inputs as they are; afterwards the outputs are new
    virtual void settle() {}
    virtual ~HDut() {}
};
#ifdef RTL
struct VHost : HDut {
    std::unique_ptr<VerilatedContext> ctx{new VerilatedContext};
    std::unique_ptr<Vtb_host> top;
    u64 t = 0;
    VHost(int argc, char **argv, const Opt &o) {
        ctx->commandArgs(argc, argv); ctx->randSeed(int(o.i("seed", 1)) & 0x7fffffff); ctx->randReset(2);
        top.reset(new Vtb_host(ctx.get()));
        top->clk = 0; top->rst_n = 1; top->die = o.i("die", 0) & 1; top->eval();
    }
    ~VHost() override { top->final(); }
    void settle() override {
        top->rst_n = rst_n;
        top->aw_valid = aw_v; top->aw_id = CData(aw.id); top->aw_addr = aw.addr; top->aw_len = CData(aw.len); top->aw_size = CData(aw.size); top->aw_burst = CData(aw.burst);
        top->ar_valid = ar_v; top->ar_id = CData(ar.id); top->ar_addr = ar.addr; top->ar_len = CData(ar.len); top->ar_size = CData(ar.size); top->ar_burst = CData(ar.burst);
        top->w_valid = w_v; memcpy(lane(top->w_data), w_d.data(), 64); top->w_strb = w_s; top->w_last = w_l;
        top->b_ready = b_r; top->r_ready = r_r; top->si_ready = si_r; top->so_valid = so_v; top->cut = cut; memcpy(lane(top->so_d), so.w, 80);
        top->eval(); pull();
    }
    void edge() override { t += 500; ctx->time(t); top->clk = 1; top->eval(); t += 500; ctx->time(t); top->clk = 0; top->eval(); pull(); }
    void pull() {
        aw_r = top->aw_ready; w_r = top->w_ready; b_v = top->b_valid; b_id = top->b_id; b_resp = top->b_resp; ar_r = top->ar_ready; r_v = top->r_valid; r_id = top->r_id; r_resp = top->r_resp;
        r_l = top->r_last; memcpy(r_d.data(), lane(top->r_data), 64); si_v = top->si_valid; si.load(SEC, lane(top->si_d)); so_r = top->so_ready; err = top->err; idle = top->idle;
    }
};
#endif

// ---- a stand-in: every beat a write of a quarter, one field per block. HFAULT = 1 .. plants mistakes
struct HostStand : HDut {
    int die, fault = 0;
    Rnd r{5};
    struct Wr { Addr a; int open = 0; bool all = false, bad = false; };
    std::deque<Wr> wr;                                                  // bursts whose B is not out; the last ones get data
    std::deque<Addr> awq, arq;
    int beat = 0;
    bool use[2][32][2] = {}; int turn[2][32] = {}; int owner[2][32][2] = {};        // collectors: which burst (number)
    int first = 0;                                                      // number of wr[0]
    struct Slot { int id = 0, lines = 0, from = 0, left = 0, out = 0; bool last = false, bad = false; Line d[64]; bool have[64] = {}; };          // left: answers that are still to come
    std::deque<Slot> rd;                                                // in the order of the answers
    int tag_of[4] = {-1, -1, -1, -1};                                   // slot -> number of the entry in rd (counted from the first ever)
    int rd_first = 0, rd_beat = 0;
    std::deque<Pkt> sq;
    u32 bits = 0;                                                       // errors: ACK without a write, answer of a read that nobody waits for, other packet
    explicit HostStand(int d) : die(d) { if (const char *e = getenv("HFAULT")) fault = atoi(e); }

    static bool hbm_ok(const Addr &a) {
        if (a.addr >> 39 || a.size != 6 || a.burst != 1 || (a.addr & 63)) return false;
        const u64 last = (a.addr & 0x1fffffffffull) + 64ull * u64(a.len);
        return last < 72ull << 30;
    }
    bool reg_ok(const Addr &a) const { return a.addr >> 39 == 1 && !(a.addr >> 30 & 0x1ff) && a.size == 2 && a.len == 0 && a.burst == 1 && (a.addr >> 25 & 15) < 10 && (a.addr >> 20 & 31) < 13; }
    Place at(int half, u32 a) const {
        Place w = where(half, a);
        if (fault == 1) w.x = (w.x & 7) + 1;                                                           // 1: the port beside it
        return w;
    }
    void head(Pkt &p, int d, int x, int y, int kind) const {
        p.hdr(FD(HDR_XM), 1ull << x); p.hdr(FD(HDR_YM), 1ull << y); p.hdr(FD(HDR_FAR), u64(d != die)); p.hdr(FD(HDR_KIND), u64(kind));
    }
    void edge() override {
        if (!rst_n) return;
        if (aw_v && aw_r) awq.push_back(aw);
        if (ar_v && ar_r) arq.push_back(ar);
        if (si_v && si_r) sq.pop_front();
        if (b_v && b_r) { wr.pop_front(); first++; }
        if (r_v && r_r) {
            Slot &s = rd.front();
            if (++s.out == s.lines) { for (int &x : tag_of) if (x == rd_first) x = -1; rd.pop_front(); rd_first++; }
        }
        if (so_v) {
            if (so.kind() == KIND_ACK) {
                const int d = die ^ int(so.addr(FD(A_ACK_QUEUE)) & 1), port = port_of(int(so.addr(FD(A_ACK_X))), int(so.addr(FD(A_ACK_Y)))), w = int(so.addr(FD(A_ACK_PLACE)));
                if (port < 0 || w > 1 || so.addr(FD(A_ACK_WHAT))) bits |= 4;
                else if (!use[d][port][w]) bits |= 1;
                else { use[d][port][w] = false; const int n = owner[d][port][w] - first; if (n >= 0 && n < int(wr.size())) wr[size_t(n)].open--; }
            } else if (so.kind() == KIND_HRD) {
                const int a = int(so.addr(Fld{0, 14})), s = a >> 6, n = tag_of[s & 3] - rd_first;
                if (a >> 8 || n < 0 || n >= int(rd.size())) bits |= 2; else { rd[size_t(n)].d[a & 63] = Line(); for (int i = 0; i < 16; i++) rd[size_t(n)].d[a & 63][size_t(i)] = so.w[i]; rd[size_t(n)].have[a & 63] = true; rd[size_t(n)].left--; }
            } else if (so.kind() == KIND_REG && so.addr(FD(A_REG_OP)) < 2) {
                const int off = int(so.addr(FD(A_REG_OFFSET))) * 4;
                if (so.addr(FD(A_REG_OP)) == 0) {
                    Pkt a; a.hdr(FD(HDR_XM), 1ull << so.ext(FD(X_REG_X))); a.hdr(FD(HDR_YM), 1ull << so.ext(FD(X_REG_Y))); a.hdr(FD(HDR_FAR), so.ext(FD(X_REG_FAR))); a.hdr(FD(HDR_KIND), KIND_REG);
                    a.addr(FD(A_REG_OFFSET), u64(off / 4)); a.addr(FD(A_REG_OP), 2); a.addr(FD(A_REG_TAG), so.addr(FD(A_REG_TAG)) ^ (fault == 13 ? 1 : 0)); a.w[0] = off == 0x100 ? 0x484C0001 : off == 0x104 ? bits : 0;      // 13: answer with a wrong tag
                    sq.push_back(a);
                } else if (off == 0x104) bits &= ~so.w[0];
            } else bits |= 4;
            err = bits != 0;
        }
        if (w_v && w_r) data();
        else if (!awq.empty() && (wr.empty() || wr.back().all)) { wr.push_back({awq.front(), 0, false, false}); wr.back().bad = !hbm_ok(awq.front()) && !reg_ok(awq.front()); awq.pop_front(); beat = 0; }
        if (cut) {                                                      // the master is gone: what is not complete ends here, what is under way comes to its end
            awq.clear(); arq.clear(); rb = 0;
            if (!wr.empty() && !wr.back().all) wr.back().all = wr.back().bad = true;
        }
        read();
        // pins
        aw_r = awq.size() < 2; ar_r = arq.size() < 2; so_r = true;
        w_r = !wr.empty() && !wr.back().all && sq.size() < 4 && ready_for();
        b_v = !wr.empty() && wr.front().all && (wr.front().open == 0 || fault == 3);                     // 3: B without waiting for the ACKs
        if (b_v) { b_id = wr.front().a.id; b_resp = wr.front().bad ? 2 : 0; }
        r_v = false;
        if (!rd.empty()) {
            Slot &s = rd.front(); const int l = s.from + s.out;
            r_v = s.bad || (s.have[l & 63] && (s.left == 0 || s.out < s.lines - 1));                      // the tag is free only when every answer is here
            r_id = s.id; r_d = s.d[l & 63]; r_resp = s.bad ? 2 : 0; r_l = s.last && s.out == s.lines - 1;
            if (fault == 7 && s.last && s.lines == 1) r_l = false;                                       // 7: a single beat without last
        }
        si_v = !sq.empty(); if (si_v) si = sq.front();
        idle = (wr.empty() && rd.empty() && sq.empty()) || fault == 14;                                  // 14: does not wait for what the ports still owe
    }
    bool ready_for() {                                                  // is there a word of the collector for the next beat
        const Wr &w = wr.back();
        if (w.bad || w.a.addr >> 39) return true;
        const u64 b = w.a.addr + 64ull * u64(beat);
        const Place p = at(int(b >> 37 & 1), u32(b >> 6 & 0x7fffffff));
        const int d = int(b >> 38 & 1), port = port_of(p.x, p.y);
        return !use[d][port][turn[d][port]] || fault == 4;                                             // 4: a word is used before its ACK
    }
    void data() {
        Wr &w = wr.back();
        if (!w.bad && w.a.addr >> 39 & 1) {
            const int x = int(w.a.addr >> 25 & 15), y = int(w.a.addr >> 20 & 31), off = int(w.a.addr & 0xfffff), lane = int(w.a.addr >> 2 & 15), d = int(w.a.addr >> 29 & 1);
            Pkt p;
            if (x == 0 && y == 6 && off < 0x100) { head(p, d, x, y, KIND_ADD); p.addr(FD(A_ADD_COUNTER), u64(off / 4)); p.addr(FD(A_ADD_VALUE), w_d[size_t(fault == 10 ? 0 : lane)] & 255); }       // 10: value from the wrong lane
            else { head(p, d, x, y, KIND_REG); p.addr(FD(A_REG_OFFSET), u64(off / 4)); p.addr(FD(A_REG_OP), 1); p.w[0] = w_d[size_t(lane)]; p.ext(FD(X_REG_STROBE), w_s >> (4 * lane) & 15); p.ext(FD(X_REG_Y), 7); }
            sq.push_back(p);
        } else if (!w.bad) {
            if (w_s != ~0ull && fault != 6) w.bad = true;                                              // 6: strobes are not looked at
            else {
                u64 b = w.a.addr + 64ull * u64(beat);
                Place p = at(int(b >> 37 & 1), u32(b >> 6 & 0x7fffffff));
                if (fault == 5) { const u64 s = w.a.addr; const Place q = at(int(s >> 37 & 1), u32(s >> 6 & 0x7fffffff)); p.x = q.x; p.y = q.y; }                   // 5: the whole burst goes to one port
                const int d = int(b >> 38 & 1), port = port_of(p.x, p.y), c = turn[d][port];
                Pkt k; for (int i = 0; i < 16; i++) k.w[i] = w_d[size_t(i)];
                head(k, d, p.x, p.y, KIND_HWQ);
                k.addr(FD(A_HWQ_WORD), p.word); k.ext(FD(X_HWQ_QUARTER), u64(p.quarter ^ (fault == 2 && d != die ? 1 : 0)));                                         // 2: quarter wrong in the other die
                k.ext(FD(X_HWQ_COLL), 6); k.ext(FD(X_HWQ_SINGLE), 1); k.ext(FD(X_HWQ_Y), 7); k.ext(FD(X_HWQ_FAR), u64(d != die && fault != 12)); k.ext(FD(X_HWQ_CPLACE), u64(c));       // 12: far is missing in the extra bits
                use[d][port][c] = true; owner[d][port][c] = first + int(wr.size()) - 1; w.open++; turn[d][port] ^= 1;
                sq.push_back(k);
            }
        }
        if (beat++ == w.a.len) w.all = true;
    }
    int rb = 0;                                                         // beats of arq.front() that have been asked for
    void read() {
        if (arq.empty() || sq.size() >= 4) return;
        const Addr &a = arq.front();
        const bool bad = !hbm_ok(a) && !(fault == 8 && reg_ok(a));                                       // 8: a register read is answered as if it were good
        Slot s; s.id = a.id;
        if (bad || a.addr >> 39) { s.lines = a.len + 1; s.last = true; s.bad = bad; for (bool &h : s.have) h = true; rd.push_back(s); arq.pop_front(); return; }
        int tag = -1; for (int i = 0; i < 4; i++) if (tag_of[i] < 0) tag = i;
        if (tag < 0) return;
        const u64 b = a.addr + 64ull * u64(rb);
        const int line = int(b >> 6 & 63), n = std::min(64 - line, a.len + 1 - rb), half = int(b >> 37 & 1), d = int(b >> 38 & 1);
        const Place p = at(half, u32(b >> 6 & 0x7fffffff));
        s.from = line; s.lines = n; s.last = rb + n == a.len + 1;
        const int w0 = line >> 2, w1 = (line + n - 1) >> 2;
        s.left = 4 * (w1 - w0 + 1);
        if (fault == 11) tag = 0;                                                                         // 11: the tag of an open read is used again
        Pkt q; head(q, d, p.x, p.y, KIND_REQ);
        q.ext(FD(X_REQ_RXM), 1); q.ext(FD(X_REQ_RYM), 1 << 7); q.ext(FD(X_REQ_RKIND), 3); q.ext(FD(X_REQ_RFAR), u64(d != die));
        const int f = 64 * (p.x - 1);
        put(q.w, f + F_REQ_FIELD_WORD_LSB, 25, p.word); put(q.w, f + F_REQ_FIELD_WORDS_LSB, 4, u64(w1 - w0)); put(q.w, f + F_REQ_FIELD_PLACE_LSB, 17, u64(tag << 6 | w0 << 2)); put(q.w, f + F_REQ_FIELD_VALID_LSB, 1, 1);
        sq.push_back(q);
        tag_of[tag] = rd_first + int(rd.size());
        rd.push_back(s);
        if (fault == 9 && rd.size() > 1 && r.one_in(8) && rd[rd.size() - 2].out == 0 && rd.size() > 2) std::swap(rd[rd.size() - 2].id, rd.back().id);                 // 9: two answers with each other's number
        rb += n;
        if (rb > a.len) { arq.pop_front(); rb = 0; }
    }
};
