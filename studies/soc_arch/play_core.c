// Plays the records of a gap: W waves, each a chain of K steps that wait for each other. Fluid: rates change only when something starts or ends.
// One step computes on the tiles at a time, the operands of the next one may load into the other bank meanwhile; one step runs on the vector tiles at a time; the activations of a wave leave beside its router.
// Writes of the nodes share the ways into the ports (WP bytes per us for all 64 ports). HBM: loads get up to their share k of the time of the ports, or what the ring leaves; the ring takes the rest up to its rate L until `cap` bytes are there.
#include <string.h>
#define N 16
#define INF 1e18
static double min2(double a, double b) { return a < b ? a : b; }
static double max2(double a, double b) { return a > b ? a : b; }
double play(int K, const int *res, const double *load, const double *comp, const double *last, const double *op, const double *st, const double *lk, const double *wb, double WP,
            int W, double lat, double act, int leave, double cap, double k, double RD, double WR, double L, double LINK, double *out)
{
    int pos[N] = {0}, busy[N] = {0}, tl = -1, tq = -1, tc = -1, tv = -1, ta = -1, done = 0;
    double ready[N], side[N], t = 0, x = 0, ld = 0, lo = 0, cc = 0, cs = 0, cl = 0, vc = 0, vb = 0, vl = 0, cw = 0, vw = 0, ar = 0, tb = 0, vbusy = 0;
    for (int w = 0; w < W; w++) ready[w] = lat, side[w] = act;
    for (int guard = 0; guard < 20000; guard++) {
        for (;;) {                                                      // start what can start
            int go = 0;
            if (tc < 0 && tq >= 0) { int p = pos[tq]; tc = tq; tq = -1; cc = comp[p]; cs = st[p]; cl = lk[p]; cw = wb[p]; go = 1; }
            if (tl < 0 && tq < 0 && (tc < 0 || cc <= last[pos[tc]] + 1e-9)) {
                int b = -1;
                for (int w = 0; w < W; w++) if (!busy[w] && pos[w] < K && !res[pos[w]] && ready[w] <= t + 1e-9 && (b < 0 || pos[w] > pos[b])) b = w;
                if (b >= 0) { tl = b; busy[b] = 1; ld = load[pos[b]]; lo = op[pos[b]]; go = 1; if (ld <= 1e-9 && lo <= 1) { tq = tl; tl = -1; } }
            }
            if (tv < 0) {
                int b = -1;
                for (int w = 0; w < W; w++) if (!busy[w] && pos[w] < K && res[pos[w]] && ready[w] <= t + 1e-9 && (b < 0 || pos[w] > pos[b])) b = w;
                if (b >= 0) { tv = b; busy[b] = 1; vc = comp[pos[b]]; vb = st[pos[b]]; vl = lk[pos[b]]; vw = wb[pos[b]]; go = 1; }
            }
            if (ta < 0) for (int w = 0; w < W; w++) if (side[w] > 0 && pos[w] >= leave && ready[w] <= t + 1e-9) { ta = w; ar = side[w]; side[w] = 0; go = 1; break; }
            if (!go) break;
        }
        done = tl < 0 && tq < 0 && tc < 0 && tv < 0 && ta < 0;
        for (int w = 0; w < W; w++) if (pos[w] < K || side[w] > 0) done = 0;
        if (done) break;
        double want[3] = { tl >= 0 && lo > 1 ? (ld > 1e-9 ? lo / ld : INF) : 0, tc >= 0 && cs > 1 ? (cc > 1e-9 ? cs / cc : INF) : 0, tv >= 0 && vb > 1 ? (vc > 1e-9 ? vb / vc : INF) : 0 }, got[3] = {0};
        double fill = x < cap - 1 ? L : 0, room = RD * max2(k, 1 - fill / WR), left = room, sum = 0;
        int open = (want[0] > 0) + (want[1] > 0) + (want[2] > 0), used[3] = {0};
        for (int n = open; n > 0; n--) {                                // who wants little gets it, the others share the rest
            int b = -1;
            for (int i = 0; i < 3; i++) if (want[i] > 0 && !used[i] && (b < 0 || want[i] < want[b])) b = i;
            used[b] = 1; got[b] = min2(want[b], left / n); left -= got[b]; sum += got[b];
        }
        if (fill > 0) fill = min2(L, WR * max2(0, 1 - sum / RD));
        int nl = (tc >= 0 && cl > 1) + (tv >= 0 && vl > 1);
        double rl = nl ? LINK / nl : 0, d = INF, rc = 0, rv = 0;
        if (tc >= 0 && cw > 1 && tv >= 0 && vw > 1) {                   // writes of the nodes into the ports: who wants little gets it, the other one the rest
            double a = cc > 1e-9 ? cw / cc : INF, b = vc > 1e-9 ? vw / vc : INF;
            if (a < b) { rc = min2(a, WP / 2); rv = min2(b, WP - rc); } else { rv = min2(b, WP / 2); rc = min2(a, WP - rv); }
        } else if (tc >= 0 && cw > 1) rc = WP; else if (tv >= 0 && vw > 1) rv = WP;
        if (tl >= 0) { if (ld > 1e-9) d = min2(d, ld); if (lo > 1) d = min2(d, lo / got[0]); }
        if (tc >= 0) { if (cc > 1e-9) d = min2(d, cc > last[pos[tc]] + 1e-9 ? cc - last[pos[tc]] : cc); if (cs > 1) d = min2(d, cs / got[1]); if (cl > 1) d = min2(d, cl / rl); if (cw > 1) d = min2(d, cw / rc); }
        if (tv >= 0) { if (vc > 1e-9) d = min2(d, vc); if (vb > 1) d = min2(d, vb / got[2]); if (vl > 1) d = min2(d, vl / rl); if (vw > 1) d = min2(d, vw / rv); }
        if (ta >= 0) d = min2(d, ar);
        if (fill > 0) d = min2(d, (cap - x) / fill);
        for (int w = 0; w < W; w++) if (ready[w] > t + 1e-9) d = min2(d, ready[w] - t);
        if (d >= INF) return -1;
        d = max2(d, 1e-7);
        t += d; x += fill * d; if (tc >= 0) tb += d; if (tv >= 0) vbusy += d;
        if (tl >= 0) { ld = max2(0, ld - d); lo -= got[0] * d; if (lo < 1) lo = 0; if (ld <= 1e-9 && lo <= 0) { tq = tl; tl = -1; } }
        if (tc >= 0) { cc = max2(0, cc - d); cs -= got[1] * d; cl -= rl * d; cw -= rc * d; if (cs < 1) cs = 0; if (cl < 1) cl = 0; if (cw < 1) cw = 0; if (cc <= 1e-9 && cs <= 0 && cl <= 0 && cw <= 0) { busy[tc] = 0; pos[tc]++; ready[tc] = t + lat; tc = -1; } }
        if (tv >= 0) { vc = max2(0, vc - d); vb -= got[2] * d; vl -= rl * d; vw -= rv * d; if (vb < 1) vb = 0; if (vl < 1) vl = 0; if (vw < 1) vw = 0; if (vc <= 1e-9 && vb <= 0 && vl <= 0 && vw <= 0) { busy[tv] = 0; pos[tv]++; ready[tv] = t + lat; tv = -1; } }
        if (ta >= 0) { ar -= d; if (ar <= 1e-9) ta = -1; }
    }
    out[0] = x < cap ? x : cap; out[1] = tb; out[2] = vbusy;
    return done ? t : -1;
}
