// same: are the outputs of two networks the same functions of the same inputs? For lec.py and lec_rtl.py, in front of ABC.
//   same <a.blif> <b.blif> <result> [processor seconds] [million nodes] [new_a.blif new_b.blif]
// ABC's cec proves two networks equal by finding equal places inside both. Trees of exclusive ors (error correction, CRC) that are nested in another order have
// none, and it computes for hours. So, each step a proof:
//   1. one graph of ANDs for both networks: what is built the same way is the same place in it;
//   2. every exclusive or is written as a sum of products (order and nesting do not count there, terms that come twice vanish) and built anew from the
//      sorted terms, the same way for both networks: now trees that were nested differently are the same place;
//   3. decision diagrams with the same order of the inputs: equal functions are the same node. First with the long sums of step 2 as free inputs (equal then
//      means equal for all values; different means nothing yet), then with the real inputs.
// Wide multiplexers and priorities grow out of hand in 3, and there ABC is good. What stays open goes there, rebuilt (new_a, new_b).
// Result, one line each: "same <n>", "differ <output> <inputs that are 1>", "open <output>".
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <ctime>
#include <fstream>
#include <iostream>
#include <iterator>
#include <sstream>
#include <string>
#include <unordered_map>
#include <vector>
using namespace std;
typedef uint32_t U; typedef uint64_t L; static const U NONE = ~0u;
static double now() { return (double)clock() / CLOCKS_PER_SEC; }             // processor seconds: the machine is shared

// ---- the graph; an edge is node * 2 + 1 if inverted, node 0 is the constant 0
struct And { U a, b; };
static vector<And> G{{0, 0}}; static vector<string> name{""}; static unordered_map<L, U> known; static unordered_map<string, U> input;
static bool is_input(U n) { return G[n].a == NONE; }
static U both(U a, U b) {
    if (a > b) swap(a, b);
    if (a == 0 || a == (b ^ 1)) return 0;
    if (a == 1 || a == b) return b;
    auto [it, fresh] = known.try_emplace((L)a << 32 | b, G.size()); if (fresh) G.push_back({a, b}); return it->second * 2;
}
static U either(U a, U b) { return both(both(a, b) ^ 1, both(a ^ 1, b ^ 1) ^ 1); }      // exclusive or

struct Net { vector<string> out; unordered_map<string, U> edge; };
static Net read(const char *path) {
    ifstream f(path); if (!f) { cerr << path << " cannot be read\n"; exit(2); }
    struct Table { vector<string> in, rows; }; unordered_map<string, Table> at; Net n; string line, more; Table *t = nullptr; vector<string> ins;
    auto words = [](const string &s) { vector<string> w; size_t i = 0; while ((i = s.find_first_not_of(" \t\r", i)) != string::npos) { size_t j = s.find_first_of(" \t\r", i); w.push_back(s.substr(i, j - i)); if (j == string::npos) break; i = j; } return w; };
    while (getline(f, line)) {
        while (!line.empty() && line.back() == '\\' && getline(f, more)) line.replace(line.size() - 1, 1, " " + more);
        if (line.empty() || line[0] == '#') continue;
        if (line[0] != '.') { t->rows.push_back(line); continue; }
        auto w = words(line); t = nullptr;
        if (w[0] == ".inputs") ins.insert(ins.end(), w.begin() + 1, w.end());
        else if (w[0] == ".outputs") n.out.insert(n.out.end(), w.begin() + 1, w.end());
        else if (w[0] == ".names") { t = &at[w.back()]; t->in.assign(w.begin() + 1, w.end() - 1); t->rows.clear(); }
        else if (w[0] != ".model" && w[0] != ".end") { cerr << path << ": " << w[0] << " is not known here\n"; exit(2); }
    }
    for (auto &x : ins) { auto [it, fresh] = input.try_emplace(x, G.size()); if (fresh) { G.push_back({NONE, (U)name.size()}); name.push_back(x); } n.edge[x] = it->second * 2; }
    vector<string> stack(n.out); size_t steps = 0;
    while (!stack.empty()) {
        string x = stack.back(); if (n.edge.count(x)) { stack.pop_back(); continue; }
        auto it = at.find(x); if (it == at.end()) { cerr << path << ": " << x << " has no driver\n"; exit(2); }
        bool ready = true; for (auto &y : it->second.in) if (!n.edge.count(y)) { stack.push_back(y); ready = false; }
        if (!ready) { if (++steps > 100000000 || stack.size() > 50000000) { cerr << path << ": loop\n"; exit(2); } continue; }
        U none = 1; bool on = true;                                    // none: no row fits
        for (auto &r : it->second.rows) {
            U e = 1; on = r[r.find_last_not_of(" \r")] == '1';
            for (size_t i = 0; i < it->second.in.size(); i++) if (r[i] != '-') e = both(e, n.edge[it->second.in[i]] ^ (r[i] == '0'));
            none = both(none, e ^ 1);
        }
        n.edge[x] = none ^ on; stack.pop_back();
    }
    return n;
}

