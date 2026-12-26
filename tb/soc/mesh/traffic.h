// Random words that the network may be asked to carry (soc.md 5.2 to 5.5), for a mesh of any size.
//   memory plane: writes (HWR) from anybody to one memory port, here or on the other die; everything else to any set of columns and rows that has wires along it
//   second plane: any kind to any set of columns and rows, also with the nodes at x = 0, here or on the other die
#pragma once
#include "bench.h"
#include "ref_route.h"

struct Pkt { int plane = 0, sx = 0, sy = 0, kind = 0; u32 xm = 0, ym = 0; bool far = false; };

struct Traffic {
    Geo g;
    int far_pc = 20, group_pc = 50, hwr_pc = 50;                        // per cent
    bool row6 = false;                                                  // forbidden: writes to the row of the bridge, which has no memory ports
    bool bare(int y) const { return (y == 0 || y == g.yl) && y != g.mid && y != g.tn && y != g.ts; }   // rows of far ports: no wires along them in the memory plane
    u32 some(Rnd &r, u32 from) const {                                  // a set that is not empty: one, a few, a run, all
        std::vector<int> v;
        for (int i = 0; i < 32; i++) if (from >> i & 1) v.push_back(i);
        const int n = int(v.size());
        switch (int(r.below(100)) < group_pc ? 1 + r.below(4) : 0) {
        case 0: return 1u << v[r.below(u32(n))];
        case 1: { u32 m = 0; do m = u32(r.next()) & from; while (!m); return m; }
        case 2: { int a = int(r.below(u32(n))), b = int(r.below(u32(n))); u32 m = 0; for (int i = std::min(a, b); i <= std::max(a, b); i++) m |= 1u << v[size_t(i)]; return m; }
        case 3: { u32 m = 0; do m = u32(r.next() & r.next()) & from; while (!m); return m; }
        default: return from;
        }
    }
    Pkt make(Rnd &r, int plane, int sx, int sy) const {
        Pkt p;
        p.plane = plane; p.sx = sx; p.sy = sy;
        const u32 cols = ((1u << g.xl) - 1) << 1, rows = (1u << (g.yl + 1)) - 1;
        p.far = int(r.below(100)) < far_pc;
        if (plane == MEM) {
            if (int(r.below(100)) < hwr_pc) {
                const int to[5] = {0, g.tn, g.ts, g.yl, g.mid};
                p.kind = KIND_HWR; p.xm = 1u << r.range(1, g.xl); p.ym = 1u << to[r.below(row6 ? 5 : 4)];
            } else {
                static const int k[3] = {0, 1, 3};
                u32 wired = 0;
                for (int y = 0; y <= g.yl; y++) if (!bare(y)) wired |= 1u << y;
                p.kind = k[r.below(3)]; p.far = false; p.xm = some(r, cols); p.ym = some(r, wired);
            }
        } else {
            p.kind = int(r.below(9));
            if (g.edge && r.one_in(4)) { p.ym = some(r, g.edge); p.xm = 1u | (r.one_in(2) ? some(r, cols) : 0u); }
            else { p.xm = some(r, cols); p.ym = some(r, rows); }
        }
        return p;
    }
    template <class F> static void targets(const Pkt &p, F f) { for (int y = 0; y < 17; y++) for (int x = 0; x < 10; x++) if (p.xm >> x & 1 && p.ym >> y & 1) f(x, y); }
};

// ------------------------------------------------------------------------------------------------ header of a word: positions of soc.md 5.2
struct Head {
    u32 xm = 0, ym = 0, addr = 0, kind = 0, place = 0;
    bool far = false, bad = false;
    void to(u32 *w, int lsb, int bits) const {                          // bits: 68 with place, 58 without
        put(w, lsb + 0, 10, xm); put(w, lsb + 10, 17, ym); put(w, lsb + 27, 1, far); put(w, lsb + 28, 1, bad); put(w, lsb + 29, 25, addr); put(w, lsb + 54, 4, kind);
        if (bits > 58) put(w, lsb + 58, 10, place);
    }
    static Head from(const u32 *w, int lsb, int bits) {
        Head h;
        h.xm = u32(get(w, lsb, 10)); h.ym = u32(get(w, lsb + 10, 17)); h.far = get(w, lsb + 27, 1); h.bad = get(w, lsb + 28, 1); h.addr = u32(get(w, lsb + 29, 25)); h.kind = u32(get(w, lsb + 54, 4));
        if (bits > 58) h.place = u32(get(w, lsb + 58, 10));
        return h;
    }
    bool same_rest(const Head &o) const { return addr == o.addr && kind == o.kind && place == o.place && bad == o.bad; }
};
