// One flash channel with its port of HBM: planes, read lanes, link, staging, the two expert tiles, the memory controller.
//
// Written from the circuits and their benches, not from model/step: tb/link_stack/hbf_ch_model.sv (planes with two buffers, link shared by four lanes),
// rtl/hbf_rd_lane_ctl.sv (64 page slots, window of 8, at most two pages per plane, second reads), rtl/weight_stage_ctl.sv (what goes to which tile, ring,
// part slots), rtl/hbm/hbm_cols.sv and hbm_rows.sv (phases of reading and writing, guaranteed share, one row at a time).
//
// Units: ns, bytes, words of 256 bytes. A stripe is one page of 4 KiB on each of the four lanes, 64 words. With nl = 1 the four pages of a stripe move together:
// they do the same thing at the same time as long as nothing hits a single plane. With nl = 4 every page moves by itself.
#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
#include <vector>
using std::max;
using std::min;
using std::vector;
constexpr double INF = 1e30;

struct Rng {                                            // xorshift64*, one per unit, so that the order of the units does not matter
    uint64_t s = 88172645463325252ull;
    void seed(uint64_t a) { s = (a + 1) * 0x9E3779B97F4A7C15ull; for (int i = 0; i < 4; i++) next(); }
    uint64_t next() { s ^= s >> 12; s ^= s << 25; s ^= s >> 27; return s * 2685821657736338717ull; }
    double uni() { return (next() >> 11) * 0x1.0p-53; }
    uint32_t below(uint32_t n) { return (uint32_t)(((next() >> 32) * (uint64_t)n) >> 32); }
    double expo(double mean) { return -mean * std::log(1 - uni()); }
};

struct Set {                                            // settings, read by name from the input
    // flash and link
    int nl = 1, planes = 128, slots = 64, win = 8, aside = 0, aside_run = 1, seq = 1;
    double tr = 2000, link = 192, lane_max = 64, lat = 100, back = 6, retry = 0;                         // retry: part of the pages that need another read level
    double cool = 0;                                    // GB/s that a channel may read on average because of the heat, at full speed in between; 0: no limit
    double program = 75000, erase = 3e6;
    int units = 64, erases = 16, block = 1024;
    // experts of a stack: parts per kind (0 gate+up, 1 down)
    int ne = 96, pins = 0, grps[2] = {20, 14}, words[2] = {504, 360}, pages[2] = {158, 79}, rows = 32, part_slots = 128, stage = 1;
    double ring = 1 << 20;                              // words
    double gather = 1000, tres = 120;                   // down tokens after the last gate+up result of 16 channels; last word of a group -> its results
    double a_ns = 1, b_ns = 1, b_lat = 45;              // ns per word into tile A and B, way back from HBM
    int sum_w = 0, sum_r = 0;                           // rows that a pair of token and expert writes and reads in the store of the down results
    // HBM port
    int simple = 0;                                     // 1: only a rate, as in tb/hbm_model.sv
    double hrate = 205, hlat = 60;
    double ck = 1 / 2.34375;                            // ns per device clock at 9.375 Gb/s
    int g_rr = 6, g_ww = 4, g_turn_wr = 34, g_turn_rw = 33;      // device clocks from pair to pair, and at a change of direction
    double t_act = 9, t_ref = 18, t_refi = 162;         // ns per row, of them for a refresh, one refresh in this time
    int rows_ahead = 4, w_hi = 96, w_len = 128, r_len = 16, r_burst = 16, k_most = 31, wbuf = 256;
    double share = 0;                                   // k_share / 256
    double k_open = 32, k_lat = 35, store = 64;         // ns to open a row, way of the data to the edge of the port, GB/s that the network brings in
    double port = 1;                                    // ns per word at the port
    double w_age = 2048, quiet = 16, k_turn = 13;       // and what a change to blocks costs on top, because their rows are not open yet (fitted to hbm_share.json)
    double patience = 0; int patient = 0;               // not in the circuit: ns that the stream waits for the activations of a down part before it goes through HBM; 1: only if the
                                                        // gate+up part of this expert went straight into tile A, because only then they come soon
    double start = 0; int live_lead = 0;                // start of the experts as rtl/engine/eng_maker.sv: ns from the last choice's token to the first tokens in the tiles; a part goes straight
                                                        // into tile A only if it comes at least `live_lead` parts after the one that arrives then (0: at once, every part)
    // The makers of the lots (rtl/engine/eng_maker.sv, eng_lots.sv), 1: played. A lot of tokens needs a space for its gate+up inputs and one for its down inputs in the activation RAMs. One maker fills
    // spaces for parts that go straight into tile A, the other one for all that waits in HBM: {gate+up, down} live, {gate+up, down} background. With one of each, tile B works on one expert after the other.
    int ahead = 0;                                      // proposed, not in RTL: while the experts of a layer run, a channel is at most so many parts ahead of the slowest one of its stack; 0: no limit
    int makers = 0, spaces[4] = {1, 3, 1, 1};
    double copy = 112, t_open = 100, retire = 300;     // ns to copy the inputs of a token for a gate+up part, from a free space to the first copy, from the last down result to the free space
    // planted errors for the test of the comparison (test_sim.py)
    int bug = 0;
};

struct KReq { double t; int id, idx; int kind; };       // kind 0: block of 4 KiB, 1: piece of 512 bytes, 2: words in rows of their own (idx of them)
struct NWr { double t; int rec; float words, rows; };   // results that the network brings: words, rows that they open
struct Done { double t; int id, idx; };                 // block read (id >= 0) or results stored (id < 0: record -1 - id)
struct Lot { int layer, e, kind, lot; double t; };      // all groups of a lot of a part are computed on this channel

