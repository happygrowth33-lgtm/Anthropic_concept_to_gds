// nodes.h: nodes of the small die that only behave like nodes. They play what the reference has written into play.bin (prep.py): a record comes, its counters
// allow it, the words of the reference are asked for, every answer is compared byte by byte, the bytes of the reference are written, all acknowledgements are
// waited for, then the ADD goes out. The rules of the places (soc.md 5.5) are kept as a real node has to keep them. The same code stands behind the stand-ins of
// the Verilog bench and in the small program without Verilog (mini.cpp) that tests the checker.
// Faults for the test of the checker: `plant` names one, it strikes once.
#pragma once
#include <algorithm>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <functional>
#include <map>
#include <set>
#include <string>
#include <vector>
typedef uint64_t u64;
typedef uint32_t u32;
typedef uint8_t u8;

struct Rng {                                                            // splitmix64
    u64 s = 1;
    u64 next() { u64 z = s += 0x9E3779B97F4A7C15ull; z = (z ^ z >> 30) * 0xBF58476D1CE4E5B9ull; z = (z ^ z >> 27) * 0x94D049BB133111EBull; return z ^ z >> 31; }
    u32 below(u32 n) { return u32((next() >> 32) * u64(n) >> 32); }
    int range(int a, int b) { return a + int(below(u32(b - a + 1))); }
    bool one_in(u32 n) { return below(n) == 0; }
};

// ------------------------------------------------------------------------------------------------ packets
enum { MEMW = 67, SECW = 20 };                                          // 32-bit words of a packet: 2,116 and 634 bits
enum { BLK, OPR, HWR, VEC };
enum { REQ, ADD, ACK, REC, REG, HWQ, HRD, ACT, CHO };
static const u32 NONE = 0xFFFFFFFFu;
inline u64 get(const u32 *w, int lsb, int n) {
    u64 v = 0;
    for (int i = 0; i < n;) {
        const int k = (lsb + i) >> 5, s = (lsb + i) & 31, m = std::min(32 - s, n - i);
        v |= u64(w[k] >> s & (m == 32 ? ~0u : (1u << m) - 1)) << i;
        i += m;
    }
    return v;
}
inline void put(u32 *w, int lsb, int n, u64 v) {
    for (int i = 0; i < n;) {
        const int k = (lsb + i) >> 5, s = (lsb + i) & 31, m = std::min(32 - s, n - i);
        const u32 mask = (m == 32 ? ~0u : (1u << m) - 1) << s;
        w[k] = (w[k] & ~mask) | (u32(v >> i) << s & mask);
        i += m;
    }
}
struct Pkt {
    int plane = 0;                                                      // 0 memory plane, 1 second plane
    u32 w[MEMW] = {};
    int h() const { return plane ? 576 : 2048; }                        // where the header stands
    u32 f(int b, int n) const { return u32(get(w, h() + b, n)); }
    void f(int b, int n, u32 v) { put(w, h() + b, n, v); }
    u32 xm() const { return f(0, 10); }
    u32 ym() const { return f(10, 17); }
    u32 far() const { return f(27, 1); }
    u32 addr() const { return f(29, 25); }
    u32 kind() const { return f(54, 4); }
    u32 place() const { return f(58, 10); }
    u64 extra() const { return get(w, 512, 64); }
    static Pkt make(int plane, int kind, u32 xm, u32 ym, u32 addr, u32 far = 0, u32 place = 0) {
        Pkt p;
        p.plane = plane;
        p.f(0, 10, xm); p.f(10, 17, ym); p.f(27, 1, far); p.f(29, 25, addr); p.f(54, 4, u32(kind));
        if (!plane) p.f(58, 10, place);
        return p;
    }
};
inline u32 ack_addr(int x, int y, int what, int place, int queue) { return u32(place | what << 8 | y << 10 | x << 15 | queue << 19); }

