// One memory port and the world around it: random traffic of all kinds, everything that comes out is compared with ref.h.
//   seed=1 cycles=20000 mode=random      all kinds at once; mode=r23: writes and reads that follow their ACK at once, few words, long queues; mode=race: the same with short queues beside a full ring;
//                                        mode=flood: every queue at its limit;
//                                        mode=conv: every scale with every code, both conversions; mode=quiet: one request at a time; mode=quarters: single quarters of few words
//   fault=n                              stand-in only: a planted fault
// Any number of world.h's Load by name: req= hwr= hwq= pool= group= conv= opr= single= over= near= dmin= dmax= mi_r= si_r= stall= ahead= rate= full= seq= hrd= reads= writes= rw= rr= rpool=
//   cycles= limit= (cycles without any progress that count as stuck) ackmax= (cycles until the ACK of a whole word, 0: any) show= (messages) px= py= die= wr=
#include <chrono>
#include "world.h"
#ifdef STAND
#include "stand.h"
#else
#include "rtl.h"
#endif

static void modes(const std::string &m, Load &l) {
    if (m == "random") { l.rw = .1; l.rr = .1; l.rpool = .3; }
    else if (m == "r23") { l.pool = 4; l.near_rd = 1; l.hwr = .5; l.hwq = .4; l.single = .1; l.over = .1; l.group = .15; l.conv = .3; l.dmax = 6; l.ahead = 1; l.mi_r = 1; l.si_r = 1; l.rw = .1; l.rr = .05; l.rpool = .8; }
    else if (m == "race") { l.pool = 3; l.near_rd = 1; l.dmin = 1; l.dmax = 3; l.rate = .004; l.hwr = .03; l.hwq = .08; l.single = .1; l.over = .1; l.group = .03; l.conv = .3; l.ahead = 1; l.mi_r = l.si_r = 1; l.junk = 0; l.rw = .755; l.rpool = .01; }
    else if (m == "flood") { l.hwr = 1; l.hwq = .5; l.ahead = 6; l.pool = 400; l.mi_r = .6; l.si_r = .5; l.stall = 300; l.near_rd = 0; l.group = .1; }
    else if (m == "conv") { l.writes = false; l.conv = 1; l.group = 0; l.near_rd = 0; l.pool = 60; l.opr = .2; }
    else if (m == "regs") { l.pool = 8; }
    else if (m == "quarters") { l.pool = 2; l.single = 1; l.hwq = 1; l.hwr = .1; l.near_rd = 1; l.over = .5; l.conv = 0; l.req = .5; }
    else if (m == "quiet") { l.ahead = 1; l.rate = .002; l.hwr = l.hwq = .002; l.junk = 0; l.mi_r = l.si_r = 1; }
    else if (m == "read") { l.writes = false; l.conv = 0; l.group = 0; l.near_rd = 0; l.pool = 1 << 20; l.full = true; l.opr = 0; l.mi_r = l.si_r = 1; l.junk = 0; l.hrd = false; }
    else { printf("no such mode\n"); exit(2); }
}

