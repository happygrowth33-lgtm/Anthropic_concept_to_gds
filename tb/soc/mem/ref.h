// Reference of the memory node, written from docs/design/soc.md 5.2 to 6.4 and records.py, not from the RTL.
//   Conv      4-bit numbers x scale -> E4M3, with whole numbers
//   Memory    bytes of one port, in quarters of 64 bytes, with every version: when it was sent, when its ACK left the port
//   Field     one field of a REQ packet: what has to come back, to whom, in which order
//   Checker   looks at every word that leaves the port
#pragma once
#include <algorithm>
#include <array>
#include <memory>
#include <unordered_map>
#include "../mesh/bench.h"
#include "rec.h"                                                        // positions of the fields, made by run.py from soc_rec_pkg.sv

#ifndef MD
#define MD 2048                                                         // bits of a word of the memory plane
#endif
static constexpr int WB = MD / 8, QB = WB / 4;                          // bytes of a word, of a quarter
static constexpr int SDATA = 512, SX = 64;                              // second plane: data, extra
static constexpr int HM = HDR_PLACE_LSB + HDR_PLACE_W, HS = HDR_KIND_LSB + HDR_KIND_W;
static constexpr int MW = HM + MD, SW = HS + SX + SDATA;
static constexpr int MWW = (MW + 31) / 32 + 1, SWW = (SW + 31) / 32 + 1;
static constexpr u64 NEVER = ~0ull;
typedef uint8_t u8;

// ------------------------------------------------------------------------------------------------ conversion (6.3)
struct Conv {
    // E4M3 codes 0 .. 126 as whole numbers of 2^-9: 0 .. 7 are the small ones without a hidden one
    static i64 e4m3(int c) { return c < 8 ? c : i64(8 + (c & 7)) << ((c >> 3) - 1); }
    // nearest code of num x 2^exp (num >= 0): ties go to the even code, nothing above 448
    static int nearest(i64 num, int exp) {
        if (!num) return 0;
        if (exp > 20) return 126;                                       // num is at least 1, so far above 448
        if (exp < -40) return 0;                                        // num is at most 12, so far below half of the smallest
        const __int128 v = __int128(num) << (exp + 40);                 // in units of 2^-40
        int c = 0;
        while (c < 126 && (__int128(e4m3(c + 1)) << 31) <= v) c++;      // largest code that is not above v
        if (c == 126) return 126;
        const __int128 mid2 = __int128(e4m3(c) + e4m3(c + 1)) << 31;    // twice the middle between c and the next one
        if (2 * v > mid2 || (2 * v == mid2 && (c & 1))) c++;
        return c;
    }
    u8 tab[3][256][16];
    Conv() {
        static const int half[8] = {0, 1, 2, 3, 4, 6, 8, 12};           // 2 x {0 .5 1 1.5 2 3 4 6}
        for (int s = 0; s < 256; s++)
            for (int k = 0; k < 16; k++) {
                // conv 1: the scale is an E4M3 number, its sign has no meaning, 0x7F counts as 480
                const int m = s & 127;
                const int a = nearest(half[k & 7] * (m < 8 ? m : (8 + (m & 7))), (m < 8 ? 0 : (m >> 3) - 1) - 9 - 1);
                const int b = nearest(half[k & 7], s - 127 - 1);        // conv 2: 2^(s - 127)
                tab[0][s][k] = 0;
                tab[1][s][k] = u8(a ? a | (k & 8) << 4 : 0);
                tab[2][s][k] = u8(b ? b | (k & 8) << 4 : 0);
            }
    }
};
inline const Conv CONV;

// ------------------------------------------------------------------------------------------------ contents of a cell nobody has written: the HBM4 model says how (hbm4_pkg: word_key, init_cell)
inline u32 word_key(u32 a) {
    const u32 chunk = a / 64, sid = chunk % 3, rest = chunk / 3;
    return sid << 23 | (a % 2) << 22 | (rest % 8) << 19 | (rest / 8) << 5 | a % 64 / 2;
}
inline void blank(u32 a, u8 *d) {                                      // every pseudo-channel of tb_mem.sv has the number 0, so all have the same contents at first
    const u32 key = word_key(a);
    for (int pc = 0; pc < WB / 32; pc++) {
        u32 x = key * 0x9E3779B1u;
        x = (x ^ (x >> 15)) * 0x2545F491u;
        for (int i = 0; i < 8; i++) { const u32 v = (x ^ (x >> 13)) + u32(i) * 0x6C078965u; memcpy(d + 32 * pc + 4 * i, &v, 4); }
    }
}
static constexpr u32 PORT_WORDS = 3 * 8 * 12288 * 64;                   // stack IDs x banks x rows x words of a row

