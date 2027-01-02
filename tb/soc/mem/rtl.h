// The RTL behind Pins: two clocks, whose phases drift against each other (near form), or one (far form).
//   period=1000 period_e=1000    ps; drift=0.2 ps per cycle that the edges of the end move, jitter=15 ps on every edge
//   ahead_e=                     cycles that the reset of the end ends before that of the node (negative: after it); without it by chance, 0 to 90 either way
//   share=                       k_share of the controller until a register is written      +pin_rate=, +preset= go to the device models
#pragma once
#include <memory>
#include "Vtb_mem.h"
#include "world.h"

struct Rtl {
    Pins &p;
    VerilatedContext ctx;
    std::unique_ptr<Vtb_mem> d;
    Rnd r;
    Clock cn, ce;
    u64 t = 0;
    bool near = false;
    i64 ahead_e = 0; bool fixed = false;
    u64 viol = 0;
    double kpair0 = 0, rpair0 = 0, wpair0 = 0, cyc0 = 0;
    std::vector<std::string> args;
    Rtl(Pins &pins, u64 seed, Shape z, const Opt &o, World &) : p(pins), r(seed ^ 0xC10C) {
        args = {"mem"};
        for (const char *n : {"pin_rate", "preset", "easy_busy", "easy_rate"}) if (!o.str(n, "").empty()) args.push_back("+" + std::string(n) + "=" + o.str(n, ""));
        std::vector<const char *> v;
        for (auto &a : args) v.push_back(a.c_str());
        ctx.commandArgs(int(v.size()), v.data());
        ctx.randReset(2);
        ctx.randSeed(int(seed & 0x7FFFFFFF) + 1);
        srand48(long(seed));
        d = std::make_unique<Vtb_mem>(&ctx);
#ifdef NEAR_FORM
        near = true;
#endif
        cn.period = o.num("period", 1000); ce.period = o.num("period_e", cn.period);
        cn.jitter = ce.jitter = near ? int(o.i("jitter", 15)) : 0;
        ce.hi = ce.period; ce.lo = 0; ce.rate = o.num("drift", .2); ce.free = true;
        fixed = !o.str("ahead_e", "").empty(); ahead_e = o.i("ahead_e", 0);
        d->x = u8(z.px); d->y = u8(z.py); d->die = z.die;
        d->c_share = u8(o.i("share", 0));
        d->clk = d->clk_e = 0; d->rst_n = d->rst_e_ni = 1;              // the resets fall once, from a state of random registers; what the assertions say before that does not count
        d->mo_valid = d->so_valid = d->hw_valid = d->hr_valid = 0; d->mi_ready = d->si_ready = 0;
        d->eval();
        d->rst_n = d->rst_e_ni = 0;
        d->eval();
        stops = 0;
    }
    static_assert(sizeof(Vtb_mem::mi_d) <= sizeof(Pins::mi_d) && sizeof(Vtb_mem::si_d) <= sizeof(Pins::si_d) && sizeof(Vtb_mem::hd_data) == size_t(WB));
    void look() {                                                       // outputs as they stand before an edge
        p.mi_v = d->mi_valid; p.si_v = d->si_valid;
        if (p.mi_v) memcpy(p.mi_d, lane(d->mi_d), sizeof(d->mi_d));
        if (p.si_v) memcpy(p.si_d, lane(d->si_d), sizeof(d->si_d));
    }
    void look_ring() {
        p.hw_r = d->hw_ready; p.hr_r = d->hr_ready; p.hd_v = d->hd_valid;
        if (p.hd_v) memcpy(p.hd_d, lane(d->hd_data), WB);
    }
    void set() {
        d->mo_valid = p.mo_v; d->so_valid = p.so_v; d->mi_ready = p.mi_r; d->si_ready = p.si_r;
        if (p.mo_v) memcpy(lane(d->mo_d), p.mo_d, sizeof(d->mo_d));
        if (p.so_v) memcpy(lane(d->so_d), p.so_d, sizeof(d->so_d));
    }
    void set_ring() {
        d->hw_valid = p.hw_v; d->hr_valid = p.hr_v; d->hw_addr = p.hw_a; d->hr_addr = p.hr_a;
        if (p.hw_v) memcpy(lane(d->hw_data), p.hw_d, WB);
    }
    void start() {
        t = 10000;
        cn.start(r, double(t)); ce.start(r, double(t) + r.below(u32(ce.period)));
        World *none = nullptr;
        for (int i = 0; i < 30; i++) step(none);
        // the resets end at any time, not together, and either side may be the first
        bool node_first = r.below(2);
        int apart = int(r.below(r.below(2) ? 12 : 90));
        if (fixed) { node_first = ahead_e < 0; apart = 2 * int(std::abs(ahead_e)); }      // a step is an edge of one of the clocks or of both
        if (node_first) { reset_next = true; while (reset_next) step(none); }
        else { d->rst_e_ni = 1; d->eval(); }
        for (int i = 0; i < apart; i++) step(none);
        if (node_first) { d->rst_e_ni = 1; d->eval(); }
        else { reset_next = true; while (reset_next) step(none); }
    }
    bool reset_next = false;
    // one edge of one of the clocks; true: it was a rising one of the node
    bool step(World *w) {
        const bool e = near && ce.next() < cn.next();
        Clock &k = e ? ce : cn;
        t = std::max(t, k.next());
        ctx.time(t);
        const bool rise = !k.level;
        d->eval();                                                      // late bits of the crossings may have changed
        if (rise && w) {
            if (e) { look_ring(); w->sample_ring(t); }
            else { look(); if (!near) { look_ring(); w->sample_ring(t); } w->sample(t); }
        }
        if (e) d->clk_e = rise; else { d->clk = rise; if (!near) d->clk_e = rise; }
        d->eval();
        k.turn();
        if (rise) {
            if (!e && reset_next) { d->rst_n = 1; reset_next = false; }
            if (w) { if (e) { w->drive_ring(); set_ring(); } else { w->drive(); set(); if (!near) { w->drive_ring(); set_ring(); } } }
            d->eval();
        }
        return rise && !e;
    }
    void cycle(World &w) { while (!step(&w)) {} if (d->n_viol && !viol) { viol = d->n_viol; w.fault("hbm", "the timing checker of the device model has found " + std::to_string(viol) + " broken rules"); } if (d->n_pin && !pins) { pins = true; w.fault("hbm", "clash on shared pins"); } }
    bool pins = false;
    // hold, settings, error bits, ADD on an error
    template <class R, class W, class S> void registers(World &w, R rd, W wr, S settle) {
        Load keep = w.l;
        auto same = [&](const char *when) { for (int i = 0; i < 6; i++) if (d->cfg_now[size_t(i)] != d->cfg_first[size_t(i)]) { char s[120]; snprintf(s, sizeof s, "%s: word %d of the settings at hbm_ctrl is %08X, wanted %08X", when, i, d->cfg_now[size_t(i)], d->cfg_first[size_t(i)]); w.fault("settings", s); } };
        same("after the reset");
        for (u32 i = 0; i < 6; i++) rd(REG_NODE + 4 * i, d->cfg_first[i]);
        for (u32 i = 0; i < 10; i++) { rd(REG_ROUTER + 4 * i, 0xC0DE0000 + i); rd(REG_ROUTER + 0x40 + 4 * i, 0xB10C0000 + i); }
        // a new k_share: nothing changes before +0x200 is written; then all six words go
        const u32 w0 = d->cfg_first[0], w1 = d->cfg_first[1];
        wr(REG_NODE + 4, w1 ^ 1); rd(REG_NODE + 4, w1 ^ 1); settle(300); same("before +0x200 is written"); wr(REG_NODE + 4, w1);
        const u32 share = 77, n0 = (w0 & ~(255u << 1)) | share << 1;
        wr(REG_NODE, n0); settle(300);
        if (d->cfg_now[0] != n0 || d->cfg_now[1] != w1) w.fault("settings", "k_share has not reached hbm_ctrl");
        rd(REG_NODE, n0);
        // one byte with strobes, then back to the first values
        wr(REG_NODE, 0xFFFFFFFF, 0); wr(REG_NODE, w0 & 0xFFFF, 3); wr(REG_NODE, w0, 12); settle(300); same("after the way back");
        // k_share alone, the waiting time beside the ring alone: nothing else changes
        wr(REG_NODE + 0x18, 201); settle(300);
        if (d->cfg_now[0] != ((w0 & ~(255u << 1)) | 201u << 1)) w.fault("settings", "+0x218 has not changed k_share alone");
        rd(REG_NODE + 0x18, 201); rd(REG_NODE, (w0 & ~(255u << 1)) | 201u << 1);
        wr(REG_NODE + 0x18, w0 >> 1 & 255); settle(300); same("after k_share by +0x218");
        wr(REG_NODE + 0x1C, 5); settle(300); rd(REG_NODE + 0x1C, 5); same("after the waiting time"); wr(REG_NODE + 0x1C, 0); settle(300); rd(REG_NODE + 0x1C, 0);
        for (u32 i = 0; i < 6; i++) rd(REG_NODE + 4 * i, d->cfg_first[i]);
        // hold: nothing leaves, nothing is stored
        for (int k = 1; k < 3; k++) {
            wr(REG_HOLD, u32(k)); rd(REG_HOLD, u32(k));
            w.l = keep; w.l.near_rd = 0; w.l.reads = k == 1; w.l.writes = k == 2; w.l.hwq = k == 2 ? .3 : 0; w.l.rw = w.l.rr = 0;
            const u64 a0 = w.n.acks, w0_ = w.n.words + w.n.hrd;
            for (int c = 0; c < 1500; c++) cycle(w);
            w.l.reads = w.l.writes = false;
            for (int c = 0; c < 3000; c++) cycle(w);
            if (w.n.acks != a0 || w.n.words + w.n.hrd != w0_) w.fault("hold", k == 1 ? "answers while requests are held" : "ACKs while writes are held");
            if (!(k == 1 ? w.open_now : w.w_open_now)) w.fault("hold", "the test did nothing");
            w.last_move = w.cyc;
            w.regs.push_back({true, REG_HOLD, 0, 15, 0}); settle(100);
        }
        if (d->err) w.fault("err", "error bit without an error");
        // errors, each with its bit, its ADD and the way to clear it
        w.add_x = 3; w.add_y = 9; w.add_c = 41;
        wr(REG_ERR_ADD, u32(w.add_y) << 12 | u32(w.add_x) << 8 | u32(w.add_c)); rd(REG_ERR_ADD, u32(w.add_y) << 12 | u32(w.add_x) << 8 | u32(w.add_c));
        u32 all = 0;
        for (int bit : {0, 1, 3}) {
            const u64 n0_ = w.n.adds;
            w.wrong.push_back(bit); settle(40);
            all |= 1u << bit;
            rd(REG_ERRORS, all);
            if (w.n.adds != n0_ + 1) w.fault("add", "an error without its ADD, or with two");
            if (!d->err) w.fault("err", "error bit without the wire err");
            w.wrong.push_back(bit); settle(40);                          // the same again: the bit stands already
            if (w.n.adds != n0_ + 1) w.fault("add", "an ADD for a bit that stands already");
        }
        wr(REG_ERRORS, 2); rd(REG_ERRORS, all & ~2u); wr(REG_ERRORS, all); rd(REG_ERRORS, 0);
        settle(10);
        w.l = keep;
    }
    void end(World &w) { if (d->err) w.fault("err", "the port says that something is wrong with the traffic"); }
    void report(Json &j) {
        j.n("near", near).n("k_pairs", d->s_kpair).n("r_pairs", d->s_rpair).n("w_pairs", d->s_wpair).n("pairs_half", d->s_half).n("turns", d->s_turn).n("period_e", ce.period).n("room_max", d->s_room);
    }
    ~Rtl() { d->final(); }
};
