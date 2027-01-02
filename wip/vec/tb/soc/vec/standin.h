// standin.h: a behavioural vector tile, written from docs/design/soc.md (5.5, 8, 10) by the owner of the bench. It stands where the RTL will stand: the bench is tried on it, the programs of sw/vec run on it within seconds
// (hart.c of the bench of the controller executes them), and planted mistakes (bug=N) show that the bench turns red. Nothing in it is taken from the RTL.
#pragma once
#include "env.h"
#include "vec_tables.h"                                                 // 1/sqrt, sine, sigmoid, written by build.py from rtl/vec/gen_tables.py
extern "C" {
#include "hart_vec.h"                                                   // struct hart, run(): made by run.py from tb/soc/ctl/hart.c
}

// ------------------------------------------------------------------------------------------------ norm, rotation, rounding: tb/vec/ref.py once more, one vector at a time
struct Norm {
    int e4[127];
    Norm() { for (int c = 0; c < 127; c++) e4[c] = c < 8 ? c : (8 + (c & 7)) << ((c >> 3) - 1); }
    static int nb(u64 v) { return v ? 64 - __builtin_clzll(v) : 0; }
    static i64 nearest(i64 v, int d) { if (d <= 0) return v << std::min(-d, 62); if (d > 62) d = 62; const i64 f = v >> d, rest = v & ((1ll << d) - 1), h = 1ll << (d - 1); return f + (rest > h || (rest == h && (f & 1))); }
    static u64 down(u64 v, int n) { return n > 31 ? 0 : v >> std::min(2 * n, 62); }
    struct N { int s; i64 t; int x; };
    void turn(u64 pos, const u64 *freq, int *co, int *si) const {
        auto wave = [](int z) { return (SINE_T[z >> 8][0] * 256 + 128 + SINE_T[z >> 8][1] * (z & 255)) >> 8; };
        for (int i = 0; i < 32; i++) {
            const int ph = int((pos * freq[i] & 0xFFFFFFFFFull) >> 20), q = ph >> 14, z = ph & 16383, a = wave(z), b = wave(16383 - z);
            co[i] = q == 0 ? b : q == 1 ? -a : q == 2 ? -b : a;
            si[i] = q == 0 ? a : q == 1 ? b : q == 2 ? -a : -b;
        }
    }
    void run(const u16 *in, int n, int exp, const u16 *gain, int de, int dm, const int *co, const int *si, u8 *y8, u8 *y4) const { // gain = 0: plain
        std::vector<int> e(size_t(n), 0); std::vector<i64> m(size_t(n), 0); std::vector<N> v(static_cast<size_t>(n));
        for (int i = 0; i < n; i++) { const int c = in[i]; e[size_t(i)] = c >> 7 & 255 ? (c >> 7 & 255) + exp : 0; m[size_t(i)] = c >> 7 & 255 ? (c & 127) << 4 | 2048 : 0; v[size_t(i)].s = c >> 15; }
        i64 r = 0; int h = 0, ea = 138;
        if (gain) {
            u64 a = u64(dm) << 16; ea = de;
            for (int b = 0; b < n; b += 8) {
                const int big = *std::max_element(e.begin() + b, e.begin() + b + 8);
                u64 s = 0; for (int i = b; i < b + 8; i++) s += down(u64(m[size_t(i)] * m[size_t(i)]), big - e[size_t(i)]);
                const int nw = std::max(ea, big);
                a = down(a, nw - ea) + down(s, nw - big); ea = nw;
            }
            const int pos = std::max(nb(a) - 1, 0); const u64 top = pos >= 15 ? a >> (pos - 15) : a << (15 - pos);
            const int *t = RSQRT_T[pos & 1][top >> 10 & 31];
            r = a ? (i64(t[0]) * 1024 + 512 - i64(t[1]) * i64(top & 1023)) >> 10 : 0; h = pos >> 1;
        }
        for (int i = 0; i < n; i++) {
            N &w = v[size_t(i)]; const int g = gain ? gain[i] : 0x3C00, ge = g >> 10 & 31;
            w.t = gain ? (m[size_t(i)] * r + 2048) >> 12 : m[size_t(i)] << 2;
            w.t = ge ? w.t * (1024 + (g & 1023)) : 0;
            w.s ^= g >> 15; w.x = e[size_t(i)] - (gain ? ea + h : 138) + ge - 27;
        }
        if (co) for (int i = 0; i < 64; i += 2) {
            N *w = &v[size_t(i)]; i64 k[2];
            const int top = std::max(w[0].t ? w[0].x + nb(u64(w[0].t)) - 1 : -600, w[1].t ? w[1].x + nb(u64(w[1].t)) - 1 : -600);
            for (int j = 0; j < 2; j++) { const int sh = w[j].x - (top - 12); k[j] = sh >= 0 ? w[j].t << std::min(sh, 30) : w[j].t >> std::min(-sh, 62); if (w[j].s) k[j] = -k[j]; }
            const i64 o[2] = {k[0] * co[i / 2] - k[1] * si[i / 2], k[0] * si[i / 2] + k[1] * co[i / 2]};
            for (int j = 0; j < 2; j++) w[j] = {o[j] < 0, std::abs(o[j]), top - 24};
        }
        for (int i = 0; i < n && y8; i++) {
            const N &w = v[size_t(i)]; const int b = nb(u64(w.t)), k = std::max(b - 4, -9 - w.x);
            const i64 q = nearest(w.t, std::min(k, 62)), u = std::min<i64>(b - 1 + w.x > 8 ? 1 << 20 : q << std::clamp(k + w.x + 9, 0, 20), e4[126]);
            const int c = int(std::lower_bound(e4, e4 + 127, int(u)) - e4);
            y8[i] = u8(c ? c | w.s << 7 : 0);
        }
        for (int i = 0; i + 16 <= n && y4; i += 16) {
            static const int mag[8] = {0, 1, 2, 3, 4, 6, 8, 12};
            i64 p[16], big = 0;
            for (int j = 0; j < 16; j++) {
                const N &w = v[size_t(i + j)]; const int b = nb(u64(w.t)), d = std::max(b - 16, 0);
                const i64 mm = b > 16 ? w.t >> d | ((w.t & ((1ll << d) - 1)) != 0) : w.t << std::max(16 - b, 0);
                const int ee = w.t ? w.x + b - 1 : -512;
                p[j] = !mm ? 0 : ee > 11 ? 1ll << 39 : ee < -12 ? 0 : mm << std::clamp(ee + 12, 0, 23);
                big = std::max(big, p[j]);
            }
            int c = 1; while (c < 126 && (i64(3 * (e4[c] + e4[c + 1])) << 18) <= big) c++;
            const i64 unit = i64(e4[c]) << 18; u64 w72 = 0;
            for (int j = 0; j < 16; j++) {
                int q = 0;
                for (int k = 1; k < 8; k++) { const i64 d = 4 * p[j] - unit * (mag[k - 1] + mag[k]); q += d > 0 || (d == 0 && k % 2 == 0); }
                w72 |= u64(q ? q | v[size_t(i + j)].s << 3 : 0) << 4 * j;
            }
            memcpy(y4 + i / 16 * 9, &w72, 8); y4[i / 16 * 9 + 8] = u8(c);
        }
    }
    // the four best of sigmoid(logit) + bias and their gates (tb/vec/ref.py, route)
    void route(const u16 *lg, const i32 *bias, int n, u32 *out) const {
        std::vector<std::array<i64, 4>> k;                              // sum, number, w, n
        for (int i = 0; i < n; i++) {
            const int c = lg[i], e = c >> 7 & 255, neg = c >> 15; const i64 m = e ? ((c & 127) << 4 | 2048) : 0;
            const int sh = 127 + LOG2E_F - e; i64 v = sh > 62 ? 0 : (m * LOG2E_T) >> std::clamp(sh, 0, 62);
            if (e >= 134) v = (1 << 19) - 1;
            const int a = int(v >> 11); const int *s = SIG_T[std::min(a, SIG_N - 1)][v >> 8 & 7]; const i64 q = (i64(s[0]) * 256 + 128 - i64(s[1]) * (v & 255)) >> 8, d = (q << 11) >> std::min(a, 62);
            k.push_back({(neg ? d : (1 << 24) - d) + 4 * i64(i32(u32(bias[i]) << 8) >> 8), i, neg ? q : 8192 - (d >> 11), neg ? a : 0});
        }
        std::stable_sort(k.begin(), k.end(), [](auto &a, auto &b) { return a[0] > b[0]; });
        k.resize(4); i64 least = k[0][3]; for (auto &a : k) least = std::min(least, a[3]);
        i64 sum = 0; for (auto &a : k) { a[3] -= least; sum += (a[2] << 10) >> std::min<i64>(a[3], 62); }
        for (int i = 0; i < 4; i++) {
            const i64 num = k[size_t(i)][2] << 10, x = k[size_t(i)][3]; u32 g = 0;
            if (num) {
                int e = 0; while (e > -40 && (num << -e) < sum) e--;    // 2^e <= num / sum; the ratio is never above 1
                const i64 a = num << (7 - e), q = a / sum, rest = a % sum;
                if (e - x >= -126) g = u32(((e - x + 126) << 7) + q + (2 * rest > sum || (2 * rest == sum && (q & 1))));
            }
            out[i] = g | u32(k[size_t(i)][1]) << 16 | u32(i) << 27;
        }
    }
};