struct Stack {                                          // what the 16 channels of a flash stack share; layers are kept modulo 8
    vector<int> ntok[8];                                // tokens of every expert
    double go[8];                                       // the tokens of the gate+up parts are there
    vector<double> down[8];                             // and those of the down parts, per expert and lot
    vector<double> gu[8];                               // with the makers: when the inputs of a gate+up lot are in the tiles
    vector<short> place[8];                             // the spaces that a lot holds: maker * 64 + gate+up space * 8 + down space
    struct Maker { int L = -1, e[2] = {0, 0}, job = 0, lot = 0; double busy[2] = {0, 0}; vector<double> s[2], q[2]; vector<int> next; } mk;     // spaces: free from this time, INF: taken
    void clear(int l, const Set &c) { if (c.makers) gu[l].assign(c.ne * 16, INF), place[l].assign(c.ne * 16, -1); }
    // Lots that can be opened until t; `gone`: parts that all channels have passed. Returns true if a new one begins
    uint64_t passed = 0;                                // the same, as the channels see it
    bool make(const Set &c, int L, uint64_t gone, double t) {
        passed = gone;
        int l = L & 7, nf = c.ne - c.pins;
        double from = go[l] + c.start;
        if (from > t) return false;
        if (mk.L != L) {
            mk = Maker(), mk.L = L, mk.next.assign(nf, 0);
            for (int m = 0; m < 2; m++) mk.s[m].assign(c.spaces[2 * m], from), mk.q[m].assign(c.spaces[2 * m + 1], from), mk.busy[m] = from;
        }
        bool any = false;
        auto open = [&](int m, int e, int j) {
            auto a = std::min_element(mk.s[m].begin(), mk.s[m].end()), b = std::min_element(mk.q[m].begin(), mk.q[m].end());
            if (*a > t || *b > t) return false;
            mk.busy[m] = max(max(mk.busy[m], *a), *b) + c.t_open + min(c.rows, ntok[l][e] - j * c.rows) * c.copy;
            gu[l][e * 16 + j] = mk.busy[m], place[l][e * 16 + j] = (short)(m * 64 + (a - mk.s[m].begin()) * 8 + (b - mk.q[m].begin()));
            *a = *b = INF;
            return any = true;
        };
        for (int &e = mk.e[0]; e < nf;) {               // live: the next expert whose gate+up part is still far enough away, its first lot only
            if (ntok[l][e] == 0) { e++; continue; }
            if ((uint64_t)L * 2 * nf + (e ? 2 * e - 1 : 0) < gone + c.live_lead) { e++; continue; }
            if (!open(0, e, 0)) break;
            mk.next[e++] = 1;
        }
        for (int &e = mk.e[1];;) {                      // background: what the live one has left behind, then experts that stay in HBM
            if (e < mk.e[0]) {
                if (mk.next[e] * c.rows >= ntok[l][e]) { e++; continue; }
                if (!open(1, e, mk.next[e])) break;
                mk.next[e]++;
            } else if (mk.job < c.pins) {
                if (mk.lot * c.rows >= ntok[l][nf + mk.job]) { mk.job++, mk.lot = 0; continue; }
                if (!open(1, nf + mk.job, mk.lot)) break;
                mk.lot++;
            } else break;
        }
        return any;
    }
    void back(int kind, int l, int i, double t) {       // the results of a lot are there in all channels: a space is free again
        int p = place[l].empty() ? -1 : place[l][i];
        if (p >= 0) (kind ? mk.q[p / 64][p & 7] : mk.s[p / 64][p / 8 & 7]) = t;
    }
};

struct Unit {
    const Set *c;
    Stack *st;
    int stack, ch;
    Rng rng;
    // ------------------------------------------------ stream
    int np;                                             // parts of a layer from flash
    vector<int> p_exp, p_kind;                          // of the place in the stream
    vector<uint32_t> p_first, p_addr;                   // first stripe of a part in the stream and in the flash, from the start of the layer
    uint32_t layer_str;                                 // stripes of a layer
    uint64_t end_part;                                  // parts of the whole run
    bool straight;                                      // pages lie in flash in the order in which they are read, on all planes
    // ------------------------------------------------ lanes
    struct Lane { uint32_t win[8]; int nw = 0; uint32_t alloc = 0; uint64_t a_part = 0; uint32_t rf[256]; uint32_t rh = 0, rt = 0; bool on = false; uint32_t cur = 0; double left = 0; };
    Lane lane[4];
    struct Sense { double t; uint32_t page; int16_t lane; int16_t level; };
    Sense sq[1024]; uint32_t sh = 0, se = 0;            // senses under way, sorted by their end
    vector<double> pend, erased; vector<uint8_t> pcnt;  // plane: free from, end of its last erase, pages asked for
    double hold_from = INF, hold_to = INF;
    double lk_t = INF, lk_at = 0;                       // next end of a page on the link, time of the last update
    int lk_n = 0;
    double avail[64]; uint8_t arrv[64];
    uint8_t level[4][64];                               // read level of a page in its slot
    uint32_t consumed = 0, limit = 0;                   // stripes
    // ------------------------------------------------ stage
    struct Part { int st = 0, rp = 0, lot = 0, lots = 0, cnt = 0; bool str = false; double tmax = 0, wend = 0; };     // groups stored, read; lot; wend: words written into the ring when its last group was stored
    vector<Part> part;                                  // of the last 256 parts
    uint64_t sp = 0, fp = 0;                            // part at the head of the stream, oldest part with a slot
    int sg = 0, gl = 0, mov = 0, mode = 0, pad = 0;     // group, words left in it, words under way, 1 live 2 store 3 both 4 drop 5 pad
    uint64_t sw = 0;                                    // words of the stream so far
    double st_t = 0; bool w_ring = false, w_room = false, w_held = false, w_page = false, w_tok = false;
    double fill = 0, ringw = 0, ringd = 0;              // words in the ring; written so far into the buffer and into HBM
    // ------------------------------------------------ tile B
    int rgl = 0; uint64_t rpart = 0; bool rjob = false; double tB = 0, rpos = 0; double b_wait = INF;
    int job_l = 0, job_e = 0, job_lot = 0, job_left = 0;    // experts in HBM: layer in work, next gate+up part, down parts still to start
    int now_e = 0, now_lot = 0, now_kind = 0, now_g = 0;    // the job that is being read
    vector<uint8_t> job_begun;                          // down parts, per expert and lot
    int layers = 0;
    // ------------------------------------------------ port
    double pt_t = INF, pt_free = 0; bool wr = false; int pcnt_w = 0, kcnt = 0; double bal = 0, rowc = 4, rowt = 0, wfirst = 0, w_t = 0;
    double wl = 0, nlv = 0, nlrows = 0;                 // words of the ring and of the network in the write buffer
    vector<KReq> kq; size_t kh = 0; vector<NWr> nq; size_t nh = 0; double nfree = 0;
    double kpath = 0;
    // out
    vector<Done> done; vector<Lot> lots;
    // counters
    double c_link = 0, c_ringw = 0, c_ringr = 0, c_k = 0, c_nw = 0, c_busyA = 0, c_busyB = 0, c_turn = 0, c_senses = 0, c_retry = 0, c_job = 0, c_pin = 0;
    double c_first = INF, c_last = 0, c_maxfill = 0;
    double idle[8] = {0}; double idle_at = 0; int idle_why = 0; bool link_idle = true;      // why the link stands still
    double c_prog = 0, c_erase = 0, c_copy = 0; double due_t = 0, due_e = 0;       // pages programmed, blocks erased, pages copied; start and end of the batch under way
    // time line for a picture: 0 pages on the link, 1 tile A computes, 2 tile B computes, 3 weights go into the ring, 4 the flash is written; pauses of less than 3 us are not shown
    struct Mark { int what, layer; double a, b; };
    vector<Mark> marks; int last_mark[5] = {-1, -1, -1, -1, -1}; bool draw = false;
    void mark(int what, int layer, double a, double b) {
        int &m = last_mark[what];
        if (m >= 0 && marks[m].layer == layer && a - marks[m].b < 3000) marks[m].b = max(marks[m].b, b);
        else m = (int)marks.size(), marks.push_back({what, layer, a, b});
    }

