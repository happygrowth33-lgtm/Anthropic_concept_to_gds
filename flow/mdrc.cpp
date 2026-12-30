// Geometry engine for rule checks of layouts that have horizontal and vertical edges only (every ASAP7 layout).
// It offers the operations of KLayout's DRC language that the kit's rule deck uses, with the same meaning: merged
// regions, booleans, sizing, width, space, separation and enclosure with projected or Euclidian distance, shielding,
// error filter on rectangles, interactions, edge and edge pair filters. KLayout enters all edges of a merged polygon
// again for each of its neighbours; a power rail with thousands of neighbours makes that quadratic. Here every
// operation is one sweep or one look into a grid. mdrc.py runs the unchanged deck on top; drc_prove.py compares both.
//
//   g++ -O2 -shared -fPIC -static-libstdc++ -static-libgcc -o libmdrc.so mdrc.cpp
//
// Coordinates are database units (0.25 nm). Interior of a polygon is on the right-hand side of its directed edges.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <map>
#include <set>
#include <memory>
#include <numeric>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>
using std::max; using std::min; using std::vector;
typedef int32_t I; typedef int64_t L;

struct Rect { I x1, y1, x2, y2; };
struct Edge { I x1, y1, x2, y2, pid; bool horizontal() const { return y1 == y2; } };
struct Pair { Edge a, b; };
struct Quad { L x[4], y[4]; };

// ---------------------------------------------------------------- grid: which boxes lie near a box
struct Grid {
    I x0 = 0, y0 = 0; int sh = 9; I nx = 0, ny = 0; vector<uint32_t> start, item; vector<Rect> box;
    void build(vector<Rect> &&b) {
        box = std::move(b); size_t n = box.size(); if (!n) { nx = ny = 0; return; }
        I X = box[0].x2, Y = box[0].y2; x0 = box[0].x1; y0 = box[0].y1;
        for (auto &r : box) { x0 = min(x0, r.x1); y0 = min(y0, r.y1); X = max(X, r.x2); Y = max(Y, r.y2); }
        for (sh = 8;; sh++) {
            nx = ((L)X - x0 >> sh) + 1; ny = ((L)Y - y0 >> sh) + 1;
            if ((L)nx * ny > (L)n * 2 + 4096) continue;
            size_t k = 0; for (auto &r : box) k += (size_t)((r.x2 - x0 >> sh) - (r.x1 - x0 >> sh) + 1) * ((r.y2 - y0 >> sh) - (r.y1 - y0 >> sh) + 1);
            if (k > n * 12 + 4096 && sh < 24) continue;                   // long shapes: larger cells
            break;
        }
        start.assign((size_t)nx * ny + 1, 0);
        for (int pass = 0; pass < 2; pass++) {
            for (size_t i = 0; i < n; i++) { const Rect &r = box[i];
                for (I j = r.y1 - y0 >> sh; j <= r.y2 - y0 >> sh; j++) for (I k = r.x1 - x0 >> sh; k <= r.x2 - x0 >> sh; k++) {
                    size_t c = (size_t)j * nx + k;
                    if (!pass) start[c]++; else item[--start[c]] = i;
                } }
            if (!pass) { uint32_t s = 0; for (auto &v : start) { s += v; v = s; } item.resize(s); }
        }
    }
    // calls f(index) once for every box that touches (x1,y1,x2,y2); f returns true to stop
    template <class F> bool query(L x1, L y1, L x2, L y2, F f) const {
        if (!nx) return false;
        L a = max<L>(0, x1 - x0 >> sh), b = min<L>(nx - 1, x2 - x0 >> sh), c = max<L>(0, y1 - y0 >> sh), d = min<L>(ny - 1, y2 - y0 >> sh);
        for (L j = c; j <= d; j++) for (L k = a; k <= b; k++) { size_t q = (size_t)j * nx + k;
            for (uint32_t p = start[q]; p < start[q + 1]; p++) { const Rect &r = box[item[p]];
                if (r.x1 > x2 || r.x2 < x1 || r.y1 > y2 || r.y2 < y1) continue;
                if (max<L>(a, r.x1 - x0 >> sh) != k || max<L>(c, r.y1 - y0 >> sh) != j) continue;       // seen in another cell
                if (f(item[p])) return true;
            } }
        return false;
    }
};

struct Region {
    vector<Rect> r; vector<I> pid; I np = 0; vector<Edge> e; std::unique_ptr<Grid> gr, ge;
    const Grid &rects() { if (!gr) { gr.reset(new Grid); gr->build(vector<Rect>(r)); } return *gr; }
    const Grid &edges() { if (!ge) { ge.reset(new Grid); vector<Rect> b; b.reserve(e.size()); for (auto &q : e) b.push_back({min(q.x1, q.x2), min(q.y1, q.y2), max(q.x1, q.x2), max(q.y1, q.y2)}); ge->build(std::move(b)); } return *ge; }
};
struct Edges { vector<Edge> e; };
struct Pairs { vector<Pair> p; };
struct Quads { vector<Quad> q; vector<I> cl, tight; I ncl = 0; };          // cl: joined polygon, tight: the same without contacts in one point

struct Union { vector<I> p; I add() { p.push_back(p.size()); return p.size() - 1; } I find(I a) { while (p[a] != a) a = p[a] = p[p[a]]; return a; } void join(I a, I b) { a = find(a); b = find(b); if (a != b) p[max(a, b)] = min(a, b); } };

// ---------------------------------------------------------------- sweep in x: union, and, not, xor of rectangles
enum { OR, AND, SUB, XOR };
struct Sweep {
    struct Mark { I y; I a, b; };                             // from y upwards: how many rectangles of A and of B
    struct Open { I y1, y2, xs, ts, bs, id; };                // covered interval; since xs; its upper and lower edge run since ts, bs
    struct Bin { vector<Mark> m; vector<Open> o; };
    struct Ev { I x, y1, y2; I a, b; };
    vector<Bin> bin; I ymin = 0; int sh = 9, op; bool corner = true; Region &out; Union u; vector<Open> olds, news; vector<std::pair<I, I>> dirty, runs;
    Sweep(int op, Region &out) : op(op), out(out) {}
    bool in(const Mark &m) const { return op == OR ? m.a > 0 || m.b > 0 : op == AND ? m.a > 0 && m.b > 0 : op == SUB ? m.a > 0 && m.b <= 0 : (m.a > 0) != (m.b > 0); }
    void apply(const Ev &v) {
        for (I k = v.y1 - ymin >> sh, last = v.y2 - 1 - ymin >> sh; k <= last; k++) {
            I lo = ymin + (k << sh), s = max(v.y1, lo), t = (L)v.y2 >= (L)lo + (1LL << sh) ? INT32_MAX : v.y2; auto &m = bin[k].m;
            size_t p = m.size() - 1; while (m[p].y > s) p--;
            if (m[p].y < s) { m.insert(m.begin() + p + 1, Mark{s, m[p].a, m[p].b}); p++; }
            size_t q = p; while (q < m.size() && m[q].y < t) q++;
            if (t != INT32_MAX && (q == m.size() || m[q].y > t)) m.insert(m.begin() + q, Mark{t, m[q - 1].a, m[q - 1].b});
            for (size_t i = p; i < q; i++) { m[i].a += v.a; m[i].b += v.b; }
            if (q < m.size() && m[q].a == m[q - 1].a && m[q].b == m[q - 1].b) m.erase(m.begin() + q);
            if (p > 0 && m[p].a == m[p - 1].a && m[p].b == m[p - 1].b) m.erase(m.begin() + p);
        }
    }
    bool covered(I y) const { auto &m = bin[y - ymin >> sh].m; size_t p = m.size() - 1; while (m[p].y > y) p--; return in(m[p]); }
    void hedge(I xs, I x, I y, bool top, I id) { if (xs < x) { if (top) out.e.push_back({xs, y, x, y, id}); else out.e.push_back({x, y, xs, y, id}); } }
    void step(I x, I lo, I hi, I ytop) {
        olds.clear(); runs.clear(); news.clear();
        if (lo > ymin && covered(lo - 1)) for (I k = lo - 1 - ymin >> sh; k >= 0 && olds.empty(); k--)
            for (size_t i = bin[k].o.size(); i-- > 0;) if (bin[k].o[i].y1 < lo) { olds.push_back(bin[k].o[i]); break; }
        for (I k = lo - ymin >> sh, last = min(hi, ytop) - ymin >> sh; k <= last; k++) for (auto &o : bin[k].o) if (o.y1 >= lo && o.y1 <= hi) olds.push_back(o);
        for (I k = lo - ymin >> sh, last = hi - 1 - ymin >> sh; k <= last; k++) { auto &m = bin[k].m; I end = ymin + ((k + 1) << sh);
            for (size_t i = 0; i < m.size(); i++) { I a = max(lo, m[i].y), b = min(hi, i + 1 < m.size() ? m[i + 1].y : end);
                if (a < b && in(m[i])) { if (!runs.empty() && runs.back().second == a) runs.back().second = b; else runs.push_back({a, b}); } } }
        vector<std::pair<I, I>> &r = runs; size_t nr = r.size();
        if (!olds.empty()) { Open f = olds.front(), b = olds.back();
            if (f.y1 < lo) { if (nr && r.front().first == lo) r.front().first = f.y1; else r.insert(r.begin(), {f.y1, lo}); }
            if (b.y2 > hi) { if (nr && r.back().second == hi) r.back().second = b.y2; else r.push_back({max(hi, b.y1), b.y2}); }
        }
        size_t i = 0, j = 0, same = 0; vector<char> &ko = keep_o, &kn = keep_n; ko.assign(olds.size(), 0); kn.assign(r.size(), 0);
        while (i < olds.size() && j < r.size()) {
            if (olds[i].y1 == r[j].first && olds[i].y2 == r[j].second) { ko[i++] = kn[j++] = 1; same++; }
            else if (olds[i].y1 < r[j].first || (olds[i].y1 == r[j].first && olds[i].y2 < r[j].second)) i++; else j++;
        }
        if (same == olds.size() && same == r.size()) return;
        // the same interval can hide behind a neighbour that starts at the same place, but intervals are disjoint: starts differ
        for (size_t k = 0; k < r.size(); k++) news.push_back({r[k].first, r[k].second, x, x, x, kn[k] ? -1 : u.add()});
        for (size_t a = 0; a < olds.size(); a++) if (!ko[a]) { auto &o = olds[a]; bool top = false, bot = false;
            for (size_t b = 0; b < news.size(); b++) if (!kn[b]) { auto &n = news[b];
                if (corner ? o.y1 <= n.y2 && n.y1 <= o.y2 : o.y1 < n.y2 && n.y1 < o.y2) u.join(o.id, n.id);     // touching corners join
                if (o.y2 == n.y2) { n.ts = o.ts; top = true; }
                if (o.y1 == n.y1) { n.bs = o.bs; bot = true; } }
            if (!top) hedge(o.ts, x, o.y2, true, o.id);
            if (!bot) hedge(o.bs, x, o.y1, false, o.id);
            if (o.xs < x) { out.r.push_back({o.xs, o.y1, x, o.y2}); out.pid.push_back(o.id); }
            auto &v = bin[o.y1 - ymin >> sh].o; for (size_t q = 0; q < v.size(); q++) if (v[q].y1 == o.y1) { v.erase(v.begin() + q); break; }
        }
        // vertical edges: covered on the left only, or on the right only
        size_t b0 = 0;
        for (size_t a = 0; a < olds.size(); a++) if (!ko[a]) { I y = max(olds[a].y1, lo), e = min(olds[a].y2, hi); while (b0 < news.size() && news[b0].y2 <= y) b0++;
            for (size_t b = b0; b < news.size() && news[b].y1 < e && y < e; b++) { if (news[b].y1 > y) out.e.push_back({x, news[b].y1, x, y, olds[a].id}); y = max(y, news[b].y2); }
            if (y < e) out.e.push_back({x, e, x, y, olds[a].id}); }
        size_t a0 = 0;
        for (size_t b = 0; b < news.size(); b++) if (!kn[b]) { I y = max(news[b].y1, lo), e = min(news[b].y2, hi); while (a0 < olds.size() && olds[a0].y2 <= y) a0++;
            for (size_t a = a0; a < olds.size() && olds[a].y1 < e && y < e; a++) { if (olds[a].y1 > y) out.e.push_back({x, y, x, olds[a].y1, news[b].id}); y = max(y, olds[a].y2); }
            if (y < e) out.e.push_back({x, y, x, e, news[b].id}); }
        for (size_t b = 0; b < news.size(); b++) if (!kn[b]) { auto &v = bin[news[b].y1 - ymin >> sh].o; size_t q = 0; while (q < v.size() && v[q].y1 < news[b].y1) q++; v.insert(v.begin() + q, news[b]); }
    }
    vector<char> keep_o, keep_n;
    void run(const vector<Rect> &A, const vector<Rect> &B) {
        vector<Ev> ev; ev.reserve(2 * (A.size() + B.size())); I ymax = INT32_MIN; ymin = INT32_MAX; double h = 0;
        for (int k = 0; k < 2; k++) for (auto &q : k ? B : A) if (q.x1 < q.x2 && q.y1 < q.y2) {
            ev.push_back({q.x1, q.y1, q.y2, !k, k}); ev.push_back({q.x2, q.y1, q.y2, -!k, -k}); ymin = min(ymin, q.y1); ymax = max(ymax, q.y2); h += q.y2 - (double)q.y1; }
        if (ev.empty()) return;
        h /= ev.size() / 2; while (sh < 28 && ((double)(1 << sh) < h / 2 || ((L)ymax - ymin >> sh) > (1 << 20))) sh++;
        std::sort(ev.begin(), ev.end(), [](const Ev &a, const Ev &b) { return a.x < b.x; });
        bin.resize(((L)ymax - ymin >> sh) + 1); for (size_t k = 0; k < bin.size(); k++) bin[k].m.push_back({(I)(ymin + ((L)k << sh)), 0, 0});
        for (size_t i = 0; i < ev.size();) { I x = ev[i].x; dirty.clear();
            for (; i < ev.size() && ev[i].x == x; i++) { apply(ev[i]); dirty.push_back({ev[i].y1, ev[i].y2}); }
            std::sort(dirty.begin(), dirty.end());
            for (size_t k = 0; k < dirty.size();) { I lo = dirty[k].first, hi = dirty[k].second; for (k++; k < dirty.size() && dirty[k].first <= hi; k++) hi = max(hi, dirty[k].second); step(x, lo, hi, ymax); }
        }
        vector<I> name(u.p.size(), -1);
        auto get = [&](I a) { a = u.find(a); if (name[a] < 0) name[a] = out.np++; return name[a]; };
        for (auto &p : out.pid) p = get(p);
        for (auto &q : out.e) q.pid = get(q.pid);
    }
};
static Region *combine(const vector<Rect> &a, const vector<Rect> &b, int op, bool corner = true) { Region *o = new Region; Sweep s(op, *o); s.corner = corner; s.run(a, b); return o; }

