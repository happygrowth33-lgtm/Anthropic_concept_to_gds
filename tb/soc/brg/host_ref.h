// The network as the host link sees it, written from docs/design/soc.md (5.3, 5.5, 6.1, 12): memory ports with the two words that each of them keeps for the
// host (collector 6), requests and their answers, registers. It takes the packets of the host link, checks every field, and answers after a random time.
//
// An address of the host: bit 39 = 0: HBM {die 38, half 37, byte 36:0}; bit 39 = 1: register {die 29, x 25+4, y 20+5, offset 0+20}, bits 47:40 and 38:30 are 0.
#pragma once
#include "ref.h"
#include <array>
#include <set>
typedef std::array<u32, 16> Line;                                       // 64 bytes

inline int href_bug() { static const char *e = getenv("HREFBUG"); static const int n = e ? atoi(e) : 0; return n; }       // mistakes planted in this reference, see run.py
struct Place { int x, y; u32 word; int quarter; };                      // where 64 bytes lie
inline Place where(int half, u32 a) {                                   // a: 31 bits, units of 64 bytes inside a half (soc.md 6.1)
    const u32 b = a >> 6;
    int p = 0;
    for (int i = 6; i >= 0; i--) { p = (p << 1 & 15) ^ (p & 8 ? 3 : 0); p ^= int(b >> (4 * i) & 15); }
    static const int row[4] = {5, 0, 7, 12};
    if (href_bug() == 1) p ^= half * 8;                                 // planted: near and far port of half 1 exchanged
    return {(p & 7) + 1, row[half * 2 + (p >> 3)], (b >> 4) << 4 | (a >> 2 & 15), int(a & 3)};
}
static const u32 PORT_WORDS = 1179648u * 16;                            // 4.5 GB of 256 bytes: what lies above does not exist

struct Net {
    Faults &f;
    Rnd r;
    int die, my_x, my_y;                                                // of the host link
    int lo, hi, far;                                                    // cycles until an answer; more for the other die
    i64 now = 0;
    u64 t = 0;
    // memory: one map for the package; key {die, half, a}
    std::unordered_map<u64, Line> mem;
    static u64 key(int d, int half, u32 a) { return u64(d) << 32 | u64(half) << 31 | a; }
    static Line fresh(u64 k) { Line l; fill(l.data(), 0, 512, k + 0x1234567); return l; }
    Line &line(u64 k) { auto i = mem.find(k); return i == mem.end() ? mem.emplace(k, fresh(k)).first->second : i->second; }
    // the other way round: which a does {port, word, quarter} name. Tried from the rule itself, no second formula
    static u32 back(int x, int y, u32 word, int quarter) {
        const int half = y > 6;
        for (u32 n = 0; n < 16; n++) { const u32 a = (word >> 4) << 10 | n << 6 | (word & 15) << 2 | u32(quarter); const Place w = where(half, a); if (w.x == x && w.y == y) return a; }
        return ~0u;
    }
    struct Coll { bool open = false, wait = false; u32 word = 0; int have = 0; Line d[4]; bool single = false; int q = 0; };
    Coll coll[2][32][2];                                                // die, port, word of the collector
    int turn[2][32] = {}, fields[2][32] = {}, most_fields = 0;
    std::multimap<i64, std::pair<int, int>> acks;                       // due -> {die * 32 + port, word}
    struct Field { i64 due; int d, port; u32 a; int n, at; int place; };        // n answers of 64 bytes, at: the next one
    std::deque<Field> queue[2][32];                                     // a port answers its fields in turn
    std::set<int> tags;                                                 // addresses of answers that are under way
    struct Reg { int die, x, y, offset, strobe; u32 data; bool add; };
    std::deque<Reg> regs;                                               // writes of registers and bells that came
    std::deque<Pkt> out;                                                // for the host link
    std::deque<Pkt> said;                                               // answers of its own registers
    u64 n_hwq = 0, n_req = 0, n_hrd = 0;

