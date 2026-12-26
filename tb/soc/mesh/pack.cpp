// Words of W bits into beats of 7/8 W bits and back.   pack seed=1 cycles=200000
// Reference: a group is one row of eighths, eighth 0 of its first word first; beat j is the eighths 7 j to 7 j + 6 of this row (soc.md 6.2: 7 words in 8 beats).
#include "bench.h"
#include "Vtb_pack.h"
#ifndef W
#define W 256
#endif
#ifndef SB
#define SB 6
#endif
static constexpr int U = W / 8, BW = 7 * U;

int main(int argc, char **argv) {
    Opt o(argc, argv);
    const u64 seed = u64(o.i("seed", 1)), cycles = u64(o.i("cycles", 100000));
    Rnd r(seed);
    Faults f;
    VerilatedContext ctx;
    ctx.randSeed(int(seed) + 5); ctx.randReset(2);
    Vtb_pack top(&ctx);
    u64 now = 0, in = 0, out = 0, beats = 0, groups = 0, full_in = 0, full_cyc = 0;
    int errs = 0, longest = 0;
    auto tick = [&](int c) { top.clk = c; now += 500; ctx.time(now); top.eval(); };
    top.i_valid = 0; top.b_ready = 0; top.u_valid = 0; top.rst_n = 1; tick(0); tick(1); top.rst_n = 0; tick(0); tick(1); tick(0); top.rst_n = 1; tick(1);
    struct Beat { bool first; std::vector<u32> d; u32 s; };
    std::deque<Beat> pipe;                                              // empty places are beats without data
    std::deque<bool> there;
    std::deque<std::vector<u32>> row;                                   // words of the group that is on its way out
    std::vector<u64> group;                                             // numbers of the words in this group
    u64 serial = 0, head = 0;
    int j = 0, delay = 3, p_in = 100, p_out = 100, m = 0;
    std::deque<u64> taken;                                              // taken by the packer, not yet seen in a beat
    auto word_bit = [&](u64 n, int b) { return u32(Rnd::mix((seed << 32) + n + 0x632BE59BD9B4E019ull * u64(b / 32 + 1)) >> (b % 32)) & 1; };
    for (u64 c = 0; c < cycles + 200; c++) {
        const bool drain = c >= cycles;
        if (c % 200 == 0) {
            static const int P[] = {100, 100, 80, 50, 20, 3};
            p_in = P[r.below(6)]; p_out = P[r.below(6)];
            if (c % 2000 == 0) p_in = p_out = 100;
            while (there.size() > size_t(delay)) { if (there.back()) break; there.pop_back(); }
        }
        if (!top.i_valid) { top.i_valid = !drain && int(r.below(100)) < p_in; if (top.i_valid) { fill(lane(top.i_d), 0, W, (seed << 32) + serial); top.i_s = u32(Rnd::mix(serial)) & ((1 << SB) - 1); } }
        top.b_ready = drain || int(r.below(100)) < p_out;
        tick(0);
        const bool take = top.i_valid && top.i_ready, beat = top.b_valid && top.b_ready;
        if (!drain && c % 2000 >= 20 && c % 2000 < 200) { full_cyc++; full_in += take; }
        // the beat that leaves
        Beat b;
        if (beat) {
            beats++;
            b.first = top.b_first; b.s = top.b_s;
            for (int k = 0; k < BW; k += 32) b.d.push_back(u32(get(lane(top.b_d), k, std::min(32, BW - k))));
            if (b.first) { groups++; j = 0; m = 0; group.clear(); } else j++;
            longest = std::max(longest, j + 1);
            if (j > 7) f.add(now, "group longer than 8 beats", "");
            // which words does this beat need? eighths 7 j .. 7 j + 6
            for (int e = 7 * j; e < 7 * j + 7; e++) {
                const size_t w = size_t(e / 8);
                if (w >= group.size()) {
                    if (taken.empty()) break;                           // the end of the group: the rest of the beat is empty
                    if (e % 8 == 0) { group.push_back(taken.front()); taken.pop_front(); m++; }
                }
                for (int k = 0; k < U; k++) if (word_bit(group[w], e % 8 * U + k) != (b.d[size_t((e - 7 * j) * U + k) >> 5] >> ((e - 7 * j) * U + k) % 32 & 1)) {
                    f.add(now, "wrong beat", "beat " + std::to_string(j) + " eighth " + std::to_string(e - 7 * j)); e = 1 << 20; break;
                }
            }
        }
        // through the pipe
        if (beat) { pipe.push_back(b); there.push_back(true); } else there.push_back(false);
        top.u_valid = 0;
        if (there.size() > size_t(delay)) {
            if (there.front()) { const Beat &q = pipe.front(); top.u_valid = 1; top.u_first = q.first; top.u_s = q.s; for (int k = 0; k < BW; k += 32) put(lane(top.u_d), k, std::min(32, BW - k), q.d[size_t(k >> 5)]); pipe.pop_front(); }
            there.pop_front();
        }
        if (!top.u_valid) for (int k = 0; k < BW; k += 32) put(lane(top.u_d), k, std::min(32, BW - k), r.next());
        // the word that comes out again
        if (top.o_valid) {
            const int bad = differs(lane(top.o_d), 0, W, (seed << 32) + head);
            if (bad >= 0) f.add(now, "wrong word", "number " + std::to_string(head) + " bit " + std::to_string(bad));
            if (top.o_s != (u32(Rnd::mix(head)) & ((1 << SB) - 1))) f.add(now, "wrong side bits", "number " + std::to_string(head));
            head++; out++;
        }
        tick(1);
        if (take) { taken.push_back(serial++); in++; top.i_valid = 0; }
        if (stops != errs) { if (!errs) f.add(now, "assertion of the RTL", "see the line above"); errs = stops; }
        if (f.sum() > 10) break;
    }
    if (in != out && !f.sum()) f.add(now, "words lost", std::to_string(in) + " in, " + std::to_string(out) + " out");
    const double rate = full_cyc ? double(full_in) / double(full_cyc) : 0;
    if (!f.sum() && rate < 0.87) f.add(now, "too slow", std::to_string(rate));
    Json q;
    q.t("bench", "pack").n("seed", double(seed)).n("W", W).n("words", double(in)).n("beats", double(beats)).n("groups", double(groups)).n("longest_group", longest).n("words_per_cycle_full", rate).n("faults", double(f.sum())).n("asserts", errs)
        .t("first", f.first);
    q.end();
    top.final();
    return f.sum() ? 1 : 0;
}