    void init(const Set *s, Stack *st_, int stack_, int ch_, uint64_t seed, int layers);
    double token_time(uint64_t p, int lot) const;
    int lots_of(uint64_t p) const;
    int tokens_of(uint64_t p, int lot) const;

    // -------------------------------------------------------------------------------------------- flash
    int plane_of(int l, uint32_t k, uint64_t pt) const {
        if (straight) return nl() == 1 ? k % (uint32_t)(c->planes / 4) : (k * 4 + l) % (uint32_t)c->planes;
        uint32_t lay = pt / np, s = pt % np;
        uint32_t at = lay * layer_str + p_addr[s] + (k - lay * layer_str - p_first[s]);
        int n = (c->planes - c->aside) / (nl() == 1 ? 4 : 1);
        uint64_t page = nl() == 1 ? at : (uint64_t)at * 4 + l;
        int pl = page % n;
        if (c->aside) {                                 // the planes left out move on every aside_run layers
            int a = c->aside / (nl() == 1 ? 4 : 1), g = (lay / c->aside_run) % ((n + a) / a);
            if (pl >= g * a) pl += a;
        }
        return pl;
    }
    int nl() const { return c->nl; }
    double page_bytes() const { return nl() == 1 ? 16384 : 4096; }

    void sense(double t, uint32_t page, int l, int lev, int pl) {
        double s = max(t + c->lat, pend[pl]);
        pend[pl] = s + c->tr;
        Sense x{s + c->tr, page, (int16_t)l, (int16_t)lev};
        uint32_t i = se++;
        while (i != sh && sq[(i - 1) & 1023].t > x.t) { sq[i & 1023] = sq[(i - 1) & 1023]; i--; }
        sq[i & 1023] = x;
        c_senses += 4.0 / nl();
    }
    void issue(int l, double t) {
        Lane &L = lane[l];
        for (;;) {
            uint32_t most = min(limit, consumed + (uint32_t)c->slots);
            while (L.nw < c->win && L.alloc < most) L.win[L.nw++] = L.alloc++;
            int i = 0, pl = 0;
            for (; i < L.nw; i++) {
                uint32_t k = L.win[i];
                uint64_t p = L.a_part;                  // part of this stripe: the window spans few parts
                if (!straight) {
                    while (k >= (p / np) * layer_str + (p % np + 1 < (uint64_t)np ? p_first[p % np + 1] : layer_str)) p++;
                    if (i == 0) L.a_part = p;
                }
                pl = plane_of(l, k, p);
                if (pcnt[pl] < (c->bug == 3 ? 1 : 2)) break;
            }
            if (i == L.nw) return;
            uint32_t k = L.win[i];
            for (int j = i; j + 1 < L.nw; j++) L.win[j] = L.win[j + 1];
            L.nw--;
            pcnt[pl]++;
            pl_of[l][k & 63] = pl;
            level[l][k & 63] = 0;
            sense(t, k, l, 0, pl);
        }
    }
    int16_t pl_of[4][64];

