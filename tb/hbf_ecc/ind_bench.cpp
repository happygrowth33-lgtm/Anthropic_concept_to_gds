// ind_bench.cpp: encoder and decoder of the base-die ECC against ind_ref.hpp, millions of words.
//
//   python tb/hbf_ecc/run.py ind                         the tests marked "always", about a minute
//   TESTS=w7,w8 python tb/hbf_ecc/run.py ind WORDS=1000000 SEED=5
//   TESTS=closest python tb/hbf_ecc/run.py ind           code words next to the erased word (reference only)
//   TESTS=theory8 python tb/hbf_ecc/run.py ind WORDS=100000000   miscorrections (reference only)
//
// Every answer of the hardware is compared with the reference: its cycle, tag, flags, number of
// corrected cells and data (data not on uecc, where it is not valid). Where the errors are known,
// the reference itself is held to the definition first: up to 6 wrong cells of c[572:0] give the
// data back, 7 give uecc. Idle cycles carry garbage on the inputs, registers start with random
// contents. The program ends with exit code 1 when anything is wrong.
#pragma GCC optimize("O2")                      // keeps the reference fast in builds with SIM_OPT=-O0
#include <algorithm>
#include <cmath>
#include <cstdarg>
#include <cstring>
#include <deque>
#include <functional>
#include <map>
#include <memory>
#include <set>
#include <string>
#include <vector>

#include "Vtb_ecc_ind.h"
#include "ind_ref.hpp"
#include "verilated.h"

using namespace ind;
using std::string;
using std::vector;

namespace {

constexpr int DEC_LAT = 9, ENC_LAT = 2;
int TAG_W = 8;

struct Tally {
    uint64_t words = 0, ok = 0, uecc = 0, erased = 0, mis = 0, bad = 0;
};

struct Due {
    uint64_t cycle, tag;
    Word code, data;                            // as sent, and the programmed data if known
    int wrong;                                  // wrong cells of c[572:0], -1: not known
};
struct EncDue {
    uint64_t cycle, tag;
    Word data;
};

template <class P> void put(P &port, const Word &w, int words32) { std::memcpy(&port, w.w, size_t(words32) * 4); }
template <class P> void put_tag(P &port, uint64_t tag) { port = static_cast<P>(tag); }

struct Bench {
    std::unique_ptr<VerilatedContext> ctx{new VerilatedContext};
    std::unique_ptr<Vtb_ecc_ind> t;
    Ref ref;
    Rng rng;
    std::deque<Due> due;
    std::deque<EncDue> edue;
    uint64_t cyc = 0, bad = 0, enc_words = 0;
    Tally now;
    string name;
    std::map<int, std::map<unsigned, uint64_t>> paths;      // [cells corrected in c[571:0]][discrepancy mask]
    uint64_t tag_mask;
    bool enc_too = false;                       // drive the encoder as well
    string extra;                               // further results of the test, for the result file

    explicit Bench(uint64_t seed) : rng(seed) {
        ctx->randReset(2);
        ctx->randSeed(int(seed & 0x3fffffff) + 1);
        t.reset(new Vtb_ecc_ind(ctx.get()));
        tag_mask = TAG_W >= 64 ? ~uint64_t(0) : (uint64_t(1) << TAG_W) - 1;
        t->clk = 0;
        t->rst_n = 0;
        t->d_valid = t->e_valid = 0;
        t->eval();
        for (int i = 0; i < 3; i++) half(1), half(0);
        t->rst_n = 1;
        t->eval();
        need(t->enc_lat == ENC_LAT && t->dec_lat == DEC_LAT, "latencies in bch_code_pkg");
    }
    ~Bench() { t->final(); }

    void half(int level) {
        t->clk = level;
        t->eval();
    }
    void fail(const char *what, const string &more = "") {
        if (++now.bad <= 5) std::printf("  WRONG %s, cycle %llu: %s %s\n", name.c_str(), (unsigned long long)cyc, what, more.c_str());
    }

