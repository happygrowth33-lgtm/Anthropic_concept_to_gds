// Simulator of the package: reads "key values..." lines from standard input, writes one JSON object. Built and called by package_sim.py.
#include "step.h"
#include <iostream>
#include <sstream>

static std::map<std::string, vector<double>> in;
static vector<vector<double>> recs;                     // the lines "rec ..."
static std::map<std::string, bool> known;              // names that were asked for: a setting that nobody asks for is a mistake
static double val(const char *k, double d) { known[k] = true; auto i = in.find(k); return i == in.end() || i->second.empty() ? d : i->second[0]; }
static vector<double> list(const char *k) { known[k] = true; auto i = in.find(k); return i == in.end() ? vector<double>() : i->second; }

static Set settings() {
    Set s;
#define D(x) s.x = val(#x, s.x)
#define I(x) s.x = (int)val(#x, s.x)
    I(nl); I(planes); I(slots); I(win); I(aside); I(aside_run); I(seq); D(tr); D(link); D(lane_max); D(lat); D(back); D(retry); D(cool); D(program); D(erase); I(units); I(erases); I(block);
    I(ne); I(pins); I(rows); I(part_slots); I(stage); D(ring); D(gather); D(tres); D(a_ns); D(b_ns); D(b_lat); I(sum_w); I(sum_r);
    I(simple); D(hrate); D(hlat); D(ck); I(g_rr); I(g_ww); I(g_turn_wr); I(g_turn_rw); D(t_act); D(t_ref); D(t_refi); I(rows_ahead); I(w_hi); I(w_len); I(r_len);
    I(r_burst); I(k_most); I(wbuf); D(share); D(k_open); D(k_lat); D(store); D(port); D(w_age); D(quiet); D(k_turn); D(patience); I(patient); D(start); I(live_lead); I(makers); I(ahead); D(copy); D(t_open); D(retire); I(bug);
#undef D
#undef I
    for (int k = 0; k < 2; k++) {
        if (in.count("grps")) s.grps[k] = (int)in["grps"][k];
        if (in.count("words")) s.words[k] = (int)in["words"][k];
        if (in.count("pages")) s.pages[k] = (int)in["pages"][k];
    }
    if (in.count("spaces")) for (int k = 0; k < 4; k++) s.spaces[k] = (int)in["spaces"][k];
    for (auto k : {"grps", "words", "pages", "spaces"}) known[k] = true;
    return s;
}

// The port alone, as tb/hbm/tb_hbm.sv: a stream of writes, one of reads and blocks at random places, each at its own rate (words per ns, 0: none, 1: as fast as possible)
static void port_bench(const Set &c) {
    Stack st; Unit u;
    for (int i = 0; i < 8; i++) st.go[i] = INF, st.ntok[i].assign(c.ne, 1), st.down[i].assign(c.ne * 16, INF), st.clear(i, c);
    u.init(&c, &st, 0, 0, 1, 1);
    u.sh = u.se = 0, u.lk_t = INF, u.st_t = INF;
    double w = val("w", 0), r = val("r", 0), us = val("us", 300), tw = 0, tr = 0, t = 0, w0 = 0, r0 = 0, k0 = 0, n0 = 0, cut = us * 250;
    int k = (int)val("k", 0), kind = (int)val("kind", 0), nw = (int)val("nw", 0);
    u.rjob = true, u.now_g = 1 << 30;
    for (int i = 0; i < k; i++) u.add_k({0.0, i, 0, kind});
    double tn = 0;
    bool cutted = false;
    while (t < us * 1000) {                             // steps of 16 ns: words come in groups of 16
        t += 16;
        while (w > 0 && tw <= t && u.wl + u.nlv + 16 <= c.wbuf) { if (u.wl + u.nlv == 0) u.wfirst = t; u.wl += 16; u.c_ringw += 16; tw = max(tw + 16 / w, t - 16); u.port_wake_w(t); }
        if (u.wl + u.nlv + 16 > c.wbuf) u.w_room = true, u.pt_wake(t);
        while (r > 0 && tr <= t && u.rgl < 512) { u.rgl += 16; tr = max(tr + 16 / r, t - 16); u.pt_wake(t); }
        while (nw && tn <= t) { u.add_w({tn, -1, 1, 1}); tn += nw; }
        u.run(t);
        for (auto &d : u.done) if (d.id >= 0) u.add_k({max(d.t, t), d.id, 0, kind});
        u.done.clear();
        if (!cutted && t >= cut) cutted = true, w0 = u.c_ringw, r0 = u.c_ringr, k0 = u.c_k, n0 = u.c_nw, cut = t;
    }
    double g = 256 / (t - cut);
    printf("{\"write\": %.1f, \"read\": %.1f, \"attention\": %.1f, \"results\": %.1f, \"turns_per_us\": %.2f}\n", (u.c_ringw - w0) * g, (u.c_ringr - r0) * g, (u.c_k - k0) * g, (u.c_nw - n0) * g,
           u.c_turn / t * 1000);
}

