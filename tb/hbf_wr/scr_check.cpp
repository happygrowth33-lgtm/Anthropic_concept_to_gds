// Puts every one of the 2**24 inputs on hbf_scr and counts; called by scr_check.py.
//
// The pattern should be a constant XOR one fixed set of cells for each input bit that is 1. This is compared for every
// input. Where it holds, the patterns a and b differ in the cells in which pattern a ^ b differs from the constant, so
// one pass over all inputs says how far any two patterns are apart.
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>

#include "Vhbf_scr.h"

constexpr int WORDS = 8, CELLS = 512, BEAT = 6, PLANE = 8, PAGE = 10, KEY = BEAT + PLANE + PAGE;

struct Range {
    int lo = CELLS + 1, hi = -1;
    void add(int n) { lo = std::min(lo, n); hi = std::max(hi, n); }
};

static int ones(const uint64_t* x) {
    int n = 0;
    for (int i = 0; i < WORDS; i++) n += __builtin_popcountll(x[i]);
    return n;
}

static void add(uint64_t* x, const uint64_t* y) {
    for (int i = 0; i < WORDS; i++) x[i] ^= y[i];
}

int main() {
    static Vhbf_scr d;
    auto rtl = [](uint32_t key, uint64_t* x) {
        d.beat = key & ((1 << BEAT) - 1);
        d.plane = key >> BEAT & ((1 << PLANE) - 1);
        d.pg = key >> (BEAT + PLANE);
        d.eval();
        std::memcpy(x, d.pat.data(), CELLS / 8);
    };
    uint64_t zero[WORDS], cells[KEY][WORDS], want[WORDS], got[WORDS];
    rtl(0, zero);
    for (int b = 0; b < KEY; b++) {
        rtl(1u << b, cells[b]);
        add(cells[b], zero);
    }
    Range all, page, plane, beat, count;
    long wrong = 0;
    uint32_t key = 0;
    std::memcpy(want, zero, sizeof want);
    count.add(ones(zero));
    for (uint32_t i = 1; i < 1u << KEY; i++) {              // Gray code: one input bit changes at a time
        const int b = __builtin_ctz(i);
        key ^= 1u << b;
        add(want, cells[b]);
        rtl(key, got);
        wrong += std::memcmp(want, got, sizeof got) != 0;
        count.add(ones(got));
        add(got, zero);
        const int n = ones(got);
        all.add(n);
        if (!(key & ((1u << (BEAT + PLANE)) - 1))) page.add(n);
        if (!(key >> BEAT)) beat.add(n);
        if (!(key & ((1u << BEAT) - 1)) && !(key >> (BEAT + PLANE))) plane.add(n);
    }
    int run[CELLS] = {}, longest = 0;                       // the same data in all pages: equal cells one above the other
    uint64_t before[WORDS] = {};
    for (uint32_t p = 0; p < 1u << PAGE; p++) {
        rtl(p << (BEAT + PLANE), got);
        for (int j = 0; j < CELLS; j++) {
            const bool same = p && !((got[j >> 6] ^ before[j >> 6]) >> (j & 63) & 1);
            run[j] = same ? run[j] + 1 : 1;
            longest = std::max(longest, run[j]);
        }
        std::memcpy(before, got, sizeof got);
    }
    auto hex = [](const uint64_t* x) {
        for (int i = WORDS; i--;) std::printf("%016lx", (unsigned long)x[i]);
        std::printf("\n");
    };
    hex(zero);
    for (auto& c : cells) hex(c);
    std::printf("%ld %d %d %d %d %d %d %d %d %d %d %d\n", wrong, all.lo, all.hi, page.lo, page.hi, plane.lo, plane.hi, beat.lo, beat.hi,
                count.lo, count.hi, longest);
}