    void check_dec() {
        bool want = !due.empty() && due.front().cycle == cyc;
        if (bool(t->do_valid) != want) {
            fail(want ? "answer missing" : "answer for no word");
            if (want) due.pop_front();
            return;
        }
        if (!want) {
            if (t->do_ncorr || t->do_uecc || t->do_erased) fail("flags without valid");
            return;
        }
        Due d = due.front();
        due.pop_front();
        Answer a = ref.decode(d.code);
        if (d.wrong >= 0 && a.kind != ERASED) { // the reference against the definition
            if (d.wrong <= T) need(a.kind == OK && a.n == d.wrong && a.data.same_data(d.data), "up to 6 wrong cells");
            if (d.wrong == T + 1) need(a.kind == UECC, "7 wrong cells");
        }
        if (a.kind != ERASED) {
            uint64_t rem = ref.remainder(d.code);
            int len;
            unsigned mask = ref.path(rem, &len);
            paths[a.kind == OK ? len : -1][mask]++;
        }
        now.words++;
        now.ok += a.kind == OK;
        now.uecc += a.kind == UECC;
        now.erased += a.kind == ERASED;
        now.mis += a.kind == OK && d.wrong > T && !a.data.same_data(d.data);
        int n = a.kind == OK ? a.n : 0;
        bool data_ok = std::memcmp(&t->do_data, a.data.w, 64) == 0;
        if (t->do_tag != d.tag) fail("tag");
        if (bool(t->do_uecc) != (a.kind == UECC) || bool(t->do_erased) != (a.kind == ERASED) || t->do_ncorr != n ||
            (a.kind != UECC && !data_ok)) {
            char s[200];
            std::snprintf(s, sizeof s, "ncorr %d uecc %d erased %d data %s, want kind %d ncorr %d (%d wrong cells)",
                          t->do_ncorr, t->do_uecc, t->do_erased, data_ok ? "as wanted" : "other", a.kind, n, d.wrong);
            fail("answer", s);
        }
    }
    void check_enc() {
        bool want = !edue.empty() && edue.front().cycle == cyc;
        if (bool(t->eo_valid) != want) {
            fail(want ? "encoder answer missing" : "encoder answer for no word");
            if (want) edue.pop_front();
            return;
        }
        if (!want) return;
        EncDue d = edue.front();
        edue.pop_front();
        Word c = ref.encode(d.data);
        enc_words++;
        if (t->eo_tag != d.tag) fail("encoder tag");
        if (std::memcmp(&t->eo_code, c.w, 72)) fail("encoder code word");
    }

    // inputs of the next clock edge: a word, or garbage without valid
    void set(const Word *code, const Word *data, int wrong) {
        uint64_t tag = rng.next() & tag_mask;
        Word g;
        if (!code) {
            g = garbage();
            code = &g;
            t->d_valid = 0;
        } else {
            t->d_valid = 1;
            due.push_back({cyc + DEC_LAT, tag, *code, *data, wrong});
        }
        put(t->d_code, *code, 18);
        put_tag(t->d_tag, tag);
        if (enc_too) {
            Word d = plain();
            uint64_t et = rng.next() & tag_mask;
            t->e_valid = rng.chance(0.7);
            if (t->e_valid) edue.push_back({cyc + ENC_LAT, et, d});
            put(t->e_data, d, 16);
            put_tag(t->e_tag, et);
        }
    }
    void edge() {
        half(0);
        cyc++;
        half(1);
        check_dec();
        check_enc();
    }
    void send(const Word &code, const Word &data, int wrong) {
        set(&code, &data, wrong);
        edge();
    }
    void idle(int n = 1) {
        while (n--) set(nullptr, nullptr, 0), edge();
    }
    void flush() {
        idle(DEC_LAT + 3);
        if (!due.empty()) fail("words lost");
    }

