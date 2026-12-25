// gate_pairs.cpp: a netlist of hbf_ecc_dec beside its RTL, clock by clock, on 64 independent streams of words at once.
//
//   gate_pairs <netlist.gates> [CLOCKS=2500] [BLOCKS=1] [SEED=1] [FAULTS=0]
//
// The netlist (plain gates, made by net2gates.py) is computed with one bit of a 64-bit number per stream, so 100,000 words take a minute and
// 100 MB, where the simulator for its text needs 1.3 GB for the build alone. The RTL is the model of Verilator; it runs through the
// 64 streams one after the other. At every clock all outputs of both are compared (tag and data, which have no reset, from the first answer of a stream
// on), and every answer is held against ind_ref.hpp, the second reference of the code. Words: 0 to 8 wrong cells of c[572:0], each number equally
// often; every tenth word something else (erased pages with 0 to 11 zeros, wrong marker cells, any cells). Streams differ in their idle cycles, which
// carry garbage, and every fourth has resets now and then. FAULTS=n: afterwards n runs with one gate of the netlist inverted; they must be seen.
#include <algorithm>
#include <cstring>
#include <deque>
#include <fstream>
#include <map>
#include <memory>
#include <set>
#include <sstream>
#include <string>
#include <unordered_map>
#include <vector>

#include "Vhbf_ecc_dec.h"
#include "ind_ref.hpp"
#include "verilated.h"

using namespace ind;
using std::string;
using std::vector;
typedef uint64_t U;

struct Net {
    struct Gate { int y, a, b; U ia, ib, io; };             // y = ((a ^ ia) & (b ^ ib)) ^ io; ia is not used for an exclusive or
    struct Flop { int q, d, c; U id; int s, r, first, last; };      // clock gates in front: en[first .. last-1]
    struct Icg { int clk, ena, se; };
    vector<Gate> gates;                                     // in the order of the signal
    vector<char> isxor;
    vector<Flop> flops;
    vector<int> en;
    vector<U> v, next;
    std::map<int, Icg> icg;
    std::unordered_map<string, int> id;
    vector<string> name;
    explicit Net(const char *path) {
        std::ifstream f(path);
        need(bool(f), "netlist file");
        vector<Gate> all;
        vector<char> kind;
        string line, x;
        int most = 0;
        while (std::getline(f, line)) {
            std::istringstream i(line.substr(1));
            int k[8] = {}, n = 0;
            if (line[0] == 'N') {
                i >> k[0];
                std::getline(i, x);
                if (int(name.size()) <= k[0]) name.resize(size_t(k[0]) + 1);
                name[size_t(k[0])] = x.substr(1);
                id[x.substr(1)] = k[0];
                most = std::max(most, k[0]);
                continue;
            }
            while (n < 8 && i >> k[n]) most = std::max(most, k[n]), n++;
            auto w = [](int b) { return b ? ~U(0) : U(0); };
            if (line[0] == '&') { need(n == 6, line.c_str()); all.push_back({k[0], k[1], k[2], w(k[3]), w(k[4]), w(k[5])}); kind.push_back(0); }
            else if (line[0] == '^') { need(n == 4, line.c_str()); all.push_back({k[0], k[1], k[2], 0, 0, w(k[3])}); kind.push_back(1); }
            else if (line[0] == 'D') { need(n == 6, line.c_str()); flops.push_back({k[0], k[1], k[3], w(k[2]), k[4], k[5], 0, 0}); }
            else if (line[0] == 'G') { need(n == 4, line.c_str()); icg[k[0]] = {k[1], k[2], k[3]}; }
            else need(false, line.c_str());
        }
        name.resize(size_t(most) + 1);
        vector<int> made(size_t(most) + 1, -1);
        for (size_t k = 0; k < all.size(); k++) { need(made[size_t(all[k].y)] < 0, "one driver"); made[size_t(all[k].y)] = int(k); }
        // the clock of every flip-flop: back through buffers, pairs of inverters and clock gates to clk
        need(id.count("clk"), "clk");
        for (auto &d : flops) {
            U turned = 0;
            d.first = int(en.size());
            for (int c = d.c; c != id["clk"];) {
                auto g = icg.find(c);
                if (g != icg.end()) { need(!turned, "clock gate behind an inverter"); en.push_back(g->second.ena); en.push_back(g->second.se); c = g->second.clk; continue; }
                need(made[size_t(c)] >= 0, "clock tree");
                const Gate &m = all[size_t(made[size_t(c)])];
                need(!kind[size_t(made[size_t(c)])] && m.b == 0 && !m.ib, "clock tree of buffers");
                turned ^= m.ia ^ m.io;
                c = m.a;
            }
            need(!turned, "rising edge");
            d.last = int(en.size());
        }
        vector<char> state(size_t(most) + 1, 0);
        vector<int> stack;
        for (auto &m : all) {
            stack.push_back(m.y);
            while (!stack.empty()) {
                size_t y = size_t(stack.back());
                int k = made[y];
                if (state[y] == 2 || k < 0) { state[y] = 2; stack.pop_back(); continue; }
                const Gate &g = all[size_t(k)];
                if (state[y] == 1) { gates.push_back(g); isxor.push_back(kind[size_t(k)]); state[y] = 2; stack.pop_back(); continue; }
                state[y] = 1;
                for (int z : {g.a, g.b})
                    if (state[size_t(z)] == 0) stack.push_back(z);
                    else need(state[size_t(z)] == 2 || made[size_t(z)] < 0, "no loop");
            }
        }
        v.assign(size_t(most) + 1, 0);
    }
    void eval() {
        U *p = v.data();
        p[0] = ~U(0);
        for (size_t k = 0; k < gates.size(); k++) {
            const Gate &g = gates[k];
            p[g.y] = isxor[k] ? p[g.a] ^ p[g.b] ^ g.io : ((p[g.a] ^ g.ia) & (p[g.b] ^ g.ib)) ^ g.io;
        }
    }
    void edge() {
        next.resize(flops.size());
        for (size_t i = 0; i < flops.size(); i++) {
            const Flop &x = flops[i];
            U e = ~U(0);
            for (int k = x.first; k < x.last; k += 2) e &= v[size_t(en[size_t(k)])] | v[size_t(en[size_t(k) + 1])];
            next[i] = ((v[size_t(x.d)] ^ x.id) & e) | (v[size_t(x.q)] & ~e);
        }
        for (size_t i = 0; i < flops.size(); i++) v[size_t(flops[i].q)] = next[i];
    }
    void reset() {                                          // after eval(): the nets at set and clear are known
        for (auto &x : flops) {
            if (x.s >= 0) v[size_t(x.q)] |= ~v[size_t(x.s)];
            if (x.r >= 0) v[size_t(x.q)] &= v[size_t(x.r)];
        }
    }
};