// Channels alone, as tb/tb_m4.sv and tb/engine: layer after layer; tokens come a fixed time after the last result of the layer before
static void channel_bench(const Set &c) {
    int nch = (int)val("channels", 1), layers = (int)val("layers", 4), hot = (int)val("hot", 0), nil = (int)val("nil", 0), lots = (int)val("lots", 1), tokens = (int)val("tokens", 0),
        choices = (int)val("choices", 4), all = (int)val("all_experts", c.ne), kload = (int)val("kload", 0);
    double first = val("first", 0) * 1000, att = val("att", 0) * 1000, choose = val("choose", 0);     // us of attention before the layers; ns until all choices are there
    vector<double> pauses = list("pauses"), kblocks = list("blocks");      // as tb/perf: us of attention before every layer, 4 KiB blocks that it reads in this time, evenly spread
    auto of = [](const vector<double> &v, int L, double none) { return v.empty() ? none : v[min(L, (int)v.size() - 1)]; };
    first = of(pauses, 0, first / 1000) * 1000;
    double p0 = 0, p1 = first; int pb = 0, blocks = (int)of(kblocks, 0, 0);       // the pause under way, its blocks, those that were asked for
    vector<double> ends;
    Stack st;
    Rng rng; rng.seed((uint64_t)val("seed", 1));
    vector<vector<int>> tok(layers, vector<int>(c.ne, 1));
    for (int L = 0; L < layers; L++) for (int e = 0; e < c.ne; e++) {
        if (hot && e % hot == 0) tok[L][e] = c.rows * lots;
        if (nil && e % nil == nil - 1) tok[L][e] = 0;
        if (tokens) {                                   // drawn: every token takes `choices` of all experts, this stack holds ne of them
            int n = 0;
            for (int i = 0; i < tokens; i++) n += rng.uni() < (double)choices / all;
            tok[L][e] = n;
        }
    }
    for (int i = 0; i < 8; i++) { st.go[i] = INF; st.down[i].assign(c.ne * 16, INF); st.clear(i, c); st.ntok[i] = i < layers ? tok[i] : vector<int>(c.ne, 0); }
    st.go[0] = first + choose;
    vector<Unit> u(nch);
    for (int i = 0; i < nch; i++) u[i].init(&c, &st, 0, i, (uint64_t)val("seed", 1), layers);
    vector<vector<int>> cg(layers, vector<int>(c.ne * 16)), cd = cg;
    vector<vector<double>> tg(layers, vector<double>(c.ne * 16)), td = tg;
    vector<int> left(layers, 0); vector<double> last(layers, 0.0);
    for (int L = 0; L < layers; L++) for (int e = 0; e < c.ne; e++) left[L] += (tok[L][e] + c.rows - 1) / c.rows;
    if (kload) for (auto &x : u) for (int i = 0; i < 32; i++) x.add_k({0.0, i, 0, 0});
    double W = min(100.0, c.gather / 2), t = 0;
    double tell = val("tell", 0);                       // a line every so many ns: time, layer, experts that two channels have got
    int over = 0, hl = (int)val("hold_layer", -1);      // one channel gets nothing for hold_len us, hold_us after the start of this layer
    auto hold = [&](int L, double from) { if (L == hl) { Unit &x = u[(int)val("hold_ch", 0)]; x.hold_from = from + val("hold_us", 0) * 1000, x.hold_to = x.hold_from + val("hold_len", 0) * 1000; } };
    hold(0, 0);
    while (over < layers && t < 1e10) {
        double t1 = t + W;
        for (double b; pb < blocks && (b = p0 + (p1 - p0) * pb / blocks) < t1; pb++) for (auto &x : u) x.add_k({max(b, t), -1, 0, 0});
        for (auto &x : u) {
            x.poll(t); x.run(t1);
            if (kload) for (auto &d : x.done) if (d.id >= 0) x.add_k({max(d.t, t1), d.id, 0, 0});
            x.done.clear();
            for (auto &q : x.lots) {
                int i = q.e * 16 + q.lot;
                if (q.kind == 0) {
                    tg[q.layer][i] = max(tg[q.layer][i], q.t);
                    if (++cg[q.layer][i] == nch) st.down[q.layer & 7][i] = tg[q.layer][i] + c.gather, st.back(0, q.layer & 7, i, tg[q.layer][i] + c.gather);
                } else {
                    td[q.layer][i] = max(td[q.layer][i], q.t);
                    if (++cd[q.layer][i] == nch) {
                        st.back(1, q.layer & 7, i, td[q.layer][i] + c.retire);
                        last[q.layer] = max(last[q.layer], td[q.layer][i]);
                        if (--left[q.layer] == 0) {
                            ends.push_back(last[q.layer]), over++;
                            int n = q.layer + 1, o = (q.layer + 5) & 7;
                            if (n < layers) p0 = last[q.layer], p1 = p0 + of(pauses, n, att / 1000) * 1000, pb = 0, blocks = (int)of(kblocks, n, 0), st.go[n & 7] = p1 + choose, hold(n, p0);
                            if (q.layer + 5 < layers) st.go[o] = INF, st.ntok[o] = tok[q.layer + 5], std::fill(st.down[o].begin(), st.down[o].end(), INF), st.clear(o, c);
                        }
                    }
                }
            }
            x.lots.clear();
        }
        if (c.makers && over < layers) {
            uint64_t gone = ~0ull;
            for (auto &x : u) gone = min(gone, x.sp);
            st.make(c, over, gone, t1);
        }
        if (tell && (long long)(t1 / tell) != (long long)(t / tell)) fprintf(stderr, "%.1f %d %.3f %.3f\n", t1 / 1000, over, u[0].c_link / 4 / 4096 / (c.pages[0] + c.pages[1]), u[nch - 1].c_link / 4 / 4096 / (c.pages[0] + c.pages[1]));
        t = t1;
    }
    double g = 0, ring = 0, hr = 0, hw = 0, a = 0, b = 0, fill = 0, kk = 0, job = 0, ret = 0, sen = 0;
    for (auto &x : u) {
        g += x.c_link / (x.c_last - x.c_first) / nch, ring += x.c_ringw * 256 / x.c_link / nch, hr += x.c_ringr * 256 / t / nch, hw += x.c_ringw * 256 / t / nch, a += x.c_busyA / t / nch, b += x.c_busyB / t / nch;
        fill = max(fill, x.c_maxfill), kk += x.c_k, job += x.c_job * 256 / t / nch, ret += x.c_retry, sen += x.c_senses;
    }
    printf("{\"gbs\": %.2f, \"staged\": %.4f, \"finish_us\": %.1f, \"ring_mb\": %.2f, \"hbm_gbs\": %.1f, \"tile_a\": %.3f, \"tile_b\": %.3f, \"k_gbs\": %.1f, \"pinned_gbs\": %.1f, \"retries\": %.0f, \"senses\": %.0f, \"idle_us\": [",
           g, ring, ends.empty() ? -1 : ends.back() / 1000, fill * 256 / 1e6, hr + hw, a, b, kk * 256 / t / nch, job, ret, sen);
    for (int i = 1; i < 7; i++) printf("%s%.1f", i > 1 ? ", " : "", u[0].idle[i] / 1000);
    printf("], \"ends_us\": [");
    for (size_t i = 0; i < ends.size(); i++) printf("%s%.2f", i ? ", " : "", ends[i] / 1000);
    printf("]}\n");
}