int main(int argc, char **argv) {
    const Opt o(argc, argv);
    const u64 seed = u64(o.i("seed", 1));
    const std::string mode = o.str("mode", "random");
    if (mode == "table") { for (int c = 1; c < 3; c++) for (int i = 0; i < 256; i++) { printf("%d:%02X:", c, i); for (int k = 0; k < 16; k++) printf("%02X", CONV.tab[c][i][k]); printf("\n"); } return 0; }
    Shape z;
    z.px = int(o.i("px", 1 + i64(seed % 8))); z.py = int(o.i("py", std::array<int, 4>{0, 5, 7, 12}[seed / 8 % 4])); z.die = o.i("die", seed & 1);
    Pins p;
    World w(seed, p, z);
    w.bad.show = int(o.i("show", 10));
    w.d14 = o.i("d14", 1);
    modes(mode, w.l);
    Load &l = w.l;
    l.req = o.num("req", l.req); l.hwr = o.num("hwr", l.hwr); l.hwq = o.num("hwq", l.hwq); l.pool = int(o.i("pool", l.pool)); l.group = o.num("group", l.group); l.conv = o.num("conv", l.conv); l.opr = o.num("opr", l.opr);
    l.single = o.num("single", l.single); l.near_rd = o.num("near", l.near_rd); l.dmin = int(o.i("dmin", l.dmin)); l.dmax = std::max(l.dmin, int(o.i("dmax", l.dmax))); l.mi_r = o.num("mi_r", l.mi_r); l.si_r = o.num("si_r", l.si_r);
    l.stall = int(o.i("stall", l.stall)); l.ahead = int(o.i("ahead", l.ahead)); l.rate = o.num("rate", l.rate); l.full = o.i("full", l.full); l.seq = o.i("seq", l.seq); l.junk = o.num("junk", l.junk);
    l.chain = o.num("chain", l.chain); l.gi = int(o.i("gi", l.gi)); l.rw = o.num("rw", l.rw); l.rr = o.num("rr", l.rr); l.rpool = o.num("rpool", l.rpool); l.over = o.num("over", l.over);
    w.ack_limit = u64(o.i("ackmax", 0));
    l.reads = o.i("reads", l.reads); l.writes = o.i("writes", l.writes); l.hrd = o.i("hrd", l.hrd);
#ifdef STAND
    Stand d(p, seed, z);
    d.fault = int(o.i("fault", 0));
#else
    Rtl d(p, seed, z, o, w);
#endif
    const auto t0 = std::chrono::steady_clock::now();
    const u64 cycles = u64(o.i("cycles", 20000)), quiet = u64(o.i("limit", 30000));
    u64 stop = 0, words_run = 0, sweep_at = 0, cyc_run = 0;
    bool stuck = false;
    d.start();
    const std::string first_regs = o.str("wr", "");                     // registers written before the traffic: wr=218:33,21C:4 (offset and value, hexadecimal)
    for (const char *s = first_regs.c_str(); *s;) {
        char *e; const u32 a = u32(strtoul(s, &e, 16)), v = u32(strtoul(e + (*e == ':'), &e, 16));
        w.regs.push_back({true, a, v, 15, 0}); s = e + (*e == ',');
    }
    // three parts: traffic, let it run dry, read every word that was touched once more
    for (int part = 0; part < 3 && !stuck; part++) {
        if (part == 0) stop = w.cyc + cycles;
        if (part == 1) { cyc_run = w.cyc; words_run = w.n.words; l.reads = l.writes = false; l.near_rd = 0; l.rate = 0; l.rw = l.rr = 0; w.last_move = w.cyc; }
        std::vector<u32> sweep;
        if (part == 2) {
            std::map<u32, bool> bl;
            for (auto &m : w.mem.m) if (m.second.q[0].v.back().sent || m.second.q[1].v.back().sent || m.second.q[2].v.back().sent || m.second.q[3].v.back().sent) bl[m.first >> 4] = true;
            for (auto &b : bl) sweep.push_back(b.first);
            if (sweep.size() > 4000) sweep.resize(4000);
            l.mi_r = l.si_r = 1; l.stall = 0; w.last_move = w.cyc;
        }
        size_t at = 0;
        while (part == 0 ? w.cyc < stop : !w.idle() || at < sweep.size()) {
            if (part == 2) for (int k = 0; k < 2 && at < sweep.size(); k++) {
                const int i = int(w.r.below(u32(2 * z.rows * z.cols)));
                if (!w.a[size_t(i)].todo.empty()) continue;
                l.full = true; l.conv = 0; l.opr = 0;
                FieldP f = w.shape_field(i, sweep[at], -1);
                if (w.room(i, *f)) { w.give(i, f); at++; w.n.fresh++; }
            }
            d.cycle(w);
            if (w.cyc - w.last_move > quiet && !w.idle()) { stuck = true; break; }
            if (w.bad.sum() > 200) { stuck = true; break; }
        }
        if (part == 1) sweep_at = w.cyc;
    }
#ifndef STAND
    // the counters of the port against those of the bench; then, in mode=regs, everything else that the registers do
    auto settle = [&](u64 n) { for (u64 k = 0; k < n || !w.idle(); k++) { d.cycle(w); if (k > n + 20000) { w.fault("stuck", "registers do not answer"); return; } } };
    auto rd = [&](u32 off, u32 want, u32 mask = ~0u) { w.regs.push_back({false, off, want, 15, mask}); settle(3); return w.reg_value; };
    auto wr = [&](u32 off, u32 data, u32 strobe = 15) { w.regs.push_back({true, off, data, strobe, 0}); settle(3); };
    if (!stuck) {
        settle(100);
        const u32 whole = u32(o.i("whole", 1));
        rd(REG_ID, 0x4D454D01); rd(REG_ERRORS, 0);
        rd(REG_PERF + 4, u32(w.n.fields)); rd(REG_PERF + 8, u32(w.n.blocks + w.n.single)); rd(REG_PERF + 12, u32(w.n.named + w.n.single));
        rd(REG_PERF + 16, u32(whole ? 16 * (w.n.blocks + w.n.single) : w.n.needed + w.n.single));
        rd(REG_PERF + 20, u32(w.n.words)); rd(REG_PERF + 24, u32(w.n.hrd)); rd(REG_PERF + 28, u32(w.n.acks)); rd(REG_PERF + 32, u32(w.n.single));
    }
    if (mode == "regs" && !stuck) d.registers(w, rd, wr, settle);
#endif
    d.end(w);
    if (stuck && w.bad.sum() <= 200) {
        u64 waiting = 0;
        for (auto &s : w.a) waiting += s.want.size();
        char s[200];
        snprintf(s, sizeof s, "nothing has moved for %llu cycles: %d fields open, %d writes without ACK, %llu answer words missing, %d groups open", (unsigned long long)quiet, w.open_now, w.w_open_now, (unsigned long long)waiting, w.groups_open);
        w.fault("stuck", s);
    }
    auto seen = [&](int c) { size_t k = 0; for (bool b : w.seen[size_t(c)]) k += b; return double(k); };
    if (mode == "conv" && (seen(1) < 4096 || seen(2) < 4096)) w.fault("coverage", "not every scale has met every code: more cycles");
    const double cyc = double(cyc_run ? cyc_run : w.cyc);
    Json j;
    j.t("mode", mode).n("seed", double(seed)).n("cycles", cyc).n("faults", double(w.bad.sum() + u64(stops))).t("first", w.bad.first);
    j.n("fields", double(w.n.fields)).n("groups", double(w.n.groups)).n("conv_fields", double(w.n.conv)).n("words", double(w.n.words)).n("hrd", double(w.n.hrd)).n("hwr", double(w.n.hwr)).n("hwq", double(w.n.hwq)).n("single", double(w.n.single)).n("acks", double(w.n.acks));
    j.n("reads_16_after_ack", double(w.n.tight16)).n("reads_64_after_ack", double(w.n.tight64)).n("reads_of_new_words", double(w.n.fresh)).n("open_max", double(w.n.open_max)).n("writes_open_max", double(w.n.w_open_max));
    j.n("words_per_cycle", double(words_run) / cyc).n("lat_mean", w.n.lat_n ? double(w.n.lat / w.n.lat_n) : 0).n("lat_99", World::part_of(w.hist, .99)).n("lat_max", double(w.n.lat_max));
    j.n("ack_mean", w.n.wlat_n ? double(w.n.wlat / w.n.wlat_n) : 0).n("ack_99", World::part_of(w.whist, .99)).n("ack_max", double(w.n.wlat_max)).n("single_ack_mean", w.n.slat_n ? double(w.n.slat / w.n.slat_n) : 0).n("single_ack_max", double(w.n.slat_max)).n("ring_w", double(w.ring_w)).n("ring_r", double(w.ring_r)).n("copies", double(w.ring_far)).n("group64", double(w.n.g64)).n("two_quarters_of_a_word", double(w.n.twins)).n("word_and_quarter", double(w.n.over)).n("pairs1", seen(1)).n("pairs2", seen(2));
    d.report(j);
    j.n("s", std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count());
    j.end();
    (void)sweep_at;
    return w.bad.sum() || stops ? 1 : 0;
}