// ---------------------------------------------------------------- objects behind handles
struct Obj { Region *r = nullptr; Edges *e = nullptr; Pairs *p = nullptr; Quads *q = nullptr; ~Obj() { delete r; delete e; delete p; delete q; } };
static vector<Obj *> objs; static vector<int> freed;
static int put(Obj *o) { if (freed.empty()) { objs.push_back(o); return objs.size() - 1; } int h = freed.back(); freed.pop_back(); objs[h] = o; return h; }
static int put(Region *r) { Obj *o = new Obj; o->r = r; return put(o); }
static int put(Edges *e) { Obj *o = new Obj; o->e = e; return put(o); }
static int put(Pairs *p) { Obj *o = new Obj; o->p = p; return put(o); }
static int put(Quads *q) { Obj *o = new Obj; o->q = q; return put(o); }
static const vector<Edge> &edges_of(int h) { return objs[h]->r ? objs[h]->r->e : objs[h]->e->e; }
static Rect box_of(const Edge &q) { return {min(q.x1, q.x2), min(q.y1, q.y2), max(q.x1, q.x2), max(q.y1, q.y2)}; }
static Grid grid_of(const vector<Edge> &e) { Grid g; vector<Rect> b; b.reserve(e.size()); for (auto &q : e) b.push_back(box_of(q)); g.build(std::move(b)); return g; }

// polygons of a region, those with keep[pid] only
static Region *pick(const Region &a, const vector<char> &keep) {
    Region *o = new Region; vector<I> name(a.np, -1);
    for (size_t i = 0; i < a.r.size(); i++) if (keep[a.pid[i]]) { I &n = name[a.pid[i]]; if (n < 0) n = o->np++; o->r.push_back(a.r[i]); o->pid.push_back(n); }
    for (auto &q : a.e) if (keep[q.pid]) { o->e.push_back(q); o->e.back().pid = name[q.pid]; }
    return o;
}

// edges on one line: same direction joined, opposite directions cancel (KLayout's merged edges)
static vector<Edge> merged(const vector<Edge> &in) {
    struct Ev { bool h; I c, t; int w; I pid; }; vector<Ev> v; vector<Edge> out;
    for (auto &q : in) { bool h = q.horizontal(); I a = h ? q.x1 : q.y1, b = h ? q.x2 : q.y2, c = h ? q.y1 : q.x1; if (a == b) continue; int w = a < b ? 1 : -1; v.push_back({h, c, min(a, b), w, q.pid}); v.push_back({h, c, max(a, b), -w, q.pid}); }
    std::sort(v.begin(), v.end(), [](const Ev &a, const Ev &b) { return a.h != b.h ? a.h < b.h : a.c != b.c ? a.c < b.c : a.t < b.t; });
    for (size_t i = 0; i < v.size();) { size_t j = i; int w = 0, dir = 0; I from = 0;
        while (j < v.size() && v[j].h == v[i].h && v[j].c == v[i].c) { I t = v[j].t, pid = v[j].pid; while (j < v.size() && v[j].h == v[i].h && v[j].c == v[i].c && v[j].t == t) w += v[j++].w;
            int d = w > 0 ? 1 : w < 0 ? -1 : 0; if (d == dir) continue;
            if (dir) { I a = dir > 0 ? from : t, b = dir > 0 ? t : from; if (v[i].h) out.push_back({a, v[i].c, b, v[i].c, pid}); else out.push_back({v[i].c, a, v[i].c, b, pid}); }
            dir = d; from = t; }
        i = j; }
    return out;
}

// ---------------------------------------------------------------- distance checks
enum { WIDTH, SPACE, NOTCH, SEPARATION, ENCLOSING };
struct Line { I c, lo, hi; bool h, up; };                    // up: runs to larger coordinates
static Line line(const Edge &e) { bool h = e.horizontal(); I a = h ? e.x1 : e.y1, b = h ? e.x2 : e.y2; return {h ? e.y1 : e.x1, min(a, b), max(a, b), h, a < b}; }
static Edge cut(const Line &l, I lo, I hi, I pid) { I a = l.up ? lo : hi, b = l.up ? hi : lo; return l.h ? Edge{a, l.c, b, l.c, pid} : Edge{l.c, a, l.c, b, pid}; }
static I nearest(double v) { return (I)std::floor(v + 0.5); }

// interior of a horizontal edge that runs up (to the right) is below it, of a vertical edge that runs up on its right
static int interior(const Line &l) { return l.h ? (l.up ? -1 : 1) : (l.up ? 1 : -1); }

static bool close_parts(const Line &a, const Line &b, L d, bool euclid, I &a1, I &a2, I &b1, I &b2) {
    L s = llabs((L)a.c - b.c); if (s >= d) return false;
    L gap = max((L)b.lo - a.hi, (L)a.lo - b.hi);
    if (!euclid) { if (gap >= 0) return false; a1 = b1 = max(a.lo, b.lo); a2 = b2 = min(a.hi, b.hi); return true; }
    if (gap > 0 && (s == 0 || s * s + gap * gap >= d * d)) return false;
    double x = std::sqrt((double)(d * d - s * s));
    a1 = max(a.lo, nearest(b.lo - x)); a2 = min(a.hi, nearest(b.hi + x)); b1 = max(b.lo, nearest(a.lo - x)); b2 = min(b.hi, nearest(a.hi + x));
    return true;
}
// Does q cut both lines that connect the ends of the two parts? Then the pair lies in its shadow. If both lines meet q in the
// same point (parts that are only corners), an edge that merely ends there throws none: KLayout's rule, with its end points.
static bool hits(L x0, L y0, L x1, L y1, const Edge &q, L &px, L &py, int &s, int &t) {
    Rect b = box_of(q); L lx = min(x0, x1), hx = max(x0, x1), ly = min(y0, y1), hy = max(y0, y1);
    if (b.x1 > hx || b.x2 < lx || b.y1 > hy || b.y2 < ly) return false;
    auto side = [&](L x, L y) { L v = (x1 - x0) * (y - y0) - (y1 - y0) * (x - x0); return v > 0 ? 1 : v < 0 ? -1 : 0; };
    s = side(q.x1, q.y1); t = side(q.x2, q.y2); if (s * t > 0) return false;
    if (q.horizontal()) { py = q.y1; px = y1 == y0 ? max<L>(b.x1, lx) : x0 + nearest((double)(x1 - x0) * (py - y0) / (y1 - y0)); }
    else { px = q.x1; py = x1 == x0 ? max<L>(b.y1, ly) : y0 + nearest((double)(y1 - y0) * (px - x0) / (x1 - x0)); }
    return true;
}
static bool shadow(const Pair &p, const Edge &q) {
    Rect a = box_of(p.a), b = box_of(p.b); L x1, y1, x2, y2; int s1, t1, s2, t2;
    if (!hits(a.x1, a.y1, b.x1, b.y1, q, x1, y1, s1, t1) || !hits(a.x2, a.y2, b.x2, b.y2, q, x2, y2, s2, t2)) return false;
    if (x1 != x2 || y1 != y2) return true;
    bool lower = p.a.horizontal() && (a.x1 < a.x2 || p.b.horizontal()) ? b.y1 < a.y1 : b.x1 > a.x1;      // the first line starts at the lower ends
    return lower ? s1 && t2 : s2 && t1;
}

