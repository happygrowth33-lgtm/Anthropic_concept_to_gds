// env.h: everything around a vector tile, as docs/design/soc.md describes it (5.2 to 5.5, 6.1, 6.3, 8, 10): the memory ports of both dies, the bridge, the engine adapters, the controller, the other nodes.
//
// The tile is seen through its socket alone. The models answer late and in every order that the text allows: words of one field in order, fields in any order; a write is stored at any time after it has arrived and acknowledged later.
// Every packet of the tile is checked against the rules of the places and goes into a log; what the packets should have been is the business of refvec.py. Bit positions come from soc_rec.h, which records.py writes.
#pragma once
#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <fstream>
#include <functional>
#include <map>
#include <set>
#include <string>
#include <unordered_map>
#include <vector>
#include "soc_rec.h"

typedef uint8_t u8; typedef int16_t i16; typedef uint16_t u16; typedef uint32_t u32; typedef int32_t i32; typedef uint64_t u64; typedef int64_t i64;
constexpr int MB = 2116, SB = 634, MWORDS = 67, SWORDS = 20;            // bits and 32-bit words of the two planes
constexpr int MH = 2048, SX = 512, SH = 576;                            // lowest bit of the header (memory plane), of extra and header (second plane)

struct Rnd {                                                            // splitmix64
    u64 s;
    explicit Rnd(u64 seed) : s(seed * 0x9E3779B97F4A7C15ull + 1) {}
    static u64 mix(u64 z) { z = (z ^ z >> 30) * 0xBF58476D1CE4E5B9ull; z = (z ^ z >> 27) * 0x94D049BB133111EBull; return z ^ z >> 31; }
    u64 next() { s += 0x9E3779B97F4A7C15ull; return mix(s); }
    u32 below(u32 n) { return n ? u32((next() >> 32) * u64(n) >> 32) : 0; }
    int range(int a, int b) { return a + int(below(u32(b - a + 1))); }
    bool chance(double p) { return p > 0 && double(next() >> 11) * 0x1p-53 < p; }
};
struct Opt {                                                            // name=value
    std::map<std::string, std::string> v;
    Opt(int argc, char **argv) { for (int i = 1; i < argc; i++) if (const char *e = strchr(argv[i], '=')) v[std::string(argv[i], size_t(e - argv[i]))] = e + 1; }
    double num(const char *n, double d) const { auto i = v.find(n); return i == v.end() ? d : strtod(i->second.c_str(), nullptr); }
    i64 i(const char *n, i64 d) const { auto k = v.find(n); return k == v.end() ? d : strtoll(k->second.c_str(), nullptr, 0); }
    std::string str(const char *n, const char *d) const { auto i = v.find(n); return i == v.end() ? d : i->second; }
    std::vector<int> list(const char *n, const char *d) const { std::vector<int> o; std::string t = str(n, d); for (size_t p = 0; p < t.size();) { o.push_back(atoi(t.c_str() + p)); p = t.find(',', p); if (p == std::string::npos) break; p++; } return o; }
};
inline void put(u32 *w, int lsb, int n, u64 v) {
    for (int i = 0; i < n;) {
        const int k = (lsb + i) >> 5, s = (lsb + i) & 31, m = std::min(32 - s, n - i);
        const u32 mask = (m == 32 ? ~0u : (1u << m) - 1) << s;
        w[k] = (w[k] & ~mask) | (u32(v >> i) << s & mask);
        i += m;
    }
}
inline u64 get(const u32 *w, int lsb, int n) {
    u64 v = 0;
    for (int i = 0; i < n;) {
        const int k = (lsb + i) >> 5, s = (lsb + i) & 31, m = std::min(32 - s, n - i);
        v |= u64(w[k] >> s & (m == 32 ? ~0u : (1u << m) - 1)) << i;
        i += m;
    }
    return v;
}
#define F(w, base, name) get(w, (base) + name##_LSB, name##_W)
#define P(w, base, name, v) put(w, (base) + name##_LSB, name##_W, v)

struct Pins {                                                           // the socket
    bool rst_n = false, mo_v = false, so_v = false, mi_r = false, si_r = false;
    u32 mo[MWORDS] = {}, so[SWORDS] = {};
    bool mi_v = false, si_v = false;
    u32 mi[MWORDS] = {}, si[SWORDS] = {};
};
typedef std::array<u32, SWORDS> Spkt;
typedef std::array<u8, 256> Word;

