// What the bridge between the dies has to do, written from docs/design/soc.md (5.2 to 5.5 and 12) and from nothing else; what a loss is reported as and what
// the bridge says on its own: from the list of its ports.
//
// Whoever drives the bridge tells it every packet that the bridge takes out of the mesh of one die (take), every packet that it puts into the mesh of the
// other one (give) and every report of a loss (report). It knows no clock and no circuit. Rules:
//   - a packet with far = 1 comes out in the other die once, with the same bits, far = 0; second plane in row 6, writes (HWR) in row 5 if the target row is
//     below 6 and in row 7 if it is above
//   - a write gets a place 96 to 127 that is free at its port and keeps it until the port gives it back: ACK {what 0, place, x, y of the port} at (9,6)
//   - this ACK comes out in the die of the sender as ACK {what 1, place = number i of the sender, x, y of the port} for the tile that the first place names.
//     Every write gets exactly one, also a lost one
//   - two packets of one plane from one sender to one target keep their order: writes among themselves, all others among themselves (writes go another way)
//   - a link that breaks and comes back loses nothing. When the other die was reset, or the link stays away, what cannot be said to have arrived is
//     reported once; a write that came out just before the other die was reset may be reported, too, nothing else is ever both
//   - a die that is reset before its bridge can have said that anything came may get the same packets once more: what it had before is gone with the reset
// Mistakes can be planted in the reference itself (REFBUG = 1 ..): run.py self shows that each of them is seen.
#pragma once
#include "../mesh/bench.h"
#include "soc_rec.h"
#include <unordered_map>

enum { MEM = 0, SEC = 1 };
static const int WORDS[2] = {67, 20}, BITS[2] = {2116, 634}, HDR[2] = {2048, 576}, EXT = 512;      // 32-bit words and bits of a packet; where header and extra begin
struct Fld { int lsb, w; };
#define FD(n) Fld{n##_LSB, n##_W}

struct Pkt {                                                            // {header, extra (second plane only), data}
    int plane = SEC;
    u32 w[67] = {};
    u64 hdr(Fld f) const { return get(w, HDR[plane] + f.lsb, f.w); }
    void hdr(Fld f, u64 v) { put(w, HDR[plane] + f.lsb, f.w, v); }
    u64 addr(Fld f) const { return get(w, HDR[plane] + HDR_ADDR_LSB + f.lsb, f.w); }
    void addr(Fld f, u64 v) { put(w, HDR[plane] + HDR_ADDR_LSB + f.lsb, f.w, v); }
    u64 ext(Fld f) const { return get(w, EXT + f.lsb, f.w); }
    void ext(Fld f, u64 v) { put(w, EXT + f.lsb, f.w, v); }
    u64 dat(Fld f) const { return get(w, f.lsb, f.w); }
    void dat(Fld f, u64 v) { put(w, f.lsb, f.w, v); }
    u64 id() const { return get(w, 0, 64); }                            // the bench writes a number that it never uses twice into the lowest 64 bits of the data
    int kind() const { return int(hdr(FD(HDR_KIND))); }
    bool hwr() const { return plane == MEM && kind() == KIND_HWR; }
    void load(int pl, const u32 *d) { plane = pl; memcpy(w, d, size_t(WORDS[pl]) * 4); w[WORDS[pl] - 1] &= (1u << (BITS[pl] & 31)) - 1; }
};
inline int one(u64 mask) { return mask && !(mask & (mask - 1)) ? __builtin_ctzll(mask) : -1; }      // the only bit of a mask, or -1

// Tile that owns a place of the sending side: {0, tile number 7, i 2} or {1, x - 1 (3), i 6}; tile number = 32 x half + 8 x row in the half + x - 1
struct Owner { int x, y, i; };
inline Owner owner(int place) {
    if (place >> 9) return {(place >> 6 & 7) + 1, 6, place & 63};
    const int t = place >> 2 & 127, half = t >> 5, row = t >> 3 & 3;
    return {(t & 7) + 1, (half ? 8 : 1) + row, place & 3};
}
inline int port_of(int x, int y) {                                      // 0 to 31, or -1 if no port of HBM stands there
    const int r = y == 5 ? 0 : y == 0 ? 1 : y == 7 ? 2 : y == 12 ? 3 : -1;
    return x < 1 || x > 8 || r < 0 ? -1 : r * 8 + x - 1;
}