    // ------------------------------------------------------------ words
    Word garbage() {
        switch (rng.below(4)) {
            case 0: return all_ones();
            case 1: return Word();
            default: {
                Word g = rng.data();
                g.w[8] = rng.next();
                return g;
            }
        }
    }
    Word plain() {                              // data: random, now and then all 0 or all 1
        int r = rng.below(40);
        return r == 0 ? Word() : r == 1 ? cut(all_ones()) : rng.data();
    }
    static Word cut(Word w) {
        w.w[8] = 0;
        return w;
    }
    int spread(Word &c, int count, int cells) { // count different cells of c[cells-1:0], returns those in c[572:0]
        std::set<int> s;
        while (int(s.size()) < count) s.insert(rng.below(cells));
        int in = 0;
        for (int n : s) c.flip(n), in += n < NP;
        return in;
    }
    void errors(int count, int cells = NP) {
        Word d = plain(), c = ref.encode(d);
        int in = spread(c, count, cells);
        send(c, d, in);
    }
    void given(const vector<int> &cells) {      // these cells wrong
        Word d = plain(), c = ref.encode(d);
        int in = 0;
        for (int n : cells) c.flip(n), in += n < NP;
        send(c, d, in);
    }
    void raw(const Word &c) { send(c, c, -1); }
};

string text(const char *form, ...) {
    char b[600];
    va_list a;
    va_start(a, form);
    std::vsnprintf(b, sizeof b, form, a);
    va_end(a);
    return b;
}

// Zeros of all code words with at most 9 zeros in c[571:0] (test "closest" finds them)
const vector<vector<int>> CLOSE = {
    {36, 86, 287, 307, 327, 355, 443, 466},       {7, 90, 111, 258, 261, 370, 405, 452, 534},
    {15, 65, 175, 262, 345, 365, 399, 445, 518},  {32, 36, 59, 260, 459, 490, 505, 550, 559},
    {32, 216, 230, 268, 343, 346, 368, 392, 410}, {34, 38, 47, 81, 148, 196, 224, 489, 523},
    {34, 46, 100, 214, 281, 374, 524, 532, 536},  {102, 115, 193, 314, 373, 374, 391, 431, 476},
    {138, 164, 191, 265, 396, 431, 441, 550, 557}, {147, 187, 233, 246, 250, 406, 437, 448, 471},
    {162, 195, 232, 248, 337, 379, 407, 436, 487}};
Word close_word(const Ref &ref, int i) {
    Word c = all_ones();
    for (int z : CLOSE[size_t(i)]) c.flip(z);
    c.w[8] &= (uint64_t(1) << 60) - 1;          // parity cell and markers off
    if (c.ones_upto(N) & 1) c.flip(N);
    need(ref.remainder(c) == 0, "close code word");
    return c;
}

// one word of every kind there is, for the sequence tests; false: an idle cycle
constexpr int KINDS = 16;
bool kind_word(Bench &b, int kind, Word &c, Word &d, int &wrong) {
    d = b.plain();
    c = b.ref.encode(d);
    wrong = 0;
    switch (kind) {
        case 0: return false;
        case 1: break;                                                              // clean
        case 2: c.flip(N), wrong = 1; break;                                        // parity cell alone
        case 3: wrong = b.spread(c, 1, N); break;
        case 4: wrong = b.spread(c, 3, N); break;
        case 5: wrong = b.spread(c, 5, N) + 1, c.flip(N); break;                    // 5 and the parity cell
        case 6: wrong = b.spread(c, 6, N); break;
        case 7: wrong = b.spread(c, 7, NP); break;                                  // uecc
        case 8: wrong = b.spread(c, 12, NP); break;                                 // uecc, locator too long
        case 9: c = all_ones(), wrong = -1; break;                                  // erased
        case 10:                                                                    // erased, at the limit
            c = all_ones(), wrong = -1;
            b.spread(c, 8, N);
            c.flip(573 + b.rng.below(3));
            if (b.rng.below(2)) c.flip(N);
            break;
        case 11: c = all_ones(), b.spread(c, 9, N), wrong = -1; break;              // one zero too many
        case 12: c = all_ones(), c.flip(573 + b.rng.below(3)), wrong = -1;          // one marker cell left
                 { int k = b.rng.below(3); while (!c.get(573 + k)) k = (k + 1) % 3; c.flip(573 + k); }
                 break;
        case 13: c.flip(573), c.flip(574), c.flip(575); break;                      // clean, markers wrong
        case 14: c = close_word(b.ref, 0), d = Bench::cut(c); break;                // looks erased, markers 000
        case 15: wrong = b.spread(c, 6, N), c.flip(573), c.flip(574), c.flip(575); break;
    }
    return true;
}
void step(Bench &b, int kind) {
    Word c, d;
    int wrong;
    if (kind_word(b, kind, c, d, wrong)) b.send(c, d, wrong);
    else b.idle();
}

// shortest sequence in which every string of n symbols out of k occurs
vector<int> de_bruijn(int k, int n) {
    vector<int> a(size_t(k * n), 0), seq;
    std::function<void(int, int)> db = [&](int t, int p) {
        if (t > n) {
            if (n % p == 0) seq.insert(seq.end(), a.begin() + 1, a.begin() + p + 1);
            return;
        }
        a[size_t(t)] = a[size_t(t - p)];
        db(t + 1, p);
        for (int j = a[size_t(t - p)] + 1; j < k; j++) a[size_t(t)] = j, db(t + 1, t);
    };
    db(1, 1);
    for (int i = 0; i < n - 1; i++) seq.push_back(seq[size_t(i)]);
    return seq;
}

// ------------------------------------------------------------------ tests
using Test = std::function<void(Bench &, uint64_t)>;

void t_field(Bench &b, uint64_t) {              // gf_mul for all 2^20 pairs, gf_sq for all values
    for (int x = 0; x < 1024; x++)
        for (int y = 0; y < 1024; y++) {
            b.t->f_a = uint16_t(x);
            b.t->f_b = uint16_t(y);
            b.t->eval();
            if (b.t->f_mul != Ref::mul_slow(unsigned(x), unsigned(y))) b.fail("gf_mul");
            if (y == 0 && b.t->f_sq != Ref::mul_slow(unsigned(x), unsigned(x))) b.fail("gf_sq");
        }
}
void t_enc(Bench &b, uint64_t words) {          // all unit words (the code is linear), corners, random
    b.enc_too = false;
    auto one = [&](const Word &d) {
        while (b.rng.chance(0.2)) b.t->e_valid = 0, put(b.t->e_data, b.rng.data(), 16), b.edge();
        uint64_t tag = b.rng.next() & b.tag_mask;
        b.t->e_valid = 1;
        put_tag(b.t->e_tag, tag);
        put(b.t->e_data, d, 16);
        b.edue.push_back({b.cyc + ENC_LAT, tag, d});
        b.edge();
    };
    b.t->d_valid = 0;
    one(Word());
    one(Bench::cut(all_ones()));
    for (int i = 0; i < K; i++) {
        Word d;
        d.flip(i);
        one(d);
    }
    for (uint64_t i = 0; i < words; i++) one(b.rng.data());
    b.t->e_valid = 0;
    b.idle(4);
    if (!b.edue.empty()) b.fail("encoder words lost");
}
void t_single(Bench &b, uint64_t) {             // each of the 576 cells, on random and special words
    for (int r = 0; r < 8; r++)
        for (int n = 0; n < CELLS; n++) {
            Word d = r == 0 ? Word() : r == 1 ? Bench::cut(all_ones()) : r == 2 ? Bench::cut(close_word(b.ref, 0)) : b.rng.data();
            Word c = b.ref.encode(d);
            c.flip(n);
            b.send(c, d, n < NP);
        }
}
void t_double(Bench &b, uint64_t) {             // all 165,600 pairs of the 576 cells
    for (int m = 0; m < CELLS; m++)
        for (int n = m + 1; n < CELLS; n++) b.given({m, n});
}
Test weight(int w) {                            // w wrong cells of c[572:0]; for w <= 6 half of them of all 576
    return [w](Bench &b, uint64_t words) {
        for (uint64_t i = 0; i < words; i++) b.errors(w, w <= T && i % 2 ? CELLS : NP);
    };
}
void t_bursts(Bench &b, uint64_t) {             // 2 to 24 cells long, solid and with a random inside
    for (int poly = 0; poly < 2; poly++)
        for (int len = 2; len <= 24; len++)
            for (int s = 0; s + len <= (poly ? N : CELLS); s++)
                for (int r = 0; r < 3; r++) {
                    vector<int> cells;
                    for (int i = 0; i < len; i++)
                        if (r == 0 || i == 0 || i == len - 1 || b.rng.below(2)) cells.push_back(poly ? Ref::cell_of(s + i) : s + i);
                    b.given(cells);
                }
}
void t_check(Bench &b, uint64_t) {              // wrong cells only among check cells, parity cell, markers
    for (int extra = 0; extra < 16; extra++)
        for (int w = 0; w <= 12; w++)
            for (int r = 0; r < (w ? 100 : 20); r++) {
                std::set<int> s;
                while (int(s.size()) < w) s.insert(K + b.rng.below(60));
                vector<int> cells(s.begin(), s.end());
                for (int i = 0; i < 4; i++)
                    if (extra >> i & 1) cells.push_back(N + i);
                b.given(cells);
            }
}
void t_erased(Bench &b, uint64_t) {
    auto page = [&](int zeros, int marks, bool par) {
        Word c = all_ones();
        b.spread(c, zeros, N);
        for (int i = 0; i < 3; i++)
            if (!(marks >> i & 1)) c.flip(573 + i);
        if (!par) c.flip(N);
        return c;
    };
    for (int z = 0; z <= N; z++)                // every number of zeros, every marker and parity value
        for (int m = 0; m < 16; m++) b.raw(page(z, m & 7, m >> 3));
    for (int z = 5; z <= 12; z++)               // zeros side by side: carries inside the counter
        for (int s = 0; s + z <= N; s++) {
            Word c = all_ones();
            for (int i = 0; i < z; i++) c.flip(s + i);
            b.raw(c);
        }
    for (size_t i = 0; i < CLOSE.size(); i++) { // every word between the erased one and a close code word
        int z = int(CLOSE[i].size());
        for (int sub = 0; sub < 1 << z; sub++)
            for (int m = 0; m < 16; m++) {
                Word c = page(0, m & 7, m >> 3);
                for (int k = 0; k < z; k++)
                    if (sub >> k & 1) c.flip(CLOSE[i][size_t(k)]);
                b.raw(c);
            }
        Word good = close_word(b.ref, int(i));  // and around the code word
        for (int w = 0; w <= 7; w++)
            for (int r = 0; r < 100; r++) {
                Word c = good;
                int in = b.spread(c, w, r % 2 ? CELLS : NP);
                b.send(c, Bench::cut(good), in);
            }
    }
}
void t_kinds(Bench &b, uint64_t) {              // every sequence of four words or idle cycles of 16 kinds
    b.enc_too = true;
    for (int k : de_bruijn(KINDS, 4)) step(b, k);
}
void t_stalls(Bench &b, uint64_t) {             // every pattern of busy and idle over 13 cycles, any kinds
    b.enc_too = true;
    for (int r = 0; r < 4; r++)
        for (int busy : de_bruijn(2, 13)) step(b, busy ? 1 + b.rng.below(KINDS - 1) : 0);
    for (int r = 0; r < 6000; r++) {            // long runs of one kind, then another
        int k = b.rng.below(KINDS), n = 1 + b.rng.below(14);
        while (n--) step(b, k);
    }
}
void t_reset(Bench &b, uint64_t) {              // at any moment and clock level, for any time, inputs busy
    b.enc_too = true;
    auto quiet = [&] {
        if (b.t->do_valid || b.t->do_ncorr || b.t->do_uecc || b.t->do_erased || b.t->eo_valid) b.fail("output during reset");
    };
    for (int it = 0; it < 6000; it++) {
        int busy = b.rng.below(3);              // full, mixed, mostly idle
        for (int n = b.rng.below(26); n > 0; n--)
            step(b, b.rng.chance(busy == 0 ? 0.0 : busy == 1 ? 0.3 : 0.8) ? 0 : 1 + b.rng.below(KINDS - 1));
        if (b.rng.below(2)) b.half(0);
        b.t->rst_n = 0;
        b.t->eval();
        quiet();
        for (int n = b.rng.below(5); n > 0; n--) {
            Word c, d;
            int wrong;
            bool v = kind_word(b, b.rng.below(KINDS), c, d, wrong);
            b.set(v ? &c : nullptr, &d, wrong);
            b.half(0);
            quiet();
            b.half(1);
            quiet();
        }
        if (b.rng.below(2)) b.half(0);
        b.due.clear();                          // words taken before or offered during reset are gone
        b.edue.clear();
        b.t->d_valid = b.t->e_valid = 0;
        b.t->rst_n = 1;
        b.t->eval();
        quiet();
    }
}
Test raw_rate(double p) {                       // every one of the 576 cells wrong with probability p
    return [p](Bench &b, uint64_t words) {
        double lg = std::log1p(-p);
        for (uint64_t i = 0; i < words; i++) {
            Word d = b.rng.data(), c = b.ref.encode(d);
            int in = 0;                         // distance to the next wrong cell is geometric
            for (double n = std::floor(std::log1p(-double(b.rng.next() >> 11) * 0x1p-53) / lg); n < CELLS;
                 n += 1 + std::floor(std::log1p(-double(b.rng.next() >> 11) * 0x1p-53) / lg))
                c.flip(int(n)), in += n < NP;
            b.send(c, d, in);
        }
    };
}

// Error patterns for every path through Berlekamp-Massey that 1 to 6 cells can take: digit s tells
// whether the discrepancy of step s is not zero. One is zero by chance once in 1024 words, so random
// words miss the paths with two and more zeros. Positions are powers of x from 0 on; adding the same
// number to all of them keeps the path. The patterns come from a search by sampling with one or two
// cells solved for S1 and S3; 010000, 001000 and 010010 would need roots 341 apart or do not exist.
struct Path {
    const char *mask;
    vector<int> pos;
};
const vector<Path> PATHS = {
    {"100000", {0}},                        {"110000", {0, 96}},                    {"011000", {0, 133, 234}},
    {"111000", {0, 219, 508}},              {"101000", {0, 25, 248, 256}},          {"101000", {0, 80, 350, 367}},
    {"010100", {0, 15, 28, 194}},           {"010100", {0, 137, 246, 380}},         {"101100", {0, 65, 234, 410}},
    {"011100", {0, 3, 217, 312}},           {"111100", {0, 44, 120, 218}},          {"110100", {0, 2, 119, 125, 361}},
    {"110100", {0, 48, 51, 119, 347}},      {"001100", {0, 78, 107, 355, 450}},     {"001100", {0, 93, 263, 325, 492}},
    {"001010", {0, 66, 165, 177, 549}},     {"001010", {0, 72, 162, 213, 240}},     {"101010", {0, 12, 57, 118, 362}},
    {"010110", {0, 16, 101, 347, 464}},     {"110110", {0, 1, 155, 167, 236}},      {"001110", {0, 23, 173, 226, 427}},
    {"001110", {0, 46, 67, 391, 396}},      {"101110", {0, 29, 215, 273, 359}},     {"011110", {0, 30, 36, 259, 297}},
    {"111110", {0, 62, 63, 82, 278}},       {"100100", {0, 5, 62, 222, 397, 490}},  {"011010", {0, 39, 132, 199, 247, 501}},
    {"011010", {0, 50, 153, 180, 298, 309}}, {"111010", {0, 5, 107, 180, 274, 529}}, {"111010", {0, 37, 113, 170, 281, 419}},
    {"100110", {0, 57, 140, 144, 149, 234}}, {"001001", {0, 93, 268, 428, 485, 490}}, {"001001", {0, 147, 191, 296, 452, 454}},
    {"100101", {0, 5, 119, 139, 366, 395}}, {"110101", {0, 141, 224, 326, 404, 469}}, {"110101", {0, 288, 347, 401, 427, 447}},
    {"001101", {0, 41, 205, 242, 267, 402}}, {"001101", {0, 49, 139, 155, 396, 407}}, {"010011", {0, 7, 36, 220, 227, 298}},
    {"001011", {0, 1, 49, 278, 321, 368}},  {"001011", {0, 11, 17, 321, 333, 408}}, {"101011", {0, 94, 150, 270, 300, 474}},
    {"011011", {0, 28, 152, 251, 258, 393}}, {"111011", {0, 53, 57, 134, 359, 392}}, {"100111", {0, 5, 25, 136, 330, 396}},
    {"010111", {0, 8, 117, 217, 235, 255}}, {"110111", {0, 81, 109, 143, 177, 195}}, {"001111", {0, 2, 20, 256, 370, 440}},
    {"001111", {0, 8, 177, 311, 482, 488}}, {"101111", {0, 25, 67, 95, 219, 258}},  {"011111", {0, 47, 142, 184, 221, 374}},
    {"111111", {0, 39, 125, 174, 267, 529}}};
unsigned mask_of(const char *digits) {
    unsigned m = 0;
    for (int i = 0; i < T; i++) m |= unsigned(digits[i] == '1') << i;
    return m;
}
void t_paths(Bench &b, uint64_t) {
    for (auto &p : PATHS)
        for (int r = 0; r < 40; r++) {          // shifted, alone and with the parity cell
            int by = b.rng.below(N - p.pos.back()), len;
            uint64_t rem = 0;
            vector<int> cells;
            for (int q : p.pos) cells.push_back(Ref::cell_of(q + by)), rem ^= b.ref.rem_cell[cells.back()];
            need(b.ref.path(rem, &len) == mask_of(p.mask) && len == int(p.pos.size()), "path of a pattern");
            if (r % 2) cells.push_back(N);
            b.given(cells);
        }
}
// Every combination of zero and non-zero discrepancies, whatever the number of errors behind it:
// syndromes chosen step by step, put into the check cells of a code word. Nearly always uecc.
void t_masks(Bench &b, uint64_t words) {
    for (uint64_t i = 0; i < words; i++) {
        unsigned want[T];
        for (int s = 0; s < T; s++) want[s] = (i % 63 + 1) >> s & 1 ? 1 + unsigned(b.rng.below(Q)) : 0;
        uint64_t rem = b.ref.check_cells_for(want);
        int len;
        need(b.ref.path(rem, &len) == i % 63 + 1, "discrepancies as chosen");
        Word d = b.plain(), c = b.ref.encode(d);
        c.w[8] ^= rem;
        if (b.rng.below(2)) c.flip(N);
        b.raw(c);
    }
}
// Any syndrome there is: a random remainder in the check cells of a code word
void t_syndromes(Bench &b, uint64_t words) {
    for (uint64_t i = 0; i < words; i++) {
        Word d = b.plain(), c = b.ref.encode(d);
        c.w[8] ^= b.rng.next() & ((uint64_t(1) << 61) - 1);
        b.raw(c);
    }
}

// Erased words with 0, 1, 2 .. 24 wrong cells of the 576: how many still count as erased, how many are
// uecc, how many are given out as if they were data
void t_pages(Bench &b, uint64_t words) {
    b.extra = "\"by_wrong_cells\": [";
    for (int w = 0; w <= 24; w++) {
        Tally t0 = b.now;
        for (uint64_t i = 0; i < (w ? words : 100); i++) {
            Word c = all_ones();
            b.spread(c, w, CELLS);
            b.raw(c);
        }
        b.idle(DEC_LAT);
        b.extra += text("%s{\"wrong\": %d, \"words\": %llu, \"erased\": %llu, \"uecc\": %llu, \"given_out\": %llu}", w ? ", " : "", w,
                        (unsigned long long)(b.now.words - t0.words), (unsigned long long)(b.now.erased - t0.erased),
                        (unsigned long long)(b.now.uecc - t0.uecc), (unsigned long long)(b.now.ok - t0.ok));
    }
    b.extra += "]";
}
// All code words with at most 9 zeros in c[571:0], by the reference alone: the all-ones word with every
// set of three cells cleared, decoded up to six cells. The parity cell reads 1, which is right for 9 zeros
// (6 cells left) and wrong for 8 (5 cells left and the parity cell).
void t_closest(Bench &b, uint64_t) {
    std::set<vector<int>> found;
    Word base = all_ones();
    for (int i = 573; i < CELLS; i++) base.flip(i);
    for (int x = 0; x < N; x++)
        for (int y = x + 1; y < N; y++)
            for (int z = y + 1; z < N; z++) {
                Word w = base;
                w.flip(x), w.flip(y), w.flip(z);
                Answer a = b.ref.decode(w);
                if (a.kind != OK) continue;
                vector<int> zeros;
                for (int i = 0; i < N; i++)
                    if (!a.data.get(i)) zeros.push_back(i);
                if (zeros.size() <= 9) found.insert(zeros);
            }
    b.extra = "\"code_words_with_at_most_9_zeros\": [";
    std::set<vector<int>> want(CLOSE.begin(), CLOSE.end());
    for (auto &z : found) {
        string l;
        for (int i : z) l += text("%s%d", l.empty() ? "" : ", ", i);
        int away = int(z.size()) + (N - int(z.size()) + 1) % 2;      // from the erased word, in c[572:0]
        std::printf("  %zu zeros in cells %s: %d cells of c[572:0], %d of 576 from the erased word\n", z.size(), l.c_str(), away, away + 3);
        b.extra += text("%s{\"zero_cells\": [%s], \"cells_from_erased\": %d}", z == *found.begin() ? "" : ", ", l.c_str(), away + 3);
    }
    b.extra += "]";
    if (found != want) b.fail("list CLOSE");
    // and data that are nearly all ones: zeros of their code words, for every place of up to three zeros
    uint64_t ones = b.ref.remainder(Bench::cut(all_ones()));
    int least[4] = {N, N, N, N};
    auto zeros = [&](int k, uint64_t rem) { least[k] = std::min(least[k], k + 60 - __builtin_popcountll(rem)); };
    zeros(0, ones);
    for (int x = 0; x < K; x++) {
        uint64_t rx = ones ^ b.ref.rem_cell[x];
        zeros(1, rx);
        for (int y = x + 1; y < K; y++) {
            uint64_t ry = rx ^ b.ref.rem_cell[y];
            zeros(2, ry);
            for (int z = y + 1; z < K; z++) zeros(3, ry ^ b.ref.rem_cell[z]);
        }
    }
    std::printf("  data with 0, 1, 2, 3 zeros: at least %d, %d, %d, %d zeros in c[571:0]\n", least[0], least[1], least[2], least[3]);
    b.extra += text(", \"fewest_zeros_for_data_with_0_to_3_zeros\": [%d, %d, %d, %d]", least[0], least[1], least[2], least[3]);
}
// How often w wrong cells are taken for another code word, by the reference alone, against the estimate that
// every even word at least 14 away is a code word with probability 2^-60
double expected_mis(int w) {
    double sum = 0;
    for (int j = w % 2; j <= T; j += 2)         // cells that the decoder flips, o of them back
        for (int o = 0; o <= j && o <= w; o++)
            if (w + j - 2 * o >= 2 * T + 2)
                sum += std::exp(std::lgamma(w + 1) - std::lgamma(o + 1) - std::lgamma(w - o + 1) + std::lgamma(NP - w + 1) -
                                std::lgamma(j - o + 1) - std::lgamma(NP - w - j + o + 1));
    return sum / std::pow(2, 60);
}
Test theory(int w) {
    return [w](Bench &b, uint64_t words) {
        uint64_t mis = 0;
        for (uint64_t i = 0; i < words; i++) {
            Word c = b.ref.encode(b.rng.data()), good = c;
            int cells[32];
            for (int k = 0; k < w; k++) {
                do cells[k] = b.rng.below(NP);
                while (std::count(cells, cells + k, cells[k]));
                c.flip(cells[k]);
            }
            Answer a = b.ref.decode(c);
            if (a.kind != OK) continue;
            need(!a.data.same_data(good) || w <= T, "right by accident");
            mis++;
        }
        double e = expected_mis(w) * double(words);
        std::printf("  %d wrong cells, %llu words: %llu miscorrected, rate %.4g; estimate %.4g (%.1f words)\n", w, (unsigned long long)words,
                    (unsigned long long)mis, double(mis) / double(words), expected_mis(w), e);
        b.extra = text("\"reference_words\": %llu, \"reference_miscorrected\": %llu, \"rate\": %.6g, \"estimate\": %.6g",
                       (unsigned long long)words, (unsigned long long)mis, double(mis) / double(words), expected_mis(w));
    };
}

}  // namespace

