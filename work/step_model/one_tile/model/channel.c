// One HBF channel over a list of layers, fixed time steps. Built and called by package_model.py.
//
// The same rules as rtl/weight_stage.sv: a group of weights whose tokens are there goes to
// tile A at link rate, any other group goes to an HBM ring and from there to tile B. Writes
// for the layer in work go before reads; with `yields`, writes for a later layer wait for the
// reads of the older one. The last `pins` experts of every layer live in HBM: they never come
// over the link, tile B reads them when the ring needs nothing. A part holds one of `slots` places from the
// request to the flash until it has been used; places become free in the order of the stream. With tiles = 1 a channel has one tile
// that takes from the link and from HBM in proportion to what is left of each in this layer; no circuit is built like that. Units: bytes and microseconds.
#include <stdlib.h>

#define NEVER 1e30
static double min(double a, double b) { return a < b ? a : b; }

typedef struct { int part; double bytes; } staged_t;

typedef struct {
    int layers, experts, flash, *todo;                  // experts of a layer, those that come from flash
    double *ready, *left, t, dt, gather, att_end;       // ready, left: per part, a layer has 2 x experts of them; attention runs until att_end
    const double *gaps;
    int gap;                                            // the attention gap that began last: the one before this layer
} work_t;

// position in the stream -> 2 x expert + (0: gate+up, 1: down): G0 G1 D0 G2 D1 ... D(n-1)
static int part_at(const work_t *w, long i) {
    int per = 2 * w->flash, L = i / per, j = i % per;
    int p = j == 0 ? 0 : j == per - 1 ? per - 1 : j % 2 ? j + 1 : j - 1;
    return L * 2 * w->experts + p;
}

static void finish(work_t *w, int p, double n) {
    int per = 2 * w->experts, L = p / per;
    w->left[p] -= n;
    if (w->left[p] >= 1) return;
    if (p % 2 == 0) w->ready[p + 1] = w->t + w->dt + w->gather;
    if (--w->todo[L] == 0 && L + 1 < w->layers) {
        w->att_end = w->t + w->dt + w->gaps[L + 1], w->gap = L + 1;
        for (int e = 0; e < w->experts; e++) w->ready[(L + 1) * per + 2 * e] = w->att_end;
    }
}

// Tile B reads up to b bytes of the oldest pinned experts whose tokens are there; returns what it read.
static double pinned(work_t *w, int *L, int per_s, double b) {
    int per = 2 * w->experts, open = 0;
    double sum = 0;
    for (int k = per_s; k < per; k++) {
        int p = *L * per + k;
        if (w->left[p] < 1) continue;
        open = 1;
        if (b - sum <= 0) break;
        if (w->ready[p] > w->t) continue;
        double n = min(b - sum, w->left[p]);
        sum += n;
        finish(w, p, n);
    }
    *L += !open;
    return sum;
}

// One tile for all: the part of its time that belongs to what lies in HBM, so that this and the rest of the stream end together. pos: bytes of the stream that are used
static double turn(const work_t *w, const staged_t *s, int n_s, const double *upto, double pos) {
    int per = 2 * w->experts, L = w->gap;
    double live = upto[(L + 1) * 2 * w->flash] - pos, hbm = 0;
    for (int k = 0; k < n_s && s[k].part / per <= L; k++) hbm += s[k].bytes;
    for (int k = 2 * w->flash; k < per; k++) hbm += w->left[L * per + k];
    return live <= 0 ? 1 : hbm / (live + hbm);
}

