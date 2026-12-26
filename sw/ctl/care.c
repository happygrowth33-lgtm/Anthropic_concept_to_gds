// care.c: flash care. A page that is read 500,000 times has to be written again; the flash asks for it, and by its specification this is the duty of the host.
//
// Unit: a superblock = the same block of all 128 planes of a channel, because the weights lie across all planes and so its blocks grow old together.
// It moves in chunks of 8 pages per block (4 MiB): read into HBM beside the stream of weights, at `share`; written back to the same address in the window,
// when the flash has nothing to read. Two buffers per channel: one is read while the other waits for the window. With KEEP the base die answers every page
// from the old block until the new one holds it, so the stream never sees the difference.
// The pages of a block must be written in their order, so a plane whose page fails leaves the job: a page that cannot be read is the host's business (its
// block has to come from the copy of the host), a page that cannot be written lets the plane start again at the end, in another block.
// What is wished for is a bit per channel and block; it goes away only when the block is done, so no wish gets lost.
#include "ctl.h"
#define CHUNKS (1024 / CHUNK)
#define ROUNDS 3
typedef struct {
    u32 want[2];                                // blocks that shall be written again
    u32 good[4], redo[4];                       // planes of the running job; planes that have to start again
    u16 rd, wr;                                 // next chunk to read, to write
    u8 on, block, round;
    u8 reading, writing;                        // a command is under way
    u8 full;                                    // buffers that hold a chunk
} care_t;
static care_t care[NCH];
static u32 room;                                // first word of the buffers, the same in every port
static volatile u32 running;

static inline u32 any(const u32 *m) { return m[0] | m[1] | m[2] | m[3]; }
static inline u32 all(const u32 *m) { return (m[0] & m[1] & m[2] & m[3]) == ~0u; }

// Items for the planes in `good`, a run of neighbours in one item; -> how many items
static u32 make_list(u32 c, const care_t *k, u32 first, u32 buffer, u32 list) {
    u32 was = PKT_WINDOW, n = 0, port = 15 - (c & 15);
    PKT_WINDOW = (SYS_CONF >> 20 & 1) << 7 | (c >> 4 & 1) << 6 | list >> 19;
    for (u32 row = 0; row < CHUNK; row++)
        for (u32 p = 0; p < 128;) {
            if (!(k->good[p >> 5] >> (p & 31) & 1)) {
                p++;
                continue;
            }
            u32 e = p + 1;
            while (e < 128 && k->good[e >> 5] >> (e & 31) & 1) e++;
            volatile u32 *to = (volatile u32 *)(hbm_at(port, list + (n >> 5)) + 8 * (n & 31));
            to[0] = page_word(first + 128 * row + p) | (e - p - 1) << 24;
            to[1] = buffer + 16 * (128 * row + p);
            n++;
            p = e;
        }
    WIN_SYNC = 1;
    PKT_WINDOW = was;
    return n;
}

static u32 give(u32 c, care_t *k, u32 chunk, u32 write) {       // -> 1: the DMA has it
    u32 first = (u32)k->block << 17 | chunk * CHUNK * 128, buffer = room + (chunk & 1) * CHUNK_WORDS, list = room + 2 * CHUNK_WORDS + 32 * write;
    u32 flags = write ? DMA_WRITE | DMA_IN_WINDOW : 0;
    if (all(k->good)) return !dma_give(1u << c, page_word(first), buffer, CHUNK * 128, flags, write);
    if (!(DMA(DMA_GO) >> c & 1)) return 0;
    return !dma_give(1u << c, 0, list, make_list(c, k, first, buffer, list), flags | DMA_LIST, write);
}

