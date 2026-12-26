// Reference of the router, written from the text of docs/design/soc.md 5.4 and from nothing else: one word at (X, Y) that came through a port ->
// the copies that leave, each with its port and its masks. check_ref.py compares it with studies/soc_arch/route.py, step by step and way by way.
#pragma once
#include <cstdint>
#include <vector>

enum { OWN = 0, NORTH = 1, SOUTH = 2, WEST = 3, EAST = 4 };
enum { MEM = 0, SEC = 1 };
enum { KIND_HWR = 2 };                                  // memory plane only

struct Geo {                                            // the mesh of one die: routers at x = 1 .. xl, y = 0 .. yl
    int xl = 8, yl = 12, mid = 6, tn = 5, ts = 7;       // mid: row of the bridge; tn, ts: row in which writes turn, above and below it
    uint32_t edge = 1u << 4 | 1u << 6 | 1u << 8;        // rows with a node at x = 0
    int turn(int y) const { return y < mid ? tn : ts; }
};
struct Copy { int port; uint32_t xm, ym; };

struct Set {                                            // a mask as a set of small numbers
    uint32_t m;
    bool has(int i) const { return i >= 0 && m >> i & 1; }
    Set below(int i) const { Set r{0}; for (int k = 0; k < i; k++) if (has(k)) r.m |= 1u << k; return r; }
    Set above(int i) const { Set r{0}; for (int k = i + 1; k < 32; k++) if (has(k)) r.m |= 1u << k; return r; }
    int one() const { int n = -1; for (int k = 0; k < 32; k++) if (has(k)) { if (n >= 0) return -1; n = k; } return n; }
};

inline std::vector<Copy> route(const Geo &g, int plane, int X, int Y, int from, uint32_t xm_, uint32_t ym_, int kind, bool far) {
    std::vector<Copy> out;
    const Set xm{xm_}, ym{ym_};
    auto same = [&](int port) { out.push_back({port, xm_, ym_}); };                     // goes on as it is
    auto along = [&](int row) { same(row < Y ? NORTH : SOUTH); };
    if (far) {                                                                          // "second plane: along the column to row 6, then east; memory plane: to row R(Y) (in row 6: stay), then east"
        const int row = plane == SEC ? g.mid : Y == g.mid ? Y : g.turn(Y);
        if (Y == row) same(EAST); else along(row);
        return out;
    }
    if (plane == MEM && kind == KIND_HWR) {                                             // one target
        const int tx = xm.one(), ty = ym.one();
        if (X == tx) { if (Y == ty) same(OWN); else along(ty); }                        // "X = tx: along the column to ty"
        else if (Y != g.turn(ty)) along(g.turn(ty));                                    // "along the column to row R(ty)"
        else same(tx < X ? WEST : EAST);                                                // "then along this row to tx"
        return out;
    }
    const bool own_side = from == OWN || from == NORTH || from == SOUTH || (from == WEST && X == 1);   // the edge node at x = 0 counts as an own port
    if (own_side) {
        if (from != NORTH && ym.below(Y).m) out.push_back({NORTH, xm_, ym.below(Y).m});  // rows above in the picture: smaller y
        if (from != SOUTH && ym.above(Y).m) out.push_back({SOUTH, xm_, ym.above(Y).m});
        if (ym.has(Y)) {
            if (xm.has(X)) same(OWN);
            if (xm.below(X).m) out.push_back({WEST, xm.below(X).m, 1u << Y});
            if (xm.above(X).m) out.push_back({EAST, xm.above(X).m, 1u << Y});
        }
        return out;
    }
    const Set on = from == EAST ? xm.below(X) : xm.above(X);                            // columns that lie further on
    const int ahead = from == EAST ? WEST : EAST;
    const bool rows = Y == g.mid && (ym_ & ~(1u << Y));                                 // "in row 6 with other rows in ym"
    if (!rows) {
        if (xm.has(X) && ym.has(Y)) same(OWN);
        if (on.m) out.push_back({ahead, on.m, ym_});
        return out;
    }
    Set col{xm_ & 1u << X};                                                             // "column X (column 1 takes x = 0 with it)"
    Set rest = on;
    if (X == 1) { col.m |= xm_ & 1u; rest.m &= ~1u; }
    if (rest.m) out.push_back({ahead, rest.m, ym_});                                    // "columns beyond X go on with the whole ym"
    if (col.m) {
        if (ym.below(Y).m) out.push_back({NORTH, col.m, ym.below(Y).m});
        if (ym.above(Y).m) out.push_back({SOUTH, col.m, ym.above(Y).m});
        if (ym.has(Y)) {
            if (col.has(X)) out.push_back({OWN, col.m, 1u << Y});
            if (X == 1 && col.has(0)) out.push_back({WEST, 1u, 1u << Y});
        }
    }
    return out;
}