// ------------------------------------------------------------------------------------------------ memory with versions
struct Ver { u64 sent = 0, ack = 0; u8 d[QB]; };                        // ack = NEVER: on its way
struct Quarter { u32 base = 0; std::deque<Ver> v; };                    // v[0] is version number `base`
struct MWord { Quarter q[4]; int reads = 0; };
struct Memory {
    std::unordered_map<u32, MWord> m;
    MWord &at(u32 a) {
        auto [i, fresh] = m.try_emplace(a);
        if (fresh) {
            u8 d[WB];
            blank(a, d);
            for (int q = 0; q < 4; q++) { i->second.q[q].v.emplace_back(); memcpy(i->second.q[q].v[0].d, d + q * QB, QB); }
        }
        return i->second;
    }
    void tidy(MWord &w, u64 t) { if (!w.reads) for (auto &q : w.q) for (u32 k = q.v.size() > 3 ? first(q, t) : 0; k; k--) { q.v.pop_front(); q.base++; } }
    u32 write(u32 a, int q, const u8 *d, u64 t) {                       // -> number of the version
        MWord &w = at(a);
        tidy(w, t);
        Ver x;
        x.sent = t; x.ack = NEVER;
        memcpy(x.d, d, QB);
        w.q[q].v.push_back(x);
        return w.q[q].base + u32(w.q[q].v.size()) - 1;
    }
    Ver &ver(u32 a, int q, u32 n) { Quarter &k = at(a).q[q]; return k.v[n - k.base]; }
    // Oldest version that a read asked for at time t may still show. A version is out of date as soon as one that was sent after its ACK is certainly stored;
    // two writes that were under way at the same time may be stored in any order, so then both stay possible
    static u32 first(const Quarter &k, u64 t) {
        u64 sent = 0;
        for (const Ver &v : k.v) if (v.ack < t) sent = std::max(sent, v.sent);
        u32 i = 0;
        while (k.v[i].ack < sent) i++;
        return i;
    }
    u32 oldest(u32 a, int q, u64 t) { Quarter &k = at(a).q[q]; return k.base + first(k, t); }
    const u8 *last(u32 a, int q) { return at(a).q[q].v.back().d; }
};

// ------------------------------------------------------------------------------------------------ a field and its answer
enum { R_BLK = 0, R_OPR = 1, R_VEC = 2, R_HRD = 3 };
struct Field {
    int asker = 0, rkind = 0, conv = 0, members = 0, gidx = 0;
    u32 word = 0, words = 0, place = 0, xm = 0, ym = 0;
    bool far = false;
    u64 born = 0, came = 0, first = 0;                                  // left the asker's list, reached the port, first word of the answer
    int next = 0;                                                       // answer words seen
    std::vector<int> who;                                               // askers whose field has reached the port (a group: up to `members`)
    std::vector<std::array<u32, 4>> old;                                // per word of the block that counts: oldest version allowed
    int total() const { return int(words) * (rkind == R_HRD ? 4 : conv ? 2 : 1); }
    // addr of answer word i: every part of the address stays in its own bits; VEC counts in all 17 bits (decision D14)
    u32 addr(int i) const {
        auto part = [&](int lsb, int w, u32 add) { const u32 m = ((1u << w) - 1) << lsb; return (place & ~m) | ((place + (add << lsb)) & m); };
        switch (rkind) {
        case R_BLK: return part(A_BLK_WORD_LSB, A_BLK_WORD_W, u32(i));
        case R_VEC: return (place + u32(i)) & 0x1FFFF;
        case R_HRD: return part(A_HRD_QUARTER_LSB, A_HRD_QUARTER_W + A_HRD_WORD_W, u32(i));
        default: {
            const int lay = place >> A_OPR_LAY_LSB & 3;
            return lay == 2 ? part(A_OPR_WORD_LSB, A_OPR_WORD_W, u32(4 * i)) : part(A_OPR_ROW_LSB, A_OPR_ROW_W, u32((lay ? 2 : 4) * i));
        }
        }
    }
};
typedef std::shared_ptr<Field> FieldP;