    Net(Faults &ff, u64 seed, int d, int x, int y, int l, int h, int fa) : f(ff), r(seed), die(d), my_x(x), my_y(y), lo(l), hi(h), far(fa) {}
    int until(int d) { return r.range(lo, hi) + (d != die ? far : 0); }

    void take(const Pkt &p) {
        const int x = one(p.hdr(FD(HDR_XM))), y = one(p.hdr(FD(HDR_YM))), d = die ^ int(p.hdr(FD(HDR_FAR)));
        if (p.hdr(FD(HDR_BAD))) f.add(t, "packet", Ref::str(p) + ": bad is set");
        switch (p.kind()) {
        case KIND_HWQ: {
            n_hwq++;
            const int port = port_of(x, y), w = int(p.ext(FD(X_HWQ_CPLACE))), q = int(p.ext(FD(X_HWQ_QUARTER)));
            const bool single = p.ext(FD(X_HWQ_SINGLE));
            const u32 word = u32(p.addr(FD(A_HWQ_WORD)));
            if (port < 0 || w > 1) { f.add(t, "packet", Ref::str(p) + ": no port, or a word that the host does not have"); return; }
            if (p.ext(FD(X_HWQ_COLL)) != 6 || int(p.ext(FD(X_HWQ_X))) != my_x || int(p.ext(FD(X_HWQ_Y))) != my_y || int(p.ext(FD(X_HWQ_FAR))) != (d ^ die))
                f.add(t, "packet", Ref::str(p) + ": collector or sender is wrong");
            if (word >= PORT_WORDS) f.add(t, "packet", Ref::str(p) + ": behind the end of the port");
            Coll &c = coll[d][port][w];
            if (c.wait) { f.add(t, "place", Ref::str(p) + ": word of the collector used before its ACK"); return; }
            if (!c.open) {
                if (turn[d][port] != w) f.add(t, "place", Ref::str(p) + ": words of the collector are not used in turn");
                turn[d][port] = w ^ 1;
                c = Coll(); c.open = true; c.word = word; c.single = single; c.q = q;
            } else if (c.single || single || c.word != word || (c.have >> q & 1)) { f.add(t, "place", Ref::str(p) + ": does not fit the word that is open"); return; }
            c.have |= 1 << q;
            for (int i = 0; i < 16; i++) c.d[q][size_t(i)] = p.w[i];
            if (single || c.have == 15) { c.open = false; c.wait = true; acks.emplace(now + until(d), std::make_pair(d * 32 + port, w)); }
            break;
        }
        case KIND_REQ: {
            n_req++;
            const u64 rxm = p.ext(FD(X_REQ_RXM)), rym = p.ext(FD(X_REQ_RYM));
            if (one(rxm) != my_x || one(rym) != my_y || p.ext(FD(X_REQ_RKIND)) != 3 || p.ext(FD(X_REQ_CONV)) || p.ext(FD(X_REQ_MEMBERS)) || int(p.ext(FD(X_REQ_RFAR))) != (d ^ die) || y < 0)
                f.add(t, "packet", Ref::str(p) + ": who gets the answer, kind or far is wrong");
            u64 columns = 0;
            for (int i = 0; i < 8; i++) {
                const int b = 64 * i;
                if (!get(p.w, b + F_REQ_FIELD_VALID_LSB, 1)) continue;
                columns |= 1ull << (i + 1);
                const u32 word = u32(get(p.w, b + F_REQ_FIELD_WORD_LSB, F_REQ_FIELD_WORD_W));
                const int words = int(get(p.w, b + F_REQ_FIELD_WORDS_LSB, F_REQ_FIELD_WORDS_W)) + 1, place = int(get(p.w, b + F_REQ_FIELD_PLACE_LSB, F_REQ_FIELD_PLACE_W)), port = port_of(i + 1, y);
                if (port < 0 || int(word & 15) + words > 16 || word >= PORT_WORDS || get(p.w, b + F_REQ_FIELD_GIDX_LSB, F_REQ_FIELD_GIDX_W)) { f.add(t, "packet", Ref::str(p) + ": field " + std::to_string(i)); continue; }
                if (++fields[d][port] > 32) f.add(t, "place", Ref::str(p) + ": more than 32 fields open at a port");
                most_fields = std::max(most_fields, fields[d][port]);
                for (int k = 0; k < 4 * words; k++) if (!tags.insert(place + k).second || place + k >= 1 << 14) f.add(t, "tag", Ref::str(p) + ": two answers with one address");
                queue[d][port].push_back({now + until(d), d, port, back(i + 1, y, word, 0), 4 * words, 0, place});
            }
            if (!columns || columns != p.hdr(FD(HDR_XM))) f.add(t, "packet", Ref::str(p) + ": columns of the header and valid fields differ");
            break;
        }
        case KIND_REG:
            if (p.addr(FD(A_REG_OP)) == 2) { said.push_back(p); break; }
            if (p.addr(FD(A_REG_OP)) != 1 || x < 0 || y < 0) f.add(t, "packet", Ref::str(p) + ": only writes of one node are allowed");
            regs.push_back({d, x, y, int(p.addr(FD(A_REG_OFFSET))) * 4, int(p.ext(FD(X_REG_STROBE))), p.w[0], false});
            break;
        case KIND_ADD: regs.push_back({d, x, y, int(p.addr(FD(A_ADD_COUNTER))) * 4, 15, u32(p.addr(FD(A_ADD_VALUE))), true}); break;
        default: f.add(t, "packet", Ref::str(p) + ": the host sends no such kind");
        }
    }
    Pkt to_host(int kind) {
        Pkt p; fill(p.w, 0, 576, r.next());
        p.hdr(FD(HDR_XM), 1ull << my_x); p.hdr(FD(HDR_YM), 1ull << my_y); p.hdr(FD(HDR_KIND), u64(kind));
        return p;
    }
    void tick() {                                                       // one cycle
        now++;
        while (!acks.empty() && acks.begin()->first <= now) {           // now the word is stored, and the ACK leaves
            const int s = acks.begin()->second.first, w = acks.begin()->second.second, d = s >> 5, port = s & 31;
            static const int py[4] = {5, 0, 7, 12};
            const int x = (port & 7) + 1, y = py[port >> 3];
            Coll &c = coll[d][port][w];
            for (int q = 0; q < 4; q++) if (c.have >> q & 1) line(key(d, y > 6, back(x, y, c.word, q))) = c.d[q];
            c.wait = false;
            Pkt p = to_host(KIND_ACK);
            p.addr(FD(A_ACK_PLACE), u64(w)); p.addr(FD(A_ACK_X), u64(x)); p.addr(FD(A_ACK_Y), u64(y)); p.addr(FD(A_ACK_QUEUE), u64((d != die) | (r.one_in(2) ? 2 : 0)));     // D3, D19: bit 1 may be set
            out.push_back(p);
            acks.erase(acks.begin());
        }
        const int d = int(r.below(2)), port = int(r.below(32));         // one port after the other in any order, one answer each time
        for (int k = 0; k < 64; k++) {
            const int s = (d * 32 + port + k) & 63;
            auto &q = queue[s >> 5][s & 31];
            if (q.empty() || q.front().due > now || out.size() > 8) continue;
            Field &e = q.front();
            Pkt p = to_host(KIND_HRD);
            put(p.w, HDR[SEC] + HDR_ADDR_LSB, 25, u64(e.place + e.at));
            const Line &l = line(key(e.d, (e.port >> 4) & 1, e.a + u32(e.at)));
            for (int i = 0; i < 16; i++) p.w[i] = l[size_t(i)];
            out.push_back(p); n_hrd++;
            tags.erase(e.place + e.at);
            if (++e.at == e.n) { fields[e.d][e.port]--; q.pop_front(); }
            break;
        }
    }
    bool idle() const { if (!acks.empty() || !out.empty()) return false; for (auto &a : queue) for (auto &b : a) if (!b.empty()) return false; return true; }
};