// ------------------------------------------------------------------------------------------------ what the reference says
struct Ask { int px, py; u32 word; int words, kind; u32 xm, ym, place; int members; u32 gidx; int conv; const u32 *data; };
struct Write { int px, py; u32 word, place; int far; const u32 *data; };
struct Quarter { int px, py; u32 word; int quarter, coll, cplace, single; const u32 *data; };
struct Act { u32 word; const u32 *d; };
struct Cho { int n; const u32 *c; };
struct Add { u32 xm, ym; int far, counter, value; };
struct Raw { u32 xm, ym; int kind; u32 addr; const u32 *extra, *data; };
struct Num { int step, px, py; u32 word; int quarter; const u32 *data; };
struct Reg { int step; u32 xm, ym, addr, value; };
struct Record {
    int step, no, x, y, cls, queue; u32 xm, ym; bool last;
    const u32 *rec;
    std::vector<Ask> ask; std::vector<Write> hwr; std::vector<Quarter> hwq; std::vector<Act> act; std::vector<Cho> cho; std::vector<const u32 *> event; std::vector<Add> add;
};
struct Play {
    std::vector<u32> b;
    int nx, ny, steps, entries, cx, cy, vy; u32 places; int end_cnt, end_val;
    std::vector<Raw> setup; std::vector<Num> between; std::vector<Reg> regs; std::vector<Record> rec;
    bool load(const std::string &name) {
        FILE *f = fopen(name.c_str(), "rb");
        if (!f) return false;
        fseek(f, 0, SEEK_END);
        b.resize(size_t(ftell(f)) / 4);
        rewind(f);
        const bool ok = fread(b.data(), 4, b.size(), f) == b.size();
        fclose(f);
        if (!ok || b[0] != 0x32444944) return false;
        const u32 *p = b.data() + 1;
        auto n = [&] { return int(*p++); };
        auto skip = [&](int k) { const u32 *q = p; p += k; return q; };
        nx = n(); ny = n(); steps = n(); entries = n();
        const int nr = n(), ns = n(), nb = n(), ng = n();
        cx = n(); cy = n(); vy = n(); places = *p++; end_cnt = n(); end_val = n();
        for (int i = 0; i < ns; i++) { Raw r; r.xm = *p++; r.ym = *p++; r.kind = n(); r.addr = *p++; r.extra = skip(2); r.data = skip(16); setup.push_back(r); }
        for (int i = 0; i < nb; i++) { Num r; r.step = n(); r.px = n(); r.py = n(); r.word = *p++; r.quarter = n(); r.data = skip(16); between.push_back(r); }
        for (int i = 0; i < ng; i++) { Reg r; r.step = n(); r.xm = *p++; r.ym = *p++; r.addr = *p++; r.value = *p++; regs.push_back(r); }
        for (int i = 0; i < nr; i++) {
            Record r;
            r.step = n(); r.no = n(); r.x = n(); r.y = n(); r.cls = n(); r.queue = n(); r.xm = *p++; r.ym = *p++;
            const int na = n(), nw = n(), nq = n(), nt = n(), nc = n(), ne = n(), nd = n();
            r.last = n();
            r.rec = skip(16);
            for (int k = 0; k < na; k++) { Ask a; a.px = n(); a.py = n(); a.word = *p++; a.words = n(); a.kind = n(); if (a.kind == 2) a.kind = VEC; a.xm = *p++; a.ym = *p++; a.place = *p++; a.members = n(); a.gidx = *p++; a.conv = n(); a.data = skip(64 * a.words); r.ask.push_back(a); }
            for (int k = 0; k < nw; k++) { Write a; a.px = n(); a.py = n(); a.word = *p++; a.place = *p++; a.far = n(); a.data = skip(64); r.hwr.push_back(a); }
            for (int k = 0; k < nq; k++) { Quarter a; a.px = n(); a.py = n(); a.word = *p++; a.quarter = n(); a.coll = n(); a.cplace = n(); a.single = n(); a.data = skip(16); r.hwq.push_back(a); }
            for (int k = 0; k < nt; k++) { Act a; a.word = *p++; a.d = skip(18); r.act.push_back(a); }
            for (int k = 0; k < nc; k++) { Cho a; a.n = n(); a.c = skip(2 * a.n); r.cho.push_back(a); }
            for (int k = 0; k < ne; k++) r.event.push_back(skip(16));
            for (int k = 0; k < nd; k++) { Add a; a.xm = *p++; a.ym = *p++; a.far = n(); a.counter = n(); a.value = n(); r.add.push_back(a); }
            rec.push_back(r);
        }
        return p == b.data() + b.size();
    }
};

// ------------------------------------------------------------------------------------------------ what all nodes of a run share
struct World {
    Play play;
    Rng r;                                                              // for the planted faults
    std::string plant;
    int plant_at = 0;                                                   // the fault strikes at the n-th chance
    bool struck = false;
    std::string struck_at;
    int errors = 0;
    u64 now = 0;                                                        // ps
    FILE *out = stdout;
    std::vector<std::vector<u8>> bytes;                                 // memory of the ports, for a run without HBM
    std::vector<int> port_x, port_y;
    void fail(int x, int y, const char *fmt, ...) {
        if (errors++ > 20) return;
        va_list a;
        va_start(a, fmt);
        fprintf(out, "ERROR %.3f us node (%d,%d): ", double(now) / 1e6, x, y);
        vfprintf(out, fmt, a);
        fprintf(out, "\n");
        va_end(a);
    }
    bool strike(const char *name, int x, int y) {                       // is it time for the planted fault?
        if (struck || plant != name || plant_at-- > 0) return false;
        struck = true;
        char b[120];
        snprintf(b, sizeof b, "%.3f us node (%d,%d)", double(now) / 1e6, x, y);
        struck_at = b;
        return true;
    }
};

struct Node {
    World &w;
    int x, y;
    Rng r;
    std::deque<Pkt> oq[2];                                              // packets on their way into the network
    u64 tick_no = 0;
    int slow = 0;                                                       // mean pause in cycles between two steps of the work
    Node(World &w, int x, int y, u64 seed) : w(w), x(x), y(y) { r.s = seed * 1000003 + u64(x) * 101 + u64(y) * 10007; }
    virtual ~Node() {}
    virtual void take(const Pkt &p) = 0;
    virtual void step() = 0;
    virtual std::string waits() const { return ""; }                    // what it waits for, "" = nothing
    void send(const Pkt &p) { oq[p.plane].push_back(p); }
    void tick() { tick_no++; step(); }
    bool wrong(const Pkt &p, const char *why) { w.fail(x, y, "%s: plane %d kind %u addr %x", why, p.plane, p.kind(), p.addr()); return false; }
};

