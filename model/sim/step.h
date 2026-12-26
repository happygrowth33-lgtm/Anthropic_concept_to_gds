// The package: 64 channels with their ports, the chain of records between the layers of experts, the experts of four stacks, steps in a row.
#pragma once
#include "chain.h"

struct Lists { vector<vector<int>> of; vector<int> left, terms; };              // of a stack and layer: tokens of every expert; per token: lots still open, experts in this stack

struct Package {
    Set c;
    int ns = 4, tokens = 1024, choices = 4, experts = 384, layers = 0;           // stacks; layers of the whole run
    double skew = 0, sum_bytes = 14336, sum_rate = 32;                          // bytes of a sum per token, its way out of a stack
    vector<Unit> u; vector<Stack> st; Chains ch; Rng rng;
    vector<Lists> li[8];                                                        // of the last layers
    vector<int> order, side, lead;                                              // chain before every layer of experts, chain beside it, and one before both (-1: none)
    bool leading = false;
    // counts of the experts, per layer modulo 8 and stack
    struct Lay { vector<int> cg, cd; vector<double> tg, td; int open = 0; double t = 0, srv = 0; int64_t pend = 0; };
    vector<Lay> la[8];
    struct Sum { int layer, stack, tokens, left; double t; };                   // reads of the store of down results for tokens that are complete
    vector<Sum> sums; vector<int> sfree;
    vector<vector<double>> cum;
    // times of the layers
    vector<double> t_start, t_go, t_end, t_side, t_lead;
    int now = 0; bool experts_done = false, side_done = false, running = false;
    vector<std::array<double, 8>> why;                                          // idle time of the links during a layer
    // writes of the flash
    double per_read = 0, owed = 0, late = 5e6; int batch = 64, plan = 0; int first_of_step = 0, per_step = 1;     // pages to program per page read, and those that the step before has left; 0 none, 1 in the pauses, 2 any moment, 3 on planes that are left out
    vector<double> held; vector<double> hist;
    double c_held = 0;
    bool fresh_tokens = true;

    void draw(int L) {
        int n = c.ne;
        for (int s = 0; s < ns; s++) { Lists &x = li[L & 7][s]; x.of.assign(n, {}), x.left.assign(tokens, 0), x.terms.assign(tokens, 0); }
        vector<int> perm(experts);
        for (int i = 0; i < experts; i++) perm[i] = i;
        for (int i = experts - 1; i > 0; i--) std::swap(perm[i], perm[rng.below(i + 1)]);
        vector<double> w(experts); double all = 0;
        if (skew > 0) for (int i = 0; i < experts; i++) w[i] = all += std::pow(i + 1, -skew);
        for (int t = 0; t < tokens; t++) {
            int got[32];
            for (int k = 0; k < choices; k++) for (;;) {
                int e = skew > 0 ? (int)(std::lower_bound(w.begin(), w.end(), rng.uni() * all) - w.begin()) : (int)rng.below(experts);
                e = perm[min(e, experts - 1)];
                bool twice = false;
                for (int j = 0; j < k; j++) twice |= got[j] == e;
                if (twice) continue;
                got[k] = e;
                break;
            }
            for (int k = 0; k < choices; k++) li[L & 7][got[k] % ns].of[got[k] / ns].push_back(t);
        }
        for (int s = 0; s < ns; s++) {
            Lists &x = li[L & 7][s];
            Lay &y = la[L & 7][s];
            y = Lay(), y.cg.assign(n * 16, 0), y.cd = y.cg, y.tg.assign(n * 16, 0.0), y.td = y.tg;
            st[s].ntok[L & 7].assign(n, 0);
            for (int e = 0; e < n; e++) {
                st[s].ntok[L & 7][e] = (int)x.of[e].size();
                for (int t : x.of[e]) x.left[t]++, x.terms[t]++;
                if ((int)x.of[e].size() > 16 * c.rows) { fprintf(stderr, "more than 16 lots for an expert\n"); exit(1); }
            }
            for (int t = 0; t < tokens; t++) y.open += x.left[t] > 0;
            st[s].go[L & 7] = INF, st[s].down[L & 7].assign(n * 16, INF), st[s].clear(L & 7, c);
        }
    }

    void init(uint64_t seed) {
        rng.seed(seed * 7919 + 17), ch.rng.seed(seed * 104729 + 5);
        layers = (int)order.size();
        st.assign(ns, Stack()), u.assign(ns * PORTS, Unit());
        for (int i = 0; i < 8; i++) { li[i].assign(ns, Lists()), la[i].assign(ns, Lay()); for (auto &s : st) s.go[i] = INF, s.ntok[i].assign(c.ne, 0), s.down[i].assign(c.ne * 16, INF), s.clear(i, c); }
        for (int L = 0; L < min(layers, 5); L++) draw(L);
        for (int i = 0; i < ns * PORTS; i++) u[i].init(&c, &st[i / PORTS], i / PORTS, i % PORTS, seed, layers);
        ch.u = &u, ch.c = &c, ch.init();
        t_start.assign(layers, 0), t_go = t_end = t_side = t_start, held = t_start;
        hist.assign(ch.of.size(), -1);
        why.assign(layers, {});
    }

