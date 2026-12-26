// The router alone against ref_route.h.   router seed=1 places=60 cycles=4000 mode=random|rate
// The headers that arrive are those that the network can bring to this place: random words are sent through a network made of the reference, and what passes the
// place (X, Y) is kept, with the port. Every word is known by its data: input and number. Checked for every word that leaves:
//   it is the head of its input queue; this copy is due and has not left before; masks as in the reference, everything else untouched;
//   pop exactly when the last copy leaves; no output idles while a word waits for it; nobody waits longer than four others; the counters.
#include "traffic.h"
#include "Vtb_router.h"

#ifndef PLANE
#define PLANE 0
#endif
#ifndef HW
#define HW (PLANE ? 58 : 68)
#endif
#ifndef W
#define W (HW + 64)
#endif
#ifndef DEPTH
#define DEPTH 12
#endif

static const int DX[5] = {0, 0, 0, -1, 1}, DY[5] = {0, -1, 1, 0, 0}, BACK[5] = {0, SOUTH, NORTH, EAST, WEST};
struct Came { u32 xm, ym; int kind; bool far; };

static void through(const Geo &g, const Pkt &p, std::vector<Came> *pool, int X, int Y) {        // all ways of one word; what passes (X, Y) goes into the pool of its port
    struct At { int x, y, from; u32 xm, ym; bool far; };
    std::vector<At> todo;
    At a{p.sx, p.sy, OWN, p.xm, p.ym, p.far};
    if (a.x == 0) { a.x = 1; a.from = WEST; }
    if (a.x == g.xl + 1) { a.x = g.xl; a.from = EAST; }
    todo.push_back(a);
    while (!todo.empty()) {
        a = todo.back(); todo.pop_back();
        if (a.x == X && a.y == Y) pool[a.from].push_back({a.xm, a.ym, p.kind, a.far});
        for (auto &c : route(g, p.plane, a.x, a.y, a.from, a.xm, a.ym, p.kind, a.far)) {
            if (c.port == OWN) continue;
            At n{a.x + DX[c.port], a.y + DY[c.port], BACK[c.port], c.xm, c.ym, a.far};
            if (n.x == 0) continue;                                     // the node at x = 0
            if (n.x == g.xl + 1) {                                      // over the bridge, back into the same die
                const int ty = __builtin_ctz(n.ym);
                n = {g.xl, p.plane == SEC ? g.mid : g.turn(ty), EAST, c.xm, c.ym, false};
            }
            todo.push_back(n);
        }
    }
}