struct Ref {
    struct Way { Pkt p; int row, sx, sy; u64 seq, t; bool may = false, again = false; };                // p: as it has to come out (the place of a write is free to choose); may: it need not come any more; again: it was there before the reset of this die
    struct Word { Pkt p; int x, y; u64 seq = 0, t = 0; bool out = false, stored = false, lost = false; };    // a write until its place has come back; x, y: port; seq, t: of the ACK
    struct Held { int place0 = -1; bool orphan = false; };              // a word that the port has not given back yet; orphan: nobody waits for its ACK any more
    std::unordered_map<u64, Way> way[2];                                // by the die that it comes from
    std::map<int, Word> open[2];                                        // by the die of the sender; key: place of the sender
    Held held[2][32][32];                                               // die, port, place - 96
    enum Fate : char { UNDER_WAY, OUT, LOST, BOTH };
    std::unordered_map<u64, Fate> fate;                                 // of every packet with a number
    std::unordered_multimap<u64, u64> names[2];                         // header -> number, for reports of packets that are not writes
    std::vector<u64> last[3][2];                                        // class (writes, other memory words, small packets), die that it comes from; sender x target: last one that came out
    u64 seq = 0;
    Faults &f;
    int bug = 0;
    bool loss[2] = {};                                                  // set by the bench: the other die was reset, or the link has been away for too long: reports are right now
    int dead_acks[2] = {}, events[2] = {}, event_open[2] = {};          // ACKs for a die that was reset: they may be reported; events of the bridge; not yet given back
    std::vector<Way> came[2];                                           // by the die that it comes from: what came out in the first moments of a session
    u64 since[2] = {}, young = 6000000, twice[2] = {};                  // by die: when the first packet came out since the last reset, ps; so long it may take until the other side knows of it
    u64 reports[2][2] = {}, doubt[2] = {}, own_acks[2] = {};            // by die and plane; both delivered and reported; ACKs that the bridge gave for lost writes
    // for the measurements
    struct Sum { u64 n = 0; double t = 0; u64 lo = ~0ull, hi = 0; void add(u64 d) { n++; t += double(d); if (d < lo) lo = d; if (d > hi) hi = d; } double mean() const { return n ? t / double(n) : 0; } };
    Sum late[2][3];                                                     // from die; words, small packets, ACKs of words: time from mesh to mesh, ps
    u64 way_mem[2] = {}, most_way[2] = {};                              // memory words that the bridge has taken and not given yet
    std::vector<int> stored[2];                                         // writes that came out: port * 32 + place - 96, for the model of the ports
    std::vector<int> freed[2];                                          // places of the senders of this die that are free again, for the traffic
    std::vector<Pkt> said[2];                                           // packets of the bridge itself, for the bench: events, answers of registers, ADD

    explicit Ref(Faults &ff) : f(ff) { for (auto &a : last) for (auto &b : a) b.assign(170 * 170, 0); if (const char *e = getenv("REFBUG")) bug = atoi(e); }
    static std::string str(const Pkt &p) {
        char b[200];
        snprintf(b, sizeof b, "%s kind %d xm %03x ym %05x far %d addr %07x place %d id %016llx", p.plane ? "second" : "memory", p.kind(), int(p.hdr(FD(HDR_XM))), int(p.hdr(FD(HDR_YM))),
                 int(p.hdr(FD(HDR_FAR))), int(get(p.w, HDR[p.plane] + HDR_ADDR_LSB, 25)), p.plane ? -1 : int(p.hdr(FD(HDR_PLACE))), (unsigned long long)p.id());
        return b;
    }
    static u64 name(int plane, const u32 *w, int lsb) { const u64 lo = get(w, lsb, 58), hi = plane ? 0 : get(w, lsb + 58, 10); return Rnd::mix(lo ^ hi << 58 ^ u64(plane) << 63) + hi; }

