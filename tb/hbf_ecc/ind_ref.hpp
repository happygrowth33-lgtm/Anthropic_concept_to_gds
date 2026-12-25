// ind_ref.hpp: second reference model of the base-die code, for ind_bench.cpp.
//
// Built from the definition of the code (brief: BCH over GF(2^10), x^10 + x^3 + 1, roots
// a^1, a^3 .. a^11, 512 data bits, parity cell, three marker cells); shares no code or table with
// bch_ref.py, gen_gf.py or the RTL and uses other methods than they do:
//   generator  minimal polynomials found by trying all binary polynomials in order of degree
//   encoder    remainder of every power of x, built by shifting, then 256-entry byte tables
//   decoder    extended Euclid (Sugiyama) for the locator, every position tried, and the answer
//              is then held against the definition: a code word of even weight at most six cells
//              away. Minimum distance 14 makes it unique, so there is nothing to choose.
// The Berlekamp-Massey run in here only names the path a word takes through the algorithm
// (which discrepancies are zero), so that a test can ask for the rare ones.
#pragma once
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <utility>

namespace ind {

constexpr int M = 10, Q = 1023, T = 6, K = 512, N = 572, NP = 573, CELLS = 576;
constexpr unsigned PRIM = (1u << 10) | (1u << 3) | 1u;

inline void need(bool ok, const char *what) {
    if (!ok) {
        std::printf("reference broken: %s\n", what);
        std::exit(2);
    }
}

struct Word {                                   // bit n = cell c[n]
    uint64_t w[9] = {};
    bool get(int n) const { return w[n / 64] >> (n % 64) & 1; }
    void flip(int n) { w[n / 64] ^= uint64_t(1) << (n % 64); }
    Word operator^(const Word &o) const {
        Word r;
        for (int i = 0; i < 9; i++) r.w[i] = w[i] ^ o.w[i];
        return r;
    }
    bool same(const Word &o, int first, int count) const {
        for (int n = first; n < first + count; n++)
            if (get(n) != o.get(n)) return false;
        return true;
    }
    bool same_data(const Word &o) const {
        for (int i = 0; i < 8; i++)
            if (w[i] != o.w[i]) return false;
        return true;
    }
    int ones_upto(int n) const {                // ones in c[n-1:0]
        int s = 0;
        for (int i = 0; i < n / 64; i++) s += __builtin_popcountll(w[i]);
        if (n % 64) s += __builtin_popcountll(w[n / 64] & ((uint64_t(1) << (n % 64)) - 1));
        return s;
    }
};

inline Word all_ones() {
    Word r;
    for (auto &x : r.w) x = ~uint64_t(0);
    return r;
}

enum Kind { OK = 0, UECC = 1, ERASED = 2 };
struct Answer {
    Kind kind = OK;
    int n = 0;                                  // corrected cells of c[572:0]
    Word data;                                  // corrected word; as read when erased
};

class Ref {
  public:
    uint16_t ex[2 * Q], lg[Q + 1];
    uint64_t g = 1;                             // generator polynomial, bit i = coefficient of x^i
    uint64_t rem_cell[N];                       // x^(position of the cell) mod g

    static unsigned mul_slow(unsigned a, unsigned b) {
        unsigned p = 0;
        for (int i = 0; i < M; i++)
            if (b >> i & 1) p ^= a << i;
        for (int k = 2 * M - 2; k >= M; k--)
            if (p >> k & 1) p ^= PRIM << (k - M);
        return p;
    }
    unsigned mul(unsigned a, unsigned b) const { return a && b ? ex[lg[a] + lg[b]] : 0; }
    unsigned inv(unsigned a) const { return ex[(Q - lg[a]) % Q]; }
    // position (power of x) of a cell of c[571:0]
    static int pos_of(int cell) { return cell < K ? cell + 60 : cell - K; }
    static int cell_of(int pos) { return pos < 60 ? K + pos : pos - 60; }