struct Check { int kind; L d; bool euclid, shield; };
// Pairs of edges of A and B that break the distance. For checks inside one layer A and B are the same list.
static void check(const vector<Edge> &A, const vector<Edge> &B, const Grid &gb, const Grid *ga, Check k, bool by_polygon, Pairs &out, vector<std::pair<I, I>> *who = nullptr) {
    bool one = k.kind <= NOTCH && &A == &B; L d = k.d;
    for (size_t i = 0; i < A.size(); i++) {
        Line a = line(A[i]); int in = interior(a);
        // where the partner lies as seen from a (+1 larger coordinate), and where its interior is
        int dir = k.kind == WIDTH || k.kind == ENCLOSING ? in : -in, bin = k.kind == ENCLOSING ? in : -in;
        if (one && dir < 0) continue;                                     // every pair once: from its lower edge
        L c1 = dir > 0 ? a.c : a.c - d, c2 = dir > 0 ? a.c + d : a.c, e = k.euclid ? d : 0;
        auto look = [&](I j) {
            const Edge &be = B[j]; Line b = line(be); if (b.h != a.h || interior(b) != bin) return false;
            if (dir > 0 ? b.c < a.c : b.c > a.c) return false;
            if (by_polygon && ((k.kind == WIDTH || k.kind == NOTCH) && be.pid != A[i].pid)) return false;
            I a1, a2, b1, b2; if (!close_parts(a, b, d, k.euclid, a1, a2, b1, b2)) return false;
            if (a1 > a2 || b1 > b2) return false;
            Pair p{cut(a, a1, a2, A[i].pid), cut(b, b1, b2, be.pid)};
            if (k.shield && a.c != b.c) {                                 // edges between the two
                Rect u = box_of(p.a), v = box_of(p.b); L X1 = min(u.x1, v.x1), Y1 = min(u.y1, v.y1), X2 = max(u.x2, v.x2), Y2 = max(u.y2, v.y2);
                bool own = by_polygon && (k.kind == WIDTH || k.kind == NOTCH);         // inside one polygon others throw no shadow
                if (gb.query(X1, Y1, X2, Y2, [&](I q) { return q != j && !(one && q == (I)i) && !(own && B[q].pid != A[i].pid) && shadow(p, B[q]); })) return false;
                if (ga && ga->query(X1, Y1, X2, Y2, [&](I q) { return q != (I)i && A[q].pid == A[i].pid && shadow(p, A[q]); })) return false;
            }
            out.p.push_back(p); if (who) who->push_back({(I)i, j});
            return false;
        };
        if (a.h) gb.query((L)a.lo - e, c1, (L)a.hi + e, c2, look); else gb.query(c1, (L)a.lo - e, c2, (L)a.hi + e, look);
    }
}

// two edges that meet in a corner both report the pair of corner points: once is enough
static void once(Pairs &P) {
    auto point = [](const Edge &e) { return e.x1 == e.x2 && e.y1 == e.y2; }; vector<std::pair<std::pair<uint64_t, uint64_t>, size_t>> v; vector<char> drop(P.p.size(), 0);
    for (size_t i = 0; i < P.p.size(); i++) { auto &q = P.p[i]; if (!point(q.a) || !point(q.b)) continue; uint64_t a = (uint64_t)(uint32_t)q.a.x1 << 32 | (uint32_t)q.a.y1, b = (uint64_t)(uint32_t)q.b.x1 << 32 | (uint32_t)q.b.y1; v.push_back({{min(a, b), max(a, b)}, i}); }
    std::sort(v.begin(), v.end()); for (size_t i = 1; i < v.size(); i++) if (v[i].first == v[i - 1].first) drop[v[i].second] = 1;
    size_t n = 0; for (size_t i = 0; i < P.p.size(); i++) if (!drop[i]) P.p[n++] = P.p[i];
    P.p.resize(n);
}

// error filter on rectangles: sides of a rectangle of A that are in error over their whole length
static void filter_rectangles(const Region &A, Pairs &P, const vector<std::pair<I, I>> &who, int filter) {
    if (!filter) return;
    vector<I> count(A.np, 0); for (auto p : A.pid) count[p]++;             // a rectangle is one piece
    vector<int> sides(A.np, 0); vector<char> whole(P.p.size(), 0);
    auto side = [](const Edge &e) { return e.horizontal() ? (e.x1 < e.x2 ? 1 : 3) : (e.y1 < e.y2 ? 0 : 2); };    // clockwise from the left one
    for (size_t i = 0; i < P.p.size(); i++) { const Edge &f = A.e[who[i].first], &g = P.p[i].a; if (count[f.pid] == 1 && f.x1 == g.x1 && f.y1 == g.y1 && f.x2 == g.x2 && f.y2 == g.y2) { whole[i] = 1; sides[f.pid] |= 1 << side(f); } }
    auto allowed = [&](int s) { int n = __builtin_popcount(s);
        if (n == 1) return (filter & 1) != 0; if (n == 2) return (filter & (s == 5 || s == 10 ? 1280 : 48)) != 0; if (n == 3) return (filter & 28672) != 0; return n == 4 && (filter & 983040) != 0; };
    size_t n = 0; for (size_t i = 0; i < P.p.size(); i++) if (!(whole[i] && allowed(sides[A.e[who[i].first].pid]))) P.p[n++] = P.p[i];
    P.p.resize(n);
}

// ---------------------------------------------------------------- polygons of edge pairs that are not upright (corner to corner)
static bool apart(const L *ax, const L *ay, int na, const L *bx, const L *by, int nb) {      // a line separates the two convex shapes
    for (int s = 0; s < 2; s++) { int n = s ? nb : na; const L *px = s ? bx : ax, *py = s ? by : ay;
        for (int i = 0; i < n; i++) { L dx = px[(i + 1) % n] - px[i], dy = py[(i + 1) % n] - py[i]; if (!dx && !dy) continue;
            for (int t = 0; t < (n <= 2 ? 2 : 1); t++) { L nx = t ? dx : -dy, ny = t ? dy : dx; L a1 = INT64_MAX, a2 = INT64_MIN, b1 = INT64_MAX, b2 = INT64_MIN;
                for (int k = 0; k < na; k++) { L v = nx * (ax[k] - px[i]) + ny * (ay[k] - py[i]); a1 = min(a1, v); a2 = max(a2, v); }
                for (int k = 0; k < nb; k++) { L v = nx * (bx[k] - px[i]) + ny * (by[k] - py[i]); b1 = min(b1, v); b2 = max(b2, v); }
                if (a2 < b1 || b2 < a1) return true; } } }
    return false;
}
static Rect box_of(const Quad &q) { return {(I)*std::min_element(q.x, q.x + 4), (I)*std::min_element(q.y, q.y + 4), (I)*std::max_element(q.x, q.x + 4), (I)*std::max_element(q.y, q.y + 4)}; }
static Quad quad_of(const Rect &r) { return {{r.x1, r.x1, r.x2, r.x2}, {r.y1, r.y2, r.y2, r.y1}}; }
static vector<std::pair<double, double>> clip(vector<std::pair<double, double>> p, const double (*half)[3], int n) {      // convex shape inside half planes a x + b y >= c
    vector<std::pair<double, double>> o;
    for (int s = 0; s < n && !p.empty(); s++) { o.clear(); auto v = [&](std::pair<double, double> &a) { double k = half[s][0] * a.first + half[s][1] * a.second - half[s][2]; return std::fabs(k) < 1e-6 ? 0 : k; };
        for (size_t i = 0; i < p.size(); i++) { auto a = p[i], b = p[(i + 1) % p.size()]; double x = v(a), y = v(b); if (x >= 0) o.push_back(a); if ((x > 0 && y < 0) || (x < 0 && y > 0)) o.push_back({a.first + (b.first - a.first) * x / (x - y), a.second + (b.second - a.second) * x / (x - y)}); }
        p.swap(o); }
    return p;
}
// what two quads share: its area, and whether it is only a point
static double shared(const Quad &a, const Quad &b, bool *point = nullptr) {
    double x0 = a.x[0], y0 = a.y[0], h[4][3], turn = 0; vector<std::pair<double, double>> p; int n = 0;
    for (int i = 0; i < 4; i++) { p.push_back({a.x[i] - x0, a.y[i] - y0}); int j = (i + 1) % 4; turn += (b.x[i] - x0) * (b.y[j] - y0) - (b.x[j] - x0) * (b.y[i] - y0); }
    for (int i = 0; i < 4; i++) { int j = (i + 1) % 4; double dx = b.x[j] - b.x[i], dy = b.y[j] - b.y[i], l = std::sqrt(dx * dx + dy * dy); if (l == 0) continue; double s = turn > 0 ? 1 / l : -1 / l; h[n][0] = -dy * s; h[n][1] = dx * s; h[n][2] = h[n][0] * (b.x[i] - x0) + h[n][1] * (b.y[i] - y0); n++; }
    p = clip(p, h, n);
    if (point) { double e = 0; for (auto &q : p) e = max(e, max(std::fabs(q.first - p[0].first), std::fabs(q.second - p[0].second))); *point = e < 1e-3; }
    double A = 0; for (size_t i = 0; i < p.size(); i++) { auto &q = p[i], &r = p[(i + 1) % p.size()]; A += q.first * r.second - r.first * q.second; } return std::fabs(A) / 2;
}
static double part(const Quad &q, const Rect &r, bool *point = nullptr) { return shared(q, quad_of(r), point); }
static void cluster(Quads &o) {
    Grid g; vector<Rect> b; for (auto &q : o.q) b.push_back(box_of(q)); g.build(std::move(b)); Union u, t; for (size_t i = 0; i < o.q.size(); i++) { u.add(); t.add(); }
    for (size_t i = 0; i < o.q.size(); i++) { Rect r = g.box[i]; g.query(r.x1, r.y1, r.x2, r.y2, [&](I j) { if (j > (I)i && !apart(o.q[i].x, o.q[i].y, 4, o.q[j].x, o.q[j].y, 4)) { u.join(i, j); bool point; shared(o.q[i], o.q[j], &point); if (!point) t.join(i, j); } return false; }); }
    vector<I> name(o.q.size(), -1); o.cl.clear(); o.tight.clear(); o.ncl = 0; for (size_t i = 0; i < o.q.size(); i++) { I a = u.find(i); if (name[a] < 0) name[a] = o.ncl++; o.cl.push_back(name[a]); o.tight.push_back(t.find(i)); }
}