// ------------------------------------------------------------------------------------------------ the die: who sits where
struct Shape {
    int clusters, x, y, die, dies, halves, plg, cols, cx, cy;           // plg: log2 of the ports of a half
    std::vector<int> eng, near_, far_;                                  // rows: engine adapters; ports 0 .. cols-1 and cols .. of every half
    int places_rec = 16, places_ev = 4, places_cho = 4, open_req = 12, places_hwr = 4, places_far = 48;
    explicit Shape(const Opt &o) {
        const bool demo = o.i("demo", 0);
        clusters = int(o.i("clusters", 3)); x = int(o.i("x", 1)); y = int(o.i("y", demo ? 3 : 6)); die = int(o.i("die", 0));
        dies = demo ? 1 : 2; halves = demo ? 1 : 2; plg = demo ? 1 : 4; cols = demo ? 2 : 8; cx = 0; cy = demo ? 3 : 6;
        eng = demo ? std::vector<int>{1} : std::vector<int>{4, 8};
        near_ = demo ? std::vector<int>{0} : std::vector<int>{5, 7};
        far_ = demo ? std::vector<int>{} : std::vector<int>{0, 12};
    }
    int port_at(int px, int py, int &half) const {                      // node -> port, -1: no port
        if (px < 1 || px > cols) return -1;
        for (size_t h = 0; h < near_.size(); h++) if (near_[h] == py) { half = int(h); return px - 1; }
        for (size_t h = 0; h < far_.size(); h++) if (far_[h] == py) { half = int(h); return px - 1 + cols; }
        return -1;
    }
    void node_of(int half, int port, int &px, int &py) const { px = port % cols + 1; py = port < cols ? near_[size_t(half)] : far_[size_t(half)]; }
    u32 eng_rows() const { u32 m = 0; for (int r : eng) m |= 1u << r; return m; }
    int port_of(u64 b) const {                                          // 6.1: sum of digit i times x^i in GF(16), x^4 = x + 1; small die: XOR of the digits
        int p = 0;
        for (int i = 0; i < 28; i += plg) {
            int d = int(b >> i) & ((1 << plg) - 1);
            if (plg == 4) for (int k = 0; k < i / 4; k++) d = (d << 1 & 15) ^ (d & 8 ? 3 : 0);
            p ^= d;
        }
        return p;
    }
};

struct Env {
    const Opt &o; Shape z; Rnd r; Pins p;
    u64 now = 0;
    std::string dir;
    // times, in cycles: [min, max]
    std::array<int, 2> lat, wlat, alat, flat, elat, clat;               // answer of a port, storing, way of an ACK, way through the bridge on top, engine adapter takes a choice, controller
    double gap_mo, gap_so, stall_mi, stall_si; int burst;               // chance of an empty cycle / of a stop
    bool fifo;                                                          // answers in the order of the questions (for rates)
    int dead_half = -1, dead_port = -1, dead_time = 0;                                 // a port that never answers
    Env(const Opt &opt) : o(opt), z(opt), r(u64(opt.i("seed", 1))), dir(opt.str("dir", ".")) {
        auto two = [&](const char *n, const char *d) { auto v = o.list(n, d); return std::array<int, 2>{v[0], v.size() > 1 ? v[1] : v[0]}; };
        lat = two("lat", "20,400"); wlat = two("wlat", "2,150"); alat = two("alat", "3,200"); flat = two("flat", "50,300"); elat = two("elat", "5,200"); clat = two("clat", "5,60");
        gap_mo = o.num("gap_mo", .1); gap_so = o.num("gap_so", .1); stall_mi = o.num("stall_mi", .2); stall_si = o.num("stall_si", .2); burst = int(o.i("burst", 6));
        fifo = o.i("fifo", 0);
        auto d = o.list("dead", ""); if (d.size() >= 2) dead_half = d[0], dead_port = d[1]; if (d.size() == 3) dead_time = d[2];
        for (int i = 0; i < 4; i++) f[i] = fopen((dir + "/" + std::array<const char *, 4>{"mi.bin", "si.bin", "so.bin", "mo.bin"}[size_t(i)]).c_str(), "wb");
        load(dir + "/scene.bin");
    }
    FILE *f[4];
    template <int N> void log(int k, const u32 *w) { u32 b[N + 2] = {u32(now), u32(now >> 32)}; memcpy(b + 2, w, N * 4); fwrite(b, 4, N + 2, f[k]); }

    // -------------------------------------------------------------------------------------------- what the bench has to complain about
    std::map<std::string, u64> faults; int shown = 0;
    __attribute__((format(printf, 3, 4))) void bad(const char *kind, const char *fmt, ...) {
        char b[400]; va_list a; va_start(a, fmt); vsnprintf(b, sizeof b, fmt, a); va_end(a);
        faults[kind]++;
        if (shown++ < 25) printf("FAULT %s at %llu: %s\n", kind, (unsigned long long)now, b);
    }

    // -------------------------------------------------------------------------------------------- memory: words of 256 bytes, {die, half, port, word}. A word that nobody wrote reads as a pattern of its place
    std::unordered_map<u64, Word> mem;
    std::set<u64> touched;
    static u64 key(int die, int half, int port, u64 word) { return u64(die) << 40 | u64(half) << 39 | u64(port) << 32 | word; }
    Word &at(u64 k) {
        auto i = mem.find(k);
        if (i != mem.end()) return i->second;
        Word w; const u32 s = u32(k) * 0x9E3779B1u ^ u32(k >> 32) << 23;
        for (u32 q = 0; q < 64; q++) { const u32 v = (s + q * 0x01010193u) & 0x3F3F3F3F; memcpy(&w[q * 4], &v, 4); }      // no byte, BF16 or FP32 number of it is infinite
        return mem.emplace(k, w).first->second;
    }

