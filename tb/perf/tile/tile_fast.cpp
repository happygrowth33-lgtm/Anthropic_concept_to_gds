// The rows of mac_tile_fp4_core for tile_fast.sv: exact sums as pe_row_fp4 defines them, results at the cycle in which the circuit has them.
#pragma GCC optimize("O3")
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include "svdpi.h"

namespace {
constexpr int OUT = 32, IN = 16, BEATS = 64, SLOTS = 256;       // outputs of the four lanes, inputs of a beat, beats that rows may still need, results on their way
struct Tile {
    uint64_t now;
    int      waiting;
    int16_t  w[BEATS][OUT][IN];                                 // twice the weights
    uint8_t  sig[BEATS][OUT], ex[BEATS][OUT];
    bool     first[BEATS], last[BEATS];
    int64_t  acc[32][OUT];
    bool     there[SLOTS];
    int64_t  res[SLOTS][OUT];
};
const int16_t TWICE[16] = {0, 1, 2, 3, 4, 6, 8, 12, 0, -1, -2, -3, -4, -6, -8, -12};       // E2M1
inline uint8_t sig(uint8_t c) { return (c >> 3 & 15 ? 8 : 0) | (c & 7); }                    // E4M3 without its sign
inline uint8_t ex(uint8_t c) { int e = c >> 3 & 15; return e ? e - 1 : 0; }
}

extern "C" void* tile_new() { return calloc(1, sizeof(Tile)); }
extern "C" void tile_clear(void* h) { if (h) { memset(h, 0, sizeof(Tile)); } }

extern "C" svBit tile_step(void* h, svBit push, svBit first, svBit last, const svBitVecVal* w, const svBitVecVal* s, const svBitVecVal* rows, const svBitVecVal* x, svBit* v, svBitVecVal* y) {
    Tile& t = *static_cast<Tile*>(h);
    const uint64_t now = t.now++;
    const int slot = now % SLOTS;
    *v = t.there[slot];
    if (t.there[slot]) {                                        // 32 x 58 bits, lane 0, output 0 at the bottom
        memset(y, 0, 58 * 4);
        for (int o = 0; o < OUT; o++) {
            const uint64_t a = uint64_t(t.res[slot][o]) & ((1ull << 58) - 1);
            const int at = 58 * o, i = at / 32, k = at % 32;
            const unsigned __int128 b = (unsigned __int128)a << k;
            y[i] |= uint32_t(b);
            y[i + 1] |= uint32_t(b >> 32);
            if (k + 58 > 64) y[i + 2] |= uint32_t(b >> 64);
        }
        t.there[slot] = false;
        t.waiting--;
    }
    for (uint32_t m = rows[0]; m; m &= m - 1) {
        const int r = __builtin_ctz(m), b = (now - 1 - r) % BEATS;
        const int at = 72 * r, i = at / 32, k = at % 32;        // {scale, 16 codes}; k is 0, 8, 16 or 24
        const unsigned __int128 raw = ((unsigned __int128)x[i] | (unsigned __int128)x[i + 1] << 32 | (unsigned __int128)x[i + 2] << 64) >> k
                                    | (k > 24 ? (unsigned __int128)x[i + 3] << (96 - k) : 0);
        const uint64_t codes = uint64_t(raw);
        const uint8_t sx = uint8_t(raw >> 64);
        int16_t xs[IN];
        for (int j = 0; j < IN; j++) xs[j] = TWICE[codes >> 4 * j & 15];
        const int64_t mx = sig(sx), ea = ex(sx);
        int64_t* acc = t.acc[r];
        int32_t dot[OUT];
        for (int o = 0; o < OUT; o++) {
            int32_t d = 0;
            for (int j = 0; j < IN; j++) d += int32_t(t.w[b][o][j]) * xs[j];
            dot[o] = d;
        }
        if (t.first[b]) memset(acc, 0, sizeof t.acc[r]);
        for (int o = 0; o < OUT; o++) acc[o] += int64_t(uint64_t(int64_t(dot[o]) * int64_t(t.sig[b][o]) * mx) << (t.ex[b][o] + ea));
        if (t.last[b]) {
            const int to = (now - 1 - r + 9 + 2 * r) % SLOTS;
            if (t.there[to]) { fprintf(stderr, "tile_fast: two results meet\n"); abort(); }
            t.there[to] = true;
            t.waiting++;
            memcpy(t.res[to], acc, sizeof t.res[to]);
        }
    }
    if (push) {
        const int b = now % BEATS;
        const uint8_t *wb = reinterpret_cast<const uint8_t*>(w), *sb = reinterpret_cast<const uint8_t*>(s);
        for (int o = 0; o < OUT; o++) {                         // lane o / 8, its output o % 8: 16 codes, one byte of scale
            for (int j = 0; j < IN; j++) t.w[b][o][j] = TWICE[wb[8 * o + j / 2] >> 4 * (j % 2) & 15];
            t.sig[b][o] = sig(sb[o]);
            t.ex[b][o] = ex(sb[o]);
        }
        t.first[b] = first;
        t.last[b] = last;
    }
    return t.waiting != 0;
}