static uint64_t mix(uint64_t a, uint64_t b) { a ^= b + 0x9E3779B97F4A7C15ull + (a << 6) + (a >> 2); a ^= a >> 30; a *= 0xBF58476D1CE4E5B9ull; a ^= a >> 27; a *= 0x94D049BB133111EBull; return a ^ a >> 31; }
// ---------------------------------------------------------------- GDS
// The writer of our layouts puts the name of the net on every wire and the name of the instance on every cell (property 1).
struct Ref { int cell; I dx, dy; int rot; bool mir; int nx = 1, ny = 1; I ax = 0, ay = 0, bx = 0, by = 0; std::string sname; int name = -1; };
struct Text { int layer, type; I x, y; std::string s; };
struct Cell { std::string name; std::map<int, vector<Rect>> s; std::map<int, vector<int>> net; vector<Ref> ref; vector<Text> text; std::map<int, Rect> box; bool done = false; int skew = 0; };
static vector<Cell> cells; static std::unordered_map<std::string, int> by_name; static double dbu_um = 0; static int top_cell = -1; static vector<char> skip_cell;
static vector<std::string> names; static std::unordered_map<std::string, int> name_id;
struct Index { Grid g; vector<L> what; }; static std::map<int, Index> index_of;      // of the top cell, one per layer: shape n, or -1 - n: placed cell or array n
static int intern(const std::string &s) { auto it = name_id.find(s); if (it != name_id.end()) return it->second; names.push_back(s); return name_id[s] = names.size() - 1; }

static void add_polygon(Cell &c, int key, const vector<std::pair<I, I>> &p) {      // upright polygon to rectangles: even-odd in x slabs
    vector<I> xs; for (size_t i = 0; i < p.size(); i++) { auto &a = p[i], &b = p[(i + 1) % p.size()]; if (a.first != b.first && a.second != b.second) { c.skew++; return; } xs.push_back(a.first); }
    std::sort(xs.begin(), xs.end()); xs.erase(std::unique(xs.begin(), xs.end()), xs.end());
    for (size_t k = 0; k + 1 < xs.size(); k++) { vector<I> y;
        for (size_t i = 0; i < p.size(); i++) { auto &a = p[i], &b = p[(i + 1) % p.size()]; if (a.second == b.second && min(a.first, b.first) <= xs[k] && max(a.first, b.first) >= xs[k + 1]) y.push_back(a.second); }
        std::sort(y.begin(), y.end()); for (size_t i = 0; i + 1 < y.size(); i += 2) if (y[i] < y[i + 1]) c.s[key].push_back({xs[k], y[i], xs[k + 1], y[i + 1]}); }
}
static double real8(const unsigned char *b) { double m = 0; for (int i = 1; i < 8; i++) m = m * 256 + b[i]; m /= 72057594037927936.0; double v = m * std::pow(16.0, (b[0] & 127) - 64); return b[0] & 128 ? -v : v; }

extern "C" {
int gds_open(const char *path) {
    cells.clear(); by_name.clear(); names.clear(); name_id.clear(); index_of.clear(); top_cell = -1;
    FILE *f = fopen(path, "rb"); if (!f) return -1; fseek(f, 0, SEEK_END); size_t n = ftell(f); fseek(f, 0, SEEK_SET); vector<unsigned char> b(n); if (fread(b.data(), 1, n, f) != n) { fclose(f); return -1; } fclose(f);
    auto i2 = [&](size_t p) { return (int)(int16_t)(b[p] << 8 | b[p + 1]); }; auto i4 = [&](size_t p) { return (I)((uint32_t)b[p] << 24 | b[p + 1] << 16 | b[p + 2] << 8 | b[p + 3]); };
    Cell *c = nullptr; int kind = 0, layer = 0, type = 0, ptype = 0; I width = 0, bext = 0, eext = 0; vector<std::pair<I, I>> xy; Ref r; std::string text; int attr = 0, prop = -1;
    for (size_t p = 0; p + 4 <= n;) { size_t len = b[p] << 8 | b[p + 1]; if (len < 4) break; int rec = b[p + 2]; size_t d = p + 4, e = p + len; p = e;
        auto str = [&]() { size_t q = e; while (q > d && !b[q - 1]) q--; return std::string((char *)&b[d], q - d); };
        switch (rec) {
        case 0x03: dbu_um = real8(&b[d + 8]) * 1e6; break;                                      // UNITS
        case 0x05: cells.emplace_back(); c = &cells.back(); break;                              // BGNSTR
        case 0x06: c->name = str(); by_name[c->name] = cells.size() - 1; break;                 // STRNAME
        case 0x2B: attr = i2(d); break; case 0x2C: if (attr == 1) prop = intern(str()); break;  // PROPATTR, PROPVALUE
        case 0x08: case 0x2D: kind = 1; type = 0; xy.clear(); break;                            // BOUNDARY, BOX
        case 0x09: kind = 2; type = ptype = 0; width = bext = eext = 0; xy.clear(); break;      // PATH
        case 0x0A: case 0x0B: kind = 3; r = Ref(); r.rot = 0; r.mir = false; xy.clear(); break; // SREF, AREF
        case 0x0C: kind = 4; type = 0; xy.clear(); text.clear(); break;                         // TEXT
        case 0x0D: layer = i2(d); break; case 0x0E: case 0x16: case 0x2E: type = i2(d); break;
        case 0x0F: width = i4(d); break; case 0x21: ptype = i2(d); break; case 0x30: bext = i4(d); break; case 0x31: eext = i4(d); break;
        case 0x10: for (size_t q = d; q + 8 <= e; q += 8) xy.push_back({i4(q), i4(q + 4)}); break;
        case 0x12: r.sname = str(); break; case 0x13: r.nx = i2(d); r.ny = i2(d + 2); break; case 0x1A: r.mir = b[d] & 128; break;
        case 0x1C: r.rot = ((int)std::lround(real8(&b[d]) / 90) % 4 + 4) % 4; break;
        case 0x19: text = str(); break;
        case 0x11: { int key = layer << 16 | type;                                              // ENDEL
            if (kind == 1 || kind == 2) c->net[key].resize(c->s[key].size(), -1);
            if (kind == 1) { if (xy.size() > 1 && xy.front() == xy.back()) xy.pop_back(); add_polygon(*c, key, xy); }
            else if (kind == 2) { I h = width / 2, x1 = ptype == 4 ? bext : ptype == 2 ? h : 0, x2 = ptype == 4 ? eext : ptype == 2 ? h : 0; if (ptype == 1) c->skew++;
                for (size_t i = 0; i + 1 < xy.size(); i++) { I ax = xy[i].first, ay = xy[i].second, bx = xy[i + 1].first, by = xy[i + 1].second; if (ax != bx && ay != by) { c->skew++; continue; }
                    I s = i ? h : x1, t = i + 2 < xy.size() ? h : x2; bool hor = ay == by, fwd = hor ? ax <= bx : ay <= by; I lo = hor ? min(ax, bx) : min(ay, by), hi = hor ? max(ax, bx) : max(ay, by); lo -= fwd ? s : t; hi += fwd ? t : s;
                    if (hor) c->s[key].push_back({lo, ay - h, hi, ay + h}); else c->s[key].push_back({ax - h, lo, ax + h, hi}); } }
            else if (kind == 3) { r.dx = xy[0].first; r.dy = xy[0].second; if (xy.size() == 3) { r.ax = (xy[1].first - r.dx) / r.nx; r.ay = (xy[1].second - r.dy) / r.nx; r.bx = (xy[2].first - r.dx) / r.ny; r.by = (xy[2].second - r.dy) / r.ny; } r.name = prop; c->ref.push_back(r); }
            else if (kind == 4 && xy.size()) c->text.push_back({layer, type, xy[0].first, xy[0].second, text});
            if (kind == 1 || kind == 2) c->net[key].resize(c->s[key].size(), prop);
            kind = 0; prop = -1; break; }
        } }
    vector<std::string> outlines; for (auto &x : cells) for (auto &q : x.ref) if (!by_name.count(q.sname)) { by_name[q.sname] = cells.size() + outlines.size(); outlines.push_back(q.sname); }
    for (auto &s : outlines) { cells.emplace_back(); cells.back().name = s; }                  // memories are only an outline: placed, but without a layout
    vector<char> used(cells.size(), 0); for (auto &x : cells) for (auto &q : x.ref) { auto it = by_name.find(q.sname); q.cell = it == by_name.end() ? -1 : it->second; if (q.cell >= 0) used[q.cell] = 1; }
    for (size_t i = 0; i < cells.size(); i++) if (!used[i]) { if (top_cell < 0 || cells[i].ref.size() > cells[top_cell].ref.size()) top_cell = i; }
    skip_cell.assign(cells.size(), 0); int skew = 0; for (auto &x : cells) skew += x.skew; return skew;
}
// Last touch for a GDS file; writes it again when there was something to do and returns the number of pins drawn.
// 1. The metal of the ports lies on the pin datatype (251) only and the wires end up to 60 nm before the edge: a mask has nothing there. So
//    the pins are drawn as metal too (datatype 0), in the top cell and in every block inside it (the level above may hold a block as it was
//    before this step). Cells of the kit have texts on 251, no shapes.
// 2. The program that puts the files together adds the contents of a cell once for every file that brings it: the same shape stands in it
//    twice, one level up three times. twice: how many such elements were taken out.
L gds_draw_pins(const char *path, L *twice) {
    FILE *f = fopen(path, "rb"); if (!f) return -1; fseek(f, 0, SEEK_END); size_t n = ftell(f); fseek(f, 0, SEEK_SET); vector<unsigned char> b(n), o; size_t got = fread(b.data(), 1, n, f); fclose(f); if (got != n) return -1;
    std::unordered_map<std::string, int> missing; std::unordered_set<uint64_t> seen; L added = 0; *twice = 0;
    for (int pass = 0; pass < 3; pass++) { size_t begin = 0, type_at = 0, tail = 0; int layer = 0, type = 0, cell = 0; bool shape = false; std::string xy;      // collect the pins, strike out what is drawn, write
        for (size_t p = 0; p + 4 <= n;) { size_t len = b[p] << 8 | b[p + 1]; if (len < 4) break; int r = b[p + 2]; size_t d = p + 4, e = p + len;
            if (r == 0x06) { cell++; seen.clear(); } else if ((r >= 0x08 && r <= 0x0C) || r == 0x2D) { begin = p; shape = r == 0x08; type = -1; } else if (r == 0x0D) layer = b[d] << 8 | b[d + 1]; else if (r == 0x0E) { type = b[d] << 8 | b[d + 1]; type_at = d; }
            else if (r == 0x10) { if (shape && (type == 0 || type == 251)) xy.assign((char *)&b[d], len - 4); }
            else if (r == 0x11) { bool pin = shape && layer >= 19 && layer <= 90 && (type == 251 || (type == 0 && pass == 1)); std::string key; if (pin) key = std::to_string(cell) + "/" + std::to_string(layer) + xy;
                if (pin && !pass) missing[key] = 1; else if (pin && pass == 1) { if (type == 0) missing.erase(key); }
                else if (pass == 2) { uint64_t h = e - begin; for (size_t q = begin; q < e; q += 8) { uint64_t w = 0; memcpy(&w, &b[q], min<size_t>(8, e - q)); h = mix(h, w); }
                    if (!seen.insert(h).second) { o.insert(o.end(), b.begin() + tail, b.begin() + begin); tail = e; ++*twice; }
                    else if (pin && missing.erase(key)) { o.insert(o.end(), b.begin() + tail, b.begin() + e); tail = e; size_t q = o.size(); o.insert(o.end(), b.begin() + begin, b.begin() + e); o[q + type_at - begin] = o[q + type_at - begin + 1] = 0; added++; } } }
            p = e; }
        if (pass == 2 && (added || *twice)) o.insert(o.end(), b.begin() + tail, b.end()); }
    if (!added && !*twice) return 0;
    std::string t = std::string(path) + ".new"; f = fopen(t.c_str(), "wb"); if (!f) return -1; bool good = fwrite(o.data(), 1, o.size(), f) == o.size(); good &= fclose(f) == 0; if (!good || rename(t.c_str(), path)) return -1; return added;
}
double gds_dbu() { return dbu_um; }
const char *gds_top() { return top_cell < 0 ? "" : cells[top_cell].name.c_str(); }
int gds_cells() { return cells.size(); }
const char *gds_cell_name(int i) { return cells[i].name.c_str(); }
void gds_skip(const char *name) { auto it = by_name.find(name); if (it != by_name.end()) skip_cell[it->second] = 1; }
void gds_hide(int cell, int on) { skip_cell[cell] = on; }                      // on and off again
}
struct Trans { int rot = 0; bool mir = false; L dx = 0, dy = 0;
    void pt(L x, L y, L &u, L &v) const { if (mir) y = -y; switch (rot) { case 0: u = x; v = y; break; case 1: u = -y; v = x; break; case 2: u = -x; v = -y; break; default: u = y; v = -x; } u += dx; v += dy; }
    Rect box(const Rect &r) const { L a, b, c, d; pt(r.x1, r.y1, a, b); pt(r.x2, r.y2, c, d); return {(I)min(a, c), (I)min(b, d), (I)max(a, c), (I)max(b, d)}; }
    Trans then(const Ref &q, int i, int j) const { Trans t; L x, y; pt((L)q.dx + (L)i * q.ax + (L)j * q.bx, (L)q.dy + (L)i * q.ay + (L)j * q.by, x, y); t.dx = x; t.dy = y; t.mir = mir != q.mir; t.rot = ((mir ? -q.rot : q.rot) + rot + 4) % 4; return t; } };