    // ---- taken out of the mesh of die d. sx, sy: node that sent it (the bench knows)
    void take(int d, const Pkt &p, int sx, int sy, u64 t) {
        seq++;
        if (p.plane == SEC && !p.hdr(FD(HDR_FAR))) {                    // for the bridge itself
            if (p.kind() != KIND_ACK) return;                           // registers: the bench looks at the answers
            if (p.addr(FD(A_ACK_WHAT)) == 2) { event_open[d]--; return; }
            const int port = port_of(int(p.addr(FD(A_ACK_X))), int(p.addr(FD(A_ACK_Y)))), pl = int(p.addr(FD(A_ACK_PLACE)));    // a port gives a place back
            if (port < 0 || pl < 96 || pl > 127 || held[d][port][pl - 96].place0 < 0) { f.add(t, "bench", "an ACK that nobody can have sent: " + str(p)); return; }
            Held &h = held[d][port][pl - 96];
            if (!h.orphan) { Word &w = open[1 - d][h.place0]; w.stored = true; w.seq = seq; w.t = t; }
            h = Held();
            return;
        }
        Way w{p, 6, sx, sy, seq, t};
        const int y = one(p.hdr(FD(HDR_YM)));
        w.p.hdr(FD(HDR_FAR), 0);
        if (p.hwr()) w.row = y < 6 ? 5 : 7;
        if (bug == 1 && p.hwr()) w.row = y < 12 ? 5 : 7;                                                // planted: port row 7 belongs to half 0
        if (bug == 2) w.p.hdr(FD(HDR_FAR), 1);                                                          // planted: far stays
        if (fate.count(p.id())) f.add(t, "bench", "number used twice");
        fate[p.id()] = UNDER_WAY;
        way[d].emplace(p.id(), w);
        if (p.hwr()) {
            const int place0 = int(p.hdr(FD(HDR_PLACE)));
            if (open[d].count(place0)) f.add(t, "bench", "place of a sender used twice");
            Word &o = open[d][place0]; o = Word(); o.p = p; o.x = one(p.hdr(FD(HDR_XM))); o.y = y;
        } else names[d].emplace(name(p.plane, p.w, HDR[p.plane]), p.id());
        if (p.plane == MEM && ++way_mem[d] > most_way[d]) most_way[d] = way_mem[d];
    }

    // ---- put into the mesh of die d in this row
    void give(int d, int row, const Pkt &p, u64 t) {
        const int from = 1 - d;
        auto it = way[from].find(p.id());
        if (it == way[from].end()) {
            if (p.plane == SEC && local(d, row, p, t)) return;
            auto h = fate.find(p.id());
            if (bug == 8 && h != fate.end() && h->second == OUT) return;                               // planted: what comes twice is let through
            f.add(t, h == fate.end() ? "unknown" : h->second == OUT ? "twice" : "both", str(p) + " in die " + std::to_string(d) + " row " + std::to_string(row) + (h != fate.end() && h->second == LOST ? ", but it was reported as lost" : ""));
            return;
        }
        Way &w = it->second;
        if (row != w.row) f.add(t, "row", str(p) + " in row " + std::to_string(row) + ", expected " + std::to_string(w.row));
        Pkt q = p;
        const bool hwr = p.hwr() && w.p.hwr();
        if (hwr) q.hdr(FD(HDR_PLACE), w.p.hdr(FD(HDR_PLACE)));
        if (bug == 3) q.hdr(FD(HDR_BAD), w.p.hdr(FD(HDR_BAD)));                                          // planted: bad is not compared
        for (int i = 0; i < WORDS[p.plane]; i++)
            if (u32 x = q.w[i] ^ w.p.w[i]) { f.add(t, i * 32 >= HDR[p.plane] ? "header" : "data", str(p) + ": bit " + std::to_string(i * 32 + __builtin_ctz(x)) + " is wrong, wanted " + str(w.p)); break; }
        if (hwr) {
            const int port = port_of(one(w.p.hdr(FD(HDR_XM))), one(w.p.hdr(FD(HDR_YM)))), pl = int(p.hdr(FD(HDR_PLACE))), place0 = int(w.p.hdr(FD(HDR_PLACE)));
            if (pl < 96 || pl > 127) f.add(t, "place", str(p) + ": not a place of the bridge");
            else if (held[d][port][pl - 96].place0 >= 0 && bug != 4) f.add(t, "place", str(p) + ": this place is still in use");      // bug 4: planted, not looked at
            else { held[d][port][pl - 96] = {place0, w.may}; stored[d].push_back(port * 32 + pl - 96); }
            if (!w.may) open[from][place0].out = true;
        }
        order(p.plane == SEC ? 2 : p.hwr() ? 0 : 1, from, w.sx, w.sy, w.p, w.seq, t);
        if (!w.again) late[from][p.plane].add(t - w.t);
        if (w.again) twice[from]++;
        else if (p.plane == MEM && !w.may) way_mem[from]--;
        fate[p.id()] = OUT;
        if (!since[d]) since[d] = t;
        if (t - since[d] < young) came[from].push_back(w);
        if (bug != 6) way[from].erase(it);                                                              // planted: what came out stays in the list
    }