struct Standin;
inline Standin *hart_owner = nullptr; inline int hart_unit = 0;
extern "C" { inline u64 hart_load(u32 a, u32 n); inline u32 hart_store(u32 a, u32 n, u32 v); }

struct Standin {
    const Shape &z; Rnd r; int bug, start_move, start_norm, no_adder; i64 prog_limit, move_limit, prog0, move0; bool stalled = false;
    Norm norm;
    std::deque<std::array<u32, MWORDS>> mq; std::deque<Spkt> sq;        // to the network
    struct Rec { std::array<u32, 16> w; };
    std::deque<Rec> recs;
    struct Fld { u32 col, row; int half, port; u64 word; int n, conv; u32 place; };
    struct Out { u32 col, row; int half, port; u64 word; bool far; Word d; };
    struct Route { u64 till; u32 to; u32 w[4]; };
    struct Job {
        int op = 0, unit = 0; std::array<u32, 16> w{}; bool from_record = false; u64 t0 = 0, till = 0; int issued = 0;
        std::deque<Fld> ask; std::deque<Out> wr; std::deque<Spkt> act, cho; int words = 0, acks = 0, chos = 0; int fst8 = 0; std::vector<u8> y8, y4;
        int moves = 0, norms = 0, events = 0, routes = 0; bool ended = false; std::deque<Spkt> ev; std::deque<Route> rt; int sums = 0; u64 sum_till = 0; std::vector<std::pair<u32, std::array<u16, 128>>> sum;                                  // of a program
    };
    std::vector<std::vector<Job *>> mv, no; std::vector<Job *> pr;      // per cluster: moves in the order of their start; norms; the running program
    struct Await { u32 addr; int left; Job *j; int port; };             // addr: number of the field << 11 | place in the RAM
    std::vector<Await> await; int open[32]; u64 numbers = 0;
    struct Place { bool busy; Job *j; } own[32][4], far_[48]; int cho[2][17], ev; std::deque<Job *> cho_who[2][17], ev_who;
    std::vector<std::array<u8, 0x20000>> ram; std::vector<hart> cpu; std::vector<std::array<u32, 51>> win;
    u16 cnt[64]; u32 freq[128], tab[512] = {}, errs = 0, err_add = 0; u64 now = 0;
    enum { E_OP, E_MOVE, E_NORM, E_ROUTE, E_ADDR, E_TRAP, E_RUN_TIME, E_MOVE_TIME, E_QUEUE, E_PACKET, E_REG, E_BAD, E_FAIL, E_SUM, E_UNIT = 16 };       // error bits as in the designer's list of 26 December, 16:24
    void err(int bit, int unit = -1) {
        for (int b : {bit, unit < 0 ? -1 : E_UNIT + unit}) if (b >= 0 && !(errs >> b & 1)) {
            errs |= 1u << b; const u32 c = err_add & 63, x = err_add >> 8 & 15, y = err_add >> 12 & 31;
            if (c && b < E_UNIT) { Spkt d{}; put(d.data(), SH + HDR_XM_LSB, HDR_XM_W, 1u << x); put(d.data(), SH + HDR_YM_LSB, HDR_YM_W, 1u << y); put(d.data(), SH + HDR_KIND_LSB, 4, KIND_ADD); put(d.data(), SH + HDR_ADDR_LSB, 25, 1 | c << 8); sq.push_back(d); }
        }
    }
    u32 hold = 0, perf[24] = {};
    Standin(const Opt &o, const Shape &s) : z(s), r(u64(o.i("seed", 1)) + 77), bug(int(o.i("bug", 0))), start_move(int(o.i("start_move", 7))), start_norm(int(o.i("start_norm", 8))), no_adder(int(o.i("no_adder", 0))), prog0(o.i("prog_limit", 1 << 24)), move0(o.i("move_limit", 1 << 20)),
        ram(size_t(s.clusters)), cpu(size_t(s.clusters)), win(size_t(s.clusters)) { reset(true); }
    void reset(bool first = false) {
        if (!first) { for (auto &v : mv) for (auto *j : v) delete j; for (auto &v : no) for (auto *j : v) delete j; for (auto *j : pr) delete j; }
        mq.clear(); sq.clear(); recs.clear(); await.clear(); memset(open, 0, sizeof open); memset(own, 0, sizeof own); memset(far_, 0, sizeof far_); memset(cho, 0, sizeof cho); ev = 0; ev_who.clear(); numbers = 0; hold = 0; memset(perf, 0, sizeof perf); prog_limit = prog0; move_limit = move0; stalled = false;
        for (auto &a : cho_who) for (auto &b : a) b.clear();
        mv.assign(size_t(z.clusters), {}); no.assign(size_t(z.clusters), {}); pr.assign(size_t(z.clusters), nullptr);
        memset(cnt, 0, sizeof cnt); memset(freq, 0, sizeof freq); errs = err_add = 0;
        for (auto &w : win) w.fill(0);
        if (first) for (auto &a : ram) for (auto &b : a) b = u8(r.next());
    }
    static i64 f(const std::array<u32, 16> &w, int lsb, int n) { return i64(get(w.data(), lsb, n)); }
#define G(w, name) f(w, R_##name##_LSB, R_##name##_W)