static const Rect *cell_box(int c, int key) {                              // extent of a layer in a cell with all below it, null: none
    static const Rect none{1, 1, 0, 0}; Cell &x = cells[c]; auto it = x.box.find(key); if (it != x.box.end()) return it->second.x1 > it->second.x2 ? nullptr : &it->second;
    Rect b = none; auto add = [&](const Rect &r) { if (b.x1 > b.x2) b = r; else b = {min(b.x1, r.x1), min(b.y1, r.y1), max(b.x2, r.x2), max(b.y2, r.y2)}; };
    auto s = x.s.find(key); if (s != x.s.end()) for (auto &r : s->second) add(r);
    for (auto &q : x.ref) if (q.cell >= 0) if (const Rect *r = cell_box(q.cell, key)) for (int i = 0; i < q.nx; i += max(1, q.nx - 1)) for (int j = 0; j < q.ny; j += max(1, q.ny - 1)) add(Trans().then(q, i, j).box(*r));
    cells[c].box[key] = b; return b.x1 > b.x2 ? nullptr : &cells[c].box[key];
}
// Who drew a shape: 1 power grid (wires called VDD, VSS and vias made for the grid), 2 router (other wires, pins, its vias VIA_VIAnn), 4 cell
static char drawn_by(int cell) { auto &n = cells[cell].name; return n.compare(0, 4, "VIA_") ? 4 : n.size() == 9 && !n.compare(0, 7, "VIA_VIA") ? 2 : 1; }
struct Box { L x1, y1, x2, y2; };
static Box into(const Trans &t, const Rect &w) {                              // the window as the cell sees it that is placed with t
    auto back = [&](L u, L v, L &x, L &y) { u -= t.dx; v -= t.dy; switch (t.rot) { case 0: x = u; y = v; break; case 1: x = v; y = -u; break; case 2: x = -u; y = -v; break; default: x = -v; y = u; } if (t.mir) y = -y; };
    L a, b, c, d; back(w.x1, w.y1, a, b); back(w.x2, w.y2, c, d); return {min(a, c), min(b, d), max(a, c), max(b, d)};
}
// lo..hi: the placements i of an array, i * step beside the first one (b1..b2), that touch w1..w2
static void span(L b1, L b2, L w1, L w2, L step, int n, int &lo, int &hi) {
    auto up = [](L a, L d) { return a > 0 ? (a + d - 1) / d : -(-a / d); }; auto down = [](L a, L d) { return a >= 0 ? a / d : -((-a + d - 1) / d); };
    L p = 0, q = n - 1; if (!step) { if (b1 > w2 || b2 < w1) q = -1; } else if (step > 0) { p = max(p, up(w1 - b2, step)); q = min(q, down(w2 - b1, step)); } else { p = max(p, up(b1 - w2, -step)); q = min(q, down(b2 - w1, -step)); }
    lo = p; hi = q;
}
static void flatten(int c, const Trans &t, int key, const Rect &w, vector<Rect> &out, vector<char> *who = nullptr, char by = 0);
static void one_shape(int c, const Trans &t, int key, size_t n, const Rect &w, vector<Rect> &out, vector<char> *who, char by) {
    Rect k = t.box(cells[c].s[key][n]); if (k.x1 > w.x2 || k.x2 < w.x1 || k.y1 > w.y2 || k.y2 < w.y1) return; out.push_back({max(k.x1, w.x1), max(k.y1, w.y1), min(k.x2, w.x2), min(k.y2, w.y2)});
    if (who) { int id = by ? -1 : cells[c].net[key][n]; who->push_back(by ? by : id >= 0 && (names[id] == "VDD" || names[id] == "VSS") ? 1 : 2); }
}
static void one_ref(const Ref &r, const Trans &t, int key, const Rect &w, vector<Rect> &out, vector<char> *who, char by) {
    const Rect *b = r.cell >= 0 ? cell_box(r.cell, key) : nullptr; if (!b) return; int i0 = 0, i1 = r.nx - 1, j0 = 0, j1 = r.ny - 1;
    if ((L)r.nx * r.ny > 1) { Box v = into(t, w); Rect f = Trans().then(r, 0, 0).box(*b);
        if (!r.ay && !r.bx) { span(f.x1, f.x2, v.x1, v.x2, r.ax, r.nx, i0, i1); span(f.y1, f.y2, v.y1, v.y2, r.by, r.ny, j0, j1); }
        else if (!r.ax && !r.by) { span(f.y1, f.y2, v.y1, v.y2, r.ay, r.nx, i0, i1); span(f.x1, f.x2, v.x1, v.x2, r.bx, r.ny, j0, j1); } }
    for (int i = i0; i <= i1; i++) for (int j = j0; j <= j1; j++) flatten(r.cell, t.then(r, i, j), key, w, out, who, by || !who ? by : drawn_by(r.cell));
}
static void flatten(int c, const Trans &t, int key, const Rect &w, vector<Rect> &out, vector<char> *who, char by) {
    if (skip_cell[c]) return; const Rect *b = cell_box(c, key); if (!b) return; Rect q = t.box(*b); if (q.x1 > w.x2 || q.x2 < w.x1 || q.y1 > w.y2 || q.y2 < w.y1) return;
    auto s = cells[c].s.find(key); if (s != cells[c].s.end()) for (size_t n = 0; n < s->second.size(); n++) one_shape(c, t, key, n, w, out, who, by);
    for (auto &r : cells[c].ref) one_ref(r, t, key, w, out, who, by);
}
// The same for the top cell, for many small windows: its shapes and what is placed in it stand in a grid, one per layer
static void gather(int key, const Rect &w, vector<Rect> &out, vector<char> *who = nullptr) {
    if (top_cell < 0) return; Cell &c = cells[top_cell]; auto it = index_of.find(key);
    if (it == index_of.end()) { it = index_of.emplace(key, Index()).first; vector<Rect> v; auto s = c.s.find(key); if (s != c.s.end()) for (size_t n = 0; n < s->second.size(); n++) { v.push_back(s->second[n]); it->second.what.push_back(n); }
        for (size_t n = 0; n < c.ref.size(); n++) { auto &q = c.ref[n]; const Rect *b = q.cell >= 0 ? cell_box(q.cell, key) : nullptr; if (!b) continue; Rect k = Trans().then(q, 0, 0).box(*b);
            for (int i = 0; i < 2; i++) for (int j = 0; j < 2; j++) { Rect m = Trans().then(q, i * (q.nx - 1), j * (q.ny - 1)).box(*b); k = {min(k.x1, m.x1), min(k.y1, m.y1), max(k.x2, m.x2), max(k.y2, m.y2)}; }
            v.push_back(k); it->second.what.push_back(-1 - (L)n); }
        it->second.g.build(std::move(v)); }
    Index &x = it->second; vector<L> hit; x.g.query(w.x1, w.y1, w.x2, w.y2, [&](uint32_t k) { hit.push_back(x.what[k]); return false; }); std::sort(hit.begin(), hit.end()); hit.erase(std::unique(hit.begin(), hit.end()), hit.end());
    for (L n : hit) if (n >= 0) one_shape(top_cell, Trans(), key, n, w, out, who, 0); else if (!skip_cell[c.ref[-1 - n].cell]) one_ref(c.ref[-1 - n], Trans(), key, w, out, who, 0);
}