    // ---- packets that the bridge makes itself: ACK for a sender, event for the controller, answer of a register, ADD on an error
    bool local(int d, int row, const Pkt &p, u64 t) {
        const int x = one(p.hdr(FD(HDR_XM))), y = one(p.hdr(FD(HDR_YM)));
        if (p.kind() == KIND_REC && x == 0 && y == 6 && p.dat(FD(EV_TYPE)) == 3 && p.dat(FD(EV_X)) == 9 && p.dat(FD(EV_Y)) == 6) {
            events[d]++;
            if (++event_open[d] > 1) f.add(t, "event", "a second event before the first one was taken");
            if (int(p.dat(FD(EV_DIE))) != d || p.addr(FD(A_REC_QUEUE)) || p.hdr(FD(HDR_FAR))) f.add(t, "event", str(p) + ": die, queue or far is wrong");
            said[d].push_back(p);
            return true;
        }
        if ((p.kind() == KIND_REG && p.addr(FD(A_REG_OP)) == 2) || p.kind() == KIND_ADD) { said[d].push_back(p); return true; }
        if (p.kind() != KIND_ACK || p.addr(FD(A_ACK_WHAT)) != 1) return false;
        const int i = int(p.addr(FD(A_ACK_PLACE)));
        int place0 = -1;                                                // the place of the sender that these numbers name
        if (x >= 1 && x <= 8 && y == 6 && i < 64) place0 = 512 + (x - 1) * 64 + i;
        else if (x >= 1 && x <= 8 && y >= 1 && y <= 4 && i < 4) place0 = ((y - 1) * 8 + x - 1) * 4 + i;
        else if (x >= 1 && x <= 8 && y >= 8 && y <= 11 && i < 4) place0 = ((y - 8) * 8 + x - 1 + (bug == 7 ? 0 : 32)) * 4 + i;                      // bug 7: planted, half forgotten
        auto it = open[d].find(place0);
        if (place0 < 0 || it == open[d].end()) { f.add(t, "ack", str(p) + ": no write of this tile waits for that"); return true; }
        Word &w = it->second;
        if (!w.stored && !w.lost) { f.add(t, "ack", str(p) + ": this write has neither been stored nor reported as lost"); return true; }
        if (row != 6) f.add(t, "row", str(p) + " in row " + std::to_string(row));
        if (int(p.addr(FD(A_ACK_X))) != w.x || int(p.addr(FD(A_ACK_Y))) != w.y) f.add(t, "ack", str(p) + ": wrong port, wanted " + std::to_string(w.x) + "," + std::to_string(w.y));
        if (p.hdr(FD(HDR_FAR)) || p.hdr(FD(HDR_BAD)) || p.addr(FD(A_ACK_QUEUE)) || p.addr(Fld{22, 3})) f.add(t, "header", str(p) + ": far, bad, queue or a free bit is not 0");
        if (w.lost) own_acks[d]++;
        else { order(2, d == 0 ? 1 : 0, w.x, w.y, p, w.seq, t); late[d][2].add(t - w.t); }
        open[d].erase(it);
        freed[d].push_back(place0);
        return true;
    }

    void order(int cls, int from, int sx, int sy, const Pkt &p, u64 s, u64 t) {
        const u64 xm = p.hdr(FD(HDR_XM)), ym = p.hdr(FD(HDR_YM));
        for (u64 a = xm; a; a &= a - 1)
            for (u64 b = ym; b; b &= b - 1) {
                u64 &l = last[cls][from][size_t((sy * 10 + sx) * 170 + __builtin_ctzll(b) * 10 + __builtin_ctzll(a))];
                if (s < l && bug != 5) { f.add(t, "order", str(p) + " came after a later one of the same sender (" + std::to_string(sx) + "," + std::to_string(sy) + ")"); return; }     // bug 5: planted, not looked at
                l = s;
            }
    }

