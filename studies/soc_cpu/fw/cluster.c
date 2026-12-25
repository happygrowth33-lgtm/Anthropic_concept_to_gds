// Draft firmware of a cluster controller, to count instructions and bytes; compiled only, never run.
// It walks the program of a layer and writes the job records of the tiles of its own cluster: every controller does its share of the same table.
#include "records.h"
enum { PRODUCT = 1, ATTENTION = 2, WAIT = 3 };

static inline void post(uint32_t tile, uint32_t a, uint32_t b, uint32_t c, uint32_t d) {
    while (!TILE_ROOM(tile)) { }                             // four jobs are waiting there: 57 us of work
    volatile tile_job_t *j = TILE(tile);
    j->w[0] = a; j->w[1] = b; j->w[2] = c; j->w[3] = d;      // the last word is the doorbell
}

// a weight product: every tile computes its share of the outputs for the same tokens; the table tool picks sizes for which a share starts on a 4 KiB block
void product(const op_t *o, const layer_t *l, uint32_t tiles, uint32_t me, uint32_t all) {
    uint32_t share = (o->outs + all - 1) / all, first = me * share, base = l->w_base + o->block;
    for (uint32_t t = 0; t < tiles; t++, first += share) {
        uint32_t n = first + share > o->outs ? o->outs - first : share;
        post(t, l->tokens | (o->tag & 0xff) << 8 | (uint32_t)o->beats << 16, base + ((first * o->beats) >> 6),
             n | (uint32_t)o->add << 16 | o->dst << 24, o->wait | (uint32_t)o->wait_value << 8);
    }
}

// attention: a job per query token, handed round the tiles; the block lists come from the index circuit
void attention(const op_t *o, const layer_t *l, uint32_t tiles, uint32_t me, uint32_t all, const uint32_t *context) {
    for (uint32_t q = me, t = 0; q < l->tokens; q += all) {
        post(t, 128 | (q & 0xff) << 8 | (q & 1) << 24 | 1u << 26, context[q] + l->kv_place, (uint32_t)o->add << 16 | o->dst << 24, o->wait | (uint32_t)o->wait_value << 8);
        if (++t == tiles) t = 0;
    }
}

void layer(const layer_t *l, const op_t *p, uint32_t n, uint32_t tiles, uint32_t me, uint32_t all, const uint32_t *context) {
    for (const op_t *o = p; o < p + n; o++) {
        if (o->op == PRODUCT) product(o, l, tiles, me, all);
        else if (o->op == ATTENTION) attention(o, l, tiles, me, all, context);
        else while ((int16_t)(COUNTER[o->wait] - o->wait_value) < 0) { }
    }
}