    // -------------------------------------------------------------------------------------------- things that happen later
    std::multimap<u64, std::function<void()>> later;
    void in(int t, std::function<void()> g) { later.emplace(now + u64(std::max(1, t)), std::move(g)); }
    int rnd(const std::array<int, 2> &a) { return r.range(a[0], a[1]); }
    std::multimap<u64, Spkt> so_q;                                      // packets of the second plane on their way to the tile
    std::map<int, u64> order;                                           // two packets of one sender keep their order
    void to_tile(const Spkt &d, int t, int sender = -1) {
        u64 when = now + u64(std::max(1, t));
        if (sender >= 0) { when = std::max(when, order[sender]); order[sender] = when; }
        so_q.emplace(when, d);
    }
    Spkt packet(int kind, u32 addr, u32 xm, u32 ym) const { Spkt d{}; P(d.data(), SH, HDR_XM, xm); P(d.data(), SH, HDR_YM, ym); P(d.data(), SH, HDR_ADDR, addr); P(d.data(), SH, HDR_KIND, u64(kind)); return d; }
    Spkt mine(int kind, u32 addr) const { return packet(kind, addr, 1u << z.x, 1u << z.y); }
    static u32 ack_addr(int place, int what, int x, int y, int queue) { return u32(place | what << A_ACK_WHAT_LSB | y << A_ACK_Y_LSB | x << A_ACK_X_LSB | queue << A_ACK_QUEUE_LSB); }

    // -------------------------------------------------------------------------------------------- counters of all nodes
    u16 cnt[2][10][17][64] = {}, marks[2] = {};                       // marks: senders of choices that have said their last one
    bool moved = true;                                                  // a counter has changed
    void add(int die, u32 xm, u32 ym, int c, int v, bool from_tile, int t) {        // to all nodes of the mask; the tile gets a packet
        for (int x = 0; x < 10; x++) if (xm >> x & 1) for (int y = 0; y < 17; y++) if (ym >> y & 1) {
            if (die == z.die && x == z.x && y == z.y) { Spkt d = packet(KIND_ADD, u32(v | c << A_ADD_COUNTER_LSB), xm, ym); to_tile(d, t); }
            else cnt[die][x][y][c] = u16(cnt[die][x][y][c] + v);
        }
        moved = true; (void)from_tile;
    }
    static bool reached(const u16 *c, u32 k, u32 v) { return i16(u16(c[k & 63] - v)) >= 0; }

    // -------------------------------------------------------------------------------------------- the other nodes: a record there is a condition, a time, what it writes, an ADD
    struct Other { int die, x, y, queue; u32 c[6]; int t[2]; std::vector<std::pair<u64, Word>> w; u32 add_cnt, add_val, xm, ym, far, marks; int state = 0; };
    std::deque<Other> others; size_t others_left = 0;
    void look() {
        moved = false;
        std::set<int> blocked;                                          // records of a node start in the order of its queue
        for (auto &e : others) if (!e.state) {
            const u16 *c = cnt[e.die][e.x][e.y];
            const int id = e.queue << 10 | e.die << 9 | e.x << 5 | e.y;
            if (blocked.count(id)) continue;
            if (!reached(c, e.c[0], e.c[1]) || !reached(c, e.c[2], e.c[3]) || (e.c[4] && i16(u16(marks[e.die] - e.c[5])) < 0)) { blocked.insert(id); continue; }
            e.state = 1;
            Other *q = &e;
            in(r.range(e.t[0], e.t[1]), [this, q] {
                for (auto &w : q->w) at(w.first) = w.second;
                q->state = 2; others_left--; q->w.clear();
                if (q->marks) { marks[q->die] = u16(marks[q->die] + q->marks); moved = true; }
                for (int k = 0; k < 2; k++) if (q->add_val && (q->far == 2 || int(q->far) == k)) add(k ? 1 - q->die : q->die, q->xm, q->ym, int(q->add_cnt), int(q->add_val), false, rnd(alat));
            });
        }
    }

