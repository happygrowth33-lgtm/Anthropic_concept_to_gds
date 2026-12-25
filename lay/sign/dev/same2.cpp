// same: are the outputs of two networks the same functions of the same inputs? For lec.py and lec_rtl.py, in front of ABC.
//   same <a.blif> <b.blif> <result> [seconds] [million nodes] [new_a.blif new_b.blif]
// ABC's cec proves two networks equal by finding equal places inside both. Trees of exclusive ors (error correction, CRC) that are nested in another order have
// none, and it computes for hours. So, each step a proof:
//   1. one graph of ANDs for both networks: what is built the same way is the same place in it;
//   2. every exclusive or is written as a sum of products (order and nesting do not count there, terms that come twice vanish) and built anew from the
//      sorted terms, the same way for both networks: now trees that were nested differently are the same place;
//   3. the graph is built anew from the inputs up. A place that gives the same values as an earlier one for 1,024 random patterns is compared with it: all values
//      at a cut of few wires below both, equal sums, or a small decision diagram over a wider cut. What is proved equal becomes one place, so the next
//      comparison above starts from places that both networks share;
//   4. outputs: all values of up to 24 inputs; decision diagrams, first with the long sums as free inputs (equal then means equal for all values; different
//      means nothing yet), then with the real inputs.
// What stays open goes to ABC, rebuilt (new_a, new_b).
// Result, one line each: "same <n>", "differ <output> <inputs that are 1>", "open <output>".
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <functional>
#include <iostream>
#include <iterator>
#include <sstream>
#include <string>
#include <unordered_map>
#include <vector>
using namespace std;
typedef uint32_t U; typedef uint64_t L; static const U NONE = ~0u;
static double now() { return chrono::duration<double>(chrono::steady_clock::now().time_since_epoch()).count(); }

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
static vector<char> long_sum;                                          // by node: a long sum built here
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
    vector<U> stack{edge >> 1}; if (sum_of.size() < G.size()) { sum_of.resize(G.size() * 3 / 2 + 2, NONE); long_sum.resize(sum_of.size()); }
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

// ---- exclusive ors built from their sums
static void room_for(U n) { if (sum_of.size() <= n) { sum_of.resize(n * 2 + 2, NONE); long_sum.resize(n * 2 + 2); } }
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
        r = e[0]; room_for(r >> 1); if (w.size() > LONG) long_sum[r >> 1] = 1;
        if (sum_of[r >> 1] == NONE) sum_of[r >> 1] = r & 1 ? add(p, 1) : p;
    }
    if (place_of.size() <= p) place_of.resize(p * 2 + 2, NONE);
    return place_of[p] = r;
}

