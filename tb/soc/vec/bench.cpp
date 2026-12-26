// bench.cpp: a vector tile (the RTL, or with -DSTANDIN the model of standin.h) in the world of env.h. One clock. Inputs change after the edge, outputs are looked at before the next one.
//   bench dir=<folder with scene.bin> [name=value ...]     writes mi.bin, si.bin, so.bin, mo.bin (what crossed the socket, with the cycle), mem.bin (words that were stored) and one line RESULT {...}
#include "env.h"
#ifdef STANDIN
#include "standin.h"
struct Dut {
    Standin m; Pins &p;
    Dut(const Opt &o, Env &e) : m(o, e.z), p(e.p) {}
    void eval() {}                                                      // all outputs of the stand-in are registers
    void edge() { m.step(p); }
    bool stopped() const { return false; }
    void extra() const { printf("standin errors %x\n", m.errs); }
};
#else
#include "Vtop.h"
#include "verilated.h"
inline int stops = 0;
void vl_stop(const char *file, int line, const char *) VL_MT_UNSAFE { if (stops++ < 5) printf("ASSERTION %s:%d\n", file, line); }
#ifdef FAULTS
extern "C" int planted_fault() { static const char *e = getenv("FAULT"); static const int n = e ? atoi(e) : 0; return n; }       // mutate.py: which fault is switched on
#endif
struct Dut {
    VerilatedContext c; Vtop t; Pins &p;
    Dut(const Opt &o, Env &e) : t(&c), p(e.p) {
        c.randReset(2); c.randSeed(int(o.i("seed", 1)) + 1); c.fatalOnError(false);
        t.x = u8(e.z.x); t.y = u8(e.z.y); t.die = u8(e.z.die); t.rst_n = 0; t.clk = 0; t.eval();
    }
    void eval() {
        t.rst_n = p.rst_n; t.mo_valid = p.mo_v; t.so_valid = p.so_v; t.mi_ready = p.mi_r; t.si_ready = p.si_r;
        for (int i = 0; i < MWORDS; i++) t.mo_d[i] = p.mo[i];
        for (int i = 0; i < SWORDS; i++) t.so_d[i] = p.so[i];
        t.mo_d[MWORDS - 1] &= (1u << (MB % 32)) - 1; t.so_d[SWORDS - 1] &= (1u << (SB % 32)) - 1;
        t.clk = 0; t.eval();
        p.mi_v = t.mi_valid; p.si_v = t.si_valid;
        for (int i = 0; i < MWORDS; i++) p.mi[i] = t.mi_d[i];
        for (int i = 0; i < SWORDS; i++) p.si[i] = t.si_d[i];
    }
    void edge() { t.clk = 1; t.eval(); c.timeInc(1); }
    bool stopped() const { return stops > 0; }
    void extra() const {}
};
#endif

int main(int argc, char **argv) {
    Opt o(argc, argv);
    static Env e(o);
    static Dut d(o, e);
    while (!e.done()) {
        e.before();
        d.eval();
        e.after();
        d.edge();
#ifndef STANDIN
        if (d.stopped() && !e.faults.count("assertion")) e.bad("assertion", "%d assertions of the RTL failed", stops);
#endif
    }
    d.extra();
    return e.finish();
}