// The link alone, flit by flit, one per cycle of 1 ns (docs/design/link.md, rtl/link): 240 of 256 bytes are messages, a beat of 64 bytes with its header takes 70 of them.
// The receiver tells in credits of 20 bytes how much of its buffer is free; they need the wire, the pipelines of both ends and the wire back.
static void link_bench() {
    int wire = (int)val("wire", 11), delay = (int)val("delay", 15), room = (int)val("credits", 960), cycles = (int)val("cycles", 40000), ports = (int)val("ports", 4), lost = (int)val("lost", 0), again = (int)val("again", 0);
    vector<int> back(2 * wire + delay + 1, 0);
    double wait = 0, sent = 0;                          // messages of the ports that wait, in credits of 20 bytes; a port hands over a beat per cycle at most
    int hold = 0;
    for (int t = 0; t < cycles; t++) {
        int &b = back[t % back.size()];
        room += b, b = 0;
        wait = min(wait + ports * 3.5, 64.0);
        if (hold > 0) { hold--; continue; }
        if (lost && t % lost == lost - 1) { hold = again; continue; }        // a flit with an error: it and all behind it are sent again
        int n = min(min(12, room), (int)wait);
        room -= n, wait -= n, sent += n, back[(t + 2 * wire + delay) % back.size()] += n;
    }
    printf("{\"gbs\": %.2f}\n", sent * 20 * 64 / 70 / cycles);
}