    void lot(int s, const Lot &q, double now_t) {
        Lay &y = la[q.layer & 7][s];
        int i = q.e * 16 + q.lot;
        if (q.kind == 0) {
            y.tg[i] = max(y.tg[i], q.t);
            if (++y.cg[i] == PORTS) st[s].down[q.layer & 7][i] = y.tg[i] + c.gather, st[s].back(0, q.layer & 7, i, y.tg[i] + c.gather), changed[s] = true;
            return;
        }
        y.td[i] = max(y.td[i], q.t);
        if (++y.cd[i] < PORTS) return;
        st[s].back(1, q.layer & 7, i, y.td[i] + c.retire);
        Lists &x = li[q.layer & 7][s];
        int done = 0, terms = 0;
        const vector<int> &v = x.of[q.e];
        int n = min((int)v.size(), (q.lot + 1) * c.rows) - q.lot * c.rows;
        for (int j = 0; j < n; j++) { int t = v[q.lot * c.rows + j]; if (--x.left[t] == 0) done++, terms += x.terms[t]; }
        double t = max(y.td[i], now_t);
        if (c.sum_w) for (int p = 0; p < PORTS; p++) u[s * PORTS + p].add_w({t, -1, (float)(n * c.sum_w), (float)(n * c.sum_w)});
        if (!done) return;
        int k;
        if (sfree.empty()) k = (int)sums.size(), sums.push_back({}); else k = sfree.back(), sfree.pop_back();
        sums[k] = {q.layer, s, done, PORTS, t};
        if (c.sum_r) for (int p = 0; p < PORTS; p++) u[s * PORTS + p].add_k({t + 40, SUMS + k, terms * c.sum_r, 2});
        else sums[k].left = 0, summed(k);
    }
    static constexpr int SUMS = 1 << 28, ENDS = 1 << 27;
    void summed(int k) {                                        // the tokens' sums leave the stack and are stored at their homes, evenly over all ports
        Sum x = sums[k];
        sfree.push_back(k);
        Lay &y = la[x.layer & 7][x.stack];
        y.srv = max(y.srv, x.t) + x.tokens * sum_bytes / sum_rate * ch.cycle;
        double words = x.tokens * sum_bytes / 256, rows = std::ceil(x.tokens * sum_bytes / 4096);
        for (int i = 0; i < (int)rows; i++) {
            u[ch.rot++ * 7 % (ns * PORTS)].add_w({y.srv + ch.net, ENDS + (x.layer & 7) * 8 + x.stack, (float)(words / rows), 1});
            y.pend++;
        }
        y.open -= x.tokens;
    }
    bool changed[8] = {false};

    void go(double t) {                                         // the choices are known and the activations are in the stacks
        t_go[now] = t;
        for (int s = 0; s < ns; s++) st[s].go[now & 7] = t, changed[s] = true;
        if (order[now] >= 0) hist[order[now]] = t - t_start[now];
        experts_done = false, side_done = side.empty() || side[now] < 0;
        if (!side_done) ch.launch(side[now], now, t + ch.latency, true);
        else t_side[now] = t;
        running = true;
    }
    void begin(double t) {
        t_start[now] = t, running = false;
        idle0.assign(8, 0);
        for (auto &x : u) for (int i = 0; i < 8; i++) idle0[i] += x.idle[i];
        leading = !lead.empty() && lead[now] >= 0;
        ch.launch(leading ? lead[now] : order[now], now, t + ch.latency, false);
    }
    vector<double> idle0;

    // the flash writes: whole batches while nothing can be read
    void writes(double t, double dt) {
        for (auto &x : u) {
            double pages = owed + x.c_link / 4096 * per_read;
            if (plan == 1) {
                if (x.due_e > t || !x.link_idle || x.idle_why != 1) continue;            // a batch is running, or the stream moves
                if (pages - x.c_prog < batch) continue;
                double left = running ? 0 : t_start[now] + hist[order[now]] - t;
                if (now % per_step == 0 && !running) {                                   // before the first layer of a step: all that is due, the stream waits for the end of it
                    if (pages / c.block - x.c_erase >= c.erases) x.erase(t, c.erases);   // 3 ms on planes that take no programs meanwhile
                    x.program(t, (int)((pages - x.c_prog) / batch) * batch, batch);
                } else if (hist[order[now]] > 0 && left >= c.program) x.program(t, batch, batch);
            } else if (plan == 3) x.beside(t, pages);
            else {                                                                       // nobody plans: what is due starts at any moment, on average `late` ns after it became due
                double p = (pages - x.c_prog) / batch * dt / late, e = (pages / c.block - x.c_erase) * dt / late;
                while (p > 0 && x.rng.uni() < p) x.anywhere(t, batch), p -= 1;
                while (e > 0 && x.rng.uni() < e) x.erase(t), e -= 1;
            }
        }
    }

