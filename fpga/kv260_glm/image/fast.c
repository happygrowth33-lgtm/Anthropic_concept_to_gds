/* Inner loops of mkimage.py and ckimage.py. The plain versions are in pages.py and fp4.py; test_image.py compares them word by word.
   Little-endian machines only (x86-64, ARM64). Data bit i is the coefficient of x^(60+i), check bit j that of x^j (rtl/hbf_ecc/bch_code_pkg.sv). */
#include <stdint.h>
#include <string.h>
#include <math.h>
typedef uint64_t u64; typedef uint8_t u8; typedef int64_t i64;

static u64 T[8][256];                       /* byte b at place i of 64 bits: b(x) x^(8i+60) mod g */
static u64 beat_pat[64][8], col[24][8], con[8];

/* gen: g(x) with its x^60; cols: what each of the 24 bits {page of the block, plane, beat} adds to the pattern; c0: its constant */
void img_init(u64 gen, const u64 *cols, const u64 *c0) {
    const u64 m = (1ull << 60) - 1;
    u64 r = gen & m;                        /* x^60 mod g */
    u64 bit[64];
    for (int i = 0; i < 64; i++) { bit[i] = r; r = ((r << 1) & m) ^ ((r >> 59 & 1) ? gen & m : 0); }
    for (int i = 0; i < 8; i++) for (int b = 0; b < 256; b++) {
        u64 v = 0;
        for (int k = 0; k < 8; k++) if (b >> k & 1) v ^= bit[8 * i + k];
        T[i][b] = v;
    }
    memcpy(col, cols, sizeof col); memcpy(con, c0, sizeof con);
    for (int b = 0; b < 64; b++) for (int w = 0; w < 8; w++) {
        u64 v = con[w];
        for (int k = 0; k < 6; k++) if (b >> k & 1) v ^= col[k][w];
        beat_pat[b][w] = v;
    }
}

static inline u64 check(const u64 *d) {     /* ninth word of a stored word: 60 check bits, parity, three zeros */
    u64 r = 0, p = 0;
    for (int i = 7; i >= 0; i--) {
        u64 v = r << 4 ^ d[i];
        p ^= d[i];
        r = T[0][v & 255] ^ T[1][v >> 8 & 255] ^ T[2][v >> 16 & 255] ^ T[3][v >> 24 & 255]
          ^ T[4][v >> 32 & 255] ^ T[5][v >> 40 & 255] ^ T[6][v >> 48 & 255] ^ T[7][v >> 56];
    }
    p ^= r; p ^= p >> 32; p ^= p >> 16; p ^= p >> 8; p ^= p >> 4; p ^= p >> 2; p ^= p >> 1;
    return r | (p & 1) << 60;
}

static void page_pat(i64 page, int pl_lg, int blk_lg, u64 *pp) {
    u64 key = (u64)(page >> pl_lg & ((1 << blk_lg) - 1)) << 14 | (u64)(page & ((1 << pl_lg) - 1)) << 6;
    memset(pp, 0, 64);
    for (int k = 6; k < 24; k++) if (key >> k & 1) for (int w = 0; w < 8; w++) pp[w] ^= col[k][w];
}

/* n pages of 4,096 bytes -> n pages of 4,608; page: number of the first inside its window */
void img_encode(u8 *raw, const u8 *data, i64 n, i64 page, int pl_lg, int blk_lg) {
    u64 pp[8], w[9];
    for (i64 i = 0; i < n; i++) {
        page_pat(page + i, pl_lg, blk_lg, pp);
        for (int b = 0; b < 64; b++, raw += 72, data += 64) {
            memcpy(w, data, 64);
            for (int k = 0; k < 8; k++) w[k] ^= pp[k] ^ beat_pat[b][k];
            w[8] = check(w);
            memcpy(raw, w, 72);
        }
    }
}