    // the link: every lane sends its pages one after the other, all lanes together share the link
    void link_update(double t) {
        if (lk_n) {
            double r = min(nl() == 1 ? 1e9 : c->lane_max, c->link / lk_n), d = (t - lk_at) * r;
            for (int l = 0; l < nl(); l++) if (lane[l].on) lane[l].left -= d;
        }
        lk_at = t;
    }
    void link_next() {
        lk_t = INF;
        if (!lk_n) return;
        double r = min(nl() == 1 ? 1e9 : c->lane_max, c->link / lk_n);
        for (int l = 0; l < nl(); l++) if (lane[l].on) lk_t = min(lk_t, lk_at + max(0.0, lane[l].left) / r);
    }
    void link_start(int l, double t) {
        Lane &L = lane[l];
        if (L.on || L.rh == L.rt) return;
        L.cur = L.rf[L.rh++ & 255];
        L.on = true, L.left = (L.cur >> 31) ? 4096 : page_bytes();
        if (c->cool > 0) L.left += max(0.0, c_link / c->cool - t) * c->link;           // the page waits until the average since the start allows it
        if (t >= hold_from && t < hold_to) L.left += (hold_to - t) * c->link;          // this channel gets nothing for a while
        lk_n++;
        if (link_idle) { idle[idle_why] += t - idle_at; link_idle = false; }
    }
    // Why nothing is on its way: 1 the stage waits for tokens with a full ring, 2 HBM takes the words too slowly, 3 all part slots are taken, 4 planes, 5 stream is over
    void link_stops(double t) {
        link_idle = true, idle_at = t;
        const Lane &L = lane[0];
        if (L.alloc >= end_part / np * layer_str && L.nw == 0) idle_why = 5;
        else if (L.nw == 0 && L.alloc >= consumed + (uint32_t)c->slots) idle_why = w_tok || w_ring ? 1 : 2;
        else if (L.nw == 0 && L.alloc >= limit) idle_why = 3;
        else idle_why = 4;
    }
    void sense_end(double t) {
        Sense x = sq[sh++ & 1023];
        Lane &L = lane[x.lane];
        L.rf[L.rt++ & 255] = x.page;
        link_update(t);
        link_start(x.lane, t);
        link_next();
    }
    void link_done(double t) {
        link_update(t);
        for (int l = 0; l < nl(); l++) {
            Lane &L = lane[l];
            if (!L.on || L.left > 1e-3) continue;
            L.on = false, lk_n--;
            uint32_t k = L.cur;
            if (k >> 31) copy_here(k & 0x7fffffff, t);
            else {
                c_link += page_bytes();
                if (draw) mark(0, (int)(k / layer_str), t - page_bytes() / c->link, t);
                if (c_first == INF) c_first = t - page_bytes() / c->link;
                c_last = t;
                int pl = pl_of[l][k & 63];
                if (c->retry > 0 && level[l][k & 63] < 3 && rng.uni() < (level[l][k & 63] == 1 ? 2 / 3.0 : level[l][k & 63] ? 0.5 : nl() == 1 ? 1 - std::pow(1 - c->retry, 4) : c->retry)) {
                    level[l][k & 63]++;                 // the page is asked for again at once with the next read level; 1, 2 or 3 more reads, as tb/hbf/nand_model.sv
                    c_retry++;
                    sense(t + 10, k, l, level[l][k & 63], pl);
                } else {
                    pcnt[pl]--;
                    if (++arrv[k & 63] == nl()) {
                        avail[k & 63] = t + c->back;
                        if (w_page && (sw >> 6) == k) st_t = avail[k & 63], w_page = false;
                    }
                    issue(l, t);
                }
            }
            link_start(l, t);
        }
        if (!lk_n && !link_idle) link_stops(t);
        link_next();
    }
    void copy_here(int id, double t);

    // -------------------------------------------------------------------------------------------- stage
    Part &pa(uint64_t p) { return part[p & 255]; }
    void lot_over(uint64_t p, int lot, double t) { int s = p % np; lots.push_back({(int)(p / np), p_exp[s], p_kind[s], lot, t}); }
    void grp_done(uint64_t p, double t) {
        Part &x = pa(p);
        x.tmax = max(x.tmax, t);
        if (++x.cnt == c->grps[p_kind[p % np]]) lot_over(p, x.lot, x.tmax), x.cnt = 0, x.tmax = 0;
    }
    void raise_limit() {
        uint64_t a = min(end_part, fp + c->part_slots);
        limit = a / np * layer_str + (a % np ? p_first[a % np] : 0);
    }
    // parts at the old end that are done give their slot and their place in the ring back
    void release(double t) {
        bool any_ = false;
        while (fp < sp) {
            Part &x = pa(fp);
            if (!x.str || x.lot + 1 < x.lots || (x.lots ? x.st != x.rp : token_time(fp, 0) > t)) break;
            fill -= x_ring[fp & 255];
            x_ring[fp & 255] = 0;
            fp++, any_ = true;
        }
        if (any_) {
            raise_limit();
            for (int l = 0; l < nl(); l++) issue(l, t);
        }
        if (w_ring && fill + ring_need() <= c->ring) st_t = min(st_t, t), w_ring = false;
    }
    bool gu_live[256] = {};                             // the expert's gate+up part went straight into tile A
    uint64_t live_l = ~0ull, live_from = 0;             // layer whose choices are there, its first part that can go straight into tile A
    double since = 0; uint64_t since_p = ~0ull;         // the part at the head of the stream waits since then
    double x_ring[256];                                 // words of a part that still take room in the ring
    int ring_need() const { return c->words[p_kind[sp % np]]; }

    void next_lot(uint64_t p, double t) {               // all groups are launched for the lot: the next one finds every group in the ring
        Part &x = pa(p);
        if (x.str && x.lots > x.lot + 1 && x.st == x.rp) {
            x.lot++, x.st = c->grps[p_kind[p % np]], x.rp = 0;
            b_wake(max(t, token_time(p, x.lot)));
        }
    }
    void b_wake(double t) { if (rgl == 0 && t < b_wait) b_wait = t, pt_wake(max(t, pt_free)); }
    void pt_wake(double t) { if (t < pt_t) pt_t = max(t, pt_free); }