// Three ANDs that make an exclusive or: this one is the last of them, the operands are those of its first branch
static bool parity(U n) {
    U a = G[n].a, b = G[n].b; if (!n || a == NONE || !(a & 1) || !(b & 1) || is_input(a >> 1) || is_input(b >> 1) || a == 1 || b == 1) return false;
    And p = G[a >> 1], q = G[b >> 1]; return (p.a == (q.a ^ 1) && p.b == (q.b ^ 1)) || (p.a == (q.b ^ 1) && p.b == (q.a ^ 1));
}
static And operands(U n) { return parity(n) ? G[G[n].a >> 1] : G[n]; }

// ---- sums of products. A product is a sorted list of letters, a sum a sorted list of products; every list is kept once: equal lists have the same number
struct Lists {
    vector<U> data; vector<L> at{0}; unordered_map<L, U> first; vector<U> next;
    U of(const vector<U> &w) {
        L h = 1469598103934665603ull; for (U x : w) { h = (h ^ x) * 0x9E3779B97F4A7C15ull; h ^= h >> 29; }
        auto [it, fresh] = first.try_emplace(h, NONE); for (U i = it->second; i != NONE; i = next[i]) if (size(i) == w.size() && equal(w.begin(), w.end(), begin(i))) return i;
        data.insert(data.end(), w.begin(), w.end()); at.push_back(data.size()); next.push_back(it->second); it->second = at.size() - 2; return it->second;
    }
    U size(U i) const { return at[i + 1] - at[i]; }
    const U *begin(U i) const { return data.data() + at[i]; }
    const U *end(U i) const { return data.data() + at[i + 1]; }
};
static Lists products, sums;                                           // product 0 is the empty one, 1; sum 0 is 0, sum 1 is 1
static vector<U> letter_of, meaning, sum_of, place_of;                 // letter that stands for a sum; what a letter stands for: input * 2 + 1 or sum * 2; sum of a node; edge of a sum
static const U LONG = 16, MOST = 4000, WIDE = 64;                      // a sum longer than this is not multiplied out, but gets a letter; a sum ends there; letters in a product
static U letter(U p) {
    if (letter_of.size() <= p) letter_of.resize(p * 2 + 2, NONE);
    if (letter_of[p] == NONE) { letter_of[p] = meaning.size(); meaning.push_back(p * 2); }
    return products.of({letter_of[p]});
}
static U add(U p, U q) {
    if (sums.size(p) + sums.size(q) > MOST) { if (sums.size(p) > LONG) p = sums.of({letter(p)}); if (sums.size(q) > LONG) q = sums.of({letter(q)}); }
    vector<U> r; set_symmetric_difference(sums.begin(p), sums.end(p), sums.begin(q), sums.end(q), back_inserter(r)); return sums.of(r);
}
static U times(U m, U n) { if (!m) return n; if (!n) return m; vector<U> r; set_union(products.begin(m), products.end(m), products.begin(n), products.end(n), back_inserter(r)); return products.of(r); }
static U multiply(U p, U q) {
    if (p == 0 || q == 0) return 0;
    if (p == 1 || p == q) return q;
    if (q == 1) return p;
    auto shorter = [](U s) { if (sums.size(s) > LONG) return sums.of({letter(s)}); for (const U *m = sums.begin(s); m != sums.end(s); m++) if (products.size(*m) > WIDE) return sums.of({letter(s)}); return s; };
    p = shorter(p); q = shorter(q); vector<U> x(sums.begin(p), sums.end(p)), y(sums.begin(q), sums.end(q)), r, s; for (U m : x) for (U n : y) r.push_back(times(m, n));
    sort(r.begin(), r.end()); for (size_t i = 0; i < r.size();) { size_t j = i; while (j < r.size() && r[j] == r[i]) j++; if ((j - i) & 1) s.push_back(r[i]); i = j; }
    return sums.of(s);
}
static U sum(U edge) {
    vector<U> stack{edge >> 1};
    while (!stack.empty()) {
        U n = stack.back(); if (sum_of[n] != NONE) { stack.pop_back(); continue; }
        if (n == 0) sum_of[n] = 0;
        else if (is_input(n)) { meaning.push_back(n * 2 + 1); sum_of[n] = sums.of({products.of({(U)meaning.size() - 1})}); }
        else {
            And g = operands(n); U x = g.a >> 1, y = g.b >> 1;
            if (sum_of[x] == NONE || sum_of[y] == NONE) { if (sum_of[y] == NONE) stack.push_back(y); if (sum_of[x] == NONE) stack.push_back(x); continue; }
            U f = g.a & 1 ? add(sum_of[x], 1) : sum_of[x], h = g.b & 1 ? add(sum_of[y], 1) : sum_of[y]; sum_of[n] = parity(n) ? add(f, h) : multiply(f, h);
        }
        stack.pop_back();
    }
    return edge & 1 ? add(sum_of[edge >> 1], 1) : sum_of[edge >> 1];
}