    // -------------------------------------------------------------------------------------------- the controller plays a script
    enum { S_PKT = 1, S_SLEEP, S_ADDS, S_EMPTY, S_READ, S_RESET, S_CNT, S_QUIET, S_MEM, S_OTHER, S_END, S_WORD };
    struct Step { u32 op, a, b, c; Spkt d; };
    std::deque<Step> script;
    std::deque<std::array<u32, 2>> strays;
    u64 sleep_till = 0; int recs_open = 0, recs_sent = 0, reads_open = 0; int read_tag = 0; u64 adds = 0, want_adds = 0; int in_reset = 0; u64 rec_acks = 0;
    void play() {
        while (!script.empty() && now >= sleep_till && !in_reset) {
            const Step s = script.front();
            switch (s.op) {
            case S_PKT: {
                const int kind = int(F(s.d.data(), SH, HDR_KIND));
                if (kind == KIND_REC) { if (recs_open >= z.places_rec) return; recs_open++; recs_sent++; }
                if (kind == KIND_REG && F(s.d.data(), SH + HDR_ADDR_LSB, A_REG_OP) == 0) { if (reads_open) return; reads_open = 1; read_tag = int(F(s.d.data(), SH + HDR_ADDR_LSB, A_REG_TAG)); }
                to_tile(s.d, rnd(clat), 0);
                sleep_till = now + 1 + (s.a ? r.below(s.a) : 0);
                break; }
            case S_SLEEP: sleep_till = now + u64(r.range(int(s.a), int(s.b))); break;
            case S_ADDS: if (adds < s.a) return; break;                 // so many ADDs of the tile have come
            case S_EMPTY: if (recs_open || reads_open) return; break;
            case S_QUIET: if (!quiet()) return; break;
            case S_CNT: if (!reached(cnt[z.die][z.cx][z.cy], s.a, s.b)) return; break;
            case S_WORD: strays.push_back({s.a, s.b}); break;           // a word of the memory plane that nobody has asked for: address, kind
            case S_RESET: in_reset = int(s.a); drop(); break;
            }
            script.pop_front();
            still = 0;
        }
    }
    void drop() {                                                       // a reset of the tile: nothing that was on its way arrives any more, all places are free again
        later.clear(); so_q.clear(); wait.clear(); active.clear(); order.clear();
        for (auto &a : open) a = 0;
        for (auto &a : hwr) a = 0;
        far_busy = 0; ev_open = 0; recs_open = reads_open = 0; writes_open = 0; memset(cho_open, 0, sizeof cho_open);
        for (int c = 0; c < 64; c++) cnt[z.die][z.x][z.y][c] = 0;
        last_store.clear(); numbers.clear();
        resets++;
    }
    int resets = 0;
    bool quiet() const { return later.empty() && so_q.empty() && wait.empty() && active.empty() && !recs_open && !reads_open && !writes_open && !ev_open; }

