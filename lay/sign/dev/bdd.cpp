// bdd: are the outputs of two networks the same functions of the same inputs? For lec.py and lec_rtl.py, in front of ABC.
//   bdd <a.blif> <b.blif> <result> [million nodes for a function with many exclusive ors] [seconds]
// ABC's cec proves two networks equal by finding equal places inside both. Parity trees (error correction, CRC) that are nested in another order have none,
// and it computes for hours. A decision diagram (BDD) of a parity over 572 bits has 572 nodes, whatever the order. So every output gets a diagram here, made
// from both networks with the same order of the inputs: equal functions are the same node. Wide multiplexers and priorities grow out of hand that way, and there
// ABC is good; so only functions with many exclusive ors in them get much room. What stays open goes to ABC.
// Result, one line each: "same <n>", "differ <output> <inputs that are 1>", "open <output>".
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <unordered_map>
#include <vector>
using namespace std;
typedef uint32_t U; typedef uint64_t L;
static double now() { return chrono::duration<double>(chrono::steady_clock::now().time_since_epoch()).count(); }

// ---- both networks in one graph of ANDs; an edge is node * 2 + 1 if inverted, node 0 is the constant 0. Equal places are one node from the start.
struct And { U a, b; };
static vector<And> G{{0, 0}}; static unordered_map<L, U> known; static unordered_map<string, U> input; static vector<string> name{""}; static const U IN = ~0u;
static U both(U a, U b) {
    if (a > b) swap(a, b);
    if (a == 0 || a == (b ^ 1)) return 0;
    if (a == 1 || a == b) return b;
    auto [it, fresh] = known.try_emplace((L)a << 32 | b, G.size()); if (fresh) { G.push_back({a, b}); name.emplace_back(); } return it->second * 2;
}

struct Net { vector<string> out; unordered_map<string, U> edge; };
static Net read(const char *path) {
    ifstream f(path); if (!f) { cerr << path << " cannot be read\n"; exit(2); }
    struct Table { vector<string> in; vector<string> rows; }; unordered_map<string, Table> at; Net n; string line, more; Table *t = nullptr; vector<string> ins;
    auto words = [](const string &s) { istringstream q(s); vector<string> w; string x; while (q >> x) w.push_back(x); return w; };
    while (getline(f, line)) {
        while (!line.empty() && line.back() == '\\' && getline(f, more)) line = line.substr(0, line.size() - 1) + " " + more;
        if (line.empty() || line[0] == '#') continue;
        if (line[0] != '.') { t->rows.push_back(line); continue; }
        auto w = words(line); t = nullptr;
        if (w[0] == ".inputs") ins.insert(ins.end(), w.begin() + 1, w.end());
        else if (w[0] == ".outputs") n.out.insert(n.out.end(), w.begin() + 1, w.end());
        else if (w[0] == ".names") { t = &at[w.back()]; t->in.assign(w.begin() + 1, w.end() - 1); t->rows.clear(); }
        else if (w[0] != ".model" && w[0] != ".end") { cerr << path << ": " << w[0] << " is not known here\n"; exit(2); }
    }
    for (auto &x : ins) { auto [it, fresh] = input.try_emplace(x, G.size()); if (fresh) { G.push_back({IN, 0}); name.push_back(x); } n.edge[x] = it->second * 2; }
    vector<string> stack(n.out);
    while (!stack.empty()) {
        string x = stack.back(); if (n.edge.count(x)) { stack.pop_back(); continue; }
        auto it = at.find(x); if (it == at.end()) { cerr << path << ": " << x << " has no driver\n"; exit(2); }
        bool ready = true; for (auto &y : it->second.in) if (!n.edge.count(y)) { stack.push_back(y); ready = false; }
        if (!ready) { if (stack.size() > 50000000) { cerr << path << ": loop\n"; exit(2); } continue; }
        U none = 1; bool on = true;                                    // none: no row fits
        for (auto &r : it->second.rows) {
            U e = 1; size_t k = r.find_last_not_of(" \r"); on = r[k] == '1';
            for (size_t i = 0; i < it->second.in.size(); i++) if (r[i] != '-') e = both(e, n.edge[it->second.in[i]] ^ (r[i] == '0'));
            none = both(none, e ^ 1);
        }
        n.edge[x] = none ^ on; stack.pop_back();
    }
    return n;
}