// ------------------------------------------------------------------------------------------------ attention tile, vector tile, engine: replay
struct Replay : Node {
    const int cls;
    std::vector<const Record *> mine;
    size_t come = 0;                                                    // records that have come
    u32 cnt[64] = {};
    struct Open { const Ask *a; int got; int num; };
    struct Run {
        const Record *r;
        size_t asked = 0, answered = 0, wrote = 0, acked = 0, quarters = 0, acts = 0, chos = 0, events = 0;
        u64 pause = 0;
        int st = 0;                                                     // 0 waits for its counters, 1 runs, 2 ended
        std::vector<Open> open;
    };
    std::deque<Run> runs;
    std::map<int, int> fields;                                          // open request fields per port
    std::map<std::pair<int, int>, Run *> hw;                            // {port, place} -> record, words on their way
    std::map<std::pair<int, int>, int> hq;                              // {port, word of the collector} -> quarters that are out
    std::map<std::pair<int, int>, Run *> hq_of;
    std::map<int, int> cho_out;                                         // packets of choices on their way, per adapter
    int event_out = 0, marks = 0;
    std::set<int> nums;                                                 // numbers of open fields, vector tile
    int parallel;
    bool ended_all = false;
    std::string hold;
    Replay(World &w, int x, int y, int cls, u64 seed) : Node(w, x, y, seed), cls(cls), parallel(cls == 0 ? 2 : cls == 1 ? 3 : 1) {
        for (auto &q : w.play.rec) if (q.x == x && q.y == y) mine.push_back(&q);
    }
    int limit() const { return cls == 0 ? 6 : cls == 1 ? 12 : 32; }
    int unit(const Record *q) const { return cls == 1 ? int(q->rec[0] >> 2 & 3) : 0; }
    bool passed(u32 c, u32 v) const { return int16_t(u32(cnt[c]) - v) >= 0; }
    bool allowed(const Record *q) const {
        if (!passed(q->rec[1] & 63, q->rec[1] >> 6 & 0xFFFF)) return false;
        if (cls == 1 && !passed(q->rec[3] & 63, q->rec[3] >> 6 & 0xFFFF)) return false;
        if (cls == 2 && marks < int(q->rec[8] >> 24 & 255)) return false;
        return true;
    }
    void give_back(const Record *q, int queue) {
        if (w.strike("place_kept", x, y)) return;
        Pkt p = Pkt::make(1, ACK, 1u << w.play.cx, 1u << w.play.cy, ack_addr(x, y, 2, 0, queue));
        send(p);
        if (w.strike("place_twice", x, y)) send(p);
    }
    static u32 nth(const Ask &a, u32 place, int j) {                    // address of answer j
        if (a.kind != OPR) return place + u32(j);
        const int lay = int(place >> 15 & 3);
        return lay == 2 ? place + 4 * u32(j) : place + (u32(lay == 1 ? 2 : 4) * u32(j) << 7);
    }
    void take(const Pkt &p) override {
        if (!p.plane) return answer(p);
        const u32 a = p.addr();
        switch (p.kind()) {
        case ADD: cnt[a >> 8 & 63] = (cnt[a >> 8 & 63] + (a & 255)) & 0xFFFF; break;
        case REG:
            if ((a >> 18 & 3) == 1 && (a & 0x3FFFF) < 64) cnt[a & 63] = p.w[0] & 0xFFFF;
            else if ((a >> 18 & 3) != 1) wrong(p, "this node answers no reads");
            break;
        case REC: {
            if (cls == 2 && (a & 7) == 2) { give_back(nullptr, 2); break; }
            if (come == mine.size()) { wrong(p, "a record too many"); break; }
            const Record *q = mine[come++];
            if (int(a & 7) != q->queue) w.fail(x, y, "record %d of step %d comes for queue %u", q->no, q->step, a & 7);
            for (int i = 0; i < 16; i++) if (p.w[i] != q->rec[i]) { w.fail(x, y, "record %d of step %d: word %d is %08x, not %08x", q->no, q->step, i, p.w[i], q->rec[i]); break; }
            Run n;
            n.r = q;
            runs.push_back(n);
            size_t wait = 0;
            for (auto &u : runs) wait += cls == 1 ? u.st == 0 : u.st != 2;
            if (wait > (cls == 1 ? 16 : 4)) w.fail(x, y, "record %d of step %d has no place in the queue", q->no, q->step);
            break;
        }
        case ACK: {
            const int what = int(a >> 8 & 3), fx = int(a >> 15 & 15), fy = int(a >> 10 & 31), pl = int(a & 255), qu = int(a >> 19 & 7);
            if (what == 0 && cls != 2) {
                auto i = hw.find({fx + 16 * fy, pl});
                if (i == hw.end()) { wrong(p, "a place comes back that was not in use"); break; }
                i->second->acked++;
                hw.erase(i);
            } else if (what == 0) {
                auto i = hq.find({fx + 16 * fy, pl});
                if (i == hq.end() || i->second != 4) { wrong(p, "a word of a collector comes back that was not full"); break; }
                hq_of[i->first]->acked += 4;
                hq.erase(i);
            } else if (what == 2 && qu == 3) { if (cho_out[fy]-- <= 0) wrong(p, "a place for choices comes back that was not in use"); }
            else if (what == 2 && qu == 0) { if (event_out-- <= 0) wrong(p, "a place for events comes back that was not in use"); }
            else wrong(p, "an acknowledgement for nobody");
            break;
        }
        case ACT: if (cls != 2) wrong(p, "activations for a node that is no engine"); break;
        case CHO: {
            if (cls != 2) { wrong(p, "choices for a node that is no engine"); break; }
            for (int i = 0; i < 8; i++) marks += int(get(p.w, 64 * i + 44, 1));
            const u32 t = u32(get(p.w, 32, 11));                        // the token of choice 0 names the sender: bits above `low` and half
            Pkt k = Pkt::make(1, ACK, 2u << (t >> 2 & 1), 1u << w.play.vy, ack_addr(x, y, 2, 0, 3));
            send(k);
            break;
        }
        default: wrong(p, "not for this node");
        }
    }
    void answer(const Pkt &p) {
        for (auto &u : runs) for (size_t i = 0; i < u.open.size(); i++) {
            Open &o = u.open[i];
            const u32 place = cls == 1 ? u32(o.num) << 11 : o.a->place;
            if (int(p.kind()) != o.a->kind || p.addr() != nth(*o.a, place, o.got)) continue;
            if (!cls && (p.place() & 0x1FF) != u32(o.a->px | o.a->py << 4)) continue;       // D14: the answer names its port
            if (memcmp(p.w, o.a->data + 64 * o.got, 256))
                w.fail(x, y, "record %d of step %d: word %x of port (%d,%d) comes with wrong bytes: %08x.. instead of %08x..", u.r->no, u.r->step, o.a->word + u32(o.got), o.a->px, o.a->py, p.w[0], o.a->data[64 * o.got]);
            if (!o.got++) fields[o.a->px + 16 * o.a->py]--;
            if (o.got == o.a->words) {
                if (cls == 1) nums.erase(o.num);
                u.open.erase(u.open.begin() + long(i));
                u.answered++;
                if (u.answered == u.r->ask.size()) u.pause = tick_no + u64(r.range(1, 40 + slow * 10));
            }
            return;
        }
        if (!cls && p.kind() == BLK && p.addr() >> 14 & 1) return;      // 6.4: a tile in the mask of a group that has nothing to do drops the word
        wrong(p, "an answer that nobody asked for");
    }
    bool ask(Run &u) {                                                  // one packet with up to two fields
        const Record &q = *u.r;
        if (u.asked == q.ask.size() || oq[1].size() > 2) return false;
        Pkt p;
        const Ask *first = nullptr;
        for (int n = 0; n < 2 && u.asked < q.ask.size(); n++) {
            const Ask &a = q.ask[u.asked];
            if (first && (a.px == first->px || a.py != first->py || a.kind != first->kind || a.xm != first->xm || a.ym != first->ym || a.members != first->members || !r.one_in(2))) break;
            int &open = fields[a.px + 16 * a.py];
            if (open >= limit() && !w.strike("too_many_fields", x, y)) break;
            int num = 0;
            if (cls == 1) { while (nums.count(num)) num++; if (num > 63) break; nums.insert(num); }
            if (!first) {
                first = &a;
                p = Pkt::make(1, REQ, 0, 1u << a.py, 0);
                u32 xm = a.xm, ym = a.ym;
                if (w.strike("answer_to_neighbour", x, y)) xm = xm == 2 ? 4 : 2;
                put(p.w, 512, 10, xm); put(p.w, 522, 17, ym); put(p.w, 539, 2, u64(a.kind == VEC ? 2 : a.kind)); put(p.w, 541, 2, u64(a.conv)); put(p.w, 543, 7, u64(a.members));
            }
            p.f(0, 10, p.xm() | 1u << a.px);
            const int at = 64 * (a.px - 1);
            u32 word = a.word;
            if (w.strike("asks_neighbour", x, y)) word ^= 1;
            put(p.w, at, 25, word); put(p.w, at + 25, 4, u64(a.words - 1)); put(p.w, at + 29, 17, cls == 1 ? u64(num) << 11 : a.place); put(p.w, at + 46, 15, a.gidx); put(p.w, at + 63, 1, 1);
            open++;
            u.open.push_back({&a, 0, num});
            u.asked++;
        }
        if (first) send(p);
        return first;
    }
    bool give(Run &u) {                                                 // one packet that leaves the node with a result
        const Record &q = *u.r;
        if (u.answered < q.ask.size() || tick_no < u.pause) return false;
        if (u.acts < q.act.size()) {
            if (oq[1].size() > 2) return false;
            const Act &a = q.act[u.acts++];
            Pkt p = Pkt::make(1, ACT, 1, 1u << 1, a.word ^ u32(w.strike("act_word", x, y)));
            memcpy(p.w, a.d, 72);
            send(p);
            return true;
        }
        if (u.wrote < q.hwr.size() && oq[0].size() <= 2) {
            const Write &a = q.hwr[u.wrote];
            const int port = a.px + 16 * a.py;
            int pl = int(a.place);
            if (cls == 1) { pl = -1; for (int i = 0; i < 4; i++) if (!hw.count({port, 64 + 4 * (x - 1) + i})) { pl = 64 + 4 * (x - 1) + i; break; } }
            if (pl >= 0 && !hw.count({port, pl})) {
                u32 word = a.word;
                if (w.strike("writes_neighbour", x, y)) word ^= 1;
                Pkt p = Pkt::make(0, HWR, 1u << a.px, 1u << a.py, word, 0, u32(pl));
                memcpy(p.w, a.data, 256);
                if (w.strike("bit", x, y)) p.w[r.below(64)] ^= 1u << r.below(32);
                if (!w.strike("write_lost", x, y)) send(p);
                hw[{port, pl}] = &u;
                u.wrote++;
                return true;
            }
        }
        if (u.quarters < q.hwq.size() && oq[1].size() <= 2) {
            const Quarter &a = q.hwq[u.quarters];
            const std::pair<int, int> k = {a.px + 16 * a.py, a.cplace};
            auto i = hq.find(k);
            if (i == hq.end() || (hq_of[k] == &u && i->second < 4)) {
                if (i == hq.end()) { hq[k] = 0; hq_of[k] = &u; }
                hq[k]++;
                Pkt p = Pkt::make(1, HWQ, 1u << a.px, 1u << a.py, a.word);
                memcpy(p.w, a.data, 64);
                const int qn = w.strike("quarter", x, y) ? a.quarter ^ 1 : a.quarter;
                put(p.w, 512, 2, u64(qn)); put(p.w, 514, 3, u64(a.coll)); put(p.w, 517, 1, u64(a.single)); put(p.w, 518, 4, u64(x)); put(p.w, 522, 5, u64(y)); put(p.w, 528, 4, u64(a.cplace));
                send(p);
                u.quarters++;
                return true;
            }
        }
        if (u.acts == q.act.size() && u.chos < q.cho.size() && oq[1].size() <= 2 && cho_out[1] < 4) {
            const Cho &a = q.cho[u.chos++];
            Pkt p = Pkt::make(1, CHO, 1, 1u << 1, 0);
            memcpy(p.w, a.c, size_t(8 * a.n));
            if (get(p.w, 64 * a.n - 20, 1) && w.strike("mark_lost", x, y)) put(p.w, 64 * a.n - 20, 1, 0);
            send(p);
            cho_out[1]++;
            return true;
        }
        if (u.events < q.event.size() && oq[1].size() <= 2 && event_out < 4) {
            Pkt p = Pkt::make(1, REC, 1u << w.play.cx, 1u << w.play.cy, 0);
            memcpy(p.w, q.event[u.events++], 64);
            if (w.strike("token", x, y)) p.w[3] ^= 1;
            send(p);
            event_out++;
            return true;
        }
        return false;
    }
    bool ready_to_end(const Run &u) {
        const Record &q = *u.r;
        if (u.answered < q.ask.size() || tick_no < u.pause || u.wrote < q.hwr.size() || u.quarters < q.hwq.size() || u.acts < q.act.size() || u.chos < q.cho.size() || u.events < q.event.size()) return false;
        if (u.acked < q.hwr.size() + q.hwq.size()) return q.hwr.size() + q.hwq.size() && !q.add.empty() && w.strike("add_too_early", x, y);
        return true;
    }
    void step() override {
        if (runs.empty() || (slow && r.below(u32(slow)))) return;
        // who may start
        std::set<int> busy;
        int n = 0;
        bool lists = false;                                             // an attention record runs: the reference gives the blocks of the next one the same places
        for (auto &u : runs) {
            if (u.st == 2) continue;
            const int un = unit(u.r);
            if (u.st == 1) { n++; lists |= !cls && (u.r->rec[0] & 3) == 1; if (cls == 1) busy.insert(un); continue; }
            if (lists && (u.r->rec[0] & 3) == 1) break;
            if (n >= parallel || (cls == 1 && busy.count(un))) { if (cls != 1) break; continue; }
            if (!allowed(u.r) && !w.strike("no_wait", x, y)) { if (cls != 1) break; busy.insert(un); continue; }
            if (cls == 2) marks -= int(u.r->rec[8] >> 24 & 255);
            u.st = 1;
            lists |= !cls && (u.r->rec[0] & 3) == 1;
            u.pause = tick_no + u64(r.range(1, 20));
            if (cls == 1) { give_back(u.r, 0); busy.insert(un); }
            n++;
        }
        const size_t s = r.below(u32(runs.size()));
        for (size_t i = 0; i < runs.size(); i++) {
            Run &u = runs[(s + i) % runs.size()];
            if (u.st != 1) continue;
            if (ask(u) || give(u)) return;
        }
        for (size_t i = 0; i < runs.size(); i++) {
            Run &u = runs[i];
            if (u.st != 1 || !ready_to_end(u)) { if (cls != 1 && u.st != 2) break; continue; }     // tiles and engine end in order
            for (auto a : u.r->add) {
                if (w.strike("add_lost", x, y)) continue;
                if (w.strike("add_value", x, y)) a.value++;
                Pkt p = Pkt::make(1, ::ADD, a.xm, a.ym, u32(a.value | a.counter << 8));
                send(p);
                if (w.strike("add_twice", x, y)) send(p);
            }
            if (cls != 1) give_back(u.r, u.r->queue);
            u.st = 2;
            break;
        }
        while (!runs.empty() && runs.front().st == 2 && runs.front().open.empty() && !used(runs.front())) runs.pop_front();
    }
    bool used(const Run &u) const { for (auto &h : hw) if (h.second == &u) return true; for (auto &h : hq) if (hq_of.at(h.first) == &u) return true; return false; }
    std::string waits() const override {
        for (auto &u : runs) {
            if (u.st == 2) continue;
            const Record &q = *u.r;
            char b[300];
            if (!u.st) snprintf(b, sizeof b, "record %d of step %d waits: counter %u is %u, needs %u", q.no, q.step, q.rec[1] & 63, cnt[q.rec[1] & 63], q.rec[1] >> 6 & 0xFFFF);
            else snprintf(b, sizeof b, "record %d of step %d runs: %zu of %zu fields answered, %zu of %zu words and %zu of %zu quarters written, %zu acknowledged", q.no, q.step, u.answered, q.ask.size(), u.wrote, q.hwr.size(), u.quarters, q.hwq.size(), u.acked);
            return b;
        }
        return come < mine.size() ? "waits for a record" : "";
    }
};