// ---- the graph anew: exclusive ors from their sums, everything else as it was
static vector<char> long_sum;                                          // by node: a long sum built here
static U place(U p) {                                                  // of a sum; not deep: a letter stands for a sum that was there before
    if (p < 2) return p;
    if (place_of.size() <= p) place_of.resize(p * 2 + 2, NONE);
    if (place_of[p] != NONE) return place_of[p];
    vector<U> w(sums.begin(p), sums.end(p)); U r;
    if (w[0] == 0) { w.erase(w.begin()); r = place(sums.of(w)) ^ 1; }  // with a constant 1: the inverse of the rest
    else {
        vector<U> e;
        for (U m : w) { U x = 1; for (U i = 0; i < products.size(m); i++) { U v = meaning[*(products.begin(m) + i)]; x = both(x, v & 1 ? v ^ 1 : place(v / 2)); } e.push_back(x); }
        while (e.size() > 1) { size_t k = 0; for (size_t i = 0; i < e.size(); i += 2) e[k++] = i + 1 < e.size() ? either(e[i], e[i + 1]) : e[i]; e.resize(k); }
        r = e[0]; if (w.size() > LONG) { if (long_sum.size() <= r >> 1) long_sum.resize(r + 2); long_sum[r >> 1] = 1; }
    }
    if (place_of.size() <= p) place_of.resize(p * 2 + 2, NONE);
    return place_of[p] = r;
}
static vector<U> again;
static U rebuilt(U edge) {
    vector<U> stack{edge >> 1};
    while (!stack.empty()) {
        U n = stack.back(); if (again[n] != NONE) { stack.pop_back(); continue; }
        if (n == 0 || is_input(n)) again[n] = n * 2;
        else if (parity(n)) again[n] = place(sum(n * 2));
        else {
            U a = G[n].a, b = G[n].b; if (again[a >> 1] == NONE || again[b >> 1] == NONE) { if (again[a >> 1] == NONE) stack.push_back(a >> 1); if (again[b >> 1] == NONE) stack.push_back(b >> 1); continue; }
            again[n] = both(again[a >> 1] ^ (a & 1), again[b >> 1] ^ (b & 1));
        }
        stack.pop_back();
    }
    return again[edge >> 1] ^ (edge & 1);
}

