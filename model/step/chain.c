// Plays the work between two layers of experts. Built and called by chain.py.
//
// Some waves of tokens go through the same chain of records; every record waits for the one before it. Both units work in an order that
// is fixed before the step: wave w comes `lag` records behind wave w-1. So a record that takes less time never makes the whole longer.
// Rates change only when something starts or ends, so the time between two such events is one step of the loop.
//   attention tiles   work on one record at a time; the operands of the next one load beside it once its last round has begun
//   vector tiles      work on one record at a time
//   HBM               a record takes what its own speed needs; all of them together get the part `share` of its time while the ring
//                     fills, or more if the ring leaves it
//   ring              takes the flash stream until `cap` bytes are there
//   bridge, ports     the way to the other die and the writes into the HBM ports, shared by the records that use them
//   activations       leave for the experts wave by wave, beside the router scores
// Units: bytes and microseconds.
#define WAVES 16
#define NEVER 1e18
#define EPS 1e-9
static double min(double a, double b) { return a < b ? a : b; }
static double max(double a, double b) { return a > b ? a : b; }

typedef struct {
    double unit;                    // 0: attention tiles, 1: vector tiles
    double load, work, last;        // time to load the operands, to compute, and that of the last round
    double operands, data;          // bytes of HBM: before computing, and beside it (writes count as the reads that take the same time)
    double bridge, store;           // bytes to the other die, bytes written into the ports
} record_t;

typedef struct { int wave; double time, data, bridge, store, want, gets, way, port; } run_t;      // wave -1: nothing runs

static void begin(run_t *r, int wave, const record_t *c) {
    *r = (run_t){.wave = wave, .time = c->work, .data = c->data, .bridge = c->bridge, .store = c->store};
}
static int over(run_t *r) {         // less than a byte is nothing
    if (r->data < 1) r->data = 0;
    if (r->bridge < 1) r->bridge = 0;
    if (r->store < 1) r->store = 0;
    return r->time <= EPS && r->data + r->bridge + r->store <= 0;
}
static double needs(double bytes, double time) { return bytes <= 1 ? 0 : time > EPS ? bytes / time : NEVER; }

// The wave whose record is the next one of a unit in the fixed order, -1 if there is none. made: records of each wave that this unit has begun
static int next(int unit, int n, const record_t *rec, int waves, int lag, const int *made) {
    int best = -1, at = 0;
    for (int w = 0; w < waves; w++) {
        int k = made[w];
        while (k < n && (int)rec[k].unit != unit) k++;
        if (k < n && (best < 0 || k + lag * w < at)) best = w, at = k + lag * w;
    }
    return best;
}

