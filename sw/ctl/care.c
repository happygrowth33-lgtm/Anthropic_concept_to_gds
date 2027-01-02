// care.c: flash care. A page that is read 500,000 times has to be written again; the flash asks for it, and by its specification this is the duty of the host.
//
// Unit: a superblock = the same block of all 128 planes of a channel, because the weights lie across all planes and so its blocks grow old together.
// It moves in chunks of 8 pages per block (4 MiB): read into HBM beside the stream of weights, at `share`; written back to the same address in the window,
// when the flash has nothing to read. Two buffers per channel: one is read while the other waits for the window. With KEEP the base die answers every page
// from the old block until the new one holds it, so the stream never sees the difference.
// The pages of a block must be written in their order, so a plane whose page fails leaves the job: a page that cannot be read twice is the host's business
// (its block has to come from the copy of the host), a page that cannot be written lets the plane start again at the end, in another block.
// What is wished for is a bit per channel and block; it goes away only when the block is done, so no wish gets lost. But not every wish of the flash is a new one:
// the last reads of the old block still ask when it is done already, and a plane that could not be written again asks for ever.
// A play ends when no copy is under way any more, and the next one trusts no buffer: other words may stand there meanwhile.
// If the link of a channel goes away under a copy, no page and no block is bad. But nobody knows which pages were the last, and they must come in their order: the channel
// rests until the next step has brought its link back, then the whole block begins again at page 0, for which the base die takes and erases another one.
#include "ctl.h"
#define CHUNKS (BLOCK_PAGES / CHUNK)
#define ROUNDS 3
#define DROPS 3                                 // so often the link may go away under one block
#define LEFT_MS 14400000u                       // 4 h: 500,000 reads take longer, so the planes beside one that stayed behind come in time
#define STOP_LIMIT 100000000u                   // 0.2 s; the longest chunk has 128 pages 0, 16 erases of 3 ms at a time: 25 ms
typedef struct {
    u32 want[2];                                // blocks that shall be written again
    u32 left[2];                                // blocks with a plane that could not be written again: the flash does not get them before LEFT_MS, the host does
    u32 good[4], redo[4], fine[4];              // planes of the running job; planes that have to start again; planes that are done
    u16 rd, wr;                                 // next chunk to read, to write
    u8 on, block, round;
    u8 reading, writing;                        // a command is under way
    u8 full;                                    // buffers that hold a chunk
    u8 again;                                   // the chunk has been read before and did not come whole: now a page that does not come is lost
    u8 named, mute;                             // the running read has named a plane; reads in a row that ended with an error and named none
    u8 blind;                                   // of the running write the DMA could not name all bad pages
    u8 off;                                     // the DMA refuses this channel, or its link goes away again and again: nothing more until the next play
    u8 down, drops;                             // its link went away under a copy, nothing new before it is back; how often that happened to this block
    u8 last, age;                               // block that was done in one of the last steps
    u32 done;                                   // zones with blocks that have been written again: their counted losses are history
} care_t;
static care_t care[NCH];
static u32 room;                                // first word of the buffers, the same in every port
static u32 part;                                // share of the read places
volatile u32 care_hot;                          // stacks that are too hot for more work
static volatile u32 running;
static u32 left_t;                              // ticks when `left` was emptied
static u32 turn;                                // counts the plays, in the tags: an answer of an earlier one is not mistaken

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
    u32 flags = write ? DMA_WRITE | DMA_IN_WINDOW : 0, tag = (turn & 63) << 1 | write;
    if (!(DMA(DMA_GO) >> c & 1)) return 0;
    if (write) k->blind = 0;
    else k->named = 0;
    if (all(k->good)) return !dma_give(1u << c, page_word(first), buffer, CHUNK * 128, flags, tag);
    return !dma_give(1u << c, 0, list, make_list(c, k, first, buffer, list), flags | DMA_LIST, tag);
}

static void start_over(care_t *k) { k->rd = k->wr = k->full = k->again = k->mute = 0; }