struct Dice {
    U s[2];
    explicit Dice(U seed) { s[0] = seed * 0x9e3779b97f4a7c15 + 1; s[1] = ~seed; for (int i = 0; i < 20; i++) next(); }
    U next() { U a = s[0], b = s[1]; s[0] = b; a ^= a << 23; s[1] = a ^ b ^ (a >> 18) ^ (b >> 5); return s[1] + b; }
    int below(int n) { return int((next() >> 32) * U(n) >> 32); }
};

constexpr int TW = 7, OUT = 6 + TW + K;                     // o_v, o_uecc, o_erased, o_ncorr[2:0], o_tag, o_data
struct In { Word code; uint8_t tag = 0, valid = 0, rst_n = 1; int8_t wrong = -1; };

int main(int argc, char **argv) {
    std::map<string, long> arg = {{"CLOCKS", 2500}, {"BLOCKS", 1}, {"SEED", 1}, {"FAULTS", 0}};
    for (int i = 2; i < argc; i++) { string s = argv[i]; size_t e = s.find('='); need(e != string::npos && arg.count(s.substr(0, e)), "setting"); arg[s.substr(0, e)] = std::stol(s.substr(e + 1)); }
    Net net(argv[1]);
    int icgs = int(net.icg.size()), gated = 0;
    for (auto &x : net.flops) gated += x.last > x.first;
    std::printf("netlist: %zu gates, %zu flip-flops, %d of them behind %d clock gates\n", net.gates.size(), net.flops.size(), gated, icgs);
    auto bus = [&](const char *n, int k) { vector<int> r; for (int i = 0; i < k; i++) { string x = k == 1 ? n : string(n) + "[" + std::to_string(i) + "]"; need(net.id.count(x), x.c_str()); r.push_back(net.id[x]); } return r; };
    vector<int> i_code = bus("code", CELLS), i_tag = bus("tag", TW), o;
    int i_v = bus("v", 1)[0], i_rst = bus("rst_n", 1)[0];
    for (auto &p : {std::make_pair("o_v", 1), {"o_uecc", 1}, {"o_erased", 1}, {"o_ncorr", 3}, {"o_tag", TW}, {"o_data", K}}) for (int x : bus(p.first, p.second)) o.push_back(x);
    Ref ref;
    Dice rng(static_cast<U>(arg["SEED"]));
    VerilatedContext ctx;
    ctx.randReset(2);
    ctx.randSeed(int(arg["SEED"]) + 1);
    Vhbf_ecc_dec t(&ctx);
    long n = arg["CLOCKS"], words = 0, by_weight[10] = {}, clocks = 0, differ = 0, bad_ref = 0, answers = 0, resets = 0;
    vector<vector<In>> in(64, vector<In>(size_t(n)));
    vector<U> want(static_cast<size_t>(n) * OUT, 0), care(static_cast<size_t>(n), 0);       // outputs of the RTL, one bit per stream; streams that have had an answer
    vector<U> start(net.name.size());
    t.clk = 0;                                              // power-up: the model of the RTL resets at a falling edge of rst_n, not at a level,
    t.rst_n = 1;                                            // so it has to see one before the first clock
    t.eval();
    int shown = 0;

    auto run_net = [&](bool stop) {                         // clocks at which the netlist differs from the RTL
        long d = 0;
        net.v = start;
        for (long c = 0; c < n; c++) {
            for (int b = 0; b < CELLS; b++) { U x = 0; for (int s = 0; s < 64; s++) x |= U(in[size_t(s)][size_t(c)].code.get(b)) << s; net.v[size_t(i_code[size_t(b)])] = x; }
            U rst = 0, val = 0, tag[TW] = {};
            for (int s = 0; s < 64; s++) { const In &x = in[size_t(s)][size_t(c)]; rst |= U(x.rst_n) << s; val |= U(x.valid) << s; for (int b = 0; b < TW; b++) tag[b] |= U(x.tag >> b & 1) << s; }
            net.v[size_t(i_rst)] = rst;
            net.v[size_t(i_v)] = val;
            for (int b = 0; b < TW; b++) net.v[size_t(i_tag[size_t(b)])] = tag[b];
            net.eval();
            if (~rst) net.reset(), net.eval();
            U bad = 0;
            for (int b = 0; b < OUT; b++) {
                U x = (net.v[size_t(o[size_t(b)])] ^ want[size_t(c) * OUT + size_t(b)]) & (b < 6 ? ~U(0) : care[size_t(c)]);
                bad |= x;
                if (x && !stop && shown < 40) {
                    shown++;
                    int s = __builtin_ctzll(x);
                    const In &y = in[size_t(s)][size_t(c)];
                    std::printf("  different: clock %ld, %d streams, first stream %d (o_v %d, rst_n %d there), output %s\n", c, __builtin_popcountll(x), s,
                                int(want[size_t(c) * OUT] >> s & 1), y.rst_n, net.name[size_t(o[size_t(b)])].c_str());
                }
            }
            d += __builtin_popcountll(bad);
            if (bad && stop) return d;
            net.edge();
            if (~rst) net.reset();                          // an edge does nothing while the reset is low
        }
        return d;
    };

    for (long block = 0; block < arg["BLOCKS"]; block++) {
        std::fill(want.begin(), want.end(), 0);
        std::fill(care.begin(), care.end(), 0);
        for (int s = 0; s < 64; s++) {
            int idle = (s % 4) * 15;                        // per cent of idle cycles: 0, 15, 30, 45
            long low = 3;                                   // clocks that the reset stays low
            struct Due { long at; Word code; int wrong; uint8_t tag; };
            std::deque<Due> due;
            bool seen = false;
            t.clk = 0;
            for (long c = 0; c < n; c++) {
                In &x = in[size_t(s)][size_t(c)];
                x = In();
                if (c > 20 && s % 4 == 3 && !low && rng.below(200) == 0) low = 1 + rng.below(3), resets++;
                x.rst_n = !low;
                if (low) low--;
                x.valid = rng.below(100) >= idle;
                x.tag = uint8_t(rng.next() & ((1 << TW) - 1));
                Word d;
                for (int i = 0; i < 8; i++) d.w[i] = rng.next();
                if (rng.below(40) == 0) d = rng.below(2) ? all_ones() : Word();
                d.w[8] = 0;
                x.code = ref.encode(d);
                int kind = rng.below(10);
                auto flip = [&](int k, int cells) { std::set<int> p; while (int(p.size()) < k) p.insert(rng.below(cells)); for (int q : p) x.code.flip(q); };
                if (kind || !x.valid) {
                    x.wrong = int8_t(rng.below(9));
                    flip(x.wrong, NP);
                    if (rng.below(4) == 0) x.code.flip(NP + rng.below(3));
                } else switch (rng.below(3)) {
                    case 0: x.code = all_ones(); flip(rng.below(12), NP); break;
                    case 1: x.code.w[8] ^= U(1 + rng.below(7)) << (NP - 512); break;
                    default: for (int i = 0; i < 9; i++) x.code.w[i] = rng.next();
                }
                std::memcpy(&t.code, x.code.w, 72);
                t.v = x.valid;
                t.tag = x.tag;
                t.rst_n = x.rst_n;
                t.eval();                                   // what the edge before has made of the registers, with the new inputs
                U bit = U(1) << s, *w = &want[size_t(c) * OUT];
                if (!x.rst_n) due.clear();
                bool now = !due.empty() && due.front().at == c;
                if (bool(t.o_v) != now) bad_ref++;
                if (t.o_v) {
                    seen = true;
                    answers++;
                    if (now) {
                        Due &q = due.front();
                        Answer a = ref.decode(q.code);
                        Word got;
                        std::memcpy(got.w, &t.o_data, 64);
                        if (q.wrong >= 0) need(a.kind == ERASED || (q.wrong <= T ? a.kind == OK && a.n == q.wrong : q.wrong > T + 1 || a.kind == UECC), "definition");
                        if (t.o_tag != q.tag || bool(t.o_uecc) != (a.kind == UECC) || bool(t.o_erased) != (a.kind == ERASED) || t.o_ncorr != (a.kind == OK ? a.n : 0) ||
                            (a.kind != UECC && !got.same_data(a.data))) bad_ref++;
                        words++;
                        by_weight[q.wrong < 0 ? 9 : q.wrong]++;
                        due.pop_front();
                    }
                }
                if (x.valid && x.rst_n) due.push_back({c + 9, x.code, x.wrong, x.tag});
                if (seen) care[size_t(c)] |= bit;
                if (t.o_v) w[0] |= bit;
                if (t.o_uecc) w[1] |= bit;
                if (t.o_erased) w[2] |= bit;
                for (int b = 0; b < 3; b++) if (t.o_ncorr >> b & 1) w[3 + b] |= bit;
                for (int b = 0; b < TW; b++) if (t.o_tag >> b & 1) w[6 + b] |= bit;
                U data[8];
                std::memcpy(data, &t.o_data, 64);
                for (int b = 0; b < K; b++) if (data[b / 64] >> (b % 64) & 1) w[6 + TW + b] |= bit;
                t.clk = 1;
                t.eval();
                t.clk = 0;
                t.eval();
            }
        }
        for (auto &x : start) x = rng.next();               // registers of the netlist start with anything
        long d = run_net(false);
        differ += d;
        clocks += 64 * n;
        std::printf("block %ld: %ld clocks, %ld words so far, %ld clocks with a difference, %ld answers against the reference\n", block, clocks, words, differ, bad_ref);
        std::fflush(stdout);
    }
    std::printf("words by number of wrong cells:");
    long few = 0;
    for (int w = 0; w < 9; w++) std::printf(" %d: %ld", w, by_weight[w]), few += by_weight[w];
    std::printf("; other kinds: %ld; %ld resets\n%ld words with 0 to 8 wrong cells, %ld clocks compared, %ld different, %ld wrong against the reference\n", by_weight[9], resets, few, clocks, differ, bad_ref);
    long found = 0, faults = arg["FAULTS"];
    for (long k = 0; k < faults; k++) {
        size_t g = size_t(rng.next() % net.gates.size());
        Net::Gate old = net.gates[g];
        (net.isxor[g] || rng.below(2) ? net.gates[g].io : rng.below(2) ? net.gates[g].ia : net.gates[g].ib) ^= ~U(0);
        long d = run_net(true);
        found += d > 0;
        if (!d) std::printf("  fault not seen: gate %s\n", net.name[size_t(old.y)].c_str());
        net.gates[g] = old;
    }
    if (faults) std::printf("%ld of %ld planted faults seen\n", found, faults);
    t.final();
    return differ || bad_ref;
}