// ---- decision diagrams: edge = node * 2 + 1 if inverted, node 0 is the constant 1, the branch for 1 is never inverted
struct Node { U level, hi, lo, next; };
struct Full {};
struct Memo { U f, g, r, round; };
static vector<Node> B; static vector<U> table; static vector<Memo> memo; static size_t most; static double stop; static U round_no = 0;
static U &slot(U level, U hi, U lo) { return table[(level * 0x9E3779B97F4A7C15ull ^ hi * 0xC2B2AE3D27D4EB4Full ^ lo * 0x165667B19E3779F9ull) >> 42]; }
static U node(U level, U hi, U lo) {
    if (hi == lo) return hi;
    U inv = hi & 1; hi ^= inv; lo ^= inv; U &b = slot(level, hi, lo);
    for (U i = b; i; i = B[i].next) if (B[i].level == level && B[i].hi == hi && B[i].lo == lo) return i * 2 | inv;
    if (B.size() >= most || ((B.size() & 0xffff) == 0 && now() > stop)) throw Full();
    B.push_back({level, hi, lo, b}); b = B.size() - 1; return b * 2 | inv;
}
template <int XOR> static U apply(U f, U g) {
    U inv = 0;
    if (XOR) { inv = (f ^ g) & 1; f &= ~1u; g &= ~1u; if (f == g) return 1 ^ inv; if (f == 0) return g ^ 1 ^ inv; if (g == 0) return f ^ 1 ^ inv; }
    else { if (f == 1 || g == 1 || f == (g ^ 1)) return 1; if (f == 0 || f == g) return g; if (g == 0) return f; }
    if (f > g) swap(f, g);
    size_t at = ((f * 0x9E3779B97F4A7C15ull ^ g * 0xC2B2AE3D27D4EB4Full) + XOR) >> 43; Memo &m = memo[at]; if (m.round == round_no && m.f == (f << 1 | XOR) && m.g == g) return m.r ^ inv;
    Node a = B[f >> 1], b = B[g >> 1]; U l = min(a.level, b.level), fi = f & 1, gi = g & 1;
    U hi = apply<XOR>(a.level == l ? a.hi ^ fi : f, b.level == l ? b.hi ^ gi : g), lo = apply<XOR>(a.level == l ? a.lo ^ fi : f, b.level == l ? b.lo ^ gi : g), r = node(l, hi, lo);
    memo[at] = {f << 1 | XOR, g, r, round_no}; return r ^ inv;
}
// of a place in the graph. An input gets its level when it is met for the first time, the shorter branch first: a multiplexer asks its select before its data
static vector<U> done, depth, at_level, diagram; static bool cut_long = false;
static void fresh() {
    if (table.empty()) { table.resize(1 << 22); memo.resize(1 << 21); }
    for (size_t i = 1; i < B.size(); i++) slot(B[i].level, B[i].hi, B[i].lo) = 0;            // only what was used, it happens for thousands of small ones
    B.assign(1, {NONE, 0, 0, 0}); round_no++; at_level.clear();
}
static U draw(U edge) {
    vector<U> stack{edge >> 1};
    while (!stack.empty()) {
        U n = stack.back(); if (done[n] == round_no) { stack.pop_back(); continue; }
        if (n == 0) diagram[n] = 1;
        else if (is_input(n) || (cut_long && n < long_sum.size() && long_sum[n])) { diagram[n] = node(at_level.size(), 0, 1); at_level.push_back(n); }
        else {
            And g = operands(n); U x = g.a >> 1, y = g.b >> 1; if (depth[x] > depth[y]) swap(x, y);
            if (done[x] != round_no || done[y] != round_no) { if (done[y] != round_no) stack.push_back(y); if (done[x] != round_no) stack.push_back(x); continue; }
            U f = diagram[g.a >> 1] ^ (g.a & 1), h = diagram[g.b >> 1] ^ (g.b & 1); diagram[n] = parity(n) ? apply<1>(f, h) : apply<0>(f, h);
        }
        done[n] = round_no; stack.pop_back();
    }
    return diagram[edge >> 1] ^ (edge & 1);
}

struct Pair { string out; U x, y; };
static void write(const char *path, const vector<Pair> &open, bool second) {      // the networks of the open outputs, for ABC
    ofstream f(path); vector<char> seen(G.size()); vector<U> stack; f << ".model open\n.inputs"; for (size_t i = 1; i < name.size(); i++) f << " " << name[i]; f << "\n.outputs"; for (auto &p : open) f << " " << p.out; f << "\n";
    auto net = [](U n) { return is_input(n) ? name[G[n].b] : "n" + to_string(n); };
    for (auto &p : open) { U e = second ? p.y : p.x; stack.push_back(e >> 1); f << ".names " << net(e >> 1) << " " << p.out << "\n" << (e & 1 ? "0 1\n" : "1 1\n"); }
    while (!stack.empty()) {
        U n = stack.back(); stack.pop_back(); if (seen[n] || is_input(n)) continue;
        seen[n] = 1; if (!n) { f << ".names n0\n"; continue; }
        f << ".names " << net(G[n].a >> 1) << " " << net(G[n].b >> 1) << " n" << n << "\n" << (G[n].a & 1 ? '0' : '1') << (G[n].b & 1 ? '0' : '1') << " 1\n"; stack.push_back(G[n].a >> 1); stack.push_back(G[n].b >> 1);
    }
    f << ".end\n";
}