// ---- decision diagrams: edge = node * 2 + 1 if inverted, node 0 is the constant 1, the branch for 1 is never inverted
struct Node { U level, hi, lo, next; };
struct Full {};
static vector<Node> B; static vector<U> table; struct Memo { U f, g, r, round; }; static vector<Memo> memo; static size_t most; static double stop; static U round_no = 0;
static U &place(U level, U hi, U lo) { return table[(level * 0x9E3779B97F4A7C15ull ^ hi * 0xC2B2AE3D27D4EB4Full ^ lo * 0x165667B19E3779F9ull) >> 42]; }
static void empty() {
    if (table.empty()) { table.resize(1 << 22); memo.resize(1 << 21); }
    for (size_t i = 1; i < B.size(); i++) place(B[i].level, B[i].hi, B[i].lo) = 0;          // only what was used, it happens for thousands of small ones
    B.assign(1, {~0u, 0, 0, 0});
}
static U node(U level, U hi, U lo) {
    if (hi == lo) return hi;
    U inv = hi & 1; hi ^= inv; lo ^= inv; U &b = place(level, hi, lo);
    for (U i = b; i; i = B[i].next) if (B[i].level == level && B[i].hi == hi && B[i].lo == lo) return i * 2 | inv;
    if (B.size() >= most || ((B.size() & 0xffff) == 0 && now() > stop)) throw Full();
    B.push_back({level, hi, lo, b}); b = B.size() - 1; return b * 2 | inv;
}
template <int XOR> static U apply(U f, U g) {
    U inv = 0;
    if (XOR) { inv = (f ^ g) & 1; f &= ~1u; g &= ~1u; if (f == g) return 1 ^ inv; if (f == 0) return g ^ 1 ^ inv; if (g == 0) return f ^ 1 ^ inv; }
    else { if (f == 1 || g == 1 || f == (g ^ 1)) return 1; if (f == 0 || f == g) return g; if (g == 0) return f; }
    if (f > g) swap(f, g);
    Memo &m = memo[((f * 0x9E3779B97F4A7C15ull ^ g * 0xC2B2AE3D27D4EB4Full) + XOR) >> 43]; if (m.round == round_no && m.f == (f << 1 | XOR) && m.g == g) return m.r ^ inv;
    Node a = B[f >> 1], b = B[g >> 1]; U l = min(a.level, b.level), fi = f & 1, gi = g & 1;
    U hi = apply<XOR>(a.level == l ? a.hi ^ fi : f, b.level == l ? b.hi ^ gi : g), lo = apply<XOR>(a.level == l ? a.lo ^ fi : f, b.level == l ? b.lo ^ gi : g), r = node(l, hi, lo);
    memo[((f * 0x9E3779B97F4A7C15ull ^ g * 0xC2B2AE3D27D4EB4Full) + XOR) >> 43] = {f << 1 | XOR, g, r, round_no}; return r ^ inv;
}

// ---- diagrams of places in the graph. An input gets its level when it is met for the first time, the shorter branch first: a multiplexer asks its select before its data
static vector<U> done, depth, at_level, seen; static vector<U> diagram, parity;      // parity: this AND is the last of three that make an exclusive or
static U look = 0;
static void prepare() {
    done.assign(G.size(), 0); seen.assign(G.size(), 0); diagram.resize(G.size()); depth.assign(G.size(), 0); parity.assign(G.size(), 0);
    for (size_t i = 1; i < G.size(); i++) if (G[i].a != IN) {
        U a = G[i].a, b = G[i].b; depth[i] = 1 + max(depth[a >> 1], depth[b >> 1]);
        if ((a & 1) && (b & 1) && G[a >> 1].a != IN && G[b >> 1].a != IN) { And p = G[a >> 1], q = G[b >> 1]; parity[i] = (p.a == (q.a ^ 1) && p.b == (q.b ^ 1)) || (p.a == (q.b ^ 1) && p.b == (q.a ^ 1)); }
    }
}
static U draw(U edge) {
    vector<U> stack{edge >> 1};
    while (!stack.empty()) {
        U n = stack.back(); if (done[n] == round_no) { stack.pop_back(); continue; }
        if (n == 0) diagram[n] = 1;
        else if (G[n].a == IN) { diagram[n] = node(at_level.size(), 0, 1); at_level.push_back(n); }
        else {
            And g = parity[n] ? G[G[n].a >> 1] : G[n]; U x = g.a >> 1, y = g.b >> 1; if (depth[x] > depth[y]) swap(x, y);
            if (done[x] != round_no || done[y] != round_no) { if (done[y] != round_no) stack.push_back(y); if (done[x] != round_no) stack.push_back(x); continue; }
            U f = diagram[g.a >> 1] ^ (g.a & 1), h = diagram[g.b >> 1] ^ (g.b & 1); diagram[n] = parity[n] ? apply<1>(f, h) : apply<0>(f, h);
        }
        done[n] = round_no; stack.pop_back();
    }
    return diagram[edge >> 1] ^ (edge & 1);
}
static void fresh() { empty(); round_no++; at_level.clear(); }
static size_t parities(U x, U y) {                                    // exclusive ors in front of both
    size_t k = 0; vector<U> stack{x >> 1, y >> 1}; look++;
    while (!stack.empty()) { U n = stack.back(); stack.pop_back(); if (seen[n] == look) continue; seen[n] = look; if (!n || G[n].a == IN) continue; k += parity[n]; stack.push_back(G[n].a >> 1); stack.push_back(G[n].b >> 1); }
    return k;
}