    void group_end(double t) {
        int k = p_kind[sp % np];
        Part &x = pa(sp);
        if (mode == 1 || mode == 3) grp_done(sp, t + c->tres);
        if (mode == 3) x.wend = ringw;
        if (mode == 2) { x.st++, x.wend = ringw; b_wake(max(t, token_time(sp, x.lot))); }
        if (++sg == c->grps[k]) {
            x.str = true;
            pad = (int)((uint64_t)c->pages[k] * 64 - (uint64_t)c->grps[k] * c->words[k]);
            next_lot(sp, t);
        }
    }
    void part_end(double t) {
        sg = 0, sp++;
        if (sp < end_part) { Part &x = pa(sp); x = Part(); x.lots = lots_of(sp); }
        release(t);
    }
    bool decide(double t) {
        if (sp >= end_part) { st_t = INF; return false; }
        Part &x = pa(sp);
        double r = token_time(sp, 0);
        int w = c->words[p_kind[sp % np]];
        bool room = fill + w <= c->ring;
        if (c->ahead && c->makers && st->go[sp / np & 7] + c->start <= t && sp > st->passed + c->ahead) { w_tok = true, st_t = t + 100; return false; }
        if (c->live_lead && !c->makers) {                                 // the maker of live lots begins behind the part that arrives when the choices are there
            uint64_t L = sp / np;
            if (st->go[L & 7] <= t && live_l != L) live_l = L, live_from = sp + c->live_lead;
            if (p_kind[sp % np] == 0 && live_l == L && sp < live_from) {
                if (!room) { w_ring = true, st_t = INF; return false; }
                r = INF;
            }
        }
        if (r <= t) {
            if (x.lots == 0) mode = 4;
            else if (x.lots == 1) mode = 1;
            else if (room) mode = 3;
            else { w_ring = true, st_t = INF; return false; }
        } else if (c->patience > 0 && p_kind[sp % np] == 1 && st->go[sp / np & 7] <= t && (!c->patient || gu_live[p_exp[sp % np] & 255])
                   && t < (since_p == sp ? since : (since_p = sp, since = t)) + c->patience) {
            w_tok = true, st_t = min(r, since + c->patience);
            return false;
        } else if (c->stage && room) mode = 2;
        else { w_tok = true, w_ring = c->stage, st_t = r; return false; }
        if (mode == 2 || mode == 3) fill += w, x_ring[sp & 255] += w, c_maxfill = max(c_maxfill, fill);
        if (bool &live = gu_live[p_exp[sp % np] & 255]; p_kind[sp % np] == 0) live = mode != 2 && (sg == 0 || live);
        gl = w;
        return true;
    }
    void stage_go(double t) {
        if (mov) {
            sw += mov;
            if (mode == 5) pad -= mov; else gl -= mov;
            if (mode == 2 || mode == 3) { c_ringw += mov; if (wl + nlv == 0) wfirst = t; wl += mov, ringw += mov; if (pt_t > t) port_wake_w(t); }
            if (mode == 1 || mode == 3) c_busyA += mov * c->a_ns;
            if (draw && mode != 4 && mode != 5) for (int i : {1, 3}) if (mode == 3 || mode == (i == 1 ? 1 : 2)) mark(i, (int)(sp / np), t - mov * c->a_ns, t);
            mov = 0;
            if ((sw & 63) == 0) {
                uint32_t k = (sw >> 6) - 1;
                avail[k & 63] = INF, arrv[k & 63] = 0;
                consumed = sw >> 6;
                for (int l = 0; l < nl(); l++) issue(l, t);
            }
            if (mode != 5 && gl == 0) { group_end(t); mode = pad ? 5 : 0; if (!pad && sg == c->grps[p_kind[sp % np]]) part_end(t); }
            else if (mode == 5 && pad == 0) mode = 0, part_end(t);
        }
        w_tok = w_ring = w_room = w_held = w_page = false;
        if (mode == 0 && !decide(t)) return;
        uint32_t k = sw >> 6;
        if (avail[k & 63] > t) { st_t = avail[k & 63]; w_page = st_t >= INF; return; }
        int n = min(mode == 5 ? pad : gl, 64 - (int)(sw & 63));
        double each = c->a_ns;
        if (mode == 2 || mode == 3) {
            n = min(n, 32);
            if (wl + nlv + n > c->wbuf) { w_room = true, st_t = INF; pt_wake(t); return; }
            if (rgl > 0 && (rjob ? (uint64_t)job_l : rpart / np) != sp / np && c->bug != 1) { w_held = true, st_t = INF; return; }     // reads of an older layer go first
            each = max(each, c->port);
        }
        mov = n, st_t = t + n * each;
    }