    // ---- the bridge of die d reports a packet of its die as lost. h: header as it came out of the mesh, 68 or 58 bits
    void report(int d, int plane, const u32 *h, u64 t) {
        reports[d][plane]++;
        Pkt p; p.plane = plane;
        for (int i = 0; i < (plane ? 58 : 68); i++) put(p.w, HDR[plane] + i, 1, get(h, i, 1));
        if (!loss[d]) f.add(t, "report", str(p) + ": reported as lost, but the other die lives and the link was away for a short time only");
        if (p.hwr()) {
            const int place0 = int(p.hdr(FD(HDR_PLACE)));
            auto it = open[d].find(place0);
            if (it == open[d].end()) { f.add(t, "report", str(p) + ": no such write is open"); return; }
            Word &w = it->second;
            for (int i = 0; i < 68; i += 4) if (get(p.w, 2048 + i, 4) != get(w.p.w, 2048 + i, 4)) { f.add(t, "report", str(p) + ": another header than " + str(w.p)); break; }
            if (w.lost) f.add(t, "report", str(p) + ": for the second time");
            w.lost = true;
            if (w.out) {
                doubt[d]++; fate[w.p.id()] = BOTH; w.stored = false; way[d].erase(w.p.id());
                for (auto &a : held[1 - d]) for (auto &b : a) if (b.place0 == place0) b.orphan = true;
            } else { fate[w.p.id()] = LOST; way[d].erase(w.p.id()); way_mem[d]--; }
            return;
        }
        u64 id = 0, out = 0;
        auto r = names[d].equal_range(name(plane, p.w, HDR[plane]));
        for (auto i = r.first; i != r.second; ++i) { if (fate[i->second] == UNDER_WAY) { id = i->second; break; } if (fate[i->second] == OUT) out = i->second; }
        if (id) { fate[id] = LOST; way[d].erase(id); if (plane == MEM) way_mem[d]--; return; }
        if (out) { fate[out] = BOTH; doubt[d]++; way[d].erase(out); return; }
        if (plane == SEC && p.kind() == KIND_ACK && dead_acks[d] > 0) { dead_acks[d]--; return; }        // an ACK for a sender that was reset
        f.add(t, "report", str(p) + ": nobody has sent that, or it has been reported before");
    }

    // ---- die d is reset with its mesh, ports and tiles
    void reset(int d, u64 t) {
        const int e = 1 - d;
        if (since[d] && t - since[d] < young) for (Way &w : came[e]) {  // the other bridge cannot know yet that these came
            if (fate[w.p.id()] != OUT || (w.p.hwr() && !w.may && !open[e].count(int(w.p.hdr(FD(HDR_PLACE)))))) continue;
            w.again = true;
            way[e].emplace(w.p.id(), w);
        }
        for (int i = 0; i < 2; i++) { came[i].clear(); since[i] = 0; }
        for (auto &l : last) std::fill(l[e].begin(), l[e].end(), 0);    // and the order begins again for this die
        for (auto &w : way[d]) w.second.may = true;                     // what it sent may still come out, or not
        for (auto &a : held[e]) for (auto &b : a) if (b.place0 >= 0) b.orphan = true;                      // its words in the ports of the other die
        for (auto &w : open[d]) if (w.second.stored) dead_acks[e]++;    // their ACKs may be under way; nobody may see them any more
        dead_acks[e] += 1024;                                           // and those that come later: they may be reported or dropped
        open[d].clear();
        for (auto &a : held[d]) for (auto &b : a) b = Held();
        stored[d].clear(); freed[d].clear(); said[d].clear();
        event_open[d] = 0; way_mem[d] = 0;
    }
    // ---- when everything has to be there
    void end(u64 t) {
        for (int d = 0; d < 2; d++) {
            for (auto &w : way[d]) if (!w.second.may && !w.second.again) f.add(t, "missing", str(w.second.p) + " from die " + std::to_string(d) + ", taken at " + std::to_string(w.second.t));
            for (auto &b : open[d]) if (b.second.out || b.second.lost) f.add(t, "missing", "ACK for place " + std::to_string(b.first) + " of a sender in die " + std::to_string(d) + ", port " + std::to_string(b.second.x) + "," + std::to_string(b.second.y));
        }
    }
    bool empty() const {
        for (int d = 0; d < 2; d++) { if (!open[d].empty()) return false; for (auto &w : way[d]) if (!w.second.may && !w.second.again) return false; }
        return true;
    }
};