// par: latency, activations of a wave (us), record behind which they leave, then rates: read, write, stream, bridge, store
// out: time, bytes in the ring, busy time of attention tiles, vector tiles, HBM, bridge. Returns 1 if nothing moves
static int play(int n, const record_t *rec, int waves, const double *par, double cap, double share, int lag, double *out) {
    const double lat = par[0], act = par[1], rd = par[3], wr = par[4], stream = par[5], bridge = par[6], store = par[7];
    const int leave = (int)par[2];
    int pos[WAVES] = {0}, busy[WAVES] = {0}, made[2][WAVES] = {{0}}, loads = -1, waits = -1, leaves = -1;           // waits: loaded, but the tiles are not free yet
    double ready[WAVES], side[WAVES], t = 0, ring = 0, l_time = 0, l_data = 0, a_left = 0;
    double b_tile = 0, b_vec = 0, b_hbm = 0, b_way = 0;
    run_t run[2] = {{.wave = -1}, {.wave = -1}}, *tile = &run[0], *vec = &run[1];
    if (waves > WAVES) return 1;
    for (int w = 0; w < waves; w++) ready[w] = lat, side[w] = act;

    for (int guard = 0; guard < 40000; guard++) {
        for (int go = 1; go;) {                                         // start what can start, end what takes no time
            go = 0;
            for (int u = 0; u < 2; u++)
                if (run[u].wave >= 0 && over(&run[u])) {
                    int w = run[u].wave;
                    busy[w] = 0, pos[w]++, ready[w] = t + lat, run[u].wave = -1, go = 1;
                }
            if (tile->wave < 0 && waits >= 0) begin(tile, waits, &rec[pos[waits]]), waits = -1, go = 1;
            if (loads < 0 && waits < 0 && (tile->wave < 0 || tile->time <= rec[pos[tile->wave]].last + EPS)) {
                int b = next(0, n, rec, waves, lag, made[0]);
                if (b >= 0 && !busy[b] && !rec[pos[b]].unit && ready[b] <= t + EPS)
                    loads = b, busy[b] = 1, made[0][b] = pos[b] + 1, l_time = rec[pos[b]].load, l_data = rec[pos[b]].operands, go = 1;
            }
            if (loads >= 0 && l_time <= EPS && l_data <= 1) waits = loads, loads = -1, go = 1;
            if (vec->wave < 0) {
                int b = next(1, n, rec, waves, lag, made[1]);
                if (b >= 0 && !busy[b] && rec[pos[b]].unit && ready[b] <= t + EPS)
                    busy[b] = 1, made[1][b] = pos[b] + 1, begin(vec, b, &rec[pos[b]]), go = 1;
            }
            for (int w = 0; w < waves && leaves < 0; w++)
                if (side[w] > 0 && pos[w] >= leave && ready[w] <= t + EPS) leaves = w, a_left = side[w], side[w] = 0, go = 1;
        }
        int done = loads < 0 && waits < 0 && tile->wave < 0 && vec->wave < 0 && leaves < 0;
        for (int w = 0; w < waves; w++) done &= pos[w] >= n && side[w] <= 0;
        if (done) {
            out[0] = t, out[1] = min(ring, cap), out[2] = b_tile, out[3] = b_vec, out[4] = b_hbm, out[5] = b_way;
            return 0;
        }

        // HBM: who needs little gets it, the others share the rest
        double want[3] = {loads >= 0 ? needs(l_data, l_time) : 0, tile->wave >= 0 ? needs(tile->data, tile->time) : 0, vec->wave >= 0 ? needs(vec->data, vec->time) : 0};
        double gets[3] = {0}, fill = ring < cap - 1 ? stream : 0, left = rd * max(share, 1 - fill / wr), sum = 0;
        int open = (want[0] > 0) + (want[1] > 0) + (want[2] > 0), served[3] = {0};
        for (; open > 0; open--) {
            int b = -1;
            for (int i = 0; i < 3; i++)
                if (want[i] > 0 && !served[i] && (b < 0 || want[i] < want[b])) b = i;
            served[b] = 1, gets[b] = min(want[b], left / open), left -= gets[b], sum += gets[b];
        }
        if (fill > 0) fill = min(stream, wr * max(0, 1 - sum / rd));
        // bridge: both halves; ports: the slower writer gets what it needs, the other one the rest
        int on = (tile->wave >= 0 && tile->bridge > 1) + (vec->wave >= 0 && vec->bridge > 1);
        tile->way = vec->way = on ? bridge / on : 0;
        double a = tile->wave >= 0 ? needs(tile->store, tile->time) : 0, b = vec->wave >= 0 ? needs(vec->store, vec->time) : 0;
        tile->port = vec->port = store;
        if (a > 0 && b > 0) {
            if (a < b) tile->port = min(a, store / 2), vec->port = min(b, store - tile->port);
            else vec->port = min(b, store / 2), tile->port = min(a, store - vec->port);
        }

        double d = NEVER;                                               // time to the next event
        if (loads >= 0) {
            if (l_time > EPS) d = min(d, l_time);
            if (l_data > 1) d = min(d, l_data / gets[0]);
        }
        for (int u = 0; u < 2; u++) {
            run_t *r = &run[u];
            if (r->wave < 0) continue;
            double last = u ? 0 : rec[pos[r->wave]].last;
            r->gets = gets[1 + u];
            if (r->time > EPS) d = min(d, r->time > last + EPS ? r->time - last : r->time);
            if (r->data > 1) d = min(d, r->data / r->gets);
            if (r->bridge > 1) d = min(d, r->bridge / r->way);
            if (r->store > 1) d = min(d, r->store / r->port);
        }
        if (leaves >= 0) d = min(d, a_left);
        if (fill > 0) d = min(d, (cap - ring) / fill);
        for (int w = 0; w < waves; w++)
            if (ready[w] > t + EPS) d = min(d, ready[w] - t);
        if (d >= NEVER) return 1;
        d = max(d, 1e-7);

        t += d, ring += fill * d;
        b_hbm += (sum / rd + fill / wr) * d, b_way += on ? d : 0;
        if (loads >= 0) l_time = max(0, l_time - d), l_data -= gets[0] * d;
        for (int u = 0; u < 2; u++) {
            run_t *r = &run[u];
            if (r->wave < 0) continue;
            r->time = max(0, r->time - d), r->data -= r->gets * d, r->bridge -= r->way * d, r->store -= r->port * d;
            *(u ? &b_vec : &b_tile) += d;
        }
        if (leaves >= 0 && (a_left -= d) <= EPS) leaves = -1;
    }
    return 1;
}

// The same chain `runs` times with other sizes of the ring, shares of HBM and lags; six numbers of `out` for each
int plays(int n, const record_t *rec, int waves, const double *par, int runs, const double *cap, const double *share, const int *lag, double *out) {
    int bad = 0;
    for (int i = 0; i < runs; i++) bad |= play(n, rec, waves, par, cap[i], share[i], lag[i], out + 6 * i);
    return bad;
}