// size[2]: bytes of a part on this channel, grp[2]: bytes of a group. out: us per layer, share of the link, ring peak, share through HBM
// Reads and writes take turns on HBM: hbm[2] is its rate when it only reads and when it only writes, share[L] the part of its
// time that this stream may use while attention runs before layer L; in the rest of the time it has all of it.
int channel(const double *gaps, int layers, int experts, const double *size, const double *grp, int stage, int yields, int pins, int slots, const double *hbm,
            const double *share, double ring, double link, double tile, int tiles, double buf_cap, double gather, double dt, int warm, double *out) {
    long all = 2L * layers * experts, parts = 2L * layers * (experts - pins), i = 0;       // in the model, in the stream
    work_t w = {layers, experts, experts - pins, malloc(layers * sizeof(int)), malloc(all * sizeof(double)), malloc(all * sizeof(double)), 0, dt, gather, gaps[0], gaps, 0};
    staged_t *s = malloc(parts * sizeof(staged_t));
    double *marks = calloc(layers, sizeof(double)), *upto = malloc((parts + 1) * sizeof(double));    // upto[j]: bytes of the stream before part j
    long f = 0;                                         // oldest part of the stream that still has its place
    int n_s = 0, per = 2 * experts, per_s = per - 2 * pins, rc = 0, L_p = pins ? 0 : layers;      // L_p: oldest layer with pinned parts to do
    for (int L = 0; L < layers; L++) w.todo[L] = per;
    for (long p = 0; p < all; p++) w.ready[p] = p < per && p % 2 == 0 ? gaps[0] : NEVER, w.left[p] = size[p % 2];
    upto[0] = 0;
    for (long j = 0; j < parts; j++) upto[j + 1] = upto[j] + size[part_at(&w, j) % 2];
    const double rd = hbm[0], wr = hbm[1];
    double total = (double)layers * (experts - pins) * (size[0] + size[1]), buf = 0, arrived = 0, used = 0, peak = 0, through = 0, t_end = -1;
    double g_left = 0, p_left = size[0];
    int mode = 0;                                       // of the current group: 0 not known, 1 live, 2 to the ring

    while (i < parts || n_s || L_p < layers) {
        while (f < parts && w.left[part_at(&w, f)] < 1) f++;
        if (arrived < total) {                          // nothing is asked for that has no place
            double n = min(min(link * dt, buf_cap - buf), (f + slots < parts ? upto[f + slots] : total) - arrived);
            buf += n, arrived += n;
            if (arrived >= total - 1 && t_end < 0) t_end = w.t + dt;
        }
        double h = (w.t < w.att_end ? share[w.gap] : 1) * dt, a = tile * dt, b = a;      // h: time of HBM; a, b: bytes that tile A and tile B can take
        if (tiles == 1) a -= min(a * turn(&w, s, n_s, upto, i < parts ? upto[i + 1] - p_left : total), h * rd);
        const double a_all = a;
        if (yields && i < parts)                        // reads that hold up the next layer
            for (int k = 0; k < n_s; k++) {
                if (s[k].part / per == part_at(&w, i) / per || min(b, h) <= 0) break;
                if (w.ready[s[k].part] <= w.t && s[k].bytes > 0) {
                    double n = min(min(b, h * rd), s[k].bytes);
                    s[k].bytes -= n, b -= n, h -= n / rd, used -= n;
                    finish(&w, s[k].part, n);
                }
            }
        if (yields && i < parts)                        // and so do pinned experts of an older layer
            while (L_p < part_at(&w, i) / per && min(b, h) > 0) {
                int L = L_p;
                double n = pinned(&w, &L_p, per_s, min(b, h * rd));
                b -= n, h -= n / rd;
                if (n <= 0 && L == L_p) break;
            }
        while (i < parts && buf > 0) {
            int p = part_at(&w, i);
            if (g_left <= 0) g_left = min(grp[p % 2], p_left), mode = 0;
            if (!mode) {
                if (w.ready[p] <= w.t) mode = 1;
                else if (stage && used + g_left <= ring) {
                    mode = 2;
                    used += g_left;
                    if (used > peak) peak = used;
                    if (!n_s || s[n_s - 1].part != p) s[n_s++] = (staged_t){p, 0};
                } else break;
            }
            double n = min(min(buf, g_left), mode == 1 ? a : h * wr);
            if (n <= 0) break;
            buf -= n, g_left -= n, p_left -= n;
            if (mode == 1) a -= n, finish(&w, p, n);
            else h -= n / wr, through += n, s[n_s - 1].bytes += n;
            if (p_left < 1) {
                if (i % per_s == per_s - 1) marks[i / per_s] = w.t + dt;
                g_left = 0;
                if (++i < parts) p_left = size[part_at(&w, i) % 2];
            }
        }
        b = min(tiles == 1 ? b - (a_all - a) : b, h * rd);      // the rest of HBM feeds tile B, or the time that the stream has left
        for (int k = 0; k < n_s && b > 0; k++)
            if (w.ready[s[k].part] <= w.t && s[k].bytes > 0) {
                double n = min(b, s[k].bytes);
                s[k].bytes -= n, b -= n, used -= n;
                finish(&w, s[k].part, n);
            }
        int m = 0;
        for (int k = 0; k < n_s; k++)
            if (s[k].bytes > 0 || (i < parts && s[k].part == part_at(&w, i))) s[m++] = s[k];
        n_s = m;
        if (L_p < layers) pinned(&w, &L_p, per_s, b);
        if (!n_s && i >= parts && L_p >= layers) break;
        w.t += dt;
        if (w.t > 1e7) { rc = 1; break; }               // no progress
    }
    double layer = (experts - pins) * (size[0] + size[1]);
    if (warm) {
        double span = marks[layers - 1] - marks[warm - 1];
        out[0] = span / (layers - warm), out[1] = (layers - warm) * layer / link / span;
    } else
        out[0] = t_end / layers, out[1] = total / link / t_end;
    out[2] = peak, out[3] = through / total;
    free(w.todo), free(w.ready), free(w.left), free(s), free(marks), free(upto);
    return rc;
}
