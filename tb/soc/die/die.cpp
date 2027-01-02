// die.cpp: clocks, memories, program and log for tb_die.sv. Every node has a clock of its own: same period, any phase, which moves slowly and with jitter.
//   Vtb_die dir=FOLDER fw=FOLDER [name=value ..]      FOLDER as prep.py made it; fw: rom.hex and ctl.hex of sw/ctl/build.py (rom.hex is read from the folder of the run)
//     seed=1          phases, movement, delays, everything that is random
//     move=1760       how far two clocks may move against each other, ps; jitter=20, duty=50
//     tr=2000 lat=100 rate=192 retry=20 stall=100      flash: array time and latency in cycles, bytes per cycle, repeats and pauses per 1000
//     bad=c:page      page (lane + 4 * page of the lane) of channel c cannot be read until the program repeats a step
//     late=N:us       the program stands still that long after N records; late_pc: byte in the RAM where its loop over the records begins (run.py finds it)
//     slow=0          pauses of the stand-ins; plant=NAME at=N     a fault of theirs (nodes.h)
//     vec=FILE        programs of the vector tiles (sw/vec/build.py), put into their RAM; only with the real vector tile
//     hang=20         us without a packet: stop, and say who waits for what
// writes FOLDER/mem.log, sec.log, end0.bin, end1.bin and one line RESULT {..}
#include "nodes.h"
#include <chrono>
#include <memory>
#include "Vtb_die.h"
#include "Vtb_die__Dpi.h"
#include "verilated.h"

static int stops = 0;                                                   // assertions of the RTL that failed
void vl_stop(const char *file, int line, const char *) VL_MT_UNSAFE { if (stops++ < 10) printf("ASSERTION %s:%d\n", file, line); }
// The calls of the Verilog side. Blocks that are translated by themselves have headers of their own, so all of them are named here, too
extern "C" {
void die_see_mem(int, int, int, const svBitVecVal *);
void die_see_sec(int, int, int, const svBitVecVal *);
void die_tick(int, int, svBit, svBit, const svBitVecVal *, svBit, const svBitVecVal *, svBit, svBit, svBit *, svBitVecVal *, svBit *, svBitVecVal *);
int die_cell(int, int, int, svBitVecVal *);
void die_left(int, int, int, const svBitVecVal *);
int die_page(int, int, svBitVecVal *);
long long die_vec_word(int);
int planted_fault();
}
#ifdef FAULTS
int planted_fault() { static const char *e = getenv("FAULT"); static const int n = e ? atoi(e) : 0; return n; }
#endif

struct Clk {                                                            // ps
    double phase = 0, move = 0, goal = 0, half = 0, rate = .5;
    int jitter = 0, duty = 0;
    bool level = false, run = true;
    u64 n = 0, rise = 0, fall = 0;
    Rng *r = nullptr;
    void plan() {
        if (move < goal) move = std::min(goal, move + rate); else if (move > goal) move = std::max(goal, move - rate);
        if (move == goal) goal = r->one_in(2) ? (r->one_in(2) ? half : -half) : half * (double(r->below(2001)) / 1000 - 1);
        rise = u64(phase + 1000 * double(n) + move + (jitter ? r->range(-jitter, jitter) : 0) + .5);
        fall = rise + 500 + u64(duty ? r->range(0, 2 * duty) : 0) - u64(duty);
        n++;
    }
    u64 next() const { return level ? fall : rise; }
    // goes on after a rest. The rings of the links count the cycles of both sides: the missing ones have to be whole rounds, or the pointers stand elsewhere
    void on(u64 now) { run = true; for (int k = 0; next() <= now || k % 60; k++) { level = false; plan(); } }
};

struct Bench {
    World w;
    Log log;
    std::map<int, std::unique_ptr<Node>> node;
    std::map<int, bool> given[2];
    std::vector<u8> flash, vec;                                         // pages; programs of the vector tiles
    int pages = 0, channels = 0;
    u64 seed = 1;
    int slow = 0;
    u32 records = 0;                                                    // sent by the controller
    bool quiet = true;                                                  // before the end of the reset
    Rng r;
    Node *at(int x, int y) {
        auto &p = node[x + 16 * y];
        if (!p) { p.reset(new Replay(w, x, y, x == 0 ? 2 : y == w.play.vy ? 1 : 0, seed)); p->slow = slow; }
        return p.get();
    }
} *B;