    // -------------------------------------------------------------------------------------------- a move: everything it will send
    bool plan(Job *j) {
        const auto &w = j->w; const int dir = int(G(w, VEC_MOVE_DIR)), where = int(G(w, VEC_MOVE_WHERE)), conv = int(G(w, VEC_MOVE_CONV)), half = int(G(w, VEC_MOVE_HALF)), W = int(G(w, VEC_MOVE_WORDS1)) + 1, L = int(G(w, VEC_MOVE_LINES1)) + 1;
        const u64 addr = u64(G(w, VEC_MOVE_ADDR)), stride = u64(G(w, VEC_MOVE_STRIDE)) + (bug == 2 ? 4 : 0), at = u64(G(w, VEC_MOVE_RAM)), rstep = u64(G(w, VEC_MOVE_RSTEP));
        auto &m = ram[size_t(j->unit)];
        if (dir < 2) {
            if (addr % 4 || stride % 4 || at % 4 || rstep % 4 || where > (dir ? 2 : 0) || (where && z.dies == 1) || half >= z.halves || conv == 3 || (dir && conv)) return false;
            const int wide = conv ? 2 * W : W;
            for (int l = 0; l < L; l++) {
                const u64 a = (addr + u64(l) * stride) / 4, q = (at + u64(l) * rstep) / 4;
                if (q + u64(wide) > 512) return false;
                if (conv && ((a & 15) < u64(conv == 1 ? 2 : 1) || (a & 15) + u64(W) > 16)) return false;
                for (int i = 0; i < W;) {
                    const u64 x = a + u64(i), b = x >> 4;
                    int k = std::min(W - i, 16 - int(x & 15)); if (conv) k = std::min(k, 8);
                    int port = z.port_of(b); if (bug == 1 && (b >> 8 & 15) == 5) port ^= 1;
                    int px, py; z.node_of(half, port, px, py);
                    if (dir == 0) {
                        j->ask.push_back({1u << px, 1u << py, half, port, b >> z.plg << 4 | (x & 15), k, bug == 9 && conv ? 3 - conv : conv, u32(j->unit << 9) | u32(q + u64(i) * (conv ? 2 : 1))});
                        j->words += conv ? 2 * k : k; i += k;
                    } else {
                        for (int h = 0; h < k; h++) for (int fa = 0; fa < 2; fa++) if (where == 2 || where == fa) {
                            Out o{1u << px, 1u << py, half, port, b >> z.plg << 4 | (x + u64(h) & 15), fa == 1, {}};
                            memcpy(o.d.data(), &m[(q + u64(i + h)) * 256], 256);
                            j->wr.push_back(o); j->acks++;
                        }
                        i += k;
                    }
                }
            }
            return true;
        }
        for (int l = 0; l < L; l++) for (int i = 0; i < W && dir == 2; i++) {                                              // activations: 128 bytes each, 64 of codes, 8 scales
            const u64 q = (at + u64(l) * rstep) * 64 + u64(i) * 128, a = addr + u64(l) * stride + u64(i);
            if (at % 2 || rstep % 2 || q + 128 > 0x20000 || a >> 17) return false;
            for (int fa = 0; fa < 2; fa++) if (where == 2 || where == fa) {
                Spkt d{}; put(d.data(), SH + HDR_XM_LSB, HDR_XM_W, 1); put(d.data(), SH + HDR_YM_LSB, HDR_YM_W, z.eng_rows()); put(d.data(), SH + HDR_FAR_LSB, 1, u64(fa)); put(d.data(), SH + HDR_ADDR_LSB, 25, a); put(d.data(), SH + HDR_KIND_LSB, 4, KIND_ACT);
                for (int k = 0; k < 8; k++) { u64 c8; memcpy(&c8, &m[q + u64(8 * k)], 8); put(d.data(), 72 * k, 64, c8); put(d.data(), 72 * k + 64, 8, m[q + 64 + u64(k)]); }
                if (bug == 10) std::swap(d[0], d[1]);
                j->act.push_back(d);
            }
        }
        for (int l = 0; l < L; l++) for (int i = 0; i < W && dir == 3; i++) {
            const u64 q = (at + u64(l) * rstep + u64(i)) * 64;
            if (q + 64 > 0x20000) return false;
            for (int fa = 0; fa < 2; fa++) if (where == 2 || where == fa) {
                Spkt d{}; put(d.data(), SH + HDR_XM_LSB, HDR_XM_W, 1); put(d.data(), SH + HDR_YM_LSB, HDR_YM_W, z.eng_rows()); put(d.data(), SH + HDR_FAR_LSB, 1, u64(fa)); put(d.data(), SH + HDR_ADDR_LSB, 25, addr & 1); put(d.data(), SH + HDR_KIND_LSB, 4, KIND_CHO);
                memcpy(d.data(), &m[q], 64);
                j->cho.push_back(d); j->chos += int(z.eng.size());
            }
        }
        return true;
    }
    // -------------------------------------------------------------------------------------------- a norm
    bool compute(Job *j) {
        const auto &w = j->w; auto c = [&](int lsb, int n) { return int(f(w, R_VEC_NORM_CMD_LSB + lsb, n)); };
        const int beats = c(62, 10) + 1, vecs = c(54, 8) + 1, bf = c(53, 1), plain = c(52, 1), rope = c(51, 1), pos = c(31, 20), e8 = c(30, 1), f4 = c(29, 1), gain = c(17, 12), same = c(16, 1), deps = c(0, 16), exp = (int(f(w, 212, 6)) ^ 32) - 32;
        const u32 src = u32(G(w, VEC_NORM_SRC)) * 64, n = u32(beats * 8); const u32 g0 = (u32(G(w, VEC_NORM_GHALF)) << 16) + u32(gain) * 16; const int set = int(G(w, VEC_NORM_FSET));
        auto &m = ram[size_t(j->unit)];
        if (!bf || set > 1 || (f4 && beats & 1) || (!f4 && !e8) || (rope && beats < 8) || src + u32(vecs) * n * 2 > 0x20000 || u32(G(w, VEC_NORM_DST8)) * 64 + u32(vecs) * n * u32(e8) > 0x20000 || u32(G(w, VEC_NORM_DST4)) * 64 + (u32(vecs) * n + 127) / 128 * 128 * u32(f4) > 0x20000) return false;
        int co[32], si[32]; u64 fr[32]; for (int i = 0; i < 32; i++) fr[i] = u64(freq[64 * set + 2 * i + 1] & 15) << 32 | freq[64 * set + 2 * i];
        norm.turn(u64(pos), fr, co, si); if (bug == 13) std::swap(co[3], si[3]);
        j->y8.assign(size_t(vecs) * n * size_t(e8), 0); j->y4.assign(size_t(vecs) * n / 16 * 9 * size_t(f4), 0);
        for (int v = 0; v < vecs; v++) {
            std::vector<u16> x(n), g(n);
            memcpy(x.data(), &m[src + u32(v) * n * 2], n * 2);
            for (u32 i = 0; i < n; i++) memcpy(&g[i], &m[((g0 + (same && bug != 12 ? 0 : u32(v) * n * 2) + 2 * i) & 0xFFFF) | (g0 & 0x10000)], 2);
            norm.run(x.data(), int(n), exp, plain ? nullptr : g.data(), deps >> 8, deps & 255, rope ? co : nullptr, si, e8 ? &j->y8[size_t(v) * n] : nullptr, f4 ? &j->y4[size_t(v) * n / 16 * 9] : nullptr);
        }
        j->till = now + u64(vecs * beats) + 40;
        return true;
    }
    // -------------------------------------------------------------------------------------------- start and end
    void start(Job *j) {
        j->t0 = now; bool good = j->unit < z.clusters && j->op != 3;
        if (good && j->op == 2) good = plan(j);
        else if (good && j->op == 1) good = compute(j);
        else if (good && j->op == 0) {
            hart &h = cpu[size_t(j->unit)]; memset(&h, 0, sizeof h);
            for (u32 i = 1; i < 32; i++) h.x[i] = u32(r.next());
            h.pc = u32(G(j->w, VEC_RUN_PROG)); h.ram = ram[size_t(j->unit)].data(); h.load = hart_load; h.store = hart_store; h.mstatus = 0x1800;
            pr[size_t(j->unit)] = j; return;
        }
        if (!good) { if (j->unit >= z.clusters || j->op == 3) err(E_OP); else err(j->op == 1 ? E_NORM : E_MOVE, j->unit); j->ask.clear(); j->wr.clear(); j->act.clear(); j->cho.clear(); j->words = j->acks = j->chos = 0; j->till = 0; j->y8.clear(); j->y4.clear(); if (j->unit >= z.clusters || j->op == 3) j->unit = 0, j->op = 2; }
        (j->op == 1 ? no : mv)[size_t(j->unit)].push_back(j);
    }
    void add(const std::array<u32, 16> &w) {
        const int v = int(G(w, VEC_RUN_ADD_VAL)), fa = int(G(w, VEC_RUN_ADD_FAR)); if (!v) return;
        for (int k = 0; k < 2; k++) if (fa == k || (fa == 2 && !(bug == 16 && k))) {
            Spkt d{}; put(d.data(), SH + HDR_XM_LSB, HDR_XM_W, u64(G(w, VEC_RUN_ADD_XM))); put(d.data(), SH + HDR_YM_LSB, HDR_YM_W, u64(G(w, VEC_RUN_ADD_YM))); put(d.data(), SH + HDR_FAR_LSB, 1, u64(k)); put(d.data(), SH + HDR_KIND_LSB, 4, KIND_ADD);
            put(d.data(), SH + HDR_ADDR_LSB, 25, u64(v) | u64(G(w, VEC_RUN_ADD_CNT)) << 8);
            sq.push_back(d);
        }
    }
    void end(Job *j) {
        if (j->from_record) { add(j->w); perf[1]++; }
        else { Job *p = pr[size_t(j->unit)]; if (p) (j->op == 1 ? p->norms : p->moves)--; }
        delete j;
    }
    // -------------------------------------------------------------------------------------------- packets from the network
    void vec_word(const u32 *w) {
        const u32 a = u32(get(w, MH + HDR_ADDR_LSB, 25)); const int unit = int(a >> 9 & 3); u32 at = (a & 511) * 256;
        if (bug == 3 && at == 0x1FF00) at = 0;
        for (size_t i = 0; i < await.size(); i++) if (await[i].addr == a) {
            Await &e = await[i];
            if (e.port >= 0) { open[e.port]--; e.port = -1; }
            if (e.j) { memcpy(&ram[size_t(unit)][at], w, 256); e.j->words--; perf[2]++; } else err(E_PACKET);
            e.addr++; if (!--e.left) { numbers &= ~(1ull << (a >> 11)); await.erase(await.begin() + long(i)); }
            return;
        }
        err(E_PACKET);
    }
    void packet(const u32 *w) {
        const int kind = int(get(w, SH + HDR_KIND_LSB, 4)); const u32 a = u32(get(w, SH + HDR_ADDR_LSB, 25));
        if (kind == KIND_ADD) { const int c = int(a >> 8 & 63); if (c) cnt[c] = u16(cnt[c] + (a & 255)); }
        else if (kind == KIND_REC) recs.push_back([&] { Rec q; memcpy(q.w.data(), w, 64); return q; }());
        else if (kind == KIND_ACK) {
            const int place = int(a & 255), what = int(a >> 8 & 3), y = int(a >> 10 & 31), x = int(a >> 15 & 15), queue = int(a >> 19 & 7);
            if (what == 0) { int h; const int p = z.port_at(x, y, h); if (p < 0 || !own[h * 16 + p][place & 3].busy) return err(E_PACKET); Place &q = own[h * 16 + p][place & 3]; q.busy = false; q.j->acks--; }
            else if (what == 1) { if (place > 47 || !far_[place].busy) return err(E_PACKET); Place &q = far_[place & 63]; q.busy = false; q.j->acks--; }
            else if (queue == 3) { const int d = z.die ^ (place & 1); if (y > 16 || !cho[d][y]) return err(E_PACKET); cho[d][y]--; if (!cho_who[d][y].empty()) { cho_who[d][y].front()->chos--; cho_who[d][y].pop_front(); } }
            else { if (!ev) return err(E_PACKET); ev--; ev_who.front()->events--; ev_who.pop_front(); }
        } else if (kind != KIND_REG) err(E_PACKET);
        else {
            const u32 off = (a & 0x3FFFF) << 2, op = a >> 18 & 3; const u32 strobe = u32(get(w, SX + X_REG_STROBE_LSB, 4));
            if (op == 1) reg_write(off, w[0], strobe);
            else if (op == 0) {
                Spkt d{}; put(d.data(), SH + HDR_XM_LSB, HDR_XM_W, 1u << get(w, SX, 4)); put(d.data(), SH + HDR_YM_LSB, HDR_YM_W, 1u << get(w, SX + 4, 5)); put(d.data(), SH + HDR_KIND_LSB, 4, KIND_REG);
                put(d.data(), SH + HDR_ADDR_LSB, 25, (a & ~(3u << 18)) | 2u << 18); d[0] = reg_read(off); sq.push_back(d);
            }
        }
    }
    u32 *reg(u32 off) {
        if (off >= REG_NODE && off < REG_NODE + 512) return &freq[(off - REG_NODE) / 4];
        if (off >= REG_REQTAB && off < REG_REQTAB + 2048) return &tab[(off - REG_REQTAB) / 4];
        if (off >= REG_RAM && off < REG_RAM + u32(z.clusters) * 0x20000) return reinterpret_cast<u32 *>(&ram[(off - REG_RAM) >> 17][(off - REG_RAM) & 0x1FFFC]);
        return nullptr;
    }
    static void merge(u32 &d, u32 v, u32 strobe) { for (int i = 0; i < 4; i++) if (strobe >> i & 1) d = (d & ~(255u << 8 * i)) | (v & 255u << 8 * i); }
    void reg_write(u32 off, u32 v, u32 strobe) {
        if (off < 0x100) { if (off) { u32 c = cnt[off / 4]; merge(c, v, strobe); cnt[off / 4] = u16(c); } }
        else if (off == REG_ERRORS) { u32 c = 0; merge(c, v, strobe); errs &= ~c; }
        else if (off == REG_HOLD) merge(hold, v, strobe);
        else if (off == REG_ERR_ADD) merge(err_add, v, strobe);
        else if (off >= 0x110 && off < 0x140) merge(perf[(off - 0x110) / 4], v, strobe);
        else if (off == 0x170) { u32 c = u32(prog_limit); merge(c, v, strobe); prog_limit = c; }
        else if (off == 0x174) { u32 c = u32(move_limit); merge(c, v, strobe); move_limit = c; }
        else if (u32 *p = reg(off)) merge(*p, v, strobe);
        else if (off != REG_ID) err(E_REG);
    }
    u32 reg_read(u32 off) {
        if (off < 0x100) return cnt[off / 4];
        if (off == REG_ID) return 2 | 1 << 8 | u32(z.x) << 16 | u32(z.y) << 20 | u32(z.die) << 25 | u32(z.clusters) << 28;
        if (off == REG_ERRORS) return errs;
        if (off == REG_HOLD) return hold;
        if (off == REG_ERR_ADD) return err_add;
        if (off >= 0x110 && off < 0x140) return perf[(off - 0x110) / 4];
        if (off == 0x170) return u32(prog_limit);
        if (off == 0x174) return u32(move_limit);
        if (u32 *p = reg(off)) return *p;
        err(E_REG);
        return 0;
    }
    // -------------------------------------------------------------------------------------------- what a program sees
    u64 load(int u, u32 a, u32 n) {
        Job *p = pr[size_t(u)]; const u32 b = a & ~3u; u32 v;
        if (b >= CLU_MOVE && b < CLU_OPEN_MOVE) v = win[size_t(u)][(b - CLU_MOVE) / 4];
        else if (b == CLU_OPEN_MOVE) v = u32(p->moves); else if (b == CLU_OPEN_NORM) v = u32(p->norms); else if (b == CLU_OPEN_EVENT) v = u32(p->events);
        else if (b == CLU_OPEN_MOVE + 0x88) v = u32(p->routes); else if (b == CLU_MOVE + 0x15C) v = u32(p->sums);
        else if (b == CLU_OPEN_MOVE + 0x10) v = u32(z.x | z.y << 4 | z.die << 9 | u << 10) | (no_adder ? 0u : 1u << 24) | (z.dies == 1 ? 2u << 12 | 0u << 14 | 1u << 15 | 0u << 17 | 3u << 18 | 2u << 21 : 2u << 12 | 1u << 14 | 3u << 15 | 1u << 17 | 6u << 18 | 4u << 21);   // SHAPE
        else if (b == CLU_OPEN_MOVE + 0x14) v = u32(now);
        else if (b >= CLU_RECORD && b < CLU_RECORD + 64) v = p->w[(b - CLU_RECORD) / 4];
        else if (b >= CLU_REQTAB && b < CLU_REQTAB + 2048) v = tab[(b - CLU_REQTAB) / 4 & 511];
        else return 1ull << 32;
        if (n != 4) return 1ull << 32;                                  // everything but the RAM: whole words only
        return v;
    }
    u32 store(int u, u32 a, u32 n, u32 v) {
        Job *p = pr[size_t(u)]; auto &w = win[size_t(u)];
        if (n != 4 || a & 3) return 1;
        if (a == CLU_END || a == CLU_OPEN_MOVE + 0x18) { if (a != CLU_END) err(E_FAIL, u); p->ended = true; cpu[size_t(u)].stop = 1; return 0; }
        if (a == CLU_MOVE + 0x140) { w[48] = v; return 0; }
        if (a == CLU_MOVE + 0x150 || a == CLU_MOVE + 0x154) { w[49 + (a >> 2 & 1)] = v; return 0; }
        if (a == CLU_MOVE + 0x158) {                                    // lines of 128 numbers: r + the addends whose bit stands, in FP32, one after the other, rounded once at the end
            if (p->sums) { stalled = true; return 0; }
            auto &m = ram[size_t(u)]; const u32 lines = (w[49] >> 16 & 511) + 1, res = (w[49] & 2047) >> 2, step = (w[50] >> 16 & 2047) >> 2, a0 = (w[50] & 2047) >> 2;
            int n = 0; p->sum.clear();
            for (u32 l = 0; l < lines; l++) {
                bool good = res + l < 512; u16 c[128]; float s[128];
                auto line = [&](u32 at) { good = good && at < 512; if (good) memcpy(c, &m[at * 256], 256); };
                auto wide = [&](int i) { const u32 b = c[i] >> 7 & 255 ? u32(c[i]) << 16 : 0; float x; memcpy(&x, &b, 4); return x; };
                line(res + l); if (good) for (int i = 0; i < 128; i++) s[i] = wide(i);
                for (u32 k = 0; k < 32 && good; k++) if (v >> k & 1) {
                    line(a0 + l + k * step); n++;
                    if (good) for (int i = 0; i < 128; i++) { s[i] += wide(i); if (std::fabs(s[i]) < 0x1p-126f) s[i] = 0; if (std::isinf(s[i])) s[i] = std::copysign(0x1.fffffep127f, s[i]); }
                }
                if (!good) { err(E_SUM, u); break; }
                std::array<u16, 128> o;
                for (int i = 0; i < 128; i++) { u32 b; memcpy(&b, &s[i], 4); u32 q = (b >> 16) + ((b & 0xFFFF) > 0x8000 || ((b & 0xFFFF) == 0x8000 && (b >> 16 & 1))); if ((q >> 7 & 255) == 255) q = (q & 0x8000) | 0x7F7F; o[size_t(i)] = u16(q); }
                p->sum.push_back({res + l, o});
            }
            p->sums = 1; p->sum_till = now + 12 * u64(n) + 10 * lines;
            return 0;
        }
        if (a == CLU_MOVE + 0x144) {                                    // router: the four best of a token
            if (p->routes >= 2) { stalled = true; return 0; }
            auto &m = ram[size_t(u)]; const u32 lg = (w[48] & 2047) * 64, bi = (w[48] >> 16 & 2047) * 64, k = (v & 2047) + 1, to = (v >> 16 & 2047) * 64;
            if (k < 4 || k > (z.dies == 1 ? 40u : 384u) || lg + 2 * k > 0x20000 || bi + 4 * k > 0x20000) { err(E_ROUTE, u); return 0; }
            std::vector<u16> x(k); std::vector<i32> y(k); memcpy(x.data(), &m[lg], 2 * k); memcpy(y.data(), &m[bi], 4 * k);
            Route q; q.till = now + k / 8 + 60; q.to = to; norm.route(x.data(), y.data(), int(k), q.w); p->rt.push_back(q); p->routes++;
            return 0;
        }
        if (a < CLU_MOVE || a >= CLU_OPEN_MOVE) return 1;
        const u32 k = (a - CLU_MOVE) / 4;
        if ((k < 16 && int(k) == start_move) || (k >= 16 && k < 32 && int(k) - 16 == start_norm)) {
            if ((k < 16 ? p->moves : p->norms) >= 4) { stalled = true; return 0; }
            w[k] = v;
            Job *j = new Job; j->op = k < 16 ? 2 : 1; j->unit = u; memcpy(j->w.data(), &w[k < 16 ? 0 : 16], 64);
            (k < 16 ? p->moves : p->norms)++;
            start(j);
        } else if (k == 47) {
            if (p->events >= 4) { stalled = true; return 0; }
            w[k] = v;
            Spkt d{}; memcpy(d.data(), &w[32], 64); put(d.data(), SH + HDR_XM_LSB, HDR_XM_W, 1u << z.cx); put(d.data(), SH + HDR_YM_LSB, HDR_YM_W, 1u << z.cy); put(d.data(), SH + HDR_KIND_LSB, 4, KIND_REC);
            p->ev.push_back(d); p->events++;
        } else w[k] = v;
        return 0;
    }
    // -------------------------------------------------------------------------------------------- one edge of the clock
    void step(Pins &p) {
        now++;
        if (!p.rst_n) { reset(); return out(p); }
        if (p.mi_v && p.mi_r) mq.pop_front();
        if (p.si_v && p.si_r) sq.pop_front();
        if (p.mo_v) vec_word(p.mo);
        if (p.so_v) packet(p.so);
        // the first record starts when both counters are there and its unit is free
        if (!recs.empty()) {
            const auto &w = recs.front().w; const int op = int(w[0] & 3), u = int(w[0] >> 2 & 3);
            auto there = [&](i64 c, i64 v) { return bug == 6 ? cnt[c] >= v : i16(u16(cnt[c] - v)) >= 0; };
            if (there(G(w, VEC_RUN_WAIT_CNT), G(w, VEC_RUN_WAIT_VAL)) && (bug == 5 || there(G(w, VEC_RUN_WAIT2_CNT), G(w, VEC_RUN_WAIT2_VAL))) && !(hold & 1)
                && !(u < z.clusters && (pr[size_t(u)] || !no[size_t(u)].empty() || !mv[size_t(u)].empty()))) {
                Job *j = new Job; j->op = op; j->unit = u; j->w = w; j->from_record = true; recs.pop_front();
                Spkt d{}; put(d.data(), SH + HDR_XM_LSB, HDR_XM_W, 1u << z.cx); put(d.data(), SH + HDR_YM_LSB, HDR_YM_W, 1u << z.cy); put(d.data(), SH + HDR_KIND_LSB, 4, KIND_ACK);
                put(d.data(), SH + HDR_ADDR_LSB, 25, Env::ack_addr(0, 2, z.x, z.y, 0));
                sq.push_back(d);
                if (bug == 4) { add(j->w); j->w[2] = 0; }
                start(j);
            }
        }
        for (int u = 0; u < z.clusters; u++) {
            // program
            if (Job *j = pr[size_t(u)]) {
                hart &h = cpu[size_t(u)];
                if (!j->ended) {
                    const hart old = h;
                    hart_owner = this; hart_unit = u; h.stop_at = h.now + 1; stalled = false; run(&h);
                    if (stalled) h = old;                               // the write waits for a free place
                    perf[5 + u]++; perf[8 + u] = std::max(perf[8 + u], u32(now - j->t0));
                    if (h.n_trap) { err(h.last_trap == 5 || h.last_trap == 7 ? E_ADDR : E_TRAP, u); j->ended = true; }
                    else if (prog_limit && i64(now - j->t0) > prog_limit) { err(E_RUN_TIME, u); j->ended = true; }
                }
                while (!j->rt.empty() && now >= j->rt.front().till) { memcpy(&ram[size_t(u)][j->rt.front().to], j->rt.front().w, 16); j->rt.pop_front(); j->routes--; }
                if (j->sums && now >= j->sum_till) { for (auto &q : j->sum) memcpy(&ram[size_t(u)][q.first * 256], q.second.data(), 256); j->sums = 0; }
                if (!j->ev.empty() && ev < (bug == 14 ? 9 : z.places_ev)) { sq.push_back(j->ev.front()); j->ev.pop_front(); ev++; ev_who.push_back(j); }
                if (j->ended && !j->moves && !j->norms && !j->events && !j->routes && !j->sums) { pr[size_t(u)] = nullptr; add(j->w); perf[1]++; delete j; }
            }
            // norm
            if (!no[size_t(u)].empty()) {
                Job *j = no[size_t(u)].front();
                if (now >= j->till) {
                    auto &m = ram[size_t(u)];
                    if (!j->y8.empty()) memcpy(&m[size_t(G(j->w, VEC_NORM_DST8)) * 64], j->y8.data(), j->y8.size());
                    for (size_t i = 0; i < j->y4.size() / 9; i++) { u8 *q = &m[size_t(G(j->w, VEC_NORM_DST4)) * 64 + 128 * (i / 8)]; memcpy(q + 8 * (i % 8), &j->y4[9 * i], 8); q[64 + i % 8] = j->y4[9 * i + 8]; }
                    no[size_t(u)].erase(no[size_t(u)].begin()); end(j);
                }
            }
        }
        // movers: one packet of each plane per cycle, clusters in turn
        for (int k = 0, sent_m = 0, sent_s = 0; k < z.clusters; k++) {
            const int u = int((now + u64(k)) % u64(z.clusters));
            for (Job *j : mv[size_t(u)]) {
                if (!sent_s && sq.size() < 4 && !j->ask.empty()) {
                    Spkt d{}; const u32 row = j->ask.front().row; const int conv = j->ask.front().conv; u32 cols = 0;
                    while (!j->ask.empty()) {
                        const Fld q = j->ask.front(); const int id = q.half * 16 + q.port;
                        if (q.row != row || cols & q.col || open[id] >= z.open_req + (bug == 8) || numbers == ~0ull) break;
                        const u32 no = u32(__builtin_ctzll(~numbers)), place = no << 11 | q.place; numbers |= 1ull << no;
                        const int i = __builtin_ctz(q.col) - 1; cols |= q.col; open[id]++;
                        put(d.data(), 64 * i, 25, q.word); put(d.data(), 64 * i + 25, 4, u64(q.n - 1)); put(d.data(), 64 * i + 29, 17, place); put(d.data(), 64 * i + 63, 1, 1);
                        await.push_back({place, q.conv ? 2 * q.n : q.n, j, id});
                        j->ask.pop_front();
                    }
                    if (cols) {
                        put(d.data(), SH + HDR_XM_LSB, HDR_XM_W, cols); put(d.data(), SH + HDR_YM_LSB, HDR_YM_W, row); put(d.data(), SH + HDR_KIND_LSB, 4, KIND_REQ);
                        put(d.data(), SX + X_REQ_RXM_LSB, X_REQ_RXM_W, 1u << z.x); put(d.data(), SX + X_REQ_RYM_LSB, X_REQ_RYM_W, 1u << z.y); put(d.data(), SX + X_REQ_RKIND_LSB, 2, 2); put(d.data(), SX + X_REQ_CONV_LSB, 2, u64(conv));
                        sq.push_back(d); sent_s = 1;
                    }
                }
                if (!sent_m && mq.size() < 3 && !j->wr.empty()) {
                    const Out &q = j->wr.front(); Place *pl = q.far ? far_ : own[q.half * 16 + q.port]; const int n = q.far ? z.places_far : z.places_hwr; int i = 0;
                    while (i < n && pl[i].busy) i++;
                    if (bug == 7 && i == n) i = 0;
                    if (i < n) {
                        std::array<u32, MWORDS> d{}; memcpy(d.data(), q.d.data(), 256); put(d.data(), MH + HDR_XM_LSB, HDR_XM_W, q.col); put(d.data(), MH + HDR_YM_LSB, HDR_YM_W, q.row); put(d.data(), MH + HDR_FAR_LSB, 1, q.far);
                        put(d.data(), MH + HDR_ADDR_LSB, 25, q.word); put(d.data(), MH + HDR_KIND_LSB, 4, KIND_HWR); put(d.data(), MH + HDR_PLACE_LSB, 10, q.far ? u32(8 | (z.x - 1)) << 6 | u32(i) : u32(64 + 4 * (z.x - 1) + i));
                        pl[i].busy = true; pl[i].j = j; perf[3]++; mq.push_back(d); j->wr.pop_front(); sent_m = 1;
                    }
                }
                if (!sent_s && sq.size() < 4 && !j->act.empty()) { sq.push_back(j->act.front()); j->act.pop_front(); sent_s = 1; }
                if (!sent_s && sq.size() < 4 && !j->cho.empty()) {
                    const int d = int(get(j->cho.front().data(), SH + HDR_FAR_LSB, 1)) ^ z.die; bool room = true;
                    for (int y : z.eng) room &= cho[d][y] < z.places_cho + (bug == 11);
                    if (room) { for (int y : z.eng) { cho[d][y]++; cho_who[d][y].push_back(j); } sq.push_back(j->cho.front()); j->cho.pop_front(); sent_s = 1; }
                }
            }
            for (size_t i = 0; i < mv[size_t(u)].size(); i++) {
                Job *j = mv[size_t(u)][i]; const bool late = move_limit && i64(now - j->t0) > move_limit;
                if (late) { err(E_MOVE_TIME, u); for (size_t q = await.size(); q--;) if (await[q].j == j) { if (await[q].port >= 0) open[await[q].port]--; numbers &= ~(1ull << (await[q].addr >> 11)); await.erase(await.begin() + long(q)); } for (auto &v : own) for (auto &q : v) if (q.busy && q.j == j) q.j = &grave; for (auto &q : far_) if (q.busy && q.j == j) q.j = &grave;
                    for (auto &a : cho_who) for (auto &b : a) for (auto &q : b) if (q == j) q = &grave; }
                if (late || (j->ask.empty() && j->wr.empty() && j->act.empty() && j->cho.empty() && !j->words && (!j->acks || bug == 15) && !j->chos)) { mv[size_t(u)].erase(mv[size_t(u)].begin() + long(i)); if (bug == 15) for (auto &v : own) for (auto &q : v) if (q.j == j) q.j = &grave; end(j); i--; }
            }
        }
        out(p);
    }
    Job grave{};
    void out(Pins &p) const {
        p.mi_v = !mq.empty(); p.si_v = !sq.empty();
        if (p.mi_v) memcpy(p.mi, mq.front().data(), sizeof p.mi);
        if (p.si_v) memcpy(p.si, sq.front().data(), sizeof p.si);
    }
#undef G
};
extern "C" {
inline u64 hart_load(u32 a, u32 n) { return hart_owner->load(hart_unit, a, n); }
inline u32 hart_store(u32 a, u32 n, u32 v) { return hart_owner->store(hart_unit, a, n, v); }
}