static void go_on(u32 c) {                      // whatever this channel can do next; interrupts are off
    care_t *k = &care[c];
    if (!k->on) {
        if (!running || !(k->want[0] | k->want[1])) return;
        u32 b = k->block;                       // round and round, so that none waits for ever
        do b = (b + 1) & 63; while (!(k->want[b >> 5] >> (b & 31) & 1));
        k->block = b;
        k->on = 1;
        k->round = k->rd = k->wr = k->full = 0;
        for (int i = 0; i < 4; i++) k->good[i] = ~0u, k->redo[i] = 0;
    }
    if (!k->reading && !k->writing && (k->wr == CHUNKS || !any(k->good))) {
        if (any(k->redo) && ++k->round < ROUNDS) {
            for (int i = 0; i < 4; i++) k->good[i] = k->redo[i], k->redo[i] = 0;
            k->rd = k->wr = k->full = 0;
        } else {
            if (any(k->redo)) fail(E_FLASH, c, k->block);
            k->want[k->block >> 5] &= ~(1u << (k->block & 31));
            k->on = 0;
            box.blocks++;
            go_on(c);
            return;
        }
    }
    if (!running || !any(k->good)) return;
    if (!k->reading && k->rd < CHUNKS && !(k->full >> (k->rd & 1) & 1) && k->rd - k->wr < 2) k->reading = give(c, k, k->rd, 0);
    if (!k->writing && k->full >> (k->wr & 1) & 1 && k->wr < k->rd) k->writing = give(c, k, k->wr, 1);
}

void care_done(u32 c, u32 tag, u32 err) {       // interrupt
    care_t *k = &care[c & (NCH - 1)];
    if (err == 2) fail(E_DMA, c, tag);          // refused: a place outside LO .. HI
    if (tag & 1) {
        k->writing = 0;
        k->full &= ~(1u << (k->wr & 1));
        k->wr++;
        box.pages += CHUNK * 128;
    } else {
        k->reading = 0;
        k->full |= 1u << (k->rd & 1);
        k->rd++;
    }
    go_on(c);
}

void care_error(u32 c, u32 page, u32 code) {    // interrupt; the answer to the command comes later
    care_t *k = &care[c & (NCH - 1)];
    u32 plane = (page & 31) << 2 | (page >> 22 & 3), chunk = (page >> 5 & 1023) / CHUNK, bit = 1u << (plane & 31);
    if (!k->on || (page >> 15 & 63) != k->block) return;
    if (k->writing && chunk == k->wr) {
        if (code == 8) fail(E_FLASH, c, page);                  // no spare block is left: the old one stays, the host has to know
        else if (k->good[plane >> 5] & bit) {
            k->redo[plane >> 5] |= bit;
            box.redone++;
        }
        k->good[plane >> 5] &= ~bit;
    } else if (k->reading && chunk == k->rd) {
        if (k->good[plane >> 5] & bit) flash_lost(c, page, code);
        k->good[plane >> 5] &= ~bit;
    }
}

void care_want(u32 c, u32 block) {
    u32 was = irq_off();
    care_t *k = &care[c & (NCH - 1)];
    if (!(k->want[block >> 5 & 1] >> (block & 31) & 1)) {
        k->want[block >> 5 & 1] |= 1u << (block & 31);
        box.wishes++;
    }
    irq_back(was);
}

void care_poll(void) {
    u32 n = 0, was;
    for (u32 c = 0; c < (DMA(DMA_SIZE) & 255) && c < NCH; c++) {
        was = irq_off();
        go_on(c);
        n += (u32)__builtin_popcount(care[c].want[0]) + (u32)__builtin_popcount(care[c].want[1]);
        irq_back(was);
    }
    box.behind = n;
}

void care_start(u32 word) {
    room = word;
    DMA(DMA_LO) = word;
    DMA(DMA_HI) = word + CARE_WORDS;
    running = 1;
    care_poll();
}

void care_stop(void) {                          // what is under way ends, nothing new starts; the window shuts
    running = 0;
    if (!(SYS_CONF & 1)) return;
    DMA(DMA_WINDOW) = 0;
    DMA(DMA_WINDOW + 4) = 0;
}