    // -------------------------------------------------------------------------------------------- ports: fields, words
    struct Field { int half, port; u64 word; int n, sent, conv; u32 place; std::vector<Word> d; u64 no; };
    std::vector<Field> wait, active;                                    // asked for and not read yet; read, words go out
    u64 field_no = 0;
    int open[32] = {};                                                  // open fields per half and port
    u32 hwr[32] = {}; u64 far_busy = 0; int writes_open = 0;            // places for writes
    std::map<u64, u64> last_store;                                      // two writes of one word stay in their order
    int ev_open = 0, cho_open[2][17] = {};
    static int e4(int v9) {                                             // whole number of 2^-9 that is an E4M3 number -> code
        if (v9 < 8) return v9;
        int e = 1; while (v9 >= 16) v9 >>= 1, e++;
        return e << 3 | (v9 & 7);
    }
    static u8 code8(u64 v, int lg, bool neg) {                          // v x 2^lg (units of 2^-9) -> nearest E4M3 number, ties to even, at most 448
        // v < 2^8; the largest finite number is 448 = 229,376 x 2^-9
        if (!v) return 0;
        if (lg > 24) return u8(neg << 7 | 0x7E);
        if (lg >= 0) v <<= lg, lg = 0;
        int n = 64 - __builtin_clzll(v);
        int drop = std::max(-lg, n - 4);                                // unit of the result: 2^(lg + drop) >= 1, four bits at most
        u64 q = drop > 62 ? 0 : v >> drop;
        if (drop > 0 && drop <= 62) { u64 rest = v & ((1ull << drop) - 1), half = 1ull << (drop - 1); if (rest > half || (rest == half && (q & 1))) q++; }
        q <<= lg + drop;
        if (q > 229376) q = 229376;
        return q ? u8(neg << 7 | e4(int(q))) : u8(0);
    }
    std::array<Word, 2> convert(int half, int port, u64 word, int conv) {           // 6.3: one word of 4-bit codes -> two words of E4M3
        static const int mag[8] = {0, 1, 2, 3, 4, 6, 8, 12};            // 2 x E2M1
        const u64 base = word & ~15ull;
        const Word &c = at(key(z.die, half, port, word));
        const int k = int(word & 15) - (conv == 1 ? 2 : 1);
        std::array<Word, 2> out;
        for (int i = 0; i < 512; i++) {
            const int q = c[size_t(i / 2)] >> 4 * (i & 1) & 15;
            u8 v;
            if (conv == 1) {
                const int j = 32 * k + i / 16;
                const u8 s = at(key(z.die, half, port, base + u64(j / 256)))[size_t(j % 256)];
                const int e = s >> 3 & 15, m = e ? 8 + (s & 7) : s & 7;
                v = code8(u64(m * mag[q & 7]), std::max(e, 1) - 1 - 1, bool(q >> 3) != bool(s >> 7));                   // scale m x 2^(max(e,1)-1) x 2^-9, code mag / 2
            } else {
                const int j = 16 * k + i / 32;
                const int s = at(key(z.die, half, port, base))[size_t(j)];
                v = code8(u64(mag[q & 7]), s - 127 + 9 - 1, q >> 3);    // 2^(s-127) x mag / 2
            }
            out[size_t(i / 256)][size_t(i % 256)] = v;
        }
        return out;
    }
    void request(const u32 *w) {
        const u32 xm = u32(F(w, SH, HDR_XM)), ym = u32(F(w, SH, HDR_YM));
        const u64 ex = get(w, SX, 64);
        if (ym & (ym - 1) || !ym) return bad("mask", "request to rows %x", ym);
        const int row = __builtin_ctz(ym);
        if (get(w, SX + X_REQ_RXM_LSB, X_REQ_RXM_W) != 1u << z.x || get(w, SX + X_REQ_RYM_LSB, X_REQ_RYM_W) != 1u << z.y) bad("answer", "the answer would go to columns %x, rows %x", u32(F(w, SX, X_REQ_RXM)), u32(F(w, SX, X_REQ_RYM)));
        if (F(w, SX, X_REQ_RKIND) != 2) bad("answer", "kind of the answer %d", int(F(w, SX, X_REQ_RKIND)));
        if (F(w, SX, X_REQ_MEMBERS) || F(w, SX, X_REQ_RFAR) || ex >> 39) bad("extra", "group, far or free bits of a request: %016llx", (unsigned long long)ex);
        const int conv = int(F(w, SX, X_REQ_CONV));
        if (conv == 3) bad("extra", "conversion 3 does not exist");
        u32 cols = 0;
        for (int i = 0; i < 8; i++) {
            const u64 q = get(w, 64 * i, 64);
            if (!(q >> 63)) continue;
            cols |= 2u << i;
            int half = 0; const int port = z.port_at(i + 1, row, half);
            if (port < 0) { bad("mask", "no port at column %d, row %d", i + 1, row); continue; }
            Field a; a.half = half; a.port = port; a.word = q & ((1ull << 25) - 1); a.n = int(q >> 25 & 15) + 1; a.sent = 0; a.conv = conv; a.place = u32(q >> 29 & 0x1FFFF); a.no = field_no++;
            const int packets = conv ? 2 * a.n : a.n;
            if (int(a.word & 15) + a.n > 16) bad("block", "a field leaves its block: word %llx, %d words", (unsigned long long)a.word, a.n);
            if (conv && (a.n > 8 || int(a.word & 15) < (conv == 1 ? 2 : 1))) bad("conv", "field with conversion %d: word %d, %d words", conv, int(a.word & 15), a.n);
            if (q >> 46 & 0x7FFF) bad("extra", "group number without a group");
            if (int(a.place >> 9 & 3) >= z.clusters || int(a.place & 511) + packets > 512) bad("answer", "place %x, %d packets", a.place, packets);
            if (o.i("numbers", 1) && !numbers.insert(int(a.place >> 9)).second) bad("answer", "field number %d of cluster %d is still in use", int(a.place >> 11), int(a.place >> 9 & 3));   // by it the tile finds the field again
            const int id = half * 16 + port;
            if (++open[id] > z.open_req) bad("places", "%d open fields at port %d of half %d", open[id], port, half);
            most_open = std::max(most_open, open[id]);
            wait.push_back(a);
            const u64 no = a.no;
            fields++;
            const bool dead = half == dead_half && port == dead_port;
            if (dead && !dead_time) { wait.pop_back(); continue; }
            in(rnd(lat) + (dead ? dead_time : 0), [this, no] {                                   // the block is read now: what is stored later does not count
                for (size_t k = 0; k < wait.size(); k++) if (wait[k].no == no) {
                    Field g = std::move(wait[k]);
                    wait.erase(wait.begin() + long(k));
                    for (int j = 0; j < g.n; j++) {
                        if (g.conv == 1 || g.conv == 2) { auto two = convert(g.half, g.port, g.word + u64(j), g.conv); g.d.push_back(two[0]); g.d.push_back(two[1]); }
                        else g.d.push_back(at(key(z.die, g.half, g.port, (g.word & ~15ull) | ((g.word + u64(j)) & 15))));
                    }
                    active.push_back(std::move(g));
                    return;
                }
            });
        }
        if (cols != xm) bad("mask", "columns %x, valid fields for %x", xm, cols);
        if (!cols) bad("mask", "a request without a field");
        packets_req++;
    }
    int most_open = 0; u64 fields = 0, packets_req = 0; std::set<int> numbers;

