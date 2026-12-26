// What the three benches share: random numbers, clocks whose phase moves, the content of a word, a list of faults, results as one line of JSON.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <map>
#include <string>
#include <vector>
#include <fcntl.h>
#include <unistd.h>
#include "verilated.h"

typedef uint64_t u64;
typedef int64_t i64;
typedef uint32_t u32;

struct Rnd {                                                            // splitmix64
    u64 s;
    explicit Rnd(u64 seed) : s(seed * 0x9E3779B97F4A7C15ull + 1) {}
    static u64 mix(u64 z) { z = (z ^ z >> 30) * 0xBF58476D1CE4E5B9ull; z = (z ^ z >> 27) * 0x94D049BB133111EBull; return z ^ z >> 31; }
    u64 next() { s += 0x9E3779B97F4A7C15ull; return mix(s); }
    u32 below(u32 n) { return u32((next() >> 32) * u64(n) >> 32); }
    int range(int a, int b) { return a + int(below(u32(b - a + 1))); }  // both ends belong to it
    bool one_in(u32 n) { return below(n) == 0; }
    bool chance(double p) { return double(next() >> 11) * 0x1p-53 < p; }
};

// ------------------------------------------------------------------------------------------------ options: name=value
struct Opt {
    std::map<std::string, std::string> v;
    Opt(int argc, char **argv) { for (int i = 1; i < argc; i++) if (const char *e = strchr(argv[i], '=')) v[std::string(argv[i], size_t(e - argv[i]))] = e + 1; }
    double num(const char *n, double d) const { auto i = v.find(n); return i == v.end() ? d : atof(i->second.c_str()); }
    i64 i(const char *n, i64 d) const { return i64(num(n, double(d))); }
    std::string str(const char *n, const char *d) const { auto i = v.find(n); return i == v.end() ? d : i->second; }
};

// ------------------------------------------------------------------------------------------------ a clock: same period for all, own phase, which moves slowly between lo and hi, and jitter on every edge
struct Clock {
    double period = 1000, phase = 0;                                    // ps
    double move = 0, goal = 0, lo = 0, hi = 0, rate = 0;                // place of the edges beside the even grid; rate: ps per cycle
    int jitter = 0, duty = 0;                                           // +- ps on every edge; +- ps on the length of the high part
    bool level = false, stopped = false, free = false;                  // free: a new goal as soon as one is reached
    i64 n = 0;
    u64 rise = 0, fall = 0;
    Rnd *r = nullptr;
    void plan() {                                                       // time of the next rising edge and of the falling one after it
        if (move < goal) { move += rate; if (move > goal) move = goal; } else if (move > goal) { move -= rate; if (move < goal) move = goal; }
        if (free && move == goal) goal = r->one_in(2) ? (r->one_in(2) ? lo : hi) : lo + (hi - lo) * r->chance(.5) * double(r->below(1000)) / 1000;
        const double t = phase + period * double(n) + move + (jitter ? r->range(-jitter, jitter) : 0);
        rise = u64(t + .5);
        fall = rise + u64(period / 2) + (duty ? r->range(-duty, duty) : 0);
        n++;
    }
    void start(Rnd &rnd, double from) { r = &rnd; n = 0; phase += from; move = goal = 0; plan(); }
    u64 next() const { return level ? fall : rise; }
    void turn() { level = !level; if (!level) plan(); }                 // call after the edge
};

// ------------------------------------------------------------------------------------------------ bits of wide ports, whatever type the simulator gives them
template <std::size_t N> inline u32 *lane(VlWide<N> &p) { return p.m_storage; }
inline u32 *lane(QData &p) { return reinterpret_cast<u32 *>(&p); }
inline u32 *lane(IData &p) { return &p; }
inline void put(u32 *w, int lsb, int n, u64 v) {
    for (int i = 0; i < n;) {
        const int k = (lsb + i) >> 5, s = (lsb + i) & 31, m = std::min(32 - s, n - i);
        const u32 mask = (m == 32 ? ~0u : (1u << m) - 1) << s;
        w[k] = (w[k] & ~mask) | (u32(v >> i) << s & mask);
        i += m;
    }
}
inline u64 get(const u32 *w, int lsb, int n) {
    u64 v = 0;
    for (int i = 0; i < n;) {
        const int k = (lsb + i) >> 5, s = (lsb + i) & 31, m = std::min(32 - s, n - i);
        v |= u64(w[k] >> s & (m == 32 ? ~0u : (1u << m) - 1)) << i;
        i += m;
    }
    return v;
}
inline void fill(u32 *w, int lsb, int n, u64 seed) {                    // n bits that all depend on seed
    for (int i = 0; i < n; i += 32) put(w, lsb + i, std::min(32, n - i), Rnd::mix(seed + 0x632BE59BD9B4E019ull * u64(i / 32 + 1)));
}
inline int differs(const u32 *w, int lsb, int n, u64 seed) {            // first bit that is not what fill would write, or -1
    for (int i = 0; i < n; i += 32) {
        const int m = std::min(32, n - i);
        const u32 want = u32(Rnd::mix(seed + 0x632BE59BD9B4E019ull * u64(i / 32 + 1))) & (m == 32 ? ~0u : (1u << m) - 1), is = u32(get(w, lsb + i, m));
        if (want != is) return i + __builtin_ctz(want ^ is);
    }
    return -1;
}

// ------------------------------------------------------------------------------------------------ faults and results
struct Faults {
    std::map<std::string, u64> count;
    std::string first;
    u64 first_t = 0;
    int show = 10;
    void add(u64 t, const std::string &kind, const std::string &text) {
        if (!count[kind]++) { if (first.empty()) { first = kind + ": " + text; first_t = t; } }
        if (show > 0) { show--; printf("%llu ps  %s: %s\n", (unsigned long long)t, kind.c_str(), text.c_str()); }
    }
    u64 sum() const { u64 n = 0; for (auto &c : count) n += c.second; return n; }
};
struct Json {
    std::string s = "{";
    void key(const char *k) { if (s.size() > 1) s += ", "; s += "\"" + std::string(k) + "\": "; }
    Json &n(const char *k, double v) { key(k); char b[40]; snprintf(b, sizeof b, v == double(i64(v)) ? "%.0f" : "%.6g", v); s += b; return *this; }
    Json &t(const char *k, const std::string &v) { key(k); s += "\"" + v + "\""; return *this; }
    void end(FILE *f = stdout) { fprintf(f, "RESULT %s}\n", s.c_str()); fflush(f); }
};
// An assertion of the RTL that fails must not end the process before the bench has said so: it is counted (built with VL_USER_STOP)
inline int stops = 0;
void vl_stop(const char *, int, const char *) VL_MT_UNSAFE { stops++; }
#ifdef FAULTS
extern "C" inline int planted_fault() { static const char *e = getenv("FAULT"); static const int n = e ? atoi(e) : 0; return n; }       // mutate.py: which fault is switched on
#endif
struct Mute {                                                           // many short runs that are meant to fail: nothing on the screen while it lives
    int keep;
    Mute() { fflush(stdout); keep = dup(1); int n = open("/dev/null", O_WRONLY); dup2(n, 1); close(n); }
    ~Mute() { fflush(stdout); dup2(keep, 1); close(keep); }
};