// ---- ANDs. "All of these sums are 1" is a system of linear equations between products: x = 1 and y = 1 says the same as x = 1 and x + y = 0, and a synthesis
// that looks for early arrivals makes one from the other. So every AND is kept as its reduced system: the same system is the same place
static Lists systems; static vector<U> system_of, place_of_system;     // by edge; by system
static U system(U e) {
    if (system_of.size() <= e) system_of.resize(e * 2 + 2, NONE);
    if (system_of[e] == NONE) { U s = e == 1 ? systems.of({}) : systems.of({sum(e)}); system_of[e] = s; }
    return system_of[e];
}
static U join(U e, U f) {                                              // the place of e AND f
    if (e == 0 || f == 0 || e == (f ^ 1)) return 0;
    if (e == 1 || e == f) return f;
    if (f == 1) return e;
    U a = system(e), b = system(f); vector<U> all(systems.begin(a), systems.end(a)); all.insert(all.end(), systems.begin(b), systems.end(b)); sort(all.begin(), all.end()); all.erase(unique(all.begin(), all.end()), all.end());
    if (all.size() > 80) { room_for(e >> 1); room_for(f >> 1); return both(e, f); }
    vector<vector<U>> rows; auto plus = [](const vector<U> &x, const vector<U> &y) { vector<U> r; set_symmetric_difference(x.begin(), x.end(), y.begin(), y.end(), back_inserter(r)); return r; };
    for (U s : all) {                                                  // each row is a sum that must be 0; its last product stands in no other row
        vector<U> v(sums.begin(s), sums.end(s)); if (!v.empty() && v[0] == 0) v.erase(v.begin()); else v.insert(v.begin(), 0);
        for (auto &r : rows) if (binary_search(v.begin(), v.end(), r.back())) v = plus(v, r);
        if (v.empty()) continue;
        if (v.back() == 0) return 0;                                   // 1 = 0: they are never all 1
        for (auto &r : rows) if (binary_search(r.begin(), r.end(), v.back())) r = plus(r, v);
        rows.push_back(v);
    }
    vector<U> list; for (auto &v : rows) { if (v[0] == 0) v.erase(v.begin()); else v.insert(v.begin(), 0); list.push_back(sums.of(v)); }
    sort(list.begin(), list.end()); U s = systems.of(list); if (place_of_system.size() <= s) place_of_system.resize(s * 2 + 2, NONE);
    if (place_of_system[s] != NONE) return place_of_system[s];
    U p = 1, r; for (U q : list) p = multiply(p, q);
    if (sums.size(p) <= LONG) r = place(p);
    else {
        vector<U> x; for (U q : list) x.push_back(place(q)); sort(x.begin(), x.end());
        while (x.size() > 1) { size_t k = 0; for (size_t i = 0; i < x.size(); i += 2) x[k++] = i + 1 < x.size() ? both(x[i], x[i + 1]) : x[i]; x.resize(k); }
        r = x[0]; room_for(r >> 1); if (sum_of[r >> 1] == NONE) sum_of[r >> 1] = r & 1 ? add(p, 1) : p;
    }
    if (system_of.size() <= r) system_of.resize(r * 2 + 2, NONE);
    system_of[r] = s; return place_of_system[s] = r;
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
static vector<U> done, depth, at_level, diagram, leaf; static U leaf_no = 0; static bool cut_long = false, at_cut = false;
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
        else if (is_input(n) || (cut_long && n < long_sum.size() && long_sum[n]) || (at_cut && leaf[n] == leaf_no)) { diagram[n] = node(at_level.size(), 0, 1); at_level.push_back(n); }
        else {
            And g = operands(n); U x = g.a >> 1, y = g.b >> 1; if (depth[x] > depth[y]) swap(x, y);
            if (done[x] != round_no || done[y] != round_no) { if (done[y] != round_no) stack.push_back(y); if (done[x] != round_no) stack.push_back(x); continue; }
            U f = diagram[g.a >> 1] ^ (g.a & 1), h = diagram[g.b >> 1] ^ (g.b & 1); diagram[n] = parity(n) ? apply<1>(f, h) : apply<0>(f, h);
        }
        done[n] = round_no; stack.pop_back();
    }
    return diagram[edge >> 1] ^ (edge & 1);
}