    // -------------------------------------------------------------------------------------------- packets of the tile
    void mem_word(const u32 *w) {
        log<MWORDS>(0, w);
        const u32 xm = u32(F(w, MH, HDR_XM)), ym = u32(F(w, MH, HDR_YM)), place = u32(F(w, MH, HDR_PLACE)); const u64 word = F(w, MH, HDR_ADDR);
        const bool far = F(w, MH, HDR_FAR);
        if (F(w, MH, HDR_KIND) != KIND_HWR) return bad("kind", "kind %d on the memory plane", int(F(w, MH, HDR_KIND)));
        if (F(w, MH, HDR_BAD)) bad("mask", "bad = 1");
        if (!xm || !ym || xm & (xm - 1) || ym & (ym - 1)) return bad("mask", "a write to columns %x, rows %x", xm, ym);
        int half = 0; const int px = __builtin_ctz(xm), py = __builtin_ctz(ym), port = z.port_at(px, py, half);
        if (port < 0) return bad("mask", "a write to (%d, %d): no port", px, py);
        if (far && z.dies == 1) return bad("mask", "a write to the other die");
        const int die = far ? 1 - z.die : z.die;
        const u64 k = key(die, half, port, word);
        int i;
        if (far) {
            i = int(place & 63);
            if (place >> 6 != u32(8 | (z.x - 1)) || i >= z.places_far) bad("places", "place %x for the bridge", place);
            else if (far_busy >> i & 1) bad("places", "place %d of the bridge is still busy", i);
            far_busy |= 1ull << i;
        } else {
            i = int(place) - 64 - 4 * (z.x - 1);
            const int id = half * 16 + port;
            if (i < 0 || i >= z.places_hwr) { bad("places", "place %d at port (%d, %d)", place, px, py); i = 0; }
            else if (hwr[id] >> i & 1) bad("places", "place %d at port (%d, %d) is still busy", place, px, py);
            hwr[id] |= 1u << i;
        }
        writes_open++; hwrs++;
        Word d; memcpy(d.data(), w, 256);
        u64 t = now + u64(std::max(1, rnd(wlat) + (far ? rnd(flat) : 0) + (half == dead_half && port == dead_port ? dead_time : 0)));
        auto &l = last_store[k];
        if (l >= t) t = l + 1;
        l = t;
        const int pl = far ? i : int(place);
        later.emplace(t, [this, k, d, far, pl, i, px, py, half, port, t] {
            at(k) = d; touched.insert(k);
            if (last_store[k] == t) last_store.erase(k);
            const int back = std::max(1, rnd(alat) + (far ? rnd(flat) : 0));
            const Spkt a = mine(KIND_ACK, ack_addr(pl, far ? 1 : 0, px, py, 0));
            in(back, [this, a, far, i, half, port] { if (far) far_busy &= ~(1ull << i); else hwr[half * 16 + port] &= ~(1u << i); writes_open--; to_tile(a, 1); });
        });
    }
    u64 hwrs = 0;
    void sec_word(const u32 *w) {
        log<SWORDS>(1, w);
        const u32 xm = u32(F(w, SH, HDR_XM)), ym = u32(F(w, SH, HDR_YM)), a = u32(F(w, SH, HDR_ADDR));
        const bool far = F(w, SH, HDR_FAR); const int kind = int(F(w, SH, HDR_KIND)), die = far ? 1 - z.die : z.die;
        if (F(w, SH, HDR_BAD)) bad("mask", "bad = 1");
        if (far && z.dies == 1) return bad("mask", "kind %d to the other die", kind);
        const bool to_ctl = xm == 1u << z.cx && ym == 1u << z.cy, to_eng = xm == 1 && ym == z.eng_rows();
        switch (kind) {
        case KIND_REQ:
            if (far) return bad("mask", "a request to the other die");
            if (a) bad("extra", "address %x of a request", a);
            return request(w);
        case KIND_ADD: {
            const int c = int(get(&a, A_ADD_COUNTER_LSB, A_ADD_COUNTER_W)), v = int(get(&a, A_ADD_VALUE_LSB, A_ADD_VALUE_W));
            if (!xm || !ym) bad("mask", "an ADD to nobody");
            if (a >> 14) bad("extra", "address %x of an ADD", a);
            adds++;
            return add(die, xm, ym, c, v, true, rnd(alat)); }
        case KIND_ACK:
            if (!to_ctl || far) bad("mask", "an ACK to columns %x, rows %x", xm, ym);
            if (F(&a, 0, A_ACK_WHAT) != 2 || F(&a, 0, A_ACK_QUEUE) != 0 || int(F(&a, 0, A_ACK_X)) != z.x || int(F(&a, 0, A_ACK_Y)) != z.y) bad("ack", "ACK with the address %x", a);
            if (--recs_open < 0) { bad("ack", "more ACKs than records"); recs_open = 0; }
            rec_acks++;
            return;
        case KIND_REC: {
            if (!to_ctl || far) bad("mask", "an event to columns %x, rows %x", xm, ym);
            if (a) bad("extra", "address %x of an event", a);
            if (++ev_open > z.places_ev) bad("places", "%d events on their way", ev_open);
            const Spkt k = mine(KIND_ACK, ack_addr(0, 2, z.cx, z.cy, 0));
            in(rnd(clat), [this, k] { ev_open--; to_tile(k, 1); });
            return; }
        case KIND_REG: {
            if (F(&a, 0, A_REG_OP) != 2) return bad("reg", "register packet with op %d", int(F(&a, 0, A_REG_OP)));
            if (!to_ctl || far) bad("mask", "an answer to columns %x, rows %x", xm, ym);
            if (!reads_open || int(F(&a, 0, A_REG_TAG)) != read_tag) bad("reg", "an answer with tag %d, asked was %d", int(F(&a, 0, A_REG_TAG)), reads_open ? read_tag : -1);
            reads_open = 0;
            return; }
        case KIND_ACT:
            if (!to_eng) bad("mask", "activations to columns %x, rows %x", xm, ym);
            if (a >> 17) bad("extra", "address %x of activations", a);
            return;
        case KIND_CHO:
            for (int i = 0; i < 8; i++) if (get(w, 64 * i + F_CHO_CHOICE_LAST_LSB, 1)) { marks[die]++; moved = true; }        // what `lasts` of an engine waits for
            if (!to_eng) bad("mask", "choices to columns %x, rows %x", xm, ym);
            if (a >> 1) bad("extra", "address %x of choices", a);
            for (int row : z.eng) {
                if (++cho_open[die][row] > z.places_cho) bad("places", "%d packets of choices on their way to (0, %d) of die %d", cho_open[die][row], row, die);
                const Spkt k = mine(KIND_ACK, ack_addr(far ? 1 : 0, 2, 0, row, 3));
                in(rnd(elat) + (far ? rnd(flat) : 0), [this, k, die, row] { cho_open[die][row]--; to_tile(k, 1); });
            }
            return;
        }
        bad("kind", "kind %d on the second plane", kind);
    }