int main(int argc, char **argv) {
    if (argc < 4) return 2;
    ios::sync_with_stdio(false); double t0 = now(); stop = t0 + (argc > 4 ? atof(argv[4]) : 600); size_t limit = (argc > 5 ? atof(argv[5]) : 4) * 1e6;
    auto say = [&](const string &s) { fprintf(stderr, "%.0f s  %s\n", now() - t0, s.c_str()); };
    Net a = read(argv[1]), b = read(argv[2]); ofstream out(argv[3]); size_t total = a.out.size(), differ = 0; vector<Pair> open; vector<size_t> way(4);
    for (auto &o : a.out) if (auto it = b.edge.find(o); it == b.edge.end()) { out << "differ " << o << " only in the first\n"; differ++; } else if (a.edge[o] == it->second) way[0]++; else open.push_back({o, a.edge[o], it->second});
    say(to_string(G.size()) + " ANDs, " + to_string(way[0]) + " of " + to_string(total) + " the same place");
    auto filter = [&](auto keep) { vector<Pair> rest; for (auto &p : open) if (keep(p)) rest.push_back(p); open.swap(rest); };
    // random patterns, rare ones and rare zeros as well: a difference that they show needs no proof
    vector<L> v(G.size()); L s = 88172645463325252ull; auto rnd = [&] { s ^= s << 13; s ^= s >> 7; return s ^= s << 17; };
    for (int k = 0; k < 32; k++) {
        for (size_t i = 1; i < G.size(); i++) if (is_input(i)) { L x = rnd(); for (int j = 0; j < (k & 3) * 2; j++) x &= rnd(); v[i] = k & 4 ? ~x : x; } else v[i] = (v[G[i].a >> 1] ^ -(L)(G[i].a & 1)) & (v[G[i].b >> 1] ^ -(L)(G[i].b & 1));
        filter([&](Pair &p) { bool same = (v[p.x >> 1] ^ -(L)(p.x & 1)) == (v[p.y >> 1] ^ -(L)(p.y & 1)); if (!same) { out << "differ " << p.out << " (random pattern)\n"; differ++; } return same; });
    }
    say(to_string(differ) + " differ under random patterns");
    products.of({}); sums.of({}); sums.of({0}); size_t old = G.size(); sum_of.assign(old, NONE); again.assign(old, NONE);
    for (auto &p : open) { p.x = rebuilt(p.x); p.y = rebuilt(p.y); }
    filter([&](Pair &p) { way[1] += p.x == p.y; return p.x != p.y; }); say(to_string(G.size() - old) + " places anew, " + to_string(sums.at.size()) + " sums: " + to_string(way[1]) + " more are the same place");
    done.assign(G.size(), 0); diagram.resize(G.size()); depth.assign(G.size(), 0); long_sum.resize(G.size());
    for (size_t i = 1; i < G.size(); i++) if (!is_input(i)) depth[i] = 1 + max(depth[G[i].a >> 1], depth[G[i].b >> 1]);
    // round by round with more room: long sums as inputs; the real inputs. Within a round the diagrams stay for the next output as long as there is room
    for (auto [cut, room] : vector<pair<bool, size_t>>{{true, 30000}, {false, 30000}, {true, limit / 4}, {false, limit}}) {
        cut_long = cut; size_t before = way[2] + way[3]; fresh(); int in_vain = 0;
        filter([&](Pair &p) {
            if (now() > stop || in_vain > 40) return true;               // a kind of function that this way does not get
            for (int turn = 0; turn < 2; turn++) {
                try {
                    if (turn || B.size() > 6000000) fresh();
                    most = B.size() + room; U f = draw(p.x), g = draw(p.y), d = apply<1>(f, g); if (d == 1) { way[cut ? 2 : 3]++; in_vain = 0; return false; }
                    if (cut) return true;
                    differ++; out << "differ " << p.out; while (d > 1) { Node n = B[d >> 1]; U hi = n.hi ^ (d & 1); if (hi != 1) { out << " " << name[G[at_level[n.level]].b]; d = hi; } else d = n.lo ^ (d & 1); } out << "\n"; return false;
                } catch (Full &) { if (room <= 30000) break; }
            }
            if (room > 30000) in_vain++;
            return true; });
        say("diagrams, " + string(cut ? "long sums as inputs, " : "") + "room " + to_string(room) + ": " + to_string(way[2] + way[3] - before) + " more, " + to_string(open.size()) + " open");
    }
    for (auto &p : open) out << "open " << p.out << "\n";
    out << "same " << way[0] + way[1] + way[2] + way[3] << "\n"; if (argc > 7 && open.size()) { write(argv[6], open, false); write(argv[7], open, true); }
    printf("%zu functions: %zu equal (%zu the same place, %zu with exclusive ors in order, %zu and %zu by diagrams), %zu differ, %zu open, %.0f s\n", total, way[0] + way[1] + way[2] + way[3], way[0], way[1], way[2], way[3], differ, open.size(), now() - t0);
    return differ ? 1 : 0;
}