// ------------------------------------------------------------------------------------------------ memory port: bytes behind a queue
struct Memory : Node {
    const int p;
    std::vector<u8> &m;
    struct Job { u32 word; int words, kind; u32 xm, ym, place; int conv, done = 0; };
    std::deque<Job> jobs;
    std::map<u32, std::pair<int, Pkt>> groups;                          // number of the group -> how many have asked, the first request
    struct Store { u64 at; u32 word; int quarter; std::vector<u8> b; Pkt ack; bool say; };
    std::deque<Store> stores;
    std::map<int, std::pair<int, u32>> coll;                            // {collector, place} -> quarters so far, word
    std::vector<u8> old;                                                // a word before its last write, for the fault `old_word`
    u32 old_at = NONE;
    Memory(World &w, int x, int y, int p, u64 seed) : Node(w, x, y, seed), p(p), m(w.bytes[size_t(p)]) {}
    void take(const Pkt &k) override {
        if (!k.plane) {
            if (k.kind() != HWR) { wrong(k, "not for a port"); return; }
            const int pl = int(k.place()), tx = pl < 64 ? (pl & 7) + 1 : (pl - 64) / 4 + 1, ty = pl < 64 ? (pl >> 3) + 1 : w.play.vy;
            store(k.addr(), -1, reinterpret_cast<const u8 *>(k.w), 256, Pkt::make(1, ACK, 1u << tx, 1u << ty, ack_addr(x, y, 0, pl, 0)), true);
            return;
        }
        const u64 e = k.extra();
        if (k.kind() == REQ) {
            const u64 f = get(k.w, 64 * (x - 1), 64);
            if (!(f >> 63)) { wrong(k, "a request without a field for this port"); return; }
            Job j;
            j.word = u32(f & 0x1FFFFFF); j.words = int(f >> 25 & 15) + 1; j.place = u32(f >> 29 & 0x1FFFF);
            j.xm = u32(e & 0x3FF); j.ym = u32(e >> 10 & 0x1FFFF); j.kind = int(e >> 27 & 3); j.conv = int(e >> 29 & 3);
            const int members = int(e >> 31 & 127);
            if (members) {
                const u32 g = u32(f >> 46 & 0x7FFF);
                auto &q = groups[g];
                if (!q.first) q.second = k;
                else if (get(q.second.w, 64 * (x - 1), 64) != f || q.second.extra() != e) wrong(k, "two members of a group ask for different things");
                if (++q.first < members) return;
                groups.erase(g);
            }
            jobs.push_back(j);
        } else if (k.kind() == HWQ) {
            const int q = int(e & 3), c = int(e >> 2 & 7), one = int(e >> 5 & 1), fx = int(e >> 6 & 15), fy = int(e >> 10 & 31), cp = int(e >> 16 & 15);
            bool full = one;
            if (!one) {
                auto &s = coll[c * 16 + cp];
                if (s.first && s.second != k.addr()) wrong(k, "two words in one place of a collector");
                if (s.first >> q & 1) wrong(k, "a quarter comes twice");
                s.first |= 1 << q; s.second = k.addr();
                full = s.first == 15;
                if (full) coll.erase(c * 16 + cp);
            }
            store(k.addr(), q, reinterpret_cast<const u8 *>(k.w), 64, Pkt::make(1, ACK, 1u << fx, 1u << fy, ack_addr(x, y, 0, cp, 0)), full);
        } else if (k.kind() != REG) wrong(k, "not for a port");
    }
    void store(u32 word, int quarter, const u8 *b, int n, const Pkt &ack, bool say) {
        if (u64(word) * 256 + 256 > m.size()) { w.fail(x, y, "word %x lies behind the memory", word); return; }
        if (w.strike("old_word", x, y)) { old.assign(m.begin() + word * 256L, m.begin() + word * 256L + 256); old_at = word; }
        Store s{tick_no + u64(r.range(20, 200)), word, quarter, std::vector<u8>(b, b + n), ack, say};
        if (!stores.empty() && s.at < stores.back().at) s.at = stores.back().at;
        stores.push_back(s);
    }
    void step() override {
        while (!stores.empty() && stores.front().at <= tick_no) {
            Store &s = stores.front();
            memcpy(&m[s.word * 256L + (s.quarter > 0 ? 64 * s.quarter : 0)], s.b.data(), s.b.size());
            if (s.say) {
                if (!w.strike("ack_lost", x, y)) send(s.ack);
                if (w.strike("ack_twice", x, y)) send(s.ack);
                if (w.strike("ack_to_neighbour", x, y)) oq[1].back().f(0, 10, oq[1].back().xm() ^ 6);
            }
            stores.pop_front();
        }
        if (jobs.empty() || oq[0].size() > 2 || (slow && r.below(u32(slow)))) return;
        const size_t i = r.one_in(3) ? r.below(u32(std::min<size_t>(jobs.size(), 4))) : 0;
        Job &j = jobs[i];
        if (u64(j.word) * 256 + 256 > m.size()) { w.fail(x, y, "word %x is asked for, it lies behind the memory", j.word); jobs.erase(jobs.begin() + long(i)); return; }
        const int kind = j.kind == 2 ? VEC : j.kind;
        if (j.kind == 3) { w.fail(x, y, "the controller reads: not built here"); jobs.erase(jobs.begin() + long(i)); return; }
        const int lay = int(j.place >> 15 & 3);
        const u32 a = kind != OPR ? j.place + u32(j.done) : lay == 2 ? j.place + 4 * u32(j.done) : j.place + (u32(lay == 1 ? 2 : 4) * u32(j.done) << 7);
        Pkt k = Pkt::make(0, kind, j.xm, j.ym, a & 0x1FFFFFF, 0, u32(x | y << 4 | (j.done == 0) << 9));
        if (w.strike("copy_too_many", x, y)) k.f(0, 10, 6);
        memcpy(k.w, &m[(j.word + u32(j.done)) * 256L], 256);
        if (j.word + u32(j.done) == old_at) { memcpy(k.w, old.data(), 256); old_at = NONE; }
        if (w.strike("memory_bit", x, y)) k.w[r.below(64)] ^= 1u << r.below(32);
        send(k);
        if (++j.done == j.words) jobs.erase(jobs.begin() + long(i));
    }
    std::string waits() const override {
        char b[120];
        if (groups.empty()) return "";
        snprintf(b, sizeof b, "group %x has %d of %d members", groups.begin()->first, groups.begin()->second.first, int(groups.begin()->second.second.extra() >> 31 & 127));
        return b;
    }
};