    Ref() {
        unsigned v = 1;
        for (int e = 0; e < Q; e++) {
            need(e == 0 || v != 1, "x does not have order 1023");
            ex[e] = ex[e + Q] = uint16_t(v);
            lg[v] = uint16_t(e);
            v = mul_slow(v, 2);
        }
        need(v == 1, "x^1023 is not 1");
        for (int j = 1; j < 2 * T; j += 2) {
            uint64_t m = 0;
            for (uint64_t p = 2; !m; p++)       // least degree first
                if (value(p, ex[j]) == 0) m = p;
            if (mod(g, m)) g = clmul(g, m);     // m is irreducible: this is the least common multiple
        }
        need(degree(g) == 60, "degree of the generator");
        uint64_t r = 1, power[N];
        for (int p = 0; p < N; p++) {
            power[p] = r;
            r <<= 1;
            if (r >> 60 & 1) r ^= g;
        }
        for (int c = 0; c < N; c++) rem_cell[c] = power[pos_of(c)];
        for (int b = 0; b < 72; b++)
            for (int x = 0; x < 256; x++) {
                uint64_t s = 0;
                for (int i = 0; i < 8; i++)
                    if ((x >> i & 1) && 8 * b + i < N) s ^= rem_cell[8 * b + i];
                rem_byte[b][x] = s;
            }
        for (int h = 0; h < T; h++)
            for (int b = 0; b < 8; b++)
                for (int x = 0; x < 256; x++) {
                    unsigned s = 0;
                    for (int i = 0; i < 8; i++)
                        if (x >> i & 1) s ^= ex[(2 * h + 1) * (8 * b + i) % Q];
                    syn_byte[h][b][x] = uint16_t(s);
                }
        invert_syndromes();
    }

    // c[571:0] as a polynomial, modulo g; zero for a code word
    uint64_t remainder(const Word &c) const {
        uint64_t s = 0;
        for (int b = 0; b < 72; b++) s ^= rem_byte[b][c.w[b / 8] >> (8 * (b % 8)) & 255];
        return s;
    }

    Word encode(const Word &d) const {
        Word c;
        for (int i = 0; i < 8; i++) c.w[i] = d.w[i];
        c.w[8] = remainder(c);                  // cells 571:512, x^59 .. x^0
        if (c.ones_upto(N) & 1) c.flip(N);
        return c;
    }

    // S1 .. S12 into s[0..11]
    void syndromes(uint64_t rem, uint16_t *s) const {
        for (int h = 0; h < T; h++) {
            unsigned v = 0;
            for (int b = 0; b < 8; b++) v ^= syn_byte[h][b][rem >> (8 * b) & 255];
            s[2 * h] = uint16_t(v);
        }
        for (int j = 2; j <= 2 * T; j += 2) s[j - 1] = uint16_t(mul(s[j / 2 - 1], s[j / 2 - 1]));
    }

    static bool rule_erased(const Word &c) {
        return c.get(573) + c.get(574) + c.get(575) >= 2 && N - c.ones_upto(N) <= 8;
    }

    Answer decode(const Word &c) const {
        Answer a;
        a.data = c;
        if (rule_erased(c)) {
            a.kind = ERASED;
            return a;
        }
        uint64_t rem = remainder(c);
        int cells[T], n = 0;
        if (rem) {
            uint16_t s[2 * T], lam[2 * T + 2];
            syndromes(rem, s);
            int deg = locator(s, lam);
            uint64_t left = rem;
            if (deg > 0 && splits(lam, deg))
                for (int p = 0; p < N; p++) {
                    unsigned v = lam[0];
                    for (int i = 1; i <= deg; i++)
                        if (lam[i]) v ^= ex[(lg[lam[i]] + (Q - p) * i) % Q];
                    if (v == 0) {
                        need(n < T, "more roots than the degree");
                        cells[n++] = cell_of(p);
                        left ^= rem_cell[cell_of(p)];
                    }
                }
            if (left) {                         // what is left is no code word: none within six cells
                a.kind = UECC;
                return a;
            }
        }
        Word fixed = c;
        for (int i = 0; i < n; i++) fixed.flip(cells[i]);
        if (fixed.ones_upto(NP) & 1) {
            fixed.flip(N);
            n++;
        }
        if (n > T) {
            a.kind = UECC;
            return a;
        }
        a.n = n;
        a.data = fixed;
        return a;
    }