static void see(int x, int y, int out, int plane, const u32 *d) {
    if (B->quiet) return;
    B->log.add(B->w.now, x, y, out, plane, d);
    if (plane && !out && !x && y == B->w.play.cy && get(d, 576 + 54, 4) == REC) B->records++;
}
void die_see_mem(int x, int y, int out, const svBitVecVal *d) { see(x, y, out, 0, d); }
void die_see_sec(int x, int y, int out, const svBitVecVal *d) { see(x, y, out, 1, d); }
void die_tick(int x, int y, svBit, svBit mo_v, const svBitVecVal *mo_d, svBit so_v, const svBitVecVal *so_d, svBit mi_gone, svBit si_gone, svBit *mi_v, svBitVecVal *mi_d, svBit *si_v, svBitVecVal *si_d) {
    Node *n = B->at(x, y);
    const bool gone[2] = {bool(mi_gone), bool(si_gone)}, came[2] = {bool(mo_v), bool(so_v)};
    const svBitVecVal *in[2] = {mo_d, so_d};
    svBit *v[2] = {mi_v, si_v};
    svBitVecVal *d[2] = {mi_d, si_d};
    for (int k = 0; k < 2; k++) if (gone[k]) { n->oq[k].pop_front(); B->given[k][x + 16 * y] = false; }
    for (int k = 0; k < 2; k++) if (came[k]) { Pkt p; p.plane = k; memcpy(p.w, in[k], k ? SECW * 4 : MEMW * 4); n->take(p); }
    n->tick();
    for (int k = 0; k < 2; k++) {
        bool &g = B->given[k][x + 16 * y];
        if (!g && !n->oq[k].empty()) g = B->r.below(8) != 0;            // what stands at the socket stays until it is taken
        *v[k] = g;
        if (g) memcpy(d[k], n->oq[k].front().w, k ? SECW * 4 : MEMW * 4);
        else for (int i = 0; i < (k ? SECW : MEMW); i++) d[k][i] = u32(B->r.next());
        d[k][k ? SECW - 1 : MEMW - 1] &= k ? 0x3FFFFFF : 15;
    }
}
int die_cell(int p, int i, int a, svBitVecVal *d) {
    const auto &b = B->w.bytes[size_t(p)];
    if (size_t(a) * 256 + 256 > b.size()) return 0;
    memcpy(d, &b[size_t(a) * 256 + size_t(i) * 32], 32);
    return 1;
}
void die_left(int p, int i, int a, const svBitVecVal *d) { memcpy(&B->w.bytes[size_t(p)][size_t(a) * 256 + size_t(i) * 32], d, 32); }
int die_page(int c, int a, svBitVecVal *d) {                            // a = {page, lane 2, beat 6}
    const size_t page = size_t(a) >> 8, lane = size_t(a) >> 6 & 3, beat = size_t(a) & 63;
    if (c >= B->channels || page >= size_t(B->pages)) return 0;
    memcpy(d, &B->flash[(((size_t(c) * 4 + lane) * size_t(B->pages) + page) * 64 + beat) * 64], 64);
    return 1;
}

long long die_vec_word(int a) {                                         // the image begins at byte 0x400; rubbish around it
    long long v = (long long)(B->r.next());
    const size_t i = size_t(a) - 0x400;
    if (a >= 0x400 && i < B->vec.size()) memcpy(&v, &B->vec[i], std::min(size_t(8), B->vec.size() - i));
    return v;
}

static std::vector<u8> all(const std::string &name) {
    FILE *f = fopen(name.c_str(), "rb");
    if (!f) { fprintf(stderr, "no file %s\n", name.c_str()); exit(2); }
    fseek(f, 0, SEEK_END);
    std::vector<u8> b(size_t(ftell(f)));
    rewind(f);
    if (fread(b.data(), 1, b.size(), f) != b.size()) exit(2);
    fclose(f);
    return b;
}