    // -------------------------------------------------------------------------------------------- one cycle
    bool was_mi = false, was_si = false; u32 old_mi[MWORDS], old_si[SWORDS]; int stop_mi = 0, stop_si = 0;
    u64 still = 0, limit, idle = 0, n_mi = 0, n_si = 0, n_mo = 0, first_mo = 0, last_mo = 0, first_mi = 0, last_mi = 0;
    void before() {                                                     // inputs of this cycle
        while (!later.empty() && later.begin()->first <= now) { auto g = std::move(later.begin()->second); later.erase(later.begin()); g(); }
        if (moved) look();
        play();
        if (in_reset) { in_reset--; p.rst_n = false; } else p.rst_n = now >= 5;
        p.mo_v = p.so_v = false;
        if (p.rst_n && !strays.empty()) {
            memset(p.mo, 0x3C, sizeof p.mo);
            for (int i = MH / 32; i < MWORDS; i++) p.mo[i] = 0;
            put(p.mo, MH + HDR_ADDR_LSB, HDR_ADDR_W, strays.front()[0]); put(p.mo, MH + HDR_KIND_LSB, HDR_KIND_W, strays.front()[1] & 15); put(p.mo, MH + HDR_BAD_LSB, 1, strays.front()[1] >> 4);
            put(p.mo, MH + HDR_XM_LSB, HDR_XM_W, 1u << z.x); put(p.mo, MH + HDR_YM_LSB, HDR_YM_W, 1u << z.y);
            p.mo_v = true; strays.pop_front();
        } else if (p.rst_n && !active.empty() && !r.chance(gap_mo)) {
            size_t k = 0;
            if (!fifo) k = r.below(u32(active.size()));
            else for (size_t i = 1; i < active.size(); i++) if (active[i].no < active[k].no) k = i;
            Field &a = active[k];
            if (!a.sent) open[a.half * 16 + a.port]--;
            memset(p.mo, 0, sizeof p.mo);
            memcpy(p.mo, a.d[size_t(a.sent)].data(), 256);
            P(p.mo, MH, HDR_XM, 1u << z.x); P(p.mo, MH, HDR_YM, 1u << z.y); P(p.mo, MH, HDR_ADDR, a.place + u32(a.sent)); P(p.mo, MH, HDR_KIND, KIND_VEC);
            int px, py; z.node_of(a.half, a.port, px, py); P(p.mo, MH, HDR_PLACE, u32(px | py << 4 | (a.sent == 0) << 9));                 // D14: the port, and whether it is the first word of a field
            p.mo_v = true;
            u32 h[4] = {p.mo[64], p.mo[65], p.mo[66], u32(a.no)};
            log<4>(3, h);
            if (++a.sent == int(a.d.size())) { numbers.erase(int(a.place >> 9)); active.erase(active.begin() + long(k)); }
            if (!n_mo++) first_mo = now;
            last_mo = now;
        } else for (int i = 0; i < MWORDS; i++) p.mo[i] = u32(r.next());        // nothing valid: the wires carry anything
        if (p.rst_n && !so_q.empty() && so_q.begin()->first <= now && !r.chance(gap_so)) {
            memcpy(p.so, so_q.begin()->second.data(), sizeof p.so);
            so_q.erase(so_q.begin());
            p.so_v = true;
            log<SWORDS>(2, p.so);
        } else for (int i = 0; i < SWORDS; i++) p.so[i] = u32(r.next());
        auto stop = [&](int &n, double q) { if (n) n--; else if (r.chance(q / burst)) n = 1 + int(r.below(u32(2 * burst))); return n == 0; };
        p.mi_r = stop(stop_mi, stall_mi); p.si_r = stop(stop_si, stall_si);
    }
    void after() {                                                      // outputs before the edge
        if (!p.rst_n) { was_mi = was_si = false; if (now > 2 && (p.mi_v || p.si_v)) bad("reset", "a valid word while the tile is in reset"); now++; return; }
        if (was_mi && (!p.mi_v || memcmp(old_mi, p.mi, sizeof old_mi))) bad("hold", "a word for the memory plane changed or went away before it was taken");
        if (was_si && (!p.si_v || memcmp(old_si, p.si, sizeof old_si))) bad("hold", "a packet for the second plane changed or went away before it was taken");
        was_mi = p.mi_v && !p.mi_r; was_si = p.si_v && !p.si_r;
        if (was_mi) memcpy(old_mi, p.mi, sizeof old_mi);
        if (was_si) memcpy(old_si, p.si, sizeof old_si);
        still++;
        if (p.mi_v && p.mi_r) { mem_word(p.mi); still = 0; if (!n_mi++) first_mi = now; last_mi = now; }
        if (p.si_v && p.si_r) { sec_word(p.si); still = 0; n_si++; }
        if (p.mo_v || p.so_v) still = 0;
        now++;
    }
    bool done() {
        const bool over = script.empty() && !others_left && adds >= want_adds && quiet() && !moved;
        idle = over && still > 0 ? idle + 1 : 0;
        return idle > u64(o.i("settle", 300)) || still > limit || now > u64(o.i("cycles", 1000000000));
    }
    int finish() {
        const bool good = script.empty() && !others_left && adds >= want_adds && quiet();
        for (auto &e : others) if (e.state != 2 && shown < 25) printf("NOTE node (%d,%d,%d) waits: counter %u is %u, needs %u; counter %u is %u, needs %u; marks %u, needs %u\n", e.die, e.x, e.y, e.c[0], cnt[e.die][e.x][e.y][e.c[0] & 63], e.c[1], e.c[2], cnt[e.die][e.x][e.y][e.c[2] & 63], e.c[3], marks[e.die], e.c[5]), shown++;
        if (!good) {
            bad("still", "nothing moves any more: %zu steps of the script left, %zu records of other nodes, %llu of %llu ADDs, records without ACK %d, fields asked %zu, half sent %zu, writes open %d, events %d, read open %d", script.size(), others_left,
                (unsigned long long)adds, (unsigned long long)want_adds, recs_open, wait.size(), active.size(), writes_open, ev_open, reads_open);
        }
        for (auto *g : f) fclose(g);
        FILE *g = fopen((dir + "/mem.bin").c_str(), "wb");
        for (u64 k : touched) { fwrite(&k, 8, 1, g); fwrite(mem[k].data(), 1, 256, g); }
        fclose(g);
        std::string s;
        for (auto &a : faults) s += (s.empty() ? "\"" : ", \"") + a.first + "\": " + std::to_string(a.second);
        printf("RESULT {\"cycles\": %llu, \"faults\": {%s}, \"words_in\": %llu, \"words_out\": %llu, \"packets\": %llu, \"fields\": %llu, \"req_packets\": %llu, \"most_open\": %d, \"first_mo\": %llu, \"last_mo\": %llu, \"first_mi\": %llu, \"last_mi\": %llu, \"resets\": %d, \"rec_acks\": %llu}\n",
               (unsigned long long)now, s.c_str(), (unsigned long long)n_mo, (unsigned long long)hwrs, (unsigned long long)n_si, (unsigned long long)fields, (unsigned long long)packets_req, most_open, (unsigned long long)first_mo, (unsigned long long)last_mo,
               (unsigned long long)first_mi, (unsigned long long)last_mi, resets, (unsigned long long)rec_acks);
        fflush(stdout);
        return faults.empty() ? 0 : 1;
    }