// ------------------------------------------------------------------------------------------------ controller: sends the set-up and the table, as the program would
struct Player : Node {
    size_t at_setup = 0, at = 0, reg = 0;                               // next packet of the set-up, next entry, next word of a request table
    int step_no = 0, ev_step = 0;
    std::vector<const Record *> table;                                  // one per entry and step
    std::map<int, int> free_;                                           // {node, queue} -> places
    u32 cnt[64] = {};
    size_t num = 0, num_acked = 0, events = 0, want_events = 0;
    int out[2] = {0, 0}, turn = 0;
    u64 pause = 0;
    bool done = false;
    Player(World &w, int x, int y, u64 seed) : Node(w, x, y, seed) {
        for (auto &q : w.play.rec) if (table.empty() || table.back()->no != q.no || table.back()->step != q.step) table.push_back(&q);
        for (auto &q : w.play.rec) {
            free_[q.x + 16 * q.y + 256 * q.queue] = q.cls == 1 ? 16 : 4;
            if (q.cls == 2) free_[q.x + 16 * q.y + 256 * 2] = 1;
        }
    }
    static int key(int x, int y, int q) { return x + 16 * y + 256 * q; }
    void take(const Pkt &p) override {
        const u32 a = p.addr();
        if (!p.plane) { wrong(p, "the controller has no memory plane"); return; }
        if (p.kind() == ::ADD) cnt[a >> 8 & 63] = (cnt[a >> 8 & 63] + (a & 255)) & 0xFFFF;
        else if (p.kind() == ACK && (a >> 8 & 3) == 2) free_[key(int(a >> 15 & 15), int(a >> 10 & 31), int(a >> 19 & 7))]++;
        else if (p.kind() == ACK) { num_acked++; out[a & 1]--; }
        else if (p.kind() == REC) {
            events++;
            send(Pkt::make(1, ACK, 1u << (p.w[0] >> 4 & 15), 1u << (p.w[0] >> 8 & 31), ack_addr(x, y, 2, 0, 0)));
        } else wrong(p, "not for the controller");
    }
    bool room(u32 xm, u32 ym, int q) {
        for (int tx = 0; tx < 10; tx++) for (int ty = 0; ty < 17; ty++) if (xm >> tx & 1 && ym >> ty & 1 && free_[key(tx, ty, q)] <= 0) return false;
        return true;
    }
    void use(u32 xm, u32 ym, int q) { for (int tx = 0; tx < 10; tx++) for (int ty = 0; ty < 17; ty++) if (xm >> tx & 1 && ym >> ty & 1) free_[key(tx, ty, q)]--; }
    void step() override {
        if (done || tick_no < pause || oq[1].size() > 1) return;
        if (at_setup < w.play.setup.size()) {
            const Raw &k = w.play.setup[at_setup];
            if (k.kind == REC && !room(k.xm, k.ym, int(k.addr & 7))) return;
            Pkt p = Pkt::make(1, k.kind, k.xm, k.ym, k.addr);
            memcpy(p.w, k.data, 64);
            memcpy(p.w + 16, k.extra, 8);
            if (k.kind == REC) use(k.xm, k.ym, int(k.addr & 7));
            send(p);
            at_setup++;
            if (at_setup == w.play.setup.size()) pause = tick_no + 100;
            return;
        }
        if (reg < w.play.regs.size() && w.play.regs[reg].step == step_no) {
            const Reg &g = w.play.regs[reg++];
            Pkt p = Pkt::make(1, REG, g.xm, g.ym, 1u << 18 | g.addr);
            p.w[0] = g.value ^ u32(w.strike("request_word", x, y));
            put(p.w, 512, 14, 15u << 10);
            send(p);
            return;
        }
        if (at < table.size() && table[at]->step == step_no) {
            const Record &q = *table[at];
            if (!room(q.xm, q.ym, q.queue) && !w.strike("record_without_place", x, y)) return;
            use(q.xm, q.ym, q.queue);
            Pkt p = Pkt::make(1, REC, q.xm, q.ym, u32(q.queue));
            memcpy(p.w, q.rec, 64);
            if (w.strike("table_word", x, y)) p.w[r.below(16)] ^= 1u << r.below(32);
            if (w.strike("record_twice", x, y)) send(p);
            if (w.strike("record_missing", x, y)) { at++; return; }
            send(p);
            at++;
            pause = tick_no + u64(r.range(2, 16));
            return;
        }
        if (int16_t(cnt[w.play.end_cnt] - u32(w.play.end_val * (step_no + 1))) < 0) return;
        if (num < w.play.between.size() && w.play.between[num].step == step_no) {
            const Num &n = w.play.between[num];
            if (out[turn]) return;
            Pkt p = Pkt::make(1, HWQ, 1u << n.px, 1u << n.py, n.word);
            memcpy(p.w, n.data, 64);
            put(p.w, 512, 2, u64(n.quarter)); put(p.w, 514, 3, 4); put(p.w, 517, 1, 1); put(p.w, 518, 4, u64(x)); put(p.w, 522, 5, u64(y)); put(p.w, 528, 4, u64(turn));
            out[turn]++;
            turn ^= 1;
            send(p);
            num++;
            return;
        }
        if (num_acked < num) return;
        if (++step_no == w.play.steps) done = true;
        pause = tick_no + u64(r.range(50, 300));
    }
    std::string waits() const override {
        if (done) return "";
        char b[200];
        if (at < table.size() && table[at]->step == step_no) snprintf(b, sizeof b, "record %d of step %d has no place somewhere in xm %x ym %x queue %d", table[at]->no, step_no, table[at]->xm, table[at]->ym, table[at]->queue);
        else snprintf(b, sizeof b, "end of step %d: counter %d is %u, needs %u", step_no, w.play.end_cnt, cnt[w.play.end_cnt], u32(w.play.end_val * (step_no + 1)) & 0xFFFF);
        return b;
    }
};

// ------------------------------------------------------------------------------------------------ the log: every packet at every socket
struct Log {
    FILE *f[2] = {};
    u32 seq = 0;
    u64 last = 0;                                                       // time of the last packet that carries work
    bool open(const std::string &dir) { f[0] = fopen((dir + "/mem.log").c_str(), "wb"); f[1] = fopen((dir + "/sec.log").c_str(), "wb"); for (auto g : f) if (g) setvbuf(g, nullptr, _IOFBF, 1 << 20); return f[0] && f[1]; }
    void add(u64 now, int x, int y, int out, int plane, const u32 *w) {  // out: 1 from the network into the node
        struct { u64 t; u32 seq; u8 node, out, pad[2]; } h = {now, seq++, u8(x | y << 4), u8(out), {}};
        fwrite(&h, 16, 1, f[plane]);
        fwrite(w, 4, plane ? SECW : MEMW + 1 - 1, f[plane]);
        if (!plane) { const u32 z = 0; fwrite(&z, 4, 1, f[plane]); }
        last = now;
    }
    void close() { for (auto &g : f) if (g) { fclose(g); g = nullptr; } }
};