    // Path through the binary Berlekamp-Massey algorithm: bit s = discrepancy of step s (S_(2s+1))
    // is not zero; len = register length at the end.
    unsigned path(uint64_t rem, int *len) const {
        uint16_t s[2 * T];
        syndromes(rem, s);
        return walk(s, len, nullptr);
    }
    // The other way round: check cells (c[571:512]) whose syndromes give the discrepancies want[0..5]
    uint64_t check_cells_for(const unsigned *want) const {
        uint16_t s[2 * T];
        int len;
        walk(s, &len, want);
        uint64_t rem = 0;                       // the map from remainder to odd syndromes is linear, one to one
        for (int h = 0; h < T; h++)
            for (int b = 0; b < M; b++)
                if (s[2 * h] >> b & 1) rem ^= from_syn[M * h + b];
        return rem;
    }
    unsigned walk(uint16_t *s, int *len, const unsigned *want) const {
        unsigned C[2 * T + 2] = {1}, B[2 * T + 2] = {1}, b = 1, mask = 0;
        int L = 0, m = 1;
        for (int n = 0; n < 2 * T; n++) {
            if (want) s[n] = n % 2 ? uint16_t(mul(s[n / 2], s[n / 2])) : 0;
            unsigned d = s[n];
            for (int i = 1; i <= L; i++) d ^= mul(C[i], s[n - i]);
            if (want && n % 2 == 0) {
                s[n] = uint16_t(d ^ want[n / 2]);
                d = want[n / 2];
            }
            if (!d) {
                m++;
                continue;
            }
            need(n % 2 == 0, "even step with a discrepancy");
            mask |= 1u << (n / 2);
            unsigned old[2 * T + 2], f = mul(d, inv(b));
            for (int i = 0; i < 2 * T + 2; i++) old[i] = C[i];
            for (int i = 0; i + m < 2 * T + 2; i++) C[i + m] ^= mul(f, B[i]);
            if (2 * L <= n) {
                L = n + 1 - L;
                for (int i = 0; i < 2 * T + 2; i++) B[i] = old[i];
                b = d;
                m = 1;
            } else {
                m++;
            }
        }
        *len = L;
        return mask;
    }

  private:
    uint64_t rem_byte[72][256];
    uint16_t syn_byte[T][8][256];
    uint64_t from_syn[60];                      // remainder whose only syndrome bit is number i (S1, S3 .. S11)

    void invert_syndromes() {                   // Gauss-Jordan over GF(2)
        uint64_t row[60], out[60];
        for (int i = 0; i < 60; i++) {
            uint16_t s[2 * T];
            syndromes(uint64_t(1) << i, s);
            row[i] = 0;
            for (int h = 0; h < T; h++) row[i] |= uint64_t(s[2 * h]) << (M * h);
            out[i] = uint64_t(1) << i;
        }
        for (int c = 0; c < 60; c++) {
            int p = c;
            while (p < 60 && !(row[p] >> c & 1)) p++;
            need(p < 60, "syndromes do not tell all remainders apart");
            std::swap(row[c], row[p]);
            std::swap(out[c], out[p]);
            for (int i = 0; i < 60; i++)
                if (i != c && (row[i] >> c & 1)) row[i] ^= row[c], out[i] ^= out[c];
        }
        for (int c = 0; c < 60; c++) from_syn[c] = out[c];
    }

    static int degree(uint64_t p) { return p ? 63 - __builtin_clzll(p) : -1; }
    static uint64_t clmul(uint64_t a, uint64_t b) {
        uint64_t r = 0;
        for (; b; b >>= 1, a <<= 1)
            if (b & 1) r ^= a;
        return r;
    }
    static uint64_t mod(uint64_t a, uint64_t m) {
        while (degree(a) >= degree(m)) a ^= m << (degree(a) - degree(m));
        return a;
    }
    static unsigned value(uint64_t p, unsigned x) {     // Horner
        unsigned r = 0;
        for (int i = degree(p); i >= 0; i--) r = mul_slow(r, x) ^ unsigned(p >> i & 1);
        return r;
    }