    // -------------------------------------------------------------------------------------------- tile B
    // The oldest part whose tokens are there and that has a group in the ring; without one, a part of an expert that stays in HBM
    void b_pick(double t) {
        double next = INF;
        for (uint64_t i = fp; i <= sp && i < end_part; i++) {
            uint64_t p = c->bug == 5 ? min(sp, end_part - 1) - (i - fp) : i;
            Part &x = pa(p);
            if (x.st == x.rp || x.lots == 0) continue;
            double r = token_time(p, x.lot);
            if (r <= t) {
                rpart = p, rjob = false, rgl = c->words[p_kind[p % np]], b_wait = INF;
                rpos = x.wend - (double)((x.lot ? c->grps[p_kind[p % np]] : x.st) - 1 - x.rp) * rgl;
                return;
            }
            next = min(next, r);
        }
        if (c->pins) { double r = job_pick(t); if (rgl) { b_wait = INF; return; } next = min(next, r); }
        b_wait = next;
    }
    // As tb_m4.sv: a down part whose tokens are there, else the next gate+up part. Returns when the next one can start; sets rgl if one starts now
    void job_layer() {
        job_e = c->ne - c->pins, job_lot = 0, job_left = 0;
        std::fill(job_begun.begin(), job_begun.end(), 0);
        if (job_l < layers) for (int e = job_e; e < c->ne; e++) job_left += (st->ntok[job_l & 7][e] + c->rows - 1) / c->rows;
    }
    double job_look(double t, bool take) {
        for (;;) {
            if (job_l >= layers) return INF;
            double go = st->go[job_l & 7];
            if (go >= INF || go > t) return go;
            if (job_left == 0) {
                if (now_g) return INF;                  // the last one is still read: its layer goes on
                job_l++; job_layer(); continue;
            }
            break;
        }
        const vector<int> &n = st->ntok[job_l & 7];
        const vector<double> &d = st->down[job_l & 7];
        double next = INF;
        for (int e = c->ne - c->pins; e < c->ne; e++) for (int j = 0; j * c->rows < n[e]; j++) if (!job_begun[e * 16 + j]) {
            if (d[e * 16 + j] <= t) { if (take) job_begun[e * 16 + j] = 1, job_left--, job_start(e, j, 1); return t; }
            next = min(next, d[e * 16 + j]);
        }
        while (job_e < c->ne && job_lot * c->rows >= n[job_e]) job_e++, job_lot = 0;
        if (job_e < c->ne) {
            if (double g = c->makers ? st->gu[job_l & 7][job_e * 16 + job_lot] : 0; g > t) return min(next, g);
            if (take) job_start(job_e, job_lot++, 0);
            return t;
        }
        return next;
    }
    void job_start(int e, int j, int kind) { now_e = e, now_lot = j, now_kind = kind, now_g = c->grps[kind], rgl = c->words[kind], rjob = true; }
    double job_pick(double t) {
        if (now_g) { rgl = c->words[now_kind], rjob = true; return t; }
        return job_look(t, true);
    }
    void b_group_read(double t) {                       // the last word of a group is on its way
        double e = tB + c->tres;
        if (w_held) st_t = min(st_t, t), w_held = false;
        if (rjob) { job_group(e); return; }
        Part &x = pa(rpart);
        x.rp++;
        grp_done(rpart, e);
        if (x.lot + 1 == x.lots) {                      // the last lot gives the room back group by group, but only behind the parts before it
            if (rpart == fp && c->bug != 4) { fill -= c->words[p_kind[rpart % np]]; x_ring[rpart & 255] -= c->words[p_kind[rpart % np]]; }
        }
        next_lot(rpart, t);
        release(t);
    }
    void job_group(double e) { if (--now_g == 0) lots.push_back({job_l, now_e, now_kind, now_lot, e}); }

