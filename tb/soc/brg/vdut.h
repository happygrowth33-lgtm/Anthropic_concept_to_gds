// tb_brg.sv as a Dut.
#pragma once
#include "dut.h"
#include "Vtb_brg.h"
struct VDut : Dut {
    std::unique_ptr<VerilatedContext> ctx{new VerilatedContext};
    std::unique_ptr<Vtb_brg> top;
    VDut(int argc, char **argv, const Opt &o) {
        ctx->commandArgs(argc, argv);
        ctx->randSeed(int(o.i("seed", 1)) & 0x7fffffff); ctx->randReset(2);
        top.reset(new Vtb_brg(ctx.get()));
        top->clk = 0; top->rst_n = 3;                                   // a falling edge of the reset comes first
        top->cfg_lat = CData(o.i("lat", 8)); top->cfg_trdy_pm = SData(o.i("trdy", 0));
        top->cfg_err = IData(o.num("err", 0) * 0x1p32); top->cfg_sb_lose = IData(o.num("sb_lose", 0) * 0x1p32); top->cfg_sb_err = IData(o.num("sb_err", 0) * 0x1p32);
        for (int d = 0; d < 2; d++) {
            for (int i = 0; i < 3; i++) { mo_d[d][i] = lane(top->mo_d) + (d * 3 + i) * 67; mi_d[d][i] = lane(top->mi_d) + (d * 3 + i) * 67; }
            so_d[d] = lane(top->so_d) + d * 20; si_d[d] = lane(top->si_d) + d * 20; lost_d[d] = lane(top->lost_d) + d * 3;
            rst_n[d] = true;
        }
        settle();
    }
    ~VDut() override { top->final(); }
    void settle() override {
        u32 r = 0, mv = 0, sv = 0, mr = 0, sr = 0;
        for (int d = 0; d < 2; d++) {
            r |= u32(rst_n[d]) << d; sv |= u32(so_v[d]) << d; sr |= u32(si_r[d]) << d;
            for (int i = 0; i < 3; i++) { mv |= u32(mo_v[d][i]) << (3 * d + i); mr |= u32(mi_r[d][i]) << (3 * d + i); }
        }
        top->rst_n = CData(r); top->mo_valid = CData(mv); top->so_valid = CData(sv); top->mi_ready = CData(mr); top->si_ready = CData(sr);
        top->do_linkerror = CData(u32(linkerror[0]) | u32(linkerror[1]) << 1); top->do_retrain = CData(u32(retrain[0]) | u32(retrain[1]) << 1);
        top->eval(); pull();
    }
    void clock(int k, bool level, u64 t) override {
        ctx->time(t);
        top->clk = CData((top->clk & ~(1u << k)) | u32(level) << k);
        top->eval(); pull();
    }
    void pull() {
        for (int d = 0; d < 2; d++) {
            for (int i = 0; i < 3; i++) { mo_r[d][i] = top->mo_ready >> (3 * d + i) & 1; mi_v[d][i] = top->mi_valid >> (3 * d + i) & 1; }
            so_r[d] = top->so_ready >> d & 1; si_v[d] = top->si_valid >> d & 1; lost_v[d] = top->lost_valid >> d & 1; err[d] = top->err >> d & 1; up[d] = top->link_up >> (2 * d) & 3;
        }
    }
    void note(Json &j) override {
        const u32 *r = lane(top->n_replays), *c = lane(top->n_crc);
        j.n("replays", double(r[0]) + r[1] + r[2] + r[3]).n("crc", double(c[0]) + c[1] + c[2] + c[3]).n("slips", double(top->slips));
    }
};