    // Does lam have deg different roots in the field? Then it divides x^1024 - x. Most locators of
    // uncorrectable words do not, which saves the search over the positions.
    bool splits(const uint16_t *lam, int deg) const {
        unsigned m[T], sq[T][T] = {}, r[T] = {}, first[T] = {}, iv = inv(lam[deg]);
        for (int i = 0; i < deg; i++) m[i] = mul(lam[i], iv);
        auto times_x = [&](unsigned *a) {
            unsigned top = a[deg - 1];
            for (int i = deg - 1; i > 0; i--) a[i] = a[i - 1] ^ mul(top, m[i]);
            a[0] = mul(top, m[0]);
        };
        unsigned x[T] = {1};
        for (int i = 0; i < deg; i++) {         // sq[i] = x^(2i) mod lam
            for (int k = 0; k < deg; k++) sq[i][k] = x[k];
            times_x(x);
            if (i == 0)
                for (int k = 0; k < deg; k++) first[k] = r[k] = x[k];
            times_x(x);
        }
        for (int n = 0; n < M; n++) {           // squaring is linear
            unsigned q[T] = {};
            for (int i = 0; i < deg; i++) {
                unsigned a = mul(r[i], r[i]);
                for (int k = 0; k < deg; k++) q[k] ^= mul(a, sq[i][k]);
            }
            for (int k = 0; k < deg; k++) r[k] = q[k];
        }
        for (int k = 0; k < deg; k++)
            if (r[k] != first[k]) return false;
        return true;
    }

    // Key equation: remainders of x^12 and S(x) until the degree falls below six. Returns the
    // degree of the locator, 0 when there is none.
    int locator(const uint16_t *s, uint16_t *lam) const {
        constexpr int Z = 2 * T + 2;
        uint16_t r[4][Z] = {}, *a = r[0], *b = r[1], *u = r[2], *v = r[3];
        auto deg = [](const uint16_t *p) {
            int d = Z - 1;
            while (d >= 0 && !p[d]) d--;
            return d;
        };
        a[2 * T] = 1;
        for (int i = 0; i < 2 * T; i++) b[i] = s[i];
        v[0] = 1;
        while (deg(b) >= T) {
            unsigned iv = inv(b[deg(b)]);
            int db = deg(b);
            for (int da = deg(a); da >= db; da = deg(a)) {
                unsigned f = mul(a[da], iv);
                int sh = da - db;
                for (int i = 0; i <= db; i++) a[i + sh] ^= uint16_t(mul(f, b[i]));
                for (int i = 0; i + sh < Z; i++) u[i + sh] ^= uint16_t(mul(f, v[i]));
            }
            std::swap(a, b);
            std::swap(u, v);
        }
        if (!v[0]) return 0;
        for (int i = 0; i < Z; i++) lam[i] = v[i];
        return deg(v);
    }
};

// xoshiro256**, seeded with splitmix64
class Rng {
    uint64_t s[4];
    static uint64_t rotl(uint64_t x, int k) { return x << k | x >> (64 - k); }

  public:
    explicit Rng(uint64_t seed) {
        for (auto &x : s) {
            uint64_t z = seed += 0x9e3779b97f4a7c15ull;
            z = (z ^ z >> 30) * 0xbf58476d1ce4e5b9ull;
            z = (z ^ z >> 27) * 0x94d049bb133111ebull;
            x = z ^ z >> 31;
        }
    }
    uint64_t next() {
        uint64_t r = rotl(s[1] * 5, 7) * 9, t = s[1] << 17;
        s[2] ^= s[0];
        s[3] ^= s[1];
        s[1] ^= s[2];
        s[0] ^= s[3];
        s[2] ^= t;
        s[3] = rotl(s[3], 45);
        return r;
    }
    int below(int n) { return int((unsigned __int128)(next()) * unsigned(n) >> 64); }
    bool chance(double p) { return double(next() >> 11) * 0x1p-53 < p; }
    Word data() {
        Word d;
        for (int i = 0; i < 8; i++) d.w[i] = next();
        return d;
    }
};

}  // namespace ind