    // -------------------------------------------------------------------------------------------- port
    void port_wake_w(double t) {
        w_t = t;
        if (wr) { pt_wake(t); return; }
        if (c->simple) { pt_wake(t); return; }
        if (wl + nlv >= 2 * c->w_hi || w_room) pt_wake(t); else pt_wake(max(t, pt_free + c->quiet));
    }
    void add_k(const KReq &r) {
        size_t i = kq.size(); kq.push_back(r);
        while (i > kh && kq[i - 1].t > r.t) { kq[i] = kq[i - 1]; i--; }
        kq[i] = r;
        if (i == kh) pt_wake(max(r.t, pt_free));
    }
    void add_w(const NWr &r) {
        size_t i = nq.size(); nq.push_back(r);
        while (i > nh && nq[i - 1].t > r.t) { nq[i] = nq[i - 1]; i--; }
        nq[i] = r;
        if (i == nh) pt_wake(max(r.t, pt_free));
    }
    double row(double t, double n) {                    // time from which n more rows are open
        if (t > rowt) { rowc = min((double)c->rows_ahead, rowc + (t - rowt) / act), rowt = t; }
        rowc -= n;
        return rowc >= 0 ? t : t - rowc * act;
    }
    double act;                                         // ns per row with the refresh in between
    void serve_w(double t) {
        double n = 0, d = 0, e = t;
        if (wl > 0) {
            n = min(wl, 32.0), d = n * c->g_ww / 2 * c->ck, wl -= n, ringd += n;
            e = max(t + d, row(t, n / 64) + (n < 64 ? 0 : 0));
        } else {
            n = min(nlv, 16.0);
            double r = nlrows * n / nlv;                // words in rows of their own take a pair each
            d = max(n * c->g_ww / 2, r * c->g_ww) * c->ck;
            nlv -= n, nlrows -= r;
            if (nlv < 1e-6) nlv = nlrows = 0;
            e = max(t + d, row(t, r));
        }
        c_pin += d;
        pcnt_w += (int)std::ceil(n / 2), bal = min(bal + c->share * n / 2, 468.75);
        pt_free = e, pt_t = e;
        if (w_room) st_t = min(st_t, t), w_room = false;
    }
    void serve_r(double t) {
        int n = min(rgl, 2 * c->r_burst);
        double e = max(t + n * c->g_rr / 2 * c->ck, row(t, n / 64.0));
        c_pin += e - t;
        rgl -= n, c_ringr += n;
        if (rjob) c_job += n;
        tB = max(tB + n * c->b_ns, e + c->b_lat);
        c_busyB += n * c->b_ns;
        if (draw) mark(2, rjob ? job_l : (int)(rpart / np), tB - n * c->b_ns, tB);
        pcnt_w += n / 2, bal = min(bal + c->share * n / 2, 468.75);
        pt_free = e, pt_t = e;
        if (rgl == 0) { b_group_read(t); b_pick(t); }
    }
    void serve_k(double t) {
        KReq r = kq[kh++];
        if (kh > 4096 && kh * 2 > kq.size()) kq.erase(kq.begin(), kq.begin() + kh), kh = 0;
        int pairs = r.kind == 0 ? 8 : r.kind == 1 ? 1 : r.idx;
        double d = pairs * c->g_rr * c->ck, e = max(t + d, row(t, r.kind == 2 ? r.idx : 1));
        if (r.kind == 0) { e = max(e, kpath + 8 * c->port); kpath = max(kpath, t) + 16 * c->port; }
        c_pin += d;
        c_k += r.kind == 0 ? 16 : r.kind == 1 ? 2 : r.idx;
        bal = max(bal - pairs * (1 - c->share), -8.0);
        if (r.id >= 0) done.push_back({e + c->k_lat, r.id, r.idx});
        pt_free = e, pt_t = e;
    }
    void port_go(double t) {
        pt_t = INF;
        while (nh < nq.size() && nq[nh].t <= t) {       // the network brings 64 bytes per cycle, in pieces that find room in the buffer
            NWr &r = nq[nh];
            float n = min(r.words, 64.f), rows = r.rows * n / r.words;
            if (wl + nlv + n > c->wbuf + 32) break;
            double e = max(nfree, r.t) + n * 256 / c->store;
            if (e > t) { pt_wake(e); break; }
            nfree = e;
            if (wl + nlv == 0) wfirst = t;
            nlv += n, nlrows += rows, c_nw += n;
            r.words -= n, r.rows -= rows;
            if (r.words > 1e-3f) continue;
            if (r.rec >= 0) done.push_back({e + c->back, -1 - r.rec, 0});
            nh++;
            if (nh > 4096 && nh * 2 > nq.size()) nq.erase(nq.begin(), nq.begin() + nh), nh = 0;
        }
        if (nh < nq.size() && nq[nh].t > t) pt_wake(nq[nh].t);
        if (c->simple) { simple_go(t); return; }
        if (rgl == 0 && b_wait <= t) b_pick(t);
        bool order = false, rhas = rgl > 0;
        double later = rgl == 0 ? b_wait : INF;
        if (rhas && tB - t > 512 * c->b_ns) rhas = false, later = tB - 512 * c->b_ns;       // the buffer in front of tile B is full
        if (rhas && !rjob && rpos - rgl + min(rgl, 32) > ringd) order = true, rhas = false;       // the group has not been written yet
        bool khas = kh < kq.size() && kq[kh].t + c->k_open <= t;
        if (kh < kq.size() && !khas) later = min(later, kq[kh].t + c->k_open);
        if (!khas && bal > 0) bal = 0;
        bool kshort = bal > 0, rdnow = rhas || (khas && kshort);
        double wlev = wl + nlv;
        if (wr) {
            if (wlev > 0 && !(rdnow && pcnt_w >= c->w_len)) { serve_w(t); return; }
            // a phase ends with a whole row: while the last one still grows, its writes are waited for
            if (wlev <= 0 && !(rdnow && pcnt_w >= c->w_len) && std::fmod(ringw, 64) > 0 && w_t + 100 > t && !order) { pt_wake(min(later, w_t + 100)); return; }
            if (rhas || khas) wr = false, pcnt_w = 0, t += (c->g_turn_wr - c->g_ww) * c->ck + (rhas && !(khas && kshort) ? 0 : c->k_turn);
            else { pt_wake(later); return; }
        }
        bool still = !rhas && !khas;
        bool want = wlev >= 2 * c->w_hi || order || w_room || (wlev > 0 && t - wfirst > c->w_age) || (still && t >= pt_free + c->quiet);
        bool kmore = khas && kshort && kcnt < c->k_most;
        bool wgo = wlev > 0 && want && !kmore && (pcnt_w >= c->r_len || !rhas);
        if (khas && !wgo && (kshort || !rhas)) {
            if (wlev > 0 && want && kcnt < c->k_most) kcnt++;
            serve_k(t);
        } else if (wgo) {
            wr = true, pcnt_w = 0, kcnt = 0, c_turn++;
            serve_w(t + (c->bug == 2 ? 0 : (c->g_turn_rw - c->g_rr) * c->ck));
        } else if (rhas) serve_r(t);
        else { if (wlev > 0) later = min(later, pt_free + c->quiet); pt_wake(later); }
    }
    // tb/hbm_model.sv: words at a fixed rate, writes first
    void simple_go(double t) {
        if (rgl == 0 && b_wait <= t) b_pick(t);
        double each = 256 / c->hrate;
        if (wl > 0) {
            double n = min(wl, 32.0);
            wl -= n, ringd += n, pt_free = pt_t = t + n * each;
            if (w_room) st_t = min(st_t, t), w_room = false;
        } else if (rgl > 0 && tB - t <= 512 * c->b_ns) {
            int n = min(rgl, 32);
            pt_free = pt_t = t + n * each;
            rgl -= n, c_ringr += n, tB = max(tB + n * c->b_ns, pt_free + c->hlat), c_busyB += n * c->b_ns;
            if (rgl == 0) {
                b_group_read(t); b_pick(t);
                if (w_room) st_t = min(st_t, pt_free), w_room = false;
            }
        } else pt_wake(rgl > 0 ? tB - 512 * c->b_ns : b_wait);
    }

