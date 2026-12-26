// The RTL behind Pins: two clocks, whose phases drift against each other (near form), or one (far form).
//   period=1000 period_e=1000    ps; drift=0.2 ps per cycle that the edges of the end move, jitter=15 ps on every edge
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
    u64 viol = 0;
    double kpair0 = 0, rpair0 = 0, wpair0 = 0, cyc0 = 0;
    std::vector<std::string> args;
    Rtl(Pins &pins, u64 seed, Shape z, const Opt &o, World &) : p(pins), r(seed ^ 0xC10C) {
        args = {"mem"};
        for (const char *n : {"pin_rate", "preset"}) if (!o.str(n, "").empty()) args.push_back("+" + std::string(n) + "=" + o.str(n, ""));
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
        d->x = u8(z.px); d->y = u8(z.py); d->die = z.die;
        d->c_share = u8(o.i("share", 0));
        d->clk = d->clk_e = 0; d->rst_n = d->rst_e_ni = 0;
        d->mo_valid = d->so_valid = d->hw_valid = d->hr_valid = 0; d->mi_ready = d->si_ready = 0;
        d->eval();
    }
    static void copy(u32 *to, const u32 *from, int n) { memcpy(to, from, size_t(n) * 4); }
    void look() {                                                       // outputs as they stand before an edge
        p.mi_v = d->mi_valid; p.si_v = d->si_valid;
        if (p.mi_v) copy(p.mi_d, lane(d->mi_d), MWW);
        if (p.si_v) copy(p.si_d, lane(d->si_d), SWW);
    }
    void look_ring() {
        p.hw_r = d->hw_ready; p.hr_r = d->hr_ready; p.hd_v = d->hd_valid;
        if (p.hd_v) memcpy(p.hd_d, lane(d->hd_data), WB);
    }
    void set() {
        d->mo_valid = p.mo_v; d->so_valid = p.so_v; d->mi_ready = p.mi_r; d->si_ready = p.si_r;
        if (p.mo_v) copy(lane(d->mo_d), p.mo_d, MWW);
        if (p.so_v) copy(lane(d->so_d), p.so_d, SWW);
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
        // the resets end at any time, not together
        d->rst_e_ni = 1; d->eval();
        for (int i = 0; i < int(r.below(12)); i++) step(none);
        reset_next = true;
        while (reset_next) step(none);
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
    void end(World &w) { if (d->err) w.fault("err", "the port says that something is wrong with the traffic"); }
    void report(Json &j) {
        j.n("near", near).n("k_pairs", d->s_kpair).n("r_pairs", d->s_rpair).n("w_pairs", d->s_wpair).n("pairs_half", d->s_half).n("turns", d->s_turn).n("period_e", ce.period);
    }
    ~Rtl() { d->final(); }
};