// Whole steps of a model on the package
static void package_bench(const Set &c) {
    static Package p;
    p.c = c;
    p.tokens = (int)val("tokens", 1024), p.choices = (int)val("choices", 4), p.experts = (int)val("experts", 384), p.skew = val("skew", 0), p.sum_bytes = val("sum_bytes", 14336);
    p.per_read = val("per_read", 0), p.owed = val("owed", 0), p.plan = (int)val("plan", 0), p.per_step = (int)val("per_step", 1), p.batch = (int)val("batch", 64), p.late = val("late", 5000) * 1000;
    Chains &h = p.ch;
    h.latency = val("latency", 470), h.net = val("net", 60), h.bridge = val("bridge", 236), h.cycle = val("cycle", 1);
    for (double x : list("waves")) h.waves.push_back((int)x);
    for (double x : list("lag")) h.lag.push_back((int)x);
    h.of.resize(h.waves.size());
    for (auto &r : recs) {
        size_t i = 0;
        auto n = [&]() { return i < r.size() ? r[i++] : 0.0; };
        RecIn x;
        x.chain = (int)n(), x.unit = (int)n(), x.streams = (int)n(), x.over = (int)n(), x.dep = (int)n();
        for (Seg &s : x.s) s.n = n(), s.cyc = n(), s.blk = n(), s.kind = (int)n(), s.rnd = (int)n(), s.win = (int)n();
        x.pre = n(), x.pre_cyc = n(), x.fixed = n(), x.bursts = n(), x.words = n(), x.rows = n(), x.far = n(), x.die = (int)n(), x.tag = (int)n(), x.wait = n();
        h.of[x.chain].push_back((int)h.recs.size()), h.recs.push_back(x);
    }
    for (double x : list("order")) p.order.push_back((int)x);
    for (double x : list("side")) p.side.push_back((int)x);
    for (double x : list("lead")) p.lead.push_back((int)x);
    p.tell = val("tell", 0) * 1000, p.most = val("most", 1e8) * 1000;
    p.init((uint64_t)val("seed", 1));
    if (val("draw", 0)) { p.ch.draw = true; for (auto &x : p.u) x.draw = true; }
    p.play();
    double T = p.t_end.back(), link = 0, k = 0, rr = 0, rw = 0, nw = 0, a = 0, b = 0, prog = 0, er = 0, cp = 0, turn = 0, pin = 0; double ring = 0, first = INF;
    for (auto &x : p.u) link += x.c_link, k += x.c_k, rr += x.c_ringr, rw += x.c_ringw, nw += x.c_nw, a += x.c_busyA, b += x.c_busyB, prog += x.c_prog, er += x.c_erase, cp += x.c_copy, turn += x.c_turn, pin += x.c_pin, ring = max(ring, x.c_maxfill), first = min(first, x.c_first);
    double U = (double)p.u.size();
    printf("{\"us\": %.2f, \"link_bytes\": %.0f, \"hbm_bytes\": {\"ring_in\": %.0f, \"ring_out\": %.0f, \"blocks\": %.0f, \"results\": %.0f}, \"hbm_busy\": %.4f, \"turns\": %.0f, \"tile_a\": %.4f, \"tile_b\": %.4f, "
           "\"most_ring_words\": %.0f, \"programmed\": %.0f, \"erased\": %.0f, \"copied\": %.0f, \"bridge_bytes\": %.0f, \"blocks\": %lld, ", T / 1000, link, rw * 256, rr * 256, k * 256, nw * 256, pin / T / U, turn, a / T / U, b / T / U, ring, prog, er, cp, h.c_far,
           (long long)h.c_blocks);
    printf("\"busy\": {\"matrix\": %.4f, \"lists\": %.4f, \"vector\": %.4f}, ", (h.busy[0][0] + h.busy[1][0] + h.busy[2][0] + h.busy[3][0]) / 4 / T,
           (h.busy[0][1] + h.busy[1][1] + h.busy[2][1] + h.busy[3][1]) / 4 / T / 1, (h.busy[0][2] + h.busy[1][2] + h.busy[2][2] + h.busy[3][2]) / 4 / T);
    auto out = [](const char *n, const vector<double> &v, bool last = false) { printf("\"%s\": [", n); for (size_t i = 0; i < v.size(); i++) printf("%s%.2f", i ? ", " : "", v[i] / 1000); printf(last ? "]" : "], "); };
    out("start", p.t_start), out("go", p.t_go), out("side", p.t_side), out("end", p.t_end), out("lead", p.t_lead);
    printf("\"records\": [");
    for (size_t i = 0; i < h.took.size(); i++) printf("%s[%d, %d, %.2f, %.2f]", i ? ", " : "", h.recs[i].chain, h.recs[i].tag, h.took[i][0] / max(1.0, h.took[i][2]) / 1000, h.took[i][1] / max(1.0, h.took[i][2]) / 1000);
    if (h.draw) {
        printf("], \"spans\": [");
        bool z = false;
        for (auto &s : h.spans) printf("%s[%d, %d, %d, %.1f, %.1f]", z ? ", " : "", s.first[0], h.recs[s.first[1]].tag, s.first[2], s.second[0] / 1000, s.second[1] / 1000), z = true;
        printf("], \"marks\": ["), z = false;
        for (size_t i = 0; i < p.u.size(); i++) for (auto &q : p.u[i].marks) printf("%s[%d, %d, %d, %.1f, %.1f]", z ? ", " : "", (int)i, q.what, q.layer, q.a / 1000, q.b / 1000), z = true;
    }
    printf("], \"idle\": [");
    for (size_t i = 0; i < p.why.size(); i++) { printf("%s[", i ? ", " : ""); for (int j = 1; j < 7; j++) printf("%s%.2f", j > 1 ? ", " : "", p.why[i][j] / 1000); printf("]"); }
    printf("]}\n");
}

int main(int argc, char **argv) {
    std::string line;
    if (argc > 1) for (int i = 1; i < argc; i++) {      // key=value[,value] for trials by hand
        std::string a = argv[i]; size_t q = a.find('=');
        for (char &x : a) if (x == ',') x = ' ';
        std::istringstream s(a.substr(q + 1)); double v; while (s >> v) in[a.substr(0, q)].push_back(v);
        if (a.substr(0, q) == "mode") in["mode_" + a.substr(q + 1)] = {1};
    } else while (std::getline(std::cin, line)) {
        std::istringstream s(line); std::string k; double v;
        if (!(s >> k)) continue;
        if (k == "rec") recs.emplace_back();
        vector<double> &x = k == "rec" ? recs.back() : in[k];
        x.clear();
        while (s >> v) x.push_back(v);
    }
    Set c = settings();
    if (in.count("mode_port")) port_bench(c);
    else if (in.count("mode_package")) package_bench(c);
    else if (in.count("mode_link")) link_bench();
    else channel_bench(c);
    for (auto &x : in) if (!known.count(x.first) && x.first.rfind("mode", 0) != 0) { fprintf(stderr, "unknown setting: %s\n", x.first.c_str()); return 1; }
}