    double tell = 0, most = 1e11;
    void report(double t) {
        fprintf(stderr, "%.0f us layer %d %s, active %d:", t / 1000, now, running ? "experts" : "chain", ch.active);
        for (auto &y : ch.plays) if (y.on) for (size_t k = 0; k < y.inst.size(); k++) { Inst &i = ch.in[y.inst[k]]; if (!i.done && i.t0 > 0) fprintf(stderr, " rec %d wave %d open %d pend %lld", i.rec, i.wave, i.open, (long long)i.pend); }
        if (running) for (int s = 0; s < ns; s++) fprintf(stderr, " stack %d open %d pend %lld", s, la[now & 7][s].open, (long long)la[now & 7][s].pend);
        fprintf(stderr, " | unit 0 fp %lld sp %lld fill %.0f idle %d\n", (long long)u[0].fp, (long long)u[0].sp, u[0].fill, u[0].link_idle ? u[0].idle_why : 0);
    }
    void play() {
        double t = 0;
        begin(0);
        if (layers) for (int s = 0; s < ns; s++) changed[s] = true;
        for (now = 0; now < layers;) {
            bool chain_on = ch.active > 0;
            double W = chain_on || (c.makers && running) ? 100 : 400;
            for (int i = 0; i < ns * PORTS; i++) {
                Unit &x = u[i];
                if (changed[i / PORTS] || x.nil_waits()) x.poll(t);
                x.run(t + W);
            }
            for (int s = 0; s < ns; s++) changed[s] = false;
            for (int i = 0; i < ns * PORTS; i++) {
                Unit &x = u[i];
                for (auto &d : x.done) {
                    if (d.id >= SUMS) { Sum &z = sums[d.id - SUMS]; z.t = max(z.t, d.t); if (--z.left == 0) summed(d.id - SUMS); }
                    else if (d.id >= 0) ch.arrive(d.id, d.idx, d.t);
                    else if (-1 - d.id >= ENDS) { int k = -1 - d.id - ENDS; Lay &y = la[k / 8][k % 8]; y.pend--, y.t = max(y.t, d.t + ch.net); }
                    else ch.stored(-1 - d.id, d.t);
                }
                x.done.clear();
                for (auto &q : x.lots) lot(i / PORTS, q, t);
                x.lots.clear();
            }
            ch.work();
            while (!ch.ready.empty()) {
                int p = ch.ready.back(); ch.ready.pop_back();
                Play &y = ch.plays[p];
                double e = y.t1;
                bool sd = y.side;
                ch.close(p);
                if (sd) side_done = true, t_side[now] = e;
                else if (leading) leading = false, t_lead.push_back(e - t_start[now]), ch.launch(order[now], now, e + ch.latency, false);
                else go(e);
                ch.work();
            }
            t += W;
            if (c.makers && running && !experts_done) for (int s = 0; s < ns; s++) {
                uint64_t gone = ~0ull;
                for (int p = 0; p < PORTS; p++) gone = min(gone, u[s * PORTS + p].sp);
                if (st[s].make(c, now, gone, t)) changed[s] = true;
            }
            if (plan) writes(t, W);
            if (running) {
                if (!experts_done) {
                    bool all = true; double e = 0;
                    for (int s = 0; s < ns; s++) { Lay &y = la[now & 7][s]; all &= y.open == 0 && y.pend == 0; e = max(e, y.t); }
                    if (all) experts_done = true, t_end[now] = max(e, t_go[now]);
                }
                if (experts_done && side_done) {
                    double e = max(t_end[now], t_side[now]);
                    t_end[now] = e;
                    for (int i = 0; i < 8; i++) { double z = 0; for (auto &x : u) z += x.idle[i]; why[now][i] = (z - idle0[i]) / u.size(); }
                    if (now + 5 < layers) draw(now + 5);
                    now++;
                    if (now < layers) begin(e), ch.work();
                }
            }
            if (tell && (int64_t)(t / tell) != (int64_t)((t - W) / tell)) report(t);
            if (t > most) { fprintf(stderr, "stands still in layer %d (%s)\n", now, running ? "experts" : "chain"); exit(1); }
        }
    }
};