extern "C" {
// One layer of the open layout inside a window, merged. own: only shapes of the top cell itself
int gds_layer(int layer, int type, I x1, I y1, I x2, I y2) { vector<Rect> v; gather(layer << 16 | type, {x1, y1, x2, y2}, v); return put(combine(v, {}, OR)); }
int gds_extent(I *o) { bool any = false; for (auto &c : cells) for (auto &s : c.s) if (const Rect *b = cell_box(top_cell, s.first)) { if (!any) { o[0] = b->x1; o[1] = b->y1; o[2] = b->x2; o[3] = b->y2; any = true; } o[0] = min(o[0], b->x1); o[1] = min(o[1], b->y1); o[2] = max(o[2], b->x2); o[3] = max(o[3], b->y2); } return any; }

// for n boxes: who drew the shapes of this layer that touch them (sum of 1 power grid, 2 router, 4 cells)
void origins(int layer, int type, I x1, I y1, I x2, I y2, const I *boxes, L n, I margin, unsigned char *out) {
    vector<Rect> v; vector<char> who; gather(layer << 16 | type, {x1, y1, x2, y2}, v, &who); Grid g; g.build(std::move(v));
    for (L i = 0; i < n; i++) { const I *b = boxes + 4 * i; out[i] = 0; g.query((L)b[0] - margin, (L)b[1] - margin, (L)b[2] + margin, (L)b[3] + margin, [&](uint32_t k) { out[i] |= who[k]; return false; }); }
}
// wires of the top cell inside a window that have a name: rectangle and number of the name
L named(int layer, int type, I x1, I y1, I x2, I y2, I *o) {
    L n = 0; if (top_cell < 0) return 0; Cell &c = cells[top_cell]; auto s = c.s.find(layer << 16 | type); if (s == c.s.end()) return 0; auto &id = c.net[layer << 16 | type];
    for (size_t i = 0; i < s->second.size(); i++) { Rect &r = s->second[i]; if (id[i] < 0 || r.x1 > x2 || r.x2 < x1 || r.y1 > y2 || r.y2 < y1) continue; if (o) { memcpy(o + 5 * n, &r, 16); o[5 * n + 4] = id[i]; } n++; }
    return n;
}
int name_count() { return names.size(); }
const char *name_text(int i) { return names[i].c_str(); }

void drop(int h) { delete objs[h]; objs[h] = nullptr; freed.push_back(h); }
int kind(int h) { Obj *o = objs[h]; return o->r ? 0 : o->e ? 1 : o->p ? 2 : 3; }
L size(int h) { Obj *o = objs[h]; return o->r ? o->r->np : o->e ? o->e->e.size() : o->p ? o->p->p.size() : o->q->ncl; }
L rect_count(int h) { return objs[h]->r->r.size(); }
L region_area(int h) { L a = 0; for (auto &r : objs[h]->r->r) a += (L)(r.x2 - r.x1) * (r.y2 - r.y1); return a; }
int from_rects(const I *v, L n) { vector<Rect> r(n); memcpy((void *)r.data(), v, n * sizeof(Rect)); return put(combine(r, {}, OR)); }
int from_edges(const I *v, L n) { Edges *e = new Edges; for (L i = 0; i < n; i++) e->e.push_back({v[4 * i], v[4 * i + 1], v[4 * i + 2], v[4 * i + 3], -1}); return put(e); }

int region_bool(int a, int b, int op) { return put(combine(objs[a]->r->r, objs[b]->r->r, op)); }
int region_size(int h, I dx, I dy) {
    Region &a = *objs[h]->r; vector<Rect> v;
    if (dx >= 0 && dy >= 0) { for (auto &r : a.r) v.push_back({r.x1 - dx, r.y1 - dy, r.x2 + dx, r.y2 + dy}); return put(combine(v, {}, OR)); }
    dx = -dx; dy = -dy;                                                    // shrink: away with everything near an edge
    for (auto &q : a.e) { Rect b = box_of(q); if (q.horizontal() ? dy == 0 : dx == 0) continue; v.push_back({b.x1 - dx, b.y1 - dy, b.x2 + dx, b.y2 + dy}); }
    return put(combine(a.r, v, SUB));
}
static int by_value(Region &a, const vector<double> &v, double lo, double hi, int inv) { vector<char> k(a.np); for (I i = 0; i < a.np; i++) k[i] = (v[i] >= lo && v[i] < hi) != (bool)inv; return put(pick(a, k)); }
int region_area_filter(int h, double lo, double hi, int inv) { Region &a = *objs[h]->r; vector<double> v(a.np, 0); for (size_t i = 0; i < a.r.size(); i++) v[a.pid[i]] += (double)(a.r[i].x2 - a.r[i].x1) * (a.r[i].y2 - a.r[i].y1); return by_value(a, v, lo, hi, inv); }
int region_box_filter(int h, int height, double lo, double hi, int inv) { Region &a = *objs[h]->r; vector<double> l(a.np, 1e18), u(a.np, -1e18), v(a.np);
    for (size_t i = 0; i < a.r.size(); i++) { I p = a.pid[i]; l[p] = min(l[p], (double)(height ? a.r[i].y1 : a.r[i].x1)); u[p] = max(u[p], (double)(height ? a.r[i].y2 : a.r[i].x2)); }
    for (I i = 0; i < a.np; i++) v[i] = u[i] - l[i]; return by_value(a, v, lo, hi, inv); }
int region_edges(int h) { Edges *e = new Edges; e->e = objs[h]->r->e; return put(e); }
int region_corners(int h) {                                                // concave corners as boxes of 2 x 2 units
    Region &a = *objs[h]->r; vector<Rect> v; std::unordered_map<uint64_t, vector<I>> at; auto key = [](I x, I y) { return (uint64_t)(uint32_t)x << 32 | (uint32_t)y; };
    for (size_t i = 0; i < a.e.size(); i++) at[key(a.e[i].x1, a.e[i].y1)].push_back(i);
    for (auto &q : a.e) for (I j : at[key(q.x2, q.y2)]) { auto &n = a.e[j]; if (n.pid != q.pid || n.horizontal() == q.horizontal()) continue;
        L z = (L)(q.x2 - q.x1) * (n.y2 - n.y1) - (L)(q.y2 - q.y1) * (n.x2 - n.x1); if (z > 0) v.push_back({q.x2 - 1, q.y2 - 1, q.x2 + 1, q.y2 + 1}); }
    return put(combine(v, {}, OR));
}
int region_holes(int h, int lo, int hi, int fill) {                         // fill: the holes; else the polygons with lo to hi of them (hi < 0: no limit)
    Region &a = *objs[h]->r; vector<Rect> box(a.np, Rect{INT32_MAX, INT32_MAX, INT32_MIN, INT32_MIN}); vector<vector<Rect>> of(a.np); vector<I> n(a.np, 0); vector<Rect> all;
    for (size_t i = 0; i < a.r.size(); i++) { Rect &b = box[a.pid[i]], &r = a.r[i]; b = {min(b.x1, r.x1), min(b.y1, r.y1), max(b.x2, r.x2), max(b.y2, r.y2)}; of[a.pid[i]].push_back(r); }
    vector<char> k(a.np, 0);
    for (I i = 0; i < a.np; i++) { if (of[i].size() >= 3) { Rect b = box[i]; std::unique_ptr<Region> c(combine({{b.x1 - 1, b.y1 - 1, b.x2 + 1, b.y2 + 1}}, of[i], SUB, false)); vector<char> out(c->np, 0);
            for (size_t j = 0; j < c->r.size(); j++) if (c->r[j].x1 < b.x1 || c->r[j].y1 < b.y1 || c->r[j].x2 > b.x2 || c->r[j].y2 > b.y2) out[c->pid[j]] = 1;
            for (I j = 0; j < c->np; j++) n[i] += !out[j]; for (size_t j = 0; j < c->r.size(); j++) if (!out[c->pid[j]]) all.push_back(c->r[j]); }
        k[i] = n[i] >= lo && (hi < 0 || n[i] <= hi); }
    return put(fill ? combine(all, {}, OR) : pick(a, k));
}
int region_check(int a, int b, int what, I d, int euclid, int shield, int filter) {
    Region &A = *objs[a]->r, &B = *objs[b]->r; Pairs *o = new Pairs; vector<std::pair<I, I>> who;
    check(A.e, B.e, B.edges(), what >= SEPARATION && shield ? &A.edges() : nullptr, {what, d, (bool)euclid, (bool)shield}, true, *o, filter ? &who : nullptr);
    if (filter) filter_rectangles(A, *o, who, filter);
    once(*o); return put(o);
}
int region_width_not(int h, I d, int euclid) {                              // edges whose opposite edge is not exactly d away (projection)
    Region &a = *objs[h]->r; Edges *o = new Edges; Pairs p, q; vector<std::pair<I, I>> who; check(a.e, a.e, a.edges(), nullptr, {WIDTH, d, (bool)euclid, true}, true, p);
    for (auto &x : p.p) { o->e.push_back(x.a); o->e.push_back(x.b); }
    check(a.e, a.e, a.edges(), nullptr, {WIDTH, d + 1, (bool)euclid, true}, true, q, &who); vector<vector<std::pair<I, I>>> near(a.e.size());
    for (size_t i = 0; i < q.p.size(); i++) { Line s = line(q.p[i].a), t = line(q.p[i].b); near[who[i].first].push_back({s.lo, s.hi}); near[who[i].second].push_back({t.lo, t.hi}); }
    // the lines between the ends of a pair count as edges here: the end of a bar and the inside of a bend are right too
    vector<Edge> ends; for (auto &x : q.p) { Rect s = box_of(x.a), t = box_of(x.b); for (Edge e : {Edge{s.x1, s.y1, t.x1, t.y1, x.a.pid}, Edge{s.x2, s.y2, t.x2, t.y2, x.a.pid}}) if (e.x1 != e.x2 || e.y1 != e.y2) { ends.push_back(e); ends.push_back({e.x2, e.y2, e.x1, e.y1, e.pid}); } }
    Grid ge = grid_of(ends); Pairs r; who.clear(); check(a.e, ends, ge, nullptr, {WIDTH, d + 1, (bool)euclid, false}, true, r, &who);
    for (size_t i = 0; i < r.p.size(); i++) { Line s = line(r.p[i].a); near[who[i].first].push_back({s.lo, s.hi}); }
    for (size_t i = 0; i < a.e.size(); i++) { Line l = line(a.e[i]); auto &v = near[i]; std::sort(v.begin(), v.end()); I y = l.lo; for (auto &s : v) { if (s.first > y) o->e.push_back(cut(l, y, s.first, a.e[i].pid)); y = max(y, s.second); } if (y < l.hi) o->e.push_back(cut(l, y, l.hi, a.e[i].pid)); }
    return put(o);
}
int edges_check(int a, int b, int what, I d, int euclid) { Pairs *o = new Pairs; const auto &B = edges_of(b); Grid g = grid_of(B); check(edges_of(a), B, g, nullptr, {what, d, (bool)euclid, false}, false, *o); once(*o); return put(o); }

// Polygons, edges or clusters of pairs of the first object that touch or overlap something of the second. When a sloping quad
// and a polygon share a single point, KLayout's answer depends on the orientation; here it never takes a marker away.
int interacting(int h, int g, int inv) {
    Obj *a = objs[h], *b = objs[g]; auto meet = [&](const Quad &q, const Rect &r) { Quad k = quad_of(r); if (apart(q.x, q.y, 4, k.x, k.y, 4)) return false; bool point = false; if (inv) part(q, r, &point); return !point; };
    auto near = [&](const Quad &q, int n) {      // n = 4: polygon, 2: edge
        Rect r = box_of(q); if (b->r) return b->r->rects().query(r.x1, r.y1, r.x2, r.y2, [&](I i) { if (n == 4) return meet(q, b->r->r[i]); Quad k = quad_of(b->r->r[i]); return !apart(q.x, q.y, n, k.x, k.y, 4); });
        return false; };
    if (a->e) { Edges *o = new Edges; for (auto &q : a->e->e) { Quad k{{q.x1, q.x2, q.x2, q.x1}, {q.y1, q.y2, q.y2, q.y1}}; if (near(k, 2) != (bool)inv) o->e.push_back(q); } return put(o); }
    if (a->r) { vector<char> hit(a->r->np, 0); const Grid &gr = a->r->rects(); auto &pid = a->r->pid;
        auto mark = [&](const Rect &r) { gr.query(r.x1, r.y1, r.x2, r.y2, [&](I i) { hit[pid[i]] = 1; return false; }); };
        if (b->r) for (auto &r : b->r->r) mark(r); else if (b->e) for (auto &q : b->e->e) mark(box_of(q));
        else for (auto &q : b->q->q) { Rect r = box_of(q); gr.query(r.x1, r.y1, r.x2, r.y2, [&](I i) { if (meet(q, a->r->r[i])) hit[pid[i]] = 1; return false; }); }
        if (inv) for (auto &v : hit) v = !v; return put(pick(*a->r, hit)); }
    Quads *o = new Quads; const vector<I> &group = inv ? a->q->tight : a->q->cl; vector<char> hit(a->q->q.size() + 1, 0); Grid ge; if (b->e) ge = grid_of(b->e->e);
    for (size_t i = 0; i < a->q->q.size(); i++) { auto &q = a->q->q[i]; bool t; if (b->e) { Rect r = box_of(q); t = ge.query(r.x1, r.y1, r.x2, r.y2, [&](I j) { auto &w = b->e->e[j]; L x[2] = {w.x1, w.x2}, y[2] = {w.y1, w.y2}; return !apart(q.x, q.y, 4, x, y, 2); }); } else t = near(q, 4); if (t) hit[group[i]] = 1; }
    for (size_t i = 0; i < a->q->q.size(); i++) if ((bool)hit[group[i]] != (bool)inv) o->q.push_back(a->q->q[i]);
    cluster(*o); return put(o);
}
int edges_region(int h, int g, int outside) {                               // parts of edges inside (with the border) or outside a region
    Edges *o = new Edges; Region &r = *objs[g]->r; const Grid &gr = r.rects(); vector<std::pair<I, I>> v;
    for (auto &q : merged(edges_of(h))) { Line l = line(q); Rect b = box_of(q); v.clear(); gr.query(b.x1, b.y1, b.x2, b.y2, [&](I i) { auto &k = r.r[i]; I lo = max(l.lo, l.h ? k.x1 : k.y1), hi = min(l.hi, l.h ? k.x2 : k.y2); if (lo < hi) v.push_back({lo, hi}); return false; });
        std::sort(v.begin(), v.end()); size_t n = 0; for (auto &s : v) { if (n && s.first <= v[n - 1].second) v[n - 1].second = max(v[n - 1].second, s.second); else v[n++] = s; } v.resize(n);
        if (!outside) for (auto &s : v) o->e.push_back(cut(l, s.first, s.second, q.pid));
        else { I y = l.lo; for (auto &s : v) { if (s.first > y) o->e.push_back(cut(l, y, s.first, q.pid)); y = max(y, s.second); } if (y < l.hi) o->e.push_back(cut(l, y, l.hi, q.pid)); } }
    return put(o);
}
int edges_edges(int h, int g, int outside) {                                // parts of edges that lie on (or not on) edges of the other set
    Edges *o = new Edges; vector<Edge> B = merged(edges_of(g)); Grid gr = grid_of(B); vector<std::pair<I, I>> v;
    for (auto &q : merged(edges_of(h))) { Line l = line(q); Rect b = box_of(q); v.clear(); gr.query(b.x1, b.y1, b.x2, b.y2, [&](I i) { Line k = line(B[i]); if (k.h == l.h && k.c == l.c && max(k.lo, l.lo) < min(k.hi, l.hi)) v.push_back({max(k.lo, l.lo), min(k.hi, l.hi)}); return false; });
        std::sort(v.begin(), v.end()); I y = l.lo; for (auto &s : v) { if (outside) { if (s.first > y) o->e.push_back(cut(l, y, s.first, q.pid)); } else o->e.push_back(cut(l, max(y, s.first), s.second, q.pid)); y = max(y, s.second); } if (outside && y < l.hi) o->e.push_back(cut(l, y, l.hi, q.pid)); }
    return put(o);
}
int edges_add(int h, int g) { Edges *o = new Edges; o->e = edges_of(h); auto &b = edges_of(g); o->e.insert(o->e.end(), b.begin(), b.end()); return put(o); }
int edges_length(int h, double lo, double hi, int inv) { Edges *o = new Edges; for (auto &q : merged(edges_of(h))) { double l = std::fabs((double)q.x2 - q.x1) + std::fabs((double)q.y2 - q.y1); if ((l >= lo && l < hi) != (bool)inv) o->e.push_back(q); } return put(o); }
int edges_angle(int h, int horizontal) { Edges *o = new Edges; for (auto &q : edges_of(h)) if (q.horizontal() == (bool)horizontal) o->e.push_back(q); return put(o); }
int edges_out(int h, I d) { vector<Rect> v; for (auto &q : merged(edges_of(h))) { Rect b = box_of(q); int in = interior(line(q)); if (q.horizontal()) v.push_back(in > 0 ? Rect{b.x1, b.y1 - d, b.x2, b.y1} : Rect{b.x1, b.y1, b.x2, b.y1 + d}); else v.push_back(in > 0 ? Rect{b.x1 - d, b.y1, b.x1, b.y2} : Rect{b.x1, b.y1, b.x1 + d, b.y2}); } return put(combine(v, {}, OR)); }
int pairs_angle(int h, int horizontal) { Pairs *o = new Pairs; for (auto &q : objs[h]->p->p) { bool fits = false; for (auto &e : {q.a, q.b}) fits |= horizontal ? e.y1 == e.y2 : e.x1 == e.x2; if (fits) o->p.push_back(q); } return put(o); }    // a corner point has every angle
int pairs_edges(int h) { Edges *o = new Edges; for (auto &q : objs[h]->p->p) for (auto &x : {q.a, q.b}) if (x.x1 != x.x2 || x.y1 != x.y2) o->e.push_back(x); return put(o); }
int pairs_polygons(int h) {                                                // upright ones: a region; else quads
    auto &P = objs[h]->p->p; bool up = true; for (auto &q : P) { Rect a = box_of(q.a), b = box_of(q.b); up &= q.a.horizontal() && q.b.horizontal() ? a.x1 == b.x1 && a.x2 == b.x2 : a.y1 == b.y1 && a.y2 == b.y2; }
    if (up) { vector<Rect> v; for (auto &q : P) { Rect a = box_of(q.a), b = box_of(q.b); v.push_back({min(a.x1, b.x1), min(a.y1, b.y1), max(a.x2, b.x2), max(a.y2, b.y2)}); } return put(combine(v, {}, OR)); }
    Quads *o = new Quads; for (auto &q : P) { Rect a = box_of(q.a), b = box_of(q.b); Quad k{{a.x1, a.x2, b.x2, b.x1}, {a.y1, a.y2, b.y2, b.y1}}; L A = 0; for (int i = 0; i < 4; i++) A += (k.x[i] - k.x[0]) * (k.y[(i + 1) % 4] - k.y[0]) - (k.x[(i + 1) % 4] - k.x[0]) * (k.y[i] - k.y[0]); if (A) o->q.push_back(k); }
    cluster(*o); return put(o);
}
int quads_not(int h, int g) { Quads *o = new Quads; Region &r = *objs[g]->r; for (auto &q : objs[h]->q->q) { double A = 0; for (int i = 0; i < 4; i++) A += (double)(q.x[i] - q.x[0]) * (q.y[(i + 1) % 4] - q.y[0]) - (double)(q.x[(i + 1) % 4] - q.x[0]) * (q.y[i] - q.y[0]); A = std::fabs(A) / 2; Rect b = box_of(q); r.rects().query(b.x1, b.y1, b.x2, b.y2, [&](I i) { A -= part(q, r.r[i]); return false; }); if (A > 1) o->q.push_back(q); } cluster(*o); return put(o); }

// ---------------------------------------------------------------- reading results
L get_rects(int h, I *o) { auto &r = *objs[h]->r; if (o) for (size_t i = 0; i < r.r.size(); i++) { memcpy(o + 5 * i, &r.r[i], 16); o[5 * i + 4] = r.pid[i]; } return r.r.size(); }
L get_edges(int h, I *o) { auto &e = edges_of(h); if (o) memcpy(o, e.data(), e.size() * sizeof(Edge)); return e.size(); }
L get_pairs(int h, I *o) { auto &p = objs[h]->p->p; if (o) memcpy(o, p.data(), p.size() * sizeof(Pair)); return p.size(); }
L get_quads(int h, I *o) { auto &q = *objs[h]->q; if (o) for (size_t i = 0; i < q.q.size(); i++) { for (int k = 0; k < 4; k++) { o[9 * i + 2 * k] = q.q[i].x[k]; o[9 * i + 2 * k + 1] = q.q[i].y[k]; } o[9 * i + 8] = q.cl[i]; } return q.q.size(); }

// ---------------------------------------------------------------- nets of the open layout: merged metals joined by vias
static vector<std::unique_ptr<Region>> metal; static vector<I> first; static Union nets; static vector<Text> labels;
// Release the per-layer spatial indices after the last net lookup. Keep
// the GDS available for further, independent extraction or geometry queries.
void net_release() {
    metal.clear(); first.clear(); decltype(nets.p)().swap(nets.p);
}
// metals: GDS layers from bottom to top; vias[i] lies between metals[i] and metals[i + 1]. extra: rectangles (index of the metal,
// box) for blocks that are only an outline. Returns the number of polygons; bad: vias without metal below or above
L net_extract(const I *metals, const I *vias, int n, const I *extra, L ne, I *bad) {
    metal.clear(); first.clear(); nets.p.clear(); Rect all{INT32_MIN, INT32_MIN, INT32_MAX, INT32_MAX}; vector<vector<Rect>> more(n);
    for (L i = 0; i < ne; i++) more[extra[5 * i]].push_back({extra[5 * i + 1], extra[5 * i + 2], extra[5 * i + 3], extra[5 * i + 4]});
    for (int k = 0; k < n; k++) {
        auto &v = more[k]; flatten(top_cell, Trans(), metals[k] << 16, all, v);
        metal.emplace_back(combine(v, {}, OR)); vector<Rect>().swap(v);
        Region &m = *metal.back();
        // Only the connectivity engine owns these regions. It queries rectangles
        // and polygon IDs, so discard edges and let the grid own the rectangles.
        vector<Edge>().swap(m.e);
        m.gr.reset(new Grid); m.gr->build(std::move(m.r));
        first.push_back(nets.p.size()); for (I i = 0; i < m.np; i++) nets.add();
    }
    for (int k = 0; k + 1 < n; k++) { vector<Rect> v; flatten(top_cell, Trans(), vias[k] << 16, all, v); bad[k] = 0;
        for (auto &r : v) { I at[2] = {-1, -1}; for (int s = 0; s < 2; s++) { Region &m = *metal[k + s]; m.rects().query(r.x1 + 1, r.y1 + 1, r.x2 - 1, r.y2 - 1, [&](I i) { I p = first[k + s] + m.pid[i]; if (at[s] >= 0) nets.join(at[s], p); at[s] = p; return false; }); }
            if (at[0] < 0 || at[1] < 0) bad[k]++; else nets.join(at[0], at[1]); } }
    return nets.p.size();
}
int net_at(int k, I x, I y) { int hit = -1; Region &m = *metal[k]; m.rects().query(x, y, x, y, [&](I i) { hit = nets.find(first[k] + m.pid[i]); return true; }); return hit; }
// Macros with a layout of their own (left out by gds_skip): shapes of this level that touch metal inside one of them which is no pin.
// pins: metal, box, as extra in net_extract. o, per contact: number of the instance, metal, box of the shape. Returns how many.
L inside(const I *metals, int n, const I *pins, L np, I *o) {
    vector<vector<Rect>> v(n); vector<Grid> pin(n); L found = 0; for (L i = 0; i < np; i++) v[pins[5 * i]].push_back({pins[5 * i + 1], pins[5 * i + 2], pins[5 * i + 3], pins[5 * i + 4]});
    for (int k = 0; k < n; k++) pin[k].build(std::move(v[k]));
    auto &refs = cells[top_cell].ref;
    for (size_t i = 0; i < refs.size(); i++) { int c = refs[i].cell; if (c < 0 || !skip_cell[c]) continue; Trans t = Trans().then(refs[i], 0, 0);
        for (int k = 0; k < n; k++) { int key = metals[k] << 16; const Rect *b = cell_box(c, key); if (!b) continue; Rect w = t.box(*b); vector<Rect> mine, its; flatten(top_cell, Trans(), key, w, mine); if (mine.empty()) continue;
            skip_cell[c] = 0; flatten(c, t, key, w, its); skip_cell[c] = 1; Grid g; g.build(std::move(its));
            for (auto &m : mine) if (g.query(m.x1, m.y1, m.x2, m.y2, [&](uint32_t j) { const Rect &r = g.box[j]; return !pin[k].query(r.x1, r.y1, r.x2, r.y2, [](uint32_t) { return true; }); })) {
                if (o) { I q[6] = {(I)i, k, m.x1, m.y1, m.x2, m.y2}; memcpy(o + 6 * found, q, 24); } found++; } } }
    return found;
}
// Pins of cell c (metal, box in units of the cell) and the drawn metal of that cell with everything below it: bare = area of each that is not
// covered. Returns how many are not covered completely; -1 when the cell has no layout at all (a memory is only an outline).
L bare_pins(int c, const I *metals, int n, const I *pins, L np, L *bare) {
    bool any = false; L bad = 0; char was = skip_cell[c]; skip_cell[c] = 0; Rect all{INT32_MIN, INT32_MIN, INT32_MAX, INT32_MAX};
    // Check the layers with pins first. A pinless layer can only
    // distinguish an outline from a cell with drawn but misplaced metal.
    vector<char> needed(n);
    for (L i = 0; i < np; i++) if (pins[5*i] >= 0 && pins[5*i] < n) needed[pins[5*i]] = 1;
    for (int pass = 0; pass < 2; pass++) for (int k = 0; k < n; k++) {
        if (pass == 0 ? !needed[k] : (any || needed[k])) continue;
        vector<Rect> v; flatten(c, Trans(), metals[k] << 16, all, v); any |= !v.empty();
        if (!needed[k]) continue;
        Grid g; g.build(std::move(v));
        for (L i = 0; i < np; i++) { const I *p = pins + 5 * i; if (p[0] != k) continue; vector<Rect> in; vector<I> xs{p[1], p[3]}; L got = 0;
            g.query(p[1], p[2], p[3], p[4], [&](uint32_t j) { const Rect &r = g.box[j]; Rect q{max(r.x1, p[1]), max(r.y1, p[2]), min(r.x2, p[3]), min(r.y2, p[4])}; if (q.x1 < q.x2 && q.y1 < q.y2) { in.push_back(q); xs.push_back(q.x1); xs.push_back(q.x2); } return false; });
            std::sort(xs.begin(), xs.end()); std::sort(in.begin(), in.end(), [](const Rect &a, const Rect &b) { return a.y1 < b.y1; });
            for (size_t s = 0; s + 1 < xs.size(); s++) { if (xs[s] == xs[s + 1]) continue; I y = p[2]; for (auto &r : in) if (r.x1 <= xs[s] && r.x2 >= xs[s + 1] && r.y2 > y) { got += (L)(r.y2 - max(y, r.y1)) * (xs[s + 1] - xs[s]); y = r.y2; } }
            bare[i] = (L)(p[3] - p[1]) * (p[4] - p[2]) - got; bad += bare[i] > 0; } }
    skip_cell[c] = was; return any ? bad : -1;
}
// A number that stands for all drawn shapes (datatype 0) of a cell with everything below it. Order and names of cells do not count, only an
// outline without a layout is known by its name; what stands there twice counts once. The same block has the same number in its own file and in the file of the level above.
static uint64_t mark_of(int c, std::unordered_map<int, uint64_t> &known) {
    auto it = known.find(c); if (it != known.end()) return it->second; Cell &x = cells[c]; vector<uint64_t> v;
    for (auto &s : x.s) if (!(s.first & 0xFFFF)) for (auto &r : s.second) v.push_back(mix(mix(mix(s.first, (uint64_t)(uint32_t)r.x1 << 32 | (uint32_t)r.y1), (uint64_t)(uint32_t)r.x2 << 32 | (uint32_t)r.y2), 7));
    for (auto &q : x.ref) { uint64_t k = q.cell < 0 ? 5 : mark_of(q.cell, known); for (int i = 0; i < q.nx; i++) for (int j = 0; j < q.ny; j++) v.push_back(mix(mix(k, (uint64_t)(uint32_t)(q.dx + i * q.ax + j * q.bx) << 32 | (uint32_t)(q.dy + i * q.ay + j * q.by)), q.rot * 2 + q.mir)); }
    uint64_t h = 1; if (v.empty()) for (char s : x.name) h = mix(h, (unsigned char)s);
    std::sort(v.begin(), v.end()); v.erase(std::unique(v.begin(), v.end()), v.end()); for (auto w : v) h += w; return known[c] = h;
}
// Every place of cell c in the top cell, also inside other cells: box of all its layers of datatype 0. Returns how many; top: its highest metal, M2 (20) to M9 (90)
static L places_of(int in, const Trans &t, int c, const Rect &b, I *o, L n) {
    if (in == c) { if (o) { Rect k = t.box(b); memcpy(o + 4 * n, &k, 16); } return n + 1; }
    for (auto &r : cells[in].ref) if (r.cell >= 0) for (int i = 0; i < r.nx; i++) for (int j = 0; j < r.ny; j++) n = places_of(r.cell, t.then(r, i, j), c, b, o, n);
    return n;
}
L gds_places(int c, I *o, I *top) {
    Rect b{INT32_MAX, INT32_MAX, INT32_MIN, INT32_MIN}; *top = 0; std::set<int> keys; for (auto &x : cells) for (auto &s : x.s) keys.insert(s.first);
    for (int k : keys) if (!(k & 0xFFFF)) if (const Rect *r = cell_box(c, k)) { b = {min(b.x1, r->x1), min(b.y1, r->y1), max(b.x2, r->x2), max(b.y2, r->y2)}; if ((k >> 16) % 10 == 0 && k >> 16 >= 20 && k >> 16 <= 90) *top = max(*top, k >> 16); }
    return places_of(top_cell, Trans(), c, b, o, 0);
}
uint64_t gds_mark(int c) { static std::unordered_map<int, uint64_t> known; known.clear(); return mark_of(c < 0 ? top_cell : c, known); }
// instances of the top cell: cell, name, dx, dy, rotation, mirror
L instances(I *o) { auto &v = cells[top_cell].ref; if (o) for (size_t i = 0; i < v.size(); i++) { I k[6] = {v[i].cell, v[i].name, v[i].dx, v[i].dy, v[i].rot, v[i].mir}; memcpy(o + 6 * i, k, 24); } return v.size(); }
// labels of a cell on layer/type, cell -1: the top cell
L label_count(int c) { return cells[c < 0 ? top_cell : c].text.size(); }
const char *label(int c, int i, I *o) { Text &t = cells[c < 0 ? top_cell : c].text[i]; o[0] = t.layer; o[1] = t.type; o[2] = t.x; o[3] = t.y; return t.s.c_str(); }
// the net under every label (metal, x, y of the cell) of every instance: n labels of cell c in l; result: instance, label, net
L label_nets(int c, const I *l, L n, I *o) { L k = 0; auto &v = cells[top_cell].ref; for (size_t i = 0; i < v.size(); i++) if (v[i].cell == c && v[i].name >= 0) for (L j = 0; j < n; j++) { if (o) { L x, y; Trans().then(v[i], 0, 0).pt(l[3 * j + 1], l[3 * j + 2], x, y); o[3 * k] = i; o[3 * k + 1] = j; o[3 * k + 2] = net_at(l[3 * j], x, y); } k++; } return k; }
// the net of every named wire of the top cell on metal k: name, net, box
L wire_nets(int k, int layer, I *o) { L n = 0; Cell &c = cells[top_cell]; auto s = c.s.find(layer << 16); if (s == c.s.end()) return 0; auto &id = c.net[layer << 16]; for (size_t i = 0; i < s->second.size(); i++) if (id[i] >= 0) { if (o) { Rect &r = s->second[i]; I q[6] = {id[i], net_at(k, r.x1 + (r.x2 - r.x1) / 2, r.y1 + (r.y2 - r.y1) / 2), r.x1, r.y1, r.x2, r.y2}; memcpy(o + 6 * n, q, 24); } n++; } return n; }
// polygons of a metal: net and box
L polygon_nets(int k, I *o) { Region &m = *metal[k]; if (o) { const auto &boxes = m.rects().box; for (I i = 0; i < m.np; i++) { I q[5] = {nets.find(first[k] + i), INT32_MAX, INT32_MAX, INT32_MIN, INT32_MIN}; memcpy(o + 5 * i, q, 20); } for (size_t i = 0; i < boxes.size(); i++) { I *q = o + 5 * m.pid[i]; const Rect &r = boxes[i]; q[1] = min(q[1], r.x1); q[2] = min(q[2], r.y1); q[3] = max(q[3], r.x2); q[4] = max(q[4], r.y2); } } return m.np; }
}