int main(int argc, char **argv) {
    Opt o(argc, argv);
    const u64 seed = u64(o.i("seed", 1));
    const int places = int(o.i("places", 60)), cycles = int(o.i("cycles", 4000));
    const bool rate = o.str("mode", "random") == "rate";
    Rnd r(seed);
    Traffic tr;
    Faults f;
    VerilatedContext ctx;
    ctx.randSeed(int(seed) + 11); ctx.randReset(2);
    Vtb_router top(&ctx);
    u64 now = 0, words = 0, copies = 0, idle = 0, longest = 0, cov[5][5] = {};
    u64 kinds[9] = {}, far = 0, bridge = 0, many = 0;
    double best = 1e9;
    int errs = 0;
    auto tick = [&](int c) { top.clk = c; now += 500; ctx.time(now); top.eval(); };
    for (int n = 0; n < places && f.sum() < 5; n++) {
        const int X = 1 + (n * 5 + int(seed)) % tr.g.xl, Y = n % (tr.g.yl + 1);      // every row and column comes up
        std::vector<Came> pool[5];
        for (int k = 0; k < 30000; k++) {                               // words of all nodes; the nearer ones more often would only repeat the same headers
            int sx = r.range(1, tr.g.xl), sy = r.range(0, tr.g.yl);
            if (PLANE == SEC && r.one_in(6)) { sx = 0; do sy = r.range(0, tr.g.yl); while (!(tr.g.edge >> sy & 1)); }
            if (r.one_in(8)) { sx = X; sy = Y; }
            through(tr.g, tr.make(r, PLANE, sx, sy), pool, X, Y);
        }
        struct Word { u64 id; Head h; std::vector<Copy> due; u64 at; int passed[5]; };
        std::deque<Word> q[5];
        u64 serial[5] = {}, sent[5] = {}, blocked[5] = {}, given = 0;
        top.x = u32(X); top.y = u32(Y); top.i_new = 0; top.o_ready = 0; top.rst_n = 1;
        tick(0); tick(1); top.rst_n = 0; tick(0); tick(1); tick(0); tick(1); tick(0); top.rst_n = 1; tick(1); tick(0); tick(1);
        int p_in[5] = {}, p_out[5] = {};
        bool fresh[5] = {};                                             // the word that has come in the cycle before cannot be read earlier
        for (int c = 0; c < cycles + 400; c++) {
            const bool draining = c >= cycles;
            if (c % 100 == 0) for (int p = 0; p < 5; p++) {
                static const int P[] = {100, 100, 60, 20, 5};
                p_in[p] = rate ? 100 : P[r.below(5)]; p_out[p] = rate ? 100 : P[r.below(5)];
                if (!rate && r.one_in(12)) p_out[p] = 0;                // an output that stands still for a while: the others go on
            }
            // the cycle begins: heads of the queues, new words, places behind the outputs
            u32 news = 0, ready = 0;
            for (int p = 0; p < 5; p++) {
                if (!q[p].empty() && !fresh[p]) {
                    const Word &w = q[p].front();
                    w.h.to(lane(top.i_d), p * W + W - HW, HW);
                    fill(lane(top.i_d), p * W, W - HW, w.id);
                } else for (int b = 0; b < W; b += 32) put(lane(top.i_d), p * W + b, std::min(32, W - b), r.next());
                for (int b = 0; b < HW; b += 32) put(lane(top.i_h), p * HW + b, std::min(32, HW - b), r.next());
                fresh[p] = false;
            }
            std::vector<std::pair<int, Word>> in;
            for (int p = 0; p < 5; p++) {
                if (draining || pool[p].empty() || int(q[p].size()) >= DEPTH || int(r.below(100)) >= p_in[p]) continue;
                const Came &a = pool[p][r.below(u32(pool[p].size()))];
                Word w;
                w.id = seed << 40 ^ u64(n) << 32 ^ u64(p) << 28 ^ serial[p]++;
                w.h.xm = a.xm; w.h.ym = a.ym; w.h.far = a.far; w.h.kind = u32(a.kind); w.h.addr = u32(r.next()) & 0x1ffffff; w.h.place = HW > 58 ? r.below(1024) : 0; w.h.bad = r.one_in(2);
                w.due = route(tr.g, PLANE, X, Y, p, a.xm, a.ym, a.kind, a.far);
                w.at = now; memset(w.passed, 0, sizeof w.passed);
                for (auto &k : w.due) cov[k.port][p]++;
                if (w.due.empty()) { f.add(now, "bench", "a word without a way"); continue; }
                kinds[a.kind]++; far += a.far; many += w.due.size() > 1;
                bridge += Y == tr.g.mid && (p == WEST || p == EAST) && (a.ym & ~(1u << Y));
                news |= 1u << p;
                w.h.to(lane(top.i_h), p * HW, HW);
                in.push_back({p, w});
                words++;
            }
            for (int p = 0; p < 5; p++) if (draining || int(r.below(100)) < p_out[p]) ready |= 1u << p;
            top.i_new = news; top.o_ready = ready;
            tick(0);                                                    // everything settles
            // what leaves at the end of this cycle
            bool out[5] = {};
            for (int p = 0; p < 5; p++) {
                bool wanted = false;
                for (int i = 0; i < 5; i++) if (!q[i].empty()) for (auto &k : q[i].front().due) wanted |= k.port == p;
                if (wanted && !(top.o_valid >> p & 1)) { idle++; f.add(now, "idle output", "port " + std::to_string(p) + " at " + std::to_string(X) + "," + std::to_string(Y)); }
                if (!(top.o_valid >> p & 1)) continue;
                if (!wanted) { f.add(now, "a word that nobody sent", "port " + std::to_string(p)); continue; }
                if (!(ready >> p & 1)) { blocked[p]++; continue; }
                sent[p]++; copies++; given++;
                const Head h = Head::from(lane(top.o_d), p * W + W - HW, HW);
                int who = -1;                                           // whose word is it? The data say so
                for (int i = 0; i < 5; i++) if (!q[i].empty() && differs(lane(top.o_d), p * W, W - HW, q[i].front().id) < 0) who = i;
                if (who < 0) { f.add(now, "data that are no head of a queue", "port " + std::to_string(p) + " at " + std::to_string(X) + "," + std::to_string(Y)); continue; }
                Word &w = q[who].front();
                auto k = w.due.begin();
                while (k != w.due.end() && k->port != p) ++k;
                if (k == w.due.end()) { f.add(now, "copy not due", "from " + std::to_string(who) + " to " + std::to_string(p) + " at " + std::to_string(X) + "," + std::to_string(Y)); continue; }
                char b[200];
                if (h.xm != k->xm || h.ym != k->ym || h.far != w.h.far || !h.same_rest(w.h)) {
                    snprintf(b, sizeof b, "at %d,%d from %d to %d, came with xm %03x ym %05x far %d kind %u: is xm %03x ym %05x far %d, due xm %03x ym %05x%s", X, Y, who, p, w.h.xm, w.h.ym, w.h.far, w.h.kind, h.xm, h.ym, h.far,
                             k->xm, k->ym, h.same_rest(w.h) ? "" : ", other fields changed");
                    f.add(now, "wrong header", b);
                }
                w.due.erase(k);
                out[who] = true;
                for (int i = 0; i < 5; i++) if (i != who && !q[i].empty()) for (auto &z : q[i].front().due) if (z.port == p) {
                    if (++q[i].front().passed[p] > 4) f.add(now, "passed over", "input " + std::to_string(i) + " at output " + std::to_string(p));
                    longest = std::max<u64>(longest, u64(q[i].front().passed[p]));
                }
            }
            for (int i = 0; i < 5; i++) {
                const bool done = !q[i].empty() && q[i].front().due.empty(), pop = top.i_pop >> i & 1;
                if (pop && !done) f.add(now, "popped too early", "input " + std::to_string(i));
                if (!pop && done) f.add(now, "not popped after the last copy", "input " + std::to_string(i));
                if (pop && !q[i].empty()) q[i].pop_front();
            }
            tick(1);
            for (auto &w : in) { if (q[w.first].empty()) fresh[w.first] = false; q[w.first].push_back(w.second); }
            if (stops != errs) { if (!errs) f.add(now, "assertion of the RTL", "see the line above"); errs = stops; }
            if (f.sum() > 5) break;
        }
        for (int i = 0; i < 5; i++) if (!q[i].empty() && !f.sum()) f.add(now, "words left over", "input " + std::to_string(i));
        top.i_new = 0; tick(0); tick(1); tick(0); tick(1);
        for (int p = 0; p < 5 && !f.sum(); p++) {
            if (u32(get(lane(top.cnt_sent), 32 * p, 32)) != u32(sent[p])) f.add(now, "counter of words", "port " + std::to_string(p));
            if (u32(get(lane(top.cnt_blocked), 32 * p, 32)) != u32(blocked[p])) f.add(now, "counter of blocked cycles", "port " + std::to_string(p));
        }
        best = std::min(best, double(given) / cycles);
    }
    std::string pairs;
    for (int p = 0; p < 5; p++) for (int i = 0; i < 5; i++) if (cov[p][i]) { pairs += pairs.empty() ? "" : " "; pairs += "ONSWE"[i]; pairs += "ONSWE"[p]; }
    std::string ks;
    for (int k = 0; k < 9; k++) if (kinds[k]) ks += (ks.empty() ? "" : " ") + std::to_string(k) + ":" + std::to_string(kinds[k]);
    Json j;
    j.t("bench", "router").n("seed", double(seed)).n("plane", PLANE).n("places", places).n("words", double(words)).n("copies", double(copies)).n("with_copies", double(many)).n("far", double(far)).n("bridge_row", double(bridge))
        .n("faults", double(f.sum())).n("asserts", errs).t("first", f.first).n("longest_wait_words", double(longest)).t("pairs", pairs).t("kinds", ks);
    j.end();
    top.final();
    return f.sum() ? 1 : 0;
}
