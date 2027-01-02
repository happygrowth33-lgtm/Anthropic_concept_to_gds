// mini.cpp: the small die without a line of Verilog: the nodes of nodes.h on a network that only delays. It tests the reference and the checker: a run without a
// fault has to be accepted, and every planted fault has to be found (test_check.py).
//   mini dir=FOLDER [seed=1] [plant=NAME at=N] [slow=0] [hang=20000]        writes FOLDER/mem.log, sec.log, end0.bin, end1.bin
#include "nodes.h"
#include <memory>

struct Net {                                                            // every copy has its own delay, the order between two nodes stays (soc.md 5.4)
    World &w;
    Rng r;
    struct Fly { u64 at; int to; Pkt p; };
    std::multimap<u64, std::pair<int, Pkt>> fly;
    std::map<std::array<int, 3>, u64> last;
    std::vector<Node *> node = std::vector<Node *>(512, nullptr);
    void put(int fx, int fy, const Pkt &p, u64 t) {
        const int from = fx + 16 * fy;
        int copies = 1;
        for (int x = 0; x < 10; x++) for (int y = 0; y < 17; y++) if (p.xm() >> x & 1 && p.ym() >> y & 1) {
            const int to = x + 16 * y;
            if (!node[size_t(to)]) { w.fail(fx, fy, "sends to (%d,%d), where no node is: plane %d kind %u", x, y, p.plane, p.kind()); continue; }
            u64 at = t + u64(6 * (abs(x - fx) + abs(y - fy)) + 4) + (r.one_in(20) ? r.below(300) : r.below(8));
            u64 &l = last[{from, to, p.plane}];
            const bool turn = w.strike("net_order", x, y);
            if (at <= l && !turn) at = l + 1;
            if (turn) at = t + 1; else l = at;
            if (w.strike("net_lost", x, y)) continue;
            Pkt q = p;
            if (w.strike("net_bit", x, y)) q.w[r.below(16)] ^= 1u << r.below(32);
            fly.insert({at, {to, q}});
            if (w.strike("net_twice", x, y)) fly.insert({at + 5, {to, q}});
            copies++;
        }
    }
};

int main(int argc, char **argv) {
    std::map<std::string, std::string> o;
    for (int i = 1; i < argc; i++) if (const char *e = strchr(argv[i], '=')) o[std::string(argv[i], size_t(e - argv[i]))] = e + 1;
    auto num = [&](const char *n, u64 d) { return o.count(n) ? strtoull(o[n].c_str(), nullptr, 0) : d; };
    const std::string dir = o["dir"];
    World w;
    if (!w.play.load(dir + "/play.bin")) { fprintf(stderr, "no play.bin in %s\n", dir.c_str()); return 2; }
    const u64 seed = num("seed", 1);
    w.r.s = seed * 77 + 5;
    w.plant = o["plant"];
    w.plant_at = int(num("at", 0));
    for (int p = 0; p < 2; p++) {
        std::vector<u8> b(size_t(w.play.places) * 4096);
        FILE *f = fopen((dir + "/port" + std::to_string(p) + ".bin").c_str(), "rb");
        if (!f || fread(b.data(), 1, b.size(), f) != b.size()) { fprintf(stderr, "port%d.bin is too short\n", p); return 2; }
        fclose(f);
        w.bytes.push_back(b);
    }
    Net net{w, {}, {}, {}};
    net.r.s = seed * 31 + 7;
    std::vector<std::unique_ptr<Node>> n;
    for (int p = 0; p < 2; p++) n.emplace_back(new Memory(w, p + 1, 0, p, seed));
    for (int y = 1; y <= 2; y++) for (int x = 1; x <= 2; x++) n.emplace_back(new Replay(w, x, y, 0, seed));
    for (int x = 1; x <= 2; x++) n.emplace_back(new Replay(w, x, w.play.vy, 1, seed));
    n.emplace_back(new Replay(w, 0, 1, 2, seed));
    Player *ctl = new Player(w, w.play.cx, w.play.cy, seed);
    n.emplace_back(ctl);
    for (auto &q : n) { net.node[size_t(q->x + 16 * q->y)] = q.get(); q->slow = int(num("slow", 0)); }
    Log log;
    if (!log.open(dir)) return 2;
    const u64 hang = num("hang", 20000), step = 1000;                   // cycles without a packet; ps of a cycle
    u64 t = 0;
    for (;; t++) {
        w.now = t * step;
        while (!net.fly.empty() && net.fly.begin()->first <= t) {
            auto [to, p] = net.fly.begin()->second;
            net.fly.erase(net.fly.begin());
            log.add(w.now, to & 15, to >> 4, 1, p.plane, p.w);
            net.node[size_t(to)]->take(p);
        }
        for (auto &q : n) {
            q->tick();
            for (auto &k : q->oq) if (!k.empty() && !(net.r.one_in(8))) {
                log.add(w.now, q->x, q->y, 0, k.front().plane, k.front().w);
                net.put(q->x, q->y, k.front(), t);
                k.pop_front();
            }
        }
        if (ctl->done && net.fly.empty()) { bool idle = true; for (auto &q : n) idle &= q->oq[0].empty() && q->oq[1].empty(); if (idle) break; }
        if (w.now > log.last + hang * step) {
            printf("STOP at %.3f us: no packet for %.1f us\n", double(w.now) / 1e6, double(hang) / 1e3);
            for (auto &q : n) { const std::string s = q->waits(); if (!s.empty()) printf("  node (%d,%d): %s\n", q->x, q->y, s.c_str()); }
            break;
        }
    }
    log.close();
    for (int p = 0; p < 2; p++) { FILE *f = fopen((dir + "/end" + std::to_string(p) + ".bin").c_str(), "wb"); fwrite(w.bytes[size_t(p)].data(), 1, w.bytes[size_t(p)].size(), f); fclose(f); }
    if (!w.plant.empty()) printf("fault %s: %s\n", w.plant.c_str(), w.struck ? w.struck_at.c_str() : "never had its chance");
    printf("%s after %.3f us, %u packets at the sockets, %d errors of the nodes\n", ctl->done ? "all steps done" : "not finished", double(t * step) / 1e6, log.seq, w.errors);
    return w.errors || !ctl->done;
}