int main(int argc, char **argv) {
    std::map<string, string> arg = {{"TESTS", ""}, {"WORDS", "0"}, {"SEED", "1"}, {"TAG_W", "8"}, {"OUT", ""}, {"STOP", ""}};
    for (int i = 1; i < argc; i++) {
        string s = argv[i];
        size_t e = s.find('=');
        if (e != string::npos) arg[s.substr(0, e)] = s.substr(e + 1);
    }
    TAG_W = std::stoi(arg["TAG_W"]);
    struct Entry {
        string name;
        Test run;
        uint64_t words;                         // default number of random words
        bool always = true;
    };
    vector<Entry> tests = {
        {"field", t_field, 0},          {"enc", t_enc, 50000},              {"single", t_single, 0},
        {"check", t_check, 0},          {"paths", t_paths, 0},              {"masks", t_masks, 20000},
        {"kinds", t_kinds, 0},          {"stalls", t_stalls, 0},            {"reset", t_reset, 0},
        {"erased", t_erased, 0},        {"pages", t_pages, 2000},           {"bursts", t_bursts, 0},
        {"double", t_double, 0},        {"w3", weight(3), 60000},           {"w4", weight(4), 60000},
        {"w5", weight(5), 60000},       {"w6", weight(6), 60000},           {"w7", weight(7), 200000},
        {"w8", weight(8), 100000},      {"w9", weight(9), 50000},           {"w10", weight(10), 50000},
        {"w11", weight(11), 50000},     {"w12", weight(12), 50000},         {"syndromes", t_syndromes, 50000},
        {"raw3e-3", raw_rate(3e-3), 100000}, {"raw1e-2", raw_rate(1e-2), 100000}, {"closest", t_closest, 0, false}};
    for (int w = 7; w <= 12; w++) tests.push_back({text("theory%d", w), theory(w), 10000000, false});
    std::set<string> only;
    for (size_t at = 0; at < arg["TESTS"].size();) {
        size_t e = arg["TESTS"].find(',', at);
        if (e == string::npos) e = arg["TESTS"].size();
        only.insert(arg["TESTS"].substr(at, e - at));
        at = e + 1;
    }
    for (auto &n : only) {
        bool known = false;
        for (auto &t : tests) known |= t.name == n;
        need(known, "no such test");
    }
    Bench b(std::stoull(arg["SEED"]));
    std::printf("reference: generator 0x%llx\n%-10s %10s %10s %10s %10s %9s %13s %6s\n", (unsigned long long)b.ref.g, "test", "encoded",
                "decoded", "right", "uecc", "erased", "miscorrected", "wrong");
    string json;
    uint64_t bad = 0;
    for (auto &t : tests) {
        if (only.empty() ? !t.always : !only.count(t.name)) continue;
        uint64_t words = std::stoull(arg["WORDS"]) ? std::stoull(arg["WORDS"]) : t.words, enc0 = b.enc_words;
        b.now = Tally();
        b.name = t.name;
        b.extra.clear();
        b.enc_too = false;
        b.t->e_valid = 0;
        t.run(b, words);
        b.enc_too = false;
        b.t->e_valid = 0;
        b.flush();
        Tally &n = b.now;
        std::printf("%-10s %10llu %10llu %10llu %10llu %9llu %13llu %6llu\n", t.name.c_str(), (unsigned long long)(b.enc_words - enc0),
                    (unsigned long long)n.words, (unsigned long long)(n.ok - n.mis), (unsigned long long)n.uecc,
                    (unsigned long long)n.erased, (unsigned long long)n.mis, (unsigned long long)n.bad);
        std::fflush(stdout);
        json += text("%s\"%s\": {\"words\": %llu, \"encoder_words\": %llu, \"right\": %llu, \"uecc\": %llu, \"erased\": %llu, "
                     "\"miscorrected\": %llu, \"wrong_answers\": %llu", json.empty() ? "" : ",\n ", t.name.c_str(),
                     (unsigned long long)n.words, (unsigned long long)(b.enc_words - enc0), (unsigned long long)(n.ok - n.mis),
                     (unsigned long long)n.uecc, (unsigned long long)n.erased, (unsigned long long)n.mis, (unsigned long long)n.bad);
        json += (b.extra.empty() ? "" : ", " + b.extra) + "}";
        bad += n.bad;
        if (bad && !arg["STOP"].empty()) break;
    }
    std::printf("%s, %llu cycles\n", bad ? "FAILED" : "all answers right", (unsigned long long)b.cyc);
    if (!arg["OUT"].empty()) {
        FILE *f = std::fopen(arg["OUT"].c_str(), "w");
        std::fprintf(f, "{%s}\n", json.c_str());
        std::fclose(f);
    }
    return bad != 0;
}