// ---- equal places inside
static const int WORDS = 16; static vector<L> sig;                     // values of every place for 64 * WORDS random patterns
static L rnd() { static L s = 88172645463325252ull; s ^= s << 13; s ^= s >> 7; return s ^= s << 17; }
static void values() {
    size_t i = sig.size() / WORDS; sig.resize(G.size() * WORDS);
    for (; i < G.size(); i++) for (int k = 0; k < WORDS; k++)          // rare ones and rare zeros as well
        if (!i) sig[k] = 0;
        else if (is_input(i)) { L x = rnd(); for (int j = 0; j < (k & 3) * 2; j++) x &= rnd(); sig[i * WORDS + k] = k & 4 ? ~x : x; }
        else sig[i * WORDS + k] = (sig[(L)(G[i].a >> 1) * WORDS + k] ^ -(L)(G[i].a & 1)) & (sig[(L)(G[i].b >> 1) * WORDS + k] ^ -(L)(G[i].b & 1));
}
// The wires below two places: the latest are opened first. The deepest cut with at most <most> wires; order: what lies above it, the latest first
struct Cut { vector<U> order, wires; bool all_inputs; };
static vector<U> met; static U met_no = 0; static size_t tables = 0;
static Cut cut_below(U x, U y, size_t most, size_t volume) {
    vector<U> heap, order; size_t fixed = 0, best = 0; if (met.size() < G.size()) met.resize(G.size() * 3 / 2 + 2); met_no++;
    auto push = [&](U n) { if (n && met[n] != met_no) { met[n] = met_no; heap.push_back(n); push_heap(heap.begin(), heap.end()); } };
    push(x); push(y);
    while (!heap.empty() && order.size() < volume && fixed <= most) {
        U n = heap.front(); pop_heap(heap.begin(), heap.end()); heap.pop_back(); if (is_input(n)) { fixed++; continue; }
        order.push_back(n); push(G[n].a >> 1); push(G[n].b >> 1); if (heap.size() + fixed <= most) best = order.size();
    }
    Cut c; order.resize(best); c.order = order; met_no++; c.all_inputs = true; for (U n : order) met[n] = met_no;
    for (U n : order) for (U e : {G[n].a >> 1, G[n].b >> 1}) if (e && met[e] != met_no) { met[e] = met_no; c.wires.push_back(e); c.all_inputs &= is_input(e); }
    return c;
}
// All values at the wires of a cut: 1 equal, 0 different (at: the first values that show it)
static int all_values(U x, U y, const Cut &c, vector<char> *at = nullptr) {
    static vector<U> slot_of; static vector<L> v; const size_t BLOCK = 256; size_t k = c.wires.size(), n = c.order.size(), words = k <= 6 ? 1 : (size_t)1 << (k - 6), block = min(words, BLOCK); tables++;
    static const L low[6] = {0xaaaaaaaaaaaaaaaaull, 0xccccccccccccccccull, 0xf0f0f0f0f0f0f0f0ull, 0xff00ff00ff00ff00ull, 0xffff0000ffff0000ull, 0xffffffff00000000ull};
    if (slot_of.size() < G.size()) slot_of.resize(G.size() * 3 / 2 + 2);
    v.assign((k + n + 1) * BLOCK, 0); slot_of[0] = 0; for (size_t i = 0; i < k; i++) slot_of[c.wires[i]] = i + 1; for (size_t i = 0; i < n; i++) slot_of[c.order[i]] = k + n - i;
    for (size_t from = 0; from < words; from += block) {
        for (size_t i = 0; i < k; i++) for (size_t w = 0; w < block; w++) v[(i + 1) * BLOCK + w] = i < 6 ? low[i] : -(L)((from + w) >> (i - 6) & 1);
        for (size_t i = n; i-- > 0;) {
            And g = G[c.order[i]]; L *r = &v[(k + n - i) * BLOCK]; const L *a = &v[(size_t)slot_of[g.a >> 1] * BLOCK], *b = &v[(size_t)slot_of[g.b >> 1] * BLOCK], ai = -(L)(g.a & 1), bi = -(L)(g.b & 1);
            for (size_t w = 0; w < block; w++) r[w] = (a[w] ^ ai) & (b[w] ^ bi);
        }
        const L *a = &v[(size_t)slot_of[x >> 1] * BLOCK], *b = &v[(size_t)slot_of[y >> 1] * BLOCK], inv = -(L)((x ^ y) & 1);
        for (size_t w = 0; w < block; w++) if (L d = a[w] ^ b[w] ^ inv) { if (at) { int j = __builtin_ctzll(d); at->clear(); for (size_t i = 0; i < k; i++) at->push_back(v[(i + 1) * BLOCK + w] >> j & 1); } return 0; }
    }
    return 1;
}
static size_t tried = 0, by_table = 0, by_sum = 0, by_diagram = 0, in_vain = 0;
static bool proven(U x, U y) {
    tried++; Cut c = cut_below(x >> 1, y >> 1, 11, 400); size_t before = c.order.size(); if (before && all_values(x, y, c)) { by_table++; return true; }
    if (sums.data.size() < 150000000 && sum(x) == sum(y)) { by_sum++; return true; }
    c = cut_below(x >> 1, y >> 1, 17, 2000); if (c.order.size() > before) { before = c.order.size(); if (all_values(x, y, c)) { by_table++; return true; } }
    c = cut_below(x >> 1, y >> 1, 48, 3000); if (c.order.size() <= before) { in_vain++; return false; }
    if (leaf.size() < G.size()) leaf.resize(G.size() * 3 / 2 + 2);
    if (done.size() < G.size()) { done.resize(G.size() * 3 / 2 + 2); diagram.resize(done.size()); depth.resize(done.size()); }
    leaf_no++; for (U n : c.wires) leaf[n] = leaf_no;
    at_cut = true; fresh(); most = 6000; bool same = false; try { U f = draw(x), g = draw(y); same = f == g; } catch (Full &) {} at_cut = false; (same ? by_diagram : in_vain)++; return same;
}
// The graph anew, for everything below the outputs that are still open
static vector<U> again;
static void sweep(size_t old, const vector<char> &wanted, const function<void(const string &)> &say) {
    unordered_map<L, vector<U>> alike; vector<U> settled; again.assign(old, NONE); again[0] = 0; double last = now();
    auto key = [&](U n, bool &inv) { const L *s = &sig[(size_t)n * WORDS]; inv = s[0] & 1; L h = 1469598103934665603ull; for (int k = 0; k < WORDS; k++) { h = (h ^ s[k] ^ -(L)inv) * 0x9E3779B97F4A7C15ull; h ^= h >> 29; } return h; };
    auto settle = [&](U e) {
        U n = e >> 1; if (settled.size() <= n) settled.resize(n * 2 + 2, NONE);
        if (settled[n] != NONE) return settled[n] ^ (e & 1);
        values(); bool inv; auto &like = alike[key(n, inv)]; int turns = 0;
        for (U m : like) { if (now() > stop || ++turns > 4) break; if (proven(n * 2 ^ inv, m)) { settled[n] = m ^ inv; return settled[n] ^ (e & 1); } }
        like.push_back(n * 2 ^ inv); settled[n] = n * 2; return e;
    };
    values(); { bool inv; alike[key(0, inv)].push_back(0); } settled.assign(old * 2, NONE); settled[0] = 0;
    for (U n = 1; n < old; n++) if (is_input(n)) { bool inv; alike[key(n, inv)].push_back(n * 2 ^ inv); settled[n] = n * 2; again[n] = n * 2; }
    for (U n = 1; n < old; n++) if (wanted[n] && again[n] == NONE) {
        And g = operands(n); U a = again[g.a >> 1] ^ (g.a & 1), b = again[g.b >> 1] ^ (g.b & 1); U e;
        if (parity(n)) { U f = sum(a), h = sum(b); e = place(add(f, h)); } else e = join(a, b);
        again[n] = settle(e);
        if (now() - last > 20) { last = now(); say("  place " + to_string(n) + " of " + to_string(old) + ": " + to_string(tried) + " compared, equal by all values " + to_string(by_table) + ", by sums " + to_string(by_sum) + ", by diagrams " + to_string(by_diagram) + ", in vain " + to_string(in_vain)); }
    }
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
    // random patterns: a difference that they show needs no proof
    values(); filter([&](Pair &p) {
        for (int k = 0; k < WORDS; k++) if (L d = sig[(size_t)(p.x >> 1) * WORDS + k] ^ sig[(size_t)(p.y >> 1) * WORDS + k] ^ -(L)((p.x ^ p.y) & 1)) { out << "differ " << p.out << " (random pattern " << k * 64 + __builtin_ctzll(d) << ")\n"; differ++; return false; }
        return true; });
    say(to_string(differ) + " differ under random patterns");
    products.of({}); sums.of({}); sums.of({0}); systems.of({}); size_t old = G.size(); sum_of.assign(old, NONE); long_sum.assign(old, 0);
    { vector<char> wanted(old); vector<U> stack; for (auto &p : open) { stack.push_back(p.x >> 1); stack.push_back(p.y >> 1); }
      while (!stack.empty()) { U n = stack.back(); stack.pop_back(); if (wanted[n]) continue; wanted[n] = 1; if (n && !is_input(n)) { And g = operands(n); for (U e : {g.a, g.b}) if (!wanted[e >> 1]) stack.push_back(e >> 1); } }
      double end = stop; stop = t0 + (end - t0) * 0.7; sweep(old, wanted, say); stop = end; }
    for (auto &p : open) { p.x = again[p.x >> 1] ^ (p.x & 1); p.y = again[p.y >> 1] ^ (p.y & 1); }
    filter([&](Pair &p) { way[1] += p.x == p.y; return p.x != p.y; });
    say(to_string(G.size() - old) + " places anew, " + to_string(sums.at.size()) + " sums, " + to_string(meaning.size()) + " letters, " + to_string(systems.at.size()) + " systems; " + to_string(tried) + " compared, equal by all values " + to_string(by_table) + ", by sums " + to_string(by_sum) + ", by diagrams " + to_string(by_diagram) + ", in vain " + to_string(in_vain) + ": "
        + to_string(way[1]) + " more are the same place, " + to_string(open.size()) + " open");
    filter([&](Pair &p) {                                               // few inputs: all their values
        Cut c = cut_below(p.x >> 1, p.y >> 1, 24, 100000); if (!c.order.size() || !c.all_inputs) return true;
        vector<char> at; if (all_values(p.x, p.y, c, &at)) { way[1]++; return false; }
        differ++; out << "differ " << p.out; for (size_t i = 0; i < c.wires.size(); i++) if (at[i]) out << " " << name[G[c.wires[i]].b]; out << "\n"; return false; });
    done.assign(G.size(), 0); diagram.resize(G.size()); depth.assign(G.size(), 0); long_sum.resize(G.size()); leaf.resize(G.size());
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
    printf("%zu functions: %zu equal (%zu the same place, %zu after rebuilding, %zu and %zu by diagrams), %zu differ, %zu open, %.0f s\n", total, way[0] + way[1] + way[2] + way[3], way[0], way[1], way[2], way[3], differ, open.size(), now() - t0);
    return differ ? 1 : 0;
}