static void go_on(u32 c) {                      // whatever this channel can do next; interrupts are off
    care_t *k = &care[c];
    if (k->off || k->down) return;
    if (!k->on) {
        if (!running || !(k->want[0] | k->want[1])) return;
        u32 b = k->block;                       // round and round, so that none waits for ever
        do b = (b + 1) & 63; while (!(k->want[b >> 5] >> (b & 31) & 1));
        k->block = b;
        k->on = 1;
        k->round = k->drops = 0;
        start_over(k);
        for (int i = 0; i < 4; i++) k->good[i] = ~0u, k->redo[i] = k->fine[i] = 0;
    }
    if (!k->reading && !k->writing && (k->wr == CHUNKS || !any(k->good))) {
        for (int i = 0; i < 4; i++) k->fine[i] |= k->good[i];
        if (any(k->redo) && ++k->round < ROUNDS) {
            for (int i = 0; i < 4; i++) k->good[i] = k->redo[i], k->redo[i] = 0;
            start_over(k);
        } else {
            if (any(k->redo)) fail(E_FLASH, c, k->block);
            k->want[k->block >> 5] &= ~(1u << (k->block & 31));
            if (!all(k->fine)) k->left[k->block >> 5] |= 1u << (k->block & 31);
            k->on = 0;
            k->last = k->block;
            k->age = 2;
            k->done |= 1u << (k->block >> 1);   // a zone is two blocks of every plane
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
    if ((tag >> 1 & 63) != (turn & 63)) return;
    if (tag & 1) k->writing = 0;
    else k->reading = 0;
    if (err == 2) {                             // refused, nothing was done: the wish stays, the next play tries again
        fail(E_DMA, c, tag);
        k->off = 1;
        k->on = 0;
        return;
    }
    if (err && LINK(c, 0x8004) >> 17 & 3) k->down = 1;          // whatever the error was called
    if (k->down) return;                        // also a copy that went well counts for nothing now
    if (tag & 1) {
        if (err && k->blind)                    // any of them may be bad
            for (int i = 0; i < 4; i++) k->redo[i] |= k->good[i], k->good[i] = 0;
        k->full &= ~(1u << (k->wr & 1));
        k->wr++;
        for (int i = 0; i < 4; i++) box.pages += CHUNK * (u32)__builtin_popcount(k->good[i]);
    } else if (err) {                           // once more: only a read without an error makes a chunk good, for the DMA cannot always name every page that did not come
        k->mute = k->named ? 0 : k->mute + 1;
        if (k->mute > ROUNDS) {
            fail(E_DMA, c, k->block);
            for (int i = 0; i < 4; i++) k->good[i] = 0;
        }
        k->again = 1;
    } else {
        k->again = k->mute = 0;
        k->full |= 1u << (k->rd & 1);
        k->rd++;
    }
    go_on(c);
}

void care_blind(u32 c) {                        // interrupt: errors of this channel came faster than they could be told
    care[c & (NCH - 1)].blind = 1;
}

void care_error(u32 c, u32 page, u32 code) {    // interrupt; the answer to the command comes later
    care_t *k = &care[c & (NCH - 1)];
    u32 plane = (page & 31) << 2 | (page >> 22 & 3), chunk = (page >> 5 & 1023) / CHUNK, bit = 1u << (plane & 31);
    if (code == DMA_CUT) k->down = 1;           // no word against the page or its block
    if (k->down || !k->on || (page >> 15 & 63) != k->block) return;
    if (k->writing && chunk == k->wr) {
        if (code == 8) fail(E_FLASH, c, page);                  // no spare block is left: the old one stays, the host has to know
        else if (k->good[plane >> 5] & bit) {
            k->redo[plane >> 5] |= bit;
            box.redone++;
        }
        k->good[plane >> 5] &= ~bit;
    } else if (k->reading && k->again && chunk == k->rd) {      // the first time it counts for nothing, the chunk is read again
        if (k->good[plane >> 5] & bit) {
            flash_lost(c, page, code);
            k->named = 1;
        }
        k->good[plane >> 5] &= ~bit;
    }
}

u32 care_moves(u32 c, u32 block) {              // is this block being written again, or has it been in this step or the one before?
    const care_t *k = &care[c & (NCH - 1)];
    return (k->on && k->block == block) || (k->age && k->last == block);
}

u32 care_zones(u32 c) {                         // zones done since the last question
    u32 was = irq_off(), z = care[c & (NCH - 1)].done;
    care[c & (NCH - 1)].done = 0;
    irq_back(was);
    return z;
}

void care_want(u32 c, u32 block, u32 host) {
    u32 was = irq_off(), i = block >> 5 & 1, bit = 1u << (block & 31);
    care_t *k = &care[c & (NCH - 1)];
    if (host) k->left[i] &= ~bit;
    if (!(k->want[i] & bit) && (host || !(k->left[i] & bit || (k->age && k->last == block)))) {
        k->want[i] |= bit;
        box.wishes++;
    }
    irq_back(was);
}

u32 care_behind(void) {                         // only what a pause can help: nothing is written in a stack that is too hot, or without a link
    u32 n = 0;
    for (u32 c = 0; c < NCH; c++) if (!care[c].off && !care[c].down && !(care_hot >> (c >> 4) & 1)) n += (u32)__builtin_popcount(care[c].want[0]) + (u32)__builtin_popcount(care[c].want[1]);
    return n;
}

static void back(u32 c) {                       // the links work: a block under which one went away begins again
    care_t *k = &care[c];
    if (!k->down || k->reading || k->writing) return;
    k->down = 0;
    if (!k->on) return;
    start_over(k);
    if (++k->drops > DROPS) {                   // the wish stays for the next play
        fail(E_DMA, LINK_FAULT(c), (u32)k->block << 15);
        k->off = 1;
        k->on = 0;
    }
}

void care_poll(u32 new_step) {                  // new_step: a step is about to begin, and flash_look has just found all links at work
    u32 n = 0, was, hot = 0;
    for (u32 s = 0; s < (SYS_CONF >> 4 & 15); s++) {
        if ((PIN_IN(s) >> 2 & 3) >= 2) hot |= 1u << s;
        else if (PIN_HEAT(s) != 0xE) PIN_HEAT(s) = 0xE;         // severe heat, CATTRIP, READY fallen
    }
    care_hot = hot;
    if (ticks - left_t > LEFT_MS) {
        left_t = ticks;
        for (care_t *k = care; k < care + NCH; k++) k->left[0] = k->left[1] = 0;
    }
    DMA(DMA_SHARE) = hot ? 0 : part;
    for (u32 c = 0; c < (DMA(DMA_SIZE) & 255) && c < NCH; c++) {
        was = irq_off();
        if (new_step && care[c].age) care[c].age--;
        if (new_step) back(c);
        go_on(c);
        n += (u32)__builtin_popcount(care[c].want[0]) + (u32)__builtin_popcount(care[c].want[1]);
        irq_back(was);
    }
    box.behind = n;
}

void care_start(u32 word, u32 share) {
    dma_init();
    room = word;
    part = share;
    if (DMA(DMA_BUSY)) {                        // copies of before that do not end: nobody may join them
        fail(E_DMA, 0, DMA(DMA_BUSY));
        return;
    }
    DMA(DMA_LO) = word;
    DMA(DMA_HI) = word + CARE_WORDS;
    turn++;
    for (care_t *k = care; k < care + NCH; k++) {
        if (k->down) start_over(k);             // play() has seen that all links work
        k->rd = k->wr;                          // the buffers are read again
        k->full = k->again = k->mute = k->reading = k->writing = k->off = k->down = 0;
    }
    running = 1;
    care_poll(0);
}

void care_stop(void) {                          // nothing new starts; what is under way ends at once, because nobody else reads the flash now
    u32 t0 = now();
    running = 0;
    if (!dma_ok) return;
    DMA(DMA_SHARE) = 255;
    DMA(DMA_WINDOW) = ~0u;
    DMA(DMA_WINDOW + 4) = ~0u;
    while (dma_ok && (DMA(DMA_BUSY) || DMA(DMA_STATE) & 3) && now() - t0 < STOP_LIMIT) feed();
    if (!dma_ok) return;
    DMA(DMA_SHARE) = 0;
    DMA(DMA_WINDOW) = 0;
    DMA(DMA_WINDOW + 4) = 0;
}