int main(int argc, char **argv) {
    setvbuf(stdout, nullptr, _IOLBF, 0);
    std::map<std::string, std::string> o;
    for (int i = 1; i < argc; i++) if (const char *e = strchr(argv[i], '=')) if (argv[i][0] != '+') o[std::string(argv[i], size_t(e - argv[i]))] = e + 1;
    auto num = [&](const char *n, double d) { return o.count(n) ? atof(o[n].c_str()) : d; };
    Bench b;
    B = &b;
    const std::string dir = o["dir"], fw = o["fw"];
    if (!b.w.play.load(dir + "/play.bin")) { fprintf(stderr, "no play.bin in %s\n", dir.c_str()); return 2; }
    b.seed = u64(num("seed", 1));
    b.slow = int(num("slow", 0));
    b.w.plant = o["plant"];
    b.w.plant_at = int(num("at", 0));
    b.w.r.s = b.seed * 77 + 5;
    b.r.s = b.seed * 31 + 7;
    for (int p = 0; p < 2; p++) b.w.bytes.push_back(all(dir + "/port" + std::to_string(p) + ".bin"));
    if (o.count("vec")) b.vec = all(o["vec"]);
    b.flash = all(dir + "/flash.bin");
    const u32 *h = reinterpret_cast<const u32 *>(b.flash.data());
    b.channels = int(h[1]);
    b.pages = int(h[3]);
    b.flash.erase(b.flash.begin(), b.flash.begin() + 16);
    if (b.flash.size() != size_t(b.channels) * 4 * size_t(b.pages) * 4096) { fprintf(stderr, "flash.bin has %zu bytes\n", b.flash.size()); return 2; }
    std::vector<u32> ram;
    { const auto t = all(fw + "/ctl.hex"); const std::string s(t.begin(), t.end()); for (size_t i = 0; i < s.size(); i += 9) ram.push_back(u32(strtoul(s.substr(i, 8).c_str(), nullptr, 16))); }
    if (!b.log.open(dir)) return 2;

    VerilatedContext ctx;
    ctx.commandArgs(argc, argv);
    ctx.randSeed(int(b.r.below(1u << 30)) + 1);
    ctx.randReset(2);
    ctx.timeunit(-12);
    ctx.timeprecision(-12);
    auto m = std::make_unique<Vtb_die>(&ctx, "TOP");
    const int NX = 3, NY = 4, CTL = 9, ENG = 3;                         // number of a clock: 3 y + x
    Clk ck[NX * NY];
    // two clocks may move against each other by `move`; jitter of both edges and the spread at the end of the reset are part of it
    const double move = num("move", 1760), jitter = num("jitter", 20), half = std::max(0.0, (move - 4 * jitter - 60) / 2);
    Rng cr;
    cr.s = b.seed * 7919 + 3;
    u32 level = 0;
    for (int k = 0; k < NX * NY; k++) {
        ck[k].r = &cr;
        ck[k].phase = 3000 + cr.range(0, 999);
        ck[k].half = half;
        ck[k].jitter = int(jitter);
        ck[k].duty = int(num("duty", 50));
        ck[k].rate = num("rate_ps", .5);
        ck[k].run = k != 0 && k != 6;                                   // no node there
        ck[k].plan();
    }
    m->clk = 0;
    m->rst_n = 1;
    m->go_load = m->go_dump = 0;
    m->n_words = u32(b.w.bytes[0].size() / 256);
    m->cfg_tr = SData(num("tr", 2000)); m->cfg_lat = SData(num("lat", 100)); m->cfg_rate = SData(num("rate", 192)); m->cfg_retry_pm = SData(num("retry", 20)); m->cfg_stall_pm = SData(num("stall", 100));
    u64 bad = ~0ull;                                                    // two pages of 24 bits
    if (o.count("bad")) { int c = 0, p = 0; if (sscanf(o["bad"].c_str(), "%d:%d", &c, &p) == 2) bad = (bad & ~(0xFFFFFFull << 24 * c)) | u64(p) << 24 * c; }
    m->cfg_bad_page = bad;
    u32 late_n = NONE, late_was = 0; double late_us = 0;
    if (o.count("late")) { unsigned n = 0; if (sscanf(o["late"].c_str(), "%u:%lf", &n, &late_us) == 2) late_n = n; }
    m->eval();
    svSetScope(svGetScopeFromName("TOP.tb_die"));
    m->go_load = 1;
    m->eval();
    const u32 BOX = 0x1FC00 / 4, NW = 32768;
    enum { MAGIC, VERSION, AUTO, CMD, ARG, STATE = 8, DONE, RESULT, STOP, STEP, GOOD, REPEATED, RECORDS, WAITS, CYC, WORST, LATE, TOKENS, LOST, FAULTS_ = 31, FAULT };
    if (ram.size() > BOX) { fprintf(stderr, "the program has %zu words\n", ram.size()); return 2; }
    for (u32 i = 0; i < NW; i++) ram_put(int(i), int(i < ram.size() ? ram[i] : u32(b.r.next())));
    ram_put(int(BOX + AUTO), 0x4F545541); ram_put(int(BOX + CMD), 3); ram_put(int(BOX + ARG), 1);           // the flash first
    auto box = [&](int i) { svSetScope(svGetScopeFromName("TOP.tb_die")); return u32(ram_get(int(BOX) + i)); };

    // phases of the run: 0 reset, 1 only the controller and the engine's node run (the program starts, 60,000 cycles), 2 all run
    int st = 0;
    u64 now = 0, evals = 0, held = 0, late_to = 0, play_at = 0, t_poll = 0, end_at = 0, last_step = 0;
    u32 step_seen = 0;
    const u64 hang = u64(num("hang", 20) * 1e6), limit = u64(num("limit", 5000) * 1e6);
    std::string why;
    const auto t0 = std::chrono::steady_clock::now();
    m->rst_n = 0;
    m->eval();
    stops = 0;
    while (why.empty()) {
        now = ~0ull;
        for (auto &c : ck) if (c.run) now = std::min(now, c.next());
        ctx.time(now);
        b.w.now = now;
        u32 was = level;
        for (int k = 0; k < NX * NY; k++) if (ck[k].run && ck[k].next() == now) { level ^= 1u << k; ck[k].level = !ck[k].level; if (!ck[k].level) ck[k].plan(); }
        if (level == was) continue;
        m->clk = SData(level);
        m->eval();
        evals++;
        if (st == 0) {
            if (!m->rst_n && now > 30000) { m->rst_n = 1; m->eval(); stops = 0; b.quiet = false; }
            if (m->rst_n && now > 400000) {                             // the links have found each other
                st = 1;
                for (int k = 3; k < NX * NY; k++) if (k != CTL && k != ENG) held |= 1ull << k;
            }
        }
        if (st == 1 && now > 40000000) held |= 6;                       // the ports have cleared the counters of their groups, 2^15 cycles
        if (held && st == 1) for (int k = 0; k < NX * NY; k++) if (held >> k & 1 && ck[k].run && !ck[k].level) ck[k].run = false;      // each stops while it is low
        if (now >= t_poll) {
            t_poll = now + 200000;
            if (st == 1 && box(MAGIC) == 0x31584F42 && box(CMD) == 0) {                                     // the program has taken the first command: here is the second one
                for (int k = 0; k < NX * NY; k++) if (held >> k & 1 && !ck[k].run && k != 0 && k != 6) ck[k].on(now);
                held = 0;
                const u32 unit = u32(num("table", 0));
                ram_put(int(BOX + ARG), int(0x80000000u | (unit << 6 & 0x7FFFFFFF))); ram_put(int(BOX + ARG + 1), int(unit >> 25)); ram_put(int(BOX + ARG + 2), b.w.play.steps); ram_put(int(BOX + ARG + 3), 0);
                ram_put(int(BOX + CMD), 1);
                printf("%.3f us: the program runs, it has got the command to play %d steps; %u packets so far\n", double(now) / 1e6, b.w.play.steps, b.log.seq);
                st = 2;
                play_at = now;
                b.log.last = now;
            }
            if (st == 2) {
                const u32 good = box(GOOD);
                if (good != step_seen) { printf("%.3f us: step %u has ended, %.3f us after the one before; %u records sent, %u waits for places\n", double(now) / 1e6, good, double(now - (last_step ? last_step : play_at)) / 1e6, box(RECORDS), box(WAITS)); step_seen = good; last_step = now; }
                if (box(DONE) >= 2 && !end_at) end_at = now;
                if (box(REPEATED) && bad != ~0ull) { bad = ~0ull; m->cfg_bad_page = bad; printf("%.3f us: a step is repeated, the page can be read from now on\n", double(now) / 1e6); }
            }
            if (end_at && now > end_at + 3000000 && now > b.log.last + 1000000) why = "end";
            else if (st == 2 && !end_at && !late_to && now > b.log.last + hang) why = "stop";
            else if (now > limit) why = "too long";
            else if (m->hang) why = "the program does not run any more";
            else if (stops > 20 || b.w.errors > 20) why = "too many errors";
        }
        if (b.records > late_n && !late_to) {                           // a jump to itself at the head of the loop, later the old word again
            const int pc = int(num("late_pc", 0));
            svSetScope(svGetScopeFromName("TOP.tb_die"));
            late_was = u32(ram_get(pc >> 2));
            ram_put(pc >> 2, int(pc & 2 ? (late_was & 0xFFFF) | 0xA0010000u : (late_was & 0xFFFF0000u) | 0xA001));
            late_n = NONE;
            late_to = now + u64(late_us * 1e6);
            printf("%.3f us: the program stands still for %.1f us after %u records\n", double(now) / 1e6, late_us, b.records);
        }
        if (late_to && now >= late_to) { svSetScope(svGetScopeFromName("TOP.tb_die")); ram_put(int(num("late_pc", 0)) >> 2, int(late_was)); late_to = 0; b.log.last = now; }
    }
    b.log.close();
    m->go_dump = 1;
    m->eval();
    for (int p = 0; p < 2; p++) { FILE *f = fopen((dir + "/end" + std::to_string(p) + ".bin").c_str(), "wb"); fwrite(b.w.bytes[size_t(p)].data(), 1, b.w.bytes[size_t(p)].size(), f); fclose(f); }
    const u32 done = box(DONE), result = box(RESULT), faults = box(FAULTS_);
    if (why != "end") {
        printf("STOP (%s) at %.3f us, last packet at %.3f us\n", why.c_str(), double(now) / 1e6, double(b.log.last) / 1e6);
        for (auto &n : b.node) { const std::string s = n.second->waits(); if (!s.empty()) printf("  stand-in (%d,%d): %s\n", n.second->x, n.second->y, s.c_str()); }
        printf("  program: state %u, step %u, %u good, %u records sent, %u waits for places, %u commands done, result %u\n", box(STATE), box(STEP), box(GOOD), box(RECORDS), box(WAITS), done, result);
    }
    for (u32 i = 0; i < std::min(faults, 16u); i++) printf("  fault in the box: what %u, where %08x, value %08x, step %u\n", box(int(FAULT + 4 * i)), box(int(FAULT + 4 * i + 1)), box(int(FAULT + 4 * i + 2)), box(int(FAULT + 4 * i + 3)));
    if (!b.w.plant.empty()) printf("fault %s: %s\n", b.w.plant.c_str(), b.w.struck ? b.w.struck_at.c_str() : "never had its chance");
    const double wall = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    const bool ok = why == "end" && !stops && !b.w.errors && !result && !faults && !m->n_viol && !m->n_pin && !m->n_flash && !m->n_out && !m->err_port && !m->err_tile && !m->hang && box(GOOD) == u32(b.w.play.steps);
    printf("RESULT {\"ok\": %d, \"why\": \"%s\", \"seed\": %llu, \"us\": %.3f, \"play_us\": %.3f, \"packets\": %u, \"records\": %u, \"good\": %u, \"repeated\": %u, \"tokens\": %u, \"lost\": %u, \"result\": %u, \"faults\": %u, "
           "\"assertions\": %d, \"node_errors\": %d, \"hbm_rules\": %u, \"hbm_pins\": %u, \"flash_rules\": %u, \"outside\": %u, \"err_port\": %u, \"err_tile\": %u, \"move\": %.0f, \"evals\": %llu, \"wall_s\": %.1f}\n",
           ok, why.c_str(), (unsigned long long)b.seed, double(now) / 1e6, double((end_at ? end_at : now) - play_at) / 1e6, b.log.seq, b.records, box(GOOD), box(REPEATED), box(TOKENS), box(LOST), result, faults,
           stops, b.w.errors, m->n_viol, m->n_pin, m->n_flash, m->n_out, u32(m->err_port), u32(m->err_tile), move, (unsigned long long)evals, wall);
    m->final();
    return !ok;
}