int main(int argc, char **argv) {
    if (argc < 4) return 2;
    ios::sync_with_stdio(false); size_t limit = (argc > 4 ? atof(argv[4]) : 6) * 1e6; double t0 = now(); stop = t0 + (argc > 5 ? atof(argv[5]) : 600);
    Net a = read(argv[1]), b = read(argv[2]); ofstream out(argv[3]); prepare(); size_t same = 0, places = 0, drawn = 0, open = 0, differ = 0; vector<string> left;
    // patterns first: a difference that random values show needs no diagram. Rare ones and rare zeros as well.
    vector<L> v(G.size()); L s = 88172645463325252ull; auto rnd = [&] { s ^= s << 13; s ^= s >> 7; return s ^= s << 17; }; unordered_map<string, char> bad;
    for (int k = 0; k < 32; k++) {
        for (size_t i = 1; i < G.size(); i++) if (G[i].a == IN) { L x = rnd(); for (int j = 0; j < (k & 3) * 2; j++) x &= rnd(); v[i] = k & 4 ? ~x : x; } else v[i] = (v[G[i].a >> 1] ^ -(L)(G[i].a & 1)) & (v[G[i].b >> 1] ^ -(L)(G[i].b & 1));
        for (auto &o : a.out) if (auto it = b.edge.find(o); it != b.edge.end() && !bad.count(o)) { U x = a.edge[o], y = it->second; if ((v[x >> 1] ^ -(L)(x & 1)) != (v[y >> 1] ^ -(L)(y & 1))) { bad[o] = 1; out << "differ " << o << " (random pattern)\n"; differ++; } }
    }
    const size_t LITTLE = 60000, ROOM = 4000000, MANY = 24;             // nodes for any function; nodes kept from one to the next; exclusive ors that make it worth more
    fresh();
    for (auto &o : a.out) {
        auto it = b.edge.find(o); if (it == b.edge.end()) { out << "differ " << o << " only in the first\n"; differ++; continue; }
        U x = a.edge[o], y = it->second; if (bad.count(o)) continue;
        if (x == y) { same++; places++; continue; }
        bool decided = false;
        // with the diagrams of the outputs before; alone; alone, with the order that the second network suggests
        for (int turn = 0; turn < 3 && !decided && now() < stop; turn++) {
            if (turn == 1 && parities(x, y) < MANY) break;
            try {
                if (turn || B.size() > ROOM) fresh();
                most = turn ? limit : B.size() + LITTLE; U f, g; if (turn < 2) { f = draw(x); g = draw(y); } else { g = draw(y); f = draw(x); }
                U d = apply<1>(f, g); decided = true;
                if (d == 1) { same++; drawn++; }
                else { differ++; out << "differ " << o; while (d > 1) { Node n = B[d >> 1]; U hi = n.hi ^ (d & 1); if (hi != 1) { out << " " << name[at_level[n.level]]; d = hi; } else d = n.lo ^ (d & 1); } out << "\n"; }
            } catch (Full &) { if (turn) fresh(); }
        }
        if (!decided) { out << "open " << o << "\n"; open++; }
    }
    out << "same " << same << "\n"; printf("%zu functions: %zu equal (%zu the same place, %zu by diagram), %zu differ, %zu open; %zu ANDs, %.0f s\n", a.out.size(), same, places, drawn, differ, open, G.size(), now() - t0);
    return differ ? 1 : 0;
}