    // -------------------------------------------------------------------------------------------- the file with everything that shall happen
    void load(const std::string &name) {
        limit = u64(o.i("still", 100000)); want_adds = u64(o.i("adds", 0));
        std::ifstream g(name, std::ios::binary);
        if (!g) { fprintf(stderr, "no file %s\n", name.c_str()); exit(2); }
        auto w = [&] { u32 v = 0; g.read(reinterpret_cast<char *>(&v), 4); return v; };
        for (;;) {
            const u32 op = w();
            if (!g || op == S_END) break;
            if (op == S_MEM) {                                          // a block of 4 KiB: die, half, port, place
                const u32 d = w(), h = w(), pt = w(), pl = w();
                for (u32 i = 0; i < 16; i++) { Word b; g.read(reinterpret_cast<char *>(b.data()), 256); mem[key(int(d), int(h), int(pt), u64(pl) << 4 | i)] = b; }
            } else if (op == S_OTHER) {
                Other e; e.die = int(w()); e.x = int(w()); e.y = int(w()); e.queue = e.y >> 8; e.y &= 255; for (auto &c : e.c) c = w();
                e.t[0] = int(w()); e.t[1] = int(w()); e.add_cnt = w(); e.add_val = w(); e.xm = w(); e.ym = w(); e.far = w(); e.marks = w();
                for (u32 n = w(); n; n--) { const u32 d = w(), h = w(), pt = w(), wd = w(); Word b; g.read(reinterpret_cast<char *>(b.data()), 256); e.w.emplace_back(key(int(d), int(h), int(pt), wd), b); }
                others.push_back(std::move(e)); others_left++;
            } else {
                Step s{op, w(), w(), w(), {}};
                if (op == S_PKT) g.read(reinterpret_cast<char *>(s.d.data()), SWORDS * 4);
                script.push_back(s);
            }
        }
    }
};
#undef F
#undef P