// words of the block that a field needs: those asked for and, with conv, the ones with the scales
inline std::vector<u32> needs(const Field &f) {
    std::vector<u32> n;
    const u32 b = f.word & ~15u;
    if (f.conv) n.push_back(b);
    if (f.conv == 1) n.push_back(b + 1);
    for (u32 i = 0; i < f.words; i++) n.push_back(f.word + i);
    return n;
}

// "" if the answer word i of field f, bytes d, can be right; else what is wrong. Second plane: d has a quarter
inline std::string judge(Memory &mem, const Field &f, int i, const u8 *d) {
    char s[200];
    const int nx = f.conv == 1 ? 2 : f.conv ? 1 : 0;                    // scale words in front of `old`
    if (f.conv == 0) {
        const int w = f.rkind == R_HRD ? i / 4 : i;
        for (int q = f.rkind == R_HRD ? i % 4 : 0; q < (f.rkind == R_HRD ? i % 4 + 1 : 4); q++) {
            Quarter &k = mem.at(f.word + u32(w)).q[q];
            const u8 *x = f.rkind == R_HRD ? d : d + q * QB;
            const u32 lo = f.old[size_t(w + nx)][size_t(q)] - k.base;
            bool ok = false;
            for (size_t v = lo; v < k.v.size() && !ok; v++) ok = !memcmp(k.v[v].d, x, size_t(QB));
            if (ok) continue;
            for (size_t v = 0; v < lo; v++) if (!memcmp(k.v[v].d, x, size_t(QB))) {
                snprintf(s, sizeof s, "stale: word %u quarter %d has version %u, but the ACK of version %u left %.1f cycles before the field came", f.word + u32(w), q, k.base + u32(v), k.base + lo, double(f.came - k.v[lo].ack) / 1000);
                return s;
            }
            snprintf(s, sizeof s, "data: word %u quarter %d is none of the versions %u to %u", f.word + u32(w), q, k.base + lo, k.base + u32(k.v.size()) - 1);
            return s;
        }
        return "";
    }
    // 512 numbers of a code word in two answers; 64 numbers belong to 32 bytes of codes and to 4 (conv 1) or 2 (conv 2) scales
    const int w = i / 2, half = i % 2;
    const u32 code = f.word + u32(w), base = f.word & ~15u;
    for (int g = 0; g < 4; g++) {
        const u32 n0 = u32(half * 256 + g * 64);                        // first number in the code word
        const u32 all = 512 * (code - base - (f.conv == 1 ? 2 : 1)) + n0, sb = all / (f.conv == 1 ? 16 : 32);      // number in the block, byte of its scale
        Quarter &cq = mem.at(code).q[n0 / 128], &sq = mem.at(base + sb / 256).q[sb % 256 / 64];
        const u32 clo = f.old[size_t(w + nx)][n0 / 128] - cq.base, slo = f.old[sb / 256][sb % 256 / 64] - sq.base;
        auto fits = [&](size_t a, size_t b) {
            for (u32 n = 0; n < 64; n++) {
                const u32 nib = cq.v[a].d[(n0 % 128 + n) / 2] >> (4 * (n & 1)) & 15, sc = sq.v[b].d[sb % 64 + n / (f.conv == 1 ? 16 : 32)];
                if (CONV.tab[f.conv][sc][nib] != d[g * 64 + int(n)]) return int(n);
            }
            return -1;
        };
        bool ok = false;
        for (size_t a = clo; a < cq.v.size() && !ok; a++) for (size_t b = slo; b < sq.v.size() && !ok; b++) ok = fits(a, b) < 0;
        if (ok) continue;
        for (size_t a = 0; a < cq.v.size(); a++) for (size_t b = 0; b < sq.v.size(); b++) if (fits(a, b) < 0) {
            snprintf(s, sizeof s, "stale: conv %d word %u numbers %u.. come from codes of version %u (allowed from %u) and scales of version %u (from %u)", f.conv, code, n0, cq.base + u32(a), cq.base + clo, sq.base + u32(b), sq.base + slo);
            return s;
        }
        const int n = fits(cq.v.size() - 1, sq.v.size() - 1);
        const u32 nib = cq.v.back().d[(n0 % 128 + u32(n)) / 2] >> (4 * (n & 1)) & 15, sc = sq.v.back().d[sb % 64 + u32(n) / (f.conv == 1 ? 16 : 32)];
        snprintf(s, sizeof s, "conversion: conv %d word %u number %u: scale %02X code %X gives %02X, wanted %02X", f.conv, code, n0 + u32(n), sc, nib, d[g * 64 + n], CONV.tab[f.conv][sc][nib]);
        return s;
    }
    return "";
}