    // -------------------------------------------------------------------------------------------- time
    void poll(double t0) {                              // tokens that became known since the last window
        if (w_tok && !w_page && mode == 0) { double r = token_time(sp, 0); if (r < st_t) st_t = max(t0, r); }
        if (fp < sp && pa(fp).str && pa(fp).lots == 0) release(t0);
        if (rgl == 0) {
            double old = b_wait; b_pick_time(t0);
            if (b_wait < old) pt_wake(max(b_wait, pt_free));
        }
    }
    void b_pick_time(double t0) {
        double next = INF;
        for (uint64_t p = fp; p <= sp && p < end_part; p++) {
            Part &x = pa(p);
            if (x.st == x.rp || x.lots == 0) continue;
            next = min(next, max(t0, token_time(p, x.lot)));
            if (next <= t0) break;
        }
        if (c->pins) next = min(next, max(t0, now_g ? t0 : job_look(t0, false)));
        b_wait = min(b_wait, next);
    }
    bool nil_waits() const { return fp < sp && part[fp & 255].str && part[fp & 255].lots == 0; }
    // n pages are programmed, `at_once` of them at the same time, each in a plane of its own; nobody reads meanwhile
    void program(double t, int n, int at_once) {
        due_t = t, due_e = t + n / at_once * c->program;
        for (double &x : pend) x = max(x, due_e);
        c_prog += n;
        if (draw && n) mark(4, 0, t, due_e);
    }
    void anywhere(double t, int n) {                    // n pages at the same time, one after the other through the planes from a random one on
        for (int i = 0, a = rng.below(c->planes); i < n; i++) { double &x = pend[(a + i) % c->planes]; x = max(x, t) + c->program; }
        c_prog += n;
    }
    void erase(double t, int n = 1) {                    // n blocks at the same time
        for (int i = 0, a = rng.below(c->planes); i < n; i++) { int p = (a + i) % c->planes; double &x = pend[p]; x = max(x, t) + c->erase; erased[p] = x; }
        c_erase += n;
    }
    // the planes that the layer under way leaves out take programs and erases as long as they end before the stream comes back to them
    void beside(double t, double pages) {
        uint32_t k = lane[0].alloc, lay = k / layer_str, change = (lay / c->aside_run + 1) * c->aside_run * layer_str;
        int w = nl() == 1 ? 4 : 1, a = c->aside / w, groups = c->planes / w / a, g = (int)(lay / c->aside_run) % groups;
        double left = (change - k) * 16384.0 / c->link;
        for (int i = 0; i < a; i++) {
            double &x = pend[g * a + i];
            if (x > t) continue;
            if (left >= c->erase && pages / c->block - c_erase >= w) x = t + c->erase, c_erase += w;
            else if (left >= c->program && pages - c_prog >= w) x = t + c->program, c_prog += w;
        }
    }
    // a page of keys and values on its way into HBM: it goes before all weights that have not been asked for yet. While a batch of programs runs, half of the planes are free in every round of it
    void add_copy(double t, int id) {
        int l = rng.below(nl()), pl = rng.below(nl() == 1 ? c->planes / 4 : c->planes);
        uint32_t page = 0x80000000u | (uint32_t)id;
        if (t >= due_e) { sense(t, page, l, 0, pl); return; }
        double k = std::floor((t - due_t) / c->program), held = pend[pl];
        pend[pl] = max(erased[pl], (int)k % 2 == pl % 2 ? due_t + (k + 1) * c->program : t);
        sense(t, page, l, 0, pl);
        pend[pl] = max(held, pend[pl]);
    }
    double next_time() const { return min(min(sh != se ? sq[sh & 1023].t : INF, lk_t), min(st_t, pt_t)); }
    void run(double t1) {
        for (;;) {
            double a = sh != se ? sq[sh & 1023].t : INF, b = lk_t, d = st_t, e = pt_t;
            double t = min(min(a, b), min(d, e));
            if (t >= t1) break;
            if (t == a) sense_end(t);
            else if (t == b) link_done(t);
            else if (t == d) { st_t = INF; stage_go(t); }
            else port_go(t);
        }
    }
};

inline int Unit::lots_of(uint64_t p) const {
    int n = (st->ntok[p / np & 7][p_exp[p % np]] + c->rows - 1) / c->rows;
    return c->bug == 6 ? min(n, 1) : n;
}
inline int Unit::tokens_of(uint64_t p, int lot) const { return min(c->rows, st->ntok[p / np & 7][p_exp[p % np]] - lot * c->rows); }
inline double Unit::token_time(uint64_t p, int lot) const {
    int s = p % np, L = p / np & 7;
    if (st->ntok[L][p_exp[s]] == 0) return st->go[L] + c->start;                          // that nobody wants an expert is known with the layer
    if (p_kind[s] == 0) return c->makers ? st->gu[L][p_exp[s] * 16 + lot] : st->go[L] + c->start;
    return st->down[L][p_exp[s] * 16 + lot];
}
inline void Unit::init(const Set *s, Stack *st_, int stack_, int ch_, uint64_t seed, int layers_) {
    c = s, st = st_, stack = stack_, ch = ch_, layers = layers_;
    rng.seed(seed * 1000003 + stack * 64 + ch);
    int nf = c->ne - c->pins;
    np = 2 * nf;
    end_part = (uint64_t)np * layers;
    // the order of the stream: G0 G1 D0 G2 D1 ... D(n-1). With seq = 0 every expert lies in flash as one piece
    uint32_t at = 0;
    for (int i = 0; i < np; i++) {
        int e = i == 0 ? 0 : i == np - 1 ? nf - 1 : i % 2 ? (i + 1) / 2 : i / 2 - 1, kind = i == 0 ? 0 : i == np - 1 ? 1 : i % 2 ? 0 : 1;
        p_exp.push_back(e), p_kind.push_back(kind), p_first.push_back(at);
        p_addr.push_back(c->seq ? at : e * (c->pages[0] + c->pages[1]) + (kind ? c->pages[0] : 0));
        at += c->pages[kind];
    }
    layer_str = at;
    straight = c->seq && !c->aside && (nl() == 4 || c->planes % 4 == 0);
    pend.assign(c->planes, 0.0), erased.assign(c->planes, 0.0), pcnt.assign(c->planes, 0);
    std::fill(avail, avail + 64, INF), std::memset(arrv, 0, 64), std::memset(level, 0, sizeof level), std::memset(x_ring, 0, sizeof x_ring);
    part.assign(256, Part());
    job_begun.assign(c->ne * 16, 0);
    act = c->t_act / (1 - c->t_ref / c->t_refi);
    if (np) part[0].lots = lots_of(0);
    if (c->pins) job_layer();
    if (np) { raise_limit(); for (int l = 0; l < nl(); l++) issue(l, 0); st_t = 0; } else st_t = INF;
}
inline void Unit::copy_here(int id, double t) { c_copy++; add_w({t + c->back, id, 16, 1}); }