/* the way back. Words that are no code words are not corrected here: their numbers (page * 64 + beat, from 0) go to bad. Returns how many there are. */
i64 img_decode(u8 *data, const u8 *raw, i64 n, i64 page, int pl_lg, int blk_lg, i64 *bad, i64 room) {
    u64 pp[8], w[9]; i64 found = 0;
    for (i64 i = 0; i < n; i++) {
        page_pat(page + i, pl_lg, blk_lg, pp);
        for (int b = 0; b < 64; b++, raw += 72, data += 64) {
            memcpy(w, raw, 72);
            if (w[8] != check(w)) { if (found < room) bad[found] = i * 64 + b; found++; }
            for (int k = 0; k < 8; k++) w[k] ^= pp[k] ^ beat_pat[b][k];
            memcpy(data, w, 64);
        }
    }
    return found;
}

/* One part of an expert for one channel, as soc_ref.py put_flash lays it. rows[32 g + 8 p + o]: row of the matrix for output o of lane p in group g;
   units of 128 inputs: a beat of 64 scales, 8 beats of codes. out: pages of the expert on this channel, first: lane page where the part begins. */
void img_lay(u8 *out, i64 first, const u8 *codes, const u8 *scales, i64 inputs, const int32_t *rows, i64 groups) {
    i64 units = inputs / 128;
    for (i64 g = 0; g < groups; g++) for (int p = 0; p < 4; p++) {
        const int32_t *r = rows + 32 * g + 8 * p;
        for (i64 u = 0; u < units; u++) for (int k = 0; k < 9; k++) {
            i64 beat = (g * units + u) * 9 + k;
            u8 *to = out + ((4 * (first + beat / 64) + p) * 64 + beat % 64) * 64;
            if (k == 0) { for (int o = 0; o < 8; o++) { const u8 *s = scales + (i64)r[o] * (inputs / 16) + 8 * u; for (int j = 0; j < 8; j++) to[8 * j + o] = s[j]; } }
            else for (int o = 0; o < 8; o++) memcpy(to + 8 * o, codes + (i64)r[o] * (inputs / 2) + 64 * u + 8 * (k - 1), 8);
        }
    }
}

/* fp4.quantise(): n groups of 16 doubles that are already in units of 2^-9. e4: the 127 values of E4M3 in the same units. Returns -1 for a number that is not finite. */
int img_quantise(u8 *codes, u8 *scales, const double *w, i64 n, const double *e4, i64 *over, i64 *lost, i64 *small) {
    static const double m2[8] = {0, 1, 3, 5, 7, 10, 14, 20};       /* sums of neighbours in 0 1 2 3 4 6 8 12 */
    double mid[126], cut = 6 * (e4[126] + (e4[126] - e4[125]) / 2);
    for (int i = 1; i < 126; i++) mid[i] = 3 * (e4[i] + e4[i + 1]);
    for (i64 g = 0; g < n; g++, w += 16, codes += 8) {
        double top = 0, border[8];
        for (int i = 0; i < 16; i++) { double a = fabs(w[i]); if (!(a <= 1e300)) return -1; if (a > top) top = a; }
        int lo = 1, hi = 126;               /* number of borders mid[1 ..] that are not above top, plus 1 */
        while (lo < hi) { int q = (lo + hi) / 2; if (mid[q] <= top) lo = q + 1; else hi = q; }
        for (int k = 1; k < 8; k++) border[k] = e4[lo] * m2[k] / 4;
        int any = 0;
        for (int i = 0; i < 16; i++) {
            double a = fabs(w[i]); int c = 0;
            for (int k = 1; k < 8; k++) c += (k & 1) ? a > border[k] : a >= border[k];
            any |= c;
            if (c && signbit(w[i])) c |= 8;
            if (i & 1) codes[i / 2] |= (u8)(c << 4); else codes[i / 2] = (u8)c;
        }
        scales[g] = (u8)lo;
        *over += top > cut; *lost += !any && top > 0; *small += any && top < 48 && 6 * e4[lo] != top;
    }
    return 0;
}
